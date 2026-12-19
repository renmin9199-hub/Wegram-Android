/* SPDX-License-Identifier: GPL-2.0-or-later */
/*
 * Wegram project contribution: account connection preferences, sleeping policy and background slot limits.
 * See COPYRIGHT.md in the repository root for provenance and rights-holder status.
 */
package org.telegram.messenger;

import android.content.Context;
import android.content.SharedPreferences;

import org.telegram.tgnet.ConnectionsManager;

import java.util.concurrent.atomic.AtomicReferenceArray;

/** Shared settings for account-specific connections and the app-wide foreground service. */
public final class BackgroundConnectionPolicy {
    public static final int MAX_BACKGROUND_CONNECTIONS = 10;
    private static final long LOGOUT_TIMEOUT_MS = 12_000;

    public enum ChangeResult {
        APPLIED,
        LIMIT_REACHED,
        STORAGE_ERROR
    }

    private static final String SERVICE_PREFERENCES = "wegram_background";
    private static final String SERVICE_ENABLED = "serviceEnabled";
    private static final String LEGACY_MIGRATED = "legacyPushServiceMigrated";
    private static final String CONNECTION_ENABLED = "pushConnection";
    private static final String DEFAULT_CONNECTION_ASSIGNED = "wegramBackgroundConnectionDefault";
    private static final Object migrationLock = new Object();
    private static final Object connectionSettingsLock = new Object();
    private static final Object accountLock = new Object();
    private static volatile int enabledAccounts = -1;
    // Accessed under connectionSettingsLock. Keep choices beyond the effective cap so disabling
    // one account restores the next eligible choice without reopening preferences.
    private static int loadedAccounts;
    private static int explicitConnections;
    private static int assignedDefaults;
    private static final AtomicReferenceArray<PendingConnectionChange> pendingConnectionChanges =
            new AtomicReferenceArray<>(UserConfig.MAX_ACCOUNT_COUNT);
    private static volatile int loginAccounts;
    private static volatile int callAccounts;
    private static volatile int workingAccounts;
    private static volatile int retiringAccounts;
    // Only a confirmed local logout may hold this allowance across account retirement.
    private static final LogoutLease[] logoutLeases = new LogoutLease[UserConfig.MAX_ACCOUNT_COUNT];
    private static final int[] workCounts = new int[UserConfig.MAX_ACCOUNT_COUNT];
    private static final int[] workGenerations = new int[UserConfig.MAX_ACCOUNT_COUNT];
    private static final ThreadLocal<WorkLease> workContext = new ThreadLocal<>();

    private BackgroundConnectionPolicy() {
    }

    private static final class PendingConnectionChange {
        final UserConfig config;
        final long owner;
        final long session;

        PendingConnectionChange(UserConfig config, long owner, long session) {
            this.config = config;
            this.owner = owner;
            this.session = session;
        }
    }

    private static boolean validAccount(int account) {
        return account >= 0 && account < UserConfig.MAX_ACCOUNT_COUNT;
    }

    private static SharedPreferences accountPreferences(int account, String baseName) {
        // These are the same names used by MessagesController, without initializing
        // its network-dependent singleton from a ConnectionsManager constructor.
        return ApplicationLoader.applicationContext.getSharedPreferences(
                account == 0 ? baseName : baseName + account, Context.MODE_PRIVATE);
    }

    public static boolean isConnectionEnabled(int account) {
        if (!validAccount(account) || ApplicationLoader.applicationContext == null) {
            return false;
        }
        int accounts = enabledAccounts;
        if (accounts == -1) {
            synchronized (connectionSettingsLock) {
                if (enabledAccounts == -1) {
                    enabledAccounts = readEnabledAccounts();
                }
                accounts = enabledAccounts;
            }
        }
        return (accounts & (1 << account)) != 0;
    }

