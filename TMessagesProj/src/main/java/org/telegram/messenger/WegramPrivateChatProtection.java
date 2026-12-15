package org.telegram.messenger;

import android.os.SystemClock;
import androidx.collection.LongSparseArray;

import org.telegram.messenger.MessagesStorage.PrivateChatProtectionInboxEntry;
import org.telegram.tgnet.ConnectionsManager;
import org.telegram.tgnet.TLObject;
import org.telegram.tgnet.TLRPC;

import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashSet;
import java.util.List;
import java.util.Set;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.function.Function;

import static org.telegram.messenger.WegramPrivateChatProtectionStore.*;

/** Local rules for authenticated, incoming private messages. All work state lives on globalQueue. */
public final class WegramPrivateChatProtection {
    private static final int PAGE_SIZE = 12;
    private static final int MAX_HISTORY_PAGES = 16;
    private static final long RPC_TIMEOUT_MS = 15_000;
    private static final long REQUEST_GAP_MS = 350;
    private static final long[] networkRetryAfter = new long[UserConfig.MAX_ACCOUNT_COUNT];
    private static final long[] networkRetrySession = new long[UserConfig.MAX_ACCOUNT_COUNT];
    private static Scan rateLimitWakeScan;
    private static final Runnable rateLimitWake = () -> {
        Scan waiting = rateLimitWakeScan;
        rateLimitWakeScan = null;
        if (scanCurrent(waiting)) drain();
    };

    private static volatile int observedForegroundAccount = -1;
    private static volatile long foregroundGeneration;
    private static Scan scan;
    private static Work active;

    private WegramPrivateChatProtection() {
    }

    private static boolean isForeground(int account) {
        return account >= 0 && account == UserConfig.selectedAccount
                && ApplicationLoader.isScreenOn && !ApplicationLoader.mainInterfacePaused;
    }

    public static synchronized void onForegroundAccountChanged() {
        int account = UserConfig.selectedAccount;
        int next = isForeground(account) ? account : -1;
        if (observedForegroundAccount != next) {
            observedForegroundAccount = next;
            foregroundGeneration++;
        }
        Utilities.globalQueue.postRunnable(() -> {
            cancelStaleHistoryCheck();
            drain();
        });
    }

    static void onPolicyChanged(int account) {
        Snapshot snapshot = cached(account);
        if (snapshot != null && !snapshot.settings.enabled) {
            MessagesStorage storage = MessagesStorage.getInstanceIfCreated(account);
            if (storage != null) {
                storage.discardPrivateChatProtectionInboxWhenDisabled(snapshot.owner, snapshot.session);
            }
        }
        if (isForeground(account)) {
            if (scan != null && scan.account == account) scan = null;
            drain();
        }
    }

    public static void onConnectionRestored(int account) {
        if (!isForeground(account)) return;
        Utilities.globalQueue.postRunnable(() -> {
            if (scan != null && scan.account == account && scan.needsRetry
                    && SystemClock.elapsedRealtime() >= retryDeadline(scan)) {
                scan.restartAfterPage = true;
            }
            drain();
        });
    }

    /** Called only from the native update pipeline, never from history-loading or FCM stubs. */
    static void observe(int account, List<TLRPC.Message> messages) {
        observe(account, messages, true);
    }

    static void observe(int account, List<TLRPC.Message> messages, boolean fullOutgoingProvenance) {
        observe(account, messages, fullOutgoingProvenance, false);
    }

    static void observe(int account, List<TLRPC.Message> messages, boolean fullOutgoingProvenance, boolean captured) {
        if (messages == null || messages.isEmpty()) return;
        UserConfig config = UserConfig.getInstance(account);
        long owner = config.getClientUserId();
        long session = config.getLocalDataSession(owner);
        WegramUnreplied.observeBatch(account, owner, session, messages, fullOutgoingProvenance);
        ArrayList<TLRPC.Message> inbound = new ArrayList<>();
        for (TLRPC.Message message : messages) {
            if (isIncoming(message)) inbound.add(message);
        }
        onNativeInboxUpdate(account, owner, session, inbound, captured);
    }

