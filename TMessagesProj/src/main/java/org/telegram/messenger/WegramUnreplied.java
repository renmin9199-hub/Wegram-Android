package org.telegram.messenger;

import android.content.SharedPreferences;
import android.os.SystemClock;

import org.telegram.tgnet.ConnectionsManager;
import org.telegram.tgnet.TLObject;
import org.telegram.tgnet.TLRPC;

import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.HashSet;
import java.util.Iterator;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;
import java.util.Set;

/** Account-local collection of private conversations awaiting a confirmed human reply. */
public final class WegramUnreplied {
    public static final int TAB_ID = Integer.MAX_VALUE - 3;
    static final int MAX_OUTGOING_PROOFS = 96;
    private static final int OUTGOING_BATCH_DELAY_MS = 1200;
    private static final int OUTGOING_TIMEOUT_MS = 15_000;
    private static final int MAX_OUTGOING_RETRIES = 2;
    private static final int OUTGOING_PARK_MS = 60_000;
    private static final int MAX_HYDRATED_DIALOGS = 500;
    private static final long[] loadingSessions = new long[UserConfig.MAX_ACCOUNT_COUNT];
    private static final long[] loadingVersions = new long[UserConfig.MAX_ACCOUNT_COUNT];
    // Accessed only from stageQueue. Pending IDs can wait for an existing connection to become ready.
    private static final OutgoingProof[] outgoingProofs = new OutgoingProof[UserConfig.MAX_ACCOUNT_COUNT];
    // Only the selected account's local list details are held here, on the UI thread.
    private static Hydration hydration;

    private WegramUnreplied() {
    }

    private static final class LocalDialog {
        final int pendingMessageId;
        final TLRPC.Dialog dialog;
        final ArrayList<MessageObject> messages = new ArrayList<>();

        LocalDialog(int pendingMessageId, TLRPC.Dialog dialog) {
            this.pendingMessageId = pendingMessageId;
            this.dialog = dialog;
        }
    }

    private static final class Hydration {
        final int account;
        final long owner;
        final long session;
        final long version;
        final Map<Long, Integer> attempted = new HashMap<>();
        final Map<Long, LocalDialog> dialogs = new HashMap<>();
        boolean running;

        Hydration(int account, long owner, long session, long version) {
            this.account = account;
            this.owner = owner;
            this.session = session;
            this.version = version;
        }

        boolean matches(int account, long owner, long session, long version) {
            return this.account == account && this.owner == owner && this.session == session && this.version == version;
        }
    }

    static boolean eligibleUser(long owner, long peer, TLRPC.User user) {
        return MessagesStorage.isOrdinaryPrivateDialog(owner, peer) && user != null && user.id == peer
                && !(user instanceof TLRPC.TL_userEmpty) && !user.min && !user.bot
                && !UserObject.isUserSelf(user) && !UserObject.isDeleted(user) && !MessagesController.isSupportUser(user);
    }

    private static boolean trackedMessage(TLRPC.Message message) {
        return message instanceof TLRPC.TL_message
                || message instanceof TLRPC.TL_messageService
                && message.action instanceof TLRPC.TL_messageActionPhoneCall;
    }

    // A completed call in either direction resolves older requests. Keep this
    // separate from the manual-send evidence used by private chat protection.
    static boolean connectedCall(long owner, long peer, TLRPC.Message message) {
        if (!(message instanceof TLRPC.TL_messageService)
                || !(message.action instanceof TLRPC.TL_messageActionPhoneCall call)
                || call.duration <= 0 || call.reason instanceof TLRPC.TL_phoneCallDiscardReasonMissed
                || call.reason instanceof TLRPC.TL_phoneCallDiscardReasonBusy
                || message.id <= 0 || message.date <= 0 || message.send_state != 0
                || message.guestchat_via_from != null || message.offline || message.via_business_bot_id != 0
                || !(message.peer_id instanceof TLRPC.TL_peerUser) || MessageObject.isEphemeralMessageId(message.id)
                || !MessagesStorage.isOrdinaryPrivateDialog(owner, peer) || MessageObject.getDialogId(message) != peer) {
            return false;
        }
        if (message.peer_id.user_id != peer && (message.out || message.peer_id.user_id != owner)) return false;
        return message.from_id == null ? message.peer_id.user_id == peer
                : message.from_id instanceof TLRPC.TL_peerUser && message.from_id.user_id == (message.out ? owner : peer);
    }

    private static WegramUnrepliedStore.Event replyEvent(long owner, long peer, TLRPC.Message message) {
        return connectedCall(owner, peer, message)
                ? WegramUnrepliedStore.Event.suppressThrough(peer, message.id)
                : WegramUnrepliedStore.Event.manualOutgoing(peer, message);
    }

    static boolean incoming(TLRPC.Message message, long peer) {
        if (!trackedMessage(message) || message.out
                || (message.action instanceof TLRPC.TL_messageActionPhoneCall call
                && !(call.reason instanceof TLRPC.TL_phoneCallDiscardReasonMissed))
                || message.id <= 0 || message.date <= 0 || message.guestchat_via_from != null
                || !(message.peer_id instanceof TLRPC.TL_peerUser)) {
            return false;
        }
        long sender = message.from_id == null ? message.peer_id.user_id
                : message.from_id instanceof TLRPC.TL_peerUser ? message.from_id.user_id : 0;
        return sender == peer && MessageObject.getDialogId(message) == peer;
    }

