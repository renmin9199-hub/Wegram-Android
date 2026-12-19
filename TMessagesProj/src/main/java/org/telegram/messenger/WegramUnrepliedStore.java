package org.telegram.messenger;

import android.content.Context;
import android.content.SharedPreferences;
import android.database.Cursor;
import android.database.sqlite.SQLiteDatabase;
import android.database.sqlite.SQLiteOpenHelper;
import android.database.sqlite.SQLiteStatement;
import android.os.Process;

import org.telegram.tgnet.TLRPC;

import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.Executor;
import java.util.concurrent.Executors;
import java.util.concurrent.atomic.AtomicLongArray;
import java.util.concurrent.atomic.AtomicReference;

/** Owner-scoped local private-dialog reply watermarks. No message body is written. */
public final class WegramUnrepliedStore {
    private static final String VISIBLE = "unreplied_visible";
    private static final String RECONCILE = "unreplied_reconcile";
    private static final String LOGOUT_DATE = "unreplied_logout_date";
    static final long NO_TRACKING = -1;
    private static final String CREATE_PEERS = "CREATE TABLE unreplied_peer ("
            + "owner_id INTEGER NOT NULL, peer_id INTEGER NOT NULL, incoming_id INTEGER NOT NULL DEFAULT 0, "
            + "incoming_date INTEGER NOT NULL DEFAULT 0, resolved_id INTEGER NOT NULL DEFAULT 0, "
            + "retracted_through INTEGER NOT NULL DEFAULT 0, retracted_id INTEGER NOT NULL DEFAULT 0, "
            + "blocked_before INTEGER NOT NULL DEFAULT 0, PRIMARY KEY(owner_id, peer_id))";
    private static final String ADD_BLOCK_DATE = "ALTER TABLE unreplied_peer ADD COLUMN blocked_before INTEGER NOT NULL DEFAULT 0";
    private static final String DISMISS_BLOCKED = "UPDATE unreplied_peer SET resolved_id = MAX(resolved_id, incoming_id, retracted_through, ?), "
            + "blocked_before = MAX(blocked_before, ?) WHERE owner_id = ? AND peer_id = ?";
    private static final String CREATE_PENDING_INDEX = "CREATE INDEX unreplied_pending ON unreplied_peer "
            + "(owner_id, incoming_date DESC, incoming_id DESC, peer_id) WHERE incoming_id > resolved_id";
    private static final String CREATE_INITIALIZED = "CREATE TABLE unreplied_initialized (owner_id INTEGER PRIMARY KEY)";
    private static final String CREATE_OUTGOING = "CREATE TABLE unreplied_outgoing (owner_id INTEGER NOT NULL, "
            + "message_id INTEGER NOT NULL, peer_id INTEGER NOT NULL, PRIMARY KEY(owner_id, message_id))";
    private static final String INSERT_PEER = "INSERT OR IGNORE INTO unreplied_peer (owner_id, peer_id) VALUES (?, ?)";
    private static final String UPDATE_INCOMING = "UPDATE unreplied_peer SET incoming_id = ?, incoming_date = ? "
            + "WHERE owner_id = ? AND peer_id = ? AND incoming_id < ? AND retracted_through < ? AND ?2 >= blocked_before";
    private static final String UPDATE_RESOLVED = "UPDATE unreplied_peer SET resolved_id = ? "
            + "WHERE owner_id = ? AND peer_id = ? AND resolved_id < ?";
    private static final String UPDATE_SEEN = UPDATE_RESOLVED + " AND incoming_id >= ?";
    private static final String RETRACT_INCOMING = "UPDATE unreplied_peer SET incoming_id = 0, incoming_date = 0, "
            + "retracted_through = MAX(retracted_through, ?), retracted_id = ? WHERE owner_id = ? AND peer_id = ? AND incoming_id = ?";
    private static final String RECONCILE_PREVIOUS = "UPDATE unreplied_peer SET incoming_id = ?, incoming_date = ? "
            + "WHERE owner_id = ? AND peer_id = ? AND incoming_id = 0 AND retracted_id = ? AND resolved_id < ? AND ?2 >= blocked_before";
    private static final String SELECT_PENDING = "SELECT peer_id, incoming_id, incoming_date FROM unreplied_peer "
            + "WHERE owner_id = ? AND incoming_id > resolved_id ORDER BY incoming_date DESC, incoming_id DESC, peer_id";
    private static final int PAGE_SIZE = 500;
    private static final String NEXT_PENDING_PAGE = "SELECT peer_id, incoming_id, incoming_date FROM unreplied_peer "
            + "WHERE owner_id = ? AND incoming_id > resolved_id AND incoming_date <= ? "
            + "AND (incoming_date < ? OR incoming_id < ? OR (incoming_id = ? AND peer_id > ?)) "
            + "ORDER BY incoming_date DESC, incoming_id DESC, peer_id LIMIT " + PAGE_SIZE;
    private static final String SELECT_PENDING_PEER = "SELECT incoming_id FROM unreplied_peer "
            + "WHERE owner_id = ? AND peer_id = ? AND incoming_id > resolved_id";
    private static final String SELECT_INITIALIZED = "SELECT 1 FROM unreplied_initialized WHERE owner_id = ?";
    private static final String INSERT_INITIALIZED = "INSERT OR IGNORE INTO unreplied_initialized (owner_id) VALUES (?)";
    private static final String INSERT_OUTGOING = "INSERT OR IGNORE INTO unreplied_outgoing (owner_id, message_id, peer_id) VALUES (?, ?, ?)";
    private static final String DELETE_OUTGOING = "DELETE FROM unreplied_outgoing WHERE owner_id = ? AND message_id = ?";
    private static final String LIVE_OUTGOING = "SELECT o.message_id FROM unreplied_outgoing AS o JOIN unreplied_peer AS p "
            + "ON p.owner_id = o.owner_id AND p.peer_id = o.peer_id WHERE o.owner_id = ? "
            + "AND p.incoming_id > p.resolved_id AND o.message_id > p.incoming_id "
            + "AND o.message_id IN (SELECT x.message_id FROM unreplied_outgoing AS x "
            + "WHERE x.owner_id = o.owner_id AND x.peer_id = o.peer_id ORDER BY x.message_id DESC LIMIT 2)";
    private static final String SELECT_OUTGOING = "SELECT message_id, peer_id FROM unreplied_outgoing "
            + "WHERE owner_id = ? AND message_id IN (" + LIVE_OUTGOING + ") ORDER BY message_id DESC";
    private static final String PRUNE_OUTGOING = "DELETE FROM unreplied_outgoing WHERE owner_id = ? AND message_id NOT IN ("
            + LIVE_OUTGOING + " ORDER BY o.message_id DESC LIMIT ?)";