    static void observeEdit(int account, ArrayList<MessageObject> messages) {
        observeEdit(account, messages, false);
    }

    static void observeEdit(int account, ArrayList<MessageObject> messages, boolean captured) {
        ArrayList<TLRPC.Message> inbound = new ArrayList<>();
        for (MessageObject object : messages) {
            TLRPC.Message message = object.messageOwner;
            if (isIncoming(message) && message.edit_date > 0) inbound.add(message);
        }
        UserConfig config = UserConfig.getInstance(account);
        long owner = config.getClientUserId();
        onNativeInboxUpdate(account, owner, config.getLocalDataSession(owner), inbound, captured);
    }

    private static void onNativeInboxUpdate(int account, long owner, long session, List<TLRPC.Message> incoming,
                                           boolean captured) {
        if (session == 0 || incoming.isEmpty()) return;
        Snapshot known = cached(account);
        if (known != null && !isEnabled(known)) return;
        if (captured) {
            wakeInbox(account);
            return;
        }
        MessagesStorage storage = MessagesStorage.getInstanceIfCreated(account);
        if (storage == null) return;
        Utilities.globalQueue.postRunnable(() -> {
            Snapshot snapshot = readForProcessing(account, owner, session);
            if (snapshot == null || !isEnabled(snapshot)) return;
            storage.capturePrivateChatProtection(owner, session, snapshot.enabledAt, incoming, stored -> {
                if (stored) wakeInbox(account);
            });
        });
    }

    private static void wakeInbox(int account) {
        if (!isForeground(account)) return;
        Utilities.globalQueue.postRunnable(() -> {
            if (scan != null && scan.account == account) scan.hasMore = true;
            drain();
        });
    }

    private static boolean scanCurrent(Scan current) {
        return current != null && isForeground(current.account) && current.generation == foregroundGeneration
                && UserConfig.getInstance(current.account).getLocalDataSession(current.owner) == current.session;
    }

    private static void cancelStaleHistoryCheck() {
        Work work = active;
        if (work != null && work.cancelHistoryCheck != null && (work.scan != scan || !stillAllowed(work))) {
            work.cancelHistoryCheck.run();
            active = null;
        }
    }

    private static long retryDeadline(Scan current) {
        return networkRetrySession[current.account] == current.session ? networkRetryAfter[current.account] : 0;
    }

    private static void cancelRateLimitWake() {
        if (rateLimitWakeScan != null) {
            Utilities.globalQueue.cancelRunnable(rateLimitWake);
            rateLimitWakeScan = null;
        }
    }

    private static void scheduleRateLimitWake(Scan current, long deadline, long now) {
        if (rateLimitWakeScan == current && current.rateLimitWakeAt == deadline) return;
        cancelRateLimitWake();
        rateLimitWakeScan = current;
        current.rateLimitWakeAt = deadline;
        Utilities.globalQueue.postRunnable(rateLimitWake, deadline - now);
    }

    // Missing user data and timed-out read-only checks can recover without a network
    // transition. Coalesce one follow-up pass per unresolved sequence, after this page.
    private static void deferReadRetry(Scan current, long sequence) {
        current.needsRetry = true;
        if (current != scan || !scanCurrent(current) || sequence <= current.retriedThrough) return;
        current.retryThrough = Math.max(current.retryThrough, sequence);
        if (current.retryScheduled) return;
        current.retryScheduled = true;
        Utilities.globalQueue.postRunnable(() -> {
            current.retryScheduled = false;
            if (current != scan || !scanCurrent(current) || !current.needsRetry) return;
            current.retriedThrough = current.retryThrough;
            current.restartAfterPage = true;
            drain();
        }, RPC_TIMEOUT_MS);
    }