    // A call received before this upgrade can still be unread, with no pending row.
    // Only consider the top record actually covered by this read, never older history.
    static void onCallRead(LocalAccountSession login, TLRPC.Dialog dialog, int readThrough) {
        if (dialog.id <= 0 || dialog.top_message <= 0 || readThrough < dialog.top_message
                || hasUnread(dialog) || !login.isCurrent()) return;
        MessagesController controller = MessagesController.getInstance(login.account());
        List<MessageObject> top = controller.dialogMessage.get(dialog.id);
        if (top == null || top.size() != 1 || top.get(0) == null) return;
        TLRPC.Message message = top.get(0).messageOwner;
        if (!(message instanceof TLRPC.TL_messageService) || message.id != dialog.top_message
                || controller.blockePeers.indexOfKey(dialog.id) >= 0) return;
        WegramUnrepliedStore.Snapshot snapshot = WegramUnrepliedStore.snapshot(login.account());
        WegramUnrepliedStore.Pending pending = snapshot == null ? null : snapshot.get(dialog.id);
        if ((pending == null || pending.messageId < message.id)
                && (incoming(message, dialog.id) || pending != null && connectedCall(login.owner(), dialog.id, message))) {
            observeBatch(login.account(), login.owner(), login.generation(), Collections.singletonList(message), true);
        }
    }

    /** Identity of a native getDialogs request, captured before sending it. No history RPCs. */
    static final class DialogPage {
        final int account;
        final long owner, session, version;
        final int since;
        private LinkedHashMap<Long, Integer> automaticTops;

        private DialogPage(int account, long owner, long session, long version, int since) {
            this.account = account;
            this.owner = owner;
            this.session = session;
            this.version = version;
            this.since = since;
        }

        boolean current() {
            return WegramUnrepliedStore.isTrackingVersion(account, owner, session, version);
        }

        private synchronized void rememberTop(long peer, int id, boolean automated) {
            if (automaticTops == null) {
                if (!automated) return;
                automaticTops = new LinkedHashMap<>();
            }
            if (automaticTops.getOrDefault(peer, 0) > id) return;
            if (!automated) {
                automaticTops.remove(peer);
            } else {
                automaticTops.put(peer, id);
                if (automaticTops.size() > MAX_HYDRATED_DIALOGS) {
                    automaticTops.remove(automaticTops.keySet().iterator().next());
                }
            }
        }

        synchronized int automaticTop(long peer) {
            return automaticTops == null ? 0 : automaticTops.getOrDefault(peer, 0);
        }

        // A reset replaces the local history with just the top. Reuse an ordinary
        // getHistory response only when it reaches that exact automatic message
        // or starts immediately before it. Private message IDs need not be consecutive.
        void acceptHistory(long peer, int top, TLRPC.messages_Messages history, boolean immediatelyBefore) {
            if (since <= 0 || top <= 0 || top != automaticTop(peer) || !current() || history.inexact
                    || !(history instanceof TLRPC.TL_messages_messages || history instanceof TLRPC.TL_messages_messagesSlice)
                    || !eligibleUser(owner, peer, MessagesController.getInstance(account).getUser(peer))) return;
            int previous = top;
            boolean anchored = immediatelyBefore;
            for (TLRPC.Message message : history.messages) {
                if (!trackedMessage(message) || message.id <= 0 || message.send_state != 0
                        || MessageObject.isEphemeralMessageId(message.id) || !(message.peer_id instanceof TLRPC.TL_peerUser)
                        || MessageObject.getDialogId(message) != peer) return;
                boolean automatic = WegramPrivateChatSenderHistory.classify(message, true)
                        == WegramPrivateChatSenderHistory.Evidence.AUTOMATED;
                if (!anchored) {
                    if (message.id != top || !automatic) return;
                    anchored = true;
                    continue;
                }
                if (message.id >= previous) return;
                previous = message.id;
                if (automatic) continue;
                WegramUnrepliedStore.Event event = incoming(message, peer)
                        ? WegramUnrepliedStore.Event.incoming(peer, message.id, message.date)
                        : replyEvent(owner, peer, message);
                if (event == null || message.date <= 0 || automaticTop(peer) != top) return;
                rememberTop(peer, top, false);
                if (message.date >= since) {
                    WegramUnrepliedStore.recordEvents(account, owner, session, version, Collections.singletonList(event), null);
                } else if (message.out || connectedCall(owner, peer, message)) {
                    WegramUnrepliedStore.recordDialogPage(account, owner, session, version,
                            Collections.emptyList(), Collections.singletonList(event));
                }
                return;
            }
        }

        void accept(List<TLRPC.Dialog> dialogs, List<TLRPC.Message> messages, List<TLRPC.User> users) {
            if (!current() || messages.isEmpty()) return;
            Map<Long, Integer> tops = new HashMap<>();
            for (TLRPC.Dialog dialog : dialogs) {
                if (dialog.peer instanceof TLRPC.TL_peerUser && dialog.top_message > 0) {
                    tops.merge(dialog.peer.user_id, dialog.top_message, Math::max);
                }
            }
            if (tops.isEmpty()) return;
            Map<Long, TLRPC.User> people = new HashMap<>();
            for (TLRPC.User user : users) people.put(user.id, user);
            List<WegramUnrepliedStore.Event> fresh = new ArrayList<>(), tracked = new ArrayList<>();
            for (TLRPC.Message message : messages) {
                if (!trackedMessage(message) || !(message.peer_id instanceof TLRPC.TL_peerUser)
                        || message.id <= 0 || MessageObject.isEphemeralMessageId(message.id)) continue;
                long peer = MessageObject.getDialogId(message);
                if (tops.getOrDefault(peer, 0) != message.id) continue;
                TLRPC.User user = people.get(peer);
                if (user == null || user.min) user = MessagesController.getInstance(account).getUser(peer);
                if (!eligibleUser(owner, peer, user)) continue;
                if (since > 0 && message.date >= since) {
                    rememberTop(peer, message.id, WegramPrivateChatSenderHistory.classify(message, true)
                            == WegramPrivateChatSenderHistory.Evidence.AUTOMATED);
                }
                WegramUnrepliedStore.Event event = incoming(message, peer)
                        ? WegramUnrepliedStore.Event.incoming(peer, message.id, message.date)
                        : replyEvent(owner, peer, message);
                if (event == null) continue;
                // Only a documented gap can introduce a previously untracked peer. Historical
                // pages may still correct an older pending row using a complete top message.
                (since > 0 && message.date >= since ? fresh : tracked).add(event);
            }
            WegramUnrepliedStore.recordDialogPage(account, owner, session, version, fresh, tracked);
        }
    }

