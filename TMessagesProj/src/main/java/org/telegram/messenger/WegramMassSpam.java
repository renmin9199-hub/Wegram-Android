package org.telegram.messenger;

import android.database.Cursor;
import android.database.sqlite.SQLiteDatabase;

import org.telegram.messenger.MessagesStorage.PrivateChatProtectionInboxEntry;
import org.telegram.messenger.WegramMassSpamLedger.Row;
import org.telegram.tgnet.ConnectionsManager;
import org.telegram.tgnet.TLRPC;

import java.io.File;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.WeakHashMap;
import java.util.concurrent.atomic.AtomicLong;

import static org.telegram.messenger.WegramPrivateChatProtectionStore.*;

/** Local candidate collection and recipient-scoped validation. Never issues a network request. */
final class WegramMassSpam {
    private static final class Database implements WegramMassSpamLedger.Db {
        final SQLiteDatabase db;
        Database(File path) {
            db = SQLiteDatabase.openOrCreateDatabase(path, null);
        }
        public void exec(String sql, Object... args) {
            if (args.length == 0) db.execSQL(sql);
            else db.execSQL(sql,args);
        }
        public List<String[]> rows(String sql, Object... args) {
            String[] params = new String[args.length];
            for (int i=0; i<args.length; i++) params[i] = String.valueOf(args[i]);
            List<String[]> result = new ArrayList<>();
            try (Cursor cursor = db.rawQuery(sql,params)) {
                while (cursor.moveToNext()) {
                    String[] row = new String[cursor.getColumnCount()];
                    for (int i=0; i<row.length; i++) row[i] = cursor.getString(i);
                    result.add(row);
                }
            }
            return result;
        }
        public void transaction(Runnable run) {
            db.beginTransaction();
            try {
                run.run();
                db.setTransactionSuccessful();
            } finally {
                db.endTransaction();
            }
        }
    }

    private static WegramMassSpamLedger ledger;
    private static Database database;
    private static final AtomicLong version = new AtomicLong();
    private static final Map<String, Integer> accounts = new HashMap<>();
    private static final String[] scopes = new String[UserConfig.MAX_ACCOUNT_COUNT];
    private static final long[] generations = new long[UserConfig.MAX_ACCOUNT_COUNT];
    private static final Background[] scans = new Background[UserConfig.MAX_ACCOUNT_COUNT];

    static long version() { return version.get(); }

    private static int now(int account) {
        ConnectionsManager c = ConnectionsManager.getInstanceIfCreated(account);
        return c == null ? (int)(System.currentTimeMillis() / 1000L) : c.getCurrentTime();
    }

    private static Snapshot policy(int account) {
        if (!UserConfig.isAccountActivated(account)) return null;
        UserConfig config = UserConfig.getInstance(account);
        long owner = config.getClientUserId();
        return readForProcessing(account, owner, config.getLocalDataSession(owner));
    }

    private static File file() {
        return new File(ApplicationLoader.applicationContext.getNoBackupFilesDir(), "wegram-mass-v1.db");
    }

    private static void reset() {
        version.incrementAndGet();
        ledger = null;
        Database previous = database;
        database = null;
        accounts.clear();
        java.util.Arrays.fill(scopes, null);
        java.util.Arrays.fill(generations, 0);
        if (previous != null) {
            try {
                previous.db.close();
            } catch (RuntimeException ignored) {}
        }
    }

    private static void open() {
        if (ledger != null) return;
        database = new Database(file());
        ledger = new WegramMassSpamLedger(database);
        // Only existing contributions require reconciliation. Never start storage/network for sleeping slots.
        Map<String,Integer> slots = new HashMap<>();
        for (int a : UserConfig.getActivatedAccounts()) slots.put(ledger.slot(a),a);
        for (String[] member : ledger.members()) {
            Integer a = slots.get(member[0]);
            if (a == null) {
                ledger.retire(member[0]);
            } else {
                Snapshot state;
                try {
                    UserConfig.getAccountForDisplay(a);
                    state = policy(a);
                } catch (RuntimeException unreadable) {
                    continue;
                }
                // A missing snapshot is not an opt-out. Leave this account unmapped
                // until its own valid snapshot is available again.
                if (state != null) sync(a,state);
            }
        }
    }

    // Called by WegramLocal on globalQueue. Never use the deleted account's old slot.
    static boolean clearDeletedOwner(long owner) {
        if (owner <= 0) return false;
        try {
            if (ledger == null && !file().exists()) return true;
            open();
            version.incrementAndGet();
            ledger.clearDeletedOwner(owner);
            String scope = ledger.scope(owner);
            accounts.remove(scope);
            for (int a = 0; a < scopes.length; a++) {
                if (scope.equals(scopes[a])) {
                    scopes[a] = null;
                    generations[a] = 0;
                    scans[a] = null;
                }
            }
            return true;
        } catch (RuntimeException unavailable) {
            reset();
            return false;
        }
    }

