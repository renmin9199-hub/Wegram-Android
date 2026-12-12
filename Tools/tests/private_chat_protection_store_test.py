#!/usr/bin/env python3
"""Runs the actual private-chat-protection preferences store with host-side Android stubs."""

import argparse
import json
import os
from pathlib import Path
import shutil
import subprocess
import tempfile


STUBS = {
    "android/content/SharedPreferences.java": """
package android.content;
import java.util.HashMap;
import java.util.Map;

public final class SharedPreferences {
    private final Map<String, String> values = new HashMap<>();
    public String getString(String key, String fallback) { return values.getOrDefault(key, fallback); }
    public Editor edit() { return new Editor(); }

    public final class Editor {
        private final Map<String, String> changes = new HashMap<>();
        public Editor putString(String key, String value) { changes.put(key, value); return this; }
        public Editor remove(String key) { return putString(key, null); }
        public boolean commit() {
            for (var entry : changes.entrySet()) {
                if (entry.getValue() == null) values.remove(entry.getKey());
                else values.put(entry.getKey(), entry.getValue());
            }
            return true;
        }
    }
}
""",
    "android/os/Build.java": """
package android.os;
public final class Build { public static final class VERSION { public static final int SDK_INT = 23; } }
""",
    "android/os/SystemClock.java": """
package android.os;
public final class SystemClock { public static long elapsedRealtimeNanos() { return 1L; } }
""",
    "android/icu/text/Normalizer2.java": """
package android.icu.text;
public final class Normalizer2 {
    public static Normalizer2 getNFKCCasefoldInstance() { throw new AssertionError("API 23 fixture"); }
    public String normalize(CharSequence value) { throw new AssertionError("API 23 fixture"); }
}
""",
    "org/json/JSONException.java": """
package org.json;
public class JSONException extends Exception { public JSONException(String message) { super(message); } }
""",
    "org/json/JSONObject.java": """
package org.json;
import com.google.gson.*;

public final class JSONObject {
    final JsonObject data;
    public JSONObject() { this(new JsonObject()); }
    public JSONObject(String input) throws JSONException { this(JsonParser.parseString(input).getAsJsonObject()); }
    JSONObject(JsonObject data) { this.data = data; }
    public JSONObject put(String key, String value) throws JSONException { data.addProperty(key, value); return this; }
    public JSONObject put(String key, long value) throws JSONException { data.addProperty(key, value); return this; }
    public JSONObject put(String key, boolean value) throws JSONException { data.addProperty(key, value); return this; }
    public JSONObject put(String key, JSONArray value) throws JSONException { data.add(key, value.data); return this; }
    public long getLong(String key) { return data.get(key).getAsLong(); }
    public long optLong(String key) { return data.has(key) ? getLong(key) : 0L; }
    public int getInt(String key) { return data.get(key).getAsInt(); }
    public String getString(String key) { return data.get(key).getAsString(); }
    public boolean getBoolean(String key) { return data.get(key).getAsBoolean(); }
    public JSONArray getJSONArray(String key) { return new JSONArray(data.getAsJsonArray(key)); }
    @Override public String toString() { return data.toString(); }
}
""",
    "org/json/JSONArray.java": """
package org.json;
import com.google.gson.*;

public final class JSONArray {
    final JsonArray data;
    public JSONArray() { this(new JsonArray()); }
    public JSONArray(String input) throws JSONException { this(JsonParser.parseString(input).getAsJsonArray()); }
    JSONArray(JsonArray data) { this.data = data; }
    public JSONArray put(JSONObject value) { data.add(value.data); return this; }
    public JSONArray put(long value) { data.add(value); return this; }
    public int length() { return data.size(); }
    public long getLong(int index) { return data.get(index).getAsLong(); }
    public JSONObject getJSONObject(int index) { return new JSONObject(data.get(index).getAsJsonObject()); }
}
""",
    "org/telegram/tgnet/ConnectionsManager.java": """
package org.telegram.tgnet;
public final class ConnectionsManager {
    public static ConnectionsManager getInstanceIfCreated(int account) { return new ConnectionsManager(); }
    public int getCurrentTime() { return (int) (System.currentTimeMillis() / 1000L); }
}
""",
    "org/telegram/messenger/ProtectionStoreStubs.java": """
package org.telegram.messenger;
import android.content.SharedPreferences;
import java.util.HashMap;
import java.util.Map;

final class UserConfig {
    static final int MAX_ACCOUNT_COUNT = 30;
    static final UserConfig[] accounts = new UserConfig[MAX_ACCOUNT_COUNT];
    final long owner, session;
    UserConfig(long owner, long session) { this.owner = owner; this.session = session; }
    static boolean isAccountActivated(int account) { return accounts[account] != null; }
    static UserConfig getInstance(int account) { return accounts[account]; }
    long getClientUserId() { return owner; }
    long getLocalDataSession(long requestedOwner) { return requestedOwner == owner ? session : 0L; }
}

final class WegramLocal {
    private static final Map<Long, SharedPreferences> data = new HashMap<>();
    static SharedPreferences settings(String section, long owner) {
        return data.computeIfAbsent(owner, ignored -> new SharedPreferences());
    }
}

final class Utilities {
    interface Callback<T> { void run(T value); }
    static final Queue globalQueue = new Queue();
    static final class Queue { void postRunnable(Runnable run) { run.run(); } }
}

final class AndroidUtilities { static void runOnUIThread(Runnable run) { run.run(); } }

final class NotificationCenter {
    static final int wegramPrivateChatProtectionHistoryChanged = 1;
    static NotificationCenter getInstance(int account) { return new NotificationCenter(); }
    void postNotificationName(int id) {}
}

final class WegramPrivateChatProtection { static void onPolicyChanged(int account) {} }
""",
}