    static DialogPage capturePage(int account, int since) {
        UserConfig config = UserConfig.getInstance(account);
        long owner = config.getClientUserId();
        long session = config.getLocalDataSession(owner);
        long version = WegramUnrepliedStore.trackingVersion(account, owner, session);
        if (version == WegramUnrepliedStore.NO_TRACKING) return null;
        int logout = WegramUnrepliedStore.logoutDate(owner);
        if (logout > 0 && (since <= 0 || logout < since)) since = logout;
        return new DialogPage(account, owner, session, version, since);
    }

    static void observeBatch(int account, long owner, long session, List<TLRPC.Message> messages, boolean full) {
        long version = WegramUnrepliedStore.trackingVersion(account, owner, session);
        if (version == WegramUnrepliedStore.NO_TRACKING) return;
        // Keep both watermarks: a later incoming can be deleted, and a prior
        // manual response must still prevent the older incoming from returning.
        Map<Long, TLRPC.Message> incoming = new HashMap<>(), outgoing = new HashMap<>();
        for (TLRPC.Message message : messages) {
            if (!trackedMessage(message) || message.id <= 0
                    || !(message.peer_id instanceof TLRPC.TL_peerUser) || MessageObject.isEphemeralMessageId(message.id)) continue;
            long peer = MessageObject.getDialogId(message);
            if (!MessagesStorage.isOrdinaryPrivateDialog(owner, peer)) continue;
            boolean connected = full && connectedCall(owner, peer, message);
            if (!connected && message.out) {
                if (!full || message.peer_id.user_id != peer || WegramPrivateChatSenderHistory.classify(message, true)
                        != WegramPrivateChatSenderHistory.Evidence.MANUAL) continue;
            } else if (!connected && !incoming(message, peer)) continue;
            Map<Long, TLRPC.Message> target = connected || message.out ? outgoing : incoming;
            TLRPC.Message previous = target.get(peer);
            if (previous == null || previous.id < message.id) target.put(peer, message);
        }
        if (!incoming.isEmpty() || !outgoing.isEmpty()) {
            recordObserved(account, owner, session, version, incoming, outgoing);
        }
        if (!full) checkCompactOutgoing(account, owner, session, version, messages);
    }

    private static void recordObserved(int account, long owner, long session, long version,
                                       Map<Long, TLRPC.Message> incoming, Map<Long, TLRPC.Message> outgoing) {
        MessagesController controller = MessagesController.getInstance(account);
        Set<Long> peers = new HashSet<>(incoming.keySet());
        peers.addAll(outgoing.keySet());
        ArrayList<Long> missing = new ArrayList<>();
        for (long peer : peers) {
            TLRPC.User user = controller.getUser(peer);
            if (user == null || user.min) missing.add(peer);
        }
        MessagesStorage storage = MessagesStorage.getInstance(account);
        Runnable collect = () -> {
            if (!WegramUnrepliedStore.isTrackingVersion(account, owner, session, version)) return;
            Map<Long, TLRPC.User> stored = new HashMap<>();
            if (!missing.isEmpty()) {
                ArrayList<TLRPC.User> users = new ArrayList<>();
                try {
                    // Avoid the storage helper's cache-only shortcut for lists over 50:
                    // a cached min user still requires the complete row.
                    for (int i = 0; i < missing.size(); i += 50) {
                        if (!WegramUnrepliedStore.isTrackingVersion(account, owner, session, version)) return;
                        storage.getUsersInternal(new ArrayList<>(missing.subList(i, Math.min(i + 50, missing.size()))), users);
                    }
                } catch (Exception error) {
                    FileLog.e(error);
                }
                for (TLRPC.User user : users) stored.put(user.id, user);
            }
            List<WegramUnrepliedStore.Event> events = new ArrayList<>();
            for (long peer : peers) {
                TLRPC.User user = controller.getUser(peer);
                if (!eligibleUser(owner, peer, user != null && !user.min ? user : stored.get(peer))) continue;
                TLRPC.Message in = incoming.get(peer), out = outgoing.get(peer);
                if (in != null) events.add(WegramUnrepliedStore.Event.incoming(peer, in.id, in.date));
                if (out != null) events.add(replyEvent(owner, peer, out));
            }
            WegramUnrepliedStore.recordEvents(account, owner, session, version, events, null);
        };
        if (missing.isEmpty() || Thread.currentThread() == storage.getStorageQueue()) {
            collect.run();
        } else {
            storage.getStorageQueue().postRunnable(collect);
        }
    }

    static void manualOutgoing(int account, List<TLRPC.Message> messages, boolean hasFullProvenance) {
        if (messages.isEmpty()) {
            return;
        }
        UserConfig config = UserConfig.getInstance(account);
        long owner = config.getClientUserId();
        long session = config.getLocalDataSession(owner);
        long version = WegramUnrepliedStore.trackingVersion(account, owner, session);
        manualOutgoing(account, owner, session, version, messages, hasFullProvenance);
    }

