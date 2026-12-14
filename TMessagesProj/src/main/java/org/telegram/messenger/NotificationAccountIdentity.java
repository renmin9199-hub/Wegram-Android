/* SPDX-License-Identifier: GPL-2.0-or-later */
package org.telegram.messenger;

import android.content.Intent;

/** Binds a notification to the login that created it, not merely a reusable account slot. */
public final class NotificationAccountIdentity {
    private static final String OWNER_ID = "chelp_notification_owner";
    private static final String SESSION_ID = "chelp_notification_session";

    private NotificationAccountIdentity() {
    }

    public static void attach(Intent intent, int account) {
        UserConfig config = UserConfig.getAccountForDisplay(account);
        intent.putExtra("currentAccount", account);
        intent.putExtra(OWNER_ID, config.getClientUserId());
        intent.putExtra(SESSION_ID, config.getNotificationSessionId());
    }

    public static String sessionKey(int account) {
        UserConfig config = UserConfig.getAccountForDisplay(account);
        return config.getClientUserId() + "_" + config.getNotificationSessionId();
    }

    public static boolean isCurrent(Intent intent, int account) {
        if (intent == null || !intent.hasExtra(OWNER_ID) || !intent.hasExtra(SESSION_ID)
                || intent.getIntExtra("currentAccount", -1) != account
                || !UserConfig.isValidAccount(account)) {
            return false;
        }
        UserConfig config = UserConfig.getAccountForDisplay(account);
        return intent.getLongExtra(OWNER_ID, 0) == config.getClientUserId()
                && config.getNotificationSessionId().equals(intent.getStringExtra(SESSION_ID));
    }

    /** Ordinary launcher/deep-link/shortcut Intents have no notification identity. */
    public static boolean isStale(Intent intent) {
        return intent != null && (intent.hasExtra(OWNER_ID) || intent.hasExtra(SESSION_ID))
                && !isCurrent(intent, intent.getIntExtra("currentAccount", -1));
    }
}
