package org.telegram.messenger;

import android.content.SharedPreferences;

/** Local folder-bar preferences, scoped to a Telegram user rather than a login slot. */
public final class ManagedFolderPrefs {
    private static final String VISIBLE = "visible";
    private static final String POSITION = "position";

    private ManagedFolderPrefs() {}

    private static SharedPreferences settings(long userId) {
        return WegramLocal.settings("managed_folder", userId);
    }

    public static boolean isVisible(int account) {
        long userId = WegramLocal.owner(account);
        return userId != 0 && settings(userId).getBoolean(VISIBLE, false);
    }

    public static void setVisible(int account, boolean visible) {
        long userId = WegramLocal.owner(account);
        if (userId == 0) {
            return;
        }
        SharedPreferences prefs = settings(userId);
        boolean hadChoice = prefs.contains(VISIBLE);
        boolean previous = prefs.getBoolean(VISIBLE, false);
        if (hadChoice && previous == visible) {
            return;
        }

        // Save an explicit choice before returning, including OFF when no value was stored.
        if (!prefs.edit().putBoolean(VISIBLE, visible).commit()) {
            SharedPreferences.Editor rollback = prefs.edit();
            if (hadChoice) {
                rollback.putBoolean(VISIBLE, previous);
            } else {
                rollback.remove(VISIBLE);
            }
            rollback.apply();
            FileLog.e("Could not save managed folder visibility");
            return;
        }
        if (previous != visible) {
            NotificationCenter.getInstance(account).postNotificationName(NotificationCenter.wegramManagedFolderVisibilityChanged);
        }
    }

    /** The visual slot between ordinary folders, clamped when the real folder count changes. */
    public static int getPosition(int account, int folderCount) {
        long userId = WegramLocal.owner(account);
        if (userId == 0) {
            return folderCount;
        }
        int saved = settings(userId).getInt(POSITION, folderCount);
        int firstAllowed = UserConfig.getInstance(account).isPremium() ? 0 : Math.min(1, folderCount);
        return Math.max(firstAllowed, Math.min(folderCount, saved));
    }

    public static void setPosition(int account, int position) {
        long userId = WegramLocal.owner(account);
        if (userId != 0) {
            settings(userId).edit().putInt(POSITION, position).apply();
        }
    }
}
