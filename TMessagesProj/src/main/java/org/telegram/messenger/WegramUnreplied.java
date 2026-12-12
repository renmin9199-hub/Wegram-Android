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

/** Account-local collection of private conversations awaiting a confirmed human reply. */
public final class WegramUnreplied {
    public static final int TAB_ID = Integer.MAX_VALUE - 3;
    static final int MAX_OUTGOING_PROOFS = 96;
    private static final int OUTGOING_BATCH_DELAY_MS = 1200;
    private static final int OUTGOING_TIMEOUT_MS = 15_000;
    private static final int MAX_OUTGOING_RETRIES = 2;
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

    static boolean incoming(TLRPC.Message message, long peer) {
        if (!(message instanceof TLRPC.TL_message) || message.out
                || message.id <= 0 || message.date <= 0 || message.guestchat_via_from != null
                || !(message.peer_id instanceof TLRPC.TL_peerUser)) {
            return false;
        }
        long sender = message.from_id == null ? message.peer_id.user_id
                : message.from_id instanceof TLRPC.TL_peerUser ? message.from_id.user_id : 0;
        return sender == peer && MessageObject.getDialogId(message) == peer;
    }

    static void incomingAccepted(int account, long owner, long session, long peer, int id, int date) {
        long version = WegramUnrepliedStore.trackingVersion(account, owner, session);
        if (version == WegramUnrepliedStore.NO_TRACKING
                || !MessagesStorage.isOrdinaryPrivateDialog(owner, peer)) {
            return;
        }
        MessagesController controller = MessagesController.getInstance(account);
        TLRPC.User cached = controller.getUser(peer);
        if (eligibleUser(owner, peer, cached)) {
            WegramUnrepliedStore.recordEvents(account, owner, session, version,
                    Collections.singletonList(WegramUnrepliedStore.Event.incoming(peer, id, date)), null);
        } else if (cached == null || cached.min) {
            Utilities.globalQueue.postRunnable(() -> {
                if (!WegramUnrepliedStore.isTrackingVersion(account, owner, session, version)) {
                    return;
                }
                TLRPC.User user = MessagesStorage.getInstance(account).getUserSync(peer);
                TLRPC.User current = controller.getUser(peer);
                if (eligibleUser(owner, peer, current != null && !current.min ? current : user)) {
                    WegramUnrepliedStore.recordEvents(account, owner, session, version,
                            Collections.singletonList(WegramUnrepliedStore.Event.incoming(peer, id, date)), null);
                }
            });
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
        MessagesController controller = MessagesController.getInstance(account);
        ArrayList<WegramUnrepliedStore.Event> events = new ArrayList<>();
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
            WegramUnrepliedStore.Event event = WegramUnrepliedStore.Event.manualOutgoing(peer, message);
            if (event == null) {
                continue;
            }
            TLRPC.User user = controller.getUser(peer);
            if (eligibleUser(owner, peer, user)) {
                events.add(event);
            } else if (user == null || user.min) {
                Utilities.globalQueue.postRunnable(() -> {
                    if (!WegramUnrepliedStore.isTrackingVersion(account, owner, session, version)) {
                        return;
                    }
                    TLRPC.User stored = MessagesStorage.getInstance(account).getUserSync(peer);
                    TLRPC.User current = controller.getUser(peer);
                    if (eligibleUser(owner, peer, current != null && !current.min ? current : stored)) {
                        WegramUnrepliedStore.recordEvents(account, owner, session, version, Collections.singletonList(event), null);
                    }
                });
            }
        }
        WegramUnrepliedStore.recordEvents(account, owner, session, version, events, null);
    }

    static void checkCompactOutgoing(int account, long owner, long session, long version, List<TLRPC.Message> messages) {
        if (!WegramUnrepliedStore.isVisible(account)
                || !WegramUnrepliedStore.isTrackingVersion(account, owner, session, version)) {
            return;
        }
        Map<Integer, Long> candidates = new LinkedHashMap<>();
        for (TLRPC.Message message : messages) {
            if (message == null || !message.out || message.id <= 0 || !(message.peer_id instanceof TLRPC.TL_peerUser)) {
                continue;
            }
            long peer = MessageObject.getDialogId(message);
            if (MessagesStorage.isOrdinaryPrivateDialog(owner, peer) && canCheckExactOutgoing(message, peer, 0)) {
                candidates.put(message.id, peer);
                if (candidates.size() >= MAX_OUTGOING_PROOFS) {
                    break;
                }
            }
        }
        WegramUnrepliedStore.selectPendingOutgoing(account, owner, session, version, candidates,
                matched -> queueExactOutgoing(account, owner, session, version, matched));
    }