    private static String sync(int a, Snapshot state) {
        if (state == null || !state.massSpamActive()) {
            ledger.retire(ledger.slot(a));
            if (scopes[a] != null) accounts.remove(scopes[a]);
            scopes[a] = null;
            generations[a] = 0;
        } else if (scopes[a] == null || generations[a] != state.massSpamGeneration) {
            String s = ledger.enroll(a,state.owner,UserConfig.getInstance(a).getNotificationSessionId(),state.massSpamGeneration);
            if (scopes[a] != null) accounts.remove(scopes[a]);
            scopes[a] = s;
            accounts.put(s,a);
            generations[a] = state.massSpamGeneration;
        }
        return scopes[a];
    }

    static void retired(int a) {
        version.incrementAndGet();
        Utilities.globalQueue.postRunnable(() -> changed(a,null));
    }

    static void changed(int a, Snapshot snapshot) {
        version.incrementAndGet();
        scans[a] = null;
        try {
            if (ledger == null && (snapshot == null || !snapshot.massSpamActive()) && !file().exists()) return;
            open();
            sync(a,snapshot);
        } catch (RuntimeException unavailable) {
            reset();
        }
    }

    static void removed(int a, long owner, long session, long peer, List<Integer> ids) {
        if (ids != null && ids.isEmpty()) return;
        List<Integer> copy = ids == null ? null : new ArrayList<>(ids);
        Utilities.globalQueue.postRunnable(() -> {
            try {
                if (ledger == null && !file().exists()) return;
                if (UserConfig.getInstance(a).getLocalDataSession(owner) != session) return;
                open();
                if (scopes[a] != null && scopes[a].equals(ledger.scope(owner))) ledger.removed(scopes[a],peer,copy);
            } catch (RuntimeException unavailable) {
                reset();
            }
        });
    }

    static boolean fresh(int account, Snapshot state, TLRPC.Message msg) {
        return state.massSpamActive() && msg.date > state.massSpamEnabledAt
                && msg.date > now(account) - WegramMassSpamLedger.WINDOW;
    }

    private static boolean same(int a, Snapshot snap) {
        Snapshot state = cached(a);
        return state != null && state.massSpamActive() && state.owner == snap.owner && state.session == snap.session
                && state.massSpamGeneration == snap.massSpamGeneration && state.revision == snap.revision;
    }

    static void collect(int account, Snapshot state, long peer, TLRPC.Message message, List<String> keys,
                        Set<Integer> proof, Utilities.Callback<Boolean> done) {
        if (!same(account,state)) {
            done.run(false);
            return;
        }
        try {
            open();
            String scope = sync(account,state);
            Row seed = ledger.remember(scope,peer,message.id,message.date,message.edit_date,
                    ledger.fingerprints(keys),proof,now(account));
            if (seed != null) {
                new Review(account,seed,done).start();
                return;
            }
        } catch (RuntimeException unavailable) {
            reset();
            done.run(false);
            return;
        }
        done.run(true);
    }

    // Storage queues can finish in any order. Watch only peers in outstanding reads,
    // never hold the monitor across a storage call, and don't retain abandoned callbacks.
    private static final Set<Review> reviews = Collections.newSetFromMap(new WeakHashMap<>());

    static boolean hasReviews() {
        synchronized (reviews) {
            return !reviews.isEmpty();
        }
    }

    static void beforePrivateMessageWrite(int account, long peer) {
        synchronized (reviews) {
            for (Review review : reviews) {
                Set<Long> peers = review.voters.get(account);
                if (peers != null && peers.remove(peer)) review.votesChanged = true;
            }
        }
    }

    private static final class ReviewChanged extends RuntimeException {}

