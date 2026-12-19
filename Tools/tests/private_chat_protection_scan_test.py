#!/usr/bin/env python3
"""Exercise the real anti-spam scan and request state machine with controllable queues."""

import argparse
import json
from pathlib import Path
import re
import sqlite3
import subprocess
import tempfile


FRAGMENTS = (
    "static boolean isForeground(",
    "static boolean massEligible(",
    "static boolean matchesManual(",
    "private static void advanceAfterStorageCheck(",
    "private static void verifyMassStorage(",
    "private static void verifyMassBlock(",
    "private static void loadJob(",
    "private static void reconcilePending(",
    "private static void verifyRemoteHistory(",
    "private static void verifyLateOutgoing(",
    "private static void reserve(",

    "public static synchronized void onForegroundAccountChanged(",
    "static void onPolicyChanged(",
    "public static void onConnectionRestored(",
    "private static void wakeInbox(",
    "private static boolean scanCurrent(",
    "private static void cancelStaleHistoryCheck(",
    "private static long retryDeadline(",
    "private static void cancelRateLimitWake(",
    "private static void scheduleRateLimitWake(",
    "private static void deferReadRetry(",
    "private static void drain(",
    "private static boolean isEnabled(",
    "private static boolean isIncoming(",
    "private static long senderOf(",
    "private static Work evaluate(",
    "private static boolean isAfterActivation(",
    "private static void acknowledge(",
    "private static List<String> hiddenLinks(",
    "private static TLRPC.User currentUser(",
    "private static boolean eligibleUser(",
    "private static boolean protectedSender(",
    "private static boolean knownProtected(",
    "private static boolean manualReply(",
    "private static boolean sessionMatches(",
    "private static boolean stillAllowed(",
    "private static Status authorityFailed(",
    "private static void deleteHistoryPage(",
    "private static void afterHistoryRemoval(",
    "private static void blockAfterDelete(",
    "private static void send(Work work, TLObject request, Utilities.Callback<TLObject> completion)",
    "private static void send(Work work, TLObject request, Function",
    "private static Status interruptedStatus(",
    "private static void finish(Work work, Status status)",
    "private static void finish(Work work, Status status, boolean retry)",
    "private static final class Scan",
    "private static final class Work",
    "private static final class Key",
)


def java_block(java, prefix):
    start = java.index(prefix)
    first_brace = java.index("{", start)
    depth = 0
    for index in range(first_brace, len(java)):
        depth += (java[index] == "{") - (java[index] == "}")
        if not depth:
            return java[start:index + 1]
    raise AssertionError(f"Unclosed Java block: {prefix}")


