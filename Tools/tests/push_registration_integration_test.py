#!/usr/bin/env python3
"""Run the actual FCM provider and registerDevice callbacks with controlled host queues."""

import argparse
from pathlib import Path
import subprocess
import tempfile


def block(source, signature):
    start = source.index(signature)
    opening = source.index("{", start)
    depth = 0
    for end in range(opening, len(source)):
        depth += (source[end] == "{") - (source[end] == "}")
        if depth == 0:
            return source[start:end + 1]
    raise AssertionError("Unclosed Java block: " + signature)


STUBS = """
import java.util.*;
import java.util.concurrent.BlockingQueue;
import java.util.concurrent.CountDownLatch;
import java.util.concurrent.LinkedBlockingQueue;
import java.util.concurrent.TimeUnit;
import java.util.function.Consumer;

class JSONObject {
    static final Object NULL = new Object();
    private final Map<String, Object> values = new HashMap<>();
    JSONObject(Object user, Object key, boolean hasCustom) {
        if (user != null) values.put("user_id", user);
        if (key != null) values.put("loc_key", key);
        if (hasCustom) values.put("custom", new JSONObject(null, null, false));
    }
    Object opt(String key) { return values.get(key); }
    boolean has(String key) { return values.containsKey(key); }
    String optString(String key) { return Objects.toString(values.get(key), ""); }
}
class TextUtils {
    static boolean isEmpty(String value) { return value == null || value.isEmpty(); }
    static boolean equals(String left, String right) { return Objects.equals(left, right); }
}
class SystemClock {
    static long now = 1000;
    static long elapsedRealtime() { return now; }
}
class TaskQueue {
    private final BlockingQueue<Runnable> pending = new LinkedBlockingQueue<>();
    boolean postRunnable(Runnable item) { return pending.add(item); }
    void runNext() throws InterruptedException {
        Runnable item = pending.poll(5, TimeUnit.SECONDS);
        if (item == null) throw new AssertionError("Expected a queued push task");
        item.run();
    }
    void drain() {
        int count = 0;
        while (!pending.isEmpty()) {
            if (++count > 1000) throw new AssertionError("Unexpected queue loop");
            pending.remove().run();
        }
    }
}
class Handler {
    final TaskQueue queue = new TaskQueue();
    boolean post(Runnable item) { return queue.postRunnable(item); }
}
class AndroidUtilities {
    static final TaskQueue ui = new TaskQueue();
    static void runOnUIThread(Runnable item) { ui.postRunnable(item); }
}
class Utilities {
    static final Random random = new Random(1);
    static final TaskQueue globalQueue = new TaskQueue();
    static final TaskQueue stageQueue = new TaskQueue();
    static int parseInt(CharSequence text) {
        return Integer.parseInt(text.toString().replaceAll("^[^0-9]+", ""));
    }
}
class BuildConfig { static boolean WEGRAM_FIREBASE_ENABLED, WEGRAM_PLAY_RELEASE; }
class WegramPushObservation { static void stop() {} static void fcm(int slot, long time) {} }
class BuildVars {
    static final boolean LOGS_ENABLED = false;
    static final boolean DEBUG_VERSION = false;
}
class SharedConfig {
    static int pushType = 2;
    static String pushString = "", pushStringStatus = "";
    static boolean pushStatSent;
    static long pushStringGetTimeStart, pushStringGetTimeEnd;
    static byte[] pushAuthKey;
    static void saveConfig() {}
    static void loadConfig() {}
}
class FileLog {
    static void d(String message) {}
    static void w(String message) {}
    static void e(String message, Throwable problem) {}
}
class ApplicationLoader {
    static Object applicationContext = new Object();
    static final Handler applicationHandler = new Handler();
    static int reconciliations;
    static void startPushService() { reconciliations++; }
    static void postInitApplication() {}
    static PushListenerController.IPushListenerServiceProvider getPushProvider() {
        return PushListenerController.GooglePushListenerServiceProvider.INSTANCE;
    }
}
class ConnectionResult { static final int SUCCESS = 0; }
class GoogleApiAvailability {
    private static final GoogleApiAvailability instance = new GoogleApiAvailability();
    static boolean available;
    static GoogleApiAvailability getInstance() { return instance; }
    int isGooglePlayServicesAvailable(Object context) { return available ? ConnectionResult.SUCCESS : 1; }
}
class FirebaseApp { static void initializeApp(Object context) {} }
class FirebaseMessaging {
    private static final FirebaseMessaging instance = new FirebaseMessaging();
    static final List<FakeTokenTask> tasks = new ArrayList<>();
    static boolean throwOnRequest;
    static FirebaseMessaging getInstance() { return instance; }
    FakeTokenTask getToken() {
        if (throwOnRequest) throw new IllegalStateException("SDK failure");
        FakeTokenTask task = new FakeTokenTask();
        tasks.add(task);
        return task;
    }
}
class FakeTokenTask {
    private Consumer<FakeTokenTask> listener;
    private boolean success;
    private String token;
    void addOnCompleteListener(Consumer<FakeTokenTask> listener) { this.listener = listener; }
    boolean isSuccessful() { return success; }
    String getResult() { return token; }
    void complete(boolean success, String token) {
        this.success = success;
        this.token = token;
        listener.accept(this);
    }
}
class UserConfig {
    static final int MAX_ACCOUNT_COUNT = 30;
    static int selectedAccount;
    static boolean failNextDisplayLookup;
    private static final UserConfig[] instances = new UserConfig[MAX_ACCOUNT_COUNT];
    static UserConfig getInstance(int account) {
        if (instances[account] == null) instances[account] = new UserConfig();
        return instances[account];
    }
    static UserConfig getAccountForDisplay(int account) {
        if (failNextDisplayLookup) {
            failNextDisplayLookup = false;
            throw new IllegalStateException("Cold account lookup did not complete");
        }
        return getInstance(account);
    }
    static boolean isAccountActivated(int account) { return getInstance(account).isClientActivated(); }
    static boolean isValidAccount(int account) { return account >= 0 && account < MAX_ACCOUNT_COUNT; }
    static int[] getActivatedAccounts() {
        return java.util.stream.IntStream.range(0, MAX_ACCOUNT_COUNT)
            .filter(UserConfig::isAccountActivated).toArray();
    }
    long owner, session;
    boolean registeredForPush;
    int saves;
    void login(long id) { owner = id; session++; registeredForPush = false; }
    long getClientUserId() { return owner; }
    long getLocalDataSession(long user) { return owner != 0 && owner == user ? session : 0; }
    String getNotificationSessionId() { return Long.toString(session); }
    boolean isClientActivated() { return owner != 0; }
    void saveConfig(boolean full) { saves++; }
}
class BackgroundConnectionPolicy {
    static int extraEnabled = -1;
    static boolean foreground = true;
    static boolean allowsAutomaticNetwork(int account) {
        return isConnectionEnabled(account) || foreground && account == UserConfig.selectedAccount;
    }
    static boolean isConnectionEnabled(int account) { return account < 10 || account == extraEnabled; }
}
class TLRPC {
    static class TL_boolTrue {}
    static class TL_error {
        final String text;
        TL_error(String text) { this.text = text; }
    }
    static class TL_jsonNull {}
    static class TL_help_saveAppLog { List<TL_inputAppEvent> events = new ArrayList<>(); }
    static class TL_inputAppEvent { double time; long peer; String type; Object data; }
}
class TL_account {
    static class registerDevice {
        int token_type;
        String token;
        boolean no_muted;
        byte[] secret;
        final ArrayList<Long> other_uids = new ArrayList<>();
    }
}
class ConnectionsManager {
    private static final ConnectionsManager[] instances = new ConnectionsManager[UserConfig.MAX_ACCOUNT_COUNT];
    static ConnectionsManager getInstance(int account) {
        if (instances[account] == null) instances[account] = new ConnectionsManager();
        return instances[account];
    }
    interface Callback { void complete(Object response, TLRPC.TL_error error); }
    static class Registration {
        final TL_account.registerDevice request;
        final Callback callback;
        Registration(TL_account.registerDevice request, Callback callback) {
            this.request = request;
            this.callback = callback;
        }
        void succeed() { callback.complete(new TLRPC.TL_boolTrue(), null); }
        void fail(String error) { callback.complete(null, new TLRPC.TL_error(error)); }
    }
    static String publishedToken;
    static int wakeups;
    static void onInternalPushReceived(int account) { wakeups++; }
    int partialResumes;
    void resumeNetworkMaybe() { partialResumes++; }
    static void setRegId(String token, int type, String status) { publishedToken = token; }
    final List<Registration> sent = new ArrayList<>();
    void sendRequest(Object request, Callback callback) {
        if (request instanceof TL_account.registerDevice) {
            sent.add(new Registration((TL_account.registerDevice) request, callback));
        }
    }
}
"""