    private static final AtomicReference<Snapshot> visibleSnapshot = new AtomicReference<>();
    private static final AtomicLongArray trackingVersions = new AtomicLongArray(UserConfig.MAX_ACCOUNT_COUNT);

    private WegramUnrepliedStore() {}

    private static class Storage {
        private static final Executor QUEUE = Executors.newSingleThreadExecutor(task -> new Thread(() -> {
            Process.setThreadPriority(Process.THREAD_PRIORITY_BACKGROUND);
            task.run();
        }, "WegramUnreplied"));

        private static final class Database extends SQLiteOpenHelper {
            private Database(Context context) {
                super(context, "wegram_unreplied.db", null, 3);
                setWriteAheadLoggingEnabled(true);
            }

            @Override public void onCreate(SQLiteDatabase db) {
                db.execSQL(CREATE_PEERS);
                db.execSQL(CREATE_PENDING_INDEX);
                db.execSQL(CREATE_INITIALIZED);
                db.execSQL(CREATE_OUTGOING);
            }

            @Override public void onUpgrade(SQLiteDatabase db, int oldVersion, int newVersion) {
                if (oldVersion < 1 || oldVersion > 2 || newVersion != 3) {
                    throw new UnsupportedOperationException("Unsupported unreplied database version");
                }
                if (oldVersion == 1) db.execSQL(CREATE_OUTGOING);
                db.execSQL(ADD_BLOCK_DATE);
            }
        }

        // Accessed only on QUEUE. An account that never opts in never opens this database for tracking.
        private static Database database;

        private static SQLiteDatabase db() {
            if (database == null) database = new Database(ApplicationLoader.applicationContext);
            return database.getWritableDatabase();
        }
    }

    public static final class Event {
        private enum Kind { INCOMING, RESOLVED, REMOVE, RECONCILE }

        private final Kind kind;
        private final long peerId;
        private final int messageId;
        private final int incomingDate;
        private final int replacedId;

        private Event(Kind kind, long peerId, int messageId, int incomingDate, int replacedId) {
            this.kind = kind;
            this.peerId = peerId;
            this.messageId = messageId;
            this.incomingDate = incomingDate;
            this.replacedId = replacedId;
        }

