#!/usr/bin/env python3
"""Run the production channel update queue on a host JVM with simulated PTS callbacks."""

import argparse
from pathlib import Path
import subprocess
import tempfile


SOURCE = (Path(__file__).resolve().parents[2] /
          "TMessagesProj/src/main/java/org/telegram/messenger/MessagesController.java")


def method(controller, signature):
    start = controller.index("    " + signature)
    return controller[start:controller.index("\n    }", start) + 6]


def channel_dispatch(controller):
    # Inputs are already sorted and contain only channel updates. Keep the real
    # merge loop, both failure paths and dispatch, including the fromQueue guard.
    body = method(controller, "public void processUpdates(final TLRPC.Updates updates,")
    declaration = next(line for line in body.splitlines() if " needGetChannelsDiff = " in line)
    loop = body.split("Collections.sort(updates.updates, updatesComparator);", 1)[1]
    header = loop[:loop.index("if (getUpdateType(update) == 0)")]
    branch = loop[loop.index("if (getUpdateType(update) == 2)"):loop.index("boolean processUpdate;")]
    tail = body.split("getSecretChatHelper().processPendingEncMessages();", 1)[1]
    # The non-channel difference block follows inside if (!fromQueue).
    return declaration + header + branch + tail[:tail.index("if (needGetDiff)")] + "}"


def difference_callback(controller):
    """Extract the stage-queue completion, omitting message formatting and logging."""
    callback = method(controller, "private void getChannelDifference(long channelId, int newDialogType,")
    start = callback.index("final int previousPts = channelsPts.get(channelId);")
    end = callback.index("\n                    });", start)
    body = callback[start:end]
    # Keep the actual PTS selection, overwrite, replay, pagination and cleanup logic.
    i = body.index("if (!res.new_messages.isEmpty())")
    body = body[:i] + body[body.index("int appliedPts = Math.max(", i):]
    i = body.index("long dialogId = -channelId;")
    body = body[:i] + "Runnable publish = () -> published++;\n" + body[body.index("storeChannelSnapshot(login,", i):]
    return body


def check_callback_order(controller):
    # The timer maps can have different keys. A positional lookup can skip a due channel.
    timer = method(controller, "public void updateTimerProc()")
    assert "updatesStartWaitTimeChannels.get(key)" in timer
    callback = method(controller, "private void getChannelDifference(long channelId, int newDialogType,")
    normal, rest = callback.split("} else if (res instanceof TLRPC.TL_updates_channelDifferenceTooLong)")
    assert "TL_updates_channelDifferenceEmpty" in normal
    assert (normal.index("Math.max(channelsPts.get(channelId), res.pts)") <
            normal.index("channelsPts.put(channelId, appliedPts)") <
            normal.index("saveChannelPts(channelId, appliedPts)"))
    # The replay may itself require a new difference or advance PTS beyond res.pts.
    # It must run after publishing the cursor and releasing the previous request.
    replay = "processChannelsUpdatesQueue(channelId, 1)"
    store = method(controller, "private void storeChannelSnapshot(")
    finish = method(controller, "private void finishChannelDifference(")
    assert "storeChannelSnapshot(login," in rest and finish.count(replay) == 1
    assert store.index("getMessagesStorage().overwriteChannel(") < store.index("channelsPts.put(channelId,") < store.rindex("finishChannelDifference(")
    before, after = finish.split(replay)
    assert "gettingDifferenceChannels.delete(channelId);" in before and "removePendingTask(newTaskId)" in after
    assert "channelsPts.put(channelId," not in after and "saveChannelPts(channelId," not in after
    storage = SOURCE.with_name("MessagesStorage.java").read_text(encoding="utf-8")
    assert "storageQueue.postRunnable(" in method(storage, "public void overwriteChannel(")
    assert "storageQueue.postRunnable(" in method(storage, "public void saveChannelPts(")
    assert "storageQueue.postRunnable(write)" in method(storage, "void putLiveMessagesForPrivateChatProtection(")