    public static boolean shouldUseNativePushConnection(int account) {
        return !BuildConfig.WEGRAM_PLAY_RELEASE && isConnectionEnabled(account)
                && (accountPreferences(account, "Notifications").getBoolean(CONNECTION_ENABLED, false)
                    || !PushListenerController.isFirebaseReady(account)
                    || accountPreferences(account, "mainconfig").getBoolean("backgroundConnection", false));
    }

    public static void setConnectionEnabledAsync(int account, long owner, boolean enabled,
                                                 Utilities.Callback<ChangeResult> onComplete) {
        if (owner == 0 || !validAccount(account) || !UserConfig.isAccountActivated(account)) {
            return;
        }
        UserConfig config = UserConfig.getAccountForDisplay(account);
        long session = config.getLocalDataSession(owner);
        if (session == 0) {
            return;
        }
        PendingConnectionChange request = new PendingConnectionChange(config, owner, session);
        PendingConnectionChange pending;
        do {
            pending = pendingConnectionChanges.get(account);
            if (pending != null && pending.config == config && pending.owner == owner && pending.session == session) {
                return;
            }
            if (config.getLocalDataSession(owner) != session) {
                return;
            }
        } while (!pendingConnectionChanges.compareAndSet(account, pending, request));
        Utilities.globalQueue.postRunnable(() -> {
            ChangeResult result;
            try {
                result = config.setBackgroundConnectionForSession(owner, session, enabled);
            } catch (RuntimeException e) {
                FileLog.e(e);
                result = ChangeResult.STORAGE_ERROR;
            }
            ChangeResult completed = result;
            AndroidUtilities.runOnUIThread(() -> {
                if (pendingConnectionChanges.compareAndSet(account, request, null)
                        && completed != null && config.getLocalDataSession(owner) == session && onComplete != null) {
                    onComplete.run(completed);
                }
            });
        });
    }

    static ChangeResult setConnectionEnabled(int account, boolean enabled) {
        if (!validAccount(account)) {
            throw new IllegalArgumentException("Invalid account slot: " + account);
        }
        final int newlyEnabledAccounts;
        synchronized (connectionSettingsLock) {
            int slot = 1 << account;
            int activeAccounts = UserConfig.getActivatedAccountMask();
            if ((activeAccounts & slot) == 0) {
                return ChangeResult.STORAGE_ERROR;
            }
            int previouslyEnabledAccounts = loadedAccounts == activeAccounts && enabledAccounts != -1 ? enabledAccounts : 0;
            if (enabled) {
                if (enabledAccounts == -1 || loadedAccounts != activeAccounts) {
                    enabledAccounts = readEnabledAccounts();
                }
                if ((enabledAccounts & slot) == 0 && Integer.bitCount(enabledAccounts) >= MAX_BACKGROUND_CONNECTIONS) {
                    return ChangeResult.LIMIT_REACHED;
                }
            }
            SharedPreferences preferences = accountPreferences(account, "Notifications");
            Boolean previous = preferences.contains(CONNECTION_ENABLED)
                    ? preferences.getBoolean(CONNECTION_ENABLED, false) : null;
            if (!preferences.edit().putBoolean(CONNECTION_ENABLED, enabled).commit()) {
                SharedPreferences.Editor rollback = preferences.edit();
                if (previous == null) {
                    rollback.remove(CONNECTION_ENABLED);
                } else {
                    rollback.putBoolean(CONNECTION_ENABLED, previous);
                }
                rollback.apply();
                return ChangeResult.STORAGE_ERROR;
            }
            if (enabledAccounts == -1 || loadedAccounts != UserConfig.getActivatedAccountMask()) {
                enabledAccounts = readEnabledAccounts();
            } else {
                explicitConnections = enabled ? explicitConnections | slot : explicitConnections & ~slot;
                assignedDefaults &= ~slot;
                enabledAccounts = selectEnabledAccounts(explicitConnections, assignedDefaults);
            }
            newlyEnabledAccounts = enabledAccounts & ~previouslyEnabledAccounts;
        }
        AndroidUtilities.runOnUIThread(() -> applyAccountStateChanged(newlyEnabledAccounts));
        return ChangeResult.APPLIED;
    }

