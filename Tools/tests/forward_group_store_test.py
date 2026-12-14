"""Run ForwardGroupStore on a host JVM with Android storage, queues and JSON test doubles."""

from argparse import ArgumentParser
from pathlib import Path
from subprocess import run
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parents[2]
STORE = ROOT / "TMessagesProj/src/main/java/org/telegram/ui/ForwardGroupStore.java"

STUBS = {
    "android/content/SharedPreferences.java": """package android.content;
import java.util.*;
public final class SharedPreferences {
    private final Map<String, Object> memory = new HashMap<>(), disk = new HashMap<>();
    public int failures;
    public Runnable committing;
    public boolean throwBeforeCommit;
    public Map<String, ?> getAll() { return new HashMap<>(memory); }
    public Map<String, ?> onDisk() { return new HashMap<>(disk); }
    public boolean contains(String key) { return memory.containsKey(key); }
    public Editor edit() { return new Editor(); }
    public final class Editor {
        private final Map<String, Object> changed = new HashMap<>();
        public Editor putString(String key, String value) { changed.put(key, value); return this; }
        public Editor putStringSet(String key, Set<String> value) { changed.put(key, value); return this; }
        public Editor putInt(String key, int value) { changed.put(key, value); return this; }
        public Editor putLong(String key, long value) { changed.put(key, value); return this; }
        public Editor putFloat(String key, float value) { changed.put(key, value); return this; }
        public Editor putBoolean(String key, boolean value) { changed.put(key, value); return this; }
        public Editor remove(String key) { changed.put(key, null); return this; }
        public boolean commit() {
            if (throwBeforeCommit) {
                throwBeforeCommit = false;
                throw new IllegalStateException("test rollback exception");
            }
            changed.forEach((key, value) -> { if (value == null) memory.remove(key); else memory.put(key, value); });
            if (committing != null) { Runnable hook = committing; committing = null; hook.run(); }
            if (failures > 0) { failures--; return false; }
            disk.clear();
            disk.putAll(memory);
            return true;
        }
    }
}""",
    "android/text/TextUtils.java": """package android.text;
public final class TextUtils { public static boolean isEmpty(CharSequence value) { return value == null || value.length() == 0; } }
""",
    "org/json/JSONException.java": """package org.json; public final class JSONException extends Exception {}""",
    "org/json/JSONArray.java": """package org.json;
import java.util.*;
public final class JSONArray {
    static final Map<String, List<Object>> records = new HashMap<>();
    final List<Object> values;
    public JSONArray() { values = new ArrayList<>(); }
    public JSONArray(String token) throws JSONException {
        if (!records.containsKey(token)) throw new JSONException();
        values = new ArrayList<>(records.get(token));
    }
    public JSONArray put(Object value) { values.add(value); return this; }
    public int length() { return values.size(); }
    public Object opt(int index) { return index >= 0 && index < values.size() ? values.get(index) : null; }
    public JSONArray optJSONArray(int index) { return opt(index) instanceof JSONArray row ? row : null; }
    public String optString(int index, String fallback) { return opt(index) instanceof String s ? s : fallback; }
    @Override public String toString() {
        String token = values.toString();
        records.put(token, new ArrayList<>(values));
        return token;
    }
}""",
    "org/json/JSONObject.java": """package org.json;
import java.util.*;
public final class JSONObject {
    static final Map<String, Map<String, Object>> records = new HashMap<>();
    final Map<String, Object> values;
    public JSONObject() { values = new LinkedHashMap<>(); }
    public JSONObject(String token) throws JSONException {
        if (!records.containsKey(token)) throw new JSONException();
        values = new LinkedHashMap<>(records.get(token));
    }
    public JSONObject put(String key, Object value) throws JSONException { values.put(key, value); return this; }
    public Object opt(String key) { return values.get(key); }
    public JSONArray optJSONArray(String key) { return opt(key) instanceof JSONArray rows ? rows : null; }
    @Override public String toString() {
        String token = values.toString();
        records.put(token, new LinkedHashMap<>(values));
        return token;
    }
}""",
    "org/telegram/tgnet/TLRPC.java": """package org.telegram.tgnet;
public final class TLRPC {
    public static class Chat {}
    public static class User {}
    public static class EncryptedChat { public long user_id; }
    public static class TL_forumTopic { public String title; }
}""",
    "org/telegram/messenger/MessagesStorage.java": """package org.telegram.messenger;
public final class MessagesStorage {
    public static final class TopicKey {
        public long dialogId, topicId;
        private TopicKey(long dialogId, long topicId) { this.dialogId = dialogId; this.topicId = topicId; }
        public static TopicKey of(long dialogId, long topicId) { return new TopicKey(dialogId, topicId); }
        @Override public boolean equals(Object obj) {
            return obj instanceof TopicKey other && dialogId == other.dialogId && topicId == other.topicId;
        }
        @Override public int hashCode() { return java.util.Objects.hash(dialogId, topicId); }
    }
}""",
    "org/telegram/messenger/MessagesController.java": """package org.telegram.messenger;
import org.telegram.tgnet.TLRPC;
public final class MessagesController {
    public static MessagesController getInstance(int account) { return new MessagesController(); }
    public TLRPC.Chat getChat(long id) { return null; }
    public TLRPC.User getUser(long id) { return null; }
    public TLRPC.EncryptedChat getEncryptedChat(long id) { return null; }
    public MessagesController getTopicsController() { return this; }
    public TLRPC.TL_forumTopic findTopic(long dialog, long topic) { return null; }
}""",
    "org/telegram/messenger/DialogObject.java": """package org.telegram.messenger;
public final class DialogObject {
    public static boolean isChatDialog(long id) { return id < 0; }
    public static boolean isEncryptedDialog(long id) { return false; }
    public static long getEncryptedChatId(long id) { return id; }
}""",
    "org/telegram/messenger/UserObject.java": """package org.telegram.messenger;
import org.telegram.tgnet.TLRPC;
public final class UserObject { public static String getUserName(TLRPC.User user) { return "Test"; } }
""",
    "org/telegram/messenger/UserConfig.java": """package org.telegram.messenger;
public final class UserConfig {
    public static int selectedAccount;
    public static final UserConfig[] accounts = {new UserConfig(111), new UserConfig(222)};
    public final long owner;
    public String session = "original";
    private UserConfig(long owner) { this.owner = owner; }
    public static UserConfig getInstance(int account) { return accounts[account]; }
    public String getNotificationSessionId() { return session; }
}""",
    "org/telegram/messenger/WegramLocal.java": """package org.telegram.messenger;
import android.content.SharedPreferences;
import java.util.*;
import org.telegram.tgnet.TLRPC;
public final class WegramLocal {
    private static final Map<Long, SharedPreferences> data = new HashMap<>();
    public static long owner(int account) { return UserConfig.getInstance(account).owner; }
    public static SharedPreferences settings(String section, long owner) {
        if (!section.equals("targets")) throw new AssertionError(section);
        return data.computeIfAbsent(owner, id -> new SharedPreferences());
    }
    public static String title(int account, TLRPC.Chat chat) { return "Test"; }
}""",
    "org/telegram/messenger/Utilities.java": """package org.telegram.messenger;
import java.util.*;
public final class Utilities {
    public interface Callback<T> { void run(T value); }
    public static final Queue globalQueue = new Queue();
    public static final class Queue {
        private final ArrayDeque<Runnable> tasks = new ArrayDeque<>();
        public void postRunnable(Runnable task) { tasks.add(task); }
        public void drain() { while (!tasks.isEmpty()) tasks.remove().run(); }
    }
}""",
    "org/telegram/messenger/AndroidUtilities.java": """package org.telegram.messenger;
public final class AndroidUtilities {
    public static final Utilities.Queue ui = new Utilities.Queue();
    public static void runOnUIThread(Runnable task) { ui.postRunnable(task); }
}""",
    "org/telegram/messenger/FileLog.java": """package org.telegram.messenger;
public final class FileLog { public static void e(String ignored) {} }
""",
}