        public static Event incoming(long peerId, int messageId, int date) {
            return peerId > 0 && messageId > 0 && date > 0 ? new Event(Kind.INCOMING, peerId, messageId, date, 0) : null;
        }

        public static Event manualOutgoing(long peerId, TLRPC.Message authoritativeMessage) {
            if (WegramPrivateChatSenderHistory.classify(authoritativeMessage, true)
                    != WegramPrivateChatSenderHistory.Evidence.MANUAL
                    || authoritativeMessage.peer_id.user_id != peerId) {
                return null;
            }
            return suppressThrough(peerId, authoritativeMessage.id);
        }

        public static Event suppressThrough(long peerId, int messageId) {
            return peerId > 0 && messageId > 0 ? new Event(Kind.RESOLVED, peerId, messageId, 0, 0) : null;
        }

        public static Event removeIncoming(long peerId, int messageId) {
            return peerId > 0 && messageId > 0 ? new Event(Kind.REMOVE, peerId, messageId, 0, 0) : null;
        }

        public static Event reconcilePrevious(long peerId, int messageId, int date, int removedId) {
            return peerId > 0 && messageId > 0 && date > 0 && removedId > messageId
                    ? new Event(Kind.RECONCILE, peerId, messageId, date, removedId) : null;
        }
    }

    public static final class Pending {
        public final long peerId;
        public final int messageId;
        public final int date;

        private Pending(long peerId, int messageId, int date) {
            this.peerId = peerId;
            this.messageId = messageId;
            this.date = date;
        }
    }

    public static final class Snapshot {
        private final int account;
        private final long owner;
        private final long session;
        private final long trackingVersion;
        public final boolean needsInitialization;
        public final boolean reconcile;
        public final List<Pending> pending;
        private final Map<Long, Pending> byPeer;

        private Snapshot(int account, long owner, long session, long trackingVersion,
                         boolean needsInitialization, boolean reconcile, ArrayList<Pending> pending) {
            this.account = account;
            this.owner = owner;
            this.session = session;
            this.trackingVersion = trackingVersion;
            this.needsInitialization = needsInitialization;
            this.reconcile = reconcile;
            this.pending = Collections.unmodifiableList(pending);
            byPeer = new HashMap<>();
            for (Pending token : pending) byPeer.put(token.peerId, token);
        }

        public boolean contains(long peerId) { return byPeer.containsKey(peerId); }
        public Pending get(long peerId) { return byPeer.get(peerId); }

        private boolean belongsTo(int account, long owner, long session) {
            return this.account == account && this.owner == owner && this.session == session;
        }

        private boolean sameContents(Snapshot other) {
            if (other == null || !other.belongsTo(account, owner, session) || other.trackingVersion != trackingVersion
                    || other.needsInitialization != needsInitialization || other.reconcile != reconcile
                    || other.pending.size() != pending.size()) {
                return false;
            }
            for (int i = 0; i < pending.size(); i++) {
                Pending old = other.pending.get(i);
                Pending current = pending.get(i);
                if (old.peerId != current.peerId || old.messageId != current.messageId || old.date != current.date) return false;
            }
            return true;
        }
    }

    public static boolean isVisible(int account) {
        if (account != UserConfig.selectedAccount || !UserConfig.isAccountActivated(account)) return false;
        UserConfig config = UserConfig.getInstance(account);
        long owner = config.getClientUserId();
        return isVisible(account, owner, config.getLocalDataSession(owner));
    }

    private static boolean isVisible(int account, long owner, long session) {
        return account == UserConfig.selectedAccount && sameSession(account, owner, session)
                && preference(owner, VISIBLE);
    }

    public static boolean isTracking(int account, long owner, long session) {
        return trackingVersion(account, owner, session) != NO_TRACKING;
    }

    static long trackingVersion(int account, long owner, long session) {
        if (!sameSession(account, owner, session)) return NO_TRACKING;
        long version = trackingVersions.get(account);
        return preference(owner, VISIBLE) && version == trackingVersions.get(account) ? version : NO_TRACKING;
    }

    static boolean isTrackingVersion(int account, long owner, long session, long version) {
        return version != NO_TRACKING && version == trackingVersion(account, owner, session);
    }

    private static boolean sameSession(int account, long owner, long session) {
        return owner > 0 && session != 0 && UserConfig.isAccountActivated(account)
                && UserConfig.getInstance(account).getLocalDataSession(owner) == session;
    }

