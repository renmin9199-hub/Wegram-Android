#!/usr/bin/env python3
"""Exercise the real channel snapshot writer on an isolated SQLite database, then reopen it."""

import argparse
from pathlib import Path
import re
import sqlite3
import threading
import subprocess
import tempfile


SOURCE = (Path(__file__).resolve().parents[2] /
          "TMessagesProj/src/main/java/org/telegram/messenger/MessagesStorage.java")


def methods(storage, name):
    starts = re.finditer(r"^    (?:public|private) [^\n(]+ " + name + r"\(", storage, re.M)
    result = [storage[m.start():storage.index("\n    }", m.end()) + 6] for m in starts]
    assert result, name
    return "\n".join(result)


def fixture(storage):
    overwrite = methods(storage, "overwriteChannel")
    source = "\n".join((overwrite, methods(storage, "putDialogsInternal"), methods(storage, "putDialogs"),
                       methods(storage, "saveChannelPts"), methods(storage, "createFirstHoles")))
    for helper in ("executeSnapshotStatement", "stepDialogWrite"):
        if helper + "(" in storage:
            source += "\n" + methods(storage, helper)
    # The previous candidate only signalled completion, including after a failed write.
    callback = "value -> completions.add(value)"
    if "Runnable onDone" in overwrite:
        callback = "() -> completions.add(102)"
    return HARNESS.replace("/*PRODUCTION*/", source).replace("/*COMPLETION*/", callback)