    public static void resetNotificationSettings(int account) {
        synchronized (connectionSettingsLock) {
            SharedPreferences preferences = accountPreferences(account, "Notifications");
            SharedPreferences.Editor editor = preferences.edit().clear();
            for (String key : new String[] { CONNECTION_ENABLED, DEFAULT_CONNECTION_ASSIGNED }) {
                if (preferences.contains(key)) {
                    editor.putBoolean(key, preferences.getBoolean(key, false));
                }
            }
            editor.commit();
        }
    }

    private static int readEnabledAccounts() {
        int activeAccounts = UserConfig.getActivatedAccountMask();
        int enabled = 0;
        int assigned = 0;
        int unassigned = 0;
        for (int account = 0; account < UserConfig.MAX_ACCOUNT_COUNT; account++) {
            int slot = 1 << account;
            if ((activeAccounts & slot) == 0) {
                continue;
            }
            SharedPreferences preferences = accountPreferences(account, "Notifications");
            if (preferences.contains(CONNECTION_ENABLED)) {
                if (preferences.getBoolean(CONNECTION_ENABLED, false)) {
                    enabled |= slot;
                }
            } else if (preferences.contains(DEFAULT_CONNECTION_ASSIGNED)) {
                if (preferences.getBoolean(DEFAULT_CONNECTION_ASSIGNED, false)) {
                    assigned |= slot;
                }
            } else {
                unassigned |= slot;
            }
        }
        // Freeze defaults for existing sessions before granting a place to a new login.
        // Keep this separate from pushConnection, whose explicit true also requests native push.
        int effective = selectEnabledAccounts(enabled, assigned);
        int defaults = takeFirstSlots(unassigned & ((1 << MAX_BACKGROUND_CONNECTIONS) - 1),
                MAX_BACKGROUND_CONNECTIONS - Integer.bitCount(effective));
        while (unassigned != 0) {
            int slot = Integer.lowestOneBit(unassigned);
            int account = Integer.numberOfTrailingZeros(slot);
            accountPreferences(account, "Notifications").edit()
                    .putBoolean(DEFAULT_CONNECTION_ASSIGNED, (defaults & slot) != 0).apply();
            unassigned &= ~slot;
        }
        loadedAccounts = activeAccounts;
        explicitConnections = enabled;
        assignedDefaults = assigned | defaults;
        return effective | defaults;
    }

    private static int selectEnabledAccounts(int explicit, int defaults) {
        int enabled = takeFirstSlots(explicit, MAX_BACKGROUND_CONNECTIONS);
        return enabled | takeFirstSlots(defaults, MAX_BACKGROUND_CONNECTIONS - Integer.bitCount(enabled));
    }

    private static int takeFirstSlots(int accounts, int count) {
        int result = 0;
        for (; accounts != 0 && count > 0; count--) {
            int slot = Integer.lowestOneBit(accounts);
            result |= slot;
            accounts &= ~slot;
        }
        return result;
    }

    public static boolean allowsNetwork(int account) {
        return allowsAutomaticNetwork(account)
                || validAccount(account) && ((workingAccounts | retiringAccounts) & (1 << account)) != 0;
    }

    public static boolean isLoggingOut(int account) {
        return validAccount(account) && (retiringAccounts & (1 << account)) != 0;
    }

    static LogoutLease beginLogout(int account, ConnectionsManager connection) {
        final LogoutLease lease;
        synchronized (accountLock) {
            if (!UserConfig.isAccountActivated(account) || logoutLeases[account] != null) {
                return null;
            }
            lease = new LogoutLease(account, connection);
            logoutLeases[account] = lease;
            retiringAccounts |= 1 << account;
        }
        updateConnectionAllowance(account);
        Utilities.stageQueue.postRunnable(lease.timeout, LOGOUT_TIMEOUT_MS);
        return lease;
    }

