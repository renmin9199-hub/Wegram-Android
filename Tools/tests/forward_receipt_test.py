#!/usr/bin/env python3
"""Exercise receipt reconciliation and the native retry bridge using host substitutes."""

import argparse
from pathlib import Path
import re
import sqlite3
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parents[2]
MESSENGER = ROOT / 'TMessagesProj/src/main/java/org/telegram/messenger'
PACKAGE = Path('org/telegram/messenger')


def block(source, start):
    first = source.index(start)
    end = source.index('{', first)
    depth = 1
    while depth:
        end += 1
        depth += (source[end] == '{') - (source[end] == '}')
    return source[first:end + 1]


def check_sql(receipt):
    definition = receipt.split('String CONFIRMED_MESSAGE = ', 1)[1].split(';', 1)[0]
    sql = ''.join(re.findall(r'"([^"\n]*)"', definition))
    with sqlite3.connect(':memory:') as db:
        db.execute('CREATE TABLE randoms_v2 (random_id INT, mid INT, uid INT)')
        db.execute('CREATE TABLE messages_v2 (mid INT, uid INT, send_state INT)')
        db.execute('CREATE TABLE scheduled_messages_v2 (mid INT, uid INT, send_state INT)')
        db.executemany('INSERT INTO randoms_v2 VALUES (?, ?, ?)', [(1, -1, 7), (2, 8, 7), (3, 9, 8), (4, 2, 7)])
        db.executemany('INSERT INTO messages_v2 VALUES (?, ?, ?)', [(-1, 7, 0), (9, 7, 0), (8, 7, 2)])
        assert all(db.execute(sql, (random_id, 7)).fetchone() is None for random_id in (1, 2, 3, 4))
        db.execute('INSERT INTO scheduled_messages_v2 VALUES (2, 7, 0)')
        db.execute('UPDATE messages_v2 SET send_state = 0 WHERE mid = 8')
        assert db.execute(sql, (2, 7)).fetchone() == (8,)
        assert db.execute(sql, (4, 7)).fetchone() == (2,)
        storage = (MESSENGER / 'MessagesStorage.java').read_text(encoding='utf-8')
        definition = block(storage, 'TLRPC.Message failedForwardInternal(').split('dialogId, localId, randomId);')[0]
        retry = ''.join(re.findall(r'"([^"]*)"', definition))
        db.execute('ALTER TABLE messages_v2 ADD COLUMN out INT DEFAULT 1')
        db.execute('UPDATE messages_v2 SET send_state=2 WHERE mid=-1')
        assert db.execute(retry, (7, -1, 1)).fetchone() == (1,)
        assert db.execute(retry, (8, -1, 1)).fetchone() is None
        assert db.execute(retry, (7, -1, 9)).fetchone() is None
        db.execute('INSERT INTO randoms_v2 VALUES(9,-1,7)')
        assert db.execute(retry, (7, -1, 1)).fetchone() is None


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--jdk', required=True, type=Path)
    jdk = parser.parse_args().jdk
    receipt = (MESSENGER / 'ForwardReceipt.java').read_text(encoding='utf-8')
    send = (MESSENGER / 'SendMessagesHelper.java').read_text(encoding='utf-8')
    native_retry = block(send, 'public boolean retrySendMessage(')
    tail = native_retry[native_retry.index('        if (unsent) {\n            unsentMessages.put'):]
    assert 'ForwardReceipt.' not in native_retry[:native_retry.index(tail)]
    assert 'reqSend.random_id.add(newMsg.random_id);' in send
    unsent = block(send, 'protected void processUnsentMessages(')
    assert unsent.count('retrySendMessage(messageObject, true, 0);') == 2
    check_sql(receipt)
    suffix = '.exe' if (jdk / 'bin/javac.exe').is_file() else ''
    with tempfile.TemporaryDirectory(prefix='wegram-forward-receipt-') as directory:
        path = Path(directory)
        files = {
            PACKAGE / 'ForwardReceipt.java': receipt,
            PACKAGE / 'ForwardReceiptRegression.java': HARNESS.replace('/*NATIVE_RETRY_TAIL*/', tail),
            Path('org/telegram/tgnet/TLRPC.java'): TL,
            Path('org/telegram/SQLite/SQLiteCursor.java'): CURSOR,
        }
        for name, contents in files.items():
            (path / name).parent.mkdir(parents=True, exist_ok=True)
            (path / name).write_text(contents, encoding='utf-8')
        subprocess.run([jdk / f'bin/javac{suffix}', '-encoding', 'UTF-8', '-d', path / 'classes',
                        *(path / name for name in files)], check=True)
        subprocess.run([jdk / f'bin/java{suffix}', '-cp', path / 'classes',
                        'org.telegram.messenger.ForwardReceiptRegression'], check=True)
    print('PASS native retry wiring, preserved random IDs, and actual SQLite confirmation query.')
    print('Host queues, Android events and Telegram transport/installer are not a device or network test.')