HARNESS = """
package org.telegram.messenger;

import static org.telegram.messenger.WegramPrivateChatProtectionStore.*;
import java.util.Collections;

public final class ProtectionStoreHarness {
    private static final long OWNER = 1001L;
    private static final long OTHER_OWNER = 1029L;
    private static final long PEER = 78001L;
    private static final int NOW = (int) (System.currentTimeMillis() / 1000L);
    private static Match rule;
    private static long revision;
    private static int checks;

    private static void check(boolean condition, String context) {
        if (!condition) throw new AssertionError(context);
        checks++;
    }

    private static HistoryEntry entry(int message, Status status, long attempt) {
        return new HistoryEntry(PEER, message, NOW, "Legacy Partner", "example_user",
                Action.DELETE_MESSAGES, rule, status, attempt);
    }

    private static boolean reserve(int slot, long owner, long session, long version, HistoryEntry entry) {
        boolean[] accepted = new boolean[1];
        begin(slot, owner, session, version, entry, success -> accepted[0] = success);
        return accepted[0];
    }

    private static Snapshot reload(int slot, long owner, long session) {
        invalidate(slot);
        return readForProcessing(slot, owner, session);
    }

    public static void main(String[] args) {
        UserConfig.accounts[0] = new UserConfig(OWNER, 100L);
        UserConfig.accounts[29] = new UserConfig(OTHER_OWNER, 500L);
        WegramLocal.settings(SECTION, OWNER).edit().putString("receipts", args[0].replace("TIMESTAMP", String.valueOf(NOW))).commit();
        Snapshot older = reload(0, OWNER, 100L);
        check(older != null && older.history.size() == 2 && older.todaySuccessCount() == 1, "legacy array and daily stats");
        check(older.wasHandledSuccessfully(PEER, 1) && !older.blocksAttempt(PEER, 2), "legacy success and failed retry");
        check(reload(29, OTHER_OWNER, 500L).history.isEmpty(), "legacy history stays with owner");
        save(0, OWNER, 100L, older.revision,
                new Settings(true, Action.DELETE_MESSAGES, false, "word", "", Collections.emptySet()),
                result -> {
                    check(result.error == null, "policy save");
                    rule = result.snapshot.match("W o r d", "", "");
                    revision = result.snapshot.revision;
                });
        check(rule != null, "match from stored policy");
        check(!reserve(0, OWNER, 100L, revision, entry(1, Status.PENDING, 50L)), "legacy success cannot repeat");
        check(reserve(0, OWNER, 100L, revision, entry(2, Status.PENDING, 51L)), "legacy failure can retry");
        check(!reserve(0, OWNER, 100L, revision, entry(2, Status.PENDING, 52L)), "concurrent reservation rejected");
        record(0, OWNER, 100L, entry(2, Status.SUCCESS, 50L));
        record(29, OTHER_OWNER, 500L, entry(2, Status.SUCCESS, 51L));
        check(cached(0).todaySuccessCount() == 1, "stale attempt and wrong account cannot complete");
        record(0, OWNER, 100L, entry(2, Status.SUCCESS, 51L));
        record(0, OWNER, 100L, entry(2, Status.SUCCESS, 51L));
        check(reload(0, OWNER, 100L).todaySuccessCount() == 2, "terminal completion counted once across reload");

        for (int message = 3; message <= 505; message++) {
            check(reserve(0, OWNER, 100L, revision, entry(message, Status.PENDING, message)), "reserve " + message);
            record(0, OWNER, 100L, entry(message, Status.SUCCESS, message));
        }
        Snapshot full = reload(0, OWNER, 100L);
        check(full.history.size() == MAX_HISTORY && full.history.get(0).messageId == 505, "most recent 500 receipts");
        check(full.todaySuccessCount() == 505, "daily total persists after eviction");

        check(reserve(0, OWNER, 100L, revision, entry(506, Status.PENDING, 506L)), "pending before clear");
        clearHistory(0, OWNER, 100L, done -> check(done, "history clear persisted"));
        record(0, OWNER, 100L, entry(506, Status.SUCCESS, 506L));
        Snapshot cleared = reload(0, OWNER, 100L);
        check(cleared.history.isEmpty() && cleared.todaySuccessCount() == 0, "clear removes visible entries and count");
        check(cleared.blocksAttempt(PEER, 506), "clear preserves dedupe on already submitted requests");
        check(!WegramLocal.settings(SECTION, OWNER).getString("receipts", "").contains("Legacy Partner"),
                "clear scrubs stored names");
        check(reload(29, OTHER_OWNER, 500L).todaySuccessCount() == 0, "daily stats stay with owner");
        UserConfig.accounts[0] = new UserConfig(OTHER_OWNER, 501L);
        check(!reserve(0, OWNER, 100L, revision, entry(507, Status.PENDING, 507L)), "retired login cannot reserve");
        check(reload(0, OTHER_OWNER, 501L).history.isEmpty(), "reused slot does not expose previous account");
        System.out.println("PASS " + checks + " protection-store assertions");
    }
}
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jdk", type=Path, required=True)
    parser.add_argument("--gson", type=Path, required=True)
    parser.add_argument("--re2j", type=Path, required=True)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    store = root / "TMessagesProj/src/main/java/org/telegram/messenger/WegramPrivateChatProtectionStore.java"
    legacy_entry = {
        "user_id": 78001, "date": 0, "display_name": "Legacy Partner", "username": "example_user",
        "action": "DELETE_MESSAGES", "visible": True, "target": "NAME", "line": 1,
        "regex": False, "rule": "word",
    }
    legacy = json.dumps([
        dict(legacy_entry, message_id=1, status="SUCCESS"),
        dict(legacy_entry, message_id=2, status="FAILED"),
    ]).replace('"date": 0', '"date": TIMESTAMP')
    with tempfile.TemporaryDirectory(prefix="wg-protection-", dir=root) as folder:
        classes = Path(folder)
        sources = []
        for filename, content in {**STUBS,
            "org/telegram/messenger/ProtectionStoreHarness.java": HARNESS
        }.items():
            file = classes / filename
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(content, encoding="utf-8")
            sources.append(file)
        jdk = args.jdk.resolve()
        gson, re2j = classes / "gson.jar", classes / "re2j.jar"
        shutil.copyfile(args.gson, gson)
        shutil.copyfile(args.re2j, re2j)
        classpath = os.pathsep.join(map(str, (classes, gson, re2j)))
        compiled = subprocess.run([jdk / "bin/javac", "-encoding", "UTF-8", "-cp", classpath, "-d", classes,
                                   store, *sources], capture_output=True)
        if compiled.returncode:
            raise SystemExit(compiled.stderr.decode(errors="replace"))
        subprocess.run([jdk / "bin/java", "-cp", classpath,
                        "org.telegram.messenger.ProtectionStoreHarness", legacy], check=True)


if __name__ == "__main__":
    main()
