#!/usr/bin/env python3
"""Run the storage guards extracted from MessagesStorage against an isolated SQLite database."""

import argparse
from pathlib import Path
import sqlite3
import subprocess
import tempfile


def block(source, signature):
    start = source.index(signature)
    depth = 0
    for i in range(source.index("{", start), len(source)):
        if source[i] == "{":
            depth += 1
        elif source[i] == "}":
            depth -= 1
            if not depth:
                return source[start:i + 1]
    raise ValueError(signature)


def extract(source):
    methods = [
        "static final class PrivateChatProtectionInboxEntry",
        "private boolean canAccessPrivateChatProtectionInbox(",
        "private static long privateChatProtectionInboxPeer(",
        "private Integer readDeletedPrivateDialogHistoryBound(",
        "private boolean hasUnsentPrivateMessages(",
        "PrivateChatProtectionInboxEntry readMassSpamEntry(",
        "private boolean hasCompletePrivateHistory(",
        "private boolean hasPrivateDraftOrScheduledMessage(",
        "boolean canDeleteMassSpamDialog(",
        "private boolean hasRemainingPrivateHistory(",
        "boolean massSpamDialogGone(",
        "private boolean canClearEmptyMassSpamDialog(",
        "void removeEmptyMassSpamDialog(",
    ]
    delete = block(source, "private void deleteDialog(long did, int messagesOnly, long expectedOwner")
    # Execute the actual preconditions. Substitute only the native work after the guard.
    guarded = delete[delete.index("if (messagesOnly == 3)"):delete.index('database.executeFast("SAVEPOINT')]
    assert delete.index("RELEASE wegram_deleted_dialog") < delete.index("onMassMessagesRemoved(")
    assert "did, null)" in delete
    native = block(source, "private ArrayList<Long> markMessagesAsDeletedInternal(long dialogId, ArrayList<Integer>")
    assert native.index("database.commitTransaction()") < native.index("onMassMessagesRemoved(")
    assert "withdrawnPrivate != null && !withdrawnPrivate.isEmpty()" in native
    assert "if (mode == 0 && canAccessPrivateChatProtectionInbox(" in native
    withdrawals = block(native, "if (mode == 0 && canAccessPrivateChatProtectionInbox(")
    return "\n".join(block(source, signature) for signature in methods) + FIXTURE.replace(
        "@GUARD@", guarded).replace("@WITHDRAWALS@", withdrawals)


