#!/usr/bin/env python3
"""Exercise the real push policy and wiring with deterministic Android and RPC host doubles."""

import argparse
from pathlib import Path
import shutil
import subprocess
import tempfile


def method(source, signature):
    start = source.index(signature)
    opening = source.index('{', start)
    depth = 0
    for end in range(opening, len(source)):
        depth += (source[end] == '{') - (source[end] == '}')
        if depth == 0:
            return source[start:end + 1]
    raise AssertionError('Missing closing brace: ' + signature)


STUBS = {
    'android/content/SharedPreferences.java': '''package android.content;
import java.util.HashMap;
import java.util.Map;
public class SharedPreferences {
    private final Map<String, Boolean> values = new HashMap<>();
    public boolean failNextCommit;
    public int applyCalls;
    public boolean contains(String key) { return values.containsKey(key); }
    public boolean getBoolean(String key, boolean fallback) { return values.getOrDefault(key, fallback); }
    public Editor edit() { return new Editor(); }
    public class Editor {
        private final Map<String, Boolean> pending = new HashMap<>();
        private boolean clear;
        public Editor putBoolean(String key, boolean value) { pending.put(key, value); return this; }
        public Editor remove(String key) { pending.put(key, null); return this; }
        public Editor clear() { clear = true; return this; }
        public boolean commit() {
            if (clear) values.clear();
            pending.forEach((key, value) -> { if (value == null) values.remove(key); else values.put(key, value); });
            boolean success = !failNextCommit;
            failNextCommit = false;
            return success;
        }
        public void apply() { applyCalls++; commit(); }
    }
}''',
    'android/content/Intent.java': '''package android.content;
public class Intent { public Intent(Context context, Class<?> target) {} }''',
    'android/content/Context.java': '''package android.content;
import java.util.Map;
import java.util.concurrent.ConcurrentHashMap;
public class Context {
    public static final int MODE_PRIVATE = 0;
    private final Map<String, SharedPreferences> preferences = new ConcurrentHashMap<>();
    private final Map<String, Integer> preferenceOpens = new ConcurrentHashMap<>();
    public int foregroundStarts, plainStarts, stops;
    public boolean rejectStart, rejectStop;
    public SharedPreferences getSharedPreferences(String name, int mode) {
        preferenceOpens.merge(name, 1, Integer::sum);
        return preferences.computeIfAbsent(name, key -> new SharedPreferences());
    }
    public int preferenceOpens(String name) { return preferenceOpens.getOrDefault(name, 0); }
    public Object startForegroundService(Intent intent) {
        foregroundStarts++;
        if (rejectStart) throw new IllegalStateException("background start denied");
        return new Object();
    }
    public Object startService(Intent intent) {
        plainStarts++;
        if (rejectStart) throw new SecurityException("service permission denied");
        return new Object();
    }
    public boolean stopService(Intent intent) {
        stops++;
        if (rejectStop) throw new IllegalStateException("stop denied");
        return true;
    }
}''',
    'android/app/Activity.java': 'package android.app; public class Activity {}',
    'android/app/Notification.java': 'package android.app; public class Notification {}',
    'android/app/Service.java': '''package android.app;
import android.content.Intent;
public class Service {
    public static final int START_STICKY = 1, START_NOT_STICKY = 2, STOP_FOREGROUND_REMOVE = 1;
    public static boolean rejectPromotion;
    public int foregroundStarts, foregroundStops, selfStops;
    public void onCreate() {}
    public void onDestroy() {}
    public int onStartCommand(Intent intent, int flags, int startId) { return START_NOT_STICKY; }
    public void startForeground(int id, Notification notification, int type) { startForeground(id, notification); }
    public void startForeground(int id, Notification notification) {
        foregroundStarts++;
        if (rejectPromotion) throw new IllegalStateException("promotion denied");
    }
    public void stopForeground(int flags) { foregroundStops++; }
    public void stopForeground(boolean remove) { foregroundStops++; }
    public void stopSelf() { selfStops++; }
}''',
    'android/content/pm/ServiceInfo.java': '''package android.content.pm;
public class ServiceInfo { public static final int FOREGROUND_SERVICE_TYPE_SPECIAL_USE = 1; }''',
    'android/os/Build.java': '''package android.os;
public class Build {
    public static class VERSION { public static int SDK_INT = 36; }
    public static class VERSION_CODES { public static final int N = 24; }
}''',
    'android/os/SystemClock.java': '''package android.os;
public class SystemClock {
    public static long now = 1000;
    public static long elapsedRealtime() { return now; }
}''',
    'android/text/TextUtils.java': '''package android.text;
import java.util.Objects;
public class TextUtils {
    public static boolean isEmpty(CharSequence text) { return text == null || text.length() == 0; }
    public static boolean equals(CharSequence left, CharSequence right) { return Objects.equals(left, right); }
}''',
    'com/google/android/gms/common/ConnectionResult.java': '''package com.google.android.gms.common;
public class ConnectionResult { public static final int SUCCESS = 0; }''',
    'com/google/android/gms/common/GoogleApiAvailability.java': '''package com.google.android.gms.common;
import android.content.Context;
public class GoogleApiAvailability {
    public static boolean available;
    public static int checks;
    public static GoogleApiAvailability getInstance() { return new GoogleApiAvailability(); }
    public int isGooglePlayServicesAvailable(Context context) { checks++; return available ? 0 : 1; }
}''',
    'com/google/firebase/FirebaseApp.java': '''package com.google.firebase;
import android.content.Context;
public class FirebaseApp { public static void initializeApp(Context context) {} }''',
    'com/google/firebase/messaging/FirebaseMessaging.java': '''package com.google.firebase.messaging;
import java.util.ArrayDeque;
import java.util.Queue;
import java.util.function.Consumer;
public class FirebaseMessaging {
    private static final Queue<Task> tasks = new ArrayDeque<>();
    public static int calls;
    public static FirebaseMessaging getInstance() { return new FirebaseMessaging(); }
    public Task getToken() { calls++; Task task = new Task(); tasks.add(task); return task; }
    public static void complete(String token) {
        Task task = tasks.remove();
        task.token = token;
        task.listener.accept(task);
    }
    public static void reset() { tasks.clear(); calls = 0; }
    public static final class Task {
        private String token;
        private Consumer<Task> listener;
        public void addOnCompleteListener(Consumer<Task> listener) { this.listener = listener; }
        public boolean isSuccessful() { return token != null; }
        public String getResult() { return token; }
    }
}''',
    'org/telegram/tgnet/TLRPC.java': '''package org.telegram.tgnet;
public class TLRPC {
    public static class User {}
    public static class TL_boolTrue {}
    public static class TL_error { public final String text; public TL_error(String text) { this.text = text; } }
}''',
    'org/telegram/tgnet/tl/TL_account.java': '''package org.telegram.tgnet.tl;
import java.util.ArrayList;
public class TL_account {
    public static class registerDevice {
        public String token;
        public int token_type;
        public boolean no_muted;
        public byte[] secret;
        public final ArrayList<Long> other_uids = new ArrayList<>();
    }
}''',
    'org/telegram/messenger/UserConfig.java': '''package org.telegram.messenger;
import android.content.SharedPreferences;
import java.util.Arrays;
import org.telegram.tgnet.TLRPC;
public class UserConfig {
    public static final int MAX_ACCOUNT_COUNT = 30;
    public static int selectedAccount;
    private static UserConfig[] instances = new UserConfig[MAX_ACCOUNT_COUNT];
    private static long[] diskOwner = new long[MAX_ACCOUNT_COUNT];
    private static long[] diskSession = new long[MAX_ACCOUNT_COUNT];
    private static final Object activatedAccountsLock = new Object();
    private static volatile int activatedAccountsMask = -1;
    static int activationPreferenceScans;
    public boolean registeredForPush;
    public int loads;
    private final int currentAccount;
    private final Object localSettingsLock = new Object();
    private boolean loaded;
    private long owner, session;
    private UserConfig(int account) { this.currentAccount = account; }
    public static UserConfig getInstance(int account) {
        if (instances[account] == null) instances[account] = new UserConfig(account);
        return instances[account];
    }
    public void loadConfig() {
        loads++;
        if (!loaded) { owner = diskOwner[currentAccount]; session = diskSession[currentAccount]; loaded = true; }
    }
    public boolean isClientActivated() { return owner != 0; }
    private static SharedPreferences getPreferences(int account) {
        activationPreferenceScans++;
        return ApplicationLoader.applicationContext.getSharedPreferences("userconfig" + account, 0);
    }
    /* SLOT_ENUMERATION */
    public static UserConfig getAccountForDisplay(int account) {
        UserConfig config = getInstance(account);
        config.loadConfig();
        return config;
    }
    public TLRPC.User getCurrentUser() { return isClientActivated() ? new TLRPC.User() : null; }
    public long getClientUserId() { return owner; }
    public boolean matchesLoginSession(long wantedOwner, String wantedSession) {
        return owner != 0 && owner == wantedOwner && Long.toString(session).equals(wantedSession);
    }
    public long getLocalDataSession(long claimant) { return owner != 0 && owner == claimant ? session : 0; }
    /* SESSION_SETTINGS */
    public void saveConfig(boolean saveUser) {}
    public static void activate(int account, boolean active) {
        long owner = active ? 100 + account : 0;
        diskOwner[account] = owner;
        diskSession[account]++;
        UserConfig config = getInstance(account);
        config.owner = owner;
        config.session = diskSession[account];
        if (active) getPreferences(account).edit().putBoolean("user", true).apply();
        else getPreferences(account).edit().remove("user").apply();
        config.markActivated(active);
    }
    public static void reset() {
        instances = new UserConfig[MAX_ACCOUNT_COUNT];
        diskOwner = new long[MAX_ACCOUNT_COUNT];
        diskSession = new long[MAX_ACCOUNT_COUNT];
        activatedAccountsMask = -1;
        activationPreferenceScans = 0;
        selectedAccount = 0;
    }
}''',
    'org/telegram/messenger/SharedConfig.java': '''package org.telegram.messenger;
public class SharedConfig {
    public static String pushString = "", pushStringStatus = "";
    public static int pushType = 2;
    public static boolean pushStatSent;
    public static long pushStringGetTimeStart, pushStringGetTimeEnd;
    public static byte[] pushAuthKey;
    public static void saveConfig() {}
    static void reset() {
        pushString = pushStringStatus = "";
        pushType = 2;
        pushStatSent = false;
        pushStringGetTimeStart = pushStringGetTimeEnd = 0;
        pushAuthKey = null;
    }
}''',
    'org/telegram/messenger/StartupControllers.java': '''package org.telegram.messenger;
import java.util.concurrent.ConcurrentLinkedQueue;
import java.util.Queue;
import java.util.Random;
class BuildConfig { static boolean WEGRAM_FIREBASE_ENABLED, WEGRAM_PLAY_RELEASE; }
class BuildVars { static final boolean LOGS_ENABLED = false; }
class SimBindController { static void onAppForeground() {} }
class ContactsController {
    static int instances;
    static ContactsController getInstance(int account) { instances |= 1 << account; return new ContactsController(); }
    void checkAppAccount() {}
}
class DownloadController {
    static int instances;
    static DownloadController getInstance(int account) { instances |= 1 << account; return new DownloadController(); }
    static void migrateAccount(int account) {}
}
class NotificationCenter {
    static final int backgroundConnectionPolicyChanged = 1;
    static NotificationCenter getGlobalInstance() { return new NotificationCenter(); }
    void postNotificationName(int event) {}
}
class SendMessagesHelper {
    static int instances;
    static SendMessagesHelper getInstance(int account) { instances |= 1 << account; return new SendMessagesHelper(); }
    void checkUnsentMessages() {}
}
class FeedReports {
    static int resumed;
    static void resume(int account) { resumed |= 1 << account; }
}
class FileLog {
    static int errors;
    static void d(String message) {}
    static void e(Throwable error) { errors++; }
    static void e(String message, Throwable error) { errors++; }
}
class AndroidUtilities {
    static final Queue<Runnable> ui = new ConcurrentLinkedQueue<>();
    static void runOnUIThread(Runnable work) { ui.add(work); }
    static void drain() {
        int remaining = 1000;
        while (!ui.isEmpty()) {
            if (remaining-- == 0) throw new AssertionError("reconciliation loop");
            ui.remove().run();
        }
    }
}
class Utilities {
    static final Random random = new Random(2);
    static final Queue globalQueue = new Queue();
    static final Queue stageQueue = new Queue();
    interface Callback<T> { void run(T value); }
    static final class Queue {
        final java.util.Queue<Runnable> held = new java.util.ArrayDeque<>();
        final java.util.Queue<Runnable> delayed = new java.util.ArrayDeque<>();
        boolean hold;
        void postRunnable(Runnable work) {
            if (hold) held.add(work);
            else AndroidUtilities.runOnUIThread(work);
        }
        void drainHeld() {
            while (!held.isEmpty()) held.remove().run();
        }
        void postRunnable(Runnable work, long delay) { delayed.add(work); }
        void cancelRunnable(Runnable work) { delayed.remove(work); }
    }
    static int parseInt(CharSequence text) { return Integer.parseInt(text.toString().replaceAll("[^0-9]", "")); }
}
''',
    'org/telegram/messenger/FileLoader.java': '''package org.telegram.messenger;
class FileLoader {
    static FileLoader[] Instance = new FileLoader[UserConfig.MAX_ACCOUNT_COUNT];
    static FileLoader getInstance(int account) {
        if (Instance[account] == null) Instance[account] = new FileLoader();
        return Instance[account];
    }
    /* PEEK_FILE_LOADER */
    int networkChanges;
    boolean slow;
    void onNetworkChanged(boolean value) { networkChanges++; slow = value; }
}''',
}