    private static boolean preference(long owner, String key) {
        try {
            return WegramLocal.settings("chat_behavior", owner).getBoolean(key, false);
        } catch (RuntimeException error) {
            FileLog.e(error);
            return false;
        }
    }

    // The Telegram DB is rebuilt at login. The first local scan can finish before
    // even one server page arrives, so keep the boundary with the owner's opt-in.
    static void noteLogout(long owner, int date) {
        if (owner <= 0 || date <= 0) return;
        try {
            SharedPreferences prefs = WegramLocal.settings("chat_behavior", owner);
            if (prefs.getBoolean(VISIBLE, false)) prefs.edit().putInt(LOGOUT_DATE, date).apply();
        } catch (RuntimeException error) {
            FileLog.e(error);
        }
    }

    static int logoutDate(long owner) {
        try {
            return WegramLocal.settings("chat_behavior", owner).getInt(LOGOUT_DATE, 0);
        } catch (RuntimeException error) {
            FileLog.e(error);
            return 0;
        }
    }

    public static boolean setVisible(int account, long owner, long session, boolean visible) {
        if (account != UserConfig.selectedAccount || !sameSession(account, owner, session)) return false;
        try {
            SharedPreferences prefs = WegramLocal.settings("chat_behavior", owner);
            // Warm the preference outside the session lock. apply() publishes synchronously in memory.
            prefs.getBoolean(VISIBLE, false);
            boolean saved = UserConfig.getInstance(account).runForLocalDataSession(owner, session, () -> {
                if (account != UserConfig.selectedAccount) return false;
                if (prefs.getBoolean(VISIBLE, false) != visible) {
                    SharedPreferences.Editor editor = prefs.edit().putBoolean(VISIBLE, visible).remove(LOGOUT_DATE);
                    if (!visible) editor.putBoolean(RECONCILE, true);
                    trackingVersions.incrementAndGet(account);
                    editor.apply();
                }
                return true;
            });
            if (saved && !visible) {
                forgetSnapshot(owner);
                WegramUnreplied.forgetHydration(account);
            }
            return saved;
        } catch (RuntimeException error) {
            FileLog.e(error);
            return false;
        }
    }

    public static Snapshot snapshot(int account) {
        Snapshot snapshot = visibleSnapshot.get();
        return snapshot != null && snapshot.account == account && isVisible(account, snapshot.owner, snapshot.session)
                && isTrackingVersion(account, snapshot.owner, snapshot.session, snapshot.trackingVersion)
                ? snapshot : null;
    }

    // A quick account switch can leave the previous login's detail window cached.
    // Allow invalidation without exposing its snapshot to an inactive account.
    static long cachedReadVersion(int account, long owner, long session, long peer) {
        Snapshot snapshot = visibleSnapshot.get();
        return snapshot != null && snapshot.belongsTo(account, owner, session) && snapshot.contains(peer)
                ? snapshot.trackingVersion : NO_TRACKING;
    }

    public static void loadSnapshot(int account, long owner, long session, Utilities.Callback<Snapshot> completion) {
        Storage.QUEUE.execute(() -> {
            Snapshot result = reloadVisible(account, owner, session);
            if (result != null) resumeOutgoing(account, owner, session, result.trackingVersion);
            if (completion != null) AndroidUtilities.runOnUIThread(() -> {
                // Report cancellation without handing the callback any data from another login or tab.
                Snapshot current = visibleSnapshot.get();
                completion.run(result != null && current != null && current.belongsTo(account, owner, session)
                        && isTrackingVersion(account, owner, session, current.trackingVersion)
                        && isVisible(account, owner, session) ? current : null);
            });
        });
    }

