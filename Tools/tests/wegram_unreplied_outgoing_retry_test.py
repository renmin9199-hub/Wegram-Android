#!/usr/bin/env python3
"""Exercise the production exact outgoing-proof state machine with a fake transport."""

import argparse
from pathlib import Path
import subprocess
import tempfile


FIXTURE = """
    static long now, session;
    static boolean foreground, online;
    static final List<Rpc> rpcs = new ArrayList<>();
    static final List<Integer> confirmed = new ArrayList<>();
    static final Set<Integer> canceled = new HashSet<>();
    static final Set<Integer> finished = new HashSet<>();

    record Task(long time, Runnable run) {}
    static final class Stage {
        final List<Task> tasks = new ArrayList<>();
        void postRunnable(Runnable r) { postRunnable(r, 0); }
        void postRunnable(Runnable r, long delay) { tasks.add(new Task(now + delay, r)); }
        void cancelRunnable(Runnable r) { tasks.removeIf(task -> task.run() == r); }
    }
    static final class Utilities { static final Stage stageQueue = new Stage(); }
    static final class SystemClock { static long elapsedRealtime() { return now; } }
    static final class ApplicationLoader { static boolean isAccountScreenVisible() { return foreground; } }
    static final class BackgroundConnectionPolicy { static boolean allowsAutomaticNetwork(int account) { return online; } }
    static final class UserConfig {
        static UserConfig getInstance(int account) { return new UserConfig(); }
        boolean runForLocalDataSession(long owner, long stamp, java.util.function.BooleanSupplier send) {
            return stamp == session && send.getAsBoolean();
        }
    }
    static final class WegramUnrepliedStore {
        static boolean isTrackingVersion(int account, long owner, long stamp, long version) {
            return account == 0 && owner == 10 && stamp == session && version == 1;
        }
        static boolean isVisible(int account) { return account == 0; }
        static void forgetExactOutgoing(int account, long owner, long stamp, long version, Set<Integer> ids) {
            if (isTrackingVersion(account, owner, stamp, version)) finished.addAll(ids);
        }
    }
    static class TLObject {}
    static final class TLRPC {
        static class Message extends TLObject {
            int id, send_state, quick_reply_shortcut_id;
            boolean out, offline, legacy, from_scheduled;
            long via_business_bot_id;
            Object guestchat_via_from;
            Peer peer_id;
        }
        static final class TL_messageEmpty extends Message {}
        static final class TL_message extends Message {}
        static final class TL_messageService extends Message {}
        static class Peer { long user_id; }
        static final class TL_peerUser extends Peer {}
        static final class messages_Messages extends TLObject { final List<Message> messages = new ArrayList<>(); }
        static final class TL_messages_getMessages extends TLObject { final List<Integer> id = new ArrayList<>(); }
        static final class TL_error { final int code; final String text;
            TL_error(int code, String text) { this.code = code; this.text = text; }
        }
    }
    static final class MessageObject {
        static long getDialogId(TLRPC.Message message) { return ((TLRPC.TL_peerUser) message.peer_id).user_id; }
    }
    static final class WegramPrivateChatSenderHistory {
        /* PRODUCTION_CLASSIFIER */
    }
    interface Completion { void run(TLObject response, TLRPC.TL_error error); }
    record Rpc(int token, List<Integer> ids, Completion completion) {
        void complete(TLObject value, TLRPC.TL_error error) {
            Utilities.stageQueue.postRunnable(() -> completion.run(value, error));
        }
    }
    static final class ConnectionsManager {
        static final int ConnectionStateConnected = 3, RequestFlagFailOnServerErrors = 2,
                DEFAULT_DATACENTER_ID = 0, ConnectionTypeGeneric = 1;
        static final ConnectionsManager connection = new ConnectionsManager();
        static ConnectionsManager getInstanceIfCreated(int account) { return connection; }
        int getConnectionState() { return online ? ConnectionStateConnected : 0; }
        void cancelRequest(int token, boolean notifyServer) { canceled.add(token); }
        int sendRequestSync(TLRPC.TL_messages_getMessages request, Completion callback, Object ack,
                Object socket, int flags, int dc, int type, boolean immediate) {
            int token = rpcs.size() + 1;
            require(flags == RequestFlagFailOnServerErrors, "server rate-limit signal must reach this verifier");
            rpcs.add(new Rpc(token, List.copyOf(request.id), callback));
            return token;
        }
    }
    static void manualOutgoing(int account, long owner, long session, long version,
            List<TLRPC.Message> messages, boolean hasFullProvenance) {
        require(hasFullProvenance, "server proof must have full provenance");
        for (TLRPC.Message message : messages) confirmed.add(message.id);
    }
    static void require(boolean result, String label) {
        if (!result) throw new AssertionError(label);
    }
    static void advance(long milliseconds) {
        long target = now + milliseconds;
        for (;;) {
            Task next = Utilities.stageQueue.tasks.stream().filter(task -> task.time() <= target)
                    .min(Comparator.comparingLong(Task::time)).orElse(null);
            if (next == null) break;
            Utilities.stageQueue.tasks.remove(next);
            now = next.time();
            next.run().run();
        }
        now = target;
    }
    static void reset() {
        now = 0;
        session = 7;
        foreground = true;
        online = true;
        outgoingProofs[0] = null;
        Utilities.stageQueue.tasks.clear();
        rpcs.clear();
        confirmed.clear();
        canceled.clear();
        finished.clear();
    }
    static TLRPC.messages_Messages response(int id, long peer) {
        TLRPC.messages_Messages response = new TLRPC.messages_Messages();
        TLRPC.TL_message message = new TLRPC.TL_message();
        TLRPC.TL_peerUser user = new TLRPC.TL_peerUser();
        user.user_id = peer;
        message.id = id;
        message.out = true;
        message.peer_id = user;
        response.messages.add(message);
        return response;
    }
    static void offer(int id) {
        queueExactOutgoing(0, 10, session, 1, Map.of(id, 100L + id));
    }

    public static void main(String[] args) {
        reset();
        offer(1);
        advance(OUTGOING_BATCH_DELAY_MS);
        Rpc original = rpcs.getFirst();
        offer(2);
        advance(OUTGOING_TIMEOUT_MS);
        require(canceled.contains(original.token()), "timed out request must be canceled");
        advance(OUTGOING_BATCH_DELAY_MS);
        Rpc retry = rpcs.getLast();
        require(retry.ids().containsAll(List.of(1, 2)), "retry and pending candidates must both survive");
        original.complete(response(1, 101), null);
        advance(0);
        require(confirmed.isEmpty(), "late result must not finish a newer attempt");
        retry.complete(response(2, 102), null);
        advance(0);
        require(confirmed.equals(List.of(2)), "valid exact proof only");
        advance(OUTGOING_BATCH_DELAY_MS * 2);
        require(rpcs.getLast().ids().equals(List.of(1)), "candidate omitted from a response must not be lost");

        reset();
        offer(10);
        advance(OUTGOING_BATCH_DELAY_MS);
        rpcs.getLast().complete(null, new TLRPC.TL_error(420, "FLOOD_WAIT_45"));
        advance(0);
        offer(11);
        onConnectionRestored(0);
        advance(44_999);
        require(rpcs.size() == 1, "server FloodWait applies to new and retried IDs despite reconnect");
        advance(1);
        require(rpcs.size() == 2 && rpcs.getLast().ids().containsAll(List.of(10, 11)), "resume after FloodWait");

        reset();
        offer(20);
        advance(OUTGOING_BATCH_DELAY_MS);
        for (int i = 0; i <= MAX_OUTGOING_RETRIES; i++) {
            rpcs.getLast().complete(null, new TLRPC.TL_error(500, "INTERNAL"));
            advance(OUTGOING_BATCH_DELAY_MS * (i + 1));
        }
        require(rpcs.size() == 1 + MAX_OUTGOING_RETRIES, "automatic retries must stop");
        offer(21);
        advance(OUTGOING_BATCH_DELAY_MS);
        require(rpcs.getLast().ids().equals(List.of(21)), "exhausted proofs must not block fresh proofs");
        rpcs.getLast().complete(response(21, 121), null);
        advance(0);
        online = false;
        onConnectionStateChanged(0);
        advance(60_000);
        require(rpcs.size() == 2 + MAX_OUTGOING_RETRIES, "idle/offline verifier must not poll");
        online = true;
        onConnectionRestored(0);
        advance(OUTGOING_BATCH_DELAY_MS);
        require(rpcs.getLast().ids().equals(List.of(20)), "reconnect must resume retained proof");

        reset();
        offer(24); advance(OUTGOING_BATCH_DELAY_MS);
        for(int i=0;i<=MAX_OUTGOING_RETRIES;i++) {
            rpcs.getLast().complete(null,new TLRPC.TL_error(500,"INTERNAL"));
            advance(i==MAX_OUTGOING_RETRIES ? 0 : OUTGOING_BATCH_DELAY_MS*(i+1));
        }
        int parkedCount=rpcs.size();
        onConnectionStateChanged(0);onConnectionRestored(0);
        advance(OUTGOING_PARK_MS-1);
        require(rpcs.size()==parkedCount,"foreground/reconnect cannot shorten parked cooldown");
        advance(1);
        require(rpcs.size()==parkedCount+1 && rpcs.getLast().ids().equals(List.of(24)),
                "one foreground signal re-arms a parked proof, without duplicate RPCs");

        reset();
        OutgoingProof full = new OutgoingProof(10, session, 1);
        outgoingProofs[0] = full;
        for (int id = 1; id <= 2 * MAX_OUTGOING_PROOFS; id++) {
            OutgoingCandidate parked = new OutgoingCandidate(100 + id);
            parked.failures = MAX_OUTGOING_RETRIES + 1;
            full.pending.put(id, parked);
        }
        offer(10_000);
        advance(OUTGOING_BATCH_DELAY_MS);
        require(rpcs.getLast().ids().equals(List.of(10_000)), "bounded exhausted queue must admit a fresh candidate");

        reset();
        foreground = false;
        offer(40);
        advance(60_000);
        require(rpcs.isEmpty(), "paused screen must not start proof requests");
        foreground = true;
        onConnectionStateChanged(0);
        advance(OUTGOING_BATCH_DELAY_MS);
        require(rpcs.size() == 1, "foreground resume must wake the queued proof");
        Rpc oldSession = rpcs.getLast();
        session++;
        offer(41);
        advance(OUTGOING_BATCH_DELAY_MS);
        oldSession.complete(response(40, 140), null);
        rpcs.getLast().complete(response(41, 141), null);
        advance(0);
        require(confirmed.equals(List.of(41)), "previous login callback must not affect the new session");

        reset();
        offer(50);
        advance(0); // The selected account has scheduled the batch.
        foreground = false;
        advance(OUTGOING_BATCH_DELAY_MS);
        require(rpcs.isEmpty(), "a selected account paused before the delay must not send");
        foreground = true;
        onConnectionStateChanged(0);
        advance(OUTGOING_BATCH_DELAY_MS);
        require(rpcs.getLast().ids().equals(List.of(50)), "resuming must pick up the proof queued before pausing");
        TLRPC.messages_Messages automatic = response(50, 150);
        automatic.messages.getFirst().offline = true;
        rpcs.getLast().complete(automatic, null);
        advance(0);
        require(confirmed.isEmpty() && finished.equals(Set.of(50)), "verified automatic replies retire the proof without clearing pending chat");

        reset();
        for (int id = 51; id <= 54; id++) offer(id);
        advance(OUTGOING_BATCH_DELAY_MS);
        var mixed = response(51, 151);
        mixed.messages.getFirst().via_business_bot_id = 1L << 34;
        var away = response(52, 152).messages.getFirst();
        away.offline = true;
        var shortcut = response(53, 153).messages.getFirst();
        shortcut.quick_reply_shortcut_id = 9;
        var scheduled = response(54, 154).messages.getFirst();
        scheduled.from_scheduled = true;
        mixed.messages.addAll(List.of(away, shortcut, scheduled));
        rpcs.getLast().complete(mixed, null);
        advance(0);
        require(finished.equals(Set.of(51, 52)) && confirmed.equals(List.of(53, 54)),
                "business and away replies must not resolve peers, manual shortcuts and delivered scheduled replies must");

        reset();
        foreground = false;
        Map<Integer, Long> flood = new LinkedHashMap<>();
        for (int id = 1; id <= 20; id++) flood.put(id, 100L + id);
        for (int id = 21; id <= 212; id++) flood.put(id, 700L);
        queueExactOutgoing(0, 10, session, 1, flood);
        advance(0);
        require(outgoingProofs[0].pending.size() == 22 && outgoingProofs[0].pending.containsKey(212),
                "one peer cannot displace other conversations");
        foreground = true;
        onConnectionRestored(0);
        advance(OUTGOING_BATCH_DELAY_MS);
        queueExactOutgoing(0, 10, session, 1, Map.of(214, 700L, 213, 700L));
        advance(0);
        rpcs.getLast().complete(null, new TLRPC.TL_error(500, "INTERNAL"));
        advance(0);
        require(!outgoingProofs[0].pending.containsKey(212) && outgoingProofs[0].pending.containsKey(1)
                && outgoingProofs[0].pending.containsKey(214), "stale retry cannot evict the newer proofs");

        reset();
        Map<Integer, Long> restored = new LinkedHashMap<>();
        for (int id = 1; id <= 2 * MAX_OUTGOING_PROOFS; id++) restored.put(id, 100L + id);
        queueExactOutgoing(0, 10, session, 1, restored);
        advance(OUTGOING_BATCH_DELAY_MS);
        require(rpcs.size() == 1 && rpcs.getLast().ids().size() == MAX_OUTGOING_PROOFS, "restored proofs retain the request cap");
        TLRPC.messages_Messages missing = new TLRPC.messages_Messages();
        for (int id : rpcs.getLast().ids()) {
            TLRPC.TL_messageEmpty message = new TLRPC.TL_messageEmpty();
            message.id = id;
            missing.messages.add(message);
        }
        rpcs.getLast().complete(missing, null);
        advance(OUTGOING_BATCH_DELAY_MS);
        require(rpcs.size() == 2 && rpcs.getLast().ids().getFirst() == MAX_OUTGOING_PROOFS + 1,
                "the remaining durable IDs must continue after the first restored batch");
        require(finished.size() == MAX_OUTGOING_PROOFS, "server-confirmed missing messages retire their durable IDs");
        System.out.println("PASS exact outgoing proof timeout, retries, flood delay, capped backlog and session isolation");
    }
"""


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--javac", default="javac")
    parser.add_argument("--java", default="java")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    source = (root / "TMessagesProj/src/main/java/org/telegram/messenger/WegramUnreplied.java").read_text(encoding="utf-8")
    history = (root / "TMessagesProj/src/main/java/org/telegram/messenger/WegramPrivateChatSenderHistory.java").read_text(encoding="utf-8")
    classifier = history[history.index("enum Evidence"):history.index("\n    }", history.index("static Evidence classify(")) + 6]
    start = source.index("private static final class OutgoingCandidate")
    end = source.index("    static void messageRemoved", start)
    constants = "\n".join(line for line in source.splitlines()
                          if "static final int" in line and "OUTGOING_" in line)
    harness = "import java.util.*;\npublic final class OutgoingProofFixture {\n"
    harness += "    private static final OutgoingProof[] outgoingProofs = new OutgoingProof[30];\n"
    harness += constants + "\n" + source[start:end] + FIXTURE.replace("/* PRODUCTION_CLASSIFIER */", classifier) + "\n}\n"
    with tempfile.TemporaryDirectory() as path:
        fixture = Path(path) / "OutgoingProofFixture.java"
        fixture.write_text(harness, encoding="utf-8")
        subprocess.run([args.javac, "-encoding", "UTF-8", str(fixture)], check=True)
        subprocess.run([args.java, "-cp", path, "OutgoingProofFixture"], check=True)


if __name__ == "__main__":
    main()

