#!/usr/bin/env python3
"""Test the real opt-in push trace and Android entry guards on a host JDK."""

import argparse
from pathlib import Path
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "TMessagesProj/src/main/java/org/telegram"
MESSENGER = SRC / "messenger"


def method(path, signature):
    """Extract one class-level Java method, ignoring nested blocks."""
    source = path.read_text(encoding="utf-8")
    start = source.index("    " + signature)
    return source[start:source.index("\n    }", start) + 6]


def check_hooks():
    activity = SRC / "ui/LaunchActivity.java"
    pushes = MESSENGER / "PushListenerController.java"
    connections = SRC / "tgnet/ConnectionsManager.java"
    logout = method(MESSENGER / "MessagesController.java", "private void finishLogout(")
    assert "PushListenerController.onAccountLoggedOut(currentAccount);" in logout
    receive = method(pushes, "public static void processRemoteMessage(")
    assert receive.index("long receiveTime = SystemClock.elapsedRealtime()") < receive.index(
        "filterAndProcessPush(tag, data, time, countDownLatch, receiveTime)")
    native = method(connections, "public static void onUnparsedMessageReceived(")
    assert (native.index("WegramPushObservation.nativeStart()")
            < native.index("Utilities.stageQueue.postRunnable(")
            < native.index("getSessionGeneration() == generation")
            < native.index("WegramPushObservation.nativeUpdate(currentAccount, message, pushReceivedAt)")
            < native.index("processUpdates(message, false)"))
    # Start/stop must not be routable through a URI, Intent or manifest component.
    for path in (activity, pushes, connections, MESSENGER / "WegramPushObservation.java"):
        source = path.read_text(encoding="utf-8")
        if path == activity:
            source = source.replace(method(activity, "public void dump("), "")
        elif path.name == "WegramPushObservation.java":
            assert not any(item in source for item in (
                "FileLog.", "Log.", "SharedPreferences", "SharedConfig.", "getClientUserId(",
                "getUser(", "getChat(", "FileOutputStream", "android.content."))
            continue
        assert "WegramPushObservation.dump(" not in source and "wegram-push" not in source, path
    for module in ("TMessagesProj", "TMessagesProj_App"):
        for path in (ROOT / module / "src").glob("*/AndroidManifest.xml"):
            manifest = path.read_text(encoding="utf-8")
            assert "WegramPushObservation" not in manifest and "wegram-push" not in manifest, path


TLRPC = """
package org.telegram.tgnet;
import java.util.ArrayList;
public class TLRPC {
    public static class Updates {
        public boolean out;
        public long user_id;
        public String message;
        public Update update;
        public ArrayList<Update> updates = new ArrayList<>();
    }
    public static class TL_updateShortMessage extends Updates {}
    public static class TL_updateShortChatMessage extends Updates {}
    public static class TL_updateShort extends Updates {}
    public static class Update {}
    public static class Message {
        public boolean out;
        public Peer peer_id;
        public String message;
    }
    public static class Peer {}
    public static class TL_peerUser extends Peer {}
    public static class TL_peerChat extends Peer {}
    public static class TL_peerChannel extends Peer {}
}
"""

PUSH = """
package org.telegram.messenger;
import java.util.concurrent.CountDownLatch;

class UserConfig {
    static final int MAX_ACCOUNT_COUNT = 30;
    static int selectedAccount = 29;
    static int[] getActivatedAccounts() { return new int[]{0, 29}; }
}
class BackgroundConnectionPolicy {
    static boolean isServiceEnabled() { return false; }
    static boolean shouldUseNativePushConnection(int slot) { return slot == 29; }
}
class PushListenerController {
    static boolean allowsPushRegistration(int slot) { return slot == 0; }
    static boolean isFirebaseReady(int slot) { return slot == 0; }
    static int cleared = -1;
    static class State { void clearAccount(int slot) { cleared = slot; } }
    static final State firebaseState = new State();
    static class JSONObject {
        long owner;
        boolean has(String key) { return true; }
        Object opt(String key) {
            if (key.equals("user_id")) return owner;
            if (key.equals("custom")) return this;
            return "MESSAGE_TEXT";
        }
    }
    static class PushAccountRouter {
        static int findAccount(Object id) { return Long.valueOf(8234567890L).equals(id) ? 29 : -1; }
    }
    static class FileLog { static void e(String text, Throwable e) { throw new AssertionError(e); } }
    static JSONObject decoded;
    static JSONObject decodeRemoteMessage(String data) {
        if (decoded == null) throw new IllegalArgumentException("malformed");
        return decoded;
    }
    interface PushPayload { JSONObject read() throws Throwable; }
    static boolean shouldProcessAuthenticatedPush(int slot, String key) { return true; }
    static void initializeAndProcessRemoteMessage(String tag, PushPayload p, long t, CountDownLatch latch) {
        latch.countDown();
    }
    static void push(String tag, long id, long receivedAt) {
        decoded = id == 0 ? null : new JSONObject();
        if (decoded != null) decoded.owner = id;
        CountDownLatch latch = new CountDownLatch(1);
        filterAndProcessPush(tag, "PRIVATE_TOKEN_SENTINEL", 1000000000000L, latch, receivedAt);
        if (latch.getCount() != 0) throw new AssertionError("observation interfered with routing");
    }
"""