    private static void manualOutgoing(int account, long owner, long session, long version,
                                        List<TLRPC.Message> messages, boolean hasFullProvenance) {
        if (!WegramUnrepliedStore.isTrackingVersion(account, owner, session, version)) {
            return;
        }
        if (!hasFullProvenance) {
            checkCompactOutgoing(account, owner, session, version, messages);
            return;
        }
        Map<Long, TLRPC.Message> outgoing = new HashMap<>();
        for (TLRPC.Message message : messages) {
            if (!(message instanceof TLRPC.TL_message) || !message.out || message.id <= 0
                    || MessageObject.isEphemeralMessageId(message.id)
                    || !(message.peer_id instanceof TLRPC.TL_peerUser)) {
                continue;
            }
            long peer = MessageObject.getDialogId(message);
            if (message.peer_id.user_id != peer || !MessagesStorage.isOrdinaryPrivateDialog(owner, peer)) {
                continue;
            }
            if (WegramPrivateChatSenderHistory.classify(message, true) != WegramPrivateChatSenderHistory.Evidence.MANUAL) continue;
            TLRPC.Message previous = outgoing.get(peer);
            if (previous == null || message.id > previous.id) outgoing.put(peer, message);
        }
        if (!outgoing.isEmpty()) {
            recordObserved(account, owner, session, version, Collections.emptyMap(), outgoing);
        }
    }

    static void checkCompactOutgoing(int account, long owner, long session, long version, List<TLRPC.Message> messages) {
        if (!WegramUnrepliedStore.isTrackingVersion(account, owner, session, version)) {
            return;
        }
        ProofBudget budget = new ProofBudget();
        for (TLRPC.Message message : messages) {
            if (message == null || !message.out || message.id <= 0 || !(message.peer_id instanceof TLRPC.TL_peerUser)) {
                continue;
            }
            long peer = MessageObject.getDialogId(message);
            if (MessagesStorage.isOrdinaryPrivateDialog(owner, peer) && canCheckExactOutgoing(message, peer, 0)) {
                budget.offer(peer, message.id);
            }
        }
        Map<Integer, Long> candidates = budget.batch();
        if (candidates.isEmpty()) return;
        // Earlier inbound updates are accepted on the native storage queue. A missing user
        // may need a batched lookup on the account storage queue before the event reaches the tracking store.
        // Follow both queues in order so a quick reply cannot overtake that event.
        MessagesStorage.getInstance(account).getStorageQueue().postRunnable(() -> {
            if (!WegramUnrepliedStore.isTrackingVersion(account, owner, session, version)) return;
            Utilities.globalQueue.postRunnable(() -> {
                if (!WegramUnrepliedStore.isTrackingVersion(account, owner, session, version)) return;
                WegramUnrepliedStore.selectPendingOutgoing(account, owner, session, version, candidates,
                        matched -> queueExactOutgoing(account, owner, session, version, matched));
            });
        });
    }

    static boolean canCheckExactOutgoing(TLRPC.Message message, long peer, int after) {
        return message instanceof TLRPC.TL_message && message.out && message.id > after
                && !MessageObject.isEphemeralMessageId(message.id) && message.send_state == 0
                && message.peer_id instanceof TLRPC.TL_peerUser && message.peer_id.user_id == peer
                && WegramPrivateChatSenderHistory.classify(message, false) == WegramPrivateChatSenderHistory.Evidence.UNKNOWN;
    }

    /** Allocate one proof per conversation before taking a second from any conversation. */
    static final class ProofBudget {
        private final Map<Long, ArrayList<Integer>> byPeer = new LinkedHashMap<>();

        boolean hasRoom() {
            return byPeer.size() < 2 * MAX_OUTGOING_PROOFS;
        }

        void offer(long peer, int id) {
            if (!hasRoom() && !byPeer.containsKey(peer)) return;
            ArrayList<Integer> candidates = byPeer.computeIfAbsent(peer, unused -> new ArrayList<>(2));
            if (candidates.contains(id)) return;
            if (candidates.isEmpty() || id > candidates.get(0)) {
                if (candidates.size() == 2) candidates.remove(1);
                candidates.add(0, id);
            } else if (candidates.size() == 1) {
                candidates.add(id);
            } else if (id > candidates.get(1)) {
                candidates.set(1, id);
            }
        }

        Map<Integer, Long> batch() {
            Map<Integer, Long> result = new LinkedHashMap<>();
            for (int offset = 0; offset < 2; offset++) {
                for (Map.Entry<Long, ArrayList<Integer>> entry : byPeer.entrySet()) {
                    if (entry.getValue().size() <= offset) continue;
                    result.putIfAbsent(entry.getValue().get(offset), entry.getKey());
                    if (result.size() == MAX_OUTGOING_PROOFS * 2) return result;
                }
            }
            return result;
        }
    }

    private static final class OutgoingCandidate {
        final long peer;
        int failures;
        long retryAt;

        OutgoingCandidate(long peer) {
            this.peer = peer;
        }
    }

    private static final class OutgoingAttempt {
        final ConnectionsManager connection;
        final Map<Integer, OutgoingCandidate> sent;
        int token;
        Runnable timeout;

        OutgoingAttempt(ConnectionsManager connection, Map<Integer, OutgoingCandidate> sent) {
            this.connection = connection;
            this.sent = sent;
        }
    }

    private static final class OutgoingProof {
        final long owner;
        final long session;
        final long version;
        final Map<Integer, OutgoingCandidate> pending = new LinkedHashMap<>();
        OutgoingAttempt inFlight;
        Runnable scheduled;
        long scheduledAt;
        long floodWaitUntil;

        OutgoingProof(long owner, long session, long version) {
            this.owner = owner;
            this.session = session;
            this.version = version;
        }

        boolean matches(long owner, long session, long version) {
            return this.owner == owner && this.session == session && this.version == version;
        }
    }

    static void queueExactOutgoing(int account, long owner, long session, long version, Map<Integer, Long> candidates) {
        if (candidates.isEmpty() || !WegramUnrepliedStore.isTrackingVersion(account, owner, session, version)) {
            return;
        }
        Utilities.stageQueue.postRunnable(() -> {
            if (!WegramUnrepliedStore.isTrackingVersion(account, owner, session, version)) {
                return;
            }
            OutgoingProof proof = outgoingProofs[account];
            if (proof == null || !proof.matches(owner, session, version)) {
                clearExactOutgoing(account, proof);
                outgoingProofs[account] = proof = new OutgoingProof(owner, session, version);
            }
            for (Map.Entry<Integer, Long> candidate : candidates.entrySet()) {
                int id = candidate.getKey();
                if (proof.pending.containsKey(id) || proof.inFlight != null && proof.inFlight.sent.containsKey(id)) {
                    continue;
                }
                offerProof(proof, id, new OutgoingCandidate(candidate.getValue()));
            }
            scheduleExactOutgoing(account);
        });
    }

