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
    boolean bubbleResumed;
    LocalAccountSession bubbleSession;
    BackgroundConnectionPolicy.WorkLease bubbleLease;
    static class SharedConfig { static boolean appLocked, isWaitingForPasscodeEnter; }
    static class BackgroundConnectionPolicy {
        static int leases;
        static class WorkLease {
            void close() { check(--leases == 0); }
        }
        static WorkLease acquireBubbleLease(int account, long owner, long session) {
            check(owner == account + 1 && session == LocalAccountSession.version && ++leases == 1);
            return new WorkLease();
        }
    }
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
        static boolean isScreenOn = true;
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
    record LocalAccountSession(int account, int generation) {
        static int version = 1;
        static LocalAccountSession capture(int account) { return new LocalAccountSession(account, version); }
        long owner() { return account + 1; }
        boolean isCurrent() { return generation == version; }
    }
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
        check(AccountInstance.getInstance(0).count == 0);
        bubble.bubbleResumed = true;
        bubble.updateBubbleNetwork();
        bubble.updateBubbleNetwork();
        bubble.setBubbleTarget(0, 1);
        bubble.setBubbleTarget(0, 2);
        AccountInstance zero = AccountInstance.getInstance(0);
        check(zero.resumes == 1 && zero.open == 2);
        bubble.setBubbleTarget(29, 3);
        check(zero.count == 0 && zero.open == 0);
        var last = AccountInstance.getInstance(29);
        check(last.count == 1 && last.open == 3);
        ApplicationLoader.isScreenOn = false;
        bubble.updateBubbleNetwork();
        check(last.count == 0 && last.open == 3 && BackgroundConnectionPolicy.leases == 0);
        SharedConfig.appLocked = true;
        ApplicationLoader.isScreenOn = true;
        bubble.updateBubbleNetwork();
        check(last.count == 0);
        SharedConfig.appLocked = false;
        bubble.updateBubbleNetwork();
        check(last.count == 1);
        bubble.bubbleResumed = false;
        bubble.pauseBubbleNetwork();
        bubble.pauseBubbleNetwork();
        check(last.count == 0);
        LocalAccountSession.version++;
        bubble.bubbleResumed = true;
        bubble.updateBubbleNetwork();
        check(last.count == 0);
        bubble.setBubbleTarget(29, 3);
        check(last.count == 1);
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
struct Flag {
    bool value;
    bool load() { return value; }
    bool empty() { return !value; }
    bool exchange(bool next) { bool old = value; value = next; return old; }
};
struct EventObject { int64_t time; void onEvent(int) {} };
struct Events : Flag {
    EventObject *event;
    EventObject **begin() { return &event; }
    EventObject **end() { return &event + (value ? 1 : 0); }
    EventObject **erase(EventObject **) { value = false; return end(); }
};
using uint8_t = unsigned char;
constexpr bool LOGS_ENABLED = false;
void DEBUG_D(const char *) {}
void RAND_bytes(uint8_t *offset, int) { *offset = 20; }
struct Connection {
    int suspended, reset;
    int64_t id;
    void suspendConnection() { ++suspended; }
    void recreateSession() { ++reset; id = 999; }
    void setSessionId(int64_t value) { id = value; }
};
struct Datacenter {
    Connection *pushConnection;
    bool authorized;
    int getDatacenterId() { return 1; }
    void recreateSessions(int) {}
    void clearAuthKey(int) {}
    void suspendPushConnection(int64_t nextSessionId = 0);
    Connection* getPushConnection(bool) { return nullptr; }
    void suspendConnections(bool, bool) {}
};
@SUSPEND_PUSH@
struct Retirement {
    using int32_t = int;
    using uint32_t = unsigned;
    bool engineMode, registeredForInternalPush, registeringForPush, sendingPushPing, currentUserPremium;
    int64_t currentUserId, lastPushPingTime, sendingPushPingTime, pushSessionId, saved;
    struct Entry { Datacenter *second; } datacenters[2];
    struct Empty {
        int first;
        Empty *begin() { return nullptr; }
        Empty *end() { return nullptr; }
        Empty *erase(Empty*) { return nullptr; }
        void clear() {}
    } sessionsToDestroy, deferredAddressRefreshes, quickAckIdToRequestIds, temporaryKeys;
    Retirement *engine = this;
    static constexpr int HandshakeTypeAll = 1;
    template<class F> void scheduleTask(F task) { task(); }
    void clearLoginRequests(int) { registeringForPush = false; }
    void engineDestroySessions(int) {}
    void engineSaveTemporaryKeys() {}
    void saveConfig() { saved = pushSessionId; }
    @CLEANUP@
};
extern "C" int checkRetirement() {
    Connection socket{};
    Datacenter dc{&socket}, empty{};
    Retirement c{};
    c.datacenters[0].second = &dc;
    c.datacenters[1].second = &empty;
    c.pushSessionId = socket.id = 7;
    c.cleanUp(true, -1); // anonymous login reset
    if (socket.suspended || c.saved != 7) return 1;
    c.currentUserId = 29;
    c.sendingPushPing = c.registeredForInternalPush = true;
    c.lastPushPingTime = c.sendingPushPingTime = 100;
    c.cleanUp(true, 1); // one DC, not a logout
    if (socket.suspended || c.saved != 7 || !c.registeredForInternalPush || !c.sendingPushPing) return 2;
    c.cleanUp(false, -1); // confirmed logout, even when keys are kept
    if (socket.suspended != 1 || socket.reset != 1 || c.saved != 20 || socket.id != c.saved) return 3;
    if (c.currentUserId || c.registeredForInternalPush || c.sendingPushPing || c.lastPushPingTime || c.sendingPushPingTime) return 4;
    if (empty.pushConnection) return 5;
    c.cleanUp(true, -1);
    if (socket.suspended != 1) return 6;
    dc.suspendPushConnection(); // missing temporary key may block getter but not teardown
    if (socket.suspended != 2 || socket.reset != 1 || socket.id != c.saved) return 7;
    return 0;
}
template<class T> struct EmptyMap {
    struct Entry { int first; T second; };
    Entry* begin() { return nullptr; }
    Entry* end() { return nullptr; }
    void clear() {}
};
struct ConnectionsManager {
    Flag backgroundConnectionAllowed, activeConnections, proxyActiveChecks, proxyChecks;
    ConnectionsManager *engine = this;
    Events events;
    bool networkPaused, engineMode, pushConnectionEnabled, sendingPushPing;
    int nextPingTimeOffset = 180000;
    int64_t lastPushPingTime, sendingPushPingTime;
    int callEvents(int64_t now);
    int64_t now, lastPauseTime, currentUserId = 1;
    int pings, currentDatacenterId, connectionState, instanceNum;
    bool engineProxyUpdatePending, paused;
    static constexpr int ConnectionTypeGeneric = 1, ConnectionStateWaitingForNetwork = 2;
    ConnectionsManager *config = nullptr, *delegate = nullptr;
    Datacenter dc;
    EmptyMap<Datacenter*> datacenters;
    EmptyMap<bool> deferredAddressRefreshes;
    bool hasUnverifiedAccountBackend() { return true; }
    template<class F> void scheduleTask(F task) { task(); }
    int64_t getCurrentTimeMonotonicMillis() { return now; }
    Datacenter* getDatacenterWithId(int) { return &dc; }
    void refreshAfterAddressChange(Datacenter*, bool) {}
    void resumeNetworkInternal(bool) { networkPaused = false; }
    void onConnectionStateChanged(int, int) {}
    bool engineSessionSleeps(bool) { return false; }
    void getEngineSession(Datacenter*, int) {}
    void engineApplyPause() {}
    void engineApplyProxy() {}
    void engineSetOnline(bool) {}
    void engineSetPaused(bool next) { paused = next; }
    void setBackgroundConnectionAllowed(bool allowed);
    void setPushConnectionEnabled(bool value);
    void sendPing(Datacenter *datacenter, bool usePushConnection) {
        @PING_GUARDS@
        @PING_TIME@
        ++pings;
        sendingPushPing = true;
    }
    void tick() {
        @ALLOW_GATE@
        Datacenter *datacenter = &dc;
        @PUSH_STEP@
    }
};
@CALL@
@TOGGLE@
@ALLOW@
extern "C" int checkPush(int uptime, int flags) {
    ConnectionsManager c{};
    c.now = uptime;
    c.networkPaused = true;
    c.engineMode = flags & 4;
    c.currentUserId = flags & 8 ? 0 : 1;
    c.backgroundConnectionAllowed.value = !(flags & 2);
    c.pushConnectionEnabled = !(flags & 1);
    c.sendingPushPing = flags & 128;
    if (flags & 64) c.config = &c;
    if (flags & 1) c.setPushConnectionEnabled(true);
    if (flags & 2) c.setBackgroundConnectionAllowed(true);
    if (flags & 16) c.setPushConnectionEnabled(false);
    if (flags & 32) c.setBackgroundConnectionAllowed(false);
    if (flags & 256) return c.callEvents(c.now);
    if (flags & 512) c.sendPing(&c.dc, true); // another queued task already sent the login ping
    c.tick();
    c.tick(); // no second send on another event in the same millisecond
    return c.pings && !c.sendingPushPing ? -1 : c.pings;
}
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
    assert source_block(bubble, "protected void onResume(").count("actionBarLayout.onResume()") == 1
    assert "pauseBubbleNetwork();" in source_block(bubble, "protected void onPause(")
    assert "removeObserver(screenObserver, NotificationCenter.screenStateChanged)" in bubble
    java = JAVA.replace("@BUBBLE@", "\n".join(source_block(bubble, "private void " + name + "(")
                        for name in ("setBubbleTarget", "pauseBubbleNetwork", "updateBubbleNetwork")))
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
        loop = source_block(cm, "void ConnectionsManager::select()")
        ping = source_block(cm, "void ConnectionsManager::sendPing(")
        dc = (PROJECT / "jni/tgnet/Datacenter.cpp").read_text(encoding="utf8")
        fixture = (CPP.replace("@CALL@", source_block(cm, "int ConnectionsManager::callEvents("))
                   .replace("@CLEANUP@", cleanup.replace("ConnectionsManager::", ""))
                   .replace("@SUSPEND_PUSH@", source_block(dc, "void Datacenter::suspendPushConnection("))
                   .replace("@TOGGLE@", source_block(cm, "void ConnectionsManager::setPushConnectionEnabled("))
                   .replace("@ALLOW@", source_block(cm, "void ConnectionsManager::setBackgroundConnectionAllowed("))
                   .replace("@PING_GUARDS@", ping[ping.index("{") + 1:ping.index("Connection *connection")])
                   .replace("@PING_TIME@", ping[ping.index("sendingPushPingTime ="):ping.index("} else {", ping.index("sendingPushPingTime ="))])
                   .replace("@ALLOW_GATE@", source_block(loop, "if (!backgroundConnectionAllowed.load())"))
                   .replace("@PUSH_STEP@", source_block(loop, "if (pushConnectionEnabled && !engineMode)")))
        source.write_text(fixture, encoding="utf8")
        wasm = tmp / "idle.wasm"
        subprocess.run([args.clang, "--target=wasm32-unknown-unknown", "-std=c++17", "-O2", "-nostdlib", "-mbulk-memory",
                        "-Wl,--no-entry", "-Wl,--export=checkIdle", "-Wl,--export=checkPush",
                        "-Wl,--export=checkRetirement", "-o", wasm, source], check=True)
        subprocess.run([args.node, "-e", """
const {checkIdle: check, checkPush: push, checkRetirement} = new WebAssembly.Instance(new WebAssembly.Module(require('fs').readFileSync(process.argv[1]))).exports;
const eq = require('assert').strictEqual;
eq(checkRetirement(), 0, "push session retirement, keyless suspend, DC and login isolation");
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
for (const uptime of [45000, 179999, 180000, 86400000]) {
    for (const enable of [1, 2, 3]) { // push, account allowance, or both during one queue drain
        eq(push(uptime, enable), 1, 'first ping at uptime ' + uptime + ', transition ' + enable);
        eq(push(uptime, enable | 128), 1); // a stale in-flight ping must not cause a timeout
        eq(push(uptime, enable | 256), 1000); // due now, no wait for the next interval
        eq(push(uptime, enable | 512), 1, 'login ping must stay in flight without another send');
        for (const blocked of [4, 8, 16, 32]) { // engine, logged out, disabled, dormant
            eq(push(uptime, enable | blocked), 0);
        }
    }
    eq(push(uptime, 2 | 64), 0); // unverified backend stays dormant
}
""", wasm], check=True)
        print("PASS native wait, first ping, keyless suspend, logout session rotation and DC isolation (WebAssembly)")


if __name__ == "__main__":
    main()