HARNESS = '''package org.telegram.messenger;
import android.app.Activity;
import android.app.Service;
import android.content.Context;
import android.content.SharedPreferences;
import android.os.Build;
import android.os.SystemClock;
import com.google.android.gms.common.GoogleApiAvailability;
import com.google.firebase.messaging.FirebaseMessaging;
import org.telegram.tgnet.ConnectionsManager;
import static org.telegram.messenger.BackgroundConnectionPolicy.*;

public class BackgroundPolicyHarness {
    private static int checks;
    private static void check(boolean ok, String label) {
        checks++;
        if (!ok) throw new AssertionError(label);
    }
    private static Context context() { return ApplicationLoader.applicationContext; }
    private static SharedPreferences prefs(String name) { return context().getSharedPreferences(name, 0); }
    private static void flush() { AndroidUtilities.drain(); }
    private static void update() { ApplicationLoader.startPushService(); flush(); }
    private static void reloadSlotsFromFixture() {
        try {
            var field = BackgroundConnectionPolicy.class.getDeclaredField("enabledAccounts");
            field.setAccessible(true);
            field.setInt(null, -1);
        } catch (ReflectiveOperationException error) { throw new AssertionError(error); }
    }
    private static void reset(boolean fcm) {
        AndroidUtilities.ui.clear();
        Utilities.globalQueue.hold = false;
        Utilities.globalQueue.held.clear();
        ApplicationLoader.reset();
        UserConfig.reset();
        ConnectionsManager.reset();
        PushListenerController.reset();
        SharedConfig.reset();
        BuildConfig.WEGRAM_FIREBASE_ENABLED = fcm;
        BuildConfig.WEGRAM_PLAY_RELEASE = false;
        Build.VERSION.SDK_INT = 36;
        SystemClock.now = 1000;
        Service.rejectPromotion = false;
        FileLog.errors = 0;
        FileLoader.Instance = new FileLoader[UserConfig.MAX_ACCOUNT_COUNT];
        MessagesController.reset();
        ContactsController.instances = DownloadController.instances = SendMessagesHelper.instances = FeedReports.resumed = 0;
        GoogleApiAvailability.available = false;
        GoogleApiAvailability.checks = 0;
        FirebaseMessaging.reset();
        reloadSlotsFromFixture();
    }

    private static void activate(int mask, int selected) {
        UserConfig.selectedAccount = selected;
        for (int account = 0; account < UserConfig.MAX_ACCOUNT_COUNT; account++) UserConfig.activate(account, (mask & 1 << account) != 0);
        reloadSlotsFromFixture();
        ApplicationLoader.loadStartupAccounts();
    }

    private static void checkStartup(int mask, int selected) {
        reset(false);
        activate(mask, selected);
        int connectionSlots = (mask & ((1 << 10) - 1)) | 1 << selected;
        check(MessagesController.instances == connectionSlots, "startup initializes only active and login slots");
        check(ContactsController.instances == connectionSlots && DownloadController.instances == connectionSlots,
                "startup contacts and downloads only need active and login slots");
        check(SendMessagesHelper.instances == (mask & connectionSlots) && FeedReports.resumed == (mask & connectionSlots),
                "unsent messages and reports only resume for foreground and enabled accounts");
        ApplicationLoader.updateNetwork(true);
        for (int account = 0; account < UserConfig.MAX_ACCOUNT_COUNT; account++) {
            ConnectionsManager manager = ConnectionsManager.getInstanceIfCreated(account);
            check((manager != null) == ((connectionSlots & 1 << account) != 0), "network change did not construct an empty-slot connection");
            check(manager == null || manager.networkChecks == 1, "network change reached each existing connection");
            check(FileLoader.getInstanceIfCreated(account) == null, "network change did not construct a file loader");
        }
        ConnectionsManager.setRegId("test-token", PushListenerController.PUSH_TYPE_FIREBASE, "");
        check(ConnectionsManager.regDestinations == connectionSlots, "native token is sent only to created managers");
    }

    private static NotificationsService promoteService() {
        NotificationsService service = new NotificationsService();
        service.onCreate();
        check(service.foregroundStarts == 1, "Android start is promoted once per service instance");
        return service;
    }

    private static void serviceLifecycle() {
        reset(false);
        update();
        check(!shouldRunService(), "empty installation has no foreground service");
        check(context().foregroundStarts == 0 && context().stops == 0, "empty startup does not issue spurious service calls");
        activate(1 << 9, 9);
        for (int i = 0; i < 10; i++) ApplicationLoader.startPushService();
        check(AndroidUtilities.ui.size() == 1, "start reconciliation coalesces before main dispatch");
        flush();
        update();
        check(context().foregroundStarts == 1 && context().plainStarts == 0, "one pending service Android start for all accounts");
        NotificationsService service = promoteService();
        check(service.onStartCommand(null, 0, 1) == Service.START_STICKY, "valid service preserves native Android recreation");
        update();
        service.onStartCommand(null, 0, 2);
        check(context().foregroundStarts == 1 && ConnectionsManager.totalCalls() == 0,
                "running service and duplicate service intents do not reapply native state");
        setConnectionEnabled(9, false);
        flush();
        update();
        check(context().stops == 1 && ConnectionsManager.totalCalls() == 1,
                "turning off the last connection makes exactly one service stop and JNI transition");
        setConnectionEnabled(9, true);
        flush();
        check(context().foregroundStarts == 1, "no second service while the old service is stopping");
        service.onDestroy();
        flush();
        check(context().foregroundStarts == 2 && ConnectionsManager.totalCalls() == 2,
                "latest settings are honored after the stopped service is destroyed");
        service = promoteService();
        check(service.onStartCommand(null, 0, 3) == Service.START_STICKY, "recreated valid service is sticky");
        UserConfig.activate(9, false);
        PushListenerController.onAccountLoggedOut(9);
        update();
        update();
        check(context().stops == 2 && !shouldRunService(), "last logout stops service once");
        service.onDestroy();
        flush();
        check(context().foregroundStarts == 2, "last logout does not restart the service");

        reset(false);
        activate(1, 0);
        Build.VERSION.SDK_INT = 25;
        update();
        check(context().plainStarts == 1 && context().foregroundStarts == 0, "pre-Oreo uses regular service start");
        setServiceEnabled(false);
        flush();
        check(context().stops == 0, "accepted start reaches its promotion deadline before any policy stop");
        service = promoteService();
        check(service.onStartCommand(null, 0, 1) == Service.START_NOT_STICKY && service.selfStops == 1,
                "late service delivery checks the latest policy and stops itself");
        service.onDestroy();
        flush();
        check(context().plainStarts == 1, "unneeded late delivery does not loop");

        reset(false);
        activate(1, 0);
        update();
        setServiceEnabled(false);
        flush();
        service = promoteService();
        check(service.onStartCommand(null, 0, 1) == Service.START_NOT_STICKY && service.selfStops == 1,
                "service requests its own stop when policy changes during an accepted start");
        setServiceEnabled(true);
        flush();
        check(context().foregroundStarts == 1, "reenabling while self-stop is pending does not start a second service yet");
        service.onDestroy();
        flush();
        check(context().foregroundStarts == 2, "policy reenable during self-stop starts one replacement after destruction");
        service = promoteService();
        check(service.onStartCommand(null, 0, 2) == Service.START_STICKY, "replacement after self-stop observes the current policy");
    }

    private static void foregroundRetry() {
        reset(false);
        activate(1 << 9, 9);
        Build.VERSION.SDK_INT = 31;
        context().rejectStart = true;
        update();
        update();
        check(FileLog.errors == 1 && context().foregroundStarts == 1, "Android rejection blocks background retries");
        context().rejectStart = false;
        update();
        check(context().foregroundStarts == 1, "connectivity or repeated settings do not bypass the failure gate");
        ApplicationLoader.foreground.onActivityStarted(new Activity());
        flush();
        check(context().foregroundStarts == 2, "actual transition to foreground retries the failed Android start");
        Service.rejectPromotion = true;
        NotificationsService service = promoteService();
        check(service.selfStops == 1 && service.onStartCommand(null, 0, 1) == Service.START_NOT_STICKY,
                "failed startForeground closes rather than looping");
        service.onDestroy();
        update();
        check(context().foregroundStarts == 2 && FileLog.errors == 2, "promotion failure also blocks repeated starts");
        ApplicationLoader.foreground.onActivityStarted(new Activity());
        flush();
        check(context().foregroundStarts == 2, "starting a second activity in the foreground is not a recovery opportunity");
        ApplicationLoader.foreground.enterBackground();
        Service.rejectPromotion = false;
        ApplicationLoader.foreground.onActivityStarted(new Activity());
        flush();
        check(context().foregroundStarts == 3, "later real foreground transition recovers promotion failure");

        reset(false);
        activate(1 << 9, 9);
        Build.VERSION.SDK_INT = 33;
        context().rejectStart = true;
        update();
        context().rejectStart = false;
        setServiceEnabled(false);
        setServiceEnabled(true);
        flush();
        check(context().foregroundStarts == 1, "a background settings change cannot retry a blocked start");
        ApplicationLoader.mainInterfacePaused = false;
        ApplicationLoader.mainInterfaceStopped = false;
        setServiceEnabled(true);
        flush();
        check(context().foregroundStarts == 1, "writing an unchanged preference does not bypass the block");
        setServiceEnabled(false);
        flush();
        setServiceEnabled(true);
        flush();
        check(context().foregroundStarts == 2, "explicit foreground re-enable retries a rejected service start");
        setServiceEnabled(true);
        flush();
        check(context().foregroundStarts == 2, "an accepted start is not duplicated");
    }

    private static void nativeRegistration() {
        reset(false);
        activate(1 << 4, 4);
        ConnectionsManager.setRegId("test-token-a", PushListenerController.PUSH_TYPE_FIREBASE, "");
        check(ConnectionsManager.getInstanceIfCreated(8) == null, "token publication still leaves slot 8 empty");
        check(ConnectionsManager.getInstance(8).nativeRegId.equals("test-token-a"), "future login sees the exact already published token");
        int nativeUpdates = ConnectionsManager.regUpdates;
        ConnectionsManager.setRegId("test-token-a", PushListenerController.PUSH_TYPE_FIREBASE, "");
        check(ConnectionsManager.regUpdates == nativeUpdates, "same token does not replay registration to JNI");
        ConnectionsManager.setRegId(null, PushListenerController.PUSH_TYPE_FIREBASE, "__FIREBASE_FAILED__");
        check(ConnectionsManager.getInstance(9).nativeRegId.equals("__FIREBASE_FAILED__"), "failure status supersedes a cached token for future slots");
        ConnectionsManager login = ConnectionsManager.getInstance(5);
        FileLoader upload = FileLoader.getInstance(7);
        ApplicationLoader.updateNetwork(true);
        ApplicationLoader.updateNetwork(false);
        check(login.networkChecks == 2, "new login before activation receives network changes");
        check(upload.networkChanges == 2 && !upload.slow, "existing upload receives both network events");
    }

    private static void explicitSettingsAndMigration() {
        reset(false);
        prefs("Notifications").edit().putBoolean("pushService", false).commit();
        check(!isServiceEnabled(), "migrates explicit legacy service off");
        prefs("Notifications").edit().putBoolean("pushService", true).commit();
        check(!isServiceEnabled(), "legacy migration runs once");
        int appliedWrites = prefs("wegram_background").applyCalls;
        setServiceEnabled(true);
        check(prefs("wegram_background").applyCalls == appliedWrites + 1,
                "the service switch schedules persistence without directly calling commit");
        activate(1 << 9, 9);
        prefs("Notifications").edit().clear().commit();
        check(isServiceEnabled() && shouldRunService(), "account-zero clearing does not erase the global choice");
        prefs("Notifications9").edit().putBoolean("pushService", false).commit();
        check(isServiceEnabled(), "old slot-9 service setting cannot override the global choice");
        setConnectionEnabled(9, false);
        flush();
        check(!isConnectionEnabled(9) && !shouldRunService(), "explicit connection off wins over no-FCM default and global service on");
        setConnectionEnabled(8, false);
        flush();
        check(ConnectionsManager.getInstanceIfCreated(8) == null, "setting an inactive slot does not create a network manager");
        reset(true);
        prefs("wegram_background").edit().putBoolean("serviceEnabled", false).commit();
        prefs("Notifications").edit().putBoolean("pushService", true).commit();
        activate(1 << 9, 9);
        update();
        check(isConnectionEnabled(9) && !shouldRunService() && context().foregroundStarts == 0,
                "global opt-out overrides migration and does not disable fallback native connection");
        check(!isConnectionEnabled(-1) && !isConnectionEnabled(30), "invalid slot getters safe");
        for (int account : new int[]{-1, 30}) {
            boolean caught = false;
            try { setConnectionEnabled(account, false); } catch (IllegalArgumentException error) { caught = true; }
            check(caught, "invalid slot settings rejected");
        }
    }

    private static void fcmLifecycle() {
        reset(true);
        activate((1 << 10) - 1, 9);
        setConnectionEnabled(8, false);
        PushListenerController.onFirebaseRecoveryOpportunity(); flush();
        check(GoogleApiAvailability.checks == 1 && FirebaseMessaging.calls == 0, "no token request without Google services");
        check(SharedConfig.pushStringStatus.equals("__NO_GOOGLE_PLAY_SERVICES__"), "services failure recorded explicitly");
        check(context().foregroundStarts == 1 && shouldRunService(), "FCM-enabled APK with unusable provider uses one fallback service");
        NotificationsService service = promoteService();
        check(service.onStartCommand(null, 0, 1) == Service.START_STICKY, "fallback stays run while registration is unavailable");
        for (int account = 0; account < 10; account++) {
            UserConfig.getInstance(account).registeredForPush = true;
            check(isConnectionEnabled(account) == (account != 8), "old persisted registration cannot suppress fallback");
        }
        GoogleApiAvailability.available = true;
        SystemClock.now += 61_000;
        PushListenerController.onFirebaseRecoveryOpportunity(); flush();
        check(FirebaseMessaging.calls == 1 && isConnectionEnabled(9), "Google services without a token do not imply FCM delivery");
        FirebaseMessaging.complete(null); flush();
        check(SharedConfig.pushStringStatus.equals("__FIREBASE_FAILED__") && shouldRunService(), "explicit token failure keeps fallback");
        for (int i = 0; i < 5; i++) PushListenerController.onFirebaseRecoveryOpportunity();
        flush();
        check(FirebaseMessaging.calls == 1, "duplicate recovery events do not poll or immediately retry token requests");
        SystemClock.now += 61_000;
        PushListenerController.onFirebaseRecoveryOpportunity(); flush();
        FirebaseMessaging.complete("fcm-token-a"); flush();
        check(ConnectionsManager.registrationRequests() == 9, "one token issues one registration per opted-in active slot");
        for (int account = 0; account < 10; account++) {
            if (account == 8) continue;
            check(ConnectionsManager.getInstance(account).pendingOtherUsers() == 8, "registration retains other-account routing");
            check(!PushListenerController.isFirebaseReady(account), "token alone is insufficient");
            ConnectionsManager.getInstance(account).completeRegistration(account < 7, account == 9 ? "FLOOD_WAIT_180" : null);
        }
        flush();
        for (int account = 0; account < 10; account++) {
            check(PushListenerController.isFirebaseReady(account) == (account < 7), "current server acknowledgement is per account");
            check(isConnectionEnabled(account) == (account != 8), "Firebase readiness does not change a background-slot choice");
            check(shouldUseNativePushConnection(account) == (account == 7 || account == 9),
                    "only failed and rate-limited enabled accounts need the default native fallback");
        }
        check(context().foregroundStarts == 1 && context().stops == 0, "partial registration preserves one service");
        int calls = ConnectionsManager.totalCalls();
        update(); update();
        check(ConnectionsManager.totalCalls() == calls, "repeated apply sends no duplicate native transitions");
        setConnectionEnabled(0, true);
        flush();
        check(isConnectionEnabled(0) && PushListenerController.isFirebaseReady(0) && shouldUseNativePushConnection(0),
                "explicit native connection stays available even with healthy FCM");
        SystemClock.now += 61_000;
        PushListenerController.onFirebaseRecoveryOpportunity(); flush();
        check(FirebaseMessaging.calls == 2, "healthy current token is reused instead of requested repeatedly");
        check(ConnectionsManager.registrationRequests() == 10 && ConnectionsManager.getInstance(9).pendingRegistrations() == 0,
                "the opted-out account stays out of retry registration and FLOOD_WAIT is respected");
        ConnectionsManager.getInstance(7).completeRegistration(true, null);
        flush();
        check(shouldRunService(), "last genuine fallback slot still needs service");
        SystemClock.now += 120_000;
        PushListenerController.onFirebaseRecoveryOpportunity(); flush();
        check(ConnectionsManager.registrationRequests() == 11, "last failed account retries after its actual wait window");
        ConnectionsManager.getInstance(9).completeRegistration(true, null);
        flush();
        check(!shouldRunService() && context().stops == 1 && isConnectionEnabled(0) && !isConnectionEnabled(8),
                "recovery stops fallback service and retains both explicit connection settings");
        service.onDestroy(); flush();
        setServiceEnabled(true); flush();
        check(shouldRunService() && context().foregroundStarts == 2, "explicit global service on honors an enabled connection even with healthy FCM");
    }

    private static void staleFirebase() {
        reset(true);
        activate(1 << 9, 9);
        GoogleApiAvailability.available = true;
        PushListenerController.onFirebaseRecoveryOpportunity(); flush();
        PushListenerController.GooglePushListenerServiceProvider.INSTANCE.onTokenRefreshed("announced-a"); flush();
        ConnectionsManager manager = ConnectionsManager.getInstance(9);
        check(manager.pendingRegistrations() == 1 && "announced-a".equals(manager.pendingToken()), "onNewToken can supersede pending SDK probe");
        FirebaseMessaging.complete("stale-sdk-token"); flush();
        check("announced-a".equals(SharedConfig.pushString) && manager.pendingRegistrations() == 1,
                "late SDK result cannot rotate token back");
        PushListenerController.GooglePushListenerServiceProvider.INSTANCE.onTokenRefreshed("announced-b"); flush();
        check(manager.pendingRegistrations() == 1, "one registration in flight even across token rotation");
        manager.completeRegistration(true, null); flush();
        check(!PushListenerController.isFirebaseReady(9) && isConnectionEnabled(9) && "announced-b".equals(manager.pendingToken()),
                "old RPC acknowledgement cannot disable fallback after rotation");
        UserConfig.activate(9, false);
        PushListenerController.onAccountLoggedOut(9);
        UserConfig.activate(9, true);
        manager.completeRegistration(true, null); flush();
        check(!PushListenerController.isFirebaseReady(9) && isConnectionEnabled(9), "late acknowledgement cannot attach to a replacement slot session");

        reset(true);
        activate(1 << 9, 9);
        GoogleApiAvailability.available = true;
        PushListenerController.onFirebaseRecoveryOpportunity(); flush();
        FirebaseMessaging.complete("token-that-works"); flush();
        ConnectionsManager.getInstance(9).completeRegistration(true, null); flush();
        check(PushListenerController.isFirebaseReady(9) && isConnectionEnabled(9) && !shouldRunService(),
                "successful registration stops the fallback service without giving up the background slot");
        GoogleApiAvailability.available = false;
        SystemClock.now += 61_000;
        PushListenerController.onFirebaseRecoveryOpportunity(); flush();
        check(!PushListenerController.isFirebaseReady(9) && isConnectionEnabled(9), "subsequent provider loss re-enables fallback");
        BuildConfig.WEGRAM_FIREBASE_ENABLED = false;
        GoogleApiAvailability.available = true;
        SystemClock.now += 61_000;
        int probes = GoogleApiAvailability.checks;
        PushListenerController.onFirebaseRecoveryOpportunity(); flush();
        check(GoogleApiAvailability.checks == probes && isConnectionEnabled(9), "non-FCM flavor does not probe Google and retains native fallback");
    }

    private static int enabledAccountCount() {
        int result = 0;
        for (int slot : UserConfig.getActivatedAccounts()) if (isConnectionEnabled(slot)) result++;
        return result;
    }

    private static void expandedSlotsAndLeases() {
        reset(false);
        activate((1 << 30) - 1, 0);
        check(UserConfig.getActivatedAccounts().length == 30, "all 30 slots can be represented without aliases");
        check(UserConfig.getFirstAvailableAccount() == -1, "a thirty-first login has no eligible slot");
        check(enabledAccountCount() == 10 && isConnectionEnabled(9) && !isConnectionEnabled(10)
                && !isConnectionEnabled(29), "slots 11 to 30 default to sleeping");
        check(ConnectionsManager.getInstanceIfCreated(29) == null, "sleeping slot is not started by startup");
        check(setConnectionEnabled(29, true) == ChangeResult.LIMIT_REACHED && isConnectionEnabled(0),
                "reject the eleventh background slot without displacing an existing account");
        check(setConnectionEnabled(9, false) == ChangeResult.APPLIED, "free one background slot");

        java.util.concurrent.CountDownLatch start = new java.util.concurrent.CountDownLatch(1);
        java.util.concurrent.atomic.AtomicInteger enabled = new java.util.concurrent.atomic.AtomicInteger();
        Thread[] contenders = new Thread[20];
        for (int i = 0; i < contenders.length; i++) {
            int slot = 10 + i;
            contenders[i] = new Thread(() -> {
                try { start.await(); } catch (InterruptedException error) { throw new AssertionError(error); }
                if (setConnectionEnabled(slot, true) == ChangeResult.APPLIED) enabled.incrementAndGet();
            });
            contenders[i].start();
        }
        start.countDown();
        for (Thread contender : contenders) {
            try { contender.join(); } catch (InterruptedException error) { throw new AssertionError(error); }
        }
        flush();
        check(enabled.get() == 1 && enabledAccountCount() == 10, "concurrent enables cannot oversubscribe the cap");

        int sleeping = 9;
        prefs("Notifications9").failNextCommit = true;
        check(setConnectionEnabled(sleeping, false) == ChangeResult.STORAGE_ERROR && !isConnectionEnabled(sleeping),
                "failed settings writes preserve the effective state");
        check(acquireWorkLease(sleeping) == null, "sleeping slot cannot begin an independent background job");
        ApplicationLoader.isScreenOn = true;
        ApplicationLoader.mainInterfacePaused = false;
        UserConfig.selectedAccount = sleeping;
        onSelectedAccountChanged();
        WorkLease upload = acquireWorkLease(sleeping);
        check(upload != null && allowsNetwork(sleeping) && enabledAccountCount() == 10,
                "using a sleeping account wakes it without taking a background slot");
        UserConfig.selectedAccount = 0;
        onSelectedAccountChanged();
        check(allowsNetwork(sleeping) && acquireWorkLease(sleeping) == null,
                "started work survives account switch without starting unrelated work");
        WorkLease[] send = new WorkLease[1];
        runWithWorkLease(upload, () -> send[0] = acquireRequestLease(sleeping));
        check(send[0] != null && allowsNetwork(sleeping), "sending inherits the upload's exact work lifetime");
        send[0].close();
        send[0].close();
        check(!allowsNetwork(sleeping) && !isConnectionEnabled(sleeping), "last task completion restores sleeping state");
        setCallAccountActive(sleeping, true);
        check(allowsNetwork(sleeping), "live call remains connected after account switch");
        setCallAccountActive(sleeping, false);
        check(!allowsNetwork(sleeping), "call completion restores sleep");

        for (int slot = 0; slot < 30; slot++) {
            prefs(slot == 0 ? "Notifications" : "Notifications" + slot).edit().putBoolean("pushConnection", true).commit();
        }
        onAccountStateChanged();
        check(enabledAccountCount() == 10 && !isConnectionEnabled(29), "restored preferences cannot bypass the cap");
    }

    private static void explicitLogoutFencesSlotReuse() {
        reset(false);
        activate(3, 0);
        ConnectionsManager original = ConnectionsManager.getInstance(0);
        LogoutLease logout = beginLogout(0, original);
        check(logout != null && beginLogout(0, original) == null, "explicit logout is started once per account");
        UserConfig.activate(0, false);
        onAccountRetired(0);
        UserConfig.selectedAccount = 1;
        onSelectedAccountChanged();
        check(allowsNetwork(0) && !allowsAutomaticNetwork(0) && acquireRequestLease(0) == null,
                "only logout retains its connection after local retirement");
        check(UserConfig.getFirstAvailableAccount() == 0, "logout does not change login slot order");
        int[] sent = {0};
        logout.runIfCurrent(() -> sent[0]++);
        check(sent[0] == 1 && logout.finish(true) && original.cleanups == 1 && !original.resetKeys,
                "the current callback completes one native cleanup after remote logout");
        check(!allowsNetwork(0) && UserConfig.getFirstAvailableAccount() == 0, "confirmation releases the old slot");

        UserConfig.activate(0, true);
        LogoutLease stale = beginLogout(0, original);
        UserConfig.activate(0, false);
        onAccountRetired(0);
        finishPendingLogout(0);
        stale.runIfCurrent(() -> sent[0]++);
        check(sent[0] == 1 && !stale.finish(true) && original.cleanups == 2 && original.resetKeys,
                "slot reuse cancels deferred sends and stale cleanup");
        UserConfig.activate(0, true);
        LogoutLease offlineLogout = beginLogout(0, original);
        UserConfig.activate(0, false);
        onAccountRetired(0);
        Utilities.stageQueue.delayed.remove().run();
        check(!allowsNetwork(0) && !offlineLogout.finish(true) && original.cleanups == 3 && original.resetKeys,
                "the bounded timeout drops keys and releases the old connection");
        check(Utilities.stageQueue.delayed.isEmpty(), "completed attempts do not leave a logout timer behind");
    }

    private static void reusedSlotsAndQueuedDownloads() {
        reset(false);
        activate((1 << 11) - 1, 0);
        check(setConnectionEnabled(0, false) == ChangeResult.APPLIED, "release a default slot");
        check(setConnectionEnabled(10, true) == ChangeResult.APPLIED, "a higher slot takes the available place by choice");
        UserConfig.activate(0, false);
        onAccountRetired(0);
        prefs("Notifications").edit().clear().commit();
        onAccountStateChanged();
        UserConfig.activate(0, true);
        onAccountStateChanged();
        check(!isConnectionEnabled(0) && isConnectionEnabled(9) && isConnectionEnabled(10),
                "reusing slot zero at full capacity never displaces an assigned account");
        reloadSlotsFromFixture();
        check(!isConnectionEnabled(0) && enabledAccountCount() == 10, "the replacement's sleep decision survives restart");
        resetNotificationSettings(0);
        resetNotificationSettings(10);
        reloadSlotsFromFixture();
        check(!isConnectionEnabled(0) && isConnectionEnabled(10), "notification reset preserves defaults and explicit settings");

        check(permitQueuedWork(0) == null, "a dormant account cannot authorize unrelated work");
        ApplicationLoader.mainInterfaceStopped = false;
        ApplicationLoader.mainInterfaceVisibleInSplitScreen = true;
        check(allowsNetwork(0), "selected sleeping account stays connected in visible split screen");
        WorkPermit queued = permitQueuedWork(0);
        check(queued != null, "explicit download captures a resume permit in foreground");
        ApplicationLoader.mainInterfaceStopped = true;
        check(!allowsNetwork(0), "an idle queued transfer does not keep a closed window online");
        WorkLease transfer = queued.acquire();
        check(transfer != null && allowsNetwork(0), "a previously authorized download can resume while sleeping");
        transfer.close();
        check(!allowsNetwork(0), "preemption releases the live download lease");
        UserConfig.activate(0, false);
        onAccountRetired(0);
        UserConfig.activate(0, true);
        check(queued.acquire() == null, "a closed session's queued download cannot wake a replacement account");
    }

    private static void durableSettingsRunOffUiAndKeepSession() {
        reset(false);
        activate((1 << 30) - 1, 0);
        check(enabledAccountCount() == 10, "warm mask initializes preferences once");
        int otherSlotReads = context().preferenceOpens("Notifications28");
        Utilities.globalQueue.hold = true;
        java.util.ArrayList<ChangeResult> completed = new java.util.ArrayList<>();
        setConnectionEnabledAsync(0, 100, false, completed::add);
        setConnectionEnabledAsync(0, 100, false, completed::add);
        flush();
        check(isConnectionEnabled(0) && completed.isEmpty() && Utilities.globalQueue.held.size() == 1,
                "taps deduplicate without persisting or changing visible state on the UI thread");
        Utilities.globalQueue.drainHeld();
        check(!isConnectionEnabled(0) && completed.isEmpty(), "worker commits before delivering UI completion");
        flush();
        check(completed.equals(java.util.List.of(ChangeResult.APPLIED))
                && context().preferenceOpens("Notifications28") == otherSlotReads,
                "one durable result is delivered without reopening an unrelated account preference file");

        prefs("Notifications29").failNextCommit = true;
        setConnectionEnabledAsync(29, 129, true, completed::add);
        Utilities.globalQueue.drainHeld();
        flush();
        check(completed.get(1) == ChangeResult.STORAGE_ERROR && !isConnectionEnabled(29),
                "async write failure does not publish the change");
        setConnectionEnabledAsync(29, 129, true, completed::add);
        UserConfig.activate(29, false);
        onAccountRetired(29);
        UserConfig.activate(29, true);
        onAccountStateChanged();
        setConnectionEnabledAsync(29, 129, true, completed::add);
        check(Utilities.globalQueue.held.size() == 2, "the new session can queue while old work is pending");
        Utilities.globalQueue.held.remove().run();
        flush();
        check(completed.size() == 2 && !isConnectionEnabled(29),
                "a queued change cannot affect a new session for the same user ID");

        setConnectionEnabledAsync(29, 129, true, completed::add);
        check(Utilities.globalQueue.held.size() == 1, "old completion cannot release the new request's duplicate guard");
        Utilities.globalQueue.drainHeld();
        check(isConnectionEnabled(29), "the replacement may independently enable its background connection");
        UserConfig.activate(29, false);
        onAccountRetired(29);
        prefs("Notifications29").edit().clear().commit();
        UserConfig.activate(29, true);
        onAccountStateChanged();
        flush();
        check(completed.size() == 2 && !isConnectionEnabled(29),
                "a completion queued before sign-out is not delivered to the next account instance");

        setConnectionEnabledAsync(29, 129, true, completed::add);
        setConnectionEnabledAsync(28, 128, true, completed::add);
        Utilities.globalQueue.drainHeld();
        flush();
        check(completed.subList(2, completed.size()).equals(java.util.List.of(ChangeResult.APPLIED, ChangeResult.LIMIT_REACHED))
                && enabledAccountCount() == 10,
                "overlapping background changes preserve the hard cap and report the rejected action");
        Utilities.globalQueue.hold = false;
    }

    private static void initializeOnlyNewlyEligibleAccounts() {
        reset(false);
        activate((1 << 13) - 1, 0);
        for (int account = 0; account < 13; account++) {
            prefs(account == 0 ? "Notifications" : "Notifications" + account).edit()
                    .putBoolean("pushConnection", true).commit();
        }
        onAccountStateChanged();
        flush();
        check(!isConnectionEnabled(10) && !isConnectionEnabled(11) && !isConnectionEnabled(12),
                "extra restored choices remain dormant while the background cap is full");
        ApplicationLoader.initializationAttempts = 0;
        check(setConnectionEnabled(0, false) == ChangeResult.APPLIED && isConnectionEnabled(10),
                "releasing a place restores the next enabled choice");
        check(setConnectionEnabled(10, false) == ChangeResult.APPLIED && isConnectionEnabled(11),
                "another change takes effect before the first UI callback");
        check(setConnectionEnabled(1, false) == ChangeResult.APPLIED && isConnectionEnabled(12),
                "multiple queued changes each restore the next configured slot");
        flush();
        check(ApplicationLoader.initializationAttempts == ((1 << 11) | (1 << 12)),
                "queued changes initialize only newly eligible, still-enabled accounts");
        check(ConnectionsManager.getInstanceIfCreated(10) == null
                        && ConnectionsManager.getInstanceIfCreated(11) != null
                        && ConnectionsManager.getInstanceIfCreated(12) != null,
                "restored accounts get their connections while a superseded choice stays dormant");
    }

    private static void cachedActivationSnapshot() {
        reset(false);
        prefs("userconfig29").edit().putBoolean("user", true).commit();
        prefs("userconfig2").edit().putBoolean("user", true).commit();
        check(java.util.Arrays.equals(UserConfig.getActivatedAccounts(), new int[] {2, 29}),
                "saved account slots are discovered without loading controllers");
        int scans = UserConfig.activationPreferenceScans;
        for (int i = 0; i < 20; i++) check(UserConfig.isAccountActivated(29), "high slot cached");
        check(scans == 30 && UserConfig.activationPreferenceScans == scans, "repeated queries do not re-scan preferences");
        UserConfig.activate(29, false);
        UserConfig.activate(28, true);
        check(java.util.Arrays.equals(UserConfig.getActivatedAccounts(), new int[] {2, 28}),
                "login and logout update the existing snapshot immediately");
        check(MessagesController.instances == 0, "metadata lookups do not create account controllers");
    }

    private static void dormantAuthorizationIsSessionScoped() {
        reset(false);
        activate(1 | 1 << 29, 0);
        check(acquireUrlAuthRequestLease(29, 129, "1") == null, "background code cannot wake a dormant OAuth target");
        ApplicationLoader.mainInterfacePaused = false;
        check(acquireUrlAuthRequestLease(29, 128, "1") == null, "a different logged-in owner cannot grant OAuth transit");
        check(acquireUrlAuthRequestLease(29, 129, "2") == null, "a stale session cannot grant OAuth transit");
        WorkLease oauth = acquireUrlAuthRequestLease(29, 129, "1");
        check(oauth != null && allowsNetwork(29) && !isConnectionEnabled(29), "a matched foreground request obtains only a temporary grant");
        oauth.close();
        check(!allowsNetwork(29), "completing OAuth restores dormancy");
        ApplicationLoader.mainInterfacePaused = true;
        ApplicationLoader.isScreenOn = false;
        check(acquireBubbleLease(29, 129, 1) == null, "locked bubble stays dormant");
        ApplicationLoader.isScreenOn = true;
        check(acquireBubbleLease(29, 128, 1) == null && acquireBubbleLease(29, 129, 2) == null,
                "a bubble cannot resume a replacement login");
        WorkLease bubble = acquireBubbleLease(29, 129, 1);
        check(bubble != null && allowsNetwork(29) && !isConnectionEnabled(29) && !allowsAutomaticNetwork(29),
                "visible bubble opens its own temporary connection without push or automatic work");
        bubble.close();
        check(!allowsNetwork(29), "collapsed bubble restores dormancy");
    }

    private static void playDoesNotUseLegacyPush() {
        reset(true);
        BuildConfig.WEGRAM_PLAY_RELEASE = true;
        activate(1 | 1 << 29, 0);
        setConnectionEnabled(0, true);
        setServiceEnabled(true);
        flush();
        check(isConnectionEnabled(0) && allowsNetwork(0), "Play retains configured account notification eligibility");
        check(!shouldUseNativePushConnection(0) && !shouldRunService() && !isServiceEnabled(),
                "Play cannot turn on legacy push or the special-use foreground service");
        check(context().foregroundStarts == 0 && context().plainStarts == 0,
                "Play does not attempt to start the removed service");
        check(!isConnectionEnabled(29), "Play does not alter sleeping slot defaults");
    }

    public static void main(String[] args) {
        checkStartup(0, 0);
        checkStartup(1 << 4, 4);
        checkStartup(1 << 4 | 1 << 9, 9);
        checkStartup((1 << 10) - 1, 9);
        checkStartup((1 << 20) - 1, 19);
        checkStartup((1 << 30) - 1, 29);
        checkStartup(0, 7);
        serviceLifecycle();
        foregroundRetry();
        nativeRegistration();
        explicitSettingsAndMigration();
        fcmLifecycle();
        staleFirebase();
        expandedSlotsAndLeases();
        explicitLogoutFencesSlotReuse();
        reusedSlotsAndQueuedDownloads();
        durableSettingsRunOffUiAndKeepSession();
        initializeOnlyNewlyEligibleAccounts();
        cachedActivationSnapshot();
        dormantAuthorizationIsSessionScoped();
        playDoesNotUseLegacyPush();
        System.out.println("PASS " + checks + " host assertions: live policy, Firebase provider and registration, sparse startup, settings migration, per-account transitions and service lifecycle.");
    }
}
'''