# Use a single FIFO and one synthetic channel. Every actual SQL statement runs
# on SQLite. Android-only UI, ancillary services and TL serialization are stubs.
HARNESS = r"""
import java.io.*;
import java.util.*;

public class SnapshotProbe {
    static final BufferedReader input = new BufferedReader(new InputStreamReader(System.in));
    static int errors, removals;
    static void keyboard(String action) { System.out.println("KEYBOARD " + action); }
    static final LocalAccountSession login = new LocalAccountSession();

    static class SQLiteException extends Exception {
        SQLiteException(String message) { super(message); }
    }
    static String sql(String statement) throws SQLiteException {
        System.out.println("SQL " + statement);
        try {
            String result = input.readLine();
            if (result == null || result.startsWith("ERROR")) throw new SQLiteException(result);
            if ("LOGOUT".equals(result)) login.current = false;
            return result;
        } catch (IOException e) {
            throw new AssertionError(e);
        }
    }
    static class SQLiteCursor {
        final String row;
        SQLiteCursor(String query) throws SQLiteException { row = sql(query); }
        boolean next() { return !row.isEmpty(); }
        int intValue(int i) { return Integer.parseInt(row.split(",")[i]); }
        void dispose() {}
    }
    static class SQLitePreparedStatement {
        final String query;
        List<String> args;
        SQLitePreparedStatement(String s) { query = s; requery(); }
        void requery() {
            int n = (int) query.chars().filter(c -> c == '?').count();
            args = new ArrayList<>(Collections.nCopies(n, "NULL"));
        }
        void bindInteger(int i, int v) { bindLong(i, v); }
        void bindLong(int i, long v) { args.set(i - 1, "" + v); }
        void bindByteBuffer(int i, NativeByteBuffer b) { args.set(i - 1, "x'01'"); }
        void bindNull(int i) { args.set(i - 1, "NULL"); }
        int step() throws SQLiteException {
            String s = query;
            for (String v : args) s = s.replaceFirst("\\?", v);
            return "BUSY".equals(sql(s)) ? -1 : 1;
        }
        SQLitePreparedStatement stepThis() throws SQLiteException { step(); return this; }
        void dispose() {}
    }
    static class DB {
        boolean txn;
        void beginTransaction() throws SQLiteException {
            if (txn) commitTransaction();
            txn = true;
            sql("BEGIN");
        }
        void commitTransaction() {
            if (!txn) return;
            txn = false;
            try { sql("COMMIT"); } catch (SQLiteException e) { throw new AssertionError(e); }
        }
        SQLiteCursor queryFinalized(String s, Object... args) throws SQLiteException {
            for (Object a : args) s = s.replaceFirst("\\?", a.toString());
            return new SQLiteCursor(s);
        }
        SQLitePreparedStatement executeFast(String s) { return new SQLitePreparedStatement(s); }
    }

    static class NativeByteBuffer { NativeByteBuffer(int n) {} void reuse() {} }
    static class TLRPC {
        static int MESSAGE_FLAG_HAS_VIEWS = 1;
        static class Serializable {
            int getObjectSize() { return 1; }
            void serializeToStream(NativeByteBuffer b) {}
        }
        static class Peer { long channel_id = 7; }
        static class Message extends Serializable {
            int date, id, send_state, flags, views, stickerVerified, forwards, ttl_period;
            boolean from_scheduled, mentioned;
            long dialog_id = -7, grouped_id;
            Serializable replies;
            Reply reply_to;
            Object media;
        }
        static class Reply { int reply_to_top_id, reply_to_msg_id, story_id; }
        static class Poll { long id; }
        static class TL_messageMediaPoll { Poll poll; }
        static class Settings { int mute_until; }
        static class Dialog {
            long id;
            Peer peer = new Peer();
            int flags, pinnedNum, last_message_date, unread_count, top_message, read_inbox_max_id;
            int read_outbox_max_id, unread_mentions_count, pts, folder_id, unread_reactions_count;
            int ttl_period, unread_poll_votes_count;
            Settings notify_settings;
            boolean pinned, unread_mark, view_forum_as_messages;
        }
        static class TL_dialogFolder extends Dialog { Serializable folder; }
        static class TL_dialogCommunity extends Dialog {}
        static class messages_Dialogs {
            List<Object> chats = new ArrayList<>(), users = new ArrayList<>();
            List<Message> messages = new ArrayList<>();
            List<Dialog> dialogs = new ArrayList<>();
        }
        static class TL_messages_dialogs extends messages_Dialogs {}
        static class TL_updates_channelDifferenceTooLong extends messages_Dialogs { Dialog dialog; }
    }
    static class Utilities { interface Callback<T> { void run(T value); } }
    static class LocalAccountSession {
        boolean current = true;
        int slot;
        int account() { return slot; }
        boolean isCurrent() { return current; }
    }
    static class DialogObject {
        static void initDialog(TLRPC.Dialog d) { if (d.id == 0) d.id = -d.peer.channel_id; }
        static long getPeerDialogId(TLRPC.Peer peer) { return -peer.channel_id; }
    }
    static class LongSparseArray<V> extends HashMap<Long, V> { LongSparseArray(int n) { super(n); } }
    static class MessageObject {
        static long getDialogId(TLRPC.Message m) { return m.dialog_id; }
        static int getTopicId(int a, TLRPC.Message m, int f) { return 0; }
        static long getChannelId(TLRPC.Message m) { return -m.dialog_id; }
        static boolean isOut(TLRPC.Message m) { return false; }
        static void normalizeFlags(TLRPC.Message m) {}
        static int getUnreadFlags(TLRPC.Message m) { return 0; }
    }
    static class TopicKey { static TopicKey of(long id, int t) { return null; } }
    static class MediaDataController {
        static final int MEDIA_TYPES_COUNT = 9;
        static boolean canAddMessageToMedia(TLRPC.Message m) { return false; }
        static int getMediaType(TLRPC.Message m) { return 0; }
        void putBotKeyboard(TopicKey k, TLRPC.Message m) { keyboard("put-" + m.id); }
        void clearBotKeyboard(long did) { keyboard("clear"); }
    }
    static class NotificationCenter {
        static int removeAllMessagesFromDialog;
        void postNotificationName(Object... v) { removals++; }
    }
    static class AndroidUtilities { static void runOnUIThread(Runnable r) { r.run(); } }
    static class Queue extends ArrayDeque<Runnable> { void postRunnable(Runnable r) { add(r); } }

    final DB database = new DB();
    final Queue storageQueue = new Queue();
    final Map<Long, Object> unknownDialogsIds = new HashMap<>();
    int currentAccount;
    void checkSQLException(Exception e) { errors++; }
    void loadUnreadMessages() {}
    void fixUnsupportedMedia(TLRPC.Message m) {}
    int getForumTypeFlags(long id) { return 0; }
    boolean isValidKeyboardToSave(TLRPC.Message m) { return m.date == 102; }
    void putUsersInternal(List<Object> u) {}
    void putChatsInternal(List<Object> c) {}
    void resetAllUnreadCounters(boolean b) {}
    MediaDataController getMediaDataController() { return new MediaDataController(); }
    NotificationCenter getNotificationCenter() { return new NotificationCenter(); }
    SnapshotProbe getMessagesController() { return this; }
    SnapshotProbe getTopicsController() { return this; }
    void reloadTopics(long id) {}
    void didAddedNewTask(Object... o) {}
    void generateJoinMessage(Object... o) {}
    void checkChatInviter(Object... o) {}
    void closeHolesInTable(Object... o) {}
    void closeHolesInMedia(Object... o) {}
    void updateDialogsWithDeletedMessages(Object... o) {}

    /*PRODUCTION*/

    TLRPC.TL_updates_channelDifferenceTooLong snapshot(int pts) {
        TLRPC.TL_updates_channelDifferenceTooLong snapshot = new TLRPC.TL_updates_channelDifferenceTooLong();
        TLRPC.Dialog d = snapshot.dialog = new TLRPC.Dialog();
        d.pts = pts;
        d.pinned = pts == 103;
        d.id = -7;
        d.top_message = 400 + pts;
        snapshot.dialogs.add(d);
        TLRPC.Message message = new TLRPC.Message();
        message.id = d.top_message;
        message.date = pts;
        snapshot.messages.add(message);
        return snapshot;
    }

    void run(String scenario) {
        List<Integer> completions = new ArrayList<>();
        putDialogs(snapshot(101), 0);
        storageQueue.remove().run();
        // A getPeerDialogs reply can already be queued while stageQueue still sees 101.
        if ("overtaken".equals(scenario)) putDialogs(snapshot(103), 2);
        System.out.println("QUEUED");
        TLRPC.TL_updates_channelDifferenceTooLong difference = snapshot(102);
        if ("wrong-slot".equals(scenario)) login.slot = 1;
        if ("missing".equals(scenario)) difference.dialog = null;
        if ("wrong-channel".equals(scenario)) difference.dialog.peer.channel_id = 8;
        if ("no-progress".equals(scenario)) difference.dialog.pts = 0;
        overwriteChannel(login, 7, difference, 0, /*COMPLETION*/);
        if ("late-save".equals(scenario)) saveChannelPts(7, 101);
        if ("overtaken".equals(scenario)) storageQueue.remove().run();
        System.out.println("PREWRITE");
        if ("logout".equals(scenario)) login.current = false;
        while (!storageQueue.isEmpty()) storageQueue.remove().run();
        System.out.println("RESULT " + errors + " " + removals + " " + completions);
    }

    public static void main(String[] args) {
        for (String scenario : args) {
            login.current = true;
            login.slot = errors = removals = 0;
            new SnapshotProbe().run(scenario);
        }
    }
}
"""