TL = '''package org.telegram.tgnet;
public class TLRPC {
    public static class Chat { public long access_hash; }
    public static class Message {
        public long random_id, dialogId;
        public int id, send_state;
        public java.util.HashMap<String, String> params;
    }
    public static class TL_error {
        public int code;
        public String text;
        public TL_error(int code, String text) { this.code = code; this.text = text; }
    }
}
'''


CURSOR = '''package org.telegram.SQLite;
public final class SQLiteCursor {
    private final boolean found;
    public SQLiteCursor(boolean found) { this.found = found; }
    public boolean next() { return found; }
    public void dispose() {}
}
'''


HARNESS = '''package org.telegram.messenger;

import java.util.*;
import org.telegram.SQLite.SQLiteCursor;
import org.telegram.tgnet.TLRPC;

class UserConfig {
    static final int MAX_ACCOUNT_COUNT = 30;
    static final Map<Integer, UserConfig> configs = new HashMap<>();
    static UserConfig getInstance(int account) { return configs.computeIfAbsent(account, ignored -> new UserConfig()); }
    long owner = 5000000123L, generation = 1;
    String login = "first", saved;
    boolean isClientActivated() { return owner != 0; }
    long getClientUserId() { return owner; }
    long getLocalDataSession(long id) { return id == owner ? generation : 0; }
    String getNotificationSessionId() { return login; }
    boolean matchesLoginSession(long id, String session) { return owner == id && login.equals(session); }
    boolean runForLocalDataSession(long id, long version, java.util.function.BooleanSupplier block) {
        return generation == version && owner == id && block.getAsBoolean();
    }
    UserConfig getPreferences() { return this; }
    UserConfig edit() { return this; }
    String getString(String key, String fallback) { return saved; }
    UserConfig putString(String key, String data) { saved = data; return this; }
    void apply() {}
}
class DispatchQueue {
    final Queue<Runnable> tasks = new ArrayDeque<>();
    void postRunnable(Runnable task) { tasks.add(task); }
    void drain() { while (!tasks.isEmpty()) tasks.remove().run(); }
}
class AndroidUtilities {
    static final DispatchQueue ui = new DispatchQueue();
    static void runOnUIThread(Runnable callback) { ui.postRunnable(callback); }
    static void runOnUIThread(Runnable callback, int delay) { ui.postRunnable(callback); }
}
class Utilities {
    static final DispatchQueue stageQueue = new DispatchQueue();
    static long parseLong(String value) { return Long.parseLong(value); }
}
class MessagesController {
    static int differenceRequests;
    static MessagesController getInstance(int account) { return new MessagesController(); }
    void getDifference() { differenceRequests++; }
    TLRPC.Chat getChat(long id) { return null; }
}
class ChatObject { static boolean isChannel(TLRPC.Chat chat) { return true; } }
class DialogObject { static boolean isEncryptedDialog(long id) { return id == 1L << 32; } }
class FileLog { static void e(Exception error) { throw new AssertionError(error); } }
class MessageObject {
    static final int MESSAGE_SEND_STATE_SEND_ERROR = 2;
    final int currentAccount;
    final TLRPC.Message messageOwner = new TLRPC.Message();
    MessageObject(int account, long dialogId, int id, long randomId) {
        currentAccount = account;
        messageOwner.dialogId = dialogId;
        messageOwner.id = id;
        messageOwner.random_id = randomId;
    }
    MessageObject(int account, TLRPC.Message row, boolean generateLayout, boolean checkMedia) {
        this(account, row.dialogId, row.id, row.random_id);
        messageOwner.send_state = row.send_state;
    }
    int getId() { return messageOwner.id; }
    long getDialogId() { return messageOwner.dialogId; }
    static long getDialogId(TLRPC.Message message) { return message.dialogId; }
}
class SendMessagesHelper {
    static final SendMessagesHelper helper = new SendMessagesHelper();
    static SendMessagesHelper getInstance(int account) { helper.currentAccount = account; return helper; }
    final Set<Integer> sending = new HashSet<>();
    final Map<Integer, MessageObject> unsentMessages = new HashMap<>();
    int currentAccount, submitted;
    long lastRandom, lastStars;
    boolean isSendingMessage(int id) { return sending.contains(id); }
    static class SendMessageParams {
        Map<String, String> params;
        MessageObject message;
        long payStars;
        static SendMessageParams of(MessageObject message) {
            var value = new SendMessageParams();
            value.params = message.messageOwner.params;
            value.message = message;
            return value;
        }
    }
    void sendMessage(SendMessageParams params) {
        submitted++;
        lastRandom = params.message.messageOwner.random_id;
        lastStars = params.payStars;
        sending.add(params.message.getId());
    }
    boolean retrySendMessage(MessageObject messageObject, boolean unsent, long payStars) {
/*NATIVE_RETRY_TAIL*/
}
class MessagesStorage {
    static final MessagesStorage store = new MessagesStorage();
    static MessagesStorage getInstance(int account) { return store; }
    final DispatchQueue queue = new DispatchQueue();
    final Set<String> confirmed = new HashSet<>();
    TLRPC.Message failed;
    TLRPC.Message failedForwardInternal(long dialogId, int localId, long randomId) {
        return failed != null && failed.id == localId && failed.dialogId == dialogId && failed.random_id == randomId
                && failed.send_state == 2 ? failed : null;
    }
    DispatchQueue getStorageQueue() { return queue; }
    MessagesStorage getDatabase() { return this; }
    SQLiteCursor queryFinalized(String sql, long randomId, long dialogId) {
        return new SQLiteCursor(confirmed.contains(randomId + ":" + dialogId));
    }
    static class TopicKey {
        final long dialogId;
        final long topicId;
        TopicKey(long dialog, long topic) { dialogId = dialog; topicId = topic; }
        static TopicKey of(long dialog, long topic) { return new TopicKey(dialog, topic); }
    }
}
class ForwardingOptions {
    static class Snapshot {
        final int account;
        final List<MessagesStorage.TopicKey> keys;
        boolean valid = true;
        Snapshot(int account, List<MessagesStorage.TopicKey> keys) { this.account = account; this.keys = keys; }
        boolean isSessionValid() { return valid; }
        List<MessagesStorage.TopicKey> copyTargets() { return keys; }
    }
}
class NotificationCenter {
    static final int messageReceivedByServer2 = 1, appDidLogout = 2;
    static final NotificationCenter[] instances = new NotificationCenter[UserConfig.MAX_ACCOUNT_COUNT];
    final Map<Integer, List<NotificationCenterDelegate>> observers = new HashMap<>();
    interface NotificationCenterDelegate { void didReceivedNotification(int id, int account, Object... args); }
    static NotificationCenter getInstance(int account) {
        if (instances[account] == null) instances[account] = new NotificationCenter();
        return instances[account];
    }
    void addObserver(NotificationCenterDelegate delegate, int id) {
        observers.computeIfAbsent(id, key -> new ArrayList<>()).add(delegate);
    }
    void removeObserver(NotificationCenterDelegate delegate, int id) { observers.get(id).remove(delegate); }
    void post(int id, int account, Object... args) {
        for (NotificationCenterDelegate delegate : List.copyOf(observers.getOrDefault(id, List.of()))) {
            delegate.didReceivedNotification(id, account, args);
        }
    }
}

public class ForwardReceiptRegression {
    static final int ACCOUNT = 9;
    static final long PEER = -111L, OTHER = 444L;
    static int assertions, refreshes;

    static void check(boolean actual, String message) {
        assertions++;
        if (!actual) throw new AssertionError(message);
    }

    static ForwardReceipt.Entry capture(ForwardReceipt receipt, MessagesStorage.TopicKey target,
                                        MessageObject message, long price) {
        receipt.select(target);
        ForwardReceipt.capture(message, price);
        ForwardReceipt.end();
        List<ForwardReceipt.Entry> targetEntries = receipt.targets.get(target);
        return targetEntries.get(targetEntries.size() - 1);
    }

    static void restart() {
        int slot = 29;
        UserConfig cfg = UserConfig.getInstance(slot);
        var events = NotificationCenter.getInstance(slot);
        var a = MessagesStorage.TopicKey.of(PEER, 0);
        var b = MessagesStorage.TopicKey.of(OTHER, 7000000123L);
        var batch = new ForwardingOptions.Snapshot(slot, List.of(a, b));
        var receipt = ForwardReceipt.start(batch, 2);
        var ok = new MessageObject(slot, PEER, -11, 32001);
        var fail = new MessageObject(slot, OTHER, -12, 32002);
        var unknown = new MessageObject(slot, OTHER, -13, 32003);
        fail.messageOwner.send_state = unknown.messageOwner.send_state = 2;
        capture(receipt, a, ok, 0);
        receipt.recordLocalRejection(a, 4);
        capture(receipt, b, fail, 0);
        capture(receipt, b, unknown, 0);
        ForwardReceipt.confirmedByServer(slot, ok.messageOwner, 45);
        ForwardReceipt.rejected(slot, fail.messageOwner, new TLRPC.TL_error(403, "TEST_PRIVATE_FAILURE"));
        ForwardReceipt.rejected(slot, unknown.messageOwner, new TLRPC.TL_error(500, "TIMEOUT"));
        AndroidUtilities.ui.drain();
        String data = cfg.saved;
        check(data != null && !data.contains("TEST_PRIVATE_FAILURE"), "receipt excludes raw errors and message data");
        events.post(NotificationCenter.appDidLogout, slot); // discard static state, retain this login's disk image
        cfg.generation++;
        int before = SendMessagesHelper.helper.submitted;
        var loaded = ForwardReceipt.latest(slot);
        check(loaded != null && loaded != receipt && loaded.targets.size() == 2, "recreate latest batch with no source objects");
        var keys = new ArrayList<>(loaded.targets.keySet());
        check(keys.get(1).topicId == b.topicId && loaded.localRejectionCount(keys.get(0)) == 1, "topic and local refusal restored");
        var entries = loaded.targets.get(keys.get(1));
        check(loaded.targets.get(keys.get(0)).get(0).sent() && entries.get(0).rejection() != null
                && !entries.get(0).canRetry() && !entries.get(1).sent() && entries.get(1).rejection() == null,
                "sent, rejected and unknown stay distinct without authorizing retry");
        MessagesStorage.store.failed = unknown.messageOwner;
        loaded.sync(); MessagesStorage.store.queue.drain(); AndroidUtilities.ui.drain();
        check(!entries.get(0).canRetry(), "a different native row cannot authorize retry");
        MessagesStorage.store.failed = fail.messageOwner;
        loaded.sync(); MessagesStorage.store.queue.drain(); AndroidUtilities.ui.drain();
        check(entries.get(0).canRetry() && !entries.get(1).canRetry() && before == SendMessagesHelper.helper.submitted,
                "only native exact rejection restores retry, no implicit sends");
        loaded.retry(entries.get(0), 0);loaded.retry(entries.get(1), 0);
        check(SendMessagesHelper.helper.submitted == before + 1 && SendMessagesHelper.helper.lastRandom == 32002,
                "only the explicitly selected rejection reuses its original random ID");
        var newer = ForwardReceipt.start(batch, 1);
        capture(newer, a, new MessageObject(slot, PEER, -15, 32005), 0);
        String secondData = cfg.saved;
        AndroidUtilities.ui.drain();
        check(cfg.saved.equals(secondData) && !data.equals(cfg.saved), "late saves cannot replace a newer receipt");
        events.post(NotificationCenter.appDidLogout, slot);
        cfg.saved = data;
        cfg.owner++;
        check(ForwardReceipt.latest(slot) == null, "slot reuse rejects old owner");
        cfg.owner--; cfg.login = "new-session";
        check(ForwardReceipt.latest(slot) == null, "same user fresh login rejects old session");
        cfg.login = "first"; cfg.saved = data.substring(0, data.lastIndexOf(' '));
        check(ForwardReceipt.latest(slot) == null, "truncated record ignored");
        cfg.saved = data;
        var restored = ForwardReceipt.latest(slot);
        MessagesStorage.store.confirmed.add("32003:444");
        restored.sync(); MessagesStorage.store.queue.drain(); AndroidUtilities.ui.drain();
        check(new ArrayList<>(restored.targets.values()).get(1).get(1).sent(), "network recovery promotes exact pending row");
    }

    public static void main(String[] args) {
        var helper = SendMessagesHelper.getInstance(ACCOUNT);
        var persisted = new MessageObject(ACCOUNT, PEER, -1, 777);
        persisted.messageOwner.send_state = 1;
        persisted.messageOwner.params = new HashMap<>(Map.of("wg_owner", "123", "wg_paid", "12"));
        check(ForwardReceipt.latest(ACCOUNT) == null, "first use has no receipt");
        var locallySubmitted = new MessageObject(ACCOUNT, PEER, -5, 1082);
        var submission = ForwardReceipt.submitBody(ACCOUNT, PEER, () -> {
            check(ForwardReceipt.isSubmittingBody(ACCOUNT, PEER) && !ForwardReceipt.capturing(),
                    "the submission counter does not enable receipt capture");
            ForwardReceipt.capture(locallySubmitted, 5);
            ForwardReceipt.capture(locallySubmitted, 5);
            ForwardReceipt.capture(new MessageObject(ACCOUNT, OTHER, -6, 1083), 0);
            ForwardReceipt.capture(new MessageObject(ACCOUNT - 1, PEER, -7, 1084), 0);
            ForwardReceipt.capture(new MessageObject(ACCOUNT, PEER, -8, 0), 0);
            var nested = ForwardReceipt.submitBody(ACCOUNT, OTHER, () -> {
                ForwardReceipt.capture(new MessageObject(ACCOUNT, OTHER, -9, 1085), 0);
                return 0;
            });
            check(nested.capturedCount() == 1 && ForwardReceipt.isSubmittingBody(ACCOUNT, PEER),
                    "nested submissions have separate counts and restore their parent");
            return 19;
        });
        check(submission.sendResult() == 19 && submission.capturedCount() == 1 && locallySubmitted.messageOwner.params == null,
                "the counter preserves a refusal result and deduplicates only matching native rows");
        check(!ForwardReceipt.isSubmittingBody(ACCOUNT, PEER), "submission markers clear on return");
        try {
            ForwardReceipt.submitBody(ACCOUNT, PEER, () -> { throw new IllegalStateException("fixture"); });
            throw new AssertionError("native exception must propagate");
        } catch (IllegalStateException expected) {
            check(!ForwardReceipt.isSubmittingBody(ACCOUNT, PEER), "submission markers also clear on exception");
        }
        check(helper.retrySendMessage(persisted, true, 0), "a persisted SENDING row reaches native recovery");
        check(helper.unsentMessages.get(-1) == persisted && helper.lastRandom == 777 && helper.lastStars == 12,
                "offline restart recovery uses native unsent tracking, original random id and approved price");
        persisted.messageOwner.send_state = 2;
        check(helper.retrySendMessage(persisted, false, 18) && helper.lastRandom == 777 && helper.lastStars == 18,
                "manual native retry after timeout uses current approval without receipt persistence");
        check(helper.retrySendMessage(persisted, true, 0) && helper.lastStars == 18,
                "restart uses the updated, explicitly approved price");

        var first = MessagesStorage.TopicKey.of(PEER, 0);
        var second = MessagesStorage.TopicKey.of(OTHER, 3);
        var snapshot = new ForwardingOptions.Snapshot(ACCOUNT, List.of(first, second));
        var receipt = ForwardReceipt.start(snapshot, 2);
        Runnable listener = () -> refreshes++;
        receipt.setListener(listener);
        var message = new MessageObject(ACCOUNT, PEER, -2, 812);
        var row = capture(receipt, first, message, 5);
        var rejected = new MessageObject(ACCOUNT, OTHER, -3, 943);
        var rejectionRow = capture(receipt, second, rejected, 0);
        receipt.recordLocalRejection(first, 0);
        check(receipt.localRejectionCount(first) == 0, "unknown native outcomes do not become refusals");
        receipt.recordLocalRejection(first, 19);
        receipt.recordLocalRejection(first, 19);
        check(receipt.localRejectionCount(first) == 1 && receipt.localRejectionCount(second) == 0,
                "known local rejection counts only unrepresented messages once for its own target");
        check(!row.sent() && row.rejection() == null, "an accepted portion keeps its native pending state");
        message.messageOwner.id = 201;
        check(!row.sent(), "an optimistic positive message id does not make a receipt sent");
        message.messageOwner.id = -2;
        message.messageOwner.send_state = 2;
        ForwardReceipt.rejected(ACCOUNT, message.messageOwner, new TLRPC.TL_error(500, "TIMEOUT"));
        check(!row.sent() && row.rejection() == null && !row.canRetry(), "timeout is explicitly unknown in receipt");
        ForwardReceipt.rejected(ACCOUNT, message.messageOwner, new TLRPC.TL_error(400, "RANDOM_ID_DUPLICATE"));
        check(!row.sent() && row.rejection() == null, "duplicate random id cannot be interpreted as failure");

        receipt.sync();
        MessagesStorage.store.queue.drain();
        AndroidUtilities.ui.drain();
        check(!row.sent() && row.rejection() == null, "empty DB read before network reconciliation stays unknown");
        check(MessagesController.differenceRequests == 0, "storage and network completion are independent");
        Utilities.stageQueue.drain();
        check(MessagesController.differenceRequests == 1, "sync asks the native updates path for reconciliation");
        var events = NotificationCenter.getInstance(ACCOUNT);
        events.post(NotificationCenter.messageReceivedByServer2, ACCOUNT, -2, 99, null, OTHER);
        check(!row.sent(), "wrong dialog cannot settle a receipt");
        events.post(NotificationCenter.messageReceivedByServer2, ACCOUNT, -2, 99, rejected.messageOwner, PEER);
        check(!row.sent(), "a conflicting random id cannot confirm a reused local id");
        events.post(NotificationCenter.messageReceivedByServer2, ACCOUNT, -2, 99, null, PEER);
        AndroidUtilities.ui.drain();
        check(row.sent() && refreshes > 1, "matching delayed native server acknowledgement refreshes visible receipt");
        ForwardReceipt.rejected(ACCOUNT, message.messageOwner, new TLRPC.TL_error(403, "CHAT_WRITE_FORBIDDEN"));
        check(row.sent() && row.rejection() == null, "a stale rejection cannot undo confirmation");

        rejected.messageOwner.send_state = 2;
        ForwardReceipt.rejected(ACCOUNT, rejected.messageOwner, new TLRPC.TL_error(403, "CHAT_WRITE_FORBIDDEN"));
        rejected.messageOwner.params.put("fwd_id", "7");
        rejected.messageOwner.params.put("fwd_peer", "-111");
        check(!rejectionRow.canRetry(), "cold channel source cannot retry with an empty source peer");
        rejected.messageOwner.params.put("fwd_peer", "123");
        int beforeRetry = helper.submitted;
        check(rejectionRow.canRetry(), "only explicit native rejection exposes receipt retry");
        receipt.retry(rejectionRow, 7);
        receipt.retry(rejectionRow, 7);
        check(helper.submitted == beforeRetry + 1 && helper.lastRandom == 943 && rejectionRow.rejection() == null,
                "manual receipt retry uses the native resend only once and clears stale failure");
        MessagesStorage.store.confirmed.add("943:444");
        receipt.sync();
        MessagesStorage.store.queue.drain();
        AndroidUtilities.ui.drain();
        check(rejectionRow.sent(), "a joined native stored server row confirms the receipt");

        var previous = new MessageObject(ACCOUNT, PEER, -4, 1099);
        var previousRow = capture(receipt, first, previous, 0);
        check(receipt.localRejectionCount(first) == 0, "a represented native row cannot also count as local rejection");
        MessagesStorage.store.confirmed.add("1099:-111");
        receipt.sync();
        MessagesStorage.store.queue.drain();
        snapshot.valid = false;
        UserConfig cfg = UserConfig.getInstance(ACCOUNT);
        cfg.generation++;
        cfg.login = "after-logout";
        cfg.saved = null;
        AndroidUtilities.ui.drain();
        check(!previousRow.sent(), "a result from the old account session is ignored");
        events.post(NotificationCenter.appDidLogout, ACCOUNT);
        check(ForwardReceipt.latest(ACCOUNT) == null && events.observers.values().stream().allMatch(List::isEmpty),
                "logout drops the receipt and observer registrations");
        restart();
        System.out.println("PASS " + assertions + " receipt, recovery, timeout, exact acknowledgement and logout assertions.");
    }
}
'''


if __name__ == '__main__':
    main()