def application_source(application):
    loop = 'for (int a = 0; a < UserConfig.MAX_ACCOUNT_COUNT; a++)'
    startup = application[application.index('        UserConfig.getAccountForDisplay(0);'):
                          application.index('        WegramLocal.resumeConfirmedDeletions();')]
    initialize = method(application, 'static void initializeAccount(int account)').replace(
        'int slot = 1 << account;', 'int slot = 1 << account; initializationAttempts |= slot;', 1)
    network = method(application.split('boolean isSlow = isConnectionSlow();', 1)[1], loop)
    fields = application[application.index('    private static final AtomicBoolean pushServiceUpdateQueued'):
                         application.index('    @Override\n    protected void attachBaseContext')]
    methods = [
        'public static void startPushService()', 'static void onBackgroundServiceStartOpportunity()', 'private static void updatePushService()',
        'static void onNotificationServiceStarted(', 'static void onNotificationServiceStartFailed(',
        'static void onNotificationServiceStoppingByPolicy(',
        'static void onNotificationServiceDestroyed(',
    ]
    foreground = method(application, 'public void onActivityStarted(Activity activity)')
    assert 'if (wasInBackground)' in foreground and 'onBackgroundServiceStartOpportunity();' in foreground
    assert 'PushListenerController.onFirebaseRecoveryOpportunity();' in application.split('boolean isSlow = isConnectionSlow();', 1)[1].split('IntentFilter filter', 1)[0]
    return '''package org.telegram.messenger;
import android.app.Activity;
import android.content.*;
import android.os.Build;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.concurrent.atomic.AtomicInteger;
import org.telegram.tgnet.ConnectionsManager;
import org.telegram.tgnet.TLRPC;
public class ApplicationLoader {
    public static Context applicationContext = new Context();
    static Object applicationHandler = new Object();
    static boolean mainInterfacePaused = true;
    static boolean mainInterfaceStopped = true;
    static boolean mainInterfaceVisibleInSplitScreen;
    static boolean isScreenOn = true;
    static boolean applicationInited;
    private static final AtomicInteger startedAccounts = new AtomicInteger();
    static int initializationAttempts;
    static ForegroundDetector foreground;
    static void ensureCurrentNetworkGet(boolean force) {}
    static void postInitApplication() { applicationInited = true; }
    static PushListenerController.IPushListenerServiceProvider getPushProvider() {
        return PushListenerController.GooglePushListenerServiceProvider.INSTANCE;
    }
    static class ForegroundDetector {
        private boolean background = true;
        boolean isBackground() { return background; }
        void enterBackground() { background = true; }
        public void onActivityStarted(Activity activity) { background = false; }
    }
    static void reset() {
        applicationContext = new Context();
        applicationHandler = new Object();
        applicationInited = false;
        mainInterfacePaused = true;
        mainInterfaceStopped = true;
        mainInterfaceVisibleInSplitScreen = false;
        isScreenOn = true;
        startedAccounts.set(0);
        initializationAttempts = 0;
        pushServiceUpdateQueued.set(false);
        notificationService = null;
        notificationServiceStartRequested = notificationServiceStopRequested = notificationServiceStartBlocked = false;
        foreground = new ForegroundDetector() { /* FOREGROUND */ };
    }
''' .replace('/* FOREGROUND */', foreground) + fields + '\n'.join(method(application, signature) for signature in methods) \
        + f'\n{initialize}\n{method(application, "static boolean isAccountScreenVisible()")}\nstatic void loadStartupAccounts() {{applicationInited = true; {startup}}}\n' \
        + f'\nstatic void updateNetwork(boolean isSlow) {{{network}}}\n}}\n'


