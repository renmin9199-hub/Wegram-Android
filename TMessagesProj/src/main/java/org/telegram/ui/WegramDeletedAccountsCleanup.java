package org.telegram.ui;

import android.app.Activity;
import android.content.DialogInterface;

import org.telegram.messenger.AndroidUtilities;
import org.telegram.messenger.ApplicationLoader;
import org.telegram.messenger.MessagesStorage;
import org.telegram.messenger.R;
import org.telegram.messenger.WegramDeletedDialogsCleanup;
import org.telegram.ui.ActionBar.AlertDialog;
import org.telegram.ui.ActionBar.BaseFragment;
import org.telegram.utils.localization.WegramStrings;

import java.lang.ref.WeakReference;
import java.util.ArrayList;

import static org.telegram.messenger.LocaleController.getString;

/** Runs only from a user action and requires confirmation of a fresh scan. */
public final class WegramDeletedAccountsCleanup {
    private static final long SCAN_TIMEOUT_MS = 30_000;
    private static final long NEXT_CHAT_DELAY_MS = 200;
    private static WegramDeletedAccountsCleanup active;

    private final WeakReference<BaseFragment> ownerFragment;
    private final WegramDeletedDialogsCleanup cleanup;
    private final ArrayList<Long> unfinished = new ArrayList<>();
    private final Runnable nextChat = this::removeNext;
    private final Runnable scanTimeout = () -> finish(text(R.string.WgClearDeletedAccountsScanFailed));
    private ArrayList<Long> targets;
    private AlertDialog displayed;
    private Runnable cancelRemoval;
    private int nextIndex;
    private int removed;
    private boolean confirmed;
    private boolean finished;

    private WegramDeletedAccountsCleanup(BaseFragment owner, WegramDeletedDialogsCleanup cleanup) {
        ownerFragment = new WeakReference<>(owner);
        this.cleanup = cleanup;
    }

    public static void show(BaseFragment fragment) {
        Activity activity = visibleActivity(fragment);
        if (activity == null) {
            return;
        }
        if (active != null && !active.canContinue()) {
            active.stop();
        }
        if (active != null) {
            // Keep the existing progress/confirmation dialog attached to its original fragment.
            return;
        }
        WegramDeletedDialogsCleanup cleanup = WegramDeletedDialogsCleanup.forCurrentAccount(fragment.getCurrentAccount());
        if (cleanup == null) {
            return;
        }
        active = new WegramDeletedAccountsCleanup(fragment, cleanup);
        active.scan(activity, fragment);
    }

    private static Activity visibleActivity(BaseFragment fragment) {
        if (fragment == null || fragment.isFinished || fragment.isPaused()) {
            return null;
        }
        Activity activity = fragment.getParentActivity();
        return activity != null && !activity.isFinishing() && !activity.isDestroyed() ? activity : null;
    }

    private boolean canContinue() {
        return active == this && !finished && cleanup.isCurrentSession() && visibleActivity(ownerFragment.get()) != null;
    }

    private String text(int resourceId, Object... args) {
        BaseFragment fragment = ownerFragment.get();
        return WegramStrings.contextForLanguage(fragment != null ? fragment.getContext() : null).getString(resourceId, args);
    }

    private void scan(Activity activity, BaseFragment fragment) {
        AlertDialog dialog = new AlertDialog.Builder(activity, AlertDialog.ALERT_TYPE_LOADING, fragment.getResourceProvider())
                .setTitle(text(R.string.WgClearDeletedAccounts))
                .setMessage(text(R.string.WgClearDeletedAccountsScanning))
                .setNegativeButton(getString(R.string.Cancel), null)
                .create();
        if (!showOperationDialog(dialog)) {
            finish(null);
            return;
        }
        AndroidUtilities.runOnUIThread(scanTimeout, SCAN_TIMEOUT_MS);
        cleanup.scan(this::onScanned);
    }