HARNESS = r"""
import java.util.*;

public class ChannelQueueTest {
    static final long CHANNEL = 123;
    static class System {
        static long currentTimeMillis() { return 100000L; }
    }
    static class TLRPC {
        static class Peer { long channel_id = CHANNEL; }
        static class Dialog { int pts; Peer peer = new Peer(); }
        static class updates_ChannelDifference {
            int pts, flags, timeout;
            boolean isFinal;
            Dialog dialog;
        }
        static class TL_updates_channelDifference extends updates_ChannelDifference {}
        static class TL_updates_channelDifferenceEmpty extends updates_ChannelDifference {}
        static class TL_updates_channelDifferenceTooLong extends updates_ChannelDifference {
            TL_updates_channelDifferenceTooLong(int cursor) {
                // The wire type carries PTS on Dialog only. -1 models an absent dialog.
                if (cursor >= 0) {
                    dialog = new Dialog();
                    dialog.pts = cursor;
                }
            }
        }
        record Update(long channel, int pts, int count) {}
        static class Chat { long id; }
        static class TL_updates extends Updates {}
        static class Updates {
            int pts, pts_count, date;
            final ArrayList<Update> updates = new ArrayList<>();
            final ArrayList<Chat> chats = new ArrayList<>();
            Object users;
            Updates() {}
            Updates(int pts, int count) {
                this.pts = pts;
                this.pts_count = count;
                updates.add(new Update(CHANNEL, pts, count));
            }
        }
    }
    int getUpdateType(TLRPC.Update u) { return 2; }
    long getUpdateChannelId(TLRPC.Update u) { return u.channel(); }
    int getUpdatePts(TLRPC.Update u) { return u.pts(); }
    int getUpdatePtsCount(TLRPC.Update u) { return u.count(); }
    ChannelQueueTest getMessagesStorage() { return this; }
    int getChannelPtsSync(long id) { throw new AssertionError("unexpected unknown channel"); }
    void loadUnknownChannel(TLRPC.Chat chat, long taskId) { throw new AssertionError(); }
    static class BuildVars { static final boolean LOGS_ENABLED = false; }
    static class FileLog { static void d(String ignored) {} }
    static class AndroidUtilities {
        static int compare(int a, int b) { return Integer.compare(a, b); }
        static void runOnUIThread(Runnable r) { r.run(); }
    }
    static class NotificationCenter {
        static final int onReceivedChannelDifference = 1;
        static int notifications;
        static NotificationCenter getInstance(int account) { return new NotificationCenter(); }
        void postNotificationName(int event, long id) { notifications++; }
    }
    static class Times extends HashMap<Long, Long> {
        long get(long id) { return getOrDefault(id, 0L); }
        void delete(long id) { remove(id); }
    }
    static class Differences extends HashMap<Long, Boolean> {
        boolean get(long id, boolean fallback) { return getOrDefault(id, fallback); }
        void delete(long id) { remove(id); }
    }
    static class Queues extends TreeMap<Long, ArrayList<TLRPC.Updates>> {
        long keyAt(int i) { return new ArrayList<>(keySet()).get(i); }
    }
    final Differences gettingDifferenceChannels = new Differences();
    final Map<Long, Integer> channelsPts = new HashMap<>();
    final Queues updatesQueueChannels = new Queues();
    final Times updatesStartWaitTimeChannels = new Times();
    final List<Integer> applied = new ArrayList<>();
    final List<Long> requested = new ArrayList<>();
    final Map<Long, Integer> shortPollChannels = new HashMap<>();
    final Queue<Runnable> storage = new ArrayDeque<>();
    final List<Integer> persisted = new ArrayList<>();
    int savedPts = 100, removedTasks, overwrites;
    boolean failUpdates;
    int dispatched, differences;
    Runnable onDispatch;

    static void check(boolean ok, String message) {
        if (!ok) throw new AssertionError(message);
    }
    ChannelQueueTest(TLRPC.Updates... batches) {
        channelsPts.put(CHANNEL, 100);
        updatesQueueChannels.put(CHANNEL, new ArrayList<>(Arrays.asList(batches)));
        updatesStartWaitTimeChannels.put(CHANNEL, System.currentTimeMillis());
    }
    void getChannelDifference(long id) {
        check(channelsPts.containsKey(id), "wrong channel for difference");
        if (gettingDifferenceChannels.get(id, false)) return;
        requested.add(id);
        differences++;
    }
    boolean processUpdateArray(List<TLRPC.Update> batch, Object... unused) {
        if (failUpdates) return false;
        for (TLRPC.Update u : batch) {
            applied.add(u.pts());
            storage.add(() -> persisted.add(u.pts()));
        }
        return true;
    }
    void saveChannelPts(long id, int pts) {
        storage.add(() -> savedPts = Math.max(pts, savedPts));
        if (onDispatch != null) {
            Runnable callback = onDispatch;
            onDispatch = null;
            callback.run();
        }
    }

    void processUpdates(TLRPC.Updates updates, boolean fromQueue) {
        if (fromQueue) check(++dispatched <= 8, "repeatedly dispatching a requeued batch in a single pass");
        /*DISPATCH*/
    }

    /*QUEUE*/

    int currentAccount, published, failures;
    boolean current = true;
    boolean isCurrent() { return current; }
    final Queue<Runnable> stage = new ArrayDeque<>();
    final class Stage {
        void postRunnable(Runnable r, long... delay) { stage.add(r); }
    }
    final Stage stageQueue = new Stage();
    /*COMPLETION*/
    void removePendingTask(long task) { removedTasks++; }
    void getChannelDifference(long id, int type, long task, Object input, ChannelQueueTest login) {
        getChannelDifference(id);
    }
    void overwriteChannel(ChannelQueueTest login, long id, TLRPC.TL_updates_channelDifferenceTooLong diff,
                          int type, java.util.function.Consumer<Integer> done) {
        overwrites++;
        storage.add(() -> {
            if (!login.isCurrent()) return;
            if (failures > 0) { failures--; done.accept(0); return; }
            if (savedPts >= diff.dialog.pts) { done.accept(savedPts); return; }
            persisted.clear();
            savedPts = diff.dialog.pts;
            persisted.add(savedPts);
            done.accept(savedPts);
        });
    }
    void receive(TLRPC.updates_ChannelDifference res, int requestPts, boolean last) {
        int newDialogType = 0;
        long channelId = CHANNEL, newTaskId = 1;
        ChannelQueueTest login = this;
        TLRPC.Updates req = new TLRPC.Updates(requestPts, 1);
        res.isFinal = last;
        /*RESPONSE*/
    }
    void drain() {
        int limit = 50;
        while (!storage.isEmpty() || !stage.isEmpty()) {
            check(--limit > 0, "unbounded snapshot retry");
            (storage.isEmpty() ? stage : storage).remove().run();
        }
    }
    void respond(TLRPC.updates_ChannelDifference res, int requestPts, boolean last) {
        int before = NotificationCenter.notifications;
        receive(res, requestPts, last);
        drain();
        check(!gettingDifferenceChannels.get(CHANNEL, false) && removedTasks == 1 &&
              NotificationCenter.notifications == before + 1, "difference completion lost or repeated");
    }
    static ChannelQueueTest pending() {
        ChannelQueueTest q = noQueue();
        q.gettingDifferenceChannels.put(CHANNEL, true);
        return q;
    }
    static void snapshotStorage() {
        var q = pending();
        q.processUpdates(new TLRPC.Updates(103, 1), false);
        q.receive(new TLRPC.TL_updates_channelDifferenceTooLong(102), 100, true);
        check(q.channelsPts.get(CHANNEL) == 100 && q.gettingDifferenceChannels.get(CHANNEL, false)
                && q.removedTasks == 0 && q.applied.isEmpty(), "premature publish before commit");
        q.storage.remove().run();
        check(q.channelsPts.get(CHANNEL) == 100 && q.savedPts == 102, "published outside stage queue");
        q.drain();
        q.processChannelsUpdatesQueue(CHANNEL, 1);
        check(q.applied.equals(List.of(103)) && q.savedPts == 103 && q.published == 1, "duplicate replay");

        q = pending();
        q.receive(new TLRPC.TL_updates_channelDifferenceTooLong(102), 100, true);
        q.persisted.add(103);
        q.savedPts = 103;
        q.drain();
        check(q.channelsPts.get(CHANNEL) == 103 && q.persisted.equals(List.of(103)) &&
                q.published == 0 && q.removedTasks == 1, "lost storage-side advance");

        q = pending();
        q.receive(new TLRPC.TL_updates_channelDifferenceTooLong(102), 100, true);
        q.storage.remove().run();
        q.processUpdates(new TLRPC.Updates(101, 1), false);
        q.drain();
        check(q.savedPts == 102 && q.channelsPts.get(CHANNEL) == 102, "late low PTS save");

        q = pending();
        q.failures = 1;
        q.processUpdates(new TLRPC.Updates(103, 1), false);
        q.respond(new TLRPC.TL_updates_channelDifferenceTooLong(102), 100, true);
        check(q.overwrites == 2 && q.published == 1 && q.savedPts == 103 &&
                q.applied.equals(List.of(103)), "transient failure stalled replay");

        q = pending();
        q.failures = 3;
        q.receive(new TLRPC.TL_updates_channelDifferenceTooLong(102), 100, false);
        q.drain();
        check(q.overwrites == 2 && q.channelsPts.get(CHANNEL) == 100 && q.savedPts == 100 &&
                q.published == 0 && q.removedTasks == 0 && q.differences == 0 &&
                !q.gettingDifferenceChannels.get(CHANNEL, false), "permanent failure lost pending recovery");

        q = pending();
        q.receive(new TLRPC.TL_updates_channelDifferenceTooLong(102), 100, true);
        q.storage.remove().run();
        q.current = false;
        q.drain();
        check(q.channelsPts.get(CHANNEL) == 100 && q.published == 0 &&
                q.removedTasks == 0, "old login completed into another session");

        q = pending();
        var other = new TLRPC.TL_updates_channelDifferenceTooLong(102);
        other.dialog.peer.channel_id++;
        q.respond(other, 100, true);
        check(q.overwrites == 0 && q.savedPts == 100, "foreign channel snapshot");
    }
    static void snapshots() {
        snapshotStorage();
        ChannelQueueTest q = pending();
        q.processUpdates(new TLRPC.Updates(103, 1), false);
        q.respond(new TLRPC.TL_updates_channelDifferenceTooLong(102), 100, true);
        check(q.channelsPts.get(CHANNEL) == 103 && q.applied.equals(List.of(103)) &&
              q.savedPts == 103 && q.persisted.equals(List.of(102, 103)) && q.differences == 0,
              "snapshot lost queued update or overwrote replay");
        q.drained();

        q = pending();
        for (int pts = 101; pts <= 103; pts++) q.processUpdates(new TLRPC.Updates(pts, 1), false);
        q.respond(new TLRPC.TL_updates_channelDifferenceTooLong(102), 100, true);
        check(q.overwrites == 0 && q.savedPts == 103 && q.channelsPts.get(CHANNEL) == 103 &&
              q.persisted.equals(List.of(101, 102, 103)) && q.differences == 0, "stale snapshot replaced live messages");

        // Realtime delivery can overtake an intermediate page. The next page
        // must start at the live cursor, even without a new update to wake it.
        q = pending();
        for (int pts = 101; pts <= 103; pts++) q.processUpdates(new TLRPC.Updates(pts, 1), false);
        q.respond(new TLRPC.TL_updates_channelDifferenceTooLong(102), 100, false);
        check(q.overwrites == 0 && q.savedPts == 103 && q.channelsPts.get(CHANNEL) == 103 &&
              q.persisted.equals(List.of(101, 102, 103)) && q.differences == 1, "non-final page stalled behind live progress");

        for (int pts : new int[]{-1, 0, 100}) {
            q = pending();
            q.respond(new TLRPC.TL_updates_channelDifferenceTooLong(pts), 100, false);
            check(q.overwrites == 0 && q.channelsPts.get(CHANNEL) == 100 && q.differences == 0,
                  "absent or non-advancing snapshot started another page");
        }
        q = pending();
        var empty = new TLRPC.TL_updates_channelDifferenceEmpty();
        empty.pts = 100;
        q.respond(empty, 100, false);
        check(q.differences == 0, "empty non-final page must stop without progress");
        q = pending();
        q.respond(new TLRPC.TL_updates_channelDifferenceTooLong(102), 100, false);
        check(q.savedPts == 102 && q.differences == 1, "advancing non-final snapshot must continue once");
    }

    void drained() {
        check(!updatesQueueChannels.containsKey(CHANNEL), "empty queue retained");
        check(!updatesStartWaitTimeChannels.containsKey(CHANNEL), "orphaned wait timer");
    }
    void timeout() {
        updatesStartWaitTimeChannels.put(CHANNEL, System.currentTimeMillis() - 10000);
        processChannelsUpdatesQueue(CHANNEL, 0);
        check(differences == 1, "gap did not request exactly one difference");
        drained();
    }
    static void overlap() {
        ChannelQueueTest q = new ChannelQueueTest(new TLRPC.Updates(101, 1), new TLRPC.Updates(102, 2));
        q.processChannelsUpdatesQueue(CHANNEL, 0);
        check(q.dispatched == 1 && q.applied.equals(List.of(101)), "stale PTS admitted overlapping batch");
        check(q.differences == 0 && q.updatesQueueChannels.get(CHANNEL).size() == 1,
              "overlap lost before timeout");
        q.timeout();
    }
    static void consecutive() {
        ChannelQueueTest q = new ChannelQueueTest(new TLRPC.Updates(104, 2), new TLRPC.Updates(99, 1),
                new TLRPC.Updates(102, 2), new TLRPC.Updates(102, 2), new TLRPC.Updates(100, 1));
        q.processChannelsUpdatesQueue(CHANNEL, 1);
        check(q.dispatched == 2 && q.applied.equals(List.of(102, 104)) && q.differences == 0,
              "contiguous updates stalled, stale or duplicate updates dispatched");
        q.drained();
    }
    static void gap() {
        ChannelQueueTest q = new ChannelQueueTest(new TLRPC.Updates(103, 1));
        q.gettingDifferenceChannels.put(CHANNEL + 1, true);
        q.processChannelsUpdatesQueue(CHANNEL, 0);
        check(q.dispatched == 0 && q.differences == 0, "fresh gap not allowed to wait");
        q.timeout();
    }
    static ChannelQueueTest noQueue() {
        ChannelQueueTest q = new ChannelQueueTest();
        q.processChannelsUpdatesQueue(CHANNEL, 0);
        q.drained();
        return q;
    }
    static void failedBatch(boolean replay) {
        TLRPC.Updates batch = new TLRPC.Updates(101, 1);
        ChannelQueueTest q = replay ? new ChannelQueueTest(batch) : noQueue();
        q.failUpdates = true;
        if (replay) q.processChannelsUpdatesQueue(CHANNEL, 0);
        else q.processUpdates(batch, false);
        check(q.requested.equals(List.of(CHANNEL)) && q.channelsPts.get(CHANNEL) == 100,
              "failed batch lost its first channel, replay=" + replay);
        q.drained();
    }
    static void multipleFailedChannels() {
        ChannelQueueTest q = noQueue();
        q.failUpdates = true;
        q.channelsPts.put(CHANNEL + 1, 101);
        TLRPC.Updates batch = new TLRPC.Updates(101, 1);
        batch.updates.add(new TLRPC.Update(CHANNEL, 101, 1));
        // Numerically contiguous with the first channel, but must not merge.
        batch.updates.add(new TLRPC.Update(CHANNEL + 1, 102, 1));
        q.processUpdates(batch, false);
        check(q.requested.size() == 2 && q.requested.containsAll(List.of(CHANNEL, CHANNEL + 1)),
              "missing or duplicate channel difference");
    }
    static void expiredHoleAfterProgress() {
        ChannelQueueTest q = new ChannelQueueTest(new TLRPC.Updates(102, 1));
        q.updatesStartWaitTimeChannels.put(CHANNEL, System.currentTimeMillis() - 1501);
        TLRPC.Updates batch = new TLRPC.Updates(101, 1);
        batch.updates.add(new TLRPC.Update(CHANNEL, 104, 1));
        q.processUpdates(batch, false);
        check(q.requested.equals(List.of(CHANNEL)) && q.channelsPts.get(CHANNEL) == 101,
              "replaying 102 hid the expired gap before 104");
        q.channelsPts.put(CHANNEL, 104);
        q.processChannelsUpdatesQueue(CHANNEL, 1);
        check(q.differences == 1 && q.applied.equals(List.of(101)), "old batch replayed after difference");
        q.drained();
    }
    static void failureDuringDifference() {
        ChannelQueueTest q = noQueue();
        q.gettingDifferenceChannels.put(CHANNEL, true);
        q.failUpdates = true;
        q.processUpdates(new TLRPC.Updates(101, 1), false);
        check(q.differences == 0 && q.dispatched == 0 && q.updatesStartWaitTimeChannels.get(CHANNEL) != 0,
              "in-flight failure must wait for the callback");
        q.gettingDifferenceChannels.remove(CHANNEL);
        q.failUpdates = false;
        q.processChannelsUpdatesQueue(CHANNEL, 1);
        check(q.applied.equals(List.of(101)) && q.differences == 0, "failed live batch not replayed exactly once");
        q.drained();
    }
    static void delayedDifference(boolean success) {
        // Live 103 arrives after the server prepared a difference ending at 102.
        ChannelQueueTest q = new ChannelQueueTest(new TLRPC.Updates(103, 1));
        q.gettingDifferenceChannels.put(CHANNEL, true);
        long start = System.currentTimeMillis() - 1501;
        q.updatesStartWaitTimeChannels.put(CHANNEL, start);
        for (int tick = 0; tick < 3; tick++) {
            q.processChannelsUpdatesQueue(CHANNEL, 0);
            check(q.updatesStartWaitTimeChannels.get(CHANNEL) == start &&
                  q.updatesQueueChannels.get(CHANNEL).size() == 1 &&
                  q.differences == 0 && q.dispatched == 0, "timeout lost in-flight channel updates");
        }
        q.gettingDifferenceChannels.remove(CHANNEL);
        if (success) {
            q.channelsPts.put(CHANNEL, 102);
            q.processChannelsUpdatesQueue(CHANNEL, 1);
            q.processChannelsUpdatesQueue(CHANNEL, 0);
            check(q.applied.equals(List.of(103)) && q.differences == 0, "live update not replayed exactly once");
        } else {
            q.processChannelsUpdatesQueue(CHANNEL, 0);
            check(q.differences == 1 && q.dispatched == 0, "failed difference cannot retry on next tick");
        }
        q.drained();
    }
    static void appended() {
        ChannelQueueTest q = new ChannelQueueTest(new TLRPC.Updates(101, 1));
        q.onDispatch = () -> q.updatesQueueChannels.get(CHANNEL).add(new TLRPC.Updates(102, 1));
        q.processChannelsUpdatesQueue(CHANNEL, 0);
        check(q.dispatched == 1 && q.updatesStartWaitTimeChannels.get(CHANNEL) != 0,
              "reentrant update consumed in same pass or stranded without timer");
        q.processChannelsUpdatesQueue(CHANNEL, 0);
        check(q.applied.equals(List.of(101, 102)) && q.differences == 0, "appended update lost");
        q.drained();
    }
    static void resetDuringDispatch(boolean replace) {
        ChannelQueueTest q = new ChannelQueueTest(new TLRPC.Updates(101, 1), new TLRPC.Updates(102, 1));
        q.onDispatch = () -> {
            q.updatesQueueChannels.remove(CHANNEL);
            q.updatesStartWaitTimeChannels.delete(CHANNEL);
            if (replace) {
                q.updatesQueueChannels.put(CHANNEL, new ArrayList<>(List.of(new TLRPC.Updates(103, 2))));
                q.updatesStartWaitTimeChannels.put(CHANNEL, System.currentTimeMillis() - 11);
            }
        };
        q.processChannelsUpdatesQueue(CHANNEL, 0);
        check(q.applied.equals(List.of(101)) && q.differences == 0, "detached queue kept dispatching");
        if (replace) {
            check(q.updatesStartWaitTimeChannels.get(CHANNEL) == System.currentTimeMillis() - 11,
                  "replacement timer lost");
            q.processChannelsUpdatesQueue(CHANNEL, 0);
            check(q.applied.equals(List.of(101, 103)), "replacement batch lost");
        }
        q.drained();
    }
    static void emptyOrMissingPts() {
        ChannelQueueTest empty = new ChannelQueueTest();
        empty.processChannelsUpdatesQueue(CHANNEL, 0);
        empty.drained();
        ChannelQueueTest unknown = new ChannelQueueTest(new TLRPC.Updates(101, 1));
        unknown.channelsPts.put(CHANNEL, 0);
        unknown.processChannelsUpdatesQueue(CHANNEL, 0);
        check(unknown.dispatched == 0 && unknown.differences == 0, "uninitialized channel dispatched");
        unknown.drained();
    }
    public static void main(String[] args) {
        overlap();
        consecutive();
        gap();
        failedBatch(false);
        failedBatch(true);
        multipleFailedChannels();
        expiredHoleAfterProgress();
        failureDuringDifference();
        java.lang.System.out.println("PASS: first channel, multi-channel deduplication, replay failure and expired gap");
        delayedDifference(true);
        delayedDifference(false);
        appended();
        resetDuringDispatch(false);
        resetDuringDispatch(true);
        emptyOrMissingPts();
        java.lang.System.out.println("PASS: channel queue overlap, contiguous updates, timeout, in-flight replay and retry, reentry and reset");
        snapshots();
        java.lang.System.out.println("PASS: TooLong snapshot ordering, replay, stale response, cleanup and pagination");
    }
}
"""


