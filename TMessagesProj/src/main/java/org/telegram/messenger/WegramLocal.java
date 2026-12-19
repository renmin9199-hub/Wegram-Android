package org.telegram.messenger;

import android.content.Context;
import android.content.SharedPreferences;
import android.os.Build;
import android.text.TextUtils;
import org.telegram.tgnet.TLRPC;

import java.util.HashMap;
import java.util.HashSet;
import java.util.Map;

public final class WegramLocal {
    private static final long DELETION_RETRY_DELAY = 60_000;
    private static final String DELETION_WRITE_MARKER = "wegram_deletion_disk_write";
    // Accessed under the class lock if a disk write cannot be confirmed yet.
    private static final HashMap<Long, String> deletionWriteRetries = new HashMap<>();
    // Accessed on globalQueue only. QuickReplyStore sends its write receipt back to that queue.
    private static final HashSet<Long> runningDeletions = new HashSet<>();

    private WegramLocal() {}

    public static SharedPreferences settings(String section, long user) {
        return ApplicationLoader.applicationContext.getSharedPreferences(settingsName(section, user), Context.MODE_PRIVATE);
    }

    private static String settingsName(String section, long user) {
        return "wegram_" + section + "_" + user;
    }

    static boolean deleteOwnerSettings(String section, long userId) {
        SharedPreferences preferences = settings(section, userId);
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.N) {
            return commitDeletion(preferences, preferences.edit().clear());
        }
        // Drain already-queued writes before deleting the file and its backup. Avoid scheduling
        // a marker removal via apply(), which could write a new file after deletion.
        boolean next = !preferences.getBoolean(DELETION_WRITE_MARKER, false);
        return preferences.edit().clear().putBoolean(DELETION_WRITE_MARKER, next).commit()
                && ApplicationLoader.applicationContext.deleteSharedPreferences(settingsName(section, userId));
    }
    private static SharedPreferences deletionJournal() {
        return settings("pending_account_deletion", 0);
    }

    static boolean commitDeletion(SharedPreferences preferences, SharedPreferences.Editor editor) {
        // Older Android versions can skip writing an unchanged in-memory value after a failed commit.
        boolean next = !preferences.getBoolean(DELETION_WRITE_MARKER, false);
        if (!editor.putBoolean(DELETION_WRITE_MARKER, next).commit()) return false;
        preferences.edit().remove(DELETION_WRITE_MARKER).apply();
        return true;
    }

    static synchronized boolean recordConfirmedDeletion(long userId, int slot, String sessionId) {
        String marker = slot + ":" + sessionId;
        deletionWriteRetries.put(userId, marker);
        return persistDeletionMarker(userId, marker);
    }

    static void retryConfirmedDeletion(long userId, int slot, String sessionId) {
        Utilities.globalQueue.postRunnable(() -> AndroidUtilities.runOnUIThread(() -> {
            if (recordConfirmedDeletion(userId, slot, sessionId)) {
                finishConfirmedDeletion(userId, slot, sessionId, null);
            } else {
                retryConfirmedDeletion(userId, slot, sessionId);
            }
        }), DELETION_RETRY_DELAY);
    }

    static void finishConfirmedDeletion(long owner, int slot, String session, Utilities.Callback<Boolean> completion) {
        UserConfig config = UserConfig.getAccountForDisplay(slot);
        if (config.matchesLoginSession(owner, session)
                && !MessagesController.getInstance(slot).logoutDeletedAccountIfCurrent(owner, session)) {
            // The slot still belongs to the deleted session, and its durable logout failed.
            retryConfirmedDeletion(owner, slot, session);
            if (completion != null) completion.run(false);
            return;
        }
        clearDeletedAccountData(owner, completion);
    }

    private static synchronized boolean persistDeletionMarker(long userId, String marker) {
        try {
            SharedPreferences journal = deletionJournal();
            if (commitDeletion(journal, journal.edit().putString(Long.toString(userId), marker))) {
                deletionWriteRetries.remove(userId);
                return true;
            }
        } catch (RuntimeException e) {
            FileLog.e("Wegram account deletion marker could not be saved");
        }
        return false;
    }

    private static synchronized String getDeletionMarker(long userId) {
        String retry = deletionWriteRetries.get(userId);
        return retry != null ? retry : deletionJournal().getString(Long.toString(userId), null);
    }

    private static synchronized boolean finishDeletionMarker(long userId, String marker) {
        try {
            SharedPreferences journal = deletionJournal();
            if (commitDeletion(journal, journal.edit().remove(Long.toString(userId)))) {
                deletionWriteRetries.remove(userId);
                return true;
            }
        } catch (RuntimeException e) {
            FileLog.e("Wegram account deletion marker could not be removed");
        }
        // SharedPreferences can change its in-memory value even if commit failed.
        deletionWriteRetries.put(userId, marker);
        persistDeletionMarker(userId, marker);
        return false;
    }

    static void clearDeletedAccountData(long userId, Utilities.Callback<Boolean> completion) {
        Utilities.globalQueue.postRunnable(() -> runDeletion(userId, completion));
    }

    private static void runDeletion(long userId, Utilities.Callback<Boolean> completion) {
        String marker = getDeletionMarker(userId);
        if (marker == null || !runningDeletions.add(userId)) {
            if (completion != null) AndroidUtilities.runOnUIThread(() -> completion.run(false));
            return;
        }
        persistDeletionMarker(userId, marker);
        boolean massCleared = WegramMassSpam.clearDeletedOwner(userId);
        WegramContactFolders.clearDeletedOwnerAsync(userId,
                foldersCleared -> WegramUnrepliedStore.clearDeletedOwnerAsync(userId,
                        repliesCleared -> WegramNewsFollowing.clearDeletedOwner(userId,
                                newsCleared -> finishDeletionStores(userId, completion, marker,
                                        foldersCleared && repliesCleared && newsCleared && massCleared))));
    }

    private static void finishDeletionStores(long userId, Utilities.Callback<Boolean> completion, String marker, boolean written) {
        try {
            // Resolve the biometric aliases while the owner's preferences still exist.
            written &= org.telegram.ui.bots.BotAccountState.clearDeletedOwner(userId);
            written &= FeedReports.clearDeletedOwner(userId);
            written &= WegramListBackgrounds.clearDeletedOwner(userId);
            SharedPreferences oldRingtones = ApplicationLoader.applicationContext.getSharedPreferences(
                    "ringtones_pref_" + userId, Context.MODE_PRIVATE);
            written &= commitDeletion(oldRingtones, oldRingtones.edit().clear());
            for (String section : new String[]{"notes", "targets", "managed_folder", "forward_errors", "chat_behavior",
                "article_positions", "wallet_topup_info",
                "native_settings", "gallery_users", "gallery_groups", "gallery_channels", "download_presets",
                "native_news", "ai_local", "bot_location", "bot_biometry", "bot_downloads",
                WegramDeletedDialogsCleanup.FAILURE_STORE, WegramPrivateChatProtectionStore.SECTION}) {
                written &= deleteOwnerSettings(section, userId);
            }
            SharedPreferences downloads = settings("download", 0);
            written &= commitDeletion(downloads, downloads.edit().remove("user_" + userId));
            written &= AuthTokensHelper.clearDeletedLogInTokens(userId);
        } catch (RuntimeException e) {
            written = false;
            FileLog.e("Wegram account deletion preferences could not be cleared");
        }
        final boolean otherStoresConfirmed = written;
        QuickReplyStore.clearDeletedOwner(userId, repliesCleared -> Utilities.globalQueue.postRunnable(() -> {
            runningDeletions.remove(userId);
            boolean cleared = otherStoresConfirmed && repliesCleared && finishDeletionMarker(userId, marker);
            if (!cleared) Utilities.globalQueue.postRunnable(() -> runDeletion(userId, null), DELETION_RETRY_DELAY);
            if (completion != null) AndroidUtilities.runOnUIThread(() -> completion.run(cleared));
        }));
    }

    static void resumeConfirmedDeletions() {
        Utilities.globalQueue.postRunnable(() -> {
            for (Map.Entry<String, ?> entry : deletionJournal().getAll().entrySet()) {
                if (!(entry.getValue() instanceof String)) continue;
                String marker = (String) entry.getValue();
                int separator = marker.indexOf(':');
                if (separator < 1 || separator == marker.length() - 1) continue;
                try {
                    long owner = Long.parseLong(entry.getKey());
                    int slot = Integer.parseInt(marker.substring(0, separator));
                    if (owner <= 0 || slot < 0 || slot >= UserConfig.MAX_ACCOUNT_COUNT) continue;
                    String session = marker.substring(separator + 1);
                    AndroidUtilities.runOnUIThread(() -> finishConfirmedDeletion(owner, slot, session, null));
                } catch (NumberFormatException ignored) {
                    // Only records written by recordConfirmedDeletion are actionable.
                }
            }
            LegacyForwardErrors.cleanup(ApplicationLoader.applicationContext);
        });
    }

    public static long owner(int account) {
        return UserConfig.getInstance(account).getClientUserId();
    }
    public static String note(int account, TLRPC.Chat chat) {
        long owner = owner(account);
        if (owner == 0 || !ChatObject.isChannelAndNotMegaGroup(chat) || chat.monoforum) return "";
        return settings("notes", owner).getString(Long.toString(chat.id), "");
    }
    public static String title(int account, TLRPC.Chat chat) {
        String note = note(account, chat);
        if (TextUtils.isEmpty(note)) return chat.title;
        // Reserve part of a single-line title for the public name, including at larger font sizes.
        int length = note.codePointCount(0, note.length());
        String prefix = length <= 10 ? note : note.substring(0, note.offsetByCodePoints(0, 9)) + "…";
        return prefix + " · " + chat.title;
    }

    // Keep a late match visible without cutting a surrogate pair or shortening the query.
    public static String noteSearchPrefix(String note, int match, int matchLength) {
        int count = note.codePointCount(0, note.length());
        if (count <= 10) return note;
        int end = match + matchLength;
        if (end <= note.offsetByCodePoints(0, 9)) return note.substring(0, note.offsetByCodePoints(0, 9)) + "…";
        int available = note.codePointCount(match, note.length());
        int limit = available <= 9 ? note.length() : Math.max(end, note.offsetByCodePoints(match, 8));
        return (match > 0 ? "…" : "") + note.substring(match, limit) + (limit < note.length() ? "…" : "");
    }
}