    private static Snapshot reloadVisible(int account, long owner, long session) {
        long version = trackingVersion(account, owner, session);
        if (version == NO_TRACKING || !isVisible(account, owner, session)) return null;
        try {
            SQLiteDatabase db = Storage.db();
            String[] args = {Long.toString(owner)};
            boolean needsInitialization;
            boolean reconcile = preference(owner, RECONCILE);
            try (Cursor reader = db.rawQuery(SELECT_INITIALIZED, args)) {
                needsInitialization = !reader.moveToFirst() || reconcile;
            }
            ArrayList<Pending> pending = new ArrayList<>();
            // Keep only the small per-peer watermarks in the index. Page by its complete
            // sort key, so ties are stable and a switch can cancel a large read between pages.
            String query = SELECT_PENDING + " LIMIT " + PAGE_SIZE;
            while (true) {
                int before = pending.size();
                try (Cursor reader = db.rawQuery(query, args)) {
                    while (reader.moveToNext()) {
                        pending.add(new Pending(reader.getLong(0), reader.getInt(1), reader.getInt(2)));
                    }
                }
                if (pending.size() - before < PAGE_SIZE) break;
                if (!isVisible(account, owner, session) || !isTrackingVersion(account, owner, session, version)) return null;
                Pending last = pending.get(pending.size() - 1);
                String date = Integer.toString(last.date), id = Integer.toString(last.messageId);
                query = NEXT_PENDING_PAGE;
                args = new String[]{Long.toString(owner), date, date, id, id, Long.toString(last.peerId)};
            }
            if (!isVisible(account, owner, session) || !isTrackingVersion(account, owner, session, version)) return null;
            Snapshot next = new Snapshot(account, owner, session, version, needsInitialization, reconcile, pending);
            Snapshot old = visibleSnapshot.get();
            if (next.sameContents(old)) return old;
            visibleSnapshot.set(next);
            AndroidUtilities.runOnUIThread(() -> {
                if (visibleSnapshot.get() == next && isVisible(account, owner, session)
                        && isTrackingVersion(account, owner, session, version)) {
                    NotificationCenter.getInstance(account).postNotificationName(NotificationCenter.wegramUnrepliedChanged);
                }
            });
            return next;
        } catch (RuntimeException error) {
            FileLog.e(error);
            return null;
        }
    }

    public static void recordEvents(int account, long owner, long session, List<Event> events) {
        recordEvents(account, owner, session, events, null);
    }

    public static void recordEvents(int account, long owner, long session, List<Event> events, Utilities.Callback<Boolean> completion) {
        recordEvents(account, owner, session, trackingVersion(account, owner, session), events, completion);
    }

    static void recordEvents(int account, long owner, long session, long version, List<Event> events,
                             Utilities.Callback<Boolean> completion) {
        recordBatch(account, owner, session, version, events, true, completion);
    }

    static void recordInitializationBatch(int account, long owner, long session, long version, List<Event> events,
            Utilities.Callback<Boolean> completion) {
        recordBatch(account, owner, session, version, events, false, completion);
    }

    record Block(long peer, int topId, int date) {}

    // Unlike a user clearing visible rows, a block must also dismiss unread and
    // unhydrated rows. Never import the block list for accounts that never opted in.
    static void dismissBlocked(int account, long owner, long session, List<Block> blocks) {
        if (blocks.isEmpty() || !sameSession(account, owner, session)
                || !(preference(owner, VISIBLE) || preference(owner, RECONCILE))) return;
        writeOwner(account, owner, session, NO_TRACKING, db -> {
            try (SQLiteStatement insert = db.compileStatement(INSERT_PEER);
                 SQLiteStatement dismiss = db.compileStatement(DISMISS_BLOCKED)) {
                for (Block block : blocks) {
                    if (!MessagesStorage.isOrdinaryPrivateDialog(owner, block.peer)) continue;
                    insert.bindLong(1, owner);
                    insert.bindLong(2, block.peer);
                    insert.executeInsert();
                    dismiss.bindLong(1, block.topId);
                    dismiss.bindLong(2, block.date);
                    dismiss.bindLong(3, owner);
                    dismiss.bindLong(4, block.peer);
                    dismiss.executeUpdateDelete();
                }
            }
            return true;
        }, true, false, null, false);
    }

    static void recordDialogPage(int account, long owner, long session, long version,
                                 List<Event> fresh, List<Event> tracked) {
        if (fresh.isEmpty() && tracked.isEmpty()) return;
        writeTracked(account, owner, session, version, db -> {
            String ownerId = Long.toString(owner);
            List<Event> events = new ArrayList<>(fresh);
            for (Event event : tracked) {
                try (Cursor reader = db.rawQuery(SELECT_PENDING_PEER, new String[]{ownerId, Long.toString(event.peerId)})) {
                    if (reader.moveToFirst() && event.messageId > reader.getInt(0)) events.add(event);
                }
            }
            if (events.isEmpty()) return false;
            applyEvents(db, owner, events);
            return true;
        }, true, false, null);
    }

