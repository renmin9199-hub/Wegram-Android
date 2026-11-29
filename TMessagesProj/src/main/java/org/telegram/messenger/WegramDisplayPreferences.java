package org.telegram.messenger;

import android.content.SharedPreferences;

/** Device-local visibility of native reminders. */
public final class WegramDisplayPreferences {
    private static final String OWN_BIRTHDAY = "hide_own_birthday_prompt";
    private static final String OTHER_BIRTHDAYS = "hide_others_birthday_reminder";

    private WegramDisplayPreferences() {}

    public static boolean hideOwnBirthdayPrompt() {
        return preferences().getBoolean(OWN_BIRTHDAY, false);
    }

    public static boolean hideOthersBirthdayReminder() {
        return preferences().getBoolean(OTHER_BIRTHDAYS, false);
    }

    public static void setHideOwnBirthdayPrompt(boolean hidden) {
        setHidden(OWN_BIRTHDAY, hidden);
    }

    public static void setHideOthersBirthdayReminder(boolean hidden) {
        setHidden(OTHER_BIRTHDAYS, hidden);
    }

    private static SharedPreferences preferences() {
        return WegramLocal.settings("display", 0);
    }

    private static void setHidden(String key, boolean hidden) {
        SharedPreferences preferences = preferences();
        boolean previous = preferences.getBoolean(key, false);
        if (previous == hidden) {
            return;
        }
        boolean hadChoice = preferences.contains(key);
        if (!preferences.edit().putBoolean(key, hidden).commit()) {
            SharedPreferences.Editor rollback = preferences.edit();
            if (hadChoice) {
                rollback.putBoolean(key, previous);
            } else {
                rollback.remove(key);
            }
            rollback.apply();
            FileLog.e("Could not save birthday reminder visibility: " + key);
            return;
        }
        NotificationCenter.getGlobalInstance().postNotificationName(NotificationCenter.wegramBirthdayDisplayChanged);
    }
}