HARNESS = """
public class PushRegistrationIntegrationHarness {
    private static int checks;

    private static void check(boolean condition, String reason) {
        checks++;
        if (!condition) throw new AssertionError(reason);
    }

    private static void drain() {
        AndroidUtilities.ui.drain();
        Utilities.globalQueue.drain();
        AndroidUtilities.ui.drain();
    }

    private static void requestToken(long later) {
        SystemClock.now += later;
        ApplicationLoader.getPushProvider().onRequestPushToken();
        drain();
    }

    private static void refreshToken(String token) {
        new GcmPushListenerService().onNewToken(token);
        drain();
    }

    private static Thread startRemotePush() throws InterruptedException {
        Thread listener = new Thread(() -> PushListenerController.processRemoteMessage(2, "test", 0));
        listener.setDaemon(true);
        listener.start();
        ApplicationLoader.applicationHandler.queue.runNext();
        Utilities.stageQueue.runNext();
        return listener;
    }

    private static void checkIndependentCompletion(boolean play) throws InterruptedException {
        BuildConfig.WEGRAM_PLAY_RELEASE = play;
        PushListenerController.testPayload = new JSONObject(100L, "MESSAGE_TEXT", true);
        Thread first = startRemotePush();
        Thread second = startRemotePush();
        check(first.isAlive() && second.isAlive(), "both callbacks wait while delivery is pending");

        AndroidUtilities.ui.runNext();
        first.join(5_000);
        second.join(200);
        check(!first.isAlive() && second.isAlive(), "one push cannot complete a concurrent push");

        AndroidUtilities.ui.runNext();
        second.join(5_000);
        check(!second.isAlive(), "the second callback returns on its own completion");

        Thread later = startRemotePush();
        later.join(200);
        check(later.isAlive(), "a subsequent push does not reuse an earlier completion");
        later.interrupt();
        later.join(5_000);
        check(!later.isAlive() && later.isInterrupted(), "interrupted callback preserves interrupt status");
        AndroidUtilities.ui.runNext();
    }

    private static void checkPendingRegistrationRecovery() {
        BuildConfig.WEGRAM_PLAY_RELEASE = false;
        UserConfig.selectedAccount = 0;
        BackgroundConnectionPolicy.extraEnabled = 27;
        for (int slot : new int[] {3, 5, 6, 7, 8, 27}) {
            UserConfig.getInstance(slot).login(100 + slot);
        }
        refreshToken("direct-recovery");
        ConnectionsManager loggedOut = ConnectionsManager.getInstance(3);
        ConnectionsManager replaced = ConnectionsManager.getInstance(5);
        ConnectionsManager limited = ConnectionsManager.getInstance(6);
        ConnectionsManager ready = ConnectionsManager.getInstance(7);
        ConnectionsManager pending = ConnectionsManager.getInstance(8);
        ConnectionsManager sleeping = ConnectionsManager.getInstance(27);
        for (ConnectionsManager manager : List.of(loggedOut, replaced, limited, ready, pending, sleeping)) {
            check(manager.sent.size() == 1 && manager.partialResumes == 0,
                    "a new registration sends one RPC without an extra network wake");
        }
        ConnectionsManager.Registration original = pending.sent.get(0);
        limited.sent.get(0).fail("FLOOD_WAIT_180");
        ready.sent.get(0).succeed();
        drain();
        BackgroundConnectionPolicy.extraEnabled = -1;
        UserConfig.getInstance(3).login(0);
        MessagesController.getInstance(3).resetRegistrationForTest();
        PushListenerController.onAccountLoggedOut(3);
        UserConfig.getInstance(5).login(105); // Same user, different login while an old callback is pending.

        SystemClock.now += 59_999;
        PushListenerController.registerEnabledAccounts();
        drain();
        check(pending.partialResumes == 0 && pending.sent.size() == 1, "no wake before the first deadline");
        SystemClock.now++;
        PushListenerController.onFirebaseRecoveryOpportunity();
        drain();
        check(pending.partialResumes == 1 && pending.sent.size() == 1 && pending.sent.get(0) == original,
                "a recovery opportunity resumes the outstanding Direct RPC at 60 seconds");
        check(!PushListenerController.isFirebaseReady(8) && !UserConfig.getInstance(8).registeredForPush,
                "a partial network resume does not acknowledge a registration");
        PushListenerController.registerEnabledAccounts();
        drain();
        SystemClock.now += 59_999;
        PushListenerController.registerEnabledAccounts();
        drain();
        check(pending.partialResumes == 1 && pending.sent.size() == 1, "no second wake within the next minute");
        check(ready.partialResumes == 0 && ready.sent.size() == 1 && PushListenerController.isFirebaseReady(7),
                "a healthy account keeps its acknowledgement without a network wake");
        check(limited.partialResumes == 0 && limited.sent.size() == 1, "resume cannot bypass a flood wait");
        check(sleeping.partialResumes == 0 && sleeping.sent.size() == 1, "a demoted account stays asleep");
        check(loggedOut.partialResumes == 0 && loggedOut.sent.size() == 1, "logout retires the pending registration");
        check(replaced.partialResumes == 0 && replaced.sent.size() == 1, "do not wake an earlier login's request");
        original.succeed();
        drain();
        check(PushListenerController.isFirebaseReady(8) && pending.sent.size() == 1,
                "the original RPC can still confirm the resumed account");

        BuildConfig.WEGRAM_PLAY_RELEASE = true;
        UserConfig.getInstance(4).login(104);
        ConnectionsManager play = ConnectionsManager.getInstance(4);
        refreshToken("play-recovery");
        SystemClock.now += 60_000;
        PushListenerController.onFirebaseRecoveryOpportunity();
        drain();
        check(play.partialResumes == 0 && play.sent.size() == 1 && !PushListenerController.isFirebaseReady(4),
                "Play does not use Direct's partial resume for a pending registration");
    }

    public static void main(String[] args) throws InterruptedException {
        UserConfig owner = UserConfig.getInstance(0);
        UserConfig other = UserConfig.getInstance(1);
        owner.login(100);
        other.login(101);
        List<ConnectionsManager.Registration> first = ConnectionsManager.getInstance(0).sent;
        List<ConnectionsManager.Registration> second = ConnectionsManager.getInstance(1).sent;

        requestToken(0);
        check(FirebaseMessaging.tasks.isEmpty(), "non-FCM build never requests SDK token");
        BuildConfig.WEGRAM_FIREBASE_ENABLED = true;
        requestToken(0);
        check("__NO_GOOGLE_PLAY_SERVICES__".equals(SharedConfig.pushStringStatus)
                && !PushListenerController.isFirebaseReady(0), "Google service loss triggers fallback");
        GoogleApiAvailability.available = true;
        requestToken(60_000);
        check(FirebaseMessaging.tasks.size() == 1, "a valid GMS check starts SDK retrieval");
        requestToken(0);
        check(FirebaseMessaging.tasks.size() == 1, "duplicate recovery opportunity deduplicates in-flight probe");
        FirebaseMessaging.tasks.get(0).complete(false, null);
        drain();
        check("__FIREBASE_FAILED__".equals(SharedConfig.pushStringStatus)
                && !PushListenerController.isFirebaseReady(0), "SDK failure keeps fallback active");

        FirebaseMessaging.throwOnRequest = true;
        requestToken(60_000);
        check("__FIREBASE_FAILED__".equals(SharedConfig.pushStringStatus)
                && first.isEmpty(), "synchronous SDK exception cannot register a token");
        FirebaseMessaging.throwOnRequest = false;
        requestToken(60_000);
        FirebaseMessaging.tasks.get(1).complete(true, "");
        drain();
        check(SharedConfig.pushString.isEmpty() && !PushListenerController.isFirebaseReady(1),
                "empty SDK result keeps fallback active");

        requestToken(60_000);
        requestToken(120_000);
        refreshToken("replacement-A");
        check("replacement-A".equals(SharedConfig.pushString) && first.size() == 1 && second.size() == 1,
                "onNewToken registers every active native account");
        check(first.get(0).request.other_uids.equals(List.of(101L)), "native registration retains other active IDs");
        FirebaseMessaging.tasks.get(2).complete(true, "older-sdk-token");
        FirebaseMessaging.tasks.get(3).complete(false, null);
        drain();
        check("replacement-A".equals(SharedConfig.pushString)
                && "replacement-A".equals(ConnectionsManager.publishedToken) && first.size() == 1,
                "both stale SDK success and stale SDK failure are ignored after onNewToken");
        check(!PushListenerController.isFirebaseReady(0) && !PushListenerController.isFirebaseReady(1),
                "SDK token alone is insufficient");

        first.get(0).succeed();
        drain();
        int savedBeforeRepeat = owner.saves;
        refreshToken("replacement-A");
        check(owner.registeredForPush && owner.saves == savedBeforeRepeat && first.size() == 1 && second.size() == 1,
                "repeat token neither invalidates good ack nor duplicates in-flight request");
        check(PushListenerController.isFirebaseReady(0) && !PushListenerController.isFirebaseReady(1),
                "per-account ack does not leak to the other account");

        refreshToken("replacement-B");
        check(!owner.registeredForPush && first.size() == 2 && second.size() == 1,
                "new epoch resets readiness and waits on earlier in-flight request");
        second.get(0).succeed();
        drain();
        check(!other.registeredForPush && "replacement-B".equals(SharedConfig.pushString)
                && second.size() == 2 && "replacement-B".equals(second.get(1).request.token),
                "stale registration ack cannot publish old token or account success");
        second.get(1).fail("FLOOD_WAIT_120");
        first.get(1).succeed();
        drain();
        check(owner.registeredForPush && !other.registeredForPush
                && PushListenerController.isFirebaseReady(0) && !PushListenerController.isFirebaseReady(1),
                "one failed native registration is isolated");
        SystemClock.now += 61_000;
        MessagesController.getInstance(1).registerForPush(2, "replacement-B");
        drain();
        check(second.size() == 2, "per-account FLOOD_WAIT delays a retry beyond the local throttle");
        SystemClock.now += 60_000;
        MessagesController.getInstance(1).registerForPush(2, "replacement-B");
        drain();
        check(second.size() == 3, "later recovery opportunity can retry");
        second.get(2).succeed();
        drain();
        check(PushListenerController.isFirebaseReady(1), "valid native retry recovers the second account");

        UserConfig newcomer = UserConfig.getInstance(9);
        newcomer.login(109);
        MessagesController controller = MessagesController.getInstance(9);
        List<ConnectionsManager.Registration> last = ConnectionsManager.getInstance(9).sent;
        controller.registerForPush(2, "replacement-B");
        newcomer.login(109);
        drain();
        check(last.isEmpty(), "queued wrapper retains the exact session even for the same owner");
        controller.registerForPush(2, "replacement-B");
        drain();
        controller.resetRegistrationForTest();
        newcomer.login(900);
        controller.registerForPush(2, "replacement-B");
        drain();
        check(last.size() == 2, "new login can register while old callback remains pending");
        last.get(0).succeed();
        drain();
        controller.registerForPush(2, "replacement-B");
        drain();
        check(last.size() == 2 && !newcomer.registeredForPush && !PushListenerController.isFirebaseReady(9),
                "old session ack neither registers the replacement nor unlocks its in-flight request");
        last.get(1).succeed();
        drain();
        check(PushListenerController.isFirebaseReady(9), "the new session's own ack succeeds");

        GoogleApiAvailability.available = false;
        requestToken(60_000);
        check(!PushListenerController.isFirebaseReady(0) && !PushListenerController.isFirebaseReady(9)
                && ConnectionsManager.publishedToken == null, "rechecking GMS detects service loss");
        GoogleApiAvailability.available = true;
        requestToken(60_000);
        FirebaseMessaging.tasks.get(4).complete(true, "replacement-B");
        drain();
        check(!PushListenerController.isFirebaseReady(0) && first.size() == 3,
                "recovery with a repeat token still requests fresh ack after provider loss");
        first.get(2).succeed();
        drain();
        check(PushListenerController.isFirebaseReady(0), "provider and current account both recover");

        int beforeRotatedFloodWait = second.size();
        second.get(beforeRotatedFloodWait - 1).fail("FLOOD_PREMIUM_WAIT_120");
        drain();
        refreshToken("replacement-C");
        check(second.size() == beforeRotatedFloodWait,
                "token rotation cannot bypass account's service-imposed wait");
        SystemClock.now += 120_000;
        MessagesController.getInstance(1).registerForPush(2, "replacement-C");
        drain();
        check(second.size() == beforeRotatedFloodWait + 1
                && "replacement-C".equals(second.get(second.size() - 1).request.token),
                "after the wait, registration resumes with the current token");

        UserConfig.getInstance(28).login(128);
        UserConfig.getInstance(28).registeredForPush = true;
        UserConfig.getInstance(29).login(129);
        List<ConnectionsManager.Registration> sleeping = ConnectionsManager.getInstance(29).sent;
        PushListenerController.registerEnabledAccounts();
        drain();
        check(sleeping.isEmpty(), "a dormant new token is not registered in bulk");
        int wakeups = ConnectionsManager.wakeups;
        PushListenerController.wakeForTest(29);
        check(ConnectionsManager.wakeups == wakeups, "a dormant connection is not woken for push handling");
        UserConfig.selectedAccount = 29;
        PushListenerController.registerForegroundAccount();
        drain();
        check(sleeping.isEmpty(), "foreground selection does not enroll a sleeping Direct slot");
        check(PushListenerController.processForTest(29, "MESSAGE_TEXT"),
                "a visible selected Direct slot can handle an authenticated push already delivered");
        BackgroundConnectionPolicy.foreground = false;
        int directInit = PushListenerController.queuedInitializations;
        CountDownLatch directRoutine = PushListenerController.preflightForTest(new JSONObject(129L, "MESSAGE_TEXT", true));
        check(directRoutine.getCount() == 0 && PushListenerController.queuedInitializations == directInit,
                "a routine sleeping Direct push is dropped before app initialization");
        check(PushListenerController.processForTest(29, "SESSION_REVOKE")
                && PushListenerController.processForTest(29, "OAUTH_REQUEST")
                && PushListenerController.processForTest(29, "MESSAGE_WALLET_TONCONNECT_REQUEST_DAPP")
                && PushListenerController.processForTest(29, "CONF_CALL_REQUEST")
                && PushListenerController.processForTest(29, "CONF_VIDEOCALL_REQUEST")
                && PushListenerController.processForTest(29, "CONF_CALL_MISSED"),
                "authenticated security, wallet and call events stay available on a sleeping Direct slot");
        BackgroundConnectionPolicy.foreground = true;
        BackgroundConnectionPolicy.extraEnabled = 29;
        PushListenerController.registerEnabledAccounts();
        drain();
        check(sleeping.size() == 1, "explicit Direct promotion requests registration");
        check(sleeping.get(0).request.other_uids.contains(128L),
                "published membership retains a previously registered sleeping account");
        BackgroundConnectionPolicy.extraEnabled = -1;

        BuildConfig.WEGRAM_PLAY_RELEASE = true;
        refreshToken("play-token");
        check(sleeping.size() == 1, "Play token publication skips a selected sleeping slot");
        PushListenerController.registerForegroundAccount();
        drain();
        check(sleeping.size() == 1, "opening the sleeping Play account does not register it");
        check(PushListenerController.processForTest(29, "MESSAGE_TEXT"),
                "the selected visible Play slot may process authenticated push already delivered");
        BackgroundConnectionPolicy.foreground = false;
        check(!PushListenerController.processForTest(29, "MESSAGE_TEXT")
                && PushListenerController.processForTest(0, "MESSAGE_TEXT")
                && PushListenerController.processForTest(29, "SESSION_REVOKE"),
                "only routine sleeping payloads are skipped; active messages and authenticated revocation remain");

        UserConfig.getInstance(28).registeredForPush = true;
        SystemClock.now += 61_000;
        MessagesController.getInstance(0).refreshPushRegistration();
        drain();
        List<Long> playOtherUsers = first.get(first.size() - 1).request.other_uids;
        check(playOtherUsers.contains(101L) && !playOtherUsers.contains(128L) && !playOtherUsers.contains(129L),
                "Play registration includes other opted-in accounts, excluding previously registered sleepers");

        sleeping.get(0).succeed();
        drain();
        BackgroundConnectionPolicy.extraEnabled = 29;
        PushListenerController.registerEnabledAccounts();
        drain();
        check(sleeping.size() == 2, "promoting a sleeping Play slot registers the current token");
        sleeping.get(1).succeed();
        drain();
        check(PushListenerController.isFirebaseReady(29), "promoted Play slot reaches verified readiness");
        BackgroundConnectionPolicy.extraEnabled = -1;
        PushListenerController.registerEnabledAccounts();
        drain();
        check(!PushListenerController.isFirebaseReady(29), "demoting a Play slot immediately masks readiness");
        BackgroundConnectionPolicy.extraEnabled = 29;
        PushListenerController.registerEnabledAccounts();
        drain();
        check(sleeping.size() == 2 && PushListenerController.isFirebaseReady(29),
                "repromoting the still-registered slot immediately restores its acknowledged readiness");
        refreshToken("play-token-rotated");
        check(sleeping.size() == 3 && !PushListenerController.isFirebaseReady(29),
                "rotating the token invalidates the old acknowledgement and sends a new registration");
        BackgroundConnectionPolicy.extraEnabled = -1;
        PushListenerController.registerEnabledAccounts();
        sleeping.get(2).succeed();
        drain();
        check(!PushListenerController.isFirebaseReady(29), "in-flight success cannot mark a sleeping Play slot ready");
        BackgroundConnectionPolicy.extraEnabled = 29;
        PushListenerController.registerEnabledAccounts();
        drain();
        check(sleeping.size() == 3 && PushListenerController.isFirebaseReady(29),
                "an authenticated late acknowledgement is usable after promotion on the same login and token");
        BackgroundConnectionPolicy.extraEnabled = -1;
        refreshToken("play-token-new");
        check(sleeping.size() == 3 && !PushListenerController.isFirebaseReady(29),
                "a new token is not registered while the Play slot remains asleep");
        BackgroundConnectionPolicy.extraEnabled = 29;
        PushListenerController.registerEnabledAccounts();
        drain();
        check(sleeping.size() == 4 && !PushListenerController.isFirebaseReady(29),
                "promotion requests the new token when its acknowledgement is absent");
        sleeping.get(3).succeed();
        drain();
        check(PushListenerController.isFirebaseReady(29), "promotion restores readiness after a fresh acknowledgement");

        BackgroundConnectionPolicy.extraEnabled = -1;
        int beforeInit = PushListenerController.queuedInitializations;
        CountDownLatch routine = PushListenerController.preflightForTest(new JSONObject(129L, "MESSAGE_TEXT", true));
        check(routine.getCount() == 0 && PushListenerController.queuedInitializations == beforeInit,
                "authenticated sleeping message completes before whole-app startup");
        CountDownLatch malformed = PushListenerController.preflightForTest(null);
        CountDownLatch unknown = PushListenerController.preflightForTest(new JSONObject(null, "MESSAGE_TEXT", true));
        CountDownLatch invalidEnvelope = PushListenerController.preflightForTest(new JSONObject(129L, "MESSAGE_TEXT", false));
        CountDownLatch security = PushListenerController.preflightForTest(new JSONObject(129L, "SESSION_REVOKE", true));
        check(PushListenerController.queuedInitializations == beforeInit + 4,
                "malformed and ownerless packets, malformed envelopes and revocation keep the normal routing path");
        drain();
        check(malformed.getCount() == 0 && unknown.getCount() == 0 && invalidEnvelope.getCount() == 0
                && security.getCount() == 0 && PushListenerController.fallbacks == 3 && PushListenerController.deliveries == 1,
                "fallback packets finish without becoming visible notifications or targeting the selected account");
        check(PushListenerController.processForTest(29, "AUTH_UNKNOWN")
                && PushListenerController.processForTest(29, "AUTH_REGION"),
                "upstream account-security types are not rejected by the sleeping filter");

        BackgroundConnectionPolicy.foreground = true;
        CountDownLatch dismissed = PushListenerController.preflightForTest(new JSONObject(129L, "MESSAGE_TEXT", true));
        check(dismissed.getCount() == 1, "visible selected sleeping account passes preflight without enrolling");
        BackgroundConnectionPolicy.foreground = false;
        drain();
        check(dismissed.getCount() == 0 && PushListenerController.suppressedAfterInit == 1,
                "screen changes are rechecked before notification routing");
        CountDownLatch enabledFirst = PushListenerController.preflightForTest(new JSONObject(100L, "MESSAGE_TEXT", true));
        CountDownLatch enabledSecond = PushListenerController.preflightForTest(new JSONObject(101L, "MESSAGE_TEXT", true));
        check(enabledFirst != enabledSecond && enabledFirst.getCount() == 1 && enabledSecond.getCount() == 1,
                "enabled accounts can keep independent packets in flight");
        drain();
        check(enabledFirst.getCount() == 0 && enabledSecond.getCount() == 0 && PushListenerController.deliveries == 3,
                "neither enabled account is swallowed by the sleeping filter");

        UserConfig.failNextDisplayLookup = true;
        CountDownLatch coldProbeFailed = PushListenerController.preflightForTest(new JSONObject(129L, "SESSION_REVOKE", true));
        check(!UserConfig.failNextDisplayLookup && coldProbeFailed.getCount() == 1,
                "a one-shot account lookup failure defers the authenticated packet instead of dropping it");
        drain();
        check(coldProbeFailed.getCount() == 0 && PushListenerController.deliveries == 4
                && PushListenerController.fallbacks == 3,
                "the normal route receives the security packet, with no decryption-failure fallback");

        for (boolean play : new boolean[] {false, true}) {
            BuildConfig.WEGRAM_PLAY_RELEASE = play;
            int initializations = PushListenerController.queuedInitializations;
            CountDownLatch missing = PushListenerController.preflightForTest(new JSONObject(129L, null, true));
            CountDownLatch empty = PushListenerController.preflightForTest(new JSONObject(129L, "", true));
            check(missing.getCount() == 0 && empty.getCount() == 0
                    && PushListenerController.queuedInitializations == initializations,
                    "owner-bound silent push for a sleeping account skips cold initialization");

            CountDownLatch ownerless = PushListenerController.preflightForTest(new JSONObject(null, "", true));
            CountDownLatch nullKey = PushListenerController.preflightForTest(new JSONObject(129L, JSONObject.NULL, true));
            CountDownLatch numericKey = PushListenerController.preflightForTest(new JSONObject(129L, 123, true));
            CountDownLatch missingCustom = PushListenerController.preflightForTest(new JSONObject(129L, "", false));
            CountDownLatch enabled = PushListenerController.preflightForTest(new JSONObject(100L, null, true));
            BackgroundConnectionPolicy.foreground = true;
            CountDownLatch visible = PushListenerController.preflightForTest(new JSONObject(129L, "", true));
            check(ownerless.getCount() == 1 && nullKey.getCount() == 1 && numericKey.getCount() == 1
                    && missingCustom.getCount() == 1 && enabled.getCount() == 1 && visible.getCount() == 1,
                    "uncertain packets and accounts allowed to sync keep normal routing");
            drain();
            check(ownerless.getCount() == 0 && nullKey.getCount() == 0 && numericKey.getCount() == 0
                    && missingCustom.getCount() == 0 && enabled.getCount() == 0 && visible.getCount() == 0,
                    "normal routing receives and completes packets retained by the prefilter");
            BackgroundConnectionPolicy.foreground = false;
        }
        checkIndependentCompletion(false);
        checkIndependentCompletion(true);
        checkPendingRegistrationRecovery();

        System.out.println("PASS " + checks + " integration assertions using actual FCM and registration callbacks.");
    }
}
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--javac", default="javac")
    parser.add_argument("--java", default="java")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    source = root / "TMessagesProj/src/main/java/org/telegram/messenger"
    messages = (source / "MessagesController.java").read_text(encoding="utf-8")
    pushes = (source / "PushListenerController.java").read_text(encoding="utf-8")
    entry = block(pushes, "public static void processRemoteMessage(")
    assert entry.index("SharedConfig.loadConfig()") < entry.index("filterAndProcessPush(")
    assert "countDownLatch.await(15, TimeUnit.SECONDS)" in entry
    assert "WEGRAM_PLAY_RELEASE" not in entry and "ApplicationLoader.postInitApplication()" not in entry
    preflight = block(pushes, "private static void filterAndProcessPush(")
    assert preflight.index("decodeRemoteMessage") < preflight.index("PushAccountRouter.findAccount")
    assert preflight.index("shouldProcessAuthenticatedPush") < preflight.index("() -> json")
    processing = block(pushes, "private static void initializeAndProcessRemoteMessage(")
    assert processing.index("ApplicationLoader.postInitApplication") < processing.index("payload.read")
    assert processing.index("PushAccountRouter.findAccount") < processing.index("shouldProcessAuthenticatedPush")
    assert processing.index("shouldProcessAuthenticatedPush") < processing.index("getNotificationSessionId")
    gcm = (source / "GcmPushListenerService.java").read_text(encoding="utf-8")
    registered_fields = messages.split("    private boolean registeringForPush;", 1)[1].split(
        "    private boolean resetingDialogs;", 1)[0]
    cleanup = messages.split("        offlineSent = false;\n", 1)[1].split(
        "        getDifferenceFirstSync = true;", 1)[0]
    push_methods = pushes.split("    private static final FirebasePushState ", 1)[1].split(
        "    public static void processRemoteMessage(", 1)[0]
    controllers = """