    private static void drain() {
        int account = UserConfig.selectedAccount;
        if (!isForeground(account) || !UserConfig.isAccountActivated(account)) {
            scan = null;
            cancelStaleHistoryCheck();
            cancelRateLimitWake();
            return;
        }
        UserConfig config = UserConfig.getInstance(account);
        long owner = config.getClientUserId();
        long session = config.getLocalDataSession(owner);
        Snapshot snapshot = readForProcessing(account, owner, session);
        MessagesStorage storage = MessagesStorage.getInstanceIfCreated(account);
        if (snapshot == null || !isEnabled(snapshot) || storage == null) {
            scan = null;
            cancelStaleHistoryCheck();
            cancelRateLimitWake();
            return;
        }
        if (!scanCurrent(scan) || scan.snapshot.revision != snapshot.revision) {
            scan = new Scan(account, owner, session, snapshot);
        }
        cancelStaleHistoryCheck();
        Scan current = scan;
        if (rateLimitWakeScan != current) cancelRateLimitWake();
        if (active != null || current.loading || !ApplicationLoader.isNetworkOnline()) return;
        long now = SystemClock.elapsedRealtime();
        long deadline = retryDeadline(current);
        if (deadline > now) {
            scheduleRateLimitWake(current, deadline, now);
            return;
        }
        cancelRateLimitWake();
        List<Long> processed = new ArrayList<>(current.entries.size());
        while (!current.entries.isEmpty() && scanCurrent(current)) {
            PrivateChatProtectionInboxEntry entry = current.entries.removeFirst();
            current.sequence = entry.sequence;
            active = evaluate(current, entry, processed);
            if (active != null) break;
        }
        if (!processed.isEmpty()) {
            storage.acknowledgePrivateChatProtection(current.owner, current.session, processed);
        }
        if (active != null) {
            verifyStorage(active);
            return;
        }
        if (!scanCurrent(current)) return;
        if (!current.hasMore && current.restartAfterPage) {
            current.sequence = 0;
            current.hasMore = true;
            current.restartAfterPage = false;
            current.needsRetry = false;
        }
        if (!current.hasMore) return;
        current.loading = true;
        current.hasMore = false;
        storage.loadPrivateChatProtectionPage(current.owner, current.session, snapshot.enabledAt, current.sequence,
                PAGE_SIZE, page -> Utilities.globalQueue.postRunnable(() -> {
                    current.loading = false;
                    if (scan != current || !scanCurrent(current)) return;
                    if (page == null) {
                        current.needsRetry = true;
                        return;
                    }
                    current.entries.addAll(page);
                    current.hasMore |= page.size() == PAGE_SIZE;
                    drain();
                }));
    }

    /** Preserve ordering with Telegram's unread update. In-flight rules never delay a native notification batch. */
    static ArrayList<MessageObject> beforeNotifications(int account, ArrayList<MessageObject> messages) {
        if (!isForeground(account)) {
            return messages;
        }
        Snapshot snapshot = cached(account);
        if (messages == null || messages.isEmpty() || snapshot == null || !isEnabled(snapshot)) {
            return messages;
        }
        ArrayList<MessageObject> kept = null;
        for (int i = 0; i < messages.size(); i++) {
            MessageObject object = messages.get(i);
            if (object != null && !object.isFcmMessage() && isIncoming(object.messageOwner)
                    && snapshot.wasHandledSuccessfully(senderOf(object.messageOwner), object.getId())) {
                if (kept == null) {
                    kept = new ArrayList<>(messages.subList(0, i));
                }
            } else if (kept != null) {
                kept.add(object);
            }
        }
        return kept == null ? messages : kept;
    }

    private static boolean isEnabled(Snapshot snapshot) {
        return snapshot.settings.enabled && snapshot.hasRules();
    }

    private static boolean isIncoming(TLRPC.Message message) {
        return message instanceof TLRPC.TL_message && !message.out && !message.from_scheduled && message.id > 0
                && message.guestchat_via_from == null && message.peer_id instanceof TLRPC.TL_peerUser
                && (message.from_id == null || message.from_id instanceof TLRPC.TL_peerUser);
    }

    private static long senderOf(TLRPC.Message message) {
        return message.from_id == null ? message.peer_id.user_id : message.from_id.user_id;
    }

