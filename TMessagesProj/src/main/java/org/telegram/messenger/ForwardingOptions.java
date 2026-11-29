package org.telegram.messenger;

import org.telegram.tgnet.TLRPC;

import java.util.ArrayList;
import java.util.List;

/** Options belong to one native forwarding picker, never to an account preference. */
public final class ForwardingOptions {
    private boolean hideSource;
    private boolean sent;

    public boolean isHideSource() { return hideSource; }
    public void setHideSource(boolean value) { hideSource = value; }
    public void toggleHideSource() { hideSource = !hideSource; }

    public Snapshot snapshot(int account, List<MessageObject> messages,
            List<MessagesStorage.TopicKey> targets, CharSequence comment) {
        UserConfig config = UserConfig.getInstance(account);
        return new Snapshot(this, account, config.getClientUserId(),
                config.getNotificationSessionId(), hideSource, messages, targets, comment);
    }

    /** 1: native forwarding forbidden; 2: hiding cannot be fulfilled without a fallback. */
    public static int getRestriction(int account, List<MessageObject> messages, boolean hideSource) {
        for (MessageObject message : messages) {
            if (message == null || message.currentAccount != account || message.messageOwner == null
                    || !message.canForwardMessage()
                    || MessagesController.getInstance(account).isPeerNoForwards(message.getDialogId())) {
                return 1;
            }
            if (hideSource && (message.getId() <= 0 || message.needDrawBluredPreview()
                    || message.messageOwner.media instanceof TLRPC.TL_messageMediaWidget)) {
                return 2;
            }
        }
        return 0;
    }

    public static final class Snapshot {
        private final ForwardingOptions operation;
        public final int account;
        private final long userId;
        private final String sessionId;
        public final boolean hideSource;
        public final String comment;
        private final ArrayList<MessageObject> messages;
        private final ArrayList<MessagesStorage.TopicKey> targets;

        private Snapshot(ForwardingOptions operation, int account, long userId, String sessionId,
                boolean hideSource, List<MessageObject> messages,
                List<MessagesStorage.TopicKey> targets, CharSequence comment) {
            this.operation = operation;
            this.account = account;
            this.userId = userId;
            this.sessionId = sessionId;
            this.hideSource = hideSource;
            this.messages = new ArrayList<>(messages);
            this.targets = copyTargets(targets);
            this.comment = comment == null ? null : comment.toString();
        }

        /** Keep the pre-date-picker source/account/options while fixing its destinations. */
        public Snapshot withTargets(List<MessagesStorage.TopicKey> targets, CharSequence comment) {
            return new Snapshot(operation, account, userId, sessionId, hideSource, messages, targets, comment);
        }

        public ArrayList<MessageObject> copyMessages() { return new ArrayList<>(messages); }
        public ArrayList<MessagesStorage.TopicKey> copyTargets() { return copyTargets(targets); }
        private static ArrayList<MessagesStorage.TopicKey> copyTargets(List<MessagesStorage.TopicKey> source) {
            ArrayList<MessagesStorage.TopicKey> result = new ArrayList<>();
            for (MessagesStorage.TopicKey target : source) {
                result.add(MessagesStorage.TopicKey.of(target.dialogId, target.topicId));
            }
            return result;
        }

        public boolean isSessionValid() {
            UserConfig config = UserConfig.getInstance(account);
            return userId != 0 && config.isClientActivated() && config.getClientUserId() == userId
                    && sessionId.equals(config.getNotificationSessionId());
        }

        /** Only actual submission consumes the operation; cancelling a dialog does not. */
        public boolean beginSend() {
            synchronized (operation) {
                if (operation.sent || !isSessionValid()) return false;
                operation.sent = true;
                return true;
            }
        }
    }
}