HARNESS = r"""
package org.telegram.messenger;

import android.os.SystemClock;
import java.io.PrintWriter;
import java.io.StringWriter;
import java.util.ArrayList;
import java.util.List;
import org.telegram.tgnet.TLRPC;
import org.telegram.tgnet.tl.TL_update;
import org.telegram.ui.LaunchActivity;
import static org.telegram.messenger.WegramPushObservation.*;

public class ObservationTest {
    static final String SHOW = "wegram-push", START = SHOW + "-start", STOP = SHOW + "-stop";
    static final long OWNER = 8234567890L;
    static int checks;
    static void check(boolean value, String label) {
        checks++;
        if (!value) throw new AssertionError(label);
    }
    static List<String> dump(String... args) {
        StringWriter w = new StringWriter();
        new LaunchActivity().dump("", null, new PrintWriter(w), args);
        return w.toString().lines().toList();
    }
    static List<String> events(long start) {
        List<String> lines = dump(SHOW);
        check(lines.get(0).equals("WG_PUSH elapsed=" + SystemClock.now
            + " selected=29 service=false started=" + start), "header with no owner ID");
        check(lines.get(1).equals("WG_SLOT 0 enabled=true ready=true native=false"), "first slot");
        check(lines.get(2).equals("WG_SLOT 29 enabled=false ready=false native=true"), "high slot");
        return lines.subList(3, lines.size());
    }
    static TL_update.TL_updateNewMessage message(TLRPC.Peer peer, boolean out) {
        TL_update.TL_updateNewMessage update = new TL_update.TL_updateNewMessage();
        update.message = new TLRPC.Message();
        update.message.out = out;
        update.message.message = "PRIVATE_CONTENT_SENTINEL";
        update.message.peer_id = peer;
        return update;
    }
    public static void main(String[] args) {
        SystemClock.now = 100;
        check(nativeStart() == 0 && events(0).isEmpty(), "cold process is off");
        if (args.length != 0) return;
        for (int mask = 0; mask < 8; mask++) {
            if (mask == 3) continue;
            BuildConfig.WEGRAM_FIREBASE_ENABLED = (mask & 1) != 0;
            BuildConfig.WEGRAM_PUBLIC_BETA = (mask & 2) != 0;
            BuildConfig.WEGRAM_PLAY_RELEASE = (mask & 4) != 0;
            for (String cmd : List.of(SHOW, START, STOP)) {
                check(dump(cmd).equals(List.of("super")) && nativeStart() == 0, "distribution guard");
            }
        }
        BuildConfig.WEGRAM_FIREBASE_ENABLED = BuildConfig.WEGRAM_PUBLIC_BETA = true;
        BuildConfig.WEGRAM_PLAY_RELEASE = false;
        for (String[] invalid : new String[][] {null, {}, {null}, {START, "extra"}, {START + "-extra"}}) {
            check(dump(invalid).equals(List.of("super")) && nativeStart() == 0, "exact argument only");
        }
        TLRPC.TL_updateShortMessage shortMsg = new TLRPC.TL_updateShortMessage();
        shortMsg.user_id = OWNER;
        shortMsg.message = "PRIVATE_CONTENT_SENTINEL";
        nativeUpdate(29, shortMsg, 100);
        PushListenerController.push("FCM", OWNER, 100);
        check(events(0).isEmpty(), "inactive ignores events");
        dump(START);
        SystemClock.now = 110;
        check(nativeStart() == 110, "elapsed clock");
        nativeUpdate(29, shortMsg, 0);
        nativeUpdate(29, shortMsg, 99);
        fcm(-1, 100);
        fcm(30, 100);
        PushListenerController.push("FCM", 0, 101);
        PushListenerController.push("FCM", -1, 101);
        PushListenerController.push("HCM", OWNER, 101);
        PushListenerController.push("FCM", OWNER, 102);
        nativeUpdate(29, shortMsg, 103);
        shortMsg.out = true;
        nativeUpdate(29, shortMsg, 104);
        nativeUpdate(29, new TLRPC.TL_updateShortChatMessage(), 104);
        TLRPC.TL_updateShort single = new TLRPC.TL_updateShort();
        single.update = message(new TLRPC.TL_peerUser(), false);
        nativeUpdate(0, single, 105);
        TLRPC.Updates mixed = new TLRPC.Updates();
        mixed.updates.add(new TL_update.TL_updateNewMessage());
        mixed.updates.add(message(null, false));
        mixed.updates.add(message(new TLRPC.TL_peerUser(), true));
        mixed.updates.add(message(new TLRPC.TL_peerChat(), false));
        mixed.updates.add(message(new TLRPC.TL_peerChannel(), false));
        mixed.updates.add(new TL_update.TL_updateNewChannelMessage());
        mixed.updates.add(single.update);
        nativeUpdate(29, mixed, 106);
        check(events(100).equals(List.of("WG_EVENT 102 29 fcm", "WG_EVENT 103 29 mtproto",
            "WG_EVENT 105 0 mtproto", "WG_EVENT 106 29 mtproto")), "only redacted timing rows");
        dump(START);
        check(events(110).isEmpty(), "restart discards old rows");
        for (int i = 0; i < 260; i++) fcm(0, ++SystemClock.now);
        List<String> rows = events(110);
        check(rows.size() == 256, "bounded");
        for (int i = 0; i < 256; i++) {
            check(rows.get(i).equals("WG_EVENT " + (115 + i) + " 0 fcm"), "FIFO " + i);
        }
        SystemClock.now = 110 + 90 * 60_000 - 1;
        check(events(110).size() == 256, "valid until deadline");
        fcm(0, ++SystemClock.now);
        check(events(0).isEmpty() && nativeStart() == 0, "expires at 90 minutes");
        dump(START);
        fcm(0, SystemClock.now);
        check(dump(STOP).equals(List.of("WG_PUSH stopped")), "stop");
        check(nativeStart() == 0 && events(0).isEmpty(), "stopped");
        dump(START);
        long oldTime = nativeStart();
        fcm(29, oldTime);
        PushListenerController.onAccountLoggedOut(29);
        check(PushListenerController.cleared == 29 && events(0).isEmpty(), "logout clears trace");
        long restart = ++SystemClock.now;
        dump(START);
        fcm(29, oldTime);
        nativeUpdate(29, mixed, oldTime);
        check(events(restart).isEmpty(), "pre-reuse callbacks cannot enter a later trace");
        fcm(29, restart);
        check(events(restart).size() == 1, "replacement slot accepts only new events");
        System.out.println("PASS " + checks + " observation and Android hook assertions");
    }
}
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--java", default="java")
    parser.add_argument("--javac", default="javac")
    args = parser.parse_args()
    check_hooks()
    pushes = MESSENGER / "PushListenerController.java"
    launch = SRC / "ui/LaunchActivity.java"
    fixtures = {
        "SystemClock": """package android.os;
            public final class SystemClock {
                public static long now;
                public static long elapsedRealtime() { return now; }
            }""",
        "BuildConfig": """package org.telegram.messenger;
            public final class BuildConfig {
                public static boolean WEGRAM_FIREBASE_ENABLED = true, WEGRAM_PUBLIC_BETA = true,
                    WEGRAM_PLAY_RELEASE = false;
            }""",
        "TLRPC": TLRPC,
        "TL_update": """package org.telegram.tgnet.tl;
            import org.telegram.tgnet.TLRPC;
            public class TL_update {
                public static class TL_updateNewMessage extends TLRPC.Update { public TLRPC.Message message; }
                public static class TL_updateNewChannelMessage extends TLRPC.Update {}
            }""",
        "PushListenerController": PUSH
            + method(pushes, "private static void filterAndProcessPush(")
            + method(pushes, "static void onAccountLoggedOut(") + "}",
        "LaunchActivity": """package org.telegram.ui;
            import java.io.PrintWriter;
            import org.telegram.messenger.BuildConfig;
            class Activity {
                public void dump(String p, java.io.FileDescriptor fd, PrintWriter w, String[] args) {
                    w.println("super");
                }
            }
            public class LaunchActivity extends Activity {
            @Override
            """ + method(launch, "public void dump(") + "}",
        "ObservationTest": HARNESS,
    }
    with tempfile.TemporaryDirectory(prefix="wegram-observe-", dir=Path(__file__).parent) as tmp:
        files = [str(MESSENGER / "WegramPushObservation.java")]
        for name, content in fixtures.items():
            target = Path(tmp, name + ".java")
            target.write_text(content, encoding="utf-8")
            files.append(str(target))
        subprocess.run([args.javac, "-encoding", "UTF-8", "-d", tmp, *files], check=True, timeout=90)
        command = [args.java, "-cp", tmp, "org.telegram.messenger.ObservationTest"]
        subprocess.run(command, check=True, timeout=30)
        # First JVM deliberately exits with an active trace.
        subprocess.run([*command, "cold"], check=True, timeout=30)
    print("PASS new JVM starts inactive. Host fixtures do not simulate device delivery or Android permissions.")


if __name__ == "__main__":
    main()