    private static Work evaluate(Scan current, PrivateChatProtectionInboxEntry entry, List<Long> processed) {
        Snapshot snapshot = current.snapshot;
        Key key = new Key(current.account, current.owner, current.session, entry.peer, entry.messageId);
        TLRPC.Message message = entry.message;
        // The storage page succeeded. A missing, superseded or malformed message cannot authorize an action.
        if (!isIncoming(message) || senderOf(message) != key.sender || MessageObject.getDialogId(message) != key.sender
                || !isAfterActivation(message, snapshot.enabledAt) || snapshot.settings.allowlist.contains(key.sender)
                || snapshot.blocksAttempt(key.sender, key.messageId)) {
            processed.add(entry.sequence);
            return null;
        }
        TLRPC.User user = currentUser(key, entry.user);
        if (user == null || user.min) {
            deferReadRetry(current, entry.sequence);
            return null;
        }
        if (!eligibleUser(key, user) || entry.user != null && !entry.user.min && !eligibleUser(key, entry.user)) {
            processed.add(entry.sequence);
            return null;
        }
        String name = ContactsController.formatName(user.first_name, user.last_name);
        String username = UserObject.getPublicUsername(user);
        Match match = snapshot.match(name, username, message.message, hiddenLinks(message));
        if (match == null) {
            processed.add(entry.sequence);
            return null;
        }
        return new Work(current, key, entry.sequence, message.edit_date, user, name, username == null ? "" : username, match);
    }

    private static boolean isAfterActivation(TLRPC.Message message, int enabledAt) {
        int contentDate = message.edit_date > 0 ? message.edit_date : message.date;
        return enabledAt > 0 && contentDate > enabledAt;
    }

    private static void acknowledge(Key key, long sequence) {
        MessagesStorage storage = MessagesStorage.getInstanceIfCreated(key.account);
        if (storage != null) storage.acknowledgePrivateChatProtection(key.owner, key.session, sequence);
    }

    private static List<String> hiddenLinks(TLRPC.Message message) {
        if (message.entities == null || message.entities.isEmpty()) {
            return Collections.emptyList();
        }
        List<String> urls = new ArrayList<>();
        for (TLRPC.MessageEntity entity : message.entities) {
            if (entity instanceof TLRPC.TL_messageEntityTextUrl) {
                urls.add(entity.url);
                if (urls.size() >= 32) {
                    break;
                }
            }
        }
        return urls;
    }

    private static TLRPC.User currentUser(Key key, TLRPC.User fallback) {
        TLRPC.User user = MessagesController.getInstance(key.account).getUser(key.sender);
        return user == null || user.min && !user.contact && !user.mutual_contact ? fallback : user;
    }

    private static boolean eligibleUser(Key key, TLRPC.User user) {
        if (user == null || user.id != key.sender || user instanceof TLRPC.TL_userEmpty || user.min
                || UserObject.isUserSelf(user) || UserObject.isDeleted(user) || user.bot || MessagesController.isSupportUser(user)) {
            return false;
        }
        return !user.contact && !user.mutual_contact && !ContactsController.getInstance(key.account).isContact(key.sender);
    }

    private static boolean sessionMatches(Key key) {
        return UserConfig.getInstance(key.account).getLocalDataSession(key.owner) == key.session;
    }

    private static boolean stillAllowed(Work work) {
        Key key = work.key;
        Snapshot current = cached(key.account);
        return scanCurrent(work.scan) && BackgroundConnectionPolicy.allowsAutomaticNetwork(key.account)
                && current != null && current.owner == key.owner && current.session == key.session
                && current.revision == work.scan.snapshot.revision && isEnabled(current)
                && !current.settings.allowlist.contains(key.sender)
                && eligibleUser(key, currentUser(key, work.user));
    }

    private static void verifyRemoteHistory(Work work) {
        TLRPC.InputPeer peer = getPeer(work);
        if (peer == null || work.historyRequested) {
            finish(work, authorityFailed(work));
            return;
        }
        work.historyRequested = true;
        TLRPC.TL_messages_getHistory request = new TLRPC.TL_messages_getHistory();
        request.peer = peer;
        request.limit = WegramPrivateChatSenderHistory.MAX_REMOTE_MESSAGES;
        send(work, request, response -> WegramPrivateChatSenderHistory.verifyRemote(
                response, work.key.owner, work.key.sender, work.key.messageId), ignored -> verifyStorage(work));
    }