FIXTURE = """
    static final class Row {
        long seq=1, peer=99;
        int mid=120, edit;
        boolean target,joint;
    }
    static final class WegramMassSpamKeys {
        static boolean externalSender(long peer){return true;}
        static List<String> keys(TLRPC.Message m) { return List.of("text:"+m.message); }
    }
    static final class WegramMassSpam {
        static long epoch;
        static boolean draft;
        static Row job;
        static Utilities.Callback<Boolean> saved;
        static long version(){return epoch;}
        static void changed(int a,Snapshot s){epoch++;}
        static void background(int a){}
        static void resume(int a,Snapshot s){}
        static boolean hasPendingInput(int a,long peer){return draft;}
        static boolean fresh(int a,Snapshot s,TLRPC.Message msg){return s.massSpamActive() && msg.date>110;}
        static void collect(int a,Snapshot s,long peer,TLRPC.Message msg,List<String> keys,
                            Set<Integer> proof, Utilities.Callback<Boolean> done){saved=done;}
        static Row next(int a,Snapshot s,long cursor){return job!=null&&job.seq>cursor ? job : null;}
        static void discard(Row j){if(job==j) job=null;}
        static List<Row> dialog(Row j){return job==j?List.of(j):List.of();}
        static boolean matches(int a,Snapshot s,Row r,PrivateChatProtectionInboxEntry item){
            return item!=null && item.message!=null && r.mid==item.message.id
                    && r.edit==item.message.edit_date && massEligible(a,s,item);
        }
    }
    static void begin(int a,long owner,long session,long revision,HistoryEntry h,Utilities.Callback<Boolean> done){
        done.run(true);
    }
    static int deletes;
    static void mirrorMessageRemoval(Work w){deletes++;}
    static void deleteMessage(Work w){mirrorMessageRemoval(w); finish(w,Status.SUCCESS);}
    static final class SystemClock { static long elapsedRealtime() { return now; } }
    static final class ApplicationLoader {
        static boolean isScreenOn = true, mainInterfacePaused = true, networkOnline = true;
        static boolean isNetworkOnline() { return networkOnline; }
    }
    static final class UserConfig {
        static final int MAX_ACCOUNT_COUNT = 30;
        static final UserConfig[] slots = {new UserConfig(11, 1), new UserConfig(12, 2)};
        static int selectedAccount;
        final long owner, session;
        UserConfig(long owner, long session) { this.owner = owner; this.session = session; }
        static boolean isAccountActivated(int account) { return account < slots.length; }
        static UserConfig getInstance(int account) { return slots[account]; }
        long getClientUserId() { return owner; }
        long getLocalDataSession(long id) { return owner == id ? session : 0; }
        boolean runForLocalDataSession(long id, long stamp, java.util.function.BooleanSupplier run) {
            return id == owner && stamp == session && run.getAsBoolean();
        }
    }
    static final class BackgroundConnectionPolicy {
        static boolean allowsAutomaticNetwork(int account) { return account == UserConfig.selectedAccount; }
    }
    static final class Utilities {
        interface Callback<T> { void run(T value); }
        static final Random random = new Random(1);
        static final Queue globalQueue = new Queue(), stageQueue = new Queue();
        static int parseInt(String value) { return Integer.parseInt(value.substring(value.lastIndexOf('_') + 1)); }
    }
    static final class Queue {
        record Task(Runnable run, long time) {}
        final List<Task> tasks = new ArrayList<>();
        void postRunnable(Runnable run) { postRunnable(run, 0); }
        void postRunnable(Runnable run, long delay) { tasks.add(new Task(run, now + delay)); }
        void cancelRunnable(Runnable run) { tasks.removeIf(task -> task.run == run); }
        boolean apply() {
            for (int index = 0; index < tasks.size(); index++) {
                if (tasks.get(index).time <= now) {
                    tasks.remove(index).run.run();
                    return true;
                }
            }
            return false;
        }
    }
    static class TLObject {}
    static final class ConnectionsManager {
        interface Reply { void accept(TLObject response, Error error); }
        record Error(int code, String text) {}
        static final int RequestFlagFailOnServerErrors = 1, DEFAULT_DATACENTER_ID = 0, ConnectionTypeGeneric = 1;
        static final ConnectionsManager[] managers = {new ConnectionsManager(), new ConnectionsManager()};
        static ConnectionsManager getInstanceIfCreated(int account) { return managers[account]; }
        final List<Reply> requests = new ArrayList<>();
        int cancelled;
        int sendRequestSync(TLObject request, Reply reply, Object quickAck, Object write, int flags,
                            int datacenter, int connection, boolean immediate) {
            requests.add(reply);
            return requests.size();
        }
        void cancelRequest(int token, boolean notify) { cancelled++; }
        void respond(Error error) { requests.getLast().accept(error == null ? new TLObject() : null, error); }
    }
    static final class TLRPC {
        static class TL_messages_getHistory extends TLObject { InputPeer peer; int limit; }
        static class TL_messages_getMessages extends TLObject { List<Integer> id = new ArrayList<>(); }
        static class InputPeer {}
        static class TL_contacts_block extends TLObject { InputPeer id; }
        static class TL_boolTrue extends TLObject {}
        static class TL_boolFalse extends TLObject {}
        static class TL_messages_affectedHistory extends TLObject { int offset, pts, pts_count; }
        static class Peer { long user_id; }
        static final class TL_peerUser extends Peer {}
        static final class TL_peerChannel extends Peer {}
        static class Message {
            boolean out, from_scheduled, offline, legacy;
            long via_business_bot_id;
            Object guestchat_via_from;
            Peer peer_id, from_id;
            int id, date, edit_date, send_state;
            String message;
            List<MessageEntity> entities;
        }
        static final class TL_message extends Message {}
        static final class TL_messageEmpty extends Message {}
        static final class TL_messageService extends Message {}
        static class messages_Messages extends TLObject {
            final List<Message> messages = new ArrayList<>();
            boolean inexact;
            int count;
        }
        static final class TL_messages_messages extends messages_Messages {}
        static final class TL_messages_messagesSlice extends messages_Messages {}
        static class MessageEntity { String url; }
        static final class TL_messageEntityTextUrl extends MessageEntity {}
        static class User { long id; boolean min, bot, contact, mutual_contact, deleted; String first_name, last_name; }
        static final class TL_userEmpty extends User {}
    }
    static final class MessageObject {
        static long getDialogId(TLRPC.Message message) { return message.peer_id.user_id; }
    }
    static final class MessagesController {
        static int cleared, blocked;
        final Map<Long,Object> dialogs_dict = new HashMap<>();
        static TLObject makeDeleteHistoryRequest(TLRPC.InputPeer peer, int bound, boolean justClear, boolean revoke) {
            check(bound == 100 && !justClear && !revoke, "keep original single-sided history bound");
            return new TLObject();
        }
        void applyAcknowledgedDeletedPrivateDialogRemoval(long peer, int bound) { cleared++; }
        void applyAcknowledgedPeerBlock(long peer) { blocked++; }
        static MessagesController getInstance(int account) { return nullSafeController; }
        static final MessagesController nullSafeController = new MessagesController();
        TLRPC.User getUser(long peer) { return null; }
        static boolean isSupportUser(TLRPC.User user) { return false; }
    }
    static final class ContactsController {
        static ContactsController getInstance(int account) { return contacts; }
        static final ContactsController contacts = new ContactsController();
        static String formatName(String first, String last) { return first; }
        boolean isContact(long peer) { return false; }
    }
    static final class UserObject {
        static String getPublicUsername(TLRPC.User user) { return ""; }
        static boolean isUserSelf(TLRPC.User user) { return false; }
        static boolean isDeleted(TLRPC.User user) { return user.deleted; }
    }
    static final class PrivateChatProtectionInboxEntry {
        final long peer, sequence;
        final int messageId;
        final TLRPC.Message message;
        final TLRPC.User user;
        PrivateChatProtectionInboxEntry(long sequence, TLRPC.Message message, TLRPC.User user) {
            this.peer = 99;
            this.sequence = sequence;
            this.messageId = (int) sequence;
            this.message = message;
            this.user = user;
        }
    }
    static final class MessagesStorage {
        static MessagesStorage getInstance(int account) { return slots[account]; }
        static class PrivateChatProtectionCheck {
            int bound;
            boolean needsFullHistory;
            ArrayList<Integer> unresolvedOutgoing = new ArrayList<>();
        }
        boolean complete;
        boolean manual;
        boolean checkHistory;
        PrivateChatProtectionInboxEntry persisted;
        PrivateChatProtectionInboxEntry readMassSpamEntry(long id,long session,long peer,int mid){return persisted;}
        PrivateChatProtectionCheck readPrivateChatProtectionBound(long id,long session,long peer,int mid,
                int edit,boolean whole,Set<Integer> proof){
            if (manual) return null;
            var result = new PrivateChatProtectionCheck();
            result.needsFullHistory = checkHistory && proof == null;
            return result;
        }
        boolean canDeleteMassSpamDialog(long id,long session,long peer, Set<Integer> ids){return complete;}
        boolean massSpamDialogGone(long id,long session,long peer){return complete;}
        Queue getStorageQueue(){return Utilities.globalQueue;}
        Utilities.Callback<Boolean> removal;
        void deleteAcknowledgedProtectedDialogIfUnchanged(long owner, long session, long peer, int bound) {
            check(peer == 99 && bound == 100 && session == UserConfig.slots[0].session, "scope local deletion");
        }
        void checkDeletedPrivateDialogRemoved(long peer, Utilities.Callback<Boolean> callback) { removal = callback; }
        static final MessagesStorage[] slots = {new MessagesStorage(), new MessagesStorage()};
        static MessagesStorage getInstanceIfCreated(int account) { return slots[account]; }
        final List<Long> acknowledged = new ArrayList<>();
        final List<Long> cleanup = new ArrayList<>();
        Utilities.Callback<List<PrivateChatProtectionInboxEntry>> loading;
        long cursor;
        int loads;
        void discardPrivateChatProtectionInboxWhenDisabled(long owner, long session) {
            cleanup.add(owner);
            cleanup.add(session);
        }
        void acknowledgePrivateChatProtection(long owner, long session, long sequence) { acknowledged.add(sequence); }
        void acknowledgePrivateChatProtection(long owner, long session, List<Long> entries) { acknowledged.addAll(entries); }
        void loadPrivateChatProtectionPage(long owner, long session, int enabledAt, long sequence, int limit,
                                             Utilities.Callback<List<PrivateChatProtectionInboxEntry>> callback) {
            if (loading != null) throw new AssertionError("overlapping same-account storage load");
            check(limit > 0 && limit <= 32, "bounded page size");
            cursor = sequence;
            loads++;
            loading = callback;
        }
        void reply(PrivateChatProtectionInboxEntry... entries) {
            var callback = loading;
            loading = null;
            callback.run(List.of(entries));
        }
    }
    enum Status { PENDING, FAILED, SUCCESS, PARTIAL }
    static class AndroidUtilities { static void runOnUIThread(Runnable r) { r.run(); } }
    static class WegramUnreplied {
        static void historyRemoved(int account, long owner, long session, long peer, int bound) {
            check(peer == 99 && bound == 100, "unreplied history stays bounded");
        }
    }
    static void applyPts(Key key, int pts, int count) {}
    static TLRPC.InputPeer getPeer(Work work) { return new TLRPC.InputPeer(); }
    enum Action { DELETE_MESSAGES, DELETE_CHAT, BLOCK_AND_DELETE_CHAT }
    record Match() {
        static Match massSpam(boolean target,boolean joint){return new Match();}
        boolean isMassSpam(){return true;}
    }
    record HistoryEntry(long peer, int msg, int date, String displayName, String username, Action action,
                        Match match, Status status, long attemptId) {}
    static final class Settings {
        boolean enabled = true;
        Action action = Action.DELETE_MESSAGES;
        Set<Long> allowlist = Set.of();
    }
    static final class Snapshot {
        final Settings settings = new Settings();
        final long owner, session, revision = 1;
        final int enabledAt = 100;
        Snapshot(UserConfig config) { owner = config.owner; session = config.session; }
        boolean mass;
        HistoryEntry previous;
        boolean massSpamActive(){return mass && settings.enabled;}
        Action massSpamAction(){return settings.action;}
        HistoryEntry receipt(long peer,int mid){return previous;}
        boolean hasRules() { return true; }
        boolean blocksAttempt(long peer, int message) { return false; }
        Match match(String name, String username, String body, List<String> hidden) {
            return "spam".equals(body) ? new Match() : null;
        }
    }
    static Snapshot cached(int account) { return snapshots[account]; }
    static Snapshot readForProcessing(int account, long owner, long session) {
        var row = snapshots[account];
        return row.owner == owner && row.session == session ? row : null;
    }
    static void record(int account, long owner, long session, HistoryEntry entry) { receipts.add(entry); }

    static long now;
    static final Snapshot[] snapshots = {new Snapshot(UserConfig.slots[0]), new Snapshot(UserConfig.slots[1])};
    static final List<HistoryEntry> receipts = new ArrayList<>();
    static void verifyStorage(Work work) {
        if(work.job!=null) verifyMassStorage(work);
        else checked.add(work);
    }
    static final List<Work> checked = new ArrayList<>();
    static int checks;
    static void check(boolean result, String detail) {
        if (!result) throw new AssertionError(detail);
        checks++;
    }
    static void pump() {
        for (int count = 0; count < 1000; count++) {
            if (!Utilities.globalQueue.apply() && !Utilities.stageQueue.apply()) return;
        }
        throw new AssertionError("unbounded callbacks");
    }
    static void changeForeground(int account, boolean paused) {
        UserConfig.selectedAccount = account;
        ApplicationLoader.mainInterfacePaused = paused;
        onForegroundAccountChanged();
        pump();
    }
    static PrivateChatProtectionInboxEntry row(int message, int date, int edit, boolean missing, boolean suspect) {
        var body = new TLRPC.TL_message();
        body.peer_id = new TLRPC.TL_peerUser();
        body.peer_id.user_id = 99;
        body.id = message;
        body.date = date;
        body.edit_date = edit;
        body.message = "spam";
        var user = new TLRPC.User();
        user.id = 99;
        return new PrivateChatProtectionInboxEntry(message, missing ? null : body, suspect ? null : user);
    }

    static TLRPC.TL_message privateMessage(int id, long peer, boolean outgoing) {
        var message = new TLRPC.TL_message();
        message.id = id;
        message.out = outgoing;
        message.peer_id = new TLRPC.TL_peerUser();
        message.peer_id.user_id = peer;
        return message;
    }

    static void checkOfficialReplyProvenance() {
        final long owner = 11, peer = 99;
        var incoming = privateMessage(7, owner, false);
        incoming.from_id = new TLRPC.TL_peerUser();
        incoming.from_id.user_id = peer;
        var offline = privateMessage(8, peer, true);
        offline.offline = true;
        var business = privateMessage(9, peer, true);
        business.via_business_bot_id = 2048;
        var manual = privateMessage(10, peer, true);
        var service = new TLRPC.TL_messageService();
        service.out = true;
        check(WegramPrivateChatSenderHistory.classify(incoming, true)
                == WegramPrivateChatSenderHistory.Evidence.NOT_OUTGOING, "incoming message is not a reply");
        check(WegramPrivateChatSenderHistory.classify(service, true)
                == WegramPrivateChatSenderHistory.Evidence.NOT_OUTGOING, "service rows are not replies");
        check(WegramPrivateChatSenderHistory.classify(offline, true)
                == WegramPrivateChatSenderHistory.Evidence.AUTOMATED, "offline and welcome replies are automated");
        check(WegramPrivateChatSenderHistory.classify(business, true)
                == WegramPrivateChatSenderHistory.Evidence.AUTOMATED, "business-bot replies are automated");
        check(WegramPrivateChatSenderHistory.classify(manual, false)
                == WegramPrivateChatSenderHistory.Evidence.UNKNOWN, "compact outgoing update cannot prove human origin");
        check(WegramPrivateChatSenderHistory.classify(manual, true)
                == WegramPrivateChatSenderHistory.Evidence.MANUAL, "authoritative outgoing user message proves human origin");
        manual.send_state = 1;
        check(WegramPrivateChatSenderHistory.classify(manual, true)
                == WegramPrivateChatSenderHistory.Evidence.UNKNOWN, "unconfirmed outgoing cannot prove a human reply");
        manual.send_state = 0;
        manual.legacy = true;
        check(WegramPrivateChatSenderHistory.classify(manual, true)
                == WegramPrivateChatSenderHistory.Evidence.UNKNOWN, "legacy records cannot prove outgoing provenance");
        manual.legacy = false;
        manual.guestchat_via_from = new Object();
        check(WegramPrivateChatSenderHistory.classify(manual, true)
                == WegramPrivateChatSenderHistory.Evidence.UNKNOWN, "guest-chat origin is ambiguous");
        manual.guestchat_via_from = null;
        manual.peer_id = new TLRPC.TL_peerChannel();
        check(WegramPrivateChatSenderHistory.classify(manual, true)
                == WegramPrivateChatSenderHistory.Evidence.UNKNOWN, "nonprivate peer cannot prove a private reply");
        manual.peer_id = new TLRPC.TL_peerUser();
        manual.peer_id.user_id = peer;
        check(WegramPrivateChatSenderHistory.classify(new TLRPC.TL_messageEmpty(), true)
                == WegramPrivateChatSenderHistory.Evidence.UNKNOWN, "missing message cannot prove provenance");

        var history = new TLRPC.TL_messages_messagesSlice();
        history.messages.addAll(List.of(business, incoming, offline));
        history.count = history.messages.size();
        check(Set.of(8, 9).equals(WegramPrivateChatSenderHistory.verifyRemote(history, owner, peer, 7)),
                "out-of-order automated replies preserve stranger status");
        check(WegramPrivateChatSenderHistory.verifyRemote(history, owner, peer, 6) == null,
                "history must contain the incoming message being checked");
        history.count++;
        check(WegramPrivateChatSenderHistory.verifyRemote(history, owner, peer, 7) == null,
                "partial history cannot prove stranger status");
        history.messages.add(manual);
        check(WegramPrivateChatSenderHistory.verifyRemote(history, owner, peer, 7) == null,
                "an authoritative manual reply prevents stranger cleanup");

        var late = new TLRPC.TL_messages_messages();
        late.messages.addAll(List.of(business, offline));
        check(Set.of(8, 9).equals(WegramPrivateChatSenderHistory.verifyExactAutomated(late, peer, Set.of(8, 9))),
                "exact lookup proves late offline and business-bot responses");
        check(WegramPrivateChatSenderHistory.verifyExactAutomated(late, peer, Set.of(8)) == null,
                "extra or missing message IDs cannot prove a late automated reply");
        check(WegramPrivateChatSenderHistory.verifyExactAutomated(late, peer + 1, Set.of(8, 9)) == null,
                "wrong private peer cannot prove a late automated reply");
        late.messages.set(1, business);
        check(WegramPrivateChatSenderHistory.verifyExactAutomated(late, peer, Set.of(8, 9)) == null,
                "duplicate IDs cannot establish complete exact proof");
        late.messages.set(1, manual);
        check(WegramPrivateChatSenderHistory.verifyExactAutomated(late, peer, Set.of(9, 10)) == null,
                "exact lookup rejects user-initiated responses");
        late.inexact = true;
        late.messages.set(1, offline);
        check(WegramPrivateChatSenderHistory.verifyExactAutomated(late, peer, Set.of(8, 9)) == null,
                "inexact late responses cannot authorize deletion");
    }

    static void testRetryAndRemoval() {
        var storage = MessagesStorage.slots[0];
        var network = ConnectionsManager.managers[0];
        storage.loading = null;
        changeForeground(0, false);
        storage.reply(row(90, 120, 0, false, true));
        pump();
        int loads = storage.loads;
        now += RPC_TIMEOUT_MS;
        pump();
        check(storage.loads == loads + 1 && storage.cursor == 0, "missing user retried while still online");
        storage.reply(row(90, 120, 0, false, true));
        pump();
        now += RPC_TIMEOUT_MS * 2;
        pump();
        check(storage.loads == loads + 1, "no infinite retry of unresolved user");
        wakeInbox(0);
        pump();
        storage.reply(row(91, 120, 0, false, false));
        pump();
        send(active, new TLObject(), raw -> new HashSet<>(), ignored -> { throw new AssertionError("timeout"); });
        pump();
        now += RPC_TIMEOUT_MS;
        pump();
        now += RPC_TIMEOUT_MS;
        pump();
        check(storage.loading != null && storage.cursor == 0, "read-only timeout gets one rescan");
        storage.reply();
        pump();
        for (boolean block : new boolean[]{false, true}) {
            for (boolean removed : new boolean[]{false, true}) {
                snapshots[0].settings.action = block ? Action.BLOCK_AND_DELETE_CHAT : Action.DELETE_CHAT;
                wakeInbox(0);
                pump();
                storage.reply(row(100, 120, 0, false, false));
                pump();
                int prior = receipts.size(), cleared = MessagesController.cleared, blocked = MessagesController.blocked;
                int sent = network.requests.size();
                active.maxMessageId = 100;
                active.reserved = true;
                storage.removal = null;
                deleteHistoryPage(active);
                pump();
                var firstPage = new TLRPC.TL_messages_affectedHistory();
                firstPage.offset = 1;
                network.requests.getLast().accept(firstPage, null);
                pump();
                check(storage.removal == null && receipts.size() == prior, "incomplete page cannot remove local data");
                now += REQUEST_GAP_MS;
                pump();
                network.requests.getLast().accept(new TLRPC.TL_messages_affectedHistory(), null);
                pump();
                check(receipts.size() == prior && storage.removal != null, "wait for local confirmation");
                storage.complete = removed;
                storage.removal.run(removed);
                pump();
                check(MessagesController.cleared == cleared + (removed ? 1 : 0), "preserve the newer dialog");
                boolean expectBlock = block && removed;
                if (expectBlock) {
                    check(receipts.size() == prior, "wait for block confirmation");
                    now += REQUEST_GAP_MS;
                    pump();
                    network.requests.getLast().accept(new TLRPC.TL_boolTrue(), null);
                    pump();
                }
                check(MessagesController.blocked == blocked + (expectBlock ? 1 : 0), "never block a surviving dialog");
                check(receipts.size() == prior + 1 && receipts.getLast().status == (removed ? Status.SUCCESS : Status.PARTIAL),
                        "newer messages stop escalation with a partial result");
                check(network.requests.size() == sent + (expectBlock ? 3 : 2), "no extra destructive request");
                now += REQUEST_GAP_MS;
                pump();
            }
        }
    }

    static void testMass() {
        Snapshot s=snapshots[0];
        s.mass=true;
        s.settings.action=Action.BLOCK_AND_DELETE_CHAT;
        var first=MessagesStorage.slots[0];
        var msg=row(120,120,0,false,false);
        msg.message.message="test advertisement";
        var old=row(121,109,112,false,false);
        old.message.message=msg.message.message;
        var processed=new ArrayList<Long>();
        check(evaluate(scan,old,processed)==null && processed.contains(121L),"edits cannot move preactivation messages into mass scope");
        snapshots[1].settings.allowlist=Set.of(99L);
        check(massEligible(0,s,msg) && !massEligible(1,snapshots[1],msg),"same peer, independent allowlists");
        var manual=evaluate(scan,row(122,120,0,false,false),processed);
        check(manual.candidate==null && manual.wholeChat(),"manual rule takes priority");
        Work w=evaluate(scan,msg,processed);
        active=w;
        check(w.candidate!=null && !w.wholeChat() && !processed.contains(120L),"discovery is not a destructive match");
        advanceAfterStorageCheck(w,new MessagesStorage.PrivateChatProtectionCheck());
        check(WegramMassSpam.saved!=null && !first.acknowledged.contains(120L),"ack waits for durable candidate");
        WegramMassSpam.saved.run(false);
        pump();
        check(!first.acknowledged.contains(120L),"failed persistence leaves native inbox intact");
        active=w=evaluate(scan,msg,processed);
        advanceAfterStorageCheck(w,new MessagesStorage.PrivateChatProtectionCheck());
        WegramMassSpam.saved.run(true);
        pump();
        check(first.acknowledged.contains(120L),"committed candidate acknowledged");
        first.persisted=msg;
        var net=ConnectionsManager.managers[0];
        for (String reason : List.of("contact","mutual","deleted","allowlist","min","unknown")) {
            WegramMassSpam.job=new Row();
            first.persisted=reason.equals("unknown") ? row(120,120,0,false,true) : msg;
            msg.user.contact=reason.equals("contact");
            msg.user.mutual_contact=reason.equals("mutual");
            msg.user.deleted=reason.equals("deleted");
            msg.user.min=reason.equals("min");
            s.settings.allowlist=reason.equals("allowlist")?Set.of(99L):Set.of();
            int before=net.requests.size();
            scan.jobCursor=0;
            drain();pump();
            boolean temporary=reason.equals("min") || reason.equals("unknown");
            check((WegramMassSpam.job!=null)==temporary && net.requests.size()==before && deletes==0,
                "protected vs temporary " + reason);
        }
        first.persisted=msg;
        first.checkHistory=true;
        for (String kind: List.of("other-peer","missing","inexact","manual")) {
            WegramMassSpam.job=new Row();
            scan.jobCursor=0;
            int before=net.requests.size();
            drain();pump();
            check(net.requests.size()==before+1,"one history request");
            var response=new TLRPC.TL_messages_messages();
            response.inexact=kind.equals("inexact");
            if (!kind.equals("missing")) response.messages.add(privateMessage(121,kind.equals("other-peer")?98:99,true));
            net.requests.getLast().accept(response,null);
            pump();
            check((WegramMassSpam.job==null)==kind.equals("manual") && deletes==0,
                  "discard only verified manual " + kind);
            now+=REQUEST_GAP_MS;pump();
        }
        first.checkHistory=false;
        first.manual=true;
        WegramMassSpam.job=new Row();
        scan.jobCursor=0;
        drain();pump();
        check(deletes==0,"human outgoing invalidates queued task");
        now+=REQUEST_GAP_MS;pump();
        first.manual=false;
        msg.message.edit_date=7;
        scan.jobCursor=0;
        drain();pump();
        check(deletes==0,"changed content cannot be deleted");
        msg.message.edit_date=0;
        for (boolean draft : List.of(true,false)){
            first.complete=draft;
            WegramMassSpam.draft=draft;
            WegramMassSpam.job=new Row();
            scan.jobCursor=0;
            drain();pump();
            check(receipts.getLast().action==Action.DELETE_MESSAGES && WegramMassSpam.job==null,
                    "draft or unrelated message vetoes whole chat and block");
            now+=REQUEST_GAP_MS;pump();
        }
        check(deletes==2,"one deletion per match");
        Snapshot partner=snapshots[1];
        partner.settings.allowlist=Set.of();
        partner.settings.action=Action.DELETE_MESSAGES;
        partner.mass=true;
        first.manual=false;
        check(s.massSpamAction()==Action.BLOCK_AND_DELETE_CHAT && partner.massSpamAction()==Action.DELETE_MESSAGES,
                "joint decisions never borrow the triggering account's action");
        first.complete=true;
        first.persisted=null;
        WegramMassSpam.draft=false;
        WegramMassSpam.job=new Row();
        scan.jobCursor=0;
        scan.hasMore=true;
        scan.pageFinished=true;
        drain();pump();
        check(first.loading!=null && scan.jobCursor==1,"confirmed work is not starved between pages");
        first.persisted=msg;
        first.complete=false;
        first.reply();pump();
        WegramMassSpam.job=new Row();
        scan.jobCursor=0;
        ApplicationLoader.networkOnline=false;
        drain();pump();
        check(deletes==2 && WegramMassSpam.job!=null,"offline work retained");
        ApplicationLoader.networkOnline=true;
        s.previous=new HistoryEntry(99,120,100,"","",Action.DELETE_MESSAGES,new Match(),Status.PENDING,52);
        int sent=net.requests.size();
        drain();pump();
        check(net.requests.size()==sent+1 && deletes==2,"pending result reconciled before retry");
        var absent=new TLRPC.TL_messages_messages();
        var missing=new TLRPC.TL_messageEmpty();missing.id=120;absent.messages.add(missing);
        net.requests.getLast().accept(absent,null);pump();
        check(net.requests.size()==sent+1 && WegramMassSpam.job==null && receipts.getLast().attemptId==52,
                "confirmed missing is mirrored once, no second destructive request");
    }
    public static void main(String[] args) {
        checkOfficialReplyProvenance();
        var first = MessagesStorage.slots[0];
        var other = MessagesStorage.slots[1];
        var network = ConnectionsManager.managers[0];
        changeForeground(0, true);
        check(first.loads == 0, "background does not load");
        changeForeground(0, false);
        check(first.loads == 1 && first.cursor == 0, "selected account starts at queue beginning");
        changeForeground(1, false);
        check(other.loads == 1, "another account has its own scan");
        first.reply(row(1, 101, 0, false, false));
        other.reply();
        pump();
        check(checked.isEmpty() && first.acknowledged.isEmpty(), "old scan callback cannot act or clear");

        changeForeground(0, false);
        first.reply(row(1, 99, 0, false, false), row(2, 101, 0, false, true),
                    row(3, 101, 0, true, false), row(4, 90, 101, false, false));
        pump();
        check(first.acknowledged.contains(1L) && first.acknowledged.contains(3L), "old and confirmed absent rows cleared");
        check(!first.acknowledged.contains(2L), "unknown user remains queued");
        check(checked.size() == 1 && checked.getFirst().key.messageId == 4,
                "post-activation edit may be matched");

        var reading = checked.getLast();
        send(reading, new TLObject(), raw -> new HashSet<>(), ignored -> { throw new AssertionError("stale authority"); });
        pump();
        check(network.requests.size() == 1, "authority read was submitted");
        changeForeground(0, true);
        network.respond(null);
        pump();
        check(!first.acknowledged.contains(4L), "read interrupted by background stays queued");
        check(network.cancelled == 1, "submitted read is cancelled when backgrounded");
        check(network.requests.size() == 1, "read result cannot submit a deletion after leaving");

        now += 500;
        changeForeground(0, false);
        first.reply(row(4, 90, 101, false, false));
        pump();
        var destructive = checked.getLast();
        send(destructive, new TLObject(), ignored -> finish(destructive, Status.SUCCESS));
        pump();
        changeForeground(1, false);
        network.respond(null);
        pump();
        check(network.cancelled == 1, "submitted deletion remains in flight after switching accounts");
        check(receipts.stream().anyMatch(receipt -> receipt.msg == 4 && receipt.status == Status.SUCCESS),
                "submitted deletion can finish after account switch");
        check(first.acknowledged.contains(4L) && !other.acknowledged.contains(4L),
                "late completion acknowledges only its owner");

        now += 500;
        pump();
        if (other.loading != null) { other.reply(); pump(); }
        changeForeground(0, false);
        first.reply(row(5, 101, 0, false, false));
        pump();
        var flooded = checked.getLast();
        send(flooded, new TLObject(), raw -> new HashSet<>(), ignored -> { throw new AssertionError("error callbacks"); });
        pump();
        network.respond(new ConnectionsManager.Error(420, "FLOOD_WAIT_120"));
        pump();
        check(!first.acknowledged.contains(5L), "rate-limited row stays queued for retry");
        check(networkRetryAfter[0] >= now + 120_000, "server flood interval respected");
        int loads = first.loads;
        now += 1000;
        pump();
        onConnectionRestored(0);
        pump();
        check(first.loads == loads, "gateway events during server flood interval cannot start work");
        now = networkRetryAfter[0];
        pump();
        check(first.loads == loads + 1 && first.cursor == 0, "single foreground wake retries from durable inbox");
        first.reply(row(5, 101, 0, false, false));
        pump();
        var secondFlood = checked.getLast();
        send(secondFlood, new TLObject(), raw -> new HashSet<>(), ignored -> { throw new AssertionError("error callback"); });
        pump();
        network.respond(new ConnectionsManager.Error(420, "FLOOD_WAIT_120"));
        pump();
        now += 500;
        pump();
        check(rateLimitWakeScan != null, "single timer belongs to current foreground account");
        changeForeground(1, false);
        check(rateLimitWakeScan == null, "leaving cancels the pending flood wait wake");
        UserConfig.slots[0] = new UserConfig(13, 3);
        snapshots[0] = new Snapshot(UserConfig.slots[0]);
        changeForeground(0, false);
        check(first.loads == loads + 2 && first.cursor == 0 && now < networkRetryAfter[0],
                "prior login flood wait cannot block new account in same slot");
        changeForeground(0, true);
        snapshots[1].settings.enabled = false;
        onPolicyChanged(1);
        check(first.cleanup.isEmpty() && other.cleanup.equals(List.of(12L, 2L)),
                "settled disable schedules cleanup for its owner and session without taking foreground");
        snapshots[1].settings.enabled = true;
        onPolicyChanged(1);
        check(other.cleanup.size() == 2, "enabled settings changes do not discard pending rows");
        testRetryAndRemoval();
        testMass();
        System.out.println("PASS " + checks + " anti-spam scan and official reply provenance assertions");
    }
}
"""