    static void selectPendingOutgoing(int account, long owner, long session, long version,
            Map<Integer, Long> candidates, Utilities.Callback<Map<Integer, Long>> completion) {
        if (candidates.isEmpty()) return;
        Map<Integer, Long> matched = new LinkedHashMap<>();
        writeTracked(account, owner, session, version, db -> {
            String ownerId = Long.toString(owner);
            for (Map.Entry<Integer, Long> candidate : candidates.entrySet()) {
                try (Cursor reader = db.rawQuery(SELECT_PENDING_PEER,
                        new String[]{ownerId, Long.toString(candidate.getValue())})) {
                    if (reader.moveToFirst() && candidate.getKey() > reader.getInt(0)) {
                        matched.put(candidate.getKey(), candidate.getValue());
                    }
                }
            }
            if (matched.isEmpty()) return false;
            rememberOutgoing(db, owner, matched);
            return true;
        }, false, false, saved -> {
            if (saved) completion.run(matched);
        });
    }

    static void recordNativeDeletions(int account, long owner, long session, long version,
            Map<Long, Set<Integer>> deleted, Set<Integer> missingNonChannel, Utilities.Callback<Map<Long, Integer>> completion) {
        if (deleted.isEmpty() && missingNonChannel.isEmpty()) return;
        Map<Long, Integer> withdrawn = new HashMap<>();
        writeTracked(account, owner, session, version, db -> {
            String ownerId = Long.toString(owner);
            for (Map.Entry<Long, Set<Integer>> entry : deleted.entrySet()) {
                long peer = entry.getKey();
                try (Cursor reader = db.rawQuery(SELECT_PENDING_PEER, new String[]{ownerId, Long.toString(peer)})) {
                    if (reader.moveToFirst() && entry.getValue().contains(reader.getInt(0))) {
                        withdrawn.put(peer, reader.getInt(0));
                    }
                }
            }
            if (!missingNonChannel.isEmpty()) {
                // Telegram's unscoped deletion IDs belong to this account's non-channel message namespace.
                try (Cursor reader = db.rawQuery(SELECT_PENDING, new String[]{ownerId})) {
                    while (reader.moveToNext()) {
                        int messageId = reader.getInt(1);
                        if (missingNonChannel.contains(messageId)) withdrawn.put(reader.getLong(0), messageId);
                    }
                }
            }
            if (withdrawn.isEmpty()) return false;
            List<Event> events = new ArrayList<>(withdrawn.size());
            for (Map.Entry<Long, Integer> entry : withdrawn.entrySet()) {
                events.add(Event.removeIncoming(entry.getKey(), entry.getValue()));
            }
            applyEvents(db, owner, events);
            return true;
        }, true, false, saved -> {
            if (saved) completion.run(withdrawn);
        });
    }

    private static void recordBatch(int account, long owner, long session, long version, List<Event> events, boolean publish,
            Utilities.Callback<Boolean> completion) {
        List<Event> batch = new ArrayList<>(events);
        if (batch.isEmpty() && completion == null) return;
        writeTracked(account, owner, session, version, db -> {
            applyEvents(db, owner, batch);
            return true;
        }, publish, false, completion);
    }

    private static void applyEvents(SQLiteDatabase db, long owner, List<Event> events) {
        if (events.isEmpty()) return;
        try (SQLiteStatement insert = db.compileStatement(INSERT_PEER);
             SQLiteStatement updateIncoming = db.compileStatement(UPDATE_INCOMING);
             SQLiteStatement updateResolved = db.compileStatement(UPDATE_RESOLVED);
             SQLiteStatement retractIncoming = db.compileStatement(RETRACT_INCOMING);
             SQLiteStatement reconcilePrevious = db.compileStatement(RECONCILE_PREVIOUS)) {
            for (Event event : events) {
                if (event == null || event.peerId == owner) continue;
                if (event.kind == Event.Kind.INCOMING || event.kind == Event.Kind.RESOLVED) {
                    insert.bindLong(1, owner);
                    insert.bindLong(2, event.peerId);
                    insert.executeInsert();
                }
                switch (event.kind) {
                    case INCOMING:
                        bindIncoming(updateIncoming, owner, event, event.messageId);
                        break;
                    case RESOLVED:
                        advanceResolved(updateResolved, owner, event.peerId, event.messageId);
                        break;
                    case REMOVE:
                        retractIncoming.bindLong(1, event.messageId);
                        retractIncoming.bindLong(2, event.messageId);
                        retractIncoming.bindLong(3, owner);
                        retractIncoming.bindLong(4, event.peerId);
                        retractIncoming.bindLong(5, event.messageId);
                        retractIncoming.executeUpdateDelete();
                        break;
                    case RECONCILE:
                        bindIncoming(reconcilePrevious, owner, event, event.replacedId);
                        break;
                }
            }
        }
    }