    private static void verifyLateOutgoing(Work work, ArrayList<Integer> ids) {
        if (work.verifiedAutomated == null || work.exactOutgoingRequested) {
            finish(work, authorityFailed(work));
            return;
        }
        work.exactOutgoingRequested = true;
        TLRPC.TL_messages_getMessages request = new TLRPC.TL_messages_getMessages();
        request.id.addAll(ids);
        Set<Integer> requested = new HashSet<>(ids);
        send(work, request, response -> WegramPrivateChatSenderHistory.verifyExactAutomated(
                response, work.key.sender, requested), ignored -> verifyStorage(work));
    }

    private static Status authorityFailed(Work work) {
        return work.reserved ? Status.FAILED : null;
    }

    private static void reserve(Work work) {
        if (!stillAllowed(work)) {
            finish(work, null, true);
            return;
        }
        begin(work.key.account, work.key.owner, work.key.session, work.scan.snapshot.revision, work.entry(Status.PENDING),
                recorded -> Utilities.globalQueue.postRunnable(() -> {
                    work.reserved = recorded;
                    if (!recorded || !stillAllowed(work)) {
                        finish(work, recorded ? Status.FAILED : null, true);
                        return;
                    }
                    verifyStorage(work);
                }));
    }

    private static void advanceAfterStorageCheck(Work work, MessagesStorage.PrivateChatProtectionCheck check) {
        if (!stillAllowed(work)) {
            finish(work, authorityFailed(work), true);
        } else if (check == null) {
            finish(work, authorityFailed(work));
        } else if (check.needsFullHistory) {
            verifyRemoteHistory(work);
        } else if (!check.unresolvedOutgoing.isEmpty()) {
            verifyLateOutgoing(work, check.unresolvedOutgoing);
        } else if (!work.reserved) {
            reserve(work);
        } else if (work.wholeChat()) {
            work.maxMessageId = check.bound;
            deleteHistoryPage(work);
        } else {
            deleteMessage(work);
        }
    }

    private static void verifyStorage(Work work) {
        Key key = work.key;
        Set<Integer> verified = work.verifiedAutomated;
        MessagesStorage storage = MessagesStorage.getInstance(key.account);
        storage.getStorageQueue().postRunnable(() -> {
            MessagesStorage.PrivateChatProtectionCheck check = storage.readPrivateChatProtectionBound(key.owner, key.session,
                    key.sender, key.messageId, work.editDate, work.wholeChat(), verified);
            Utilities.globalQueue.postRunnable(() -> advanceAfterStorageCheck(work, check));
        });
    }

    private static void deleteMessage(Work work) {
        Key key = work.key;
        TLRPC.TL_messages_deleteMessages request = new TLRPC.TL_messages_deleteMessages();
        request.id.add(key.messageId);
        request.revoke = false;
        send(work, request, response -> {
            if (!(response instanceof TLRPC.TL_messages_affectedMessages)) {
                finish(work, Status.PENDING);
                return;
            }
            TLRPC.TL_messages_affectedMessages affected = (TLRPC.TL_messages_affectedMessages) response;
            applyPts(key, affected.pts, affected.pts_count);
            WegramUnreplied.messageRemoved(key.account, key.owner, key.session, key.sender, key.messageId);
            AndroidUtilities.runOnUIThread(() -> {
                if (sessionMatches(key)) {
                    MessagesController controller = MessagesController.getInstance(key.account);
                    ArrayList<Integer> ids = new ArrayList<>(request.id);
                    controller.deleteMessages(ids, null, null, key.sender, 0, false, 0, true);
                    MessagesStorage.getInstance(key.account).reconcileWegramUnrepliedDeletedMessage(
                            key.owner, key.session, key.sender, key.messageId);
                    LongSparseArray<ArrayList<Integer>> notifications = new LongSparseArray<>();
                    notifications.put(0, ids);
                    NotificationsController.getInstance(key.account).removeDeletedMessagesFromNotifications(notifications, false);
                }
            });
            finish(work, Status.SUCCESS);
        });
    }