def notifications_source(source):
    signatures = ['public void onCreate()', 'public int onStartCommand(', 'private void stopForegroundNotification()', 'public void onDestroy()']
    return '''package org.telegram.messenger;
import android.app.Notification;
import android.app.Service;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.os.Build;
public class NotificationsService extends Service {
    private static final int NOTIFICATION_ID = 0x57474247;
    private boolean foregroundStarted;
    private Notification buildNotification() { return new Notification(); }
''' + '\n'.join(method(source, sig) for sig in signatures) + '\n}\n'


def connections_source(source):
    signatures = ['public static ConnectionsManager getInstance(', 'public static synchronized ConnectionsManager getInstanceIfCreated(',
                  'private String getRegId()', 'public synchronized void setPushConnectionEnabled(',
                  'public synchronized void updateBackgroundConnectionAllowance(', 'public static synchronized void setRegId(']
    main_init = method(source, 'public void init(int version, int layer, int apiId,')
    expected_seed = 'appliedPushConnectionEnabled = enablePushConnection;'
    assert main_init.index('native_init(') < main_init.index(expected_seed)
    return '''package org.telegram.tgnet;
import android.text.TextUtils;
import java.util.ArrayDeque;
import java.util.Queue;
import java.util.function.BiConsumer;
import org.telegram.messenger.BackgroundConnectionPolicy;
import org.telegram.messenger.PushListenerController;
import org.telegram.messenger.SharedConfig;
import org.telegram.messenger.UserConfig;
import org.telegram.tgnet.tl.TL_account;
public class ConnectionsManager {
    private static ConnectionsManager[] Instance = new ConnectionsManager[UserConfig.MAX_ACCOUNT_COUNT];
    private static String nativePushRegistrationId;
    private volatile boolean appliedPushConnectionEnabled;
    private volatile boolean backgroundConnectionAllowed;
    private final int currentAccount;
    private final Queue<Request> pending = new ArrayDeque<>();
    public int calls, networkChecks, cleanups, partialResumes;
    public void resumeNetworkMaybe() { if (backgroundConnectionAllowed) partialResumes++; }
    public boolean resetKeys;
    public boolean enabled;
    public String nativeRegId;
    public static int regDestinations, regUpdates, requests;
    private record Request(TL_account.registerDevice request, BiConsumer<Object, TLRPC.TL_error> callback) {}
    private ConnectionsManager(int account) {
        currentAccount = account;
        UserConfig.getInstance(account).loadConfig();
        boolean enablePushConnection = BackgroundConnectionPolicy.isConnectionEnabled(account);
        nativeRegId = getRegId();
        enabled = enablePushConnection;
        backgroundConnectionAllowed = BackgroundConnectionPolicy.allowsNetwork(account);
        /* SEED */
    }
    public int getCurrentTime() { return 7; }
    public void checkConnection() { networkChecks++; }
    public void cleanup(boolean resetKeys) { cleanups++; this.resetKeys = resetKeys; }
    private static void native_setPushConnectionEnabled(int account, boolean enabled) {
        ConnectionsManager manager = Instance[account];
        manager.calls++;
        manager.enabled = enabled;
    }
    private static void native_setBackgroundConnectionAllowed(int account, boolean enabled) {}
    private static void native_setRegId(int account, String nativeId) {
        if (Instance[account] == null) throw new AssertionError("registration created an empty native slot");
        regUpdates++;
        regDestinations |= 1 << account;
        Instance[account].nativeRegId = nativeId;
    }
    public static int totalCalls() {
        int calls = 0;
        for (ConnectionsManager manager : Instance) if (manager != null) calls += manager.calls;
        return calls;
    }
    public void sendRequest(TL_account.registerDevice request, BiConsumer<Object, TLRPC.TL_error> callback) {
        requests++;
        pending.add(new Request(request, callback));
    }
    public int pendingOtherUsers() { return pending.element().request.other_uids.size(); }
    public int pendingRegistrations() { return pending.size(); }
    public String pendingToken() { return pending.element().request.token; }
    public static int registrationRequests() { return requests; }
    public void completeRegistration(boolean ok, String error) {
        pending.remove().callback.accept(ok ? new TLRPC.TL_boolTrue() : null, error == null ? null : new TLRPC.TL_error(error));
    }
    public static void reset() { Instance = new ConnectionsManager[UserConfig.MAX_ACCOUNT_COUNT]; nativePushRegistrationId = null; regDestinations = regUpdates = requests = 0; }
'''.replace('/* SEED */', expected_seed) + '\n'.join(method(source, sig) for sig in signatures) + '\n}\n'