TEST = """package org.telegram.ui;
import java.util.*;
import java.util.function.Consumer;
import android.content.SharedPreferences;
import org.json.JSONArray;
import org.json.JSONObject;
import org.telegram.messenger.AndroidUtilities;
import org.telegram.messenger.MessagesStorage.TopicKey;
import org.telegram.messenger.UserConfig;
import org.telegram.messenger.Utilities;
import org.telegram.messenger.WegramLocal;
import org.telegram.ui.ForwardGroupStore.WriteResult;
public final class ForwardGroupStoreTest {
    private static int cases;

    private static void check(boolean result, String name) {
        cases++;
        if (!result) throw new AssertionError(name);
    }

    private static List<TopicKey> targets(int count) {
        List<TopicKey> selected = new ArrayList<>();
        for (long n = 1; n <= count; n++) selected.add(TopicKey.of(-n, 88));
        return selected;
    }

    private static String id(int n) { return new UUID(0, n).toString(); }

    private static String legacyEntry(String name, List<TopicKey> peers) throws Exception {
        JSONArray rows = new JSONArray();
        for (TopicKey key : peers) rows.put(new JSONArray().put(key.dialogId).put(key.topicId));
        return new JSONObject().put("name", name).put("targets", rows).toString();
    }

    private static void write(Consumer<Utilities.Callback<WriteResult>> request, WriteResult expected) {
        List<WriteResult> results = new ArrayList<>();
        request.accept(results::add);
        check(results.isEmpty(), "no inline completion on UI");
        Utilities.globalQueue.drain();
        check(results.isEmpty(), "deliver completion on the UI queue");
        AndroidUtilities.ui.drain();
        check(results.equals(List.of(expected)), "observed " + results + " expected " + expected);
    }

    public static void main(String[] args) throws Exception {
        ForwardGroupStore store = new ForwardGroupStore(0);
        ForwardGroupStore reader = new ForwardGroupStore(0);
        SharedPreferences preferences = WegramLocal.settings("targets", 111);
        String original = id(1), additional = id(2), rejected = id(3);
        long peer = 9_007_199_254_740_997L;
        preferences.edit().putString(original, legacyEntry("Previous", List.of(TopicKey.of(peer, 0), TopicKey.of(peer, 0),
                TopicKey.of(-42, 3), TopicKey.of(-42, 4)))).commit();
        check(reader.get(original).targets.equals(List.of(TopicKey.of(peer, 0), TopicKey.of(-42, 3), TopicKey.of(-42, 4))),
                "legacy entries deduplicate each peer/topic and preserve 64-bit identities");
        Map<String, ?> confirmed = preferences.onDisk();
        List<TopicKey> selected = targets(3);
        List<WriteResult> results = new ArrayList<>();
        store.update(original, "Current", selected, results::add);
        selected.get(0).dialogId = -900;
        selected.clear();
        check(store.isWriting() && reader.get(original).name.equals("Previous") && confirmed.equals(preferences.onDisk()),
                "save returns without writing on UI, before the worker starts");
        preferences.committing = () -> check(reader.get(original).name.equals("Previous"),
                "a second fragment sees the confirmed data while commit edits the in-memory map");
        Utilities.globalQueue.drain();
        check(results.isEmpty() && store.isWriting(), "completion still waiting on UI queue");
        AndroidUtilities.ui.drain();
        check(!store.isWriting() && results.equals(List.of(WriteResult.SAVED)) && reader.get(original).targets.equals(targets(3)),
                "completion releases action guard and saves the copied selection");

        write(callback -> store.save(additional, "cURRENT", targets(1), callback), WriteResult.DUPLICATE);
        write(callback -> store.save(additional, "Next", targets(1), callback), WriteResult.SAVED);
        write(callback -> store.reorder(List.of(additional, original), callback), WriteResult.SAVED);
        check(reader.list().get(0).id.equals(additional), "explicit group order stays visible");
        confirmed = preferences.onDisk();
        preferences.failures = 1;
        write(callback -> store.reorder(List.of(original, additional), callback), WriteResult.STORAGE_ERROR);
        check(confirmed.equals(preferences.getAll()) && confirmed.equals(preferences.onDisk()), "failed reorder rolls back exactly");

        preferences.failures = 1;
        preferences.committing = () -> preferences.throwBeforeCommit = true;
        write(callback -> store.remove(original, callback), WriteResult.STORAGE_ERROR);
        check(reader.get(original) != null && confirmed.equals(preferences.onDisk()) && !confirmed.equals(preferences.getAll()),
                "failed delete and failed rollback still expose the last confirmed state");
        write(callback -> store.update(additional, "After error", targets(1), callback), WriteResult.SAVED);
        check(reader.list().get(0).id.equals(additional) && reader.get(original) != null && preferences.getAll().equals(preferences.onDisk()),
                "next write repairs every tentative key before persisting new work");

        var incoming = List.of(new ForwardGroupStore.Group(original, "Remote", targets(1)),
                new ForwardGroupStore.Group(id(10), "After error", targets(1)),
                new ForwardGroupStore.Group(id(11), "New group", targets(2)));
        check(store.mergeForSync(incoming, true) && store.get(id(11)) == null, "merge preview is read only");
        check(store.mergeForSync(incoming, false) && store.mergeForSync(incoming, false), "repeatable merge");
        check(!store.get(original).name.equals("Remote") && store.get(id(10)) == null
                && store.get(id(11)).targets.size() == 2 && store.list().size() == 3, "local IDs and names win");
        results.clear();
        store.save(rejected, "Old session", targets(1), results::add);
        UserConfig.selectedAccount = 1;
        Utilities.globalQueue.drain();
        AndroidUtilities.ui.drain();
        check(results.equals(List.of(WriteResult.STALE)) && !preferences.contains(rejected), "account switch cancels queued work");
        ForwardGroupStore other = new ForwardGroupStore(1);
        write(callback -> other.save(original, "Other owner", targets(1), callback), WriteResult.SAVED);
        check(other.get(original).name.equals("Other owner") && reader.get(original) == null, "other owner can reuse same group id independently");
        UserConfig.selectedAccount = 0;
        results.clear();
        store.save(rejected, "Queued", targets(1), results::add);
        UserConfig.getInstance(0).session = "new login, same owner";
        Utilities.globalQueue.drain();
        AndroidUtilities.ui.drain();
        check(results.equals(List.of(WriteResult.STALE)) && !preferences.contains(rejected), "same owner relogin invalidates old write");

        ForwardGroupStore active = new ForwardGroupStore(0);
        write(callback -> active.save(rejected, "Too many", targets(251), callback), WriteResult.CAPACITY_LIMIT);
        check(!preferences.contains(rejected), "over-limit request creates no tentative data");
        for (int n = 3; n <= 101; n++) preferences.edit().putString(id(n), legacyEntry("Old group " + n, targets(1))).commit();
        preferences.edit().putString(original, legacyEntry("Long group", targets(253))).commit();
        check(active.list().size() == 101 && active.get(original).targets.size() == 253, "legacy over-limit values remain readable");
        write(callback -> active.save(id(102), "Too many groups", targets(1), callback), WriteResult.CAPACITY_LIMIT);
        write(callback -> active.update(original, "Existing", targets(254), callback), WriteResult.CAPACITY_LIMIT);
        write(callback -> active.update(original, "Existing", targets(252), callback), WriteResult.SAVED);
        check(active.get(original).targets.size() == 252, "can reduce an over-limit legacy group without truncating it");
        write(callback -> active.remove(id(101), callback), WriteResult.SAVED);
        write(callback -> active.remove(id(100), callback), WriteResult.SAVED);
        write(callback -> active.save(id(102), "Back within capacity", targets(1), callback), WriteResult.SAVED);
        check(active.list().size() == 100, "deleting groups recovers capacity");
        System.out.println("PASS " + cases + " target-group queue, rollback, identity, capacity and compatibility assertions (host doubles).");
    }
}"""


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--jdk", type=Path, required=True)
    args = parser.parse_args()
    suffix = ".exe" if (args.jdk / "bin/javac.exe").exists() else ""
    with TemporaryDirectory(prefix="wegram-forward-groups-") as directory:
        temp = Path(directory)
        output = temp / "classes"
        files = STUBS | {
            "org/telegram/ui/ForwardGroupStore.java": STORE.read_text(encoding="utf-8"),
            "org/telegram/ui/ForwardGroupStoreTest.java": TEST,
        }
        for relative_path, contents in files.items():
            path = temp / relative_path
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(contents, encoding="utf-8")
        run([args.jdk / "bin" / ("javac" + suffix), "-encoding", "UTF-8", "-d", output,
             *(temp.rglob("*.java"))], check=True)
        run([args.jdk / "bin" / ("java" + suffix), "-cp", output, "org.telegram.ui.ForwardGroupStoreTest"], check=True)


if __name__ == "__main__":
    main()
