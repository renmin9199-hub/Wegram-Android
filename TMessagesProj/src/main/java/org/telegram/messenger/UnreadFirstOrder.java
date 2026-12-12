/*
 * Wegram project contribution: the display priority for unread-first ordering.
 * See COPYRIGHT.md in the repository root for provenance and rights-holder status.
 */

package org.telegram.messenger;

import androidx.annotation.UiThread;

import org.telegram.tgnet.TLRPC;

import java.util.List;

/** Provides the priority of an existing dialog for a local, stable list projection. */
public final class UnreadFirstOrder {
    public static final int MENTION = 0;
    public static final int UNREAD = 1;
    public static final int OTHER = 2;

    private UnreadFirstOrder() {
    }

    @UiThread
    public static int tier(int account, TLRPC.Dialog dialog) {
        if (dialog == null || dialog.id == 0 || dialog instanceof TLRPC.TL_dialogFolder
                || dialog instanceof TLRPC.TL_dialogCommunity) {
            return OTHER;
        }

        MessagesController messages = MessagesController.getInstance(account);
        TLRPC.Chat chat = DialogObject.isChatDialog(dialog.id) ? messages.getChat(-dialog.id) : null;
        boolean monoForum = ChatObject.isMonoForum(chat);
        boolean hasUnread = dialog.unread_count > 0;
        boolean hasMention = dialog.unread_mentions_count > 0;
        boolean hasUnmutedTopic = false;
        if (chat != null && (chat.forum || monoForum && ChatObject.canManageMonoForum(account, chat))) {
            TopicsController topics = messages.getTopicsController();
            int[] counts = topics.getForumUnreadCount(chat.id);
            hasUnread = counts[0] > 0;
            hasUnmutedTopic = counts[3] > 0;
            if (!monoForum) {
                // Keep pending dialog mentions until the native topic counters arrive.
                List<TLRPC.TL_forumTopic> loadedTopics = topics.getTopics(chat.id);
                if ((loadedTopics != null && !loadedTopics.isEmpty()) || topics.endIsReached(chat.id)) {
                    hasMention = counts[1] > 0;
                }
            }
        }

        if (hasMention && !monoForum) {
            return MENTION;
        }
        if (!hasUnread && !dialog.unread_mark) {
            return OTHER;
        }
        // Match DialogCell's badge color: forums use topic mute; other rows,
        // including direct-message channels, use their dialog mute.
        boolean counterMuted = chat != null && chat.forum
                ? !hasUnmutedTopic : messages.isDialogMuted(dialog.id, 0);
        return counterMuted ? OTHER : UNREAD;
    }
}
