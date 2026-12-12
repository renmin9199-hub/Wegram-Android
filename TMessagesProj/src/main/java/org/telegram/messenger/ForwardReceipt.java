package org.telegram.messenger;

import org.telegram.SQLite.SQLiteCursor;
import org.telegram.tgnet.TLRPC;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.function.IntSupplier;

/** A view of native outgoing records for the latest multi-target forward. No delivery queue. */
public final class ForwardReceipt implements NotificationCenter.NotificationCenterDelegate {
    public record Submission(int sendResult, int capturedCount) {}

    private static final class SubmissionScope {
        final int account;
        final long dialogId;
        final Set<Long> randomIds = new HashSet<>();

        SubmissionScope(int account, long dialogId) {
            this.account = account;
            this.dialogId = dialogId;
        }
    }

    public static final class Entry {
        private MessageObject message;
        private final long dialogId;
        private final int localId;
        private final long randomId;
        private boolean confirmed;
        private String rejection;

        Entry(MessageObject message) {
            this.message = message;
            dialogId = message.getDialogId();
            localId = message.getId();
            randomId = message.messageOwner.random_id;
        }

        public boolean sent() { return confirmed; }

        public String rejection() { return rejection; }

        public boolean canRetry() {
            return !confirmed && rejection != null && message.getId() == localId && localId < 0
                    && message.messageOwner.send_state == MessageObject.MESSAGE_SEND_STATE_SEND_ERROR;
        }
    }

    private static final String CONFIRMED_MESSAGE = "SELECT r.mid FROM randoms_v2 r"
            + " WHERE r.random_id = ? AND r.uid = ? AND r.mid > 0 AND (EXISTS"
            + " (SELECT 1 FROM messages_v2 m WHERE m.mid = r.mid AND m.uid = r.uid AND m.send_state = 0)"
            + " OR EXISTS (SELECT 1 FROM scheduled_messages_v2 m WHERE m.mid = r.mid AND m.uid = r.uid AND m.send_state = 0)) LIMIT 1";
    private static final ForwardReceipt[] latest = new ForwardReceipt[UserConfig.MAX_ACCOUNT_COUNT];
    private static final ThreadLocal<ForwardReceipt> capturing = new ThreadLocal<>();
    private static final ThreadLocal<SubmissionScope> submitting = new ThreadLocal<>();
    private final ForwardingOptions.Snapshot snapshot;
    public final Map<MessagesStorage.TopicKey, List<Entry>> targets = new LinkedHashMap<>();
    public final int expected;
    private final Map<Long, Entry> byRandom = new LinkedHashMap<>();
    private final Map<Integer, Entry> byLocalId = new HashMap<>();
    private final Set<MessagesStorage.TopicKey> locallyRejected = new HashSet<>();
    private List<Entry> target;
    private long dialog;
    private Runnable listener;
    private boolean notificationQueued;
    private boolean checkingStorage;

    private ForwardReceipt(ForwardingOptions.Snapshot snapshot, int expected) {
        this.snapshot = snapshot;
        this.expected = expected;
        for (MessagesStorage.TopicKey key : snapshot.copyTargets()) targets.put(key, new ArrayList<>());
    }

    public static ForwardReceipt latest(int account) {
        ForwardReceipt receipt = latest[account];
        return receipt != null && receipt.snapshot.isSessionValid() ? receipt : null;
    }

    public static ForwardReceipt start(ForwardingOptions.Snapshot snapshot, int expected) {
        if (snapshot == null || !snapshot.isSessionValid() || snapshot.copyTargets().size() < 2) return null;
        ForwardReceipt previous = latest[snapshot.account];
        if (previous != null) previous.stopObserving();
        ForwardReceipt receipt = new ForwardReceipt(snapshot, expected);
        latest[snapshot.account] = receipt;
        NotificationCenter notifications = NotificationCenter.getInstance(snapshot.account);
        notifications.addObserver(receipt, NotificationCenter.messageReceivedByServer2);
        notifications.addObserver(receipt, NotificationCenter.appDidLogout);
        return receipt;
    }