def sample(db):
    pts, pin = db.execute("SELECT pts, pinned FROM dialogs WHERE did=-7").fetchone()
    mids = tuple(x[0] for x in db.execute("SELECT mid FROM messages_v2 WHERE uid=-7 ORDER BY mid"))
    return pts, pin, mids


# JNI step() signals SQLITE_BUSY with -1. No SQL executes at this boundary.
BUSY = {
    "busy-open": "SAVEPOINT ",
    "busy-delete": "DELETE FROM messages_v2 ",
    "busy-message": "REPLACE INTO messages_v2 ",
    "busy-hole": "REPLACE INTO media_holes_v2 ",
    "busy-dialog": "REPLACE INTO dialogs ",
    "busy-release": "RELEASE ",
}


def exercise(proc, scenario, db_file, schema):
    db = sqlite3.connect(db_file, isolation_level=None)
    keyboard = []
    injected = False
    deleted = False
    before = result = queued = None
    try:
        for table in schema:
            db.execute(table)
        db.execute("INSERT INTO messages_v2(mid, uid) VALUES (800, -8)")
        db.execute("INSERT INTO topics(did, topic_id) VALUES (-7, 55)")
        for raw in proc.stdout:
            line = raw.strip()
            if line == "QUEUED":
                queued = sample(db)
                db.execute("UPDATE dialogs SET pinned=3 WHERE did=-7")
            elif line == "PREWRITE":
                before = sample(db)
                prior_holes = db.execute("SELECT end FROM messages_holes WHERE uid=-7").fetchall()
                if scenario.startswith("abort-"):
                    table = scenario.split("-")[1]
                    db.execute("CREATE TRIGGER abort_sim BEFORE INSERT ON " + table +
                               " BEGIN SELECT RAISE(ABORT, 'simulated write error'); END")
            elif line.startswith("KEYBOARD "):
                keyboard.append((line[9:], db.in_transaction))
            elif line.startswith("SQL "):
                query = line[4:]
                deleted |= query.startswith("DELETE FROM")
                if before and not injected and scenario in BUSY and query.startswith(BUSY[scenario]):
                    print("BUSY", file=proc.stdin, flush=True)
                    injected = True
                    continue
                try:
                    row = db.execute(query).fetchone()
                    answer = "" if row is None else ",".join(str(v or 0) for v in row)
                    if scenario == "logout-mid" and before and query.startswith("REPLACE INTO messages_v2"):
                        answer = "LOGOUT"
                        injected = True
                except sqlite3.DatabaseError as exc:
                    if str(exc) != "simulated write error":
                        raise
                    answer = "ERROR " + str(exc)
                    injected = True
                print(answer, file=proc.stdin, flush=True)
            elif line.startswith("RESULT "):
                result = line
                break
            else:
                raise AssertionError(line)
        assert result and before and not db.in_transaction, (scenario, result, before)
    finally:
        db.close()

    # A new connection sees the durable cursor and rows, including on both
    # sides of the injected failure between wiping and rebuilding the dialog.
    db = sqlite3.connect(db_file)
    try:
        after = sample(db)
        topics = db.execute("SELECT count(*) FROM topics WHERE did=-7").fetchone()[0]
        holes = db.execute("SELECT end FROM messages_holes WHERE uid=-7").fetchall()
        media_holes = db.execute("SELECT end FROM media_holes_v2 WHERE uid=-7").fetchall()
        assert db.execute("SELECT mid FROM messages_v2 WHERE uid=-8").fetchall() == [(800,)]
    finally:
        db.close()

    assert queued == (101, 0, (501,)), queued
    success = scenario in ("normal", "late-save")
    expired = scenario in ("logout", "logout-mid", "wrong-slot")
    if scenario == "overtaken":
        assert before == (103, 3, (501, 503)), before
    else:
        assert before == (101, 3, (501,)), before
    failed = scenario.startswith("abort-") or scenario in BUSY
    interrupted = scenario == "logout-mid"
    assert injected == (failed or interrupted), (scenario, "injection")
    expected = (102, 3, (502,)) if success else before
    assert after == expected, (scenario, "reopened database", after, "expected", expected)
    assert topics == int(not success), (scenario, "topics", topics)
    assert holes == ([(502,)] if success else prior_holes), (scenario, holes)
    assert media_holes == holes * 9, (scenario, media_holes)
    wiped = success or interrupted or (failed and scenario != "busy-open")
    assert deleted == wiped, (scenario, "unexpected DELETE", deleted)
    actions = [("clear", False), ("put-502", False)] if success else []
    assert keyboard == actions, (scenario, keyboard)
    callback = "[]" if expired else "[102]" if success else "[103]" if scenario == "overtaken" else "[0]"
    assert result == f"RESULT {int(failed)} {int(success)} {callback}", (scenario, result)
    print("PASS", scenario, "reopened", after, "callback", callback)


