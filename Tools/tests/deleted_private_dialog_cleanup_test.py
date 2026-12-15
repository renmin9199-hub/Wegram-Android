#!/usr/bin/env python3
"""Exercise deleted-account cleanup's production SQL, eligibility, and deletion flow on the host."""

import argparse
import json
from pathlib import Path
import re
from runpy import run_path
import sqlite3
import subprocess
import tempfile

TEST_DIRECTORY = Path(__file__).resolve().parent
MESSENGER = TEST_DIRECTORY.parents[1] / "TMessagesProj/src/main/java/org/telegram/messenger"
java_block = run_path(str(TEST_DIRECTORY / "private_chat_protection_scan_test.py"))["java_block"]


def source(name):
    return (MESSENGER / f"{name}.java").read_text(encoding="utf-8")


def check_scan_query(storage):
    scanner = java_block(storage, "private void scanDeletedPrivateDialogsPage(")
    query = scanner.split("scanDatabase.queryFinalized(", 1)[1].split(", after, pageSize)", 1)[0]
    sql = "".join(json.loads(literal) for literal in re.findall(r'"(?:\\.|[^"\\])*"', query))
    with sqlite3.connect(":memory:") as db:
        db.executescript("CREATE TABLE dialogs(did INTEGER PRIMARY KEY, folder_id INTEGER);"
                         "CREATE TABLE users(uid INTEGER PRIMARY KEY, data TEXT);")
        db.executemany("INSERT INTO dialogs VALUES (?, ?)", ((uid, uid % 2) for uid in range(1, 131)))
        db.executemany("INSERT INTO users VALUES (?, ?)", [(1, "archived"), (2, "unarchived")])
        first = db.execute(sql, (0, 128)).fetchall()
        assert first == [(1, "archived"), (2, "unarchived")] + [(uid, None) for uid in range(3, 129)]
        assert db.execute(sql, (first[-1][0], 128)).fetchall() == [(129, None), (130, None)]


