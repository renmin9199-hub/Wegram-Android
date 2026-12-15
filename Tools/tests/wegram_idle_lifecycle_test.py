"""Exercise the actual login queue, idle wait, bubble accounting and widget configuration methods."""

import argparse
from pathlib import Path
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from wegram_account_backend_isolation_test import PROJECT, find_native_compiler, source_block


JAVA = """
import java.util.*;
class Idle {
    static void check(boolean ok) { if (!ok) throw new AssertionError(); }
    int currentAccount = -1;
    long dialogId;
    static class AccountInstance {
        static Map<Integer, AccountInstance> slots = new HashMap<>();
        static AccountInstance getInstance(int slot) {
            check(slot >= 0 && slot < 30);
            return slots.computeIfAbsent(slot, k -> new AccountInstance());
        }
        int resumes, count;
        long open;
        AccountInstance getNotificationsController() { return this; }
        AccountInstance getConnectionsManager() { return this; }
        void setOpenedInBubble(long id, boolean opened) {
            check(opened ? open == 0 : open == id);
            open = opened ? id : 0;
        }
        void setAppPaused(boolean paused, boolean screen) {
            check(!screen);
            if (!paused) resumes++;
            count += paused ? -1 : 1;
            check(count >= 0 && count <= 1);
        }
    }
    @BUBBLE@
    static class UserConfig {
        static int selectedAccount, MAX_ACCOUNT_COUNT = 30;
        static int[] getActivatedAccounts() { return new int[]{0, 29}; }
    }
    static class Context { static int MODE_PRIVATE; }
    static class FileLog { static void e(Exception e) { throw new AssertionError(e); } }
    static class ApplicationLoader {
        static ApplicationLoader applicationContext = new ApplicationLoader();
        static String disabled;
        String name;
        ApplicationLoader getSharedPreferences(String prefs, int mode) { name = prefs; return this; }
        boolean getBoolean(String key, boolean fallback) {
            check(key.equals("widgets_disabled") && !fallback);
            return name.equals(disabled);
        }
    }
    static class MessagesController {
        static MessagesController live;
        static MessagesController getInstanceIfCreated(int account) { return account == 29 ? live : null; }
        AppGlobalConfig config = new AppGlobalConfig();
    }
    static class AppGlobalConfig {
        @KEY@
        boolean disabled;
        java.util.function.Supplier<Boolean> widgetsDisabled = () -> disabled;
        @CONFIG@
    }
    @WIDGET@
    record LocalAccountSession(int account, int generation) {}
    static class Cache {
        final LocalAccountSession login;
        Cache(LocalAccountSession login) { this.login = login; }
        @SLOTS@
    }
    static class Utilities {
        static ArrayDeque<Runnable> jobs = new ArrayDeque<>();
        static Utilities cacheClearQueue = new Utilities();
        void postRunnable(Runnable job) { jobs.add(job); }
    }
    static class FileLoader {
        static FileLoader[] loaders = new FileLoader[30];
        static FileLoader getInstanceIfCreated(int i) { return loaders[i]; }
        FileLoader filePathDatabase = this;
        int evictions;
        FileLoader cache = this;
        void evictAll() { evictions++; }
        @PATHS@
        @TRIM@
    }
    static void memory() {
        var fore = Cache.get(new LocalAccountSession(0, 1));
        var background = new LocalAccountSession(29, 2);
        var news = Cache.get(background);
        Cache.trimInactive();
        check(Cache.instances[0].pinned == fore && Cache.instances[5] == null);
        check(Cache.instances[29].pinned == null && Cache.get(background) == news);
        Cache.trimInactive();
        Cache.instances[29].clear(); // simulate the weak cache being reclaimed
        var replacement = Cache.get(background);
        check(replacement != news && Cache.get(new LocalAccountSession(29, 3)) != replacement);
        FileLoader.MemoryTrim.trimInactivePaths();
        check(Utilities.jobs.isEmpty());
        FileLoader.loaders[0] = new FileLoader();
        FileLoader.loaders[29] = new FileLoader();
        FileLoader.MemoryTrim.initialized = true;
        FileLoader.MemoryTrim.trimInactivePaths();
        UserConfig.selectedAccount = 29; // switch while queued
        Utilities.jobs.remove().run();
        check(FileLoader.loaders[0].evictions == 1 && FileLoader.loaders[29].evictions == 0);
        check(FileLoader.loaders[10] == null);
    }
    public static void main(String[] args) {
        memory();
        Idle bubble = new Idle();
        bubble.setBubbleTarget(-1, 0);
        check(AccountInstance.slots.isEmpty());
        bubble.setBubbleTarget(0, 1);
        bubble.setBubbleTarget(0, 1);
        bubble.setBubbleTarget(0, 2);
        AccountInstance zero = AccountInstance.getInstance(0);
        check(zero.resumes == 1 && zero.open == 2);
        bubble.setBubbleTarget(29, 3);
        check(zero.count == 0 && zero.open == 0);
        bubble.setBubbleTarget(-1, 0);
        bubble.setBubbleTarget(-1, 0);
        check(AccountInstance.getInstance(29).count == 0 && AccountInstance.getInstance(29).open == 0);
        ApplicationLoader.disabled = "mainconfig1";
        check(!disabledByConfig());
        ApplicationLoader.disabled = "mainconfig";
        check(disabledByConfig());
        ApplicationLoader.disabled = "mainconfig29";
        check(disabledByConfig());
        MessagesController.live = new MessagesController();
        check(!disabledByConfig());
        MessagesController.live.config.disabled = true;
        check(disabledByConfig());
    }
}
"""

