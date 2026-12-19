#!/usr/bin/env python3
"""Run the production Java request bridge across controlled login changes.

The stage/UI queues, JNI, configuration and pooled buffers are host doubles.
A slot stays allocated through logout, including its callback map and token counter.
"""

import argparse
from pathlib import Path
import subprocess
import tempfile


SOURCE = Path(__file__).resolve().parents[2] / "TMessagesProj/src/main/java/org/telegram"


def method(java, signature):
    start = java.index(signature)
    return java[start:java.index("\n    }", start) + 6]


def production():
    java = (SOURCE / "tgnet/ConnectionsManager.java").read_text(encoding="utf-8")
    start = java.index("private final Object requestDispatchLock")
    end = java.index("public void cancelRequestsForGuid(", start)
    code = java[start:end]
    for name in ("public void setUserId(", "public static void onUnparsedMessageReceived(",
                 "public static void onSessionCreated(", "public static void onLogout("):
        code += "\n    " + method(java, name)
    diagnostics = (SOURCE / "messenger/simbinding/SimBindDiagnostics.java").read_text(encoding="utf-8")
    assert "if (generation != queueGeneration)" in method(diagnostics, "private boolean send(")
    return code + """
    static final class Diagnostics {
        static final long LOGOUT_DEADLINE_MS = 5000;
        static class TL_account { static class inputSimBindDiagnosticEvent {} }
        long queueGeneration;
        int retryAt, floodUntil, account = A, size, proceeded;
        boolean uploading, loggingOut;
        Object pendingLogin;
        Runnable callback;
        void enqueue(Object event) { size++; }
        boolean send(Runnable after) { uploading = true; callback = after; return true; }
        void clearQueue() { size = 0; }
        """ + method(diagnostics, "void beforeLogout(") + method(diagnostics, "void cleanup(") + """
        void test() {
            beforeLogout(true, null, () -> proceeded++);
            check(size == 1 && uploading && loggingOut, "logout has its own in-flight batch");
            cleanup();
            check(size == 0 && !uploading && !loggingOut, "new slot can start a batch");
            enqueue(null);
            uploading = true;
            stage.drain();
            callback.run();
            check(proceeded == 1 && size == 1 && uploading, "old deadline and late upload leave new queue intact");
        }
    }
    """