class MessagesController {
    private static final MessagesController[] accounts = new MessagesController[UserConfig.MAX_ACCOUNT_COUNT];
    static MessagesController getInstance(int slot) {
        if (accounts[slot] == null) accounts[slot] = new MessagesController(slot);
        return accounts[slot];
    }
    private final int currentAccount;
    MessagesController(int account) { currentAccount = account; }
    UserConfig getUserConfig() { return UserConfig.getInstance(currentAccount); }
    ConnectionsManager getConnectionsManager() { return ConnectionsManager.getInstance(currentAccount); }
    private boolean registeringForPush;
""" + registered_fields + "\nvoid resetRegistrationForTest() {\n" + cleanup + "}\n" + "\n".join(
        block(messages, signature) for signature in (
            "public void registerForPush(", "public void refreshPushRegistration()",
            "private void registerForPush(", "private void addOtherPushAccounts("
        )
    ) + "}"
    push_controller = """
class PushListenerController {
    static final int PUSH_TYPE_FIREBASE = 2;
    @interface PushType {}
    static void wakeForTest(int account) { wakeConnectionForPush(account); }
    static boolean processForTest(int account, String key) { return shouldProcessAuthenticatedPush(account, key); }
    static int queuedInitializations, deliveries, fallbacks, suppressedAfterInit;
    static JSONObject testPayload;
    static CountDownLatch preflightForTest(JSONObject data) {
        testPayload = data;
        CountDownLatch completion = new CountDownLatch(1);
        filterAndProcessPush("FCM", "test", 0, completion, SystemClock.elapsedRealtime());
        return completion;
    }
    private static JSONObject decodeRemoteMessage(String data) {
        if (testPayload == null) throw new IllegalArgumentException("Malformed ciphertext");
        return testPayload;
    }
    private static void initializeAndProcessRemoteMessage(String tag, PushPayload payload, long time,
                                                          CountDownLatch completion) {
        queuedInitializations++;
        AndroidUtilities.runOnUIThread(() -> {
            try {
                JSONObject json = payload.read();
                int account = PushAccountRouter.findAccount(json.opt("user_id"));
                if (account < 0 || !json.has("custom")) {
                    fallbacks++;
                } else if (shouldProcessAuthenticatedPush(account, json.optString("loc_key"))) {
                    deliveries++;
                } else {
                    suppressedAfterInit++;
                }
            } catch (Throwable error) {
                fallbacks++;
            } finally {
                completion.countDown();
            }
        });
    }
    private static final FirebasePushState """ + push_methods + "\n" + entry + "\n" + preflight + "\n" + block(
        pushes, "private interface PushPayload"
    ) + "\n" + block(
        pushes, "public interface IPushListenerServiceProvider"
    ) + "\n" + block(pushes, "public final static class GooglePushListenerServiceProvider") + "\n}"
    gcm_service = "\nclass GcmPushListenerService {\n" + block(
        gcm, "public void onNewToken("
    ).replace("@NonNull ", "") + "\n}"
    with tempfile.TemporaryDirectory(prefix="push-registration-", dir=root / "Tools/tests") as temp:
        directory = Path(temp)
        harness = directory / "PushRegistrationIntegrationHarness.java"
        harness.write_text("package org.telegram.messenger;\n" + STUBS + controllers + push_controller
                           + gcm_service + HARNESS, encoding="utf-8")
        subprocess.run([args.javac, "-encoding", "UTF-8", "-d", str(directory),
                        str(source / "FirebasePushState.java"), str(source / "PushAccountRouter.java"),
                        str(harness)], check=True, timeout=120)
        subprocess.run([args.java, "-cp", str(directory),
                        "org.telegram.messenger.PushRegistrationIntegrationHarness"], check=True, timeout=60)
    print("Limits: Firebase, native RPC, UI scheduling and service effects are fakes. No notification delivery tested.")


if __name__ == "__main__":
    main()