    public static void finishPendingLogout(int account) {
        if (!validAccount(account)) {
            return;
        }
        final LogoutLease lease;
        synchronized (accountLock) {
            lease = logoutLeases[account];
        }
        if (lease != null) {
            lease.finish(false);
        }
    }

    static final class LogoutLease {
        private final int account;
        private final ConnectionsManager connection;
        private final Runnable timeout = () -> finish(false);

        private LogoutLease(int account, ConnectionsManager connection) {
            this.account = account;
            this.connection = connection;
        }

        void runIfCurrent(Runnable action) {
            synchronized (accountLock) {
                if (logoutLeases[account] == this) {
                    action.run();
                }
            }
        }

        boolean finish(boolean serverConfirmed) {
            synchronized (accountLock) {
                if (logoutLeases[account] != this) {
                    return false;
                }
                logoutLeases[account] = null;
                retiringAccounts &= ~(1 << account);
                // Queue the native cleanup before another login may use this account slot.
                connection.cleanup(!serverConfirmed);
            }
            Utilities.stageQueue.cancelRunnable(timeout);
            updateConnectionAllowance(account);
            return true;
        }
    }

    static boolean allowsAutomaticNetwork(int account) {
        return validAccount(account) && (isConnectionEnabled(account) && UserConfig.isAccountActivated(account)
                || ((loginAccounts | callAccounts) & (1 << account)) != 0
                || account == UserConfig.selectedAccount && ApplicationLoader.isAccountScreenVisible());
    }

    static WorkPermit permitQueuedWork(int account) {
        synchronized (accountLock) {
            return allowsAutomaticNetwork(account) ? new WorkPermit(account, workGenerations[account]) : null;
        }
    }

    /** An explicit download may resume after queue preemption without holding a connection while queued. */
    static final class WorkPermit {
        private final int account;
        private final int generation;

        private WorkPermit(int account, int generation) {
            this.account = account;
            this.generation = generation;
        }

        WorkLease acquire() {
            WorkLease lease;
            synchronized (accountLock) {
                if (workGenerations[account] != generation || !UserConfig.isAccountActivated(account)) {
                    return null;
                }
                lease = createWorkLease(account);
            }
            updateConnectionAllowance(account);
            return lease;
        }
    }

    /**
     * Keeps a user-initiated operation connected after the app or account leaves the foreground.
     * A sleeping account cannot start an independent lease. An existing job may hand its own
     * lease to the next stage without permitting unrelated work to keep the account awake.
     */
    public static WorkLease acquireWorkLease(int account) {
        WorkLease lease;
        synchronized (accountLock) {
            if (!allowsAutomaticNetwork(account)) {
                return null;
            }
            lease = createWorkLease(account);
        }
        updateConnectionAllowance(account);
        return lease;
    }

    public static WorkLease acquireRequestLease(int account) {
        WorkLease parent = workContext.get();
        if (parent != null && parent.account == account) {
            WorkLease continuation = parent.retain();
            if (continuation != null) {
                return continuation;
            }
        }
        return acquireWorkLease(account);
    }

    /** A visible, unlocked bubble may display a sleeping account without enabling background push. */
    public static WorkLease acquireBubbleLease(int account, long owner, long session) {
        if (!validAccount(account) || owner <= 0 || session == 0 || !ApplicationLoader.isScreenOn
                || !UserConfig.isAccountActivated(account) || isLoggingOut(account)) return null;
        final WorkPermit permit;
        synchronized (accountLock) {
            permit = new WorkPermit(account, workGenerations[account]);
        }
        if (UserConfig.getAccountForDisplay(account).getLocalDataSession(owner) != session) return null;
        return permit.acquire();
    }

