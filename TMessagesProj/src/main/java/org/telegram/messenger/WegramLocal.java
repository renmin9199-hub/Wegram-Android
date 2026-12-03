package org.telegram.messenger;

import android.content.Context;
import android.content.SharedPreferences;
import android.text.TextUtils;
import org.telegram.tgnet.TLRPC;

public final class WegramLocal {
    private WegramLocal() {}

    public static SharedPreferences settings(String section, long user) {
        return ApplicationLoader.applicationContext.getSharedPreferences("wegram_" + section + "_" + user, Context.MODE_PRIVATE);
    }
    static void clearDeletedAccountData(long userId) {
        if (userId <= 0) return;
        for (String section : new String[]{"notes", "targets", "managed_folder", "forward_errors", "chat_behavior"}) {
            settings(section, userId).edit().clear().apply();
        }
        QuickReplyStore.clearDeletedOwner(userId);
        settings("download", 0).edit().remove("user_" + userId).apply();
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
}
