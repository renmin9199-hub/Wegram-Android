/* SPDX-License-Identifier: GPL-2.0-or-later */
package org.telegram.messenger;

import android.content.Context;
import android.content.SharedPreferences;

import org.telegram.tgnet.ConnectionsManager;

/** Shared settings for account-specific connections and the app-wide foreground service. */
public final class BackgroundConnectionPolicy {
    private static final String SERVICE_PREFERENCES = "wegram_background";
    private static final String SERVICE_ENABLED = "serviceEnabled";
    private static final String LEGACY_MIGRATED = "legacyPushServiceMigrated";
    private static final Object migrationLock = new Object();

    private BackgroundConnectionPolicy() {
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
        SharedPreferences preferences = accountPreferences(account, "Notifications");
        if (preferences.contains("pushConnection")) {
            return preferences.getBoolean("pushConnection", false);
        }
        // A build without FCM needs Telegram's own push connection after the normal
        // connection is paused. An explicit user choice above always takes priority.
        return !BuildConfig.WEGRAM_FIREBASE_ENABLED
                || accountPreferences(account, "mainconfig").getBoolean("backgroundConnection", false);
    }

    public static void setConnectionEnabled(int account, boolean enabled) {
        if (!validAccount(account)) {
            throw new IllegalArgumentException("Invalid account slot: " + account);
        }
        accountPreferences(account, "Notifications").edit().putBoolean("pushConnection", enabled).commit();
        UserConfig config = UserConfig.getInstance(account);
        config.loadConfig();
        if (config.isClientActivated()) {
            ConnectionsManager.getInstance(account).setPushConnectionEnabled(enabled);
        }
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
        return servicePreferences().getBoolean(SERVICE_ENABLED, !BuildConfig.WEGRAM_FIREBASE_ENABLED);
    }

    public static void setServiceEnabled(boolean enabled) {
        servicePreferences().edit().putBoolean(SERVICE_ENABLED, enabled).commit();
    }

    public static boolean hasActiveAccounts() {
        if (ApplicationLoader.applicationContext == null) {
            return false;
        }
        for (int account = 0; account < UserConfig.MAX_ACCOUNT_COUNT; account++) {
            UserConfig config = UserConfig.getInstance(account);
            config.loadConfig();
            if (config.isClientActivated()) {
                return true;
            }
        }
        return false;
    }

    public static boolean shouldRunService() {
        if (ApplicationLoader.applicationContext == null || !isServiceEnabled()) {
            return false;
        }
        for (int account = 0; account < UserConfig.MAX_ACCOUNT_COUNT; account++) {
            UserConfig config = UserConfig.getInstance(account);
            config.loadConfig();
            if (config.isClientActivated() && isConnectionEnabled(account)) {
                return true;
            }
        }
        return false;
    }
}