    /** Re-read the actual message, contacts and outgoing history in each recipient's own storage queue. */
    private static final class Review {
        final long stamp = version();
        final int source;
        final Row seed;
        final Utilities.Callback<Boolean> done;
        final List<Row> valid = new ArrayList<>();
        final Map<Integer,Set<Long>> voters = new HashMap<>();
        boolean votesChanged;
        int remaining;
        Review(int source, Row seed, Utilities.Callback<Boolean> done) {
            this.source = source;
            this.seed = seed;
            this.done = done;
        }
        void start() {
            Map<Integer,List<Row>> groups = new HashMap<>();
            for (Row row : ledger.lookup(seed, now(source))) {
                Integer a = accounts.get(row.scope);
                if (a == null || MessagesStorage.getInstanceIfCreated(a) == null
                        || a != source && !BackgroundConnectionPolicy.allowsAutomaticNetwork(a)) continue;
                List<Row> rows = groups.get(a);
                if (rows == null) groups.put(a,rows = new ArrayList<>());
                rows.add(row);
                voters.computeIfAbsent(a, ignored -> new HashSet<>()).add(row.peer);
            }
            remaining = groups.size();
            if (remaining == 0) {
                done.run(false);
                return;
            }
            synchronized (reviews) {
                reviews.add(this);
            }
            for (Map.Entry<Integer,List<Row>> g : groups.entrySet()) {
                int a = g.getKey();
                Snapshot state = cached(a);
                MessagesStorage storage = MessagesStorage.getInstanceIfCreated(a);
                if (state == null || storage == null || !same(a,state)) {
                    complete();
                    continue;
                }
                List<Row> rows = g.getValue();
                storage.getStorageQueue().postRunnable(() -> {
                    List<PrivateChatProtectionInboxEntry> entries = new ArrayList<>();
                    for (Row row : rows) {
                        PrivateChatProtectionInboxEntry item = storage.readMassSpamEntry(state.owner,state.session,row.peer,row.mid);
                        if (item != null && item.message != null) {
                            MessagesStorage.PrivateChatProtectionCheck check = storage.readPrivateChatProtectionBound(
                                    state.owner,state.session,row.peer,row.mid,row.edit,false,row.proof);
                            if (check == null || check.needsFullHistory || !check.unresolvedOutgoing.isEmpty()) item = null;
                        }
                        entries.add(item);
                    }
                    Utilities.globalQueue.postRunnable(() -> {
                        if (version() == stamp && same(a,state)) {
                            for (int i=0; i<rows.size(); i++) {
                                Row row = rows.get(i);
                                PrivateChatProtectionInboxEntry item = entries.get(i);
                                if (item != null && matches(a,state,row,item) && !state.blocksAttempt(row.peer,row.mid)) valid.add(row);
                            }
                        }
                        complete();
                    });
                });
            }
        }
        void complete() {
            if (--remaining != 0) return;
            Set<String> changed;
            try {
                if (stamp != version()) throw new ReviewChanged();
                valid.removeIf(row -> {
                    Integer a = accounts.get(row.scope);
                    return a == null || a != source && !BackgroundConnectionPolicy.allowsAutomaticNetwork(a);
                });
                synchronized (reviews) {
                    if (votesChanged) {
                        valid.removeIf(row -> !voters.get(accounts.get(row.scope)).contains(row.peer));
                        votesChanged = false;
                    }
                }
                changed = ledger.promote(seed, valid, now(source), () -> {
                    // Abort the transaction if a vote changed while writing rules/jobs.
                    synchronized (reviews) {
                        if (votesChanged || stamp != version()) throw new ReviewChanged();
                        reviews.remove(this);
                    }
                });
            } catch (ReviewChanged stale) {
                done.run(false);
                return;
            } catch (RuntimeException unavailable) {
                reset();
                done.run(false);
                return;
            } finally {
                synchronized (reviews) {
                    reviews.remove(this);
                }
            }
            for (String s : changed) {
                Integer a = accounts.get(s);
                if (a != null) WegramPrivateChatProtection.massJobsReady(a);
            }
            done.run(true);
        }
    }

    static boolean matches(int a, Snapshot state, Row row, PrivateChatProtectionInboxEntry item) {
        if (!same(a,state) || !row.scope.equals(scopes[a]) || item == null || item.peer != row.peer
                || item.messageId != row.mid || item.message == null || item.message.edit_date != row.edit
                || item.message.date != row.date || item.message.date <= state.massSpamEnabledAt
                || !WegramPrivateChatProtection.massEligible(a,state,item)) return false;
        // A previous install/version may have indexed a now-local username alongside
        // a real external target. Only the still-valid fingerprints can cast a vote.
        row.keys.retainAll(ledger.fingerprints(WegramMassSpamKeys.keys(item.message)));
        return !row.keys.isEmpty();
    }

    static void resume(int account, Snapshot state) {
        if (!same(account,state)) return;
        try {
            open();
            List<Row> seeds = ledger.resume(sync(account,state),now(account));
            if (!seeds.isEmpty()) resume(account,state,seeds,0);
        } catch (RuntimeException unavailable) {
            reset();
        }
    }

