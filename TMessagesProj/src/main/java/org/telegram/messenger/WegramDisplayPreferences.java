package org.telegram.messenger;

import android.content.SharedPreferences;

/** Device-local visibility of profile information and native reminders. */
public final class WegramDisplayPreferences {
    private static final String OWN_BIRTHDAY = "hide_own_birthday_prompt";
    private static final String OTHER_BIRTHDAYS = "hide_others_birthday_reminder";
    private static final String SHOW_USER_ID = "show_user_id";

    private WegramDisplayPreferences() {}

    public static boolean hideOwnBirthdayPrompt() {
        return preferences().getBoolean(OWN_BIRTHDAY, false);
    }

    public static boolean hideOthersBirthdayReminder() {
        return preferences().getBoolean(OTHER_BIRTHDAYS, false);
    }

    public static boolean showUserId() {
        return preferences().getBoolean(SHOW_USER_ID, true);
    }

    public static void setShowUserId(boolean show) {
        setVisibility(SHOW_USER_ID, true, show, NotificationCenter.wegramUserIdDisplayChanged);
    }

    public static void setHideOwnBirthdayPrompt(boolean hidden) {
        setVisibility(OWN_BIRTHDAY, false, hidden, NotificationCenter.wegramBirthdayDisplayChanged);
    }

    public static void setHideOthersBirthdayReminder(boolean hidden) {
        setVisibility(OTHER_BIRTHDAYS, false, hidden, NotificationCenter.wegramBirthdayDisplayChanged);
    }

    private static SharedPreferences preferences() {
        return WegramLocal.settings("display", 0);
    }

    private static void setVisibility(String key, boolean defaultValue, boolean enabled, int event) {
        SharedPreferences preferences = preferences();
        boolean previous = preferences.getBoolean(key, defaultValue);
        if (previous == enabled) {
            return;
        }
        boolean hadChoice = preferences.contains(key);
        if (!preferences.edit().putBoolean(key, enabled).commit()) {
            SharedPreferences.Editor rollback = preferences.edit();
            if (hadChoice) {
                rollback.putBoolean(key, previous);
            } else {
                rollback.remove(key);
            }
            rollback.apply();
            FileLog.e("Could not save display visibility: " + key);
            return;
        }
        NotificationCenter.getGlobalInstance().postNotificationName(event);
    }
}
