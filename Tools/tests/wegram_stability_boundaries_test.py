#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Exercise production SMS and native-loader decisions using host-side test doubles."""

import argparse
from pathlib import Path
import subprocess
import tempfile
import xml.etree.ElementTree as ET


ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "TMessagesProj/src/main"
JAVA = SOURCE / "java/org/telegram/messenger"
ANDROID = "{http://schemas.android.com/apk/res/android}"
PERMISSION = "com.google.android.gms.auth.api.phone.permission.SEND"

STUBS = {
    "android/annotation/SuppressLint.java": """
package android.annotation;
public @interface SuppressLint { String[] value(); }
""",
    "android/content/BroadcastReceiver.java": """
package android.content;
public abstract class BroadcastReceiver { public abstract void onReceive(Context c, Intent i); }
""",
    "android/content/Context.java": """
package android.content;
import java.io.File;
public class Context {
    public static final int MODE_PRIVATE = 0;
    public final SharedPreferences prefs = new SharedPreferences();
    public final ApplicationInfo app = new ApplicationInfo();
    public File filesDir;
    public File getFilesDir() { return filesDir; }
    public ApplicationInfo getApplicationInfo() { return app; }
    public SharedPreferences getSharedPreferences(String name, int mode) { return prefs; }
    public static class ApplicationInfo { public String sourceDir; }
}
""",
    "android/content/SharedPreferences.java": """
package android.content;
import java.util.Map;
import java.util.HashMap;
public class SharedPreferences {
    public final Map<String, String> data = new HashMap<>();
    public String getString(String key, String fallback) { return data.getOrDefault(key, fallback); }
    public SharedPreferences edit() { return this; }
    public SharedPreferences putString(String key, String value) { data.put(key, value); return this; }
    public boolean commit() { return true; }
}
""",
    "android/content/Intent.java": """
package android.content;
import android.os.Bundle;
public class Intent {
    final String action;
    final Bundle extras;
    public Intent(String action, Bundle extras) { this.action = action; this.extras = extras; }
    public String getAction() { return action; }
    public Bundle getExtras() { return extras; }
}
""",
    "android/os/Bundle.java": """
package android.os;
import java.util.HashMap;
public class Bundle extends HashMap<String, Object> {
    public String getString(String key) { return get(key) instanceof String ? (String) get(key) : null; }
}
""",
    "android/os/Build.java": """
package android.os;
public class Build { public static final String CPU_ABI = "arm64-v8a"; }
""",
    "com/google/android/gms/auth/api/phone/SmsRetriever.java": """
package com.google.android.gms.auth.api.phone;
public class SmsRetriever {
    public static final String SMS_RETRIEVED_ACTION = "retrieved";
    public static final String EXTRA_STATUS = "status";
    public static final String EXTRA_SMS_MESSAGE = "message";
}
""",
    "com/google/android/gms/common/api/CommonStatusCodes.java": """
package com.google.android.gms.common.api;
public class CommonStatusCodes { public static final int SUCCESS = 0; }
""",
    "com/google/android/gms/common/api/Status.java": """
package com.google.android.gms.common.api;
public class Status {
    private final int status;
    public Status(int status) { this.status = status; }
    public int getStatusCode() { return status; }
}
""",
    "org/telegram/messenger/Fixtures.java": """
package org.telegram.messenger;
import java.nio.file.Files;
import java.nio.file.Path;

class AndroidUtilities {
    static boolean waiting;
    static Runnable pending;
    static boolean isWaitingForSms() { return waiting; }
    static void runOnUIThread(Runnable action) { pending = action; }
}
class NotificationCenter {
    static final int didReceiveSmsCode = 1;
    static String lastCode;
    static NotificationCenter getGlobalInstance() { return new NotificationCenter(); }
    void postNotificationName(int id, String code) {
        if (id != didReceiveSmsCode) throw new AssertionError("unexpected notification");
        lastCode = code;
    }
}
class BuildVars { static final boolean LOGS_ENABLED = false; }
class FileLog { static void e(Object ignored) {} }
// NativeLoader sees this class instead of java.lang.System. No real library is loaded.
class System {
    static String loadedContents;
    static void loadLibrary(String name) { throw new UnsatisfiedLinkError("force the fallback for this fixture"); }
    static String getProperty(String name) { return "aarch64"; }
    static void load(String path) {
        try { loadedContents = Files.readString(Path.of(path)); }
        catch (java.io.IOException e) { throw new AssertionError(e); }
    }
}
""",
    "org/telegram/messenger/BoundaryHarness.java": r"""
package org.telegram.messenger;

import android.content.Context;
import android.content.Intent;
import android.os.Bundle;
import com.google.android.gms.auth.api.phone.SmsRetriever;
import com.google.android.gms.common.api.Status;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.Objects;
import java.util.zip.ZipEntry;
import java.util.zip.ZipOutputStream;

public class BoundaryHarness {
    static void equal(Object expected, Object actual, String what) {
        if (!Objects.equals(expected, actual)) throw new AssertionError(what);
    }
    static Intent sms(String action, Object status, String message) {
        Bundle extras = new Bundle();
        extras.put(SmsRetriever.EXTRA_STATUS, status);
        extras.put(SmsRetriever.EXTRA_SMS_MESSAGE, message);
        return new Intent(action, extras);
    }
    static void testSms(Context context) {
        SmsReceiver receiver = new SmsReceiver();
        String action = SmsRetriever.SMS_RETRIEVED_ACTION;
        AndroidUtilities.waiting = true;
        receiver.onReceive(context, null);
        receiver.onReceive(context, new Intent(action, null));
        receiver.onReceive(context, sms("other", new Status(0), "Example code: 00429"));
        receiver.onReceive(context, sms(action, null, "Example code: 00429"));
        receiver.onReceive(context, sms(action, "0", "Example code: 00429"));
        receiver.onReceive(context, sms(action, new Status(15), "Example code: 00429"));
        receiver.onReceive(context, sms(action, new Status(0), "Example code: 01"));
        receiver.onReceive(context, sms(action, new Status(0), "Example code: 01234567890"));
        receiver.onReceive(context, sms(action, new Status(0), "App hash: a00429b"));
        equal(null, AndroidUtilities.pending, "ignored messages must not enqueue an autofill");
        AndroidUtilities.waiting = false;
        receiver.onReceive(context, sms(action, new Status(0), "Example code: 00429"));
        equal(null, AndroidUtilities.pending, "inactive login cannot enqueue an autofill");
        AndroidUtilities.waiting = true;
        context.prefs.data.put("sms_hash", "synthetic-app-hash");
        receiver.onReceive(context, sms(action, new Status(0), "Example: 004-29\napp-signature"));
        equal("synthetic-app-hash|00429", context.prefs.data.get("sms_hash_code"), "existing cache format");
        AndroidUtilities.waiting = false;
        AndroidUtilities.pending.run();
        equal(null, NotificationCenter.lastCode, "queued receipt after leaving login");
        AndroidUtilities.waiting = true;
        receiver.onReceive(context, sms(action, new Status(0), "例子：12345"));
        AndroidUtilities.pending.run();
        equal("12345", NotificationCenter.lastCode, "correctly formed Play services result");
    }
    static void testFallback(Context context, Path work) throws Exception {
        Path apk = work.resolve("upgraded.apk");
        try (ZipOutputStream out = new ZipOutputStream(Files.newOutputStream(apk))) {
            out.putNextEntry(new ZipEntry("lib/arm64-v8a/libtmessages.49.so"));
            out.write("current installed APK library".getBytes(java.nio.charset.StandardCharsets.UTF_8));
            out.closeEntry();
        }
        context.app.sourceDir = apk.toString();
        Path directory = Files.createDirectories(work.resolve("files/lib"));
        Path oldLibrary = directory.resolve("libtmessages.49loc.so");
        Files.writeString(oldLibrary, "old library with the same name");
        context.filesDir = directory.getParent().toFile();
        equal(null, NativeLoader.initNativeLibs(context), "forced native fallback");
        equal("current installed APK library", System.loadedContents, "loading must use bytes from the new APK");
        oldLibrary.toFile().setWritable(true);
    }
    public static void main(String[] args) throws Exception {
        Context context = new Context();
        testSms(context);
        testFallback(context, Path.of(args[0]));
        java.lang.System.out.println("PASS: SMS result handling and old native cache replacement using host-side doubles");
    }
}
""",
}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jdk", type=Path, required=True)
    args = parser.parse_args()
    manifest = ET.parse(SOURCE / "AndroidManifest.xml").getroot()
    receiver, = [item for item in manifest.findall("application/receiver") if item.get(ANDROID + "name") == ".SmsReceiver"]
    assert receiver.get(ANDROID + "permission") == PERMISSION
    assert all(item.get(ANDROID + "name") != PERMISSION for item in manifest.findall("uses-permission"))
    with tempfile.TemporaryDirectory() as name:
        tmp = Path(name)
        for relative, content in STUBS.items():
            target = tmp / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8")
        subprocess.run([str(args.jdk / "bin/javac"), "-encoding", "UTF-8", "-d", str(tmp),
                        *map(str, tmp.rglob("*.java")), str(JAVA / "SmsReceiver.java"), str(JAVA / "NativeLoader.java")], check=True)
        subprocess.run([str(args.jdk / "bin/java"), "-cp", str(tmp), "org.telegram.messenger.BoundaryHarness", str(tmp)], check=True)


if __name__ == "__main__":
    main()