    private static void bindIncoming(SQLiteStatement statement, long owner, Event event, int boundId) {
        statement.bindLong(1, event.messageId);
        statement.bindLong(2, event.incomingDate);
        statement.bindLong(3, owner);
        statement.bindLong(4, event.peerId);
        statement.bindLong(5, boundId);
        statement.bindLong(6, event.messageId);
        statement.executeUpdateDelete();
    }

    // The durable copy is account-local and capped like the in-memory proof queue.
    private static void rememberOutgoing(SQLiteDatabase db, long owner, Map<Integer, Long> candidates) {
        if (candidates.isEmpty()) return;
        try (SQLiteStatement insert = db.compileStatement(INSERT_OUTGOING)) {
            for (Map.Entry<Integer, Long> candidate : candidates.entrySet()) {
                insert.bindLong(1, owner);
                insert.bindLong(2, candidate.getKey());
                insert.bindLong(3, candidate.getValue());
                insert.executeInsert();
            }
        }
        db.execSQL(PRUNE_OUTGOING, new Object[]{owner, owner, WegramUnreplied.MAX_OUTGOING_PROOFS * 2});
    }

    private static void resumeOutgoing(int account, long owner, long session, long version) {
        Map<Integer, Long> candidates = new LinkedHashMap<>();
        try {
            String ownerId = Long.toString(owner);
            try (Cursor reader = Storage.db().rawQuery(SELECT_OUTGOING, new String[]{ownerId, ownerId})) {
                while (reader.moveToNext()) {
                    candidates.put(reader.getInt(0), reader.getLong(1));
                }
            }
            WegramUnreplied.queueExactOutgoing(account, owner, session, version, candidates);
        } catch (RuntimeException error) {
            FileLog.e(error);
        }
    }

    static void forgetExactOutgoing(int account, long owner, long session, long version, Set<Integer> finished) {
        if (finished.isEmpty()) return;
        writeTracked(account, owner, session, version, db -> {
            try (SQLiteStatement delete = db.compileStatement(DELETE_OUTGOING)) {
                for (int message : finished) {
                    delete.bindLong(1, owner);
                    delete.bindLong(2, message);
                    delete.executeUpdateDelete();
                }
            }
            return true;
        }, false, false, null);
    }

    static void completeInitialization(int account, long owner, long session, long version,
                                       Map<Integer, Long> outgoing, Utilities.Callback<Boolean> completion) {
        writeTracked(account, owner, session, version, db -> {
            db.execSQL(INSERT_INITIALIZED, new Object[]{owner});
            // A process killed before the first retry still has every retained ID.
            rememberOutgoing(db, owner, outgoing);
            return true;
        }, true, true, completion);
    }

    public static void clear(int account, long owner, long session, Snapshot shown, Utilities.Callback<Boolean> completion) {
        clearSeen(account, owner, session, shown, 0, completion);
    }

    public static void clearPeer(int account, long owner, long session, Snapshot shown, long peerId,
            Utilities.Callback<Boolean> completion) {
        if (peerId <= 0) {
            if (completion != null) AndroidUtilities.runOnUIThread(() -> {
                if (sameSession(account, owner, session)) completion.run(false);
            });
            return;
        }
        clearSeen(account, owner, session, shown, peerId, completion);
    }

    private static void clearSeen(int account, long owner, long session, Snapshot shown, long peerId,
            Utilities.Callback<Boolean> completion) {
        long version = shown == null ? NO_TRACKING : shown.trackingVersion;
        List<Pending> visible = new ArrayList<>();
        if (shown != null && shown.belongsTo(account, owner, session)) {
            for (TLRPC.Dialog dialog : WegramUnreplied.dialogs(account)) {
                if (peerId != 0 && dialog.id != peerId) continue;
                Pending token = shown.get(dialog.id);
                if (token != null) visible.add(token);
            }
        }
        writeTracked(account, owner, session, version, db -> {
            if (shown == null || !shown.belongsTo(account, owner, session) || !isVisible(account, owner, session)) return false;
            if (peerId != 0 && visible.isEmpty()) return false;
            try (SQLiteStatement update = db.compileStatement(UPDATE_SEEN)) {
                for (Pending token : visible) {
                    update.bindLong(5, token.messageId);
                    advanceResolved(update, owner, token.peerId, token.messageId);
                }
                return true;
            }
        }, true, false, completion);
    }