    private static TLRPC.InputPeer getPeer(Work work) {
        TLRPC.User user = currentUser(work.key, work.user);
        // Avoid the native from-message fallback, which can consult the selected account.
        return user != null && user.access_hash != 0 ? MessagesController.getInputPeer(user) : null;
    }

    private static void deleteHistoryPage(Work work) {
        TLRPC.InputPeer peer = getPeer(work);
        if (peer == null || !stillAllowed(work) || ++work.pages > MAX_HISTORY_PAGES) {
            finish(work, work.confirmedHistoryPage ? Status.PARTIAL : Status.FAILED, !work.confirmedHistoryPage);
            return;
        }
        send(work, MessagesController.makeDeleteHistoryRequest(peer, work.maxMessageId, false, false), response -> {
            if (!(response instanceof TLRPC.TL_messages_affectedHistory)) {
                finish(work, Status.PENDING);
                return;
            }
            Key key = work.key;
            TLRPC.TL_messages_affectedHistory affected = (TLRPC.TL_messages_affectedHistory) response;
            applyPts(key, affected.pts, affected.pts_count);
            work.confirmedHistoryPage = true;
            if (affected.offset != 0) {
                if (work.finished || !stillAllowed(work)) {
                    finish(work, Status.PARTIAL);
                    return;
                }
                Utilities.globalQueue.postRunnable(() -> deleteHistoryPage(work), REQUEST_GAP_MS);
                return;
            }
            MessagesStorage storage = MessagesStorage.getInstance(key.account);
            WegramUnreplied.historyRemoved(key.account, key.owner, key.session, key.sender, work.maxMessageId);
            storage.deleteAcknowledgedProtectedDialogIfUnchanged(key.owner, key.session, key.sender, work.maxMessageId);
            storage.checkDeletedPrivateDialogRemoved(key.sender, removed -> {
                if (removed && sessionMatches(key)) {
                    MessagesController.getInstance(key.account).applyAcknowledgedDeletedPrivateDialogRemoval(key.sender, work.maxMessageId);
                }
                Utilities.globalQueue.postRunnable(() -> afterHistoryRemoval(work, removed));
            });
        });
    }

    private static void afterHistoryRemoval(Work work, boolean removed) {
        if (!sessionMatches(work.key)) {
            finish(work, null);
            return;
        }
        work.historyStatus = removed ? Status.SUCCESS : Status.PARTIAL;
        if (work.scan.snapshot.settings.action != Action.BLOCK_AND_DELETE_CHAT) {
            finish(work, work.historyStatus);
        } else if (work.finished || !stillAllowed(work)) {
            finish(work, Status.PARTIAL);
        } else {
            Utilities.globalQueue.postRunnable(() -> blockAfterDelete(work), REQUEST_GAP_MS);
        }
    }

    private static void blockAfterDelete(Work work) {
        TLRPC.InputPeer peer = getPeer(work);
        if (peer == null || !stillAllowed(work)) {
            finish(work, Status.PARTIAL);
            return;
        }
        TLRPC.TL_contacts_block request = new TLRPC.TL_contacts_block();
        request.id = peer;
        send(work, request, response -> {
            if (!(response instanceof TLRPC.TL_boolTrue)) {
                finish(work, response instanceof TLRPC.TL_boolFalse ? Status.PARTIAL : Status.PENDING);
                return;
            }
            AndroidUtilities.runOnUIThread(() -> {
                if (sessionMatches(work.key)) {
                    MessagesController.getInstance(work.key.account).applyAcknowledgedPeerBlock(work.key.sender);
                }
            });
            finish(work, work.historyStatus);
        });
    }

    private static void send(Work work, TLObject request, Utilities.Callback<TLObject> completion) {
        send(work, request, null, completion);
    }