FIXTURE = """
import java.util.*;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.function.BooleanSupplier;
import java.util.stream.LongStream;

public final class DeletedDialogCleanupFixture {
    __PRODUCTION_CLEANUP__

    static final class DialogObject { __DIALOG_PREDICATES__ }
    static final class UserObject { __USER_PREDICATES__ }
    static class TLObject {}
    static final class TLRPC {
        static class User { long id, access_hash; boolean deleted, min, self, support; }
        static final class TL_userEmpty extends User {}
        static final class TL_userSelf_old3 extends User {}
        static class InputPeer { long user_id; }
        static final class TL_inputPeerUser extends InputPeer {}
        static final class TL_messages_deleteHistory extends TLObject {
            InputPeer peer; int max_id; boolean just_clear, revoke;
        }
        static final class TL_messages_affectedHistory extends TLObject {
            int pts, pts_count, offset;
        }
        static final class Dialog { int top_message, read_inbox_max_id, read_outbox_max_id; }
        static final class TL_error {
            final int code;
            TL_error(int code) { this.code = code; }
        }
    }
    static final class UserConfig {
        static int selectedAccount;
        static final UserConfig[] slots = {new UserConfig(1), new UserConfig(2)};
        long owner, session;
        UserConfig(long owner) { this.owner = owner; }
        static boolean isAccountActivated(int account) { return account >= 0 && account < slots.length; }
        static UserConfig getInstance(int account) { return slots[account]; }
        long getClientUserId() { return owner; }
        long getLocalDataSession(long uid) { return uid == owner ? session : 0; }
    }
    static final class ApplicationLoader {
        static boolean foreground, online;
        static boolean isAccountScreenVisible() { return foreground; }
        static boolean isNetworkOnline() { return online; }
    }
    record Task(Runnable run, long deadline) {}
    static final class AndroidUtilities {
        static final List<Task> tasks = new ArrayList<>();
        static void runOnUIThread(Runnable run) { runOnUIThread(run, 0); }
        static void runOnUIThread(Runnable run, long delay) { tasks.add(new Task(run, now + delay)); }
        static void cancelRunOnUIThread(Runnable run) { tasks.removeIf(task -> task.run == run); }
    }
    static final class Utilities {
        interface Callback<T> { void run(T value); }
        static final class Queue { void postRunnable(Runnable run) { AndroidUtilities.runOnUIThread(run); } }
        static final Queue globalQueue = new Queue();
    }
    static final class WegramLocal {
        static long receiptOwner;
        static Set<String> unfinished;
        static int count;
        static WegramLocal settings(String key, long owner) { receiptOwner = owner; return new WegramLocal(); }
        WegramLocal edit() { return this; }
        WegramLocal putStringSet(String key, Set<String> value) { unfinished = value; return this; }
        WegramLocal putInt(String key, int value) { count = value; return this; }
        void apply() {}
    }
    static final class MessagesController {
        static final MessagesController[] slots = {new MessagesController(), new MessagesController()};
        final Map<Long, TLRPC.User> cached = new HashMap<>();
        final TLRPC.Dialog dialog = new TLRPC.Dialog();
        final List<Integer> points = new ArrayList<>();
        int applied;
        static MessagesController getInstance(int account) { return slots[account]; }
        TLRPC.User getUser(long uid) { return cached.get(uid); }
        TLRPC.Dialog getDialog(long uid) { return dialog; }
        static TLRPC.InputPeer getInputPeer(TLRPC.User user) {
            var peer = new TLRPC.TL_inputPeerUser();
            peer.user_id = user.id;
            return peer;
        }
        void processNewDifferenceParams(int seq, int pts, int date, int count) { points.add(pts); }
        void applyAcknowledgedDeletedPrivateDialogRemoval(long uid, int max) { applied++; }
        __CONTROLLER_METHODS__
    }
    static final class MessagesStorage {
        record DeletedPrivateDialogsScan() {}
        static final MessagesStorage[] slots = {new MessagesStorage(0), new MessagesStorage(1)};
        final int account;
        final Map<Long, TLRPC.User> users = new HashMap<>();
        int storedMax, deletes, lastDeleteMax;
        MessagesStorage(int account) { this.account = account; }
        static MessagesStorage getInstance(int account) { return slots[account]; }
        void scanDeletedPrivateDialogs(long owner, Utilities.Callback<DeletedPrivateDialogsScan> callback) {
            throw new AssertionError("the scan query is exercised by the SQLite fixture");
        }
        void loadDeletedPrivateDialogUser(long owner, long peer, Utilities.Callback<TLRPC.User> callback) {
            AndroidUtilities.runOnUIThread(() -> callback.run(users.get(peer)));
        }
        void getDeletedPrivateDialogHistoryBound(long owner, long peer, Utilities.Callback<Integer> callback) {
            AndroidUtilities.runOnUIThread(() -> callback.run(storedMax));
        }
        void deleteAcknowledgedPrivateDialogIfUnchanged(long owner, long session, long peer, int max) {
            check(UserConfig.slots[account].owner == owner && UserConfig.slots[account].session == session,
                    "local deletion gets the matching owner and session");
            users.remove(peer);
            lastDeleteMax = max;
            deletes++;
        }
        void checkDeletedPrivateDialogRemoved(long peer, Utilities.Callback<Boolean> callback) {
            AndroidUtilities.runOnUIThread(() -> callback.run(!users.containsKey(peer)));
        }
        __STORAGE_PREDICATES__
    }
    interface Answer { void reply(TLObject response, TLRPC.TL_error error); }
    record Request(int id, TLRPC.TL_messages_deleteHistory packet, Answer answer) {
        void acknowledge(int offset, int pts) {
            var response = new TLRPC.TL_messages_affectedHistory();
            response.offset = offset;
            response.pts = pts;
            response.pts_count = 1;
            answer.reply(response, null);
        }
        void fail(int code) { answer.reply(null, new TLRPC.TL_error(code)); }
    }
    static final class ConnectionsManager {
        static final int RequestFlagInvokeAfter = 1, RequestFlagFailOnServerErrors = 2, RequestFlagDoNotWaitFloodWait = 4;
        static final ConnectionsManager[] slots = {new ConnectionsManager(), new ConnectionsManager()};
        final List<Request> requests = new ArrayList<>();
        final List<Integer> cancelled = new ArrayList<>();
        static ConnectionsManager getInstance(int account) { return slots[account]; }
        int sendRequest(TLRPC.TL_messages_deleteHistory packet, Answer answer, int flags) {
            check(flags == (RequestFlagInvokeAfter | RequestFlagFailOnServerErrors | RequestFlagDoNotWaitFloodWait),
                    "native queue ordering, server errors and flood-wait outcomes are retained");
            int id = requests.size() + 1;
            requests.add(new Request(id, packet, answer));
            return id;
        }
        void cancelRequest(int id, boolean notifyServer) { cancelled.add(id); }
    }

    static final long PEER = 77;
    static final MessagesStorage LOCAL = MessagesStorage.slots[0];
    static final MessagesController CONTROLLER = MessagesController.slots[0];
    static final ConnectionsManager NETWORK = ConnectionsManager.slots[0];
    static final List<WegramDeletedDialogsCleanup.Result> results = new ArrayList<>();
    static long now;
    static int checks;

    static void check(boolean test, String label) {
        if (!test) throw new AssertionError(label);
        checks++;
    }
    static void advance(long by) {
        long end = now + by;
        for (;;) {
            Task task = AndroidUtilities.tasks.stream().filter(item -> item.deadline <= end)
                    .min(Comparator.comparingLong(Task::deadline)).orElse(null);
            if (task == null) break;
            AndroidUtilities.tasks.remove(task);
            now = task.deadline;
            task.run.run();
        }
        now = end;
    }
    static TLRPC.User deleted(long id) {
        var user = new TLRPC.User();
        user.id = id;
        user.deleted = true;
        user.access_hash = 55;
        return user;
    }
    static void reset() {
        now = 0;
        AndroidUtilities.tasks.clear();
        UserConfig.selectedAccount = 0;
        for (int account = 0; account < UserConfig.slots.length; account++) {
            UserConfig.slots[account].session++;
            var storage = MessagesStorage.slots[account];
            storage.users.clear();
            storage.users.put(PEER, deleted(PEER));
            storage.deletes = 0;
            storage.storedMax = 25;
            storage.lastDeleteMax = 0;
            var controller = MessagesController.slots[account];
            controller.cached.clear();
            controller.points.clear();
            controller.dialog.top_message = 27;
            controller.applied = 0;
            ConnectionsManager.slots[account].requests.clear();
            ConnectionsManager.slots[account].cancelled.clear();
        }
        results.clear();
        ApplicationLoader.online = ApplicationLoader.foreground = true;
    }
    static WegramDeletedDialogsCleanup open() { return WegramDeletedDialogsCleanup.forCurrentAccount(0); }
    static void start() {
        open().remove(PEER, () -> true, results::add);
        advance(0);
    }
    static void expect(WegramDeletedDialogsCleanup.Result result, String label) {
        check(results.equals(List.of(result)), label);
    }
    static void checkEligibility() {
        check(MessagesStorage.isConfirmedDeletedPrivateDialogUser(1, PEER, deleted(PEER)), "explicit deleted flag");
        for (long id : new long[]{-30, 1, 333000, UserObject.REPLY_BOT, UserObject.ANONYMOUS, UserObject.VERIFY,
                UserObject.OAUTH, 4244000, DialogObject.makeEncryptedDialogId(1), DialogObject.makeFolderDialogId(1)}) {
            check(!MessagesStorage.isConfirmedDeletedPrivateDialogUser(1, id, deleted(id)), "excluded peer " + id);
        }
        var regular = deleted(PEER);
        regular.deleted = false;
        var partial = deleted(PEER);
        partial.min = true;
        var empty = new TLRPC.TL_userEmpty();
        empty.id = PEER;
        empty.deleted = true;
        for (TLRPC.User user : Arrays.asList(regular, partial, empty, deleted(PEER + 1), null)) {
            check(!MessagesStorage.isConfirmedDeletedPrivateDialogUser(1, PEER, user), "unconfirmed user skipped");
        }
    }
    public static void main(String[] args) {
        checkEligibility();
        reset();
        check(WegramDeletedDialogsCleanup.forCurrentAccount(1) == null, "other logged-in account cannot be targeted");
        start();
        var first = NETWORK.requests.getFirst();
        check(first.packet.peer.user_id == PEER && first.packet.max_id == 27
                && !first.packet.just_clear && !first.packet.revoke, "bounded single-sided native request");
        first.acknowledge(1, 10);
        first.acknowledge(1, 10);
        advance(0);
        check(LOCAL.deletes == 0 && results.isEmpty() && NETWORK.requests.size() == 1,
                "remaining server pages defer local removal; duplicate callback does not queue a duplicate page");
        advance(WegramDeletedDialogsCleanup.PAGE_DELAY_MS);
        check(NETWORK.requests.size() == 2 && NETWORK.requests.getLast().packet.max_id == 27,
                "continuation keeps the original history limit");
        NETWORK.requests.getLast().acknowledge(0, 11);
        advance(0);
        expect(WegramDeletedDialogsCleanup.Result.REMOVED, "only acknowledged cleanup is removed");
        check(LOCAL.deletes == 1 && LOCAL.lastDeleteMax == 27 && CONTROLLER.applied == 1
                && CONTROLLER.points.equals(List.of(10, 11)), "local and native difference signals applied exactly once");
        check(MessagesStorage.slots[1].users.containsKey(PEER) && ConnectionsManager.slots[1].requests.isEmpty(),
                "same peer remains untouched on another account");

        reset();
        var stale = deleted(PEER);
        stale.deleted = false;
        CONTROLLER.cached.put(PEER, stale);
        start();
        expect(WegramDeletedDialogsCleanup.Result.NOT_CONFIRMED, "current normal user overrides deleted database row");
        check(NETWORK.requests.isEmpty(), "unconfirmed dialog generates no destructive request");

        reset();
        start();
        LOCAL.storedMax = 28;
        NETWORK.requests.getFirst().acknowledge(0, 20);
        advance(0);
        expect(WegramDeletedDialogsCleanup.Result.RETRY, "newer history is preserved");
        check(LOCAL.deletes == 0 && LOCAL.users.containsKey(PEER), "a bounded old completion cannot delete newer data");

        reset();
        start();
        UserConfig.selectedAccount = 1;
        NETWORK.requests.getFirst().acknowledge(0, 30);
        advance(0);
        expect(WegramDeletedDialogsCleanup.Result.STOP, "switching account stops queued cleanup");
        check(LOCAL.deletes == 0 && MessagesStorage.slots[1].users.containsKey(PEER), "no deletion after account switch");

        reset();
        start();
        UserConfig.slots[0].session++;
        NETWORK.requests.getFirst().acknowledge(0, 31);
        advance(0);
        expect(WegramDeletedDialogsCleanup.Result.STOP, "obsolete login cannot continue cleanup");
        check(LOCAL.deletes == 0 && CONTROLLER.points.isEmpty(), "stale callback cannot affect replacement login");

        reset();
        ApplicationLoader.online = false;
        start();
        check(NETWORK.requests.size()==1 && LOCAL.deletes==0, "ongoing batch lets transport recover before local deletion");
        ApplicationLoader.online = true;
        NETWORK.requests.getFirst().acknowledge(0, 32);
        advance(0);
        expect(WegramDeletedDialogsCleanup.Result.REMOVED, "switching networks can complete after an acknowledgement");

        for (int code : new int[]{500, 420}) {
            reset();
            start();
            NETWORK.requests.getFirst().fail(code);
            advance(0);
            expect(code == 500 ? WegramDeletedDialogsCleanup.Result.RETRY : WegramDeletedDialogsCleanup.Result.STOP,
                    "server error does not count as successful: " + code);
            check(LOCAL.deletes == 0, "unacknowledged deletion never removes the chat");
        }

        reset();
        start();
        var timedOut = NETWORK.requests.getFirst();
        advance(WegramDeletedDialogsCleanup.REQUEST_DEADLINE_MS);
        expect(WegramDeletedDialogsCleanup.Result.STOP, "timeout reports a resumable outcome");
        check(NETWORK.cancelled.equals(List.of(timedOut.id)), "timeout cancels the in-flight request");
        timedOut.acknowledge(0, 50);
        advance(0);
        expect(WegramDeletedDialogsCleanup.Result.STOP, "late reply does not change the reported outcome");
        check(LOCAL.deletes == 0, "late reply cannot delete the local chat");

        reset();
        open().rememberUnfinished(LongStream.range(1, 301).boxed().toList());
        advance(0);
        check(WegramLocal.receiptOwner == 1 && WegramLocal.unfinished.size() == 256 && WegramLocal.count == 300,
                "unfinished receipt is owner-scoped and bounded");
        System.out.println("PASS " + checks + " deleted-account cleanup assertions");
    }
}
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jdk", type=Path, required=True)
    args = parser.parse_args()
    storage = source("MessagesStorage")
    screen = (MESSENGER.parent / "ui/WegramDeletedAccountsCleanup.java").read_text(encoding="utf-8")
    start = java_block(screen, "private void startRemoval(")
    assert "!ApplicationLoader.isNetworkOnline()" in start and "WgDeleteOffline" in start
    check_scan_query(storage)
    print("PASS native scan SQL includes archived rows, unresolved users and the next page", flush=True)

    controller = source("MessagesController")
    users = source("UserObject")
    dialogs = source("DialogObject")
    user_constants = re.findall(r"^\s*public static final long (?:REPLY_BOT|ANONYMOUS|VERIFY|OAUTH)\s*=.*?;", users, re.M)
    cleanup = java_block(source("WegramDeletedDialogsCleanup"), "public final class WegramDeletedDialogsCleanup")
    generated = {
        "__PRODUCTION_CLEANUP__": cleanup.replace("public final class", "static final class", 1),
        "__DIALOG_PREDICATES__": "\n".join(java_block(dialogs, signature) for signature in (
            "public static boolean isUserDialog(", "public static boolean isEncryptedDialog(",
            "public static boolean isFolderDialogId(", "public static long makeEncryptedDialogId(",
            "public static long makeFolderDialogId(",
        )),
        "__USER_PREDICATES__": "\n".join(user_constants + [java_block(users, signature) for signature in (
            "public static boolean isService(", "public static boolean isReplyUser(long ", "public static boolean isUserSelf(",
        )]),
        "__CONTROLLER_METHODS__": "\n".join(java_block(controller, signature) for signature in (
            "static TLRPC.TL_messages_deleteHistory makeDeleteHistoryRequest(", "public static boolean isSupportUser(",
        )),
        "__STORAGE_PREDICATES__": "\n".join(java_block(storage, signature) for signature in (
            "static boolean isOrdinaryPrivateDialog(", "private static boolean hasFullPrivateDialogUser(",
            "public static boolean isConfirmedDeletedPrivateDialogUser(",
        )),
    }
    fixture = FIXTURE
    for marker, content in generated.items():
        fixture = fixture.replace(marker, content)
    with tempfile.TemporaryDirectory(prefix="wegram-deleted-cleanup-") as path:
        output = Path(path)
        harness = output / "DeletedDialogCleanupFixture.java"
        harness.write_text(fixture, encoding="utf-8")
        subprocess.run([args.jdk / "bin/javac", "-encoding", "UTF-8", "-d", output, harness], check=True)
        subprocess.run([args.jdk / "bin/java", "-cp", output, "DeletedDialogCleanupFixture"], check=True)


if __name__ == "__main__":
    main()