def push_source(source):
    signatures = ['static boolean allowsPushRegistration(', 'static boolean isFirebaseReady(',
                  'static long firebaseRegistrationGeneration(',
                  'static void onFirebaseRegistrationResult(', 'static void onAccountLoggedOut(',
                  'static void onFirebaseRecoveryOpportunity(', 'static void registerEnabledAccounts(',
                  'static void registerForegroundAccount(', 'public static void sendRegistrationToServer(',
                  'private static void publishRegistration(', 'public interface IPushListenerServiceProvider',
                  'public final static class GooglePushListenerServiceProvider']
    return '''package org.telegram.messenger;
import android.os.SystemClock;
import android.text.TextUtils;
import com.google.android.gms.common.ConnectionResult;
import com.google.android.gms.common.GoogleApiAvailability;
import com.google.firebase.FirebaseApp;
import com.google.firebase.messaging.FirebaseMessaging;
import org.telegram.tgnet.ConnectionsManager;
public class PushListenerController {
    public static final int PUSH_TYPE_FIREBASE = 2, PUSH_TYPE_HUAWEI = 13;
    public @interface PushType {}
    static class WegramPushObservation { static void stop() {} }
    private static FirebasePushState firebaseState = new FirebasePushState(UserConfig.MAX_ACCOUNT_COUNT);
    static void sendTokenStat(int account, int pushType) {}
    static void reset() {
        firebaseState = new FirebasePushState(UserConfig.MAX_ACCOUNT_COUNT);
        GooglePushListenerServiceProvider provider = GooglePushListenerServiceProvider.INSTANCE;
        provider.lastProbeAt = -provider.PENDING_PROBE_INTERVAL_MS;
        provider.probeGeneration = 0;
        provider.probePending = false;
    }
''' + '\n'.join(method(source, sig) for sig in signatures) + '\n}\n'


