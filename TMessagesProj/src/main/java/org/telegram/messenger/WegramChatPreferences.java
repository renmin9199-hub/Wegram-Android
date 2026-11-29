package org.telegram.messenger;

import android.content.SharedPreferences;

/** Local chat behavior. Folder tabs follow the Telegram account; composer and gesture defaults follow the device. */
public final class WegramChatPreferences {
    private static final String HIDE_ALL = "hide_all_tab";
    private static final String HIDE_FOLDERS = "hide_folder_tabs";
    private static final String NO_NEXT_CHANNEL = "disable_next_channel";
    private static final String LINK_PREVIEW = "text_link_preview";

    private WegramChatPreferences() {}

    public static boolean hideAllTab(int account) {
        return accountTabSetting(account, HIDE_ALL);
    }

    public static boolean hideFolderTabs(int account) {
        return accountTabSetting(account, HIDE_FOLDERS);
    }

    public static void setHideAllTab(int account, boolean enabled) {
        setAccountTabSetting(account, HIDE_ALL, enabled);
    }

    public static void setHideFolderTabs(int account, boolean enabled) {
        setAccountTabSetting(account, HIDE_FOLDERS, enabled);
    }

    public static boolean isNextChannelDisabled() {
        return deviceSettings().getBoolean(NO_NEXT_CHANNEL, false);
    }

    public static void setNextChannelDisabled(boolean disabled) {
        save(deviceSettings(), NO_NEXT_CHANNEL, disabled, false);
    }

    public static boolean isLinkPreviewEnabled() {
        return deviceSettings().getBoolean(LINK_PREVIEW, true);
    }

    public static void setLinkPreviewEnabled(boolean enabled) {
        save(deviceSettings(), LINK_PREVIEW, enabled, true);
    }

    private static SharedPreferences deviceSettings() {
        return WegramLocal.settings("chat_behavior", 0);
    }

    private static boolean accountTabSetting(int account, String key) {
        long owner = WegramLocal.owner(account);
        return owner != 0 && WegramLocal.settings("chat_behavior", owner).getBoolean(key, false);
    }

    private static void setAccountTabSetting(int account, String key, boolean enabled) {
        long owner = WegramLocal.owner(account);
        if (owner == 0) {
            return;
        }
        if (save(WegramLocal.settings("chat_behavior", owner), key, enabled, false)) {
            NotificationCenter.getInstance(account).postNotificationName(NotificationCenter.wegramChatTabsPreferenceChanged);
        }
    }

    private static boolean save(SharedPreferences preferences, String key, boolean enabled, boolean defaultValue) {
        boolean hasChoice = preferences.contains(key);
        boolean before = preferences.getBoolean(key, defaultValue);
        if (hasChoice && before == enabled) {
            return false;
        }
        if (preferences.edit().putBoolean(key, enabled).commit()) {
            return before != enabled;
        }
        // A failed Android preferences write can also change the in-memory value.
        SharedPreferences.Editor rollback = preferences.edit();
        if (hasChoice) {
            rollback.putBoolean(key, before);
        } else {
            rollback.remove(key);
        }
        rollback.apply();
        FileLog.e("Could not save chat behavior setting: " + key);
        return false;
    }
}