# Keep socket/event substitutes tiny. The production function computes all timeouts.
CPP = """
using int64_t = long long;
static int64_t llabs(int64_t value) { return value < 0 ? -value : value; }
struct Flag { bool value; bool load() { return value; } bool empty() { return !value; } };
struct EventObject { int64_t time; void onEvent(int) {} };
struct Events : Flag {
    EventObject *event;
    EventObject **begin() { return &event; }
    EventObject **end() { return &event + (value ? 1 : 0); }
    EventObject **erase(EventObject **) { value = false; return end(); }
};
struct ConnectionsManager {
    Flag backgroundConnectionAllowed, activeConnections, proxyActiveChecks, proxyChecks;
    ConnectionsManager *engine = this;
    Events events;
    bool networkPaused, engineMode, pushConnectionEnabled, sendingPushPing;
    int nextPingTimeOffset = 180000;
    int64_t lastPushPingTime;
    int callEvents(int64_t now);
};
@CALL@
extern "C" int checkIdle(int flags, int deadline, int elapsed) {
    ConnectionsManager c{};
    c.backgroundConnectionAllowed.value = flags & 1;
    c.networkPaused = flags & 2;
    c.pushConnectionEnabled = flags & 4;
    c.engineMode = flags & 8;
    c.proxyChecks.value = flags & 16;
    c.activeConnections.value = flags & 32;
    c.sendingPushPing = flags & 64;
    c.proxyActiveChecks.value = flags & 128;
    int64_t now = 3000000000LL;
    c.lastPushPingTime = elapsed < 0 ? 0 : now - elapsed;
    EventObject event{now + deadline};
    c.events.value = deadline >= 0;
    c.events.event = &event;
    return c.callEvents(now);
}
"""