    // Keep a second candidate in case the newest one is an automatic reply.
    // Do not disturb IDs owned by an active RPC. Retried IDs obey the same budget.
    private static void offerProof(OutgoingProof proof, int id, OutgoingCandidate candidate) {
        int oldest = 0;
        int count = 0;
        for (Map.Entry<Integer, OutgoingCandidate> entry : proof.pending.entrySet()) {
            if (entry.getValue().peer != candidate.peer) continue;
            if (count++ == 0 || entry.getKey() < oldest) oldest = entry.getKey();
        }
        if (count >= 2) {
            if (id <= oldest) return;
            proof.pending.remove(oldest);
        }
        int inFlight = proof.inFlight == null ? 0 : proof.inFlight.sent.size();
        if (proof.pending.size() + inFlight >= MAX_OUTGOING_PROOFS * 2 && !evictParkedOutgoing(proof)) return;
        proof.pending.put(id, candidate);
    }

    private static boolean evictParkedOutgoing(OutgoingProof proof) {
        for (Iterator<OutgoingCandidate> pending = proof.pending.values().iterator(); pending.hasNext(); ) {
            if (pending.next().failures > MAX_OUTGOING_RETRIES) {
                // A parked proof remains unresolved. Prefer a new candidate at the memory limit.
                pending.remove();
                return true;
            }
        }
        return false;
    }


    public static void onConnectionStateChanged(int account) {
        onConnectionRestored(account);
    }

    public static void onConnectionRestored(int account) {
        if (!canSendExactOutgoing(account) || existingProofConnection(account) == null) return;
        Utilities.stageQueue.postRunnable(() -> {
            OutgoingProof proof = outgoingProofs[account];
            if (proof == null || !canSendExactOutgoing(account) || existingProofConnection(account) == null) {
                return;
            }
            for (OutgoingCandidate candidate : proof.pending.values()) {
                if (candidate.failures > MAX_OUTGOING_RETRIES) {
                    // A real foreground/reconnect signal may re-arm a parked proof, never
                    // shorten its cooldown. No timer is left running while it stays parked.
                    candidate.failures = 0;
                }
            }
            scheduleExactOutgoing(account);
        });
    }

    private static boolean canSendExactOutgoing(int account) {
        return ApplicationLoader.isAccountScreenVisible() && WegramUnrepliedStore.isVisible(account);
    }

    private static ConnectionsManager existingProofConnection(int account) {
        ConnectionsManager connection = ConnectionsManager.getInstanceIfCreated(account);
        return connection != null && connection.getConnectionState() == ConnectionsManager.ConnectionStateConnected
                && BackgroundConnectionPolicy.allowsAutomaticNetwork(account) ? connection : null;
    }

    private static boolean currentProof(int account, OutgoingProof proof) {
        return outgoingProofs[account] == proof
                && WegramUnrepliedStore.isTrackingVersion(account, proof.owner, proof.session, proof.version);
    }

    private static void clearExactOutgoing(int account, OutgoingProof proof) {
        outgoingProofs[account] = null;
        if (proof == null) {
            return;
        }
        if (proof.scheduled != null) {
            Utilities.stageQueue.cancelRunnable(proof.scheduled);
        }
        if (proof.inFlight != null) {
            Utilities.stageQueue.cancelRunnable(proof.inFlight.timeout);
            proof.inFlight.connection.cancelRequest(proof.inFlight.token, true);
        }
    }

    private static void scheduleExactOutgoing(int account) {
        OutgoingProof proof = outgoingProofs[account];
        if (proof == null) {
            return;
        }
        if (!currentProof(account, proof)) {
            clearExactOutgoing(account, proof);
            return;
        }
        if (proof.pending.isEmpty() || proof.inFlight != null || !canSendExactOutgoing(account)
                || existingProofConnection(account) == null) {
            return;
        }
        long earliest = Long.MAX_VALUE;
        for (OutgoingCandidate candidate : proof.pending.values()) {
            if (candidate.failures <= MAX_OUTGOING_RETRIES) {
                earliest = Math.min(earliest, candidate.retryAt);
            }
        }
        if (earliest == Long.MAX_VALUE) {
            return;
        }
        long now = SystemClock.elapsedRealtime();
        long scheduledAt = Math.max(now + OUTGOING_BATCH_DELAY_MS, Math.max(earliest, proof.floodWaitUntil));
        if (proof.scheduled != null) {
            if (proof.scheduledAt <= scheduledAt) {
                return;
            }
            Utilities.stageQueue.cancelRunnable(proof.scheduled);
        }
        proof.scheduled = () -> sendExactOutgoing(account, proof);
        proof.scheduledAt = scheduledAt;
        Utilities.stageQueue.postRunnable(proof.scheduled, scheduledAt - now);
    }

