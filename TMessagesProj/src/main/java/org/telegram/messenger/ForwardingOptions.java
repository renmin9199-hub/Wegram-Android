package org.telegram.messenger;

import android.text.SpannableStringBuilder;

import org.telegram.tgnet.TLObject;
import org.telegram.tgnet.TLRPC;

import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.function.IntSupplier;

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
        final long userId = config.getClientUserId();
        final String sessionId = config.getNotificationSessionId();
        String text = null;
        ArrayList<TLRPC.MessageEntity> entities = null;
        if (comment != null && comment.length() > 0) {
            // The native parser can edit the text while extracting entities. Give it a copy
            // and keep the normalized text and independent entities from the same parse.
            CharSequence[] parsed = {new SpannableStringBuilder(comment)};
            ArrayList<TLRPC.MessageEntity> extracted = MediaDataController.getInstance(account).getEntities(parsed, true);
            if (parsed[0].length() > 0) {
                text = parsed[0].toString();
                entities = copyEntities(extracted);
            }
        }
        return new Snapshot(this, account, userId, sessionId, hideSource, messages, targets, text, entities);
    }

    private static ArrayList<TLRPC.MessageEntity> copyEntities(List<TLRPC.MessageEntity> entities) {
        if (entities == null || entities.isEmpty()) return null;
        ArrayList<TLRPC.MessageEntity> copies = new ArrayList<>(entities.size());
        for (TLRPC.MessageEntity entity : entities) {
            TLRPC.MessageEntity copy = TLObject.deepCopy(entity, TLRPC.MessageEntity::TLdeserialize);
            if (copy == null) continue;
            if (copy instanceof TLRPC.TL_messageEntityCustomEmoji && entity instanceof TLRPC.TL_messageEntityCustomEmoji) {
                // The loaded document speeds up local rendering but is not on the entity wire.
                ((TLRPC.TL_messageEntityCustomEmoji) copy).document = TLObject.deepCopy(
                        ((TLRPC.TL_messageEntityCustomEmoji) entity).document, TLRPC.Document::TLdeserialize);
            }
            copies.add(copy);
        }
        return copies.isEmpty() ? null : copies;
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

    public record TopicDestination(TLRPC.Message startMessage, long monoForumPeer) {
        public MessageObject reply(int account) {
            if (startMessage == null) return null;
            MessageObject result = new MessageObject(account, startMessage, false, false);
            result.isTopicMainMessage = true;
            return result;
        }
    }

    private static final TopicDestination NO_TOPIC = new TopicDestination(null, 0);

    /** Resolve the current native topic, not the object remembered by a picker. */
    public static ArrayList<TopicDestination> resolveTopics(int account, List<MessagesStorage.TopicKey> targets) {
        MessagesController controller = MessagesController.getInstance(account);
        ArrayList<TopicDestination> result = new ArrayList<>(targets.size());
        for (MessagesStorage.TopicKey target : targets) {
            if (target.topicId == 0) {
                result.add(NO_TOPIC);
                continue;
            }
            TLRPC.TL_forumTopic topic = controller.getTopicsController().findTopic(-target.dialogId, target.topicId);
            if (topic == null) return null;
            if (controller.isMonoForum(target.dialogId)) {
                long peer = DialogObject.getPeerDialogId(topic.from_id);
                if (peer == 0) return null;
                result.add(new TopicDestination(null, peer));
            } else {
                if (topic.topicStartMessage == null || topic.topicStartMessage instanceof TLRPC.TL_messageEmpty) return null;
                result.add(new TopicDestination(topic.topicStartMessage, 0));
            }
        }
        return result;
    }

    public record TargetResult(boolean submitted, boolean complete) {}

    public static TargetResult submitTarget(int account, MessagesStorage.TopicKey target, int expectedBody,
                                            ForwardReceipt receipt, IntSupplier nativeSend, Runnable comment) {
        if (receipt != null) receipt.select(target);
        ForwardReceipt.Submission result = ForwardReceipt.submitBody(account, target.dialogId, nativeSend);
        // The native secret-chat copy can enqueue media asynchronously.
        boolean deferredCopy = DialogObject.isEncryptedDialog(target.dialogId) && result.sendResult() == 0;
        boolean submitted = result.capturedCount() > 0 || deferredCopy;
        boolean complete = result.sendResult() == 0 && submitted && (deferredCopy || result.capturedCount() >= expectedBody);
        if (result.sendResult() != 0 && receipt != null) receipt.recordLocalRejection(target, result.sendResult());
        if (complete && comment != null) comment.run();
        return new TargetResult(submitted, complete);
    }

    public static final class Snapshot {
        private final ForwardingOptions operation;
        public final int account;
        private final long userId;
        private final String sessionId;
        public final boolean hideSource;
        public final String comment;
        private final ArrayList<TLRPC.MessageEntity> commentEntities;
        private final ArrayList<MessageObject> messages;
        private final ArrayList<MessagesStorage.TopicKey> targets;

        private Snapshot(ForwardingOptions operation, int account, long userId, String sessionId,
                boolean hideSource, List<MessageObject> messages,
                List<MessagesStorage.TopicKey> targets, String comment, ArrayList<TLRPC.MessageEntity> commentEntities) {
            this.operation = operation;
            this.account = account;
            this.userId = userId;
            this.sessionId = sessionId;
            this.hideSource = hideSource;
            this.messages = new ArrayList<>(messages);
            this.targets = copyTargets(targets);
            this.comment = comment;
            this.commentEntities = commentEntities;
        }

        /** Keep the frozen operation and rich comment when unavailable destinations are removed. */
        public Snapshot withTargets(List<MessagesStorage.TopicKey> targets) {
            return new Snapshot(operation, account, userId, sessionId, hideSource, messages, targets, comment, commentEntities);
        }

        public ArrayList<TLRPC.MessageEntity> copyCommentEntities() { return copyEntities(commentEntities); }
        public ArrayList<MessageObject> copyMessages() { return new ArrayList<>(messages); }
        public ArrayList<MessagesStorage.TopicKey> copyTargets() { return copyTargets(targets); }
        private static ArrayList<MessagesStorage.TopicKey> copyTargets(List<MessagesStorage.TopicKey> source) {
            ArrayList<MessagesStorage.TopicKey> result = new ArrayList<>(source.size());
            HashSet<MessagesStorage.TopicKey> seen = new HashSet<>();
            for (MessagesStorage.TopicKey target : source) {
                if (seen.add(target)) {
                    result.add(MessagesStorage.TopicKey.of(target.dialogId, target.topicId));
                }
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

        /** A locally refused batch has nothing to duplicate if the user corrects it and tries again. */
        public void allowRetryIfNotSubmitted() {
            synchronized (operation) {
                if (isSessionValid()) operation.sent = false;
            }
        }
    }
}
