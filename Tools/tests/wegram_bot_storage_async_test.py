"""Exercise the production mini-app storage queue with controllable worker and UI executors.

The host has no Android Keystore. Shared in-memory stores stand in for device files,
and the JSON double accepts only this fixture's simple scalar fields.
"""

import argparse
from pathlib import Path
import subprocess
import tempfile


JAVA = Path(__file__).resolve().parents[2] / "TMessagesProj/src/main/java/org/telegram"
STUBS = {
    "android/util/Pair.java": """
package android.util;
public class Pair<A,B> {
    public final A first;
    public final B second;
    public Pair(A first, B second) { this.first=first; this.second=second; }
}
""",
    "org/telegram/messenger/UserConfig.java": """
package org.telegram.messenger;
public class UserConfig {
    public static final int MAX_ACCOUNT_COUNT = 30;
    private static final UserConfig[] slots = new UserConfig[MAX_ACCOUNT_COUNT];
    public static UserConfig getInstance(int account) { return slots[account]; }
    public static void login(int account, long owner) {
        UserConfig prev = slots[account];
        slots[account] = new UserConfig(owner, prev == null ? 1 : prev.generation + 1);
    }
    private final long owner, generation;
    private UserConfig(long owner, long generation) { this.owner=owner; this.generation=generation; }
    public long getClientUserId() { return owner; }
    public long getLocalDataSession(long id) { return owner == id ? generation : 0; }
}
""",
    "org/telegram/messenger/AndroidUtilities.java": """
package org.telegram.messenger;
public class AndroidUtilities {
    public static void runOnUIThread(Runnable task) {
        throw new AssertionError("Use the injected UI executor");
    }
}
""",
    "org/json/JSONException.java": """
package org.json;
public class JSONException extends RuntimeException {}
""",
    "org/json/JSONObject.java": r'''
package org.json;
import java.util.*;
public class JSONObject {
    public static final Object NULL = new Object();
    private final Map<String,Object> data = new LinkedHashMap<>();
    public JSONObject() {}
    public JSONObject(String raw) {
        raw = raw.trim();
        if (!raw.startsWith("{") || !raw.endsWith("}")) throw new JSONException();
        raw = raw.substring(1, raw.length()-1).trim();
        if (raw.isEmpty()) return;
        for (String entry : raw.split(",")) {
            String[] pair = entry.split(":", 2);
            String value = pair[1].trim();
            put(unquote(pair[0].trim()), value.equals("null") ? NULL :
                    value.startsWith("\"") ? unquote(value) : Boolean.valueOf(value));
        }
    }
    private static String unquote(String s) { return s.substring(1, s.length()-1); }
    public JSONObject put(String key, Object value) {
        if (value == null) data.remove(key); else data.put(key, value);
        return this;
    }
    public boolean has(String key) { return data.containsKey(key); }
    public String getString(String key) {
        if (!has(key)) throw new JSONException();
        return optString(key);
    }
    public String optString(String key) { return String.valueOf(data.getOrDefault(key, "")); }
    public String toString() {
        var out = new StringJoiner(",", "{", "}");
        data.forEach((k,v) -> out.add("\""+k+"\":"+(v == NULL ? "null" : v instanceof String ? "\""+v+"\"" : v)));
        return out.toString();
    }
}
''',
    "org/telegram/ui/bots/BotStorage.java": """
package org.telegram.ui.bots;
import android.util.Pair;
import java.util.*;
public class BotStorage {
    public final int account;
    public final long user_id, bot_id;
    public final boolean secured;
    static class StorageConfig { String storage_id; long user_id; }
    static class File {
        String value;
        boolean failClear;
        int operations;
    }
    private final File file;
    BotStorage(int account, long owner, long bot, boolean secured, File file) {
        this.account=account; this.user_id=owner; this.bot_id=bot; this.secured=secured; this.file=file;
    }
    private void io() {
        QueueTest.check(QueueTest.inWorker, "storage I/O on UI");
        file.operations++;
    }
    public void setKey(String key, String value) {
        io();
        QueueTest.check(key.equals("foo"), "wrong key");
        file.value = value;
    }
    public Pair<String,Boolean> getKey(String key) {
        io();
        QueueTest.check(key.equals("foo"), "wrong key");
        return new Pair<>(file.value, secured && file.value == null);
    }
    public void clear() {
        io();
        if (file.failClear) throw new IllegalStateException("STORAGE_UNAVAILABLE");
        file.value = null;
    }
    public List<StorageConfig> getStoragesWithKey(String key) {
        io();
        QueueTest.check(secured && key.equals("foo"), "wrong restore scope");
        var entry = new StorageConfig();
        entry.storage_id = "copy";
        entry.user_id = user_id;
        return List.of(entry);
    }
    public void restoreFrom(String id) {
        io();
        QueueTest.check(secured && id.equals("copy"), "wrong restore source");
        if (file.value != null) throw new IllegalStateException("STORAGE_NOT_EMPTY");
        file.value = "restored";
    }
}
""",
}