    private static void advanceResolved(SQLiteStatement statement, long owner, long peerId, int messageId) {
        statement.bindLong(1, messageId);
        statement.bindLong(2, owner);
        statement.bindLong(3, peerId);
        statement.bindLong(4, messageId);
        statement.executeUpdateDelete();
    }

    private interface TrackedWrite {
        boolean run(SQLiteDatabase db);
    }

    private static void writeTracked(int account, long owner, long session, long version, TrackedWrite write,
            boolean publish, boolean initialized,
            Utilities.Callback<Boolean> completion) {
        writeOwner(account, owner, session, version, write, publish, initialized, completion, true);
    }

    private static void writeOwner(int account, long owner, long session, long version, TrackedWrite write,
            boolean publish, boolean initialized, Utilities.Callback<Boolean> completion, boolean requireTracking) {
        Storage.QUEUE.execute(() -> {
            boolean result = false;
            try {
                if (requireTracking ? isTrackingVersion(account, owner, session, version) : sameSession(account, owner, session)) {
                    SQLiteDatabase db = Storage.db();
                    db.beginTransaction();
                    try {
                        result = write.run(db) && (requireTracking ? isTrackingVersion(account, owner, session, version)
                                : sameSession(account, owner, session));
                        if (result) db.setTransactionSuccessful();
                    } finally {
                        db.endTransaction();
                    }
                    if (result && initialized) {
                        SharedPreferences prefs = WegramLocal.settings("chat_behavior", owner);
                        UserConfig.getInstance(account).runForLocalDataSession(owner, session, () -> {
                            if (!isTrackingVersion(account, owner, session, version)) return false;
                            if (prefs.getBoolean(RECONCILE, false)) prefs.edit().remove(RECONCILE).apply();
                            return true;
                        });
                    }
                    if (result && publish) queueVisibleReload(account, owner, session);
                }
            } catch (RuntimeException error) {
                result = false;
                FileLog.e(error);
            }
            boolean saved = result;
            if (completion != null) AndroidUtilities.runOnUIThread(() -> {
                completion.run(saved && isTrackingVersion(account, owner, session, version));
            });
        });
    }

    // State mutations already run on the single storage worker. Read the pending index
    // once after an accumulated burst, then publish the newest snapshot to the UI.
    private static boolean visibleReloadQueued;
    private static Runnable pendingVisibleReload;

    private static void queueVisibleReload(int account, long owner, long session) {
        if (!isVisible(account, owner, session)) {
            return;
        }
        pendingVisibleReload = () -> reloadVisible(account, owner, session);
        if (visibleReloadQueued) {
            return;
        }
        visibleReloadQueued = true;
        Storage.QUEUE.execute(() -> {
            Runnable reload = pendingVisibleReload;
            pendingVisibleReload = null;
            visibleReloadQueued = false;
            if (reload != null) {
                reload.run();
            }
        });
    }

    private static void forgetSnapshot(long owner) {
        Snapshot old = visibleSnapshot.get();
        if (old != null && old.owner == owner) visibleSnapshot.compareAndSet(old, null);
    }

    static void clearDeletedOwnerAsync(long owner, Utilities.Callback<Boolean> completion) {
        Storage.QUEUE.execute(() -> {
            boolean result = false;
            try {
                if (owner > 0 && !ApplicationLoader.applicationContext.getDatabasePath("wegram_unreplied.db").exists()) {
                    result = true;
                } else if (owner > 0) {
                    SQLiteDatabase db = Storage.db();
                    db.beginTransaction();
                    try {
                        String[] args = {Long.toString(owner)};
                        db.delete("unreplied_peer", "owner_id = ?", args);
                        db.delete("unreplied_initialized", "owner_id = ?", args);
                        db.delete("unreplied_outgoing", "owner_id = ?", args);
                        db.setTransactionSuccessful();
                        result = true;
                    } finally {
                        db.endTransaction();
                    }
                }
                if (result) forgetSnapshot(owner);
            } catch (RuntimeException error) {
                result = false;
                FileLog.e(error);
            }
            boolean cleared = result;
            Utilities.globalQueue.postRunnable(() -> completion.run(cleared));
        });
    }
}