    private static void sendExactOutgoing(int account, OutgoingProof proof) {
        proof.scheduled = null;
        ConnectionsManager connection = existingProofConnection(account);
        if (!currentProof(account, proof) || connection == null || !canSendExactOutgoing(account)) {
            return;
        }
        long now = SystemClock.elapsedRealtime();
        if (now < proof.floodWaitUntil) {
            scheduleExactOutgoing(account);
            return;
        }
        Map<Integer, OutgoingCandidate> sent = new LinkedHashMap<>();
        for (Map.Entry<Integer, OutgoingCandidate> entry : proof.pending.entrySet()) {
            OutgoingCandidate candidate = entry.getValue();
            if (candidate.failures <= MAX_OUTGOING_RETRIES && candidate.retryAt <= now) {
                sent.put(entry.getKey(), candidate);
                if (sent.size() == MAX_OUTGOING_PROOFS) break;
            }
        }
        if (sent.isEmpty()) {
            scheduleExactOutgoing(account);
            return;
        }
        proof.pending.keySet().removeAll(sent.keySet());
        OutgoingAttempt attempt = new OutgoingAttempt(connection, sent);
        proof.inFlight = attempt;
        TLRPC.TL_messages_getMessages request = new TLRPC.TL_messages_getMessages();
        request.id.addAll(sent.keySet());
        boolean submitted = UserConfig.getInstance(account).runForLocalDataSession(proof.owner, proof.session, () -> {
            if (!currentProof(account, proof) || !canSendExactOutgoing(account)
                    || existingProofConnection(account) != connection) {
                return false;
            }
            attempt.token = connection.sendRequestSync(request,
                    (response, error) -> finishExactOutgoing(account, proof, attempt, response, error, false),
                    null, null, ConnectionsManager.RequestFlagFailOnServerErrors, ConnectionsManager.DEFAULT_DATACENTER_ID,
                    ConnectionsManager.ConnectionTypeGeneric, true);
            return true;
        });
        if (!submitted) {
            proof.inFlight = null;
            proof.pending.putAll(sent);
            return;
        }
        attempt.timeout = () -> finishExactOutgoing(account, proof, attempt, null, null, true);
        Utilities.stageQueue.postRunnable(attempt.timeout, OUTGOING_TIMEOUT_MS);
    }

    private static void finishExactOutgoing(int account, OutgoingProof proof, OutgoingAttempt attempt,
            TLObject response, TLRPC.TL_error error, boolean timedOut) {
        if (outgoingProofs[account] != proof || proof.inFlight != attempt) {
            return;
        }
        proof.inFlight = null;
        Utilities.stageQueue.cancelRunnable(attempt.timeout);
        if (timedOut) {
            attempt.connection.cancelRequest(attempt.token, true);
        }
        if (!currentProof(account, proof)) {
            clearExactOutgoing(account, proof);
            return;
        }
        if (error == null && response instanceof TLRPC.messages_Messages) {
            Map<Integer, OutgoingCandidate> unresolved = new LinkedHashMap<>(attempt.sent);
            List<TLRPC.Message> confirmed = new ArrayList<>();
            Set<Integer> finished = new HashSet<>();
            for (TLRPC.Message message : ((TLRPC.messages_Messages) response).messages) {
                if (message == null) continue;
                OutgoingCandidate candidate = unresolved.get(message.id);
                if (candidate == null) continue;
                if (message instanceof TLRPC.TL_messageEmpty) {
                    unresolved.remove(message.id);
                    finished.add(message.id);
                } else if (message instanceof TLRPC.TL_message && message.out
                        && message.peer_id instanceof TLRPC.TL_peerUser
                        && message.peer_id.user_id == candidate.peer && MessageObject.getDialogId(message) == candidate.peer) {
                    unresolved.remove(message.id);
                    if (WegramPrivateChatSenderHistory.classify(message, true) == WegramPrivateChatSenderHistory.Evidence.MANUAL) {
                        confirmed.add(message);
                    } else {
                        finished.add(message.id);
                    }
                }
            }
            // A manual proof is filtered out by the journal only after its receipt advances the stored watermark.
            manualOutgoing(account, proof.owner, proof.session, proof.version, confirmed, true);
            WegramUnrepliedStore.forgetExactOutgoing(account, proof.owner, proof.session, proof.version, finished);
            retainExactOutgoing(proof, unresolved);
        } else if (isFloodWait(error)) {
            proof.floodWaitUntil = SystemClock.elapsedRealtime() + floodWaitMillis(error.text);
            retainExactOutgoing(proof, attempt.sent);
        } else if (error == null || error.code <= 0 || error.code >= 500
                || "MSG_WAIT_FAILED".equals(error.text) || "MSG_WAIT_TIMEOUT".equals(error.text)) {
            retainExactOutgoing(proof, attempt.sent);
        } else {
            WegramUnrepliedStore.forgetExactOutgoing(account, proof.owner, proof.session, proof.version, attempt.sent.keySet());
        }
        scheduleExactOutgoing(account);
    }

    private static void retainExactOutgoing(OutgoingProof proof, Map<Integer, OutgoingCandidate> retry) {
        long now = SystemClock.elapsedRealtime();
        for (OutgoingCandidate candidate : retry.values()) {
            candidate.failures++;
            candidate.retryAt = now + (candidate.failures > MAX_OUTGOING_RETRIES
                    ? OUTGOING_PARK_MS : (long) OUTGOING_BATCH_DELAY_MS * candidate.failures);
        }
        for (Map.Entry<Integer, OutgoingCandidate> entry : retry.entrySet()) {
            offerProof(proof, entry.getKey(), entry.getValue());
        }
    }

    private static boolean isFloodWait(TLRPC.TL_error error) {
        return error != null && (error.code == 420 || error.code == 429);
    }

    private static long floodWaitMillis(String errorText) {
        if (errorText != null && (errorText.startsWith("FLOOD_WAIT_")
                || errorText.startsWith("FLOOD_PREMIUM_WAIT_") || errorText.startsWith("SLOWMODE_WAIT_"))) {
            try {
                long seconds = Integer.parseInt(errorText.substring(errorText.lastIndexOf('_') + 1));
                if (seconds > 0) return seconds * 1000;
            } catch (NumberFormatException ignored) {
                // Telegram normally supplies a positive integer.
            }
        }
        return 60_000;
    }


    static void messageRemoved(int account, long owner, long session, long peer, int messageId) {
        if (WegramUnrepliedStore.isTracking(account, owner, session)) {
            WegramUnrepliedStore.recordEvents(account, owner, session,
                    Collections.singletonList(WegramUnrepliedStore.Event.removeIncoming(peer, messageId)));
        }
    }