def check_inbox_retention(storage_source):
    storage = storage_source.read_text(encoding="utf-8")

    def sql(expression):
        return "".join(json.loads(value) for value in re.findall(r'"(?:[^"\\]|\\.)*"', expression))

    schema = java_block(storage, "private void ensurePrivateChatProtectionInbox(")
    statements = re.findall(r"database\.executeFast\((.*?)\)\.stepThis", schema, re.S)
    bound = int(re.search(r"PRIVATE_CHAT_PROTECTION_INBOX_LIMIT = ([\d_]+);", storage)[1].replace("_", ""))
    trim = sql(re.search(r"TRIM_PRIVATE_CHAT_PROTECTION_INBOX =\s*([^;]+);", storage)[1])
    capture = java_block(storage, "private boolean capturePrivateChatProtectionInternal(")
    insert = sql(re.search(r'statement = database\.executeFast\(("INSERT.*?)\);', capture, re.S)[1])
    savepoint, release, rollback, _ = re.findall(
        r'database\.executeFast\("((?:SAVEPOINT|RELEASE|ROLLBACK TO) wegram_private_chat_capture)"\)', capture)
    assert capture.index("trimPrivateChatProtectionInbox(owner)") < capture.index('database.executeFast("RELEASE')
    scan = java_block(storage, "private ArrayList<PrivateChatProtectionInboxEntry> readPrivateChatProtectionPage(")
    assert scan.index("trimPrivateChatProtectionInbox(owner)") < scan.index("database.queryFinalized")
    cleanup = java_block(storage, "void discardPrivateChatProtectionInboxWhenDisabled(")
    assert "canAccessPrivateChatProtectionInbox(owner, session)" in cleanup
    assert "activationForCapture(currentAccount, owner, session) == 0" in cleanup
    clear = sql(re.search(r'discard = database\.executeFast\(("DELETE.*?)\);', cleanup, re.S)[1])
    assert bound == 2000

    with sqlite3.connect(":memory:") as db:
        for statement in statements:
            db.execute(sql(statement))
        db.execute("CREATE TABLE messages_v2 (uid INTEGER, mid INTEGER, out INTEGER, PRIMARY KEY (uid, mid))")
        for owner in (11, 12):
            db.executemany("INSERT INTO wegram_private_chat_inbox (owner, peer, mid, edit_date, content_date)"
                           " VALUES (?, 99, ?, 0, 100)",
                           ((owner, mid) for mid in range(1, bound + 4)))
        db.execute(trim, (11, 11, bound))
        assert db.execute("SELECT MIN(mid), MAX(mid), COUNT(*) FROM wegram_private_chat_inbox WHERE owner = 11"
                          ).fetchone() == (4, bound + 3, bound), "upgraded inbox keeps newest pending references"
        assert db.execute("SELECT COUNT(*) FROM wegram_private_chat_inbox WHERE owner = 12").fetchone() == (bound + 3,)
        db.execute("INSERT INTO messages_v2 VALUES (99, ?, 0)", (bound + 4,))
        db.execute(insert, (11, 99, bound + 4, 0, 110, 99, bound + 4, 11, 99, bound + 4, 0))
        db.execute(trim, (11, 11, bound))
        assert db.execute("SELECT MIN(mid), MAX(mid), COUNT(*) FROM wegram_private_chat_inbox WHERE owner = 11"
                          ).fetchone() == (5, bound + 4, bound), "current capture stays within the owner's bound"
        old_seq = db.execute("SELECT seq FROM wegram_private_chat_inbox WHERE owner = 11 AND mid = ?",
                             (bound + 4,)).fetchone()[0]
        db.execute(insert, (11, 99, bound + 4, 0, 110, 99, bound + 4, 11, 99, bound + 4, 0))
        assert db.execute("SELECT seq FROM wegram_private_chat_inbox WHERE owner = 11 AND mid = ?",
                          (bound + 4,)).fetchone() == (old_seq,), "duplicate updates do not advance retention"
        db.execute(insert, (11, 99, bound + 4, 115, 115, 99, bound + 4, 11, 99, bound + 4, 115))
        db.execute("DELETE FROM wegram_private_chat_inbox WHERE owner = ? AND seq = ?", (11, old_seq))
        assert db.execute("SELECT edit_date FROM wegram_private_chat_inbox WHERE owner = 11 AND mid = ?",
                          (bound + 4,)).fetchone() == (115,), "late acknowledgment cannot remove a fresh edit"
        db.execute("INSERT INTO messages_v2 VALUES (99, ?, 0)", (bound + 5,))
        db.execute(savepoint)
        db.execute(insert, (11, 99, bound + 5, 0, 120, 99, bound + 5, 11, 99, bound + 5, 0))
        db.execute(trim, (11, 11, bound))
        db.execute(rollback)
        db.execute(release)
        assert db.execute("SELECT MIN(mid), MAX(mid), COUNT(*) FROM wegram_private_chat_inbox WHERE owner = 11"
                          ).fetchone() == (5, bound + 4, bound), "rollback preserves inbox contents before capture and trim"
        db.execute(clear, (11,))
        assert db.execute("SELECT owner, COUNT(*) FROM wegram_private_chat_inbox GROUP BY owner"
                          ).fetchall() == [(12, bound + 3)], "disable cleanup only discards its owner's pending references"
        assert db.execute("SELECT COUNT(*) FROM messages_v2").fetchone() == (2,), "retention does not delete any message"
        bounded = java_block(storage, "private void removeAcknowledgedProtectedHistory(")
        select = sql(re.search(r'database\.queryFinalized\((.*?),\s*did, after, bound, batchSize\)', bounded, re.S)[1])
        batch = int(re.search(r'batchSize = (\d+)', bounded)[1])
        assert 'markMessagesAsDeletedInternal(did, ids, false, 0, 0)' in bounded
        assert 'updateDialogsWithDeletedMessagesInternal(did, 0, ids, null)' in bounded
        assert 'getLocalDataSession(owner) != session' in bounded
        deletion = java_block(storage, "private void deleteDialog(long did, int messagesOnly, long expectedOwner")
        assert deletion.index("if (!requireDeletedUser)") < deletion.index("removeAcknowledgedProtectedHistory(") < deletion.index("SAVEPOINT")
        db.executemany("INSERT INTO messages_v2 VALUES (77, ?, 0)", ((mid,) for mid in range(1, 602)))
        db.executemany("INSERT INTO messages_v2 VALUES (?, ?, 1)", [(77, -4), (77, 0), (78, 600)])
        after, seen = 0, []
        while ids := [mid for mid, in db.execute(select, (77, after, 600, batch))]:
            assert len(ids) <= batch and ids[0] > after
            after = ids[-1]
            seen.extend(ids)
            db.executemany("DELETE FROM messages_v2 WHERE uid = 77 AND mid = ?", ((mid,) for mid in ids))
        assert seen == list(range(1, 601))
        assert db.execute("SELECT uid,mid FROM messages_v2 WHERE uid IN (77,78) ORDER BY uid,mid").fetchall() == [
            (77, -4), (77, 0), (77, 601), (78, 600)]
    print("PASS bounded history selection across batches, pending sends, new messages and other dialogs")
    print("PASS production anti-spam inbox capacity, upgrade, disable cleanup and owner isolation")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jdk", type=Path, required=True)
    args = parser.parse_args()
    source = Path(__file__).resolve().parents[2] / "TMessagesProj/src/main/java/org/telegram/messenger/WegramPrivateChatProtection.java"
    java = source.read_text(encoding="utf-8")
    check_inbox_retention(source.parent / "MessagesStorage.java")
    sender_history = (source.parent / "WegramPrivateChatSenderHistory.java").read_text(encoding="utf-8")
    fields = java[java.index("    private static final"):java.index("    private WegramPrivateChatProtection()")]
    with tempfile.TemporaryDirectory(prefix="wegram-protection-scan-") as folder:
        out = Path(folder)
        harness = out / "ProtectionScanTest.java"
        harness.write_text(
            "import java.util.*; import java.util.concurrent.atomic.AtomicBoolean; import java.util.function.Function;\n"
            + "public final class ProtectionScanTest {\n" + fields + "\n"
            + "\n".join(java_block(java, fragment) for fragment in FRAGMENTS)
            + "\nstatic " + java_block(sender_history, "final class WegramPrivateChatSenderHistory") + "\n" + FIXTURE,
            encoding="utf-8",
        )
        subprocess.run([args.jdk / "bin/javac", "-encoding", "UTF-8", "-d", out, harness], check=True)
        subprocess.run([args.jdk / "bin/java", "-cp", out, "ProtectionScanTest"], check=True)


if __name__ == "__main__":
    main()