    private void onScanned(MessagesStorage.DeletedPrivateDialogsScan scan) {
        AndroidUtilities.cancelRunOnUIThread(scanTimeout);
        if (!canContinue()) {
            finish(null);
            return;
        }
        closeOperationDialog();
        if (!scan.available) {
            finish(text(R.string.WgClearDeletedAccountsScanFailed));
            return;
        }
        String skipped = scan.unresolvedCount > 0
                ? "\n\n" + text(R.string.WgClearDeletedAccountsUnverified, scan.unresolvedCount) : "";
        if (scan.userIds.isEmpty()) {
            finish(text(R.string.WgClearDeletedAccountsNone) + skipped);
            return;
        }
        targets = scan.userIds;
        BaseFragment fragment = ownerFragment.get();
        Activity activity = visibleActivity(fragment);
        if (activity == null) {
            finish(null);
            return;
        }
        AlertDialog confirm = new AlertDialog.Builder(activity, fragment.getResourceProvider())
                .setTitle(text(R.string.WgClearDeletedAccounts))
                .setMessage(text(R.string.WgClearDeletedAccountsConfirm, targets.size()) + skipped)
                .setNegativeButton(getString(R.string.Cancel), null)
                .setPositiveButton(getString(R.string.Delete), (dialog, which) -> {
                    if (displayed == dialog && !confirmed && canContinue()) {
                        confirmed = true;
                        displayed = null;
                        AndroidUtilities.runOnUIThread(this::startRemoval);
                    }
                })
                .create();
        if (!showOperationDialog(confirm)) {
            finish(null);
        } else {
            confirm.makeRed(DialogInterface.BUTTON_POSITIVE);
        }
    }

    private void startRemoval() {
        BaseFragment fragment = ownerFragment.get();
        Activity activity = visibleActivity(fragment);
        if (!canContinue() || activity == null) {
            finishRemoval();
            return;
        }
        if (!ApplicationLoader.isNetworkOnline()) {
            finish(text(R.string.WgDeleteOffline));
            return;
        }
        AlertDialog progress = new AlertDialog.Builder(activity, AlertDialog.ALERT_TYPE_LOADING, fragment.getResourceProvider())
                .setTitle(text(R.string.WgClearDeletedAccounts))
                .setMessage(text(R.string.WgClearDeletedAccountsProgress, 0, targets.size()))
                .setNegativeButton(getString(R.string.Stop), null)
                .create();
        if (!showOperationDialog(progress)) {
            finishRemoval();
            return;
        }
        removeNext();
    }

    private void removeNext() {
        if (!canContinue() || nextIndex == targets.size()) {
            finishRemoval();
            return;
        }
        final long dialogId = targets.get(nextIndex++);
        cancelRemoval = cleanup.remove(dialogId, this::canContinue, result -> {
            cancelRemoval = null;
            if (result == WegramDeletedDialogsCleanup.Result.REMOVED) {
                removed++;
            } else {
                unfinished.add(dialogId);
            }
            if (result == WegramDeletedDialogsCleanup.Result.STOP || !canContinue() || nextIndex == targets.size()) {
                finishRemoval();
            } else if (displayed != null) {
                displayed.setMessage(text(R.string.WgClearDeletedAccountsProgress, nextIndex, targets.size()));
                displayed.setProgress((int) (100L * nextIndex / targets.size()));
                AndroidUtilities.runOnUIThread(nextChat, NEXT_CHAT_DELAY_MS);
            }
        });
    }

    private boolean showOperationDialog(AlertDialog dialog) {
        BaseFragment fragment = ownerFragment.get();
        if (fragment == null) {
            return false;
        }
        displayed = dialog;
        if (fragment.showDialog(dialog, dismissed -> {
            if (displayed == dismissed) {
                displayed = null;
                stop();
            }
        }) == null) {
            displayed = null;
            return false;
        }
        dialog.setCanceledOnTouchOutside(false);
        return true;
    }

    private void closeOperationDialog() {
        AlertDialog previous = displayed;
        displayed = null;
        if (previous != null) {
            previous.dismiss();
        }
    }

    private void stop() {
        if (cancelRemoval != null) {
            cancelRemoval.run();
        } else if (confirmed) {
            finishRemoval();
        } else {
            finish(null);
        }
    }

    private void finishRemoval() {
        if (finished) {
            return;
        }
        unfinished.addAll(targets.subList(nextIndex, targets.size()));
        cleanup.rememberUnfinished(unfinished);
        finish(unfinished.isEmpty()
                ? text(R.string.WgClearDeletedAccountsComplete, removed)
                : text(R.string.WgClearDeletedAccountsIncomplete, removed, unfinished.size()));
    }

    private void finish(CharSequence message) {
        if (finished) {
            return;
        }
        finished = true;
        if (active == this) {
            active = null;
        }
        AndroidUtilities.cancelRunOnUIThread(scanTimeout);
        AndroidUtilities.cancelRunOnUIThread(nextChat);
        closeOperationDialog();
        BaseFragment fragment = ownerFragment.get();
        Activity activity = visibleActivity(fragment);
        if (message != null && activity != null && cleanup.isCurrentSession()) {
            fragment.showDialog(new AlertDialog.Builder(activity, fragment.getResourceProvider())
                    .setTitle(text(R.string.WgClearDeletedAccounts))
                    .setMessage(message)
                    .setPositiveButton(getString(R.string.OK), null)
                    .create());
        }
    }
}
