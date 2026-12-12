package org.telegram.messenger;

import org.telegram.tgnet.ConnectionsManager;
import org.telegram.tgnet.TLRPC;

import java.util.HashSet;
import java.util.List;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.function.BooleanSupplier;

/** One foreground cleanup session for ordinary private dialogs in the selected account. */
public final class WegramDeletedDialogsCleanup {
    static final String FAILURE_STORE = "deleted_dialog_cleanup";
    private static final long REQUEST_DEADLINE_MS = 45_000;
    private static final long PAGE_DELAY_MS = 200;
    private static final int MAX_PAGES = 64;
    private static final int MAX_RETAINED_FAILURES = 256;

    public enum Result {
        REMOVED,
        NOT_CONFIRMED,
        RETRY,
        STOP
    }

    private final int account;
    private final long owner;
    private final long loginSession;
    private final UserConfig config;
    private final MessagesController controller;
    private final MessagesStorage storage;

    private WegramDeletedDialogsCleanup(int account, long owner, long loginSession, UserConfig config) {
        this.account = account;
        this.owner = owner;
        this.loginSession = loginSession;
        this.config = config;
        controller = MessagesController.getInstance(account);
        storage = MessagesStorage.getInstance(account);
    }

    public static WegramDeletedDialogsCleanup forCurrentAccount(int account) {
        if (account != UserConfig.selectedAccount || !UserConfig.isAccountActivated(account)) {
            return null;
        }
        UserConfig config = UserConfig.getInstance(account);
        long owner = config.getClientUserId();
        long loginSession = config.getLocalDataSession(owner);
        return owner > 0 && loginSession != 0 ? new WegramDeletedDialogsCleanup(account, owner, loginSession, config) : null;
    }

    private boolean hasSameLogin() {
        return config.getLocalDataSession(owner) == loginSession;
    }

    public boolean isCurrentSession() {
        return account == UserConfig.selectedAccount && hasSameLogin();
    }

    public void scan(Utilities.Callback<MessagesStorage.DeletedPrivateDialogsScan> callback) {
        storage.scanDeletedPrivateDialogs(owner, callback);
    }

    public void rememberUnfinished(List<Long> unfinished) {
        HashSet<String> ids = new HashSet<>();
        for (int i = 0; i < unfinished.size() && i < MAX_RETAINED_FAILURES; i++) {
            ids.add(Long.toString(unfinished.get(i)));
        }
        int count = unfinished.size();
        Utilities.globalQueue.postRunnable(() -> {
            if (hasSameLogin()) {
                // This is a receipt only. Every retry scans the current database and asks for confirmation again.
                WegramLocal.settings(FAILURE_STORE, owner).edit()
                        .putStringSet("unfinished_dialogs", ids).putInt("unfinished_count", count).apply();
            }
        });
    }

    public Runnable remove(long dialogId, BooleanSupplier stillRunning, Utilities.Callback<Result> callback) {
        Removal removal = new Removal(dialogId, stillRunning, callback);
        AndroidUtilities.runOnUIThread(removal::start);
        return () -> removal.finish(Result.STOP);
    }

    private boolean isConfirmed(long dialogId, TLRPC.User user) {
        return MessagesStorage.isConfirmedDeletedPrivateDialogUser(owner, dialogId, user);
    }

    private final class Removal {
        final long dialogId;
        final BooleanSupplier stillRunning;
        final Utilities.Callback<Result> callback;
        final Runnable timeout = () -> finish(Result.STOP);
        final Runnable nextPage = this::sendPage;
        ConnectionsManager connections;
        TLRPC.User storedUser;
        TLRPC.InputPeer peer;
        int maxMessageId;
        int requestId;
        int pages;
        boolean finished;

        Removal(long dialogId, BooleanSupplier stillRunning, Utilities.Callback<Result> callback) {
            this.dialogId = dialogId;
            this.stillRunning = stillRunning;
            this.callback = callback;
        }

        boolean canContinue() {
            return !finished && isCurrentSession() && ApplicationLoader.isAccountScreenVisible() && stillRunning.getAsBoolean();
        }

        void start() {
            if (!canContinue() || !ApplicationLoader.isNetworkOnline()) {
                finish(Result.STOP);
                return;
            }
            AndroidUtilities.runOnUIThread(timeout, REQUEST_DEADLINE_MS);
            storage.loadDeletedPrivateDialogUser(owner, dialogId, user -> {
                if (!canContinue()) {
                    finish(Result.STOP);
                    return;
                }
                storedUser = user;
                TLRPC.User cached = controller.getUser(dialogId);
                if (!isConfirmed(dialogId, storedUser) || cached != null && !isConfirmed(dialogId, cached)) {
                    finish(Result.NOT_CONFIRMED);
                    return;
                }
                TLRPC.User usable = cached != null && cached.access_hash != 0 ? cached : storedUser;
                if (usable.access_hash == 0) {
                    finish(Result.NOT_CONFIRMED);
                    return;
                }
                // A full input peer avoids the from-message fallback, which depends on the selected account.
                peer = MessagesController.getInputPeer(usable);
                if (!(peer instanceof TLRPC.TL_inputPeerUser) || peer.user_id != dialogId) {
                    finish(Result.NOT_CONFIRMED);
                    return;
                }
                storage.getDeletedPrivateDialogHistoryBound(owner, dialogId, maxId -> {
                    maxMessageId = maxId == null ? 0 : knownMaxMessageId(maxId);
                    if (maxMessageId <= 0) {
                        finish(Result.NOT_CONFIRMED);
                        return;
                    }
                    sendPage();
                });
            });
        }