    private static void resume(int account, Snapshot state, List<Row> seeds, int i) {
        if (!same(account,state) || ledger == null || !WegramPrivateChatProtection.isForeground(account)) return;
        try {
            new Review(account,seeds.get(i),ok -> {
                if (ok && i+1 < seeds.size()) Utilities.globalQueue.postRunnable(() -> resume(account,state,seeds,i+1));
            }).start();
        } catch (RuntimeException unavailable) {
            reset();
        }
    }

    static Row next(int a, Snapshot state, long cursor) {
        if (!state.massSpamActive() || !same(a,state)) return null;
        try {
            open();
            return ledger.next(sync(a,state),cursor);
        } catch (RuntimeException unavailable) {
            reset();
            return null;
        }
    }

    static List<Row> dialog(Row job) {
        try {
            if (ledger != null && accounts.containsKey(job.scope) && ledger.pending(job)) return ledger.dialog(job);
        } catch (RuntimeException unavailable) {
            reset();
        }
        return Collections.emptyList();
    }

    static void discard(Row job) {
        try {
            if (ledger != null && accounts.containsKey(job.scope)) ledger.discard(job);
        } catch (RuntimeException unavailable) {
            reset();
        }
    }

    // Coalesce native update bursts. An incomplete conversation remains in the normal inbox
    // until this account can do the foreground history check. Never poll or start a connection.
    static void background(int account) {
        if (scans[account] != null) {
            scans[account].again = true;
            return;
        }
        MessagesStorage storage = MessagesStorage.getInstanceIfCreated(account);
        if (storage == null) return;
        Snapshot state = policy(account);
        if (state == null || !state.massSpamActive()) return;
        Background bg = new Background(account,state,storage);
        scans[account] = bg;
        bg.read();
    }

    private static final class Background {
        final int account;
        final Snapshot state;
        final MessagesStorage storage;
        long cursor;
        boolean again;
        Background(int account, Snapshot state, MessagesStorage storage) {
            this.account = account;
            this.state = state;
            this.storage = storage;
        }
        boolean current() {
            return scans[account] == this && same(account,state)
                    && !WegramPrivateChatProtection.isForeground(account);
        }
        void read() {
            again = false;
            storage.loadPrivateChatProtectionPage(state.owner,state.session,state.enabledAt,cursor,12,
                    page -> Utilities.globalQueue.postRunnable(() -> step(page,0)));
        }
        void step(List<PrivateChatProtectionInboxEntry> page, int index) {
            if (!current() || page == null || index == page.size()) {
                if (page != null && current() && (again || page.size() == 12)) read();
                else if (scans[account] == this) scans[account] = null;
                return;
            }
            PrivateChatProtectionInboxEntry item = page.get(index);
            cursor = item.sequence;
            Runnable next = () -> step(page,index+1);
            TLRPC.Message msg = item.message;
            if (!WegramPrivateChatProtection.massEligible(account,state,item) || !fresh(account,state,msg)
                    || state.blocksAttempt(item.peer,item.messageId)
                    || WegramPrivateChatProtection.matchesManual(account,state,item)) {
                next.run();
                return;
            }
            List<String> keys = WegramMassSpamKeys.keys(msg);
            if (keys.isEmpty() && msg.edit_date == 0) {
                next.run();
                return;
            }
            storage.getStorageQueue().postRunnable(() -> {
                MessagesStorage.PrivateChatProtectionCheck check = storage.readPrivateChatProtectionBound(
                        state.owner,state.session,item.peer,item.messageId,msg.edit_date,false,null);
                Utilities.globalQueue.postRunnable(() -> {
                    if (current() && check != null && !check.needsFullHistory && check.unresolvedOutgoing.isEmpty()) {
                        collect(account,state,item.peer,msg,keys,null,ok -> {
                            if (ok && current()) storage.acknowledgePrivateChatProtection(state.owner,state.session,item.sequence);
                            next.run();
                        });
                    } else next.run();
                });
            });
        }
    }

    /** Only UI-owned state is consulted here. A new draft or upload vetoes destructive escalation. */
    static boolean hasPendingInput(int account, long peer) {
        TLRPC.Dialog d = MessagesController.getInstance(account).dialogs_dict.get(peer);
        return d != null && d.draft != null && !(d.draft instanceof TLRPC.TL_draftMessageEmpty)
                || MediaDataController.getInstance(account).getOneThreadDraft(peer) != null
                || MediaDataController.getInstance(account).getDraftVoice(peer,0) != null
                || SendMessagesHelper.getInstance(account).isSendingMessageIdDialog(peer)
                || SendMessagesHelper.getInstance(account).isUploadingMessageIdDialog(peer);
    }
}

