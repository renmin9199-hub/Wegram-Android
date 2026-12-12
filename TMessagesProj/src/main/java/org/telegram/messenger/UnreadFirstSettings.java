/*
 * Wegram project contribution: the device-local unread-first preference.
 * See COPYRIGHT.md in the repository root for provenance and rights-holder status.
 */

package org.telegram.messenger;

import android.content.SharedPreferences;

/** Device-local display preference, separate from per-account notification delivery. */
public final class UnreadFirstSettings {
    private static final String ENABLED = "enabled";

    private UnreadFirstSettings() {}

    private static SharedPreferences preferences() {
        return WegramLocal.settings("unread_first", 0);
    }

    public static boolean isEnabled() {
        return preferences().getBoolean(ENABLED, true);
    }

    public static void setEnabled(boolean enabled) {
        if (isEnabled() == enabled) return;
        preferences().edit().putBoolean(ENABLED, enabled).apply();
        NotificationCenter.getGlobalInstance().postNotificationName(NotificationCenter.wegramUnreadFirstChanged);
    }
}