    private void stopObserving() {
        NotificationCenter notifications = NotificationCenter.getInstance(snapshot.account);
        notifications.removeObserver(this, NotificationCenter.messageReceivedByServer2);
        notifications.removeObserver(this, NotificationCenter.appDidLogout);
        listener = null;
    }

    public void select(MessagesStorage.TopicKey key) {
        target = targets.get(key);
        dialog = key.dialogId;
        capturing.set(this);
    }

    static boolean capturing() { return capturing.get() != null; }

    public static void end() {
        ForwardReceipt receipt = capturing.get();
        if (receipt != null) receipt.target = null;
        capturing.remove();
    }

    /** Counts native outgoing rows created synchronously by this specific forwarding call. */
    public static Submission submitBody(int account, long dialogId, IntSupplier nativeSend) {
        SubmissionScope previous = submitting.get();
        SubmissionScope scope = new SubmissionScope(account, dialogId);
        submitting.set(scope);
        try {
            int sendResult = nativeSend.getAsInt();
            return new Submission(sendResult, scope.randomIds.size());
        } finally {
            if (previous == null) submitting.remove();
            else submitting.set(previous);
        }
    }

    static boolean isSubmittingBody(int account, long dialogId) {
        SubmissionScope scope = submitting.get();
        return scope != null && scope.account == account && scope.dialogId == dialogId;
    }

    public void recordLocalRejection(MessagesStorage.TopicKey key, int sendResult) {
        if (sendResult != 0 && latest(snapshot.account) == this && targets.containsKey(key) && locallyRejected.add(key)) {
            notifyChanged();
        }
    }

    public int localRejectionCount(MessagesStorage.TopicKey key) {
        List<Entry> entries = targets.get(key);
        return entries != null && locallyRejected.contains(key) ? Math.max(0, expected - entries.size()) : 0;
    }

    static void capture(MessageObject message, long price) {
        SubmissionScope submission = submitting.get();
        if (submission != null && submission.account == message.currentAccount && submission.dialogId == message.getDialogId()
                && message.messageOwner.random_id != 0) {
            submission.randomIds.add(message.messageOwner.random_id);
        }
        ForwardReceipt receipt = capturing.get();
        if (receipt == null || receipt.target == null || latest(message.currentAccount) != receipt
                || message.getDialogId() != receipt.dialog || message.messageOwner.random_id == 0) return;
        if (message.messageOwner.params == null) message.messageOwner.params = new HashMap<>();
        message.messageOwner.params.put("wg_paid", Long.toString(price));
        Entry entry = new Entry(message);
        if (!receipt.byRandom.containsKey(entry.randomId)) {
            receipt.byRandom.put(entry.randomId, entry);
            receipt.byLocalId.put(entry.localId, entry);
            receipt.target.add(entry);
        }
    }

    private Entry find(TLRPC.Message message) {
        Entry entry = byRandom.get(message.random_id);
        return entry != null && entry.dialogId == MessageObject.getDialogId(message) ? entry : null;
    }

    static void rejected(int account, TLRPC.Message message, TLRPC.TL_error error) {
        ForwardReceipt receipt = latest(account);
        Entry entry = receipt == null ? null : receipt.find(message);
        if (entry == null || entry.confirmed) return;
        // A timeout, missing acknowledgement or duplicate random ID doesn't prove rejection.
        entry.rejection = error != null && error.text != null && error.code >= 400 && error.code < 500
                && !error.text.contains("RANDOM_ID_DUPLICATE") && !error.text.contains("TIMEOUT") ? error.text : null;
        receipt.notifyChanged();
    }

    static void retryStarted(int account, MessageObject message) {
        ForwardReceipt receipt = latest(account);
        Entry entry = receipt == null ? null : receipt.find(message.messageOwner);
        if (entry == null || entry.confirmed) return;
        entry.message = message;
        entry.rejection = null;
        receipt.notifyChanged();
    }