def run(args, storage):
    names = {"dialogs", "dialog_settings", "messages_v2", "media_v4", "messages_holes", "media_holes_v2"}
    names.update(re.findall(r"(?:DELETE FROM|UPDATE) (\w+)", methods(storage, "overwriteChannel")))
    ddl = {name: sql for sql, name in re.findall(r'database.executeFast\("(CREATE TABLE (\w+)\([^"]+)"\)', storage)}
    schema = [ddl[name] for name in sorted(names)]
    scenarios = ["normal", "overtaken", "abort-messages_v2", "abort-dialogs", "late-save",
                 "missing", "wrong-channel", "no-progress", "logout", "logout-mid", "wrong-slot", *BUSY]
    with tempfile.TemporaryDirectory(prefix="channel-snapshot-") as tmp:
        src = Path(tmp) / "SnapshotProbe.java"
        src.write_text(fixture(storage), encoding="utf-8")
        subprocess.run([args.javac, "-encoding", "UTF-8", "-d", tmp, src], check=True, timeout=60)
        failures = []
        with subprocess.Popen([args.java, "-cp", tmp, "SnapshotProbe", *scenarios],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as proc:
            timer = threading.Timer(45, proc.kill)
            timer.start()
            try:
                for scenario in scenarios:
                    try:
                        exercise(proc, scenario, Path(tmp) / (scenario + ".db"), schema)
                    except AssertionError as exc:
                        if proc.poll() is not None and proc.returncode:
                            raise
                        failures.append((scenario, str(exc)))
                assert proc.wait(timeout=10) == 0
            finally:
                timer.cancel()
                if proc.poll() is None:
                    proc.kill()
        if failures:
            raise AssertionError(failures)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--java", default="java")
    parser.add_argument("--javac", default="javac")
    parser.add_argument("--jdk", type=Path)
    options = parser.parse_args()
    if options.jdk:
        options.java = options.jdk / "bin/java"
        options.javac = options.jdk / "bin/javac"
    run(options, SOURCE.read_text(encoding="utf-8"))