def check_login_queue(cm, args, tmp):
    methods = "\n".join(source_block(cm, "void ConnectionsManager::" + name + "(")
                        for name in ("enqueueRequest", "failLoginRequest", "clearLoginRequests", "setUserId"))
    fixture = Path(__file__).with_name("WegramLoginQueueFixture.cpp.in").read_text(encoding="utf8")
    source, wasm = tmp / "login.cpp", tmp / "login.wasm"
    source.write_text(fixture.replace("@METHODS@", methods), encoding="utf8")
    subprocess.run([args.clang, "--target=wasm32-unknown-unknown", "-std=c++17", "-O1", "-nostdlib",
                    "-fno-builtin", "-Wl,--no-entry", "-Wl,--export=checkLoginQueue", "-o", wasm, source], check=True)
    subprocess.run([args.node, "-e", """
const test = new WebAssembly.Instance(new WebAssembly.Module(require("fs").readFileSync(process.argv[1])));
const line = test.exports.checkLoginQueue();
if (line) throw new Error("login queue fixture failed on generated line " + line);
""", wasm], check=True)
    print("PASS native login queue, cancellation, DC cleanup, late requests, slot reuse and 64-bit IDs (WebAssembly)")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--java", default="java")
    parser.add_argument("--javac", default="javac")
    parser.add_argument("--clang", default=find_native_compiler())
    parser.add_argument("--node", default="node")
    args = parser.parse_args()
    root = PROJECT / "src/main/java/org/telegram"
    config = (root / "messenger/AppGlobalConfig.java").read_text(encoding="utf8")
    widget = (root / "utils/twidget/WidgetSandboxSession.java").read_text(encoding="utf8")
    bubble = (root / "ui/BubbleActivity.java").read_text(encoding="utf8")
    assert "setBubbleTarget(-1, 0)" in source_block(bubble, "protected void onDestroy(")
    handler = source_block(bubble, "private boolean handleIntent(")
    assert handler.index("NotificationAccountIdentity.isStale") < handler.index("setBubbleTarget(account, nextDialogId)")
    java = JAVA.replace("@BUBBLE@", source_block(bubble, "private void setBubbleTarget("))
    java = java.replace("@KEY@", next(line for line in config.splitlines() if "String WIDGETS_DISABLED =" in line))
    java = java.replace("@CONFIG@", source_block(config, "public static boolean widgetsDisabledForAccount("))
    java = java.replace("@WIDGET@", source_block(widget, "public static boolean disabledByConfig("))
    news = (root / "ui/NewsTranslator.java").read_text(encoding="utf8")
    loader = (root / "messenger/FileLoader.java").read_text(encoding="utf8")
    db = (root / "messenger/FilePathDatabase.java").read_text(encoding="utf8")
    app = (root / "messenger/ApplicationLoader.java").read_text(encoding="utf8")
    trim = source_block(app, "public void onTrimMemory(")
    assert all(token in trim for token in ("TRIM_MEMORY_RUNNING_LOW", "TRIM_MEMORY_RUNNING_CRITICAL",
                                           "NewsTranslator.trimInactiveCaches()", "MemoryTrim.trimInactivePaths()"))
    assert "MemoryTrim.initialized = true;" in source_block(loader, "public FileLoader(int instance)")
    java = java.replace("@SLOTS@", news[news.index("private static final class Slot extends"):
                                         news.index("static synchronized void forgetRetired(")])
    java = java.replace("@PATHS@", source_block(db, "void trimPaths()"))
    java = java.replace("@TRIM@", source_block(loader, "static final class MemoryTrim"))
    with tempfile.TemporaryDirectory() as folder:
        tmp = Path(folder)
        fixture = tmp / "Idle.java"
        fixture.write_text(java, encoding="utf8")
        subprocess.run([args.javac, "-encoding", "UTF-8", "-d", tmp, fixture], check=True)
        subprocess.run([args.java, "-cp", tmp, "Idle"], check=True)
        print("PASS repeated and closed bubbles, widget flags, inactive memory trimming, retained owners and slot reuse")
        cm = (PROJECT / "jni/tgnet/ConnectionsManager.cpp").read_text(encoding="utf8")
        assert "initialLoginPending = userId == 0;" in source_block(cm, "void ConnectionsManager::init(")
        cleanup = source_block(cm, "void ConnectionsManager::cleanUp(")
        assert "clearLoginRequests(datacenterId);" in cleanup and "currentUserId = 0;" in cleanup
        assert cm.count("enqueueRequest(object,") == 3
        if not args.clang:
            print("PARTIAL: use --clang with wasm support plus Node for the native idle loop and login queue")
            return
        check_login_queue(cm, args, tmp)
        source = tmp / "idle.cpp"
        source.write_text(CPP.replace("@CALL@", source_block(cm, "int ConnectionsManager::callEvents(")), encoding="utf8")
        wasm = tmp / "idle.wasm"
        subprocess.run([args.clang, "--target=wasm32-unknown-unknown", "-std=c++17", "-O2", "-nostdlib",
                        "-Wl,--no-entry", "-Wl,--export=checkIdle", "-o", wasm, source], check=True)
        subprocess.run([args.node, "-e", """
const check = new WebAssembly.Instance(new WebAssembly.Module(require('fs').readFileSync(process.argv[1]))).exports.checkIdle;
const eq = require('assert').strictEqual;
eq(check(1, -1, -1), 1000);       // awake
eq(check(2, -1, -1), -1);         // dormant
eq(check(3, -1, -1), -1);         // paused without a native push
eq(check(15, -1, -1), -1);        // engine handles its own pings
eq(check(31, -1, -1), 1000);      // engine proxy timeout
eq(check(131, -1, -1), 1000);     // legacy proxy timeout
eq(check(35, -1, -1), 1000);      // active socket
eq(check(3, 270, -1), 270);       // local timer
eq(check(7, -1, -1), 1000);       // overdue after more than 24.8 days
eq(check(7, -1, 150000), 30000);  // push
eq(check(71, -1, 29800), 200);    // push in flight
""", wasm], check=True)
        print("PASS native wait calculation under WebAssembly with simulated sockets and timers")


if __name__ == "__main__":
    main()