    // Native forwarding can move a scheduled message to normal history without emitting the
    // usual messageReceivedByServer2 event. This hook receives the matched server response.
    static void confirmedByServer(int account, TLRPC.Message message, int serverId) {
        ForwardReceipt receipt = latest(account);
        Entry entry = receipt == null ? null : receipt.find(message);
        if (entry != null && serverId > 0) receipt.confirm(entry);
    }

    @Override
    public void didReceivedNotification(int id, int account, Object... args) {
        if (account != snapshot.account || latest[account] != this) return;
        if (id == NotificationCenter.appDidLogout || !snapshot.isSessionValid()) {
            latest[account] = null;
            stopObserving();
        } else if (id == NotificationCenter.messageReceivedByServer2 && args.length >= 4
                && args[0] instanceof Number && args[1] instanceof Number && args[3] instanceof Number) {
            Entry entry = byLocalId.get(((Number) args[0]).intValue());
            int serverId = ((Number) args[1]).intValue();
            long dialogId = ((Number) args[3]).longValue();
            if (entry != null && entry.dialogId == dialogId && (serverId > 0
                    || serverId == entry.localId && DialogObject.isEncryptedDialog(dialogId)
                    && args[2] instanceof TLRPC.Message && find((TLRPC.Message) args[2]) == entry)) {
                confirm(entry);
            }
        }
    }

    private void confirm(Entry entry) {
        if (!entry.confirmed) {
            entry.confirmed = true;
            entry.rejection = null;
            notifyChanged();
        }
    }

    public void retry(Entry entry, long payStars) {
        if (latest(snapshot.account) != this || byRandom.get(entry.randomId) != entry || !entry.canRetry()) return;
        SendMessagesHelper helper = SendMessagesHelper.getInstance(snapshot.account);
        if (!helper.isSendingMessage(entry.localId)) helper.retrySendMessage(entry.message, false, payStars);
    }

    public void setListener(Runnable listener) { this.listener = listener; }

    public void removeListener(Runnable listener) {
        if (this.listener == listener) this.listener = null;
    }

    private void notifyChanged() {
        if (listener == null || notificationQueued) return;
        notificationQueued = true;
        AndroidUtilities.runOnUIThread(() -> {
            notificationQueued = false;
            if (listener != null && latest(snapshot.account) == this) listener.run();
        }, 16);
    }

    public void sync() {
        int account = snapshot.account;
        if (latest(account) != this) return;
        // Native difference handling emits the server acknowledgement after reconciling IDs.
        // The separate local snapshot can only promote messages already confirmed in storage.
        Utilities.stageQueue.postRunnable(() -> {
            if (snapshot.isSessionValid()) MessagesController.getInstance(account).getDifference();
        });
        if (checkingStorage) return;
        List<Entry> pending = new ArrayList<>();
        for (Entry entry : byRandom.values()) if (!entry.confirmed) pending.add(entry);
        if (pending.isEmpty()) return;
        checkingStorage = true;
        MessagesStorage storage = MessagesStorage.getInstance(account);
        storage.getStorageQueue().postRunnable(() -> {
            if (!snapshot.isSessionValid()) return;
            List<Entry> confirmed = new ArrayList<>();
            try {
                for (Entry entry : pending) {
                    SQLiteCursor cursor = storage.getDatabase().queryFinalized(CONFIRMED_MESSAGE, entry.randomId, entry.dialogId);
                    try {
                        if (cursor.next()) confirmed.add(entry);
                    } finally {
                        cursor.dispose();
                    }
                }
            } catch (Exception error) {
                FileLog.e(error);
            }
            AndroidUtilities.runOnUIThread(() -> {
                checkingStorage = false;
                if (latest(account) != this) return;
                for (Entry entry : confirmed) confirm(entry);
            });
        });
    }
}