HARNESS = r'''
package org.telegram.ui.bots;
import java.util.*;
import java.util.function.Consumer;
import org.json.JSONObject;
import org.telegram.messenger.LocalAccountSession;
import org.telegram.messenger.UserConfig;

public class QueueTest {
    static final ArrayDeque<Runnable> work = new ArrayDeque<>(), ui = new ArrayDeque<>();
    static final BotStorageQueue queue = new BotStorageQueue(work::addLast, ui::addLast);
    static int checks;
    static boolean inWorker;

    static void check(boolean ok, String message) {
        if (!ok) throw new AssertionError(message);
        checks++;
    }
    static void step() {
        inWorker = true;
        try { work.removeFirst().run(); } finally { inWorker = false; }
    }
    static void drain() {
        for (int i = 0; i < 1000; i++) {
            if (!work.isEmpty()) step();
            else if (!ui.isEmpty()) ui.removeFirst().run();
            else return;
        }
        throw new AssertionError("queue never became idle");
    }
    static class Page implements BotStorageQueue.Client {
        final LocalAccountSession login;
        final BotStorage storage;
        final List<String> ids = new ArrayList<>();
        final Map<String,JSONObject> responses = new HashMap<>();
        Consumer<String> selection;
        boolean valid = true;
        Page(int account, long bot, boolean secured, BotStorage.File file) {
            login = LocalAccountSession.capture(account);
            storage = new BotStorage(account, login.owner(), bot, secured, file);
        }
        public boolean isCurrent() {
            check(!inWorker, "document check on worker");
            return valid;
        }
        public void reply(String event, String json) {
            check(!inWorker && valid && login.isCurrent(), "stale or off-UI reply");
            var data = new JSONObject(json);
            String id = data.getString("req_id");
            check(!responses.containsKey(id), "duplicate reply for " + id);
            ids.add(id);
            responses.put(id, data.put("event", event));
        }
        public void choose(List<BotStorage.StorageConfig> entries, Consumer<String> chosen) {
            check(!inWorker && valid && login.isCurrent(), "stale or off-UI picker");
            check(entries.size() == 1 && entries.get(0).user_id == login.owner(), "wrong owner in picker");
            selection = chosen;
        }
        void request(String op, String id) {
            var json = new JSONObject().put("req_id", id).put("key", "foo").put("value", "value"+id);
            queue.submit(this, login, storage, "web_app_"+(storage.secured?"secure":"device")+"_storage_"+op, json.toString());
        }
        JSONObject expect(String id, String event) {
            var data = responses.get(id);
            check(data != null && data.getString("event").equals(event), "missing or wrong event " + id + " " + data);
            return data;
        }
    }

    static void ordinary() {
        var file = new BotStorage.File();
        var a = new Page(29, 44, false, file);
        var b = new Page(29, 44, false, file);
        a.request("save_key", "a");
        b.request("get_key", "b");
        a.request("clear", "c");
        b.request("get_key", "d");
        check(file.operations == 0 && a.ids.isEmpty() && b.ids.isEmpty(), "bridge caller blocked on storage");
        drain();
        a.expect("a", "device_storage_key_saved");
        check(b.expect("b","device_storage_key_received").getString("value").equals("valuea"), "read overtook write");
        a.expect("c", "device_storage_cleared");
        check(!"valuea".equals(b.expect("d","device_storage_key_received").optString("value")), "read overtook clear");
        check(a.ids.equals(List.of("a","c")) && b.ids.equals(List.of("b","d")), "same-store FIFO");
        check(file.operations == 4 && file.value == null, "duplicate I/O or clear lost");
    }

    static void restoreBarrier() {
        var shared = new BotStorage.File();
        var a = new Page(29,44,true,shared);
        var b = new Page(29,44,true,shared);
        var otherAccount = new Page(0,44,true,new BotStorage.File());
        var otherBot = new Page(29,55,true,new BotStorage.File());
        var otherArea = new Page(29,44,false,new BotStorage.File());
        a.request("get_key","probe");
        a.request("restore_key","restore");
        b.request("get_key","behind");
        otherAccount.request("save_key","account");
        otherBot.request("save_key","bot");
        otherArea.request("save_key","area");
        drain();
        check(a.expect("probe","secure_storage_key_received").getString("can_restore").equals("true"), "restore flag");
        check(a.selection != null && b.ids.isEmpty() && shared.operations == 2, "read passed restore prompt");
        otherAccount.expect("account","secure_storage_key_saved");
        otherBot.expect("bot","secure_storage_key_saved");
        otherArea.expect("area","device_storage_key_saved");
        a.selection.accept("copy");
        drain();
        check(a.expect("restore","secure_storage_key_restored").getString("value").equals("restored"), "restored result");
        check(b.expect("behind","secure_storage_key_received").getString("value").equals("restored"), "restore order");
        shared.failClear = true;
        b.request("clear","failure");
        b.request("get_key","after");
        drain();
        check(b.expect("failure","secure_storage_failed").has("error"), "failure response");
        check(b.expect("after","secure_storage_key_received").getString("value").equals("restored"), "failure stalled queue");
    }

    static void cancelRestore() {
        var shared = new BotStorage.File();
        var a = new Page(29,44,true,shared);
        var b = new Page(29,44,true,shared);
        a.request("restore_key","r1");
        b.request("get_key","afterCancel");
        drain();
        a.selection.accept(null);
        drain();
        check(a.expect("r1","secure_storage_failed").getString("error").equals("RESTORE_CANCELLED"), "cancel result");
        b.expect("afterCancel","secure_storage_key_received");
        a.request("restore_key","r2");
        a.request("save_key","dropped");
        b.request("get_key","released");
        drain();
        var late = a.selection;
        queue.cancel(a);
        drain();
        b.expect("released","secure_storage_key_received");
        int count = shared.operations;
        late.accept("copy");
        drain();
        check(a.ids.equals(List.of("r1")) && count == shared.operations && shared.value == null, "late restore or cancelled write");
    }

    static void lifecycle() {
        var file = new BotStorage.File();
        var closed = new Page(29,44,false,file);
        closed.request("save_key","queued");
        queue.cancel(closed);
        drain();
        check(closed.ids.isEmpty() && file.operations == 0, "cancel before worker");
        var navigated = new Page(29,44,false,file);
        navigated.request("get_key","navigated");
        step();
        navigated.valid = false;
        drain();
        check(navigated.ids.isEmpty(), "navigation delivered old result");
        var inFlight = new Page(29,44,false,file);
        inFlight.request("get_key","done");
        step();
        queue.cancel(inFlight);
        drain();
        check(inFlight.ids.isEmpty(), "cancel after I/O");
        int before = file.operations;
        var old = new Page(29,44,false,file);
        old.request("save_key","old");
        UserConfig.login(29,202);
        var replacement = new Page(29,44,false,new BotStorage.File());
        replacement.request("save_key","new");
        drain();
        check(old.ids.isEmpty() && file.operations == before, "late write after owner replacement");
        replacement.expect("new","device_storage_key_saved");
        replacement.request("get_key","late");
        step();
        UserConfig.login(29,202);
        drain();
        check(replacement.ids.equals(List.of("new")), "late reply after same-user relogin");
    }

    static void admission() {
        var file = new BotStorage.File();
        var page = new Page(29,44,true,file);
        var request = new JSONObject().put("req_id", "wrong").put("key", "foo").toString();
        queue.submit(page, LocalAccountSession.capture(0), page.storage, "web_app_secure_storage_clear", request);
        queue.submit(page, page.login, new BotStorage(29,303,44,true,file), "web_app_secure_storage_clear", request);
        drain();
        check(file.operations == 0 && page.ids.isEmpty(), "storage bound to wrong account or owner");
        page.request("restore_key","r");
        drain();
        for (int i = 0; i < 160; i++) page.request("get_key","backlog"+i);
        check(!page.ids.isEmpty() && file.operations == 1, "bounded backlog behind suspended restore");
        check(page.expect(page.ids.get(0),"secure_storage_failed").getString("error").equals("QUOTA_EXCEEDED"),
              "queue pressure must report failure");
        UserConfig.login(29,101);
        var fresh = new Page(29,44,true,new BotStorage.File());
        fresh.request("get_key","fresh");
        drain();
        check(fresh.ids.size() == 1, "overload did not notify caller");
        page.selection.accept("copy");
        drain();
        check(file.operations == 1 && file.value == null, "stale choice or queued request crossed login boundary");
        fresh.request("save_key","resumed");
        drain();
        fresh.expect("resumed", "secure_storage_key_saved");
    }

    public static void main(String[] args) {
        UserConfig.login(29,101);
        UserConfig.login(0,303);
        ordinary();
        restoreBarrier();
        cancelRestore();
        lifecycle();
        admission();
        System.out.println("PASS " + checks + " asynchronous mini-app storage assertions (production queue, simulated UI/files)");
    }
}
'''