    public static WorkLease acquireUrlAuthRequestLease(int account, long owner, String session) {
        if (!validAccount(account) || owner == 0 || session == null || !UserConfig.isAccountActivated(account)
                || (!allowsAutomaticNetwork(account) && !ApplicationLoader.isAccountScreenVisible())) {
            return null;
        }
        final int generation;
        synchronized (accountLock) {
            generation = workGenerations[account];
        }
        if (!UserConfig.getAccountForDisplay(account).matchesLoginSession(owner, session)) {
            return null;
        }
        WorkLease lease;
        synchronized (accountLock) {
            if (workGenerations[account] != generation || !UserConfig.isAccountActivated(account)
                    || (!allowsAutomaticNetwork(account) && !ApplicationLoader.isAccountScreenVisible())) {
                return null;
            }
            lease = createWorkLease(account);
        }
        updateConnectionAllowance(account);
        return lease;
    }

    public static void runWithWorkLease(WorkLease lease, Runnable task) {
        if (lease == null) {
            task.run();
            return;
        }
        WorkLease previous = workContext.get();
        workContext.set(lease);
        try {
            task.run();
        } finally {
            if (previous == null) {
                workContext.remove();
            } else {
                workContext.set(previous);
            }
            lease.close();
        }
    }

    private static WorkLease createWorkLease(int account) {
        workCounts[account]++;
        workingAccounts |= 1 << account;
        return new WorkLease(account, workGenerations[account]);
    }

    public static final class WorkLease implements AutoCloseable {
        private final int account;
        private final int generation;
        private boolean closed;

        private WorkLease(int account, int generation) {
            this.account = account;
            this.generation = generation;
        }

        public WorkLease retain() {
            synchronized (accountLock) {
                return closed || workGenerations[account] != generation ? null : createWorkLease(account);
            }
        }

        @Override
        public void close() {
            synchronized (accountLock) {
                if (closed) {
                    return;
                }
                closed = true;
                if (workGenerations[account] != generation || --workCounts[account] != 0) {
                    return;
                }
                workingAccounts &= ~(1 << account);
            }
            updateConnectionAllowance(account);
        }
    }

    private static void updateConnectionAllowance(int account) {
        ConnectionsManager connection = ConnectionsManager.getInstanceIfCreated(account);
        if (connection != null) {
            connection.updateBackgroundConnectionAllowance();
        }
    }

    public static void setLoginAccountActive(int account, boolean active) {
        if (!validAccount(account)) {
            return;
        }
        synchronized (accountLock) {
            int slot = 1 << account;
            loginAccounts = active ? loginAccounts | slot : loginAccounts & ~slot;
        }
        onForegroundStateChanged();
    }

    public static void setCallAccountActive(int account, boolean active) {
        if (!validAccount(account)) {
            return;
        }
        synchronized (accountLock) {
            int slot = 1 << account;
            callAccounts = active ? callAccounts | slot : callAccounts & ~slot;
        }
        onForegroundStateChanged();
    }

    public static void onAccountStateChanged() {
        final int accountsToInitialize;
        synchronized (connectionSettingsLock) {
            accountsToInitialize = readEnabledAccounts();
            enabledAccounts = accountsToInitialize;
        }
        applyAccountStateChanged(accountsToInitialize);
    }

    static void onAccountRetired(int account) {
        synchronized (connectionSettingsLock) {
            enabledAccounts = -1;
        }
        synchronized (accountLock) {
            workCounts[account] = 0;
            workGenerations[account]++;
            workingAccounts &= ~(1 << account);
            callAccounts &= ~(1 << account);
        }
    }