FIXTURE = r"""
    static final class SQLiteException extends Exception {}
    static final class SQLiteCursor {
        final List<long[]> rows = new ArrayList<>();
        int row = -1;
        boolean next() { return ++row < rows.size(); }
        int intValue(int c) { return (int) longValue(c); }
        long longValue(int c) { return rows.get(row)[c]; }
        void dispose() {}
        interface Decoder<T> { T decode(long value); }
        <T> T tlObjectValue(int c, Decoder<T> decoder, boolean fail) { return decoder.decode(longValue(c)); }
    }
    // Python supplies a real in-memory SQLite connection. Only integers cross the test bridge.
    static final class Database {
        final Scanner input = new Scanner(System.in);
        SQLiteCursor queryFinalized(String sql, Object... args) throws SQLiteException {
            System.out.print(sql);
            for (Object arg : args) System.out.print("\t" + arg);
            System.out.println();
            SQLiteCursor cursor = new SQLiteCursor();
            for (String s; !(s = input.nextLine()).equals("."); ) {
                if (s.equals("error")) throw new SQLiteException();
                cursor.rows.add(Arrays.stream(s.split("\t")).mapToLong(Long::parseLong).toArray());
            }
            return cursor;
        }
        void exec(String sql) {
            try { queryFinalized(sql); } catch (SQLiteException e) { throw new AssertionError(sql); }
        }
    }
    final Database database = new Database();
    Thread storageQueue = Thread.currentThread();
    int currentAccount = 28;
    long login = 33;
    StorageTest getUserConfig() { return this; }
    long getLocalDataSession(long owner) { return owner == 7000000001L ? login : 0; }
    static boolean isOrdinaryPrivateDialog(long owner, long did) { return owner > 0 && did > 0 && did != owner; }
    static class TLRPC {
        static class TL_peerUser { long user_id; }
        static class Message {
            boolean out, from_scheduled;
            Object guestchat_via_from;
            TL_peerUser from_id, peer_id;
            int id;
            static Message TLdeserialize(long encoded) {
                Message m = new TL_message();
                m.id = (int) (encoded % 1000);
                m.peer_id = new TL_peerUser();
                m.peer_id.user_id = encoded / 1000;
                return m;
            }
        }
        static class TL_message extends Message {}
        static class User { long id; }
        static class Dialog { int top_message; Object draft; }
        static class TL_draftMessageEmpty {}
    }
    static class MessageObject { static long getDialogId(TLRPC.Message m) { return m.peer_id.user_id; } }
    static TLRPC.User readPrivateDialogUser(SQLiteCursor c, int column) {
        TLRPC.User u = new TLRPC.User(); u.id = c.longValue(column); return u.id == 0 ? null : u;
    }
    static class SharedPreferences extends HashSet<String> {}
    static class NativeAccountCache {
        static SharedPreferences drafts = new SharedPreferences();
        static NativeAccountCache get(int a) { return new NativeAccountCache(); }
        SharedPreferences preferences(String name) { return drafts; }
    }
    final Map<Long, TLRPC.Dialog> dialogs_dict = new HashMap<>();
    boolean voice, draft, sending, uploading, applied, cleaned;
    StorageTest getMessagesController() { return this; }
    StorageTest getMediaDataController() { return this; }
    StorageTest getSendMessagesHelper() { return this; }
    Object getDraftVoice(long did, int topic) { return voice ? this : null; }
    Object getOneThreadDraft(long did) { return draft ? this : null; }
    boolean isSendingMessageIdDialog(long did) { return sending; }
    boolean isUploadingMessageIdDialog(long did) { return uploading; }
    void applyAcknowledgedDeletedPrivateDialogRemoval(long did, int mid) { applied = true; }
    static class AndroidUtilities { static void runOnUIThread(Runnable r) { r.run(); } }
    static class Utilities { interface Callback<T> { void run(T result); } }
    static class UserConfig { static int selectedAccount = 28; }
    boolean isConfirmedDeletedPrivateDialogUser(long owner, long did, TLRPC.User user) { throw new AssertionError(); }
    void removeAcknowledgedProtectedHistory(long owner, long session, long did, int maxId) { throw new AssertionError(); }
    Runnable beforeStorage, beforeCallback;
    void deleteDialog(long did, int messagesOnly, long expectedOwner, long expectedSession, int maxMessageId,
                      boolean requireDeletedUser) {
        assert messagesOnly == 3 && !requireDeletedUser;
        if (beforeStorage != null) beforeStorage.run();
        SQLiteCursor cursor;
        try {
            @GUARD@
            database.exec("DELETE FROM dialogs WHERE did = " + did);
            }
        } catch (SQLiteException e) { throw new AssertionError(e); }
    }
    void checkDeletedPrivateDialogRemoved(long did, Utilities.Callback<Boolean> cb) {
        boolean gone = massSpamDialogGone(OWNER, 33, did);
        if (beforeCallback != null) beforeCallback.run();
        cb.run(gone);
    }
    static class Rows {
        long[] peers = {77, -88, OWNER};
        int size() { return peers.length; }
        long keyAt(int index) { return peers[index]; }
        ArrayList<Integer> valueAt(int index) { return new ArrayList<>(List.of(100 + index)); }
    }
    List<Integer> withdrawn(int mode, long dialogId) {
        long unrepliedOwner = OWNER, unrepliedSession = 33;
        Rows messagesByDialogs = new Rows();
        List<Integer> unknownMessages = List.of(103, -2);
        List<Integer> messages = List.of(100, -3);
        ArrayList<Integer> withdrawnPrivate = null;
        @WITHDRAWALS@
        return withdrawnPrivate;
    }
    static final long OWNER = 7000000001L;
    boolean whole(Integer... ids) { return canDeleteMassSpamDialog(OWNER, 33, 77, Set.of(ids)); }
    boolean gone() { return massSpamDialogGone(OWNER, 33, 77); }
    boolean clear() {
        applied = cleaned = false;
        removeEmptyMassSpamDialog(OWNER, 33, 77, 101, value -> cleaned = value);
        assert applied == cleaned;
        return cleaned;
    }
    void run() {
        database.exec("INSERT INTO users VALUES (77,77)");
        database.exec("INSERT INTO dialogs VALUES (77,101,0,0)");
        database.exec("INSERT INTO messages_v2 VALUES (77,100,0,0,77100),(77,101,0,0,77101),(88,101,0,0,88101)");
        assert readMassSpamEntry(OWNER,33,77,100).user.id == 77;
        assert readMassSpamEntry(OWNER,33,77,101).message.id == 101;
        assert readMassSpamEntry(OWNER,33,77,102).message == null;
        assert readMassSpamEntry(OWNER,34,77,100) == null;
        assert readMassSpamEntry(OWNER+1,33,77,100) == null;
        assert readMassSpamEntry(OWNER,33,-77,100) == null;
        database.exec("UPDATE messages_v2 SET data=88100 WHERE mid=100");
        assert readMassSpamEntry(OWNER,33,77,100).message == null;
        database.exec("UPDATE messages_v2 SET data=77100 WHERE mid=100");
        assert !whole(100,101);
        database.exec("INSERT INTO messages_holes VALUES (77,1,1)");
        assert whole(100,101) && !whole(101) && !whole(100,101,102);
        database.exec("INSERT INTO messages_holes VALUES (77,50,80)");
        assert !whole(100,101);
        database.exec("DELETE FROM messages_holes WHERE start=50");
        database.exec("UPDATE messages_v2 SET out=1 WHERE mid=100");
        assert !whole(100,101);
        database.exec("UPDATE messages_v2 SET out=0,send_state=1 WHERE mid=100");
        assert !whole(100,101);
        database.exec("UPDATE messages_v2 SET send_state=0");
        database.exec("INSERT INTO messages_v2 VALUES (77,-5,1,1,0)");
        assert !whole(100,101);
        database.exec("DELETE FROM messages_v2 WHERE mid=-5");
        NativeAccountCache.drafts.add("77");
        assert !whole(100,101);
        NativeAccountCache.drafts.clear();
        voice = true;
        assert !whole(100,101);
        voice = false;
        database.exec("INSERT INTO scheduled_messages_v2 VALUES (77)");
        assert !whole(100,101);
        database.exec("DELETE FROM scheduled_messages_v2");
        database.exec("UPDATE dialogs SET inbox_max=102");
        assert !whole(100,101);
        database.exec("UPDATE dialogs SET inbox_max=0");
        assert whole(100,101) && !clear();
        database.exec("DELETE FROM messages_v2 WHERE uid=77");
        database.exec("UPDATE dialogs SET last_mid=NULL");
        draft = true; assert !clear(); draft = false;
        uploading = true; assert !clear(); uploading = false;
        sending = true; assert !clear(); sending = false;
        TLRPC.Dialog d = new TLRPC.Dialog(); d.top_message=102; dialogs_dict.put(77L,d);
        assert !clear(); d.top_message = 101;
        beforeStorage = () -> database.exec("INSERT INTO messages_v2 VALUES (77,102,0,0,77102)");
        assert !clear() && !gone();
        database.exec("DELETE FROM messages_v2 WHERE mid=102");
        beforeStorage = () -> NativeAccountCache.drafts.add("r_77");
        assert !clear() && !gone();
        NativeAccountCache.drafts.clear();
        beforeStorage = () -> login++;
        assert !clear();
        login = 33; beforeStorage = null;
        assert !gone() && clear() && gone();
        database.exec("INSERT INTO scheduled_messages_v2 VALUES (77)");
        assert !gone();
        database.exec("DELETE FROM scheduled_messages_v2");
        database.exec("INSERT INTO dialogs VALUES (77,0,0,0)");
        beforeCallback = () -> draft = true;
        assert !clear();
        assert withdrawn(0,0).equals(List.of(103,100));
        assert withdrawn(0,77).equals(List.of(100));
        assert withdrawn(0,-77) == null && withdrawn(0,OWNER) == null && withdrawn(1,77) == null;
        login++;
        assert !gone() && !whole(100,101) && withdrawn(0,77) == null;
    }
    public static void main(String[] args) { new StorageTest().run(); }
}
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jdk", type=Path, required=True)
    args = parser.parse_args()
    source = Path(__file__).resolve().parents[2] / "TMessagesProj/src/main/java/org/telegram/messenger/MessagesStorage.java"
    with tempfile.TemporaryDirectory(prefix="wegram-mass-storage-") as tmp:
        java = Path(tmp) / "StorageTest.java"
        java.write_text("import java.util.*;\nclass StorageTest {\n" + extract(source.read_text(encoding="utf-8")),
                        encoding="utf-8")
        subprocess.run([args.jdk / "bin/javac", "-encoding", "UTF-8", "-d", tmp, java], check=True)
        db = sqlite3.connect(":memory:")
        db.executescript("""
            CREATE TABLE dialogs(did PRIMARY KEY, last_mid INTEGER, inbox_max INTEGER, outbox_max INTEGER);
            CREATE TABLE messages_v2(uid INTEGER, mid INTEGER, out INTEGER, send_state INTEGER, data INTEGER,
                                     PRIMARY KEY(mid,uid));
            CREATE TABLE users(uid INTEGER PRIMARY KEY,data INTEGER);
            CREATE TABLE messages_holes(uid INTEGER,start INTEGER,end INTEGER);
            CREATE TABLE scheduled_messages_v2(uid INTEGER);
        """)
        with subprocess.Popen([args.jdk / "bin/java", "-ea", "-cp", tmp, "StorageTest"],
                              stdin=subprocess.PIPE, stdout=subprocess.PIPE, text=True) as runner:
            for line in runner.stdout:
                sql, *values = line.rstrip("\r\n").split("\t")
                try:
                    for row in db.execute(sql, [int(v) for v in values]):
                        print(*[v or 0 for v in row], sep="\t", file=runner.stdin)
                    print(".", file=runner.stdin, flush=True)
                except sqlite3.Error:
                    print("error", file=runner.stdin, flush=True)
                    raise
            if runner.wait():
                raise SystemExit(runner.returncode)
        db.close()
    print("PASS mass-spam storage guards, login isolation, draft and send races, native withdrawal filtering")


if __name__ == "__main__":
    main()
