package org.telegram.messenger;

import org.telegram.SQLite.SQLiteCursor;
import org.telegram.tgnet.TLRPC;
import java.util.ArrayList;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/** A view of native outgoing records for the latest multi-target forward. No delivery queue. */
public final class ForwardReceipt {
    public static final class Entry {
        public MessageObject message;
        public final long randomId;
        public final long price;
        public boolean confirmed;
        public String rejection;
        Entry(MessageObject message, long price) {
            this.message = message;
            this.randomId = message.messageOwner.random_id;
            this.price = price;
        }
        public boolean sent() { return confirmed || message.getId() > 0; }
        public boolean canRetry() {
            return !sent() && rejection != null && message.getId() < 0 && randomId != 0
                    && message.messageOwner.send_state == MessageObject.MESSAGE_SEND_STATE_SEND_ERROR;
        }
    }

    private static final ForwardReceipt[] latest = new ForwardReceipt[UserConfig.MAX_ACCOUNT_COUNT];
    private static final ThreadLocal<ForwardReceipt> capturing = new ThreadLocal<>();
    private final ForwardingOptions.Snapshot snapshot;
    public final Map<MessagesStorage.TopicKey, List<Entry>> targets = new LinkedHashMap<>();
    public final int expected;
    private final Map<Long, Entry> byRandom = new LinkedHashMap<>();
    private List<Entry> target;
    private long dialog;

    private ForwardReceipt(ForwardingOptions.Snapshot snapshot, int expected) {
        this.snapshot = snapshot;
        this.expected = expected;
        for (MessagesStorage.TopicKey key : snapshot.copyTargets()) targets.put(key, new ArrayList<>());
    }

    public static ForwardReceipt latest(int account) {
        ForwardReceipt r = latest[account];
        return r != null && r.snapshot.isSessionValid() ? r : null;
    }

    public static ForwardReceipt start(ForwardingOptions.Snapshot snapshot, int expected) {
        if (snapshot == null || snapshot.copyTargets().size() < 2) return null;
        ForwardReceipt r = new ForwardReceipt(snapshot, expected);
        latest[snapshot.account] = r;
        return r;
    }
    public void select(MessagesStorage.TopicKey key) {
        target = targets.get(key);
        dialog = key.dialogId;
        capturing.set(this);
    }
    static boolean capturing() { return capturing.get() != null; }
    public static void end() { capturing.remove(); }

    static void capture(MessageObject m, long price) {
        ForwardReceipt r = capturing.get();
        if (r == null || r.target == null || m.currentAccount != r.snapshot.account || m.getDialogId() != r.dialog) return;
        if (m.messageOwner.params == null) m.messageOwner.params = new java.util.HashMap<>();
        m.messageOwner.params.put("wg_owner", Long.toString(WegramLocal.owner(m.currentAccount)));
        m.messageOwner.params.put("wg_paid", Long.toString(price));
        Entry e = new Entry(m, price);
        if (!r.byRandom.containsKey(e.randomId)) {
            r.byRandom.put(e.randomId, e);
            r.target.add(e);
        }
    }
    static void rejected(int account, TLRPC.Message m, TLRPC.TL_error error) {
        // Timeouts, missing acknowledgements and duplicate random IDs require reconciliation.
        if (error == null || error.text == null || error.code < 400 || error.code >= 500
                || error.text.contains("RANDOM_ID_DUPLICATE") || error.text.contains("TIMEOUT")) return;
        if (!owns(account,m) || m.random_id == 0) return;
        WegramLocal.settings("forward_errors",WegramLocal.owner(account)).edit()
            .putString(errorKey(m),error.text).apply();
        ForwardReceipt receipt = latest(account);
        Entry entry = receipt == null ? null : receipt.byRandom.get(m.random_id);
        if (entry != null && entry.message.getDialogId() == MessageObject.getDialogId(m)) entry.rejection = error.text;
    }

    public void retry(Entry entry) {
        if (latest(snapshot.account) != this || !entry.canRetry()) return;
        SendMessagesHelper helper = SendMessagesHelper.getInstance(snapshot.account);
        if (helper.isSendingMessage(entry.message.getId())) return;
        helper.retrySendMessage(entry.message, false, entry.price);
    }

    private static boolean owns(int account, TLRPC.Message message) {
        long uid = WegramLocal.owner(account);
        return uid != 0 && message.params != null && Long.toString(uid).equals(message.params.get("wg_owner"));
    }
    private static String errorKey(TLRPC.Message message) {
        return MessageObject.getDialogId(message) + ":" + message.random_id;
    }
    static boolean allowNativeRetry(int account, MessageObject message) {
        TLRPC.Message nativeMessage = message.messageOwner;
        if (nativeMessage.params == null || !nativeMessage.params.containsKey("wg_owner")) return true;
        if (!owns(account,nativeMessage) || nativeMessage.random_id == 0) return false;
        ForwardReceipt receipt = latest(account);
        Entry entry = receipt == null ? null : receipt.byRandom.get(nativeMessage.random_id);
        if (entry != null && (entry.sent() || entry.message.getDialogId() != message.getDialogId())) return false;
        android.content.SharedPreferences failures = WegramLocal.settings("forward_errors", WegramLocal.owner(account));
        String key = errorKey(nativeMessage);
        if (!failures.contains(key) || nativeMessage.send_state != MessageObject.MESSAGE_SEND_STATE_SEND_ERROR) {
            if (receipt != null && entry != null) receipt.sync(() -> {});
            else Utilities.stageQueue.postRunnable(() -> {
                if (owns(account,nativeMessage)) MessagesController.getInstance(account).getDifference();
            });
            return false;
        }
        if (!failures.edit().remove(key).commit()) return false;
        if (entry != null) {
            entry.rejection = null;
            entry.message = message;
        }
        return true;
    }

    public void sync(Runnable updated) {
        if (latest(snapshot.account) != this) return;
        int account = snapshot.account;
        Utilities.stageQueue.postRunnable(() -> {
            if (snapshot.isSessionValid()) MessagesController.getInstance(account).getDifference();
        });
        MessagesStorage storage = MessagesStorage.getInstance(account);
        List<Entry> records = new ArrayList<>(byRandom.values());
        storage.getStorageQueue().postRunnable(() -> {
            List<Entry> confirmed = new ArrayList<>();
            if (!snapshot.isSessionValid()) return;
            try {
                for (Entry e : records) {
                    SQLiteCursor cursor = storage.getDatabase().queryFinalized(
                        "SELECT mid FROM randoms_v2 WHERE random_id = ? AND uid = ? AND mid > 0 LIMIT 1",
                        e.randomId, e.message.getDialogId());
                    try { if (cursor.next()) confirmed.add(e); } finally { cursor.dispose(); }
                }
            } catch (Exception ex) { FileLog.e(ex); }
            AndroidUtilities.runOnUIThread(() -> {
                if (latest(account) != this) return;
                for (Entry e : confirmed) e.confirmed = true;
                updated.run();
            });
        });
    }
}