HARNESS = r'''
import java.util.*;
import java.util.concurrent.*;
import java.util.concurrent.atomic.*;
import java.util.function.*;

@SuppressWarnings("unchecked")
public class ConnectionsManager {
    static final int A = 29, B = 0;
    static final long FIRST = 9_000_000_001L, NEXT = FIRST + (1L << 32);
    static final int ConnectionTypeGeneric = 1, ConnectionTypeDownload = 2;
    static final int DEFAULT_DATACENTER_ID = Integer.MAX_VALUE;
    static final int RequestFlagWithoutLogin = 8, RequestFlagDownloadByteBudget = 1 << 18;
    static final ConnectionsManager[] managers = new ConnectionsManager[30];
    final int currentAccount;
    final AtomicInteger lastRequestToken = new AtomicInteger(1);
    ConnectionsManager(int account) { currentAccount = account; }
    static ConnectionsManager getInstance(int slot) { return managers[slot]; }
    int getCurrentTime() { return 1; }
    static ConnectionsManager getInstanceIfCreated(int slot) { return managers[slot]; }
    UserConfig getUserConfig() { return UserConfig.getInstance(currentAccount); }
    MessagesController getMessagesController() { return AccountInstance.getInstance(currentAccount).controller; }
    static int checks;
    static void check(boolean ok, String what) {
        if (!ok) throw new AssertionError(what);
        checks++;
    }
    static void fail(String message) { throw new AssertionError(message); }
    static final class Queue implements Executor {
        final Deque<Runnable> tasks = new ArrayDeque<>();
        public void execute(Runnable r) { tasks.add(r); }
        boolean postRunnable(Runnable r) { execute(r); return true; }
        boolean postRunnable(Runnable r, long delay) { return postRunnable(r); }
        void drain() {
            for (int i = 0; !tasks.isEmpty(); i++) {
                if (i > 100) fail("unbounded queue");
                tasks.removeFirst().run();
            }
        }
    }
    static final Queue stage = new Queue(), ui = new Queue();
    static class Utilities {
        static final Queue stageQueue = stage;
        interface Callback2<T,U> { void run(T a, U b); }
    }
    static class AndroidUtilities { static void runOnUIThread(Runnable r) { ui.execute(r); } }
    static class UserConfig {
        static final int MAX_ACCOUNT_COUNT = 30;
        static int selectedAccount;
        static UserConfig getInstance(int slot) { return AccountInstance.getInstance(slot).user; }
        static UserConfig getAccountForDisplay(int slot) { return getInstance(slot); }
        long owner, generation = 1;
        long getClientUserId() { return owner; }
        long getSessionGeneration() { return generation; }
        long getLocalDataSession(long id) { return id > 0 && id == owner ? generation : 0; }
        boolean isClientActivated() { return owner > 0; }
        boolean matchesLoginSession(long id, String session) {
            return owner > 0 && owner == id && Long.toString(generation).equals(session);
        }
        void clearConfig() { owner = 0; generation++; }
        void login(long id) { owner = id; generation++; }
    }
    static class AccountInstance {
        static final AccountInstance[] slots = new AccountInstance[30];
        static AccountInstance getInstance(int slot) { return slots[slot]; }
        final UserConfig user = new UserConfig();
        final MessagesController controller = new MessagesController();
        UserConfig getUserConfig() { return user; }
        MessagesController getMessagesController() { return controller; }
    }
    static class MessagesController {
        int updates, logouts, differences;
        void processUpdates(TLRPC.Updates obj, boolean ignored) { updates++; }
        void performLogout(int type) { logouts++; }
        void getDifference() { differences++; }
    }
    static class BackgroundConnectionPolicy {
        static int leases;
        static boolean loggingOut;
        static boolean isLoggingOut(int account) { return loggingOut; }
        static final class WorkLease implements AutoCloseable {
            boolean closed;
            WorkLease() { leases++; }
            public void close() { if (!closed) { closed = true; leases--; } }
        }
        static WorkLease acquireRequestLease(int account) { return new WorkLease(); }
        static WorkLease acquireUrlAuthRequestLease(int slot, long owner, String session) {
            return UserConfig.getInstance(slot).matchesLoginSession(owner, session) ? new WorkLease() : null;
        }
        static void runWithWorkLease(WorkLease lease, Runnable run) {
            try { run.run(); } finally { if (lease != null) lease.close(); }
        }
    }
    @interface Nullable {}
    @interface Keep {}
    static class BuildVars { static boolean LOGS_ENABLED, DEBUG_PRIVATE_VERSION; }
    static class WegramPushObservation {
        static long nativeStart() { return 0; }
        static void nativeUpdate(int slot, TLRPC.Updates update, long start) {}
    }
    static class FileLog {
        static void d(Object m) {}
        static void e(Object m) {}
        static void fatal(Exception e) { throw new AssertionError(e); }
        static void dumpUnparsedMessage(TLObject m, long n, int slot) {}
        static void dumpResponseAndRequest(Object... details) {}
    }
    static class ApplicationLoader { static Object applicationContext; }
    static class VideoPlayer { static List<Object> activePlayers = List.of(); }
    static class DefaultBandwidthMeter {
        static DefaultBandwidthMeter getSingletonInstance(Object c) { return new DefaultBandwidthMeter(); }
        void onTransfer(long size, long delta) {}
    }
    static class KeepAliveJob { static void finishJob() {} }
    interface RequestDelegate { void run(TLObject response, TLRPC.TL_error error); }
    interface RequestDelegateTimestamp { void run(TLObject response, TLRPC.TL_error error, long time); }
    interface RequestDelegateInternal {
        void run(long response, int code, String text, int type, long stamp, long id, int dc);
    }
    interface QuickAckDelegate { void run(); }
    interface WriteToSocketDelegate { void run(); }
    enum TLDataSourceType { NETWORK }
    static class NativeByteBuffer {
        static long next;
        final long address;
        boolean reused;
        NativeByteBuffer(int size) { address = ++next; }
        static NativeByteBuffer wrap(long address) { return new NativeByteBuffer(0); }
        void setDataSourceType(TLDataSourceType source) {}
        int limit() { return 1; }
        int readInt32(boolean strict) { return 1; }
        void reuse() { check(!reused, "duplicate buffer release"); reused = true; }
    }
    static class TLObject {
        int frees, networkType, limit;
        TLObject decoded;
        Runnable duringSerialize;
        int getObjectSize() { return 8; }
        void serializeToStream(NativeByteBuffer b) { if (duringSerialize != null) duringSerialize.run(); }
        void freeResources() { check(++frees == 1, "double free"); }
        TLObject deserializeResponse(NativeByteBuffer b, int magic, boolean strict) {
            return decoded = this instanceof TLRPC.TL_messages_requestUrlAuth ? new TLRPC.UrlAuthResult()
                    : new TLRPC.Updates();
        }
    }
    static class TLMethod<T extends TLObject> extends TLObject {}
    static class TL_ephemeral { static class TL_sendMessage extends TLObject {} }
    static class TL_account { static class unregisterDevice extends TLObject {} }
    static class TLRPC {
        static class TL_error extends TLObject { int code; String text; }
        static class TL_updates_getChannelDifference extends TLObject {}
        static class UrlAuthResult extends TLObject {}
        static class TL_messages_requestUrlAuth extends TLMethod<UrlAuthResult> {}
        static class TL_messages_acceptUrlAuth extends TLMethod<UrlAuthResult> {}
        static class Updates extends TLObject {
            static Updates TLdeserialize(NativeByteBuffer b, int magic, boolean strict) { return new Updates(); }
        }
        static class TL_auth_logOut extends TLObject {}
        static class TL_messages_uploadMedia extends TLObject {}
        static class TL_messages_sendMessage extends TLObject {}
        static class TL_messages_sendMedia extends TLObject {}
        static class TL_messages_sendMultiMedia extends TLObject {}
        static class TL_messages_forwardMessages extends TLObject {}
        static class TL_messages_editMessage extends TLObject {}
        static class TL_messages_sendInlineBotResult extends TLObject {}
        static class TL_messages_sendScheduledMessages extends TLObject {}
        static class TL_messages_sendQuickReplyMessages extends TLObject {}
        static class TL_messages_sendEncrypted extends TLObject {}
        static class TL_messages_sendEncryptedFile extends TLObject {}
        static class TL_messages_addPollAnswer extends TLObject {}
        static class TL_upload_getFile extends TLObject {}
        static class TL_upload_getWebFile extends TLObject {}
        static class TL_upload_getCdnFile extends TLObject {}
    }
    static final List<String> sent = new ArrayList<>();
    static boolean failNative;
    static boolean clearDuringSubmit;
    static void native_sendRequest(int account, long address, int flags, int dc, int type, boolean now, int token, int size) {
        if (clearDuringSubmit) onRequestClear(account, token, false);
        if (failNative) throw new IllegalStateException("test failure");
        sent.add(account + "/" + token);
    }
    static void native_cancelRequest(int slot, int token, boolean server) {}
    static long native_getCurrentPingTime(int slot) { return 0; }
    static void native_cleanUp(int slot, boolean resetKeys) {}
    static void native_setUserId(int slot, long owner) {}

    /* PRODUCTION */

    static void login(int slot, long owner) {
        var manager = getInstance(slot);
        manager.setUserId(owner);
        manager.getUserConfig().clearConfig();
        manager.getUserConfig().login(owner);
    }
    static void replace(int slot, long owner) {
        var manager = getInstance(slot);
        manager.getUserConfig().clearConfig();
        manager.cleanup(false);
        login(slot, owner);
    }
    static void answer(int slot, int token) {
        onRequestComplete(slot, token, 1L, 0, null, 0, 123L, 7L, 2);
    }
    static void empty() {
        check(stage.tasks.isEmpty() && ui.tasks.isEmpty(), "unexpected tasks");
        check(getInstance(A).requestCallbacks.isEmpty() && getInstance(B).requestCallbacks.isEmpty(), "leaked callback");
        check(BackgroundConnectionPolicy.leases == 0, "work lease leaked");
    }
    static int calls;
    static void firstLogin() {
        var cm = getInstance(A);
        int token = cm.sendRequest(new TLObject(), (r,e) -> calls++, RequestFlagWithoutLogin);
        stage.drain();
        check(sent.contains(A + "/" + token), "anonymous login not submitted");
        answer(A, token);
        stage.drain();
        check(calls == 1, "first login response");
        login(A, FIRST);
        login(B, NEXT);
        empty();
    }
    static void switching() {
        var cm = getInstance(A);
        UserConfig.selectedAccount = A;
        int before = calls;
        var req = new TLRPC.TL_messages_sendMessage();
        int token = cm.sendRequest(req, (r,e) -> calls++, () -> calls++, () -> calls++, 0, 2, 1, true);
        UserConfig.selectedAccount = B;
        replace(B, NEXT);
        stage.drain();
        check(sent.contains(A + "/" + token) && req.frees == 1, "other slot affected sender");
        onRequestQuickAck(A, token);
        onRequestWriteToSocket(A, token);
        answer(A, token);
        onRequestClear(A, token, false);
        stage.drain();
        check(calls == before + 3 && req.decoded.frees == 1, "ack, write and response still current");
        empty();
    }
    static void pending() {
        var cm = getInstance(A);
        int before = sent.size();
        var old = new TLRPC.TL_messages_uploadMedia();
        cm.sendMessageUploadRequest(old, (r,e) -> fail("stale enqueue"));
        cm.sendRequest(new TLObject(), (r,e) -> fail("login-independent flag crossed login"), RequestFlagWithoutLogin);
        replace(A, NEXT);
        stage.drain();
        check(sent.size() == before && old.frees == 1, "queued request crossed slot reuse");
        empty();
        var stale = new TLRPC.TL_messages_sendMessage();
        stale.duringSerialize = () -> replace(A, FIRST);
        cm.sendRequest(stale, (r,e) -> fail("stale serialization"));
        stage.drain();
        check(sent.size() == before && stale.frees == 1, "must recheck after serialization");
        empty();
    }
    static void lateResponse() {
        var cm = getInstance(A);
        var req = new TLRPC.TL_messages_sendMessage();
        int token = cm.sendRequestSync(req, (r,e) -> fail("late reply"), () -> fail("late ack"),
                () -> fail("late write"), 0, 2, 1, true);
        check(sent.contains(A + "/" + token), "sync request did not reach JNI");
        replace(A, NEXT);
        onRequestQuickAck(A, token);
        onRequestWriteToSocket(A, token);
        answer(A, token);
        onRequestClear(A, token, true);
        stage.drain();
        check(req.decoded == null || req.decoded.frees == 1, "stale decode leaked");
        empty();
        var queued = new TLRPC.TL_messages_sendMessage();
        token = cm.sendRequest(queued, (r,e) -> fail("posted completion"));
        stage.drain();
        answer(A, token);
        check(queued.decoded != null, "response should have been decoded before logout");
        replace(A, NEXT); // same UID, independent login
        stage.drain();
        check(queued.decoded.frees == 1, "posted stale response not released");
        empty();
        token = cm.sendRequest(new TLObject(), (r,e,time) -> fail("late timestamp"), 0, 1, 2);
        stage.drain();
        onRequestComplete(A, token, 0L, -1000, "", 0, 123L, 0L, 2);
        cm.getUserConfig().clearConfig();
        stage.drain();
        login(A, FIRST);
        empty();
    }
    static void cancellations() {
        var cm = getInstance(A);
        int before = calls;
        for (int moment = 0; moment < 3; ++moment) {
            int token = cm.sendRequest(new TLRPC.TL_messages_sendMessage(), (r,e) -> fail("cancelled reply"));
            cm.cancelRequest(token, true, () -> calls++);
            stage.drain();
            if (moment == 1) replace(A, FIRST);
            onRequestClear(A, token, true);
            onRequestClear(A, token, true);
            if (moment == 2) replace(A, NEXT);
            stage.drain();
            check(calls == before + 1, "cancellation callback fired for another session at " + moment);
            empty();
        }
    }
    static void delayedExecutors() {
        var cm = getInstance(A);
        var controller = cm.getMessagesController();
        int before = controller.updates;
        int t1 = cm.sendRequestTyped(new TLMethod<TLRPC.Updates>(), ui, (r,e) -> fail("typed UI"));
        int t2 = cm.sendRequestTypedAndProcessUpdates(new TLMethod<TLRPC.Updates>(), ui, (r,e) -> fail("updates UI"));
        var user = cm.getUserConfig();
        int t3 = sendForegroundUrlAuthRequest(A, user.owner, Long.toString(user.generation),
                new TLRPC.TL_messages_requestUrlAuth(), (r,e) -> fail("URL auth UI"));
        stage.drain();
        for (int token : new int[]{t1,t2,t3}) answer(A, token);
        stage.drain();
        check(controller.updates == before + 1 && ui.tasks.size() == 3, "typed and URL result scheduled");
        replace(A, FIRST);
        ui.drain();
        empty();
        int fallback = cm.sendRequest(new TLObject(), (RequestDelegate) null);
        stage.drain();
        answer(A, fallback);
        replace(A, FIRST);
        stage.drain();
        check(controller.updates == before + 1, "raw response processed in a different login");
        empty();
    }
    static void logout() {
        var cm = getInstance(A);
        BackgroundConnectionPolicy.loggingOut = true;
        int before = calls;
        int revoke = cm.sendRequestSync(new TL_account.unregisterDevice(), (r,e) -> calls++, null,null,0,2,1,true);
        int token = cm.sendRequestSync(new TLRPC.TL_auth_logOut(), (r,e) -> calls++, null,null,0,2,1,true);
        cm.getUserConfig().clearConfig();
        answer(A, revoke);
        answer(A, token);
        stage.drain();
        check(calls == before + 2, "reserved logout and device revocation survive local sign-out");
        int older = cm.sendRequestSync(new TLRPC.TL_auth_logOut(), (r,e) -> fail("obsolete logout"), null,null,0,2,1,true);
        BackgroundConnectionPolicy.loggingOut = false;
        cm.cleanup(false);
        login(A, FIRST);
        answer(A, older);
        stage.drain();
        empty();
    }
    static void nativeEvents() {
        var cm = getInstance(A);
        var controller = cm.getMessagesController();
        int updates = controller.updates, logouts = controller.logouts, differences = controller.differences;
        onUnparsedMessageReceived(1L, A, 1L);
        onSessionCreated(A);
        onLogout(A);
        replace(A, NEXT);
        stage.drain();
        ui.drain();
        check(controller.updates == updates && controller.logouts == logouts && controller.differences == differences,
                "late native events replayed");
        check(cm.getUserConfig().owner == NEXT, "native logout cleared replacement login");
        empty();
    }
    static void failures() {
        var cm = getInstance(A);
        failNative = true;
        cm.sendRequest(new TLObject(), (r,e) -> fail("native submission failed"));
        cm.sendRequest(new TLRPC.TL_messages_sendMessage(), (r,e) -> fail("leased submission failed"));
        stage.drain();
        failNative = false;
        empty();
    }
    static void channelDifferences() {
        var cm = getInstance(A);
        List<String> results = new ArrayList<>();
        RequestDelegate delegate = (response, error) -> {
            check((response == null) != (error == null), "expected one response or error");
            results.add(error == null ? "ok" : error.text);
        };
        for (String path : List.of("cancel", "clear", "submit", "serialize", "clearAndThrow",
                "parse", "empty", "success", "error", "replace", "lateClear")) {
            results.clear();
            var req = new TLRPC.TL_updates_getChannelDifference() {
                @Override TLObject deserializeResponse(NativeByteBuffer b, int magic, boolean strict) {
                    if (path.equals("parse")) throw new IllegalStateException("malformed response");
                    return super.deserializeResponse(b, magic, strict);
                }
            };
            if (path.equals("serialize")) req.duringSerialize = () -> { throw new IllegalStateException(); };
            clearDuringSubmit = path.equals("clearAndThrow");
            failNative = path.equals("submit") || clearDuringSubmit;
            int token = cm.sendRequest(req, delegate);
            stage.drain();
            clearDuringSubmit = failNative = false;
            if (path.equals("success") || path.equals("parse")) {
                // The release logger returns on parse failure. Preserve fail-fast logging for other tests.
                if (path.equals("parse")) {
                    try {
                        answer(A, token);
                        fail("expected the host logger to report a malformed response");
                    } catch (AssertionError e) {
                        if (!(e.getCause() instanceof IllegalStateException)) throw e;
                    }
                } else {
                    answer(A, token);
                }
            } else if (path.equals("error") || path.equals("empty")) {
                onRequestComplete(A, token, 0L, 400, path.equals("error") ? "CHANNEL_PRIVATE" : null, 0, 0, 0, 0);
            }
            if (path.equals("lateClear")) replace(A, NEXT);
            onRequestClear(A, token, path.equals("cancel"));
            onRequestClear(A, token, true);
            answer(A, token);
            if (path.equals("replace")) replace(A, FIRST);
            if (!path.equals("serialize") && !path.equals("submit") && !path.equals("clearAndThrow")) {
                check(results.isEmpty(), "callback ran off the stage queue: " + path);
            }
            stage.drain();
            String expected = path.equals("success") ? "ok" :
                    path.equals("error") ? "CHANNEL_PRIVATE" : "CHANNEL_DIFFERENCE_ABORTED";
            boolean stale = path.equals("replace") || path.equals("lateClear");
            check(results.equals(stale ? List.of() : List.of(expected)), "channel difference " + path + ": " + results);
            empty();
        }
    }
    public static void main(String[] args) {
        for (int slot : new int[]{A,B}) {
            AccountInstance.slots[slot] = new AccountInstance();
            managers[slot] = new ConnectionsManager(slot);
        }
        firstLogin();
        switching();
        pending();
        lateResponse();
        cancellations();
        delayedExecutors();
        logout();
        nativeEvents();
        failures();
        channelDifferences();
        new Diagnostics().test();
        System.out.println("PASS " + checks + " request/session assertions (production Java bridge, simulated JNI and queues)");
    }
}
'''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jdk", type=Path, required=True)
    jdk = parser.parse_args().jdk.resolve()
    with tempfile.TemporaryDirectory(prefix="wg-requests-") as folder:
        root = Path(folder)
        java = root / "ConnectionsManager.java"
        java.write_text(HARNESS.replace("/* PRODUCTION */", production()), encoding="utf-8")
        subprocess.run([jdk / "bin/javac", "-encoding", "UTF-8", "-d", root, java],
                       cwd=root, check=True, timeout=45)
        subprocess.run([jdk / "bin/java", "-cp", root, "ConnectionsManager"], cwd=root, check=True, timeout=45)


if __name__ == "__main__":
    main()