    private static void send(Work work, TLObject request, Function<TLObject, Set<Integer>> authorityCheck,
                             Utilities.Callback<TLObject> completion) {
        Key key = work.key;
        ConnectionsManager connections = ConnectionsManager.getInstanceIfCreated(key.account);
        boolean checkingHistory = authorityCheck != null;
        if (connections == null || work.finished || !stillAllowed(work) || !ApplicationLoader.isNetworkOnline()) {
            finish(work, interruptedStatus(work), !work.confirmedHistoryPage);
            return;
        }
        if (SystemClock.elapsedRealtime() < retryDeadline(work.scan)) {
            if (!work.confirmedHistoryPage && scan == work.scan) scan = null;
            finish(work, interruptedStatus(work), !work.confirmedHistoryPage);
            return;
        }
        AtomicBoolean callbackSeen = new AtomicBoolean();
        final int[] token = new int[1];
        Runnable cancelHistory = () -> {
            if (!callbackSeen.compareAndSet(false, true)) return;
            Utilities.stageQueue.postRunnable(() -> {
                if (token[0] != 0 && sessionMatches(key)) connections.cancelRequest(token[0], true);
            });
            finish(work, authorityFailed(work), true);
        };
        Runnable timeout = checkingHistory ? () -> {
            if (!callbackSeen.get()) deferReadRetry(work.scan, work.sequence);
            cancelHistory.run();
        } : () -> {
            if (!callbackSeen.get()) {
                // A destructive request may still have taken effect. Accept its late confirmation.
                finish(work, Status.PENDING);
            }
        };
        if (checkingHistory) {
            work.cancelHistoryCheck = () -> {
                Utilities.globalQueue.cancelRunnable(timeout);
                cancelHistory.run();
            };
        }
        Utilities.stageQueue.postRunnable(() -> {
            boolean submitted = UserConfig.getInstance(key.account).runForLocalDataSession(key.owner, key.session, () -> {
                if (callbackSeen.get() || !stillAllowed(work) || !ApplicationLoader.isNetworkOnline()) return false;
                token[0] = connections.sendRequestSync(request, (response, error) -> {
                    Set<Integer> verified = checkingHistory && error == null && !callbackSeen.get() && sessionMatches(key)
                            ? authorityCheck.apply(response) : null;
                    Utilities.globalQueue.postRunnable(() -> {
                        if (!callbackSeen.compareAndSet(false, true)) return;
                        work.cancelHistoryCheck = null;
                        Utilities.globalQueue.cancelRunnable(timeout);
                        if (!sessionMatches(key)) {
                            finish(work, null);
                        } else if (error != null) {
                            boolean rateLimited = error.code == 420;
                            if (rateLimited) {
                                int seconds = Utilities.parseInt(error.text);
                                long deadline = SystemClock.elapsedRealtime() + (seconds > 0 ? seconds : 60) * 1000L;
                                if (networkRetrySession[key.account] == key.session) {
                                    deadline = Math.max(deadline, networkRetryAfter[key.account]);
                                }
                                networkRetrySession[key.account] = key.session;
                                networkRetryAfter[key.account] = deadline;
                            }
                            boolean rejected = error.code >= 400 && error.code < 500;
                            Status status = checkingHistory ? authorityFailed(work)
                                    : rejected ? interruptedStatus(work) : Status.PENDING;
                            boolean retry = !work.finished && !work.confirmedHistoryPage
                                    && (checkingHistory ? rateLimited || !rejected : rateLimited);
                            if (rateLimited && retry && scan == work.scan) {
                                // Re-read the retained entry after the cooldown, even if it was the last one in its page.
                                scan = null;
                            }
                            finish(work, status, retry);
                        } else if (checkingHistory) {
                            if (verified == null || !stillAllowed(work)) {
                                finish(work, authorityFailed(work), !stillAllowed(work));
                                return;
                            }
                            if (work.verifiedAutomated != null) verified.addAll(work.verifiedAutomated);
                            work.verifiedAutomated = verified;
                            completion.run(null);
                        } else {
                            completion.run(response);
                        }
                    });
                }, null, null, ConnectionsManager.RequestFlagFailOnServerErrors,
                        ConnectionsManager.DEFAULT_DATACENTER_ID, ConnectionsManager.ConnectionTypeGeneric, true);
                return true;
            });
            Utilities.globalQueue.postRunnable(() -> {
                if (submitted) {
                    if (!callbackSeen.get()) Utilities.globalQueue.postRunnable(timeout, RPC_TIMEOUT_MS);
                } else if (!callbackSeen.get()) {
                    finish(work, interruptedStatus(work), !work.confirmedHistoryPage);
                }
            });
        });
    }

