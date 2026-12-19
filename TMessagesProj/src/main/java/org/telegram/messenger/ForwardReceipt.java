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
import java.util.StringTokenizer;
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
            this(message.getDialogId(), message.getId(), message.messageOwner.random_id);
            this.message = message;
        }

        private Entry(long dialogId, int localId, long randomId) {
            this.dialogId = dialogId;
            this.localId = localId;
            this.randomId = randomId;
        }

        public boolean sent() { return confirmed; }

        public String rejection() { return rejection; }

        public boolean canRetry() {
            return !confirmed && rejection != null && message != null && message.getId() == localId && localId < 0
                    && message.messageOwner.send_state == MessageObject.MESSAGE_SEND_STATE_SEND_ERROR
                    && canResolveChat(dialogId) && canResolveSource();
        }

        private boolean canResolveSource() {
            Map<String, String> params = message.messageOwner.params;
            if (params == null || !params.containsKey("fwd_id")) return true;
            long source = Utilities.parseLong(params.get("fwd_peer"));
            return source != 0 && canResolveChat(source);
        }

        // A cold channel must never fall back to the non-channel ID namespace.
        private boolean canResolveChat(long id) {
            if (id >= 0) return true;
            TLRPC.Chat chat = MessagesController.getInstance(message.currentAccount).getChat(-id);
            return chat != null && (!ChatObject.isChannel(chat) || chat.access_hash != 0);
        }
    }

    private static final String CONFIRMED_MESSAGE = "SELECT r.mid FROM randoms_v2 r"
            + " WHERE r.random_id = ? AND r.uid = ? AND r.mid > 0 AND (EXISTS"
            + " (SELECT 1 FROM messages_v2 m WHERE m.mid = r.mid AND m.uid = r.uid AND m.send_state = 0)"
            + " OR EXISTS (SELECT 1 FROM scheduled_messages_v2 m WHERE m.mid = r.mid AND m.uid = r.uid AND m.send_state = 0)) LIMIT 1";
    private static final ForwardReceipt[] latest = new ForwardReceipt[UserConfig.MAX_ACCOUNT_COUNT];
    private static final ThreadLocal<ForwardReceipt> capturing = new ThreadLocal<>();
    private static final ThreadLocal<SubmissionScope> submitting = new ThreadLocal<>();
    private static final String STORE_KEY = "wegram_forward_receipt_v1";
    private final int account;
    private final long owner, generation;
    private final String session;
    private boolean saveQueued;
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

    private ForwardReceipt(int account, int expected) {
        this.account = account;
        this.expected = expected;
        UserConfig config = UserConfig.getInstance(account);
        owner = config.getClientUserId();
        generation = config.getLocalDataSession(owner);
        session = config.getNotificationSessionId();
    }

    private boolean valid() {
        return owner != 0 && generation != 0 && UserConfig.getInstance(account).getLocalDataSession(owner) == generation;
    }

    public static ForwardReceipt latest(int account) {
        ForwardReceipt receipt = latest[account];
        if (receipt != null) {
            if (receipt.valid()) return receipt;
            receipt.stopObserving();
            latest[account] = null;
        }
        UserConfig config = UserConfig.getInstance(account);
        if (!config.isClientActivated()) return null;
        String data = config.getPreferences().getString(STORE_KEY, null);
        if (data == null) return null;
        ForwardReceipt restored = restore(account, data);
        if (restored != null && restored.valid()) return restored.observe();
        return null;
    }

    public static ForwardReceipt start(ForwardingOptions.Snapshot snapshot, int expected) {
        if (snapshot == null || !snapshot.isSessionValid() || expected <= 0) return null;
        List<MessagesStorage.TopicKey> keys = snapshot.copyTargets();
        if (keys.size() < 2) return null;
        ForwardReceipt receipt = new ForwardReceipt(snapshot.account, expected);
        if (!snapshot.isSessionValid() || !receipt.valid()) return null;
        ForwardReceipt previous = latest[snapshot.account];
        if (previous != null) previous.stopObserving();
        for (MessagesStorage.TopicKey key : keys) receipt.targets.put(key, new ArrayList<>());
        return receipt.observe();
    }

    private ForwardReceipt observe() {
        latest[account] = this;
        NotificationCenter notifications = NotificationCenter.getInstance(account);
        notifications.addObserver(this, NotificationCenter.messageReceivedByServer2);
        notifications.addObserver(this, NotificationCenter.appDidLogout);
        return this;
    }

    // Login preferences already live in memory and are cleared on logout. Store only the
    // most recent batch's identifiers and outcomes, never the source, caption or payment data.
    private void save() {
        if (latest[account] != this || !valid()) return;
        StringBuilder data = new StringBuilder().append(owner).append(' ').append(session)
                .append(' ').append(expected).append(' ').append(targets.size());
        for (Map.Entry<MessagesStorage.TopicKey, List<Entry>> row : targets.entrySet()) {
            MessagesStorage.TopicKey key = row.getKey();
            data.append(' ').append(key.dialogId).append(' ').append(key.topicId)
                    .append(' ').append(locallyRejected.contains(key) ? 1 : 0).append(' ').append(row.getValue().size());
            for (Entry e : row.getValue()) {
                data.append(' ').append(e.localId).append(' ').append(e.randomId)
                        .append(' ').append(e.confirmed ? 1 : e.rejection != null ? 2 : 0);
            }
        }
        UserConfig config = UserConfig.getInstance(account);
        config.runForLocalDataSession(owner, generation, () -> {
            config.getPreferences().edit().putString(STORE_KEY, data.toString()).apply();
            return true;
        });
    }

    private static ForwardReceipt restore(int account, String data) {
        try {
            StringTokenizer tokens = new StringTokenizer(data);
            long owner = Long.parseLong(tokens.nextToken());
            String login = tokens.nextToken();
            int expected = Integer.parseInt(tokens.nextToken());
            int count = Integer.parseInt(tokens.nextToken());
            if (expected <= 0 || count < 2 || !UserConfig.getInstance(account).matchesLoginSession(owner, login)) return null;
            ForwardReceipt receipt = new ForwardReceipt(account, expected);
            if (receipt.owner != owner || !login.equals(receipt.session)) return null;
            for (int i = 0; i < count; i++) {
                long dialog = Long.parseLong(tokens.nextToken());
                MessagesStorage.TopicKey key = MessagesStorage.TopicKey.of(dialog, Long.parseLong(tokens.nextToken()));
                int local = Integer.parseInt(tokens.nextToken());
                int size = Integer.parseInt(tokens.nextToken());
                if (dialog == 0 || local < 0 || local > 1 || size < 0 || receipt.targets.containsKey(key)) return null;
                if (local == 1) receipt.locallyRejected.add(key);
                List<Entry> entries = new ArrayList<>();
                receipt.targets.put(key, entries);
                for (int n = 0; n < size; n++) {
                    Entry e = new Entry(dialog, Integer.parseInt(tokens.nextToken()), Long.parseLong(tokens.nextToken()));
                    int state = Integer.parseInt(tokens.nextToken());
                    if (e.localId >= 0 || e.randomId == 0 || state < 0 || state > 2
                            || receipt.byRandom.put(e.randomId, e) != null || receipt.byLocalId.put(e.localId, e) != null) return null;
                    e.confirmed = state == 1;
                    if (state == 2) e.rejection = "REJECTED";
                    entries.add(e);
                }
            }
            return tokens.hasMoreTokens() ? null : receipt;
        } catch (NumberFormatException | java.util.NoSuchElementException invalid) {
            return null;
        }
    }

    private void stopObserving() {
        NotificationCenter notifications = NotificationCenter.getInstance(account);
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
        capturing.remove();
        if (receipt != null) {
            receipt.target = null;
            receipt.save();
        }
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
        if (sendResult != 0 && latest(account) == this && targets.containsKey(key) && locallyRejected.add(key)) {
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
        if (account != this.account || latest[account] != this) return;
        if (id == NotificationCenter.appDidLogout || !valid()) {
            latest[account] = null;
            stopObserving();
        } else if (id == NotificationCenter.messageReceivedByServer2 && args.length >= 4
                && args[0] instanceof Number && args[1] instanceof Number && args[3] instanceof Number) {
            Entry entry = byLocalId.get(((Number) args[0]).intValue());
            int serverId = ((Number) args[1]).intValue();
            long dialogId = ((Number) args[3]).longValue();
            if (entry != null && args[2] instanceof TLRPC.Message row
                    && row.random_id != 0 && row.random_id != entry.randomId) return;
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
        if (latest(account) != this || byRandom.get(entry.randomId) != entry || !entry.canRetry()) return;
        SendMessagesHelper helper = SendMessagesHelper.getInstance(account);
        if (!helper.isSendingMessage(entry.localId)) helper.retrySendMessage(entry.message, false, payStars);
    }

    public void setListener(Runnable listener) { this.listener = listener; }

    public void removeListener(Runnable listener) {
        if (this.listener == listener) this.listener = null;
    }

    private void notifyChanged() {
        if (!saveQueued && capturing.get() != this) {
            // Save small batches immediately. Coalesce large fan-outs in one UI turn.
            if (byRandom.size() <= 8) {
                save();
            } else {
                saveQueued = true;
                AndroidUtilities.runOnUIThread(() -> {
                    saveQueued = false;
                    save();
                });
            }
        }
        if (listener == null || notificationQueued) return;
        notificationQueued = true;
        AndroidUtilities.runOnUIThread(() -> {
            notificationQueued = false;
            if (listener != null && latest(account) == this) listener.run();
        }, 16);
    }

    public void sync() {
        if (latest(account) != this) return;
        // Native difference handling emits the server acknowledgement after reconciling IDs.
        // The separate local snapshot can only promote messages already confirmed in storage.
        Utilities.stageQueue.postRunnable(() -> {
            if (valid()) MessagesController.getInstance(account).getDifference();
        });
        if (checkingStorage) return;
        List<Entry> pending = new ArrayList<>();
        Set<Entry> reload = new HashSet<>();
        for (Entry entry : byRandom.values()) {
            if (entry.confirmed) continue;
            pending.add(entry);
            if (entry.message == null && entry.rejection != null && !DialogObject.isEncryptedDialog(entry.dialogId)) {
                reload.add(entry);
            }
        }
        if (pending.isEmpty()) return;
        checkingStorage = true;
        MessagesStorage storage = MessagesStorage.getInstance(account);
        storage.getStorageQueue().postRunnable(() -> {
            if (!valid()) return;
            List<Entry> confirmed = new ArrayList<>();
            Map<Entry, TLRPC.Message> failed = new HashMap<>();
            try {
                for (Entry entry : pending) {
                    SQLiteCursor cursor = storage.getDatabase().queryFinalized(CONFIRMED_MESSAGE, entry.randomId, entry.dialogId);
                    try {
                        if (cursor.next()) confirmed.add(entry);
                        else if (reload.contains(entry)) {
                            TLRPC.Message row = storage.failedForwardInternal(entry.dialogId, entry.localId, entry.randomId);
                            if (row != null) failed.put(entry, row);
                        }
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
                for (Map.Entry<Entry, TLRPC.Message> result : failed.entrySet()) {
                    Entry entry = result.getKey();
                    if (entry.message == null && !entry.confirmed && entry.rejection != null) {
                        entry.message = new MessageObject(account, result.getValue(), false, false);
                    }
                }
                if (!failed.isEmpty() && listener != null) listener.run();
            });
        });
    }
}