def run(args, controller):
    with tempfile.TemporaryDirectory(prefix="channel-queue-", dir=Path(__file__).parent) as tmp:
        path = Path(tmp) / "ChannelQueueTest.java"
        queue = method(controller, "private void processChannelsUpdatesQueue(")
        if "private void queueChannelUpdate(" in controller:
            queue += "\n" + method(controller, "private void queueChannelUpdate(")
        source = HARNESS.replace("/*QUEUE*/", queue).replace("/*DISPATCH*/", channel_dispatch(controller))
        store = method(controller, "private void storeChannelSnapshot(")
        finish = method(controller, "private void finishChannelDifference(")
        log = finish.index("if (BuildVars.LOGS_ENABLED)")
        finish = finish[:log] + finish[finish.index("if (newTaskId != 0)", log):]
        helpers = (store + "\n" + finish).replace("LocalAccountSession", "ChannelQueueTest")
        source = source.replace("/*COMPLETION*/", helpers.replace("Utilities.stageQueue", "stageQueue"))
        source = source.replace("/*RESPONSE*/", difference_callback(controller))
        path.write_text(source, encoding="utf-8")
        subprocess.run([args.javac, "-encoding", "UTF-8", "-d", tmp, str(path)], check=True, timeout=60)
        subprocess.run([args.java, "-cp", tmp, "ChannelQueueTest"], check=True, timeout=15)
    check_callback_order(controller)
    print("PASS: timer key and channel difference write/replay order")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--java", default="java")
    parser.add_argument("--javac", default="javac")
    run(parser.parse_args(), SOURCE.read_text(encoding="utf-8"))