        int knownMaxMessageId(int storedMax) {
            TLRPC.Dialog dialog = controller.getDialog(dialogId);
            if (dialog == null) {
                return Math.max(0, storedMax);
            }
            return Math.max(Math.max(0, storedMax),
                    Math.max(dialog.top_message, Math.max(dialog.read_inbox_max_id, dialog.read_outbox_max_id)));
        }

        void sendPage() {
            if (!canContinue() || !ApplicationLoader.isNetworkOnline()) {
                finish(Result.STOP);
                return;
            }
            TLRPC.User cached = controller.getUser(dialogId);
            if (cached != null && !isConfirmed(dialogId, cached)) {
                finish(Result.NOT_CONFIRMED);
                return;
            }
            if (pages >= MAX_PAGES) {
                finish(Result.RETRY);
                return;
            }
            pages++;
            if (connections == null) {
                connections = ConnectionsManager.getInstance(account);
            }
            TLRPC.TL_messages_deleteHistory request =
                    MessagesController.makeDeleteHistoryRequest(peer, maxMessageId, false, false);
            AtomicBoolean callbackClaimed = new AtomicBoolean();
            requestId = connections.sendRequest(request, (response, error) -> {
                if (!callbackClaimed.compareAndSet(false, true)) {
                    return;
                }
                if (error != null || !(response instanceof TLRPC.TL_messages_affectedHistory)) {
                    boolean shouldStop = error != null && (error.code == 401 || error.code == 420);
                    AndroidUtilities.runOnUIThread(() -> {
                        requestId = 0;
                        finish(shouldStop || !canContinue() || !ApplicationLoader.isNetworkOnline() ? Result.STOP : Result.RETRY);
                    });
                    return;
                }
                TLRPC.TL_messages_affectedHistory affected = (TLRPC.TL_messages_affectedHistory) response;
                if (hasSameLogin()) {
                    // Keep the same native PTS handling, including for an acknowledged page of an interrupted operation.
                    controller.processNewDifferenceParams(-1, affected.pts, -1, affected.pts_count);
                }
                int offset = affected.offset;
                AndroidUtilities.runOnUIThread(() -> onAcknowledged(offset));
            }, ConnectionsManager.RequestFlagInvokeAfter | ConnectionsManager.RequestFlagFailOnServerErrors
                    | ConnectionsManager.RequestFlagDoNotWaitFloodWait);
        }

        void onAcknowledged(int offset) {
            requestId = 0;
            if (!canContinue()) {
                finish(Result.STOP);
            } else if (offset > 0) {
                AndroidUtilities.runOnUIThread(nextPage, PAGE_DELAY_MS);
            } else if (offset == 0) {
                verifyBeforeLocalRemoval();
            } else {
                finish(Result.RETRY);
            }
        }

        void verifyBeforeLocalRemoval() {
            storage.loadDeletedPrivateDialogUser(owner, dialogId, user -> {
                if (!canContinue()) {
                    finish(Result.STOP);
                    return;
                }
                // Sync may already have removed the dialog while the request was in flight.
                if (!isConfirmed(dialogId, user)) {
                    verifyLocalRemoval();
                    return;
                }
                storage.getDeletedPrivateDialogHistoryBound(owner, dialogId, maxId -> {
                    if (!canContinue()) {
                        finish(Result.STOP);
                        return;
                    }
                    TLRPC.User cached = controller.getUser(dialogId);
                    if (maxId == null) {
                        verifyLocalRemoval();
                        return;
                    }
                    if ((cached != null && !isConfirmed(dialogId, cached)) || knownMaxMessageId(maxId) > maxMessageId) {
                        finish(Result.RETRY);
                        return;
                    }
                    storage.deleteAcknowledgedPrivateDialogIfUnchanged(owner, loginSession, dialogId, maxMessageId);
                    verifyLocalRemoval();
                });
            });
        }

        void verifyLocalRemoval() {
            storage.checkDeletedPrivateDialogRemoved(dialogId, removed -> {
                if (!finished && hasSameLogin() && Boolean.TRUE.equals(removed)) {
                    if (isCurrentSession()) {
                        controller.applyAcknowledgedDeletedPrivateDialogRemoval(dialogId, maxMessageId);
                    }
                    finish(Result.REMOVED);
                } else {
                    finish(Result.RETRY);
                }
            });
        }

        void finish(Result result) {
            if (finished) {
                return;
            }
            finished = true;
            AndroidUtilities.cancelRunOnUIThread(timeout);
            AndroidUtilities.cancelRunOnUIThread(nextPage);
            if (requestId != 0 && hasSameLogin()) {
                connections.cancelRequest(requestId, true);
            }
            callback.run(result);
        }
    }
}