def messages_source(source):
    signatures = ['public void registerForPush(', 'private void registerForPush(', 'private void addOtherPushAccounts(']
    return '''package org.telegram.messenger;
import android.os.SystemClock;
import android.text.TextUtils;
import java.util.ArrayList;
import org.telegram.tgnet.ConnectionsManager;
import org.telegram.tgnet.TLRPC;
import org.telegram.tgnet.tl.TL_account;
class MessagesController {
    private static MessagesController[] live = new MessagesController[UserConfig.MAX_ACCOUNT_COUNT];
    static int instances;
    private final int currentAccount;
    private boolean registeringForPush;
    private long lastPushRegisterSendTime, pushRegistrationSession, pushRegistrationSerial, lastPushRegistrationGeneration, nextPushRegistrationAttempt, pushRegistrationFloodUntil;
    private String lastPushRegistrationToken;
    private MessagesController(int account) { currentAccount = account; }
    static MessagesController getInstance(int account) {
        instances |= 1 << account;
        if (live[account] == null) live[account] = new MessagesController(account);
        return live[account];
    }
    UserConfig getUserConfig() { return UserConfig.getInstance(currentAccount); }
    ConnectionsManager getConnectionsManager() { return ConnectionsManager.getInstance(currentAccount); }
    void putUser(TLRPC.User user, boolean cached) {}
    static void reset() { instances = 0; live = new MessagesController[UserConfig.MAX_ACCOUNT_COUNT]; }
''' + '\n'.join(method(source, sig) for sig in signatures) + '\n}\n'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--javac', default='javac')
    parser.add_argument('--java', default='java')
    args = parser.parse_args()
    source = Path(__file__).resolve().parents[2] / 'TMessagesProj/src/main/java/org/telegram'
    messenger = source / 'messenger'
    user_config = (messenger / 'UserConfig.java').read_text(encoding='utf-8')
    assert 'MAX_ACCOUNT_COUNT = 30;' in user_config
    assert 'MAX_ACCOUNT_DEFAULT_COUNT = MAX_ACCOUNT_COUNT;' in user_config
    slot_enumeration = '\n'.join(method(user_config, sig) for sig in (
        'public static boolean isAccountActivated(int account)', 'static int getActivatedAccountMask()',
        'private void markActivated(boolean active)', 'public static int[] getActivatedAccounts()',
        'public static int getFirstAvailableAccount()'))
    settings = (source / 'ui/NotificationsSettingsActivity.java').read_text(encoding='utf-8')
    settings_reset = settings.split('} else if (position == resetNotificationsRow) {', 1)[1].split('} else if (position == inappSoundRow)', 1)[0]
    assert settings_reset.index('BackgroundConnectionPolicy.resetNotificationSettings(currentAccount);') < settings_reset.index('ApplicationLoader.startPushService();') < settings_reset.index('adapter.notifyDataSetChanged();')
    accounts = (source / 'ui/SleepingAccountsActivity.java').read_text(encoding='utf-8')
    row = method(accounts, 'AccountRow(Context context, Theme.ResourcesProvider resourcesProvider)')
    assert ('connection.setColors(Theme.key_switchTrack, Theme.key_switchTrackChecked, '
            'Theme.key_windowBackgroundWhite, Theme.key_windowBackgroundWhite);') in ' '.join(row.split()), \
        'Account connections must use the standard settings switch colors in both states'
    file_loader = method((messenger / 'FileLoader.java').read_text(encoding='utf-8'), 'static synchronized FileLoader getInstanceIfCreated(')
    generated = {
        'ApplicationLoader': application_source,
        'NotificationsService': notifications_source,
        'PushListenerController': push_source,
        'MessagesController': messages_source,
    }
    harness_sources = {f'org/telegram/messenger/{name}.java': compile_method((messenger / f'{name}.java').read_text(encoding='utf-8'))
                       for name, compile_method in generated.items()}
    harness_sources['org/telegram/messenger/BackgroundPolicyHarness.java'] = HARNESS
    harness_sources['org/telegram/tgnet/ConnectionsManager.java'] = connections_source((source / 'tgnet/ConnectionsManager.java').read_text(encoding='utf-8'))
    with tempfile.TemporaryDirectory(prefix='background-policy-', dir=Path(__file__).resolve().parent) as temp:
        folder = Path(temp)
        for name, java_source in (STUBS | harness_sources).items():
            file = folder / name
            file.parent.mkdir(parents=True, exist_ok=True)
            java_source = java_source.replace('/* PEEK_FILE_LOADER */', file_loader)
            java_source = java_source.replace('/* SESSION_SETTINGS */', method(
                user_config, 'BackgroundConnectionPolicy.ChangeResult setBackgroundConnectionForSession('))
            file.write_text(java_source.replace('/* SLOT_ENUMERATION */', slot_enumeration), encoding='utf-8')
        for name in ('BackgroundConnectionPolicy.java', 'FirebasePushState.java'):
            shutil.copyfile(messenger / name, folder / 'org/telegram/messenger' / name)
        files = [str(file) for file in folder.rglob('*.java')]
        subprocess.run([args.javac, '-encoding', 'UTF-8', '-d', str(folder / 'classes'), *files], check=True, timeout=120)
        subprocess.run([args.java, '-cp', str(folder / 'classes'), 'org.telegram.messenger.BackgroundPolicyHarness'], check=True, timeout=60)
    print('Limits: host doubles for the SDK, Android service, JNI and RPC. No real push delivery, device power or Android scheduling is measured.')


if __name__ == '__main__':
    main()