    private static Status interruptedStatus(Work work) {
        return work.confirmedHistoryPage ? Status.PARTIAL : authorityFailed(work);
    }

    private static void applyPts(Key key, int pts, int count) {
        Utilities.stageQueue.postRunnable(() -> {
            if (sessionMatches(key)) {
                MessagesController.getInstance(key.account).processNewDifferenceParams(-1, pts, -1, count);
            }
        });
    }

    private static void finish(Work work, Status status) {
        finish(work, status, false);
    }

    private static void finish(Work work, Status status, boolean retry) {
        work.cancelHistoryCheck = null;
        if (status != null && sessionMatches(work.key)) {
            record(work.key.account, work.key.owner, work.key.session, work.entry(status));
        }
        if (work.finished) return;
        work.finished = true;
        if (retry) {
            work.scan.needsRetry = true;
        } else {
            acknowledge(work.key, work.sequence);
        }
        Utilities.globalQueue.postRunnable(() -> {
            if (active == work) {
                active = null;
                drain();
            }
        }, REQUEST_GAP_MS);
    }

    private static final class Scan {
        final int account;
        final long owner;
        final long session;
        final long generation = foregroundGeneration;
        final Snapshot snapshot;
        final ArrayDeque<PrivateChatProtectionInboxEntry> entries = new ArrayDeque<>();
        boolean hasMore = true;
        boolean loading;
        boolean needsRetry;
        boolean restartAfterPage;
        boolean retryScheduled;
        long retryThrough;
        long retriedThrough;
        long sequence;
        long rateLimitWakeAt;

        Scan(int account, long owner, long session, Snapshot snapshot) {
            this.account = account;
            this.owner = owner;
            this.session = session;
            this.snapshot = snapshot;
        }
    }

    private static final class Work {
        final Scan scan;
        final Key key;
        final long sequence;
        final int editDate;
        final TLRPC.User user;
        final String name;
        final String username;
        final Match match;
        final long attemptId = Utilities.random.nextLong();
        final int detectedAt = (int) (System.currentTimeMillis() / 1000L);
        Set<Integer> verifiedAutomated;
        Runnable cancelHistoryCheck;
        boolean historyRequested;
        boolean exactOutgoingRequested;
        boolean reserved;
        boolean confirmedHistoryPage;
        Status historyStatus = Status.PARTIAL;
        boolean finished;
        int maxMessageId;
        int pages;

        Work(Scan scan, Key key, long sequence, int editDate, TLRPC.User user, String name, String username, Match match) {
            this.scan = scan;
            this.key = key;
            this.sequence = sequence;
            this.editDate = editDate;
            this.user = user;
            this.name = name;
            this.username = username;
            this.match = match;
        }

        boolean wholeChat() {
            return scan.snapshot.settings.action != Action.DELETE_MESSAGES;
        }

        HistoryEntry entry(Status status) {
            int date = status == Status.PENDING ? detectedAt : (int) (System.currentTimeMillis() / 1000L);
            return new HistoryEntry(key.sender, key.messageId, date, name, username, scan.snapshot.settings.action, match,
                    status, attemptId);
        }
    }

    private static final class Key {
        final int account;
        final long owner;
        final long session;
        final long sender;
        final int messageId;

        Key(int account, long owner, long session, long sender, int messageId) {
            this.account = account;
            this.owner = owner;
            this.session = session;
            this.sender = sender;
            this.messageId = messageId;
        }

    }
}