    static void historyRemoved(int account, long owner, long session, long peer, int lastMessageId) {
        if (WegramUnrepliedStore.isTracking(account, owner, session)) {
            WegramUnrepliedStore.recordEvents(account, owner, session,
                    Collections.singletonList(WegramUnrepliedStore.Event.suppressThrough(peer, lastMessageId)));
        }
    }

    public static void loadIfNeeded(int account) {
        loadIfNeeded(account, false);
    }

    public static void onDialogsResumed(int account) {
        onConnectionStateChanged(account);
        Hydration state = hydration;
        if (state != null && state.account == account && !state.running) {
            state.attempted.entrySet().removeIf(attempt -> {
                LocalDialog dialog = state.dialogs.get(attempt.getKey());
                return dialog == null || dialog.pendingMessageId != attempt.getValue();
            });
        }
        // The account may have written new events while its cached snapshot was out of view.
        loadIfNeeded(account, true);
    }

    private static void loadIfNeeded(int account, boolean reload) {
        if (!WegramUnrepliedStore.isVisible(account)) {
            return;
        }
        UserConfig config = UserConfig.getInstance(account);
        long owner = config.getClientUserId();
        long session = config.getLocalDataSession(owner);
        long version = WegramUnrepliedStore.trackingVersion(account, owner, session);
        if (version == WegramUnrepliedStore.NO_TRACKING || loadingSessions[account] == session && loadingVersions[account] == version) {
            return;
        }
        WegramUnrepliedStore.Snapshot current = WegramUnrepliedStore.snapshot(account);
        if (!reload && current != null && !current.needsInitialization) {
            hydratePeers(account, owner, session, version, current);
            return;
        }
        loadingSessions[account] = session;
        loadingVersions[account] = version;
        Runnable finish = () -> {
            if (loadingSessions[account] == session && loadingVersions[account] == version) {
                loadingSessions[account] = 0;
                WegramUnrepliedStore.Snapshot latest = WegramUnrepliedStore.snapshot(account);
                if (latest != null && WegramUnrepliedStore.isTrackingVersion(account, owner, session, version)) {
                    hydratePeers(account, owner, session, version, latest);
                }
            }
        };
        WegramUnrepliedStore.loadSnapshot(account, owner, session, snapshot -> {
            if (snapshot == null || !WegramUnrepliedStore.isTrackingVersion(account, owner, session, version)) {
                finish.run();
                return;
            }
            hydratePeers(account, owner, session, version, snapshot);
            if (snapshot.needsInitialization) {
                MessagesStorage.getInstance(account).seedWegramUnreplied(owner, session, version, snapshot, finish);
            } else {
                finish.run();
            }
        });
    }

    public static int tabPosition(int account, int maxPosition) {
        long owner = UserConfig.getInstance(account).getClientUserId();
        if (owner == 0) {
            return maxPosition;
        }
        int position = WegramLocal.settings("chat_behavior", owner).getInt("unreplied_tab_position", maxPosition);
        return Math.min(maxPosition, Math.max(0, position));
    }

    public static boolean setTabPosition(int account, int position) {
        UserConfig config = UserConfig.getInstance(account);
        long owner = config.getClientUserId();
        long session = config.getLocalDataSession(owner);
        if (position < 0 || account != UserConfig.selectedAccount || session == 0) {
            return false;
        }
        SharedPreferences preferences = WegramLocal.settings("chat_behavior", owner);
        preferences.getInt("unreplied_tab_position", -1);
        return config.runForLocalDataSession(owner, session, () -> {
            if (account != UserConfig.selectedAccount) return false;
            if (preferences.getInt("unreplied_tab_position", -1) != position) {
                preferences.edit().putInt("unreplied_tab_position", position).apply();
            }
            return true;
        });
    }

    private static void hydratePeers(int account, long owner, long session, long version, WegramUnrepliedStore.Snapshot snapshot) {
        if (account != UserConfig.selectedAccount || !WegramUnrepliedStore.isTrackingVersion(account, owner, session, version)) return;
        if (hydration == null || !hydration.matches(account, owner, session, version)) {
            hydration = new Hydration(account, owner, session, version);
        }
        Hydration state = hydration;
        if (state.running) return;
        MessagesController controller = MessagesController.getInstance(account);
        ArrayList<Long> missing = new ArrayList<>(32);
        Set<Long> window = new HashSet<>();
        for (WegramUnrepliedStore.Pending pending : snapshot.pending) {
            TLRPC.User user = controller.getUser(pending.peerId);
            if (user != null && !user.min && !eligibleUser(owner, pending.peerId, user)) continue;
            if (user != null && !user.min && controller.dialogs_dict.get(pending.peerId) != null
                    && controller.dialogMessage.get(pending.peerId) != null) continue;
            window.add(pending.peerId);
            if (missing.size() < 32 && state.attempted.getOrDefault(pending.peerId, 0) != pending.messageId) {
                missing.add(pending.peerId);
                state.attempted.put(pending.peerId, pending.messageId);
            }
            if (window.size() == MAX_HYDRATED_DIALOGS) break;
        }
        state.attempted.keySet().retainAll(window);
        state.dialogs.keySet().retainAll(window);
        if (missing.isEmpty()) return;
        state.running = true;
        MessagesStorage.getInstance(account).loadWegramUnrepliedDetails(owner, session, version, missing, loaded -> {
            state.running = false;
            WegramUnrepliedStore.Snapshot latest = WegramUnrepliedStore.snapshot(account);
            if (hydration != state) return;
            if (latest == null || loaded == null || !WegramUnrepliedStore.isTrackingVersion(account, owner, session, version)) {
                for (long peer : missing) state.attempted.remove(peer);
                return;
            }
            HashMap<Long, TLRPC.User> userDetails = new HashMap<>();
            HashMap<Long, TLRPC.Chat> chatDetails = new HashMap<>();
            HashSet<Long> resolved = new HashSet<>();
            for (TLRPC.User user : loaded.users) userDetails.put(user.id, user);
            for (TLRPC.Chat chat : loaded.chats) chatDetails.put(chat.id, chat);
            for (TLRPC.Dialog dialog : loaded.dialogs) {
                WegramUnrepliedStore.Pending token = latest.get(dialog.id);
                TLRPC.User user = controller.getUser(dialog.id);
                TLRPC.User storedUser = userDetails.get(dialog.id);
                if (!eligibleUser(owner, dialog.id, user != null && !user.min ? user : storedUser)
                        || token == null || token.messageId != state.attempted.getOrDefault(dialog.id, 0)) continue;
                if (user == null || user.min) controller.putUser(storedUser, true);
                state.dialogs.put(dialog.id, new LocalDialog(token.messageId, dialog));
                resolved.add(dialog.id);
            }
            for (TLRPC.Message message : loaded.messages) {
                LocalDialog local = state.dialogs.get(message.dialog_id);
                if (local != null && resolved.contains(message.dialog_id)) {
                    local.messages.add(new MessageObject(account, message, userDetails, chatDetails, false, false));
                }
            }
            if (!resolved.isEmpty()) {
                NotificationCenter.getInstance(account).postNotificationName(NotificationCenter.wegramUnrepliedChanged, resolved);
            }
            hydratePeers(account, owner, session, version, latest);
        });
    }