    private static void applyAccountStateChanged(int accountsToInitialize) {
        for (int remaining = accountsToInitialize; remaining != 0; remaining &= remaining - 1) {
            int account = Integer.numberOfTrailingZeros(remaining);
            // A later write or logout can change eligibility before this callback runs.
            if (UserConfig.isAccountActivated(account) && isConnectionEnabled(account)) {
                ApplicationLoader.initializeAccount(account);
            }
        }
        onForegroundStateChanged();
        AndroidUtilities.runOnUIThread(() -> {
            NotificationCenter.getGlobalInstance().postNotificationName(NotificationCenter.backgroundConnectionPolicyChanged);
            PushListenerController.registerEnabledAccounts();
        });
    }

    public static void onSelectedAccountChanged() {
        ApplicationLoader.initializeAccount(UserConfig.selectedAccount);
        onForegroundStateChanged();
    }

    public static void onForegroundStateChanged() {
        applyToActiveConnections();
        ApplicationLoader.startPushService();
        AndroidUtilities.runOnUIThread(PushListenerController::registerForegroundAccount);
    }

    private static SharedPreferences servicePreferences() {
        SharedPreferences preferences = ApplicationLoader.applicationContext.getSharedPreferences(
                SERVICE_PREFERENCES, Context.MODE_PRIVATE);
        synchronized (migrationLock) {
            if (!preferences.getBoolean(LEGACY_MIGRATED, false)) {
                SharedPreferences legacy = accountPreferences(0, "Notifications");
                SharedPreferences.Editor editor = preferences.edit().putBoolean(LEGACY_MIGRATED, true);
                if (!preferences.contains(SERVICE_ENABLED) && legacy.contains("pushService")) {
                    editor.putBoolean(SERVICE_ENABLED, legacy.getBoolean("pushService", false));
                }
                editor.commit();
            }
        }
        return preferences;
    }

    public static boolean isServiceEnabled() {
        if (BuildConfig.WEGRAM_PLAY_RELEASE) {
            return false;
        }
        SharedPreferences preferences = servicePreferences();
        if (preferences.contains(SERVICE_ENABLED)) {
            return preferences.getBoolean(SERVICE_ENABLED, false);
        }
        return !BuildConfig.WEGRAM_FIREBASE_ENABLED || hasServiceAccount(false);
    }

    public static void setServiceEnabled(boolean enabled) {
        if (BuildConfig.WEGRAM_PLAY_RELEASE) {
            return;
        }
        boolean explicitStart = enabled && !isServiceEnabled() && ApplicationLoader.isAccountScreenVisible();
        servicePreferences().edit().putBoolean(SERVICE_ENABLED, enabled).apply();
        if (explicitStart) {
            // An explicit settings tap in the foreground can retry a previously rejected start.
            ApplicationLoader.onBackgroundServiceStartOpportunity();
        } else {
            ApplicationLoader.startPushService();
        }
    }

    public static boolean shouldRunService() {
        if (BuildConfig.WEGRAM_PLAY_RELEASE || ApplicationLoader.applicationContext == null) {
            return false;
        }
        SharedPreferences preferences = servicePreferences();
        boolean optedIn = preferences.contains(SERVICE_ENABLED);
        if (optedIn && !preferences.getBoolean(SERVICE_ENABLED, false)) {
            return false;
        }
        return hasServiceAccount(optedIn);
    }

    private static boolean hasServiceAccount(boolean explicitlyEnabled) {
        for (int account : UserConfig.getActivatedAccounts()) {
            if ((explicitlyEnabled || !PushListenerController.isFirebaseReady(account))
                    && shouldUseNativePushConnection(account)) {
                return true;
            }
        }
        return false;
    }

    static void applyToActiveConnections() {
        for (int account = 0; account < UserConfig.MAX_ACCOUNT_COUNT; account++) {
            ConnectionsManager connection = ConnectionsManager.getInstanceIfCreated(account);
            if (connection != null) {
                boolean active = UserConfig.isAccountActivated(account);
                connection.updateBackgroundConnectionAllowance();
                connection.setPushConnectionEnabled(active && shouldUseNativePushConnection(account));
            }
        }
    }
}