    static boolean canCheckExactOutgoing(TLRPC.Message message, long peer, int after) {
        return message instanceof TLRPC.TL_message && message.out && message.id > after
                && !MessageObject.isEphemeralMessageId(message.id) && message.send_state == 0
                && message.peer_id instanceof TLRPC.TL_peerUser && message.peer_id.user_id == peer
                && WegramPrivateChatSenderHistory.classify(message, false) == WegramPrivateChatSenderHistory.Evidence.UNKNOWN;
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
            int fresh = 0;
            for (OutgoingCandidate pending : proof.pending.values()) {
                if (pending.failures == 0) fresh++;
            }
            int inFlight = proof.inFlight == null ? 0 : proof.inFlight.sent.size();
            for (Map.Entry<Integer, Long> candidate : candidates.entrySet()) {
                if (fresh >= MAX_OUTGOING_PROOFS) break;
                int id = candidate.getKey();
                if (proof.pending.containsKey(id) || proof.inFlight != null && proof.inFlight.sent.containsKey(id)) {
                    continue;
                }
                if (proof.pending.size() + inFlight >= MAX_OUTGOING_PROOFS * 2 && !evictParkedOutgoing(proof)) {
                    break;
                }
                proof.pending.put(id, new OutgoingCandidate(candidate.getValue()));
                fresh++;
            }
            scheduleExactOutgoing(account);
        });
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
        if (canSendExactOutgoing(account) && existingProofConnection(account) != null) {
            Utilities.stageQueue.postRunnable(() -> scheduleExactOutgoing(account));
        }
    }

    public static void onConnectionRestored(int account) {
        Utilities.stageQueue.postRunnable(() -> {
            OutgoingProof proof = outgoingProofs[account];
            if (proof == null) {
                return;
            }
            for (OutgoingCandidate candidate : proof.pending.values()) {
                if (candidate.failures > MAX_OUTGOING_RETRIES) {
                    candidate.failures = 0;
                    candidate.retryAt = 0;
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
            for (TLRPC.Message message : ((TLRPC.messages_Messages) response).messages) {
                if (message == null) continue;
                OutgoingCandidate candidate = unresolved.get(message.id);
                if (candidate == null) continue;
                if (message instanceof TLRPC.TL_messageEmpty) {
                    unresolved.remove(message.id);
                } else if (message instanceof TLRPC.TL_message && message.out
                        && message.peer_id instanceof TLRPC.TL_peerUser
                        && message.peer_id.user_id == candidate.peer && MessageObject.getDialogId(message) == candidate.peer) {
                    unresolved.remove(message.id);
                    confirmed.add(message);
                }
            }
            manualOutgoing(account, proof.owner, proof.session, proof.version, confirmed, true);
            retainExactOutgoing(proof, unresolved);
        } else if (isFloodWait(error)) {
            proof.floodWaitUntil = SystemClock.elapsedRealtime() + floodWaitMillis(error.text);
            retainExactOutgoing(proof, attempt.sent);
        } else if (error == null || error.code <= 0 || error.code >= 500
                || "MSG_WAIT_FAILED".equals(error.text) || "MSG_WAIT_TIMEOUT".equals(error.text)) {
            retainExactOutgoing(proof, attempt.sent);
        }
        scheduleExactOutgoing(account);
    }

    private static void retainExactOutgoing(OutgoingProof proof, Map<Integer, OutgoingCandidate> retry) {
        long now = SystemClock.elapsedRealtime();
        for (OutgoingCandidate candidate : retry.values()) {
            candidate.failures++;
            candidate.retryAt = now + (long) OUTGOING_BATCH_DELAY_MS * candidate.failures;
        }
        // Return this attempt's IDs even if another batch arrived while it was running.
        proof.pending.putAll(retry);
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
        if (current != null && !current.needsInitialization) {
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
        if (hydration == null || !hydration.matches(account, owner, session, version)) {
            hydration = new Hydration(account, owner, session, version);
        }
        Hydration state = hydration;
        if (state.running) return;
        state.attempted.keySet().removeIf(peer -> !snapshot.contains(peer));
        state.dialogs.keySet().removeIf(peer -> !snapshot.contains(peer));
        MessagesController controller = MessagesController.getInstance(account);
        ArrayList<Long> missing = new ArrayList<>(32);
        for (WegramUnrepliedStore.Pending pending : snapshot.pending) {
            TLRPC.User user = controller.getUser(pending.peerId);
            if (user != null && !user.min && !eligibleUser(owner, pending.peerId, user)) continue;
            int attempted = state.attempted.getOrDefault(pending.peerId, 0);
            if (attempted != pending.messageId && (user == null || user.min
                    || controller.dialogs_dict.get(pending.peerId) == null || controller.dialogMessage.get(pending.peerId) == null)) {
                missing.add(pending.peerId);
                state.attempted.put(pending.peerId, pending.messageId);
                if (missing.size() == 32) break;
            }
        }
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
        if (hydration == null || hydration.account != account || pending == null) return null;
        LocalDialog result = hydration.dialogs.get(pending.peerId);
        return result != null && result.pendingMessageId == pending.messageId ? result : null;
    }

    public static TLRPC.Dialog localDialog(int account, long peer) {
        WegramUnrepliedStore.Snapshot snapshot = WegramUnrepliedStore.snapshot(account);
        LocalDialog local = snapshot == null ? null : localDialog(account, snapshot.get(peer));
        return local == null ? null : local.dialog;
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

    private static int collectVisibleDialogs(int account, ArrayList<TLRPC.Dialog> result) {
        WegramUnrepliedStore.Snapshot snapshot = WegramUnrepliedStore.snapshot(account);
        if (snapshot == null) return 0;
        long owner = UserConfig.getInstance(account).getClientUserId();
        MessagesController controller = MessagesController.getInstance(account);
        int count = 0;
        for (WegramUnrepliedStore.Pending pending : snapshot.pending) {
            if (!eligibleUser(owner, pending.peerId, controller.getUser(pending.peerId))) {
                continue;
            }
            TLRPC.Dialog dialog = controller.dialogs_dict.get(pending.peerId);
            if (dialog == null) {
                LocalDialog local = localDialog(account, pending);
                if (local == null) continue;
                dialog = local.dialog;
            }
            if (result != null) result.add(dialog);
            count++;
        }
        return count;
    }
}