    static void forgetHydration(int account) {
        if (hydration != null && hydration.account == account) hydration = null;
    }

    private static LocalDialog localDialog(int account, WegramUnrepliedStore.Pending pending) {
        if (hydration == null || hydration.account != account || pending == null || UserConfig.selectedAccount != account
                || !WegramUnrepliedStore.isTrackingVersion(account, hydration.owner, hydration.session, hydration.version)) return null;
        return localDialog(hydration, pending);
    }

    private static LocalDialog localDialog(Hydration state, WegramUnrepliedStore.Pending pending) {
        if (state == null) return null;
        LocalDialog result = state.dialogs.get(pending.peerId);
        return result != null && result.pendingMessageId == pending.messageId ? result : null;
    }

    public static TLRPC.Dialog localDialog(int account, long peer) {
        WegramUnrepliedStore.Snapshot snapshot = WegramUnrepliedStore.snapshot(account);
        LocalDialog local = snapshot == null ? null : localDialog(account, snapshot.get(peer));
        return local == null ? null : local.dialog;
    }

    // The storage-loaded preview is separate from MessagesController.dialogs_dict.
    static boolean updateLocalUnreadState(int account, long peer, int unreadCount, Boolean unreadMark) {
        Hydration state = hydration;
        if (state == null || state.account != account || !state.attempted.containsKey(peer)
                || !WegramUnrepliedStore.isTrackingVersion(account, state.owner, state.session, state.version)
                || MessagesController.getInstance(account).dialogs_dict.get(peer) != null) {
            return false;
        }
        TLRPC.Dialog dialog = localDialog(account, peer);
        if (dialog == null) {
            // Inactive account or still loading. Reject the old detail response and
            // read the updated row on the next active hydration, even if its ID is unchanged.
            state.attempted.remove(peer);
            state.dialogs.remove(peer);
            return false;
        }
        boolean wasUnread = hasUnread(dialog);
        if (unreadCount >= 0) dialog.unread_count = unreadCount;
        if (unreadMark != null) dialog.unread_mark = unreadMark;
        return wasUnread != hasUnread(dialog);
    }

    public static ArrayList<MessageObject> localPreview(int account, TLRPC.Dialog dialog) {
        WegramUnrepliedStore.Snapshot snapshot = WegramUnrepliedStore.snapshot(account);
        LocalDialog local = snapshot == null ? null : localDialog(account, snapshot.get(dialog.id));
        return local != null && local.dialog.top_message == dialog.top_message ? local.messages : null;
    }

    public static ArrayList<TLRPC.Dialog> dialogs(int account) {
        ArrayList<TLRPC.Dialog> result = new ArrayList<>();
        collectVisibleDialogs(account, result);
        return result;
    }

    public static int visibleCount(int account) {
        return collectVisibleDialogs(account, null);
    }

    private static boolean hasUnread(TLRPC.Dialog dialog) {
        return dialog.unread_count > 0 || dialog.unread_mark;
    }

    private static int collectVisibleDialogs(int account, ArrayList<TLRPC.Dialog> result) {
        WegramUnrepliedStore.Snapshot snapshot = WegramUnrepliedStore.snapshot(account);
        if (snapshot == null) return 0;
        long owner = UserConfig.getInstance(account).getClientUserId();
        MessagesController controller = MessagesController.getInstance(account);
        Hydration state = hydration;
        if (state != null && (state.account != account || state.owner != owner
                || !WegramUnrepliedStore.isTrackingVersion(account, owner, state.session, state.version))) state = null;
        int count = 0;
        for (WegramUnrepliedStore.Pending pending : snapshot.pending) {
            if (controller.blockePeers.indexOfKey(pending.peerId) >= 0
                    || !eligibleUser(owner, pending.peerId, controller.getUser(pending.peerId))) {
                continue;
            }
            TLRPC.Dialog dialog = controller.dialogs_dict.get(pending.peerId);
            if (dialog == null) {
                LocalDialog local = localDialog(state, pending);
                if (local == null) continue;
                dialog = local.dialog;
            }
            // A pending update can reach the UI before the native dialog publishes its new unread count.
            if (hasUnread(dialog) || dialog.top_message > 0 && dialog.top_message < pending.messageId) continue;
            if (result != null) result.add(dialog);
            count++;
        }
        return count;
    }
}
