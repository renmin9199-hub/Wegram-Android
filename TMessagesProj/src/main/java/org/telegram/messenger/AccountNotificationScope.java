package org.telegram.messenger;

import android.content.Context;
import android.content.SharedPreferences;

/** Device-wide notification visibility, independent of any account slot's settings. */
public final class AccountNotificationScope {
    private static final String ALL_ACCOUNTS = "all_accounts";
    private static final String LEGACY_MIGRATED = "legacy_migrated";
    private static final boolean DEFAULT_ALL_ACCOUNTS = true;

    // Keep a known legacy selection available if storage failed before slot zero was reset.
    private static Boolean pendingLegacyMode;

    private AccountNotificationScope() {}

    public static synchronized boolean isAllAccounts() {
        return effectiveMode(preferences());
    }

    public static boolean allowsAccount(int account) {
        return account == UserConfig.selectedAccount || isAllAccounts();
    }

    static synchronized boolean setAllAccounts(boolean allAccounts) {
        SharedPreferences preferences = preferences();
        boolean changed = effectiveMode(preferences) != allAccounts;
        if (changed || !preferences.contains(ALL_ACCOUNTS) || !preferences.getBoolean(LEGACY_MIGRATED, false)) {
            if (!save(preferences, allAccounts)) {
                return false;
            }
            pendingLegacyMode = null;
        }
        return changed;
    }

    static synchronized void migrateLegacy() {
        SharedPreferences preferences = preferences();
        if (preferences.getBoolean(LEGACY_MIGRATED, false)) {
            return;
        }

        Boolean legacy = preferences.contains(ALL_ACCOUNTS) ? null : legacyMode();
        pendingLegacyMode = save(preferences, legacy) ? null : legacy;
    }

    private static SharedPreferences preferences() {
        return WegramLocal.settings("notification_scope", 0);
    }

    private static boolean effectiveMode(SharedPreferences preferences) {
        if (preferences.contains(ALL_ACCOUNTS)) {
            return preferences.getBoolean(ALL_ACCOUNTS, DEFAULT_ALL_ACCOUNTS);
        }
        Boolean legacy = preferences.getBoolean(LEGACY_MIGRATED, false) ? null : legacyMode();
        return legacy != null ? legacy : DEFAULT_ALL_ACCOUNTS;
    }

    private static Boolean legacyMode() {
        if (pendingLegacyMode != null) {
            return pendingLegacyMode;
        }
        // Previous releases used a boolean in login slot zero's notification preferences.
        SharedPreferences legacy = ApplicationLoader.applicationContext.getSharedPreferences("Notifications", Context.MODE_PRIVATE);
        Object saved = legacy.getAll().get("AllAccounts");
        return saved instanceof Boolean ? (Boolean) saved : null;
    }

    private static boolean save(SharedPreferences preferences, Boolean allAccounts) {
        Boolean previousMode = storedBoolean(preferences, ALL_ACCOUNTS);
        Boolean previousMigration = storedBoolean(preferences, LEGACY_MIGRATED);
        SharedPreferences.Editor editor = preferences.edit().putBoolean(LEGACY_MIGRATED, true);
        if (allAccounts != null) {
            editor.putBoolean(ALL_ACCOUNTS, allAccounts);
        }
        if (editor.commit()) {
            return true;
        }
        // Android changes the in-memory snapshot even when its disk write fails.
        SharedPreferences.Editor rollback = preferences.edit();
        restore(rollback, ALL_ACCOUNTS, previousMode);
        restore(rollback, LEGACY_MIGRATED, previousMigration);
        rollback.apply();
        return false;
    }

    private static Boolean storedBoolean(SharedPreferences preferences, String key) {
        return preferences.contains(key) ? preferences.getBoolean(key, false) : null;
    }

    private static void restore(SharedPreferences.Editor editor, String key, Boolean value) {
        if (value == null) {
            editor.remove(key);
        } else {
            editor.putBoolean(key, value);
        }
    }
}