def check_webview_bridge():
    view = (JAVA / "ui/web/BotWebViewContainer.java").read_text(encoding="utf-8")
    events = view.split('case "web_app_device_storage_save_key":', 1)[1].split("break;", 1)[0]
    assert events.count('case "web_app_') == 6
    assert "storageClient.submit(eventType, eventData)" in events
    assert "BotStorageQueue.shared().cancel(previous)" in view
    delegate = view.split("class StorageClient implements BotStorageQueue.Client", 1)[1].split("private final Rect", 1)[0]
    assert "BotStorageQueue.shared().submit(this, login, store, type, data)" in delegate
    assert "login.equals(documentLogin)" in delegate and "botUser.id == botId" in delegate
    assert "isRequestContextCurrent(context)" in delegate
    action = delegate.split("doOnIdle(", 1)[1]
    assert action.index("if (isCurrent()") < action.index("context.webView.evaluateJS(")
    for operation in (".getKey(", ".setKey(", ".getStoragesWithKey(", ".restoreFrom("):
        assert operation not in events and operation not in delegate


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jdk", type=Path, required=True)
    jdk = parser.parse_args().jdk.resolve()
    check_webview_bridge()
    with tempfile.TemporaryDirectory(prefix="wegram-storage-") as directory:
        root = Path(directory)
        sources = [JAVA / "messenger/LocalAccountSession.java", JAVA / "ui/bots/BotStorageQueue.java"]
        for name, code in {**STUBS, "org/telegram/ui/bots/QueueTest.java": HARNESS}.items():
            path = root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(code, encoding="utf-8")
            sources.append(path)
        subprocess.run([jdk / "bin/javac", "-encoding", "UTF-8", "-d", root, *sources],
                       check=True, timeout=35, cwd=root)
        subprocess.run([jdk / "bin/java", "-cp", root, "org.telegram.ui.bots.QueueTest"],
                       check=True, timeout=35, cwd=root)


if __name__ == "__main__":
    main()
