package org.telegram.ui.Components;

import android.os.Bundle;
import android.text.TextUtils;

import org.telegram.messenger.DialogObject;
import org.telegram.messenger.ForwardReceipt;
import org.telegram.messenger.ForwardingOptions;
import org.telegram.messenger.LocaleController;
import org.telegram.messenger.MessageObject;
import org.telegram.messenger.MessagesController;
import org.telegram.messenger.MessagesStorage;
import org.telegram.messenger.NotificationCenter;
import org.telegram.messenger.R;
import org.telegram.messenger.SendMessagesHelper;
import org.telegram.messenger.UserConfig;
import org.telegram.messenger.WegramChatPreferences;
import org.telegram.tgnet.TLRPC;
import org.telegram.ui.ActionBar.AlertDialog;
import org.telegram.ui.ActionBar.BaseFragment;
import org.telegram.ui.ChatActivity;
import org.telegram.ui.Components.Forum.ForumUtilities;
import org.telegram.ui.DialogsActivity;
import org.telegram.ui.ProfileActivity;
import org.telegram.ui.TopicsFragment;
import org.telegram.utils.localization.WegramStrings;

import java.util.ArrayList;

/** Full-size forwarding picker for shared media and individual photos opened in the viewer. */
public final class ForwardMediaPicker {
    private final BaseFragment host;
    private final Runnable clearSelection;
    private final boolean closeChatsBeforePreview;

    private ForwardMediaPicker(BaseFragment host, Runnable clearSelection, boolean closeChatsBeforePreview) {
        this.host = host;
        this.clearSelection = clearSelection;
        this.closeChatsBeforePreview = closeChatsBeforePreview;
    }

    static DialogsActivity forSharedMedia(int account, ArrayList<MessageObject> messages,
                                          BaseFragment host, Runnable clearSelection) {
        return new ForwardMediaPicker(host, clearSelection, true).create(account, messages);
    }

    public static DialogsActivity forPhoto(int account, ArrayList<MessageObject> messages, ChatActivity host) {
        return new ForwardMediaPicker(host, null, false).create(account, messages);
    }

    private DialogsActivity create(int forwardingAccount, ArrayList<MessageObject> sourceMessages) {
        Bundle args = new Bundle();
        args.putBoolean("onlySelect", true);
        args.putBoolean("canSelectTopics", true);
        args.putInt("dialogsType", DialogsActivity.DIALOGS_TYPE_FORWARD);
        DialogsActivity fragment = new DialogsActivity(args);
        fragment.setCurrentAccount(forwardingAccount);
        final ForwardingOptions.Snapshot sourceSession = fragment.getForwardingOptions().snapshot(
                forwardingAccount, sourceMessages, new ArrayList<>(), null);
        fragment.setDelegate(new DialogsActivity.DialogsActivityDelegate() {
            @Override
            public boolean supportsForwardingOptions() { return true; }
            @Override public boolean canForwardContentTo(TLRPC.Chat chat) {
                return DialogsActivity.canForwardGroupContent(chat, sourceMessages);
            }

            @Override
            public DialogsActivity.DialogsActivityDelegate prepareForSending(DialogsActivity picker,
                    ArrayList<MessagesStorage.TopicKey> scheduledTargets, CharSequence scheduledComment) {
                final ForwardingOptions.Snapshot prepared = picker.getForwardingOptions().snapshot(
                        forwardingAccount, sourceMessages, scheduledTargets, scheduledComment);
                return (nextPicker, targets, comment, param, notify, date, repeat, topics) ->
                        sourceSession.isSessionValid() && sendSelectedForwarding(nextPicker, prepared, notify, date, repeat);
            }

            @Override
            public boolean didSelectDialogs(DialogsActivity picker, ArrayList<MessagesStorage.TopicKey> targets,
                    CharSequence comment, boolean param, boolean notify, int date, int repeat, TopicsFragment topics) {
                if (!sourceSession.isSessionValid()) return false;
                return sendSelectedForwarding(picker, picker.getForwardingOptions().snapshot(
                        forwardingAccount, sourceMessages, targets, comment), notify, date, repeat);
            }
        });
        return fragment;
    }

    private void clearForwardingSelection() {
        if (clearSelection != null) clearSelection.run();
    }

    private boolean checkSelectedForwardingAllowed(ForwardingOptions.Snapshot snapshot, DialogsActivity fragment) {
        if (fragment.isFinished || fragment.getCurrentAccount() != snapshot.account || !snapshot.isSessionValid()) return false;
        ArrayList<MessageObject> messages = snapshot.copyMessages();
        int restriction = ForwardingOptions.getRestriction(snapshot.account, messages, snapshot.hideSource);
        for (MessagesStorage.TopicKey target : snapshot.copyTargets()) {
            if (snapshot.hideSource && DialogObject.isEncryptedDialog(target.dialogId)) restriction = 2;
            if (target.topicId != 0 && MessagesController.getInstance(snapshot.account).getTopicsController().findTopic(-target.dialogId, target.topicId) == null) restriction = 1;
        }
        if (restriction != 0) {
            if (fragment.getParentActivity() != null) {
                fragment.showDialog(new AlertDialog.Builder(fragment.getParentActivity(), fragment.getResourceProvider())
                        .setTitle(LocaleController.getString(R.string.AppName))
                        .setMessage(WegramStrings.getString(fragment.getParentActivity(), restriction == 2 ? R.string.WegramHideSourceUnavailable : R.string.WegramForwardingUnavailable))
                        .setPositiveButton(LocaleController.getString(R.string.OK), null).create());
            }
            return false;
        }
        for (MessagesStorage.TopicKey target : snapshot.copyTargets()) {
            TLRPC.Chat chat = MessagesController.getInstance(snapshot.account).getChat(-target.dialogId);
            if (chat != null) {
                for (MessageObject message : messages) {
                    int error = SendMessagesHelper.canSendMessageToChat(chat, message);
                    if (error != 0) {
                        AlertsCreator.showSendMediaAlert(error, fragment, fragment.getResourceProvider());
                        return false;
                    }
                }
            }
            if (AlertsCreator.checkSlowMode(fragment.getContext(), snapshot.account, target.dialogId, !TextUtils.isEmpty(snapshot.comment))) return false;
        }
        return true;
    }

    private boolean sendSelectedForwarding(DialogsActivity fragment, ForwardingOptions.Snapshot inputSnapshot,
            boolean notify, int scheduleDate, int scheduleRepeatPeriod) {
        final ForwardingOptions.Snapshot snapshot = fragment.checkGroupTargets(inputSnapshot);
        final ArrayList<MessagesStorage.TopicKey> targets = snapshot.copyTargets();
        final ArrayList<MessageObject> messages = snapshot.copyMessages();
        if (targets.isEmpty() || messages.isEmpty() || !checkSelectedForwardingAllowed(snapshot, fragment)) return false;
        final int forwardingAccount = snapshot.account;
        if (ForwardingOptions.resolveTopics(forwardingAccount, targets) == null) {
            fragment.showForwardingIssue(false, null);
            return false;
        }
        if (targets.size() > 1 || targets.get(0).dialogId == UserConfig.getInstance(forwardingAccount).getClientUserId()
                || snapshot.comment != null || scheduleDate != 0 || !notify) {
            final boolean hasComment = !TextUtils.isEmpty(snapshot.comment);
            final int expected = messages.size() + (hasComment ? 1 : 0);
            boolean[] submittedSynchronously = {false};
            AlertsCreator.ensurePaidMessagesMultiConfirmationTopicKeys(forwardingAccount, targets, expected, prices -> {
                if (fragment.isFinished || fragment.checkGroupTargets(snapshot).copyTargets().isEmpty()
                        || !checkSelectedForwardingAllowed(snapshot, fragment)) return;
                ArrayList<ForwardingOptions.TopicDestination> topics = ForwardingOptions.resolveTopics(forwardingAccount, targets);
                if (topics == null) {
                    fragment.showForwardingIssue(false, null);
                    return;
                }
                if (!snapshot.beginSend()) return;
                ForwardReceipt receipt = ForwardReceipt.start(snapshot, expected);
                SendMessagesHelper sender = SendMessagesHelper.getInstance(forwardingAccount);
                int sentTargets = 0;
                boolean partial = false;
                try {
                    for (int i = 0; i < targets.size(); i++) {
                        MessagesStorage.TopicKey target = targets.get(i);
                        ForwardingOptions.TopicDestination destination = topics.get(i);
                        long did = target.dialogId;
                        MessageObject reply = destination.reply(forwardingAccount);
                        long monoPeer = destination.monoForumPeer();
                        long payStars = prices == null ? 0 : prices.getOrDefault(did, 0L);
                        ForwardingOptions.TargetResult result = ForwardingOptions.submitTarget(forwardingAccount, target, messages.size(),
                                receipt, () -> sender.sendMessage(messages, did, snapshot.hideSource, false, notify,
                                        scheduleDate, scheduleRepeatPeriod, reply, -1, payStars, monoPeer, null),
                                hasComment ? () -> {
                                    SendMessagesHelper.SendMessageParams params = SendMessagesHelper.SendMessageParams.of(snapshot.comment,
                                            did, reply, reply, null, WegramChatPreferences.isLinkPreviewEnabled(),
                                            snapshot.copyCommentEntities(), null, null, notify, scheduleDate, scheduleRepeatPeriod, null, false);
                                    params.payStars = payStars;
                                    params.monoForumPeer = monoPeer;
                                    sender.sendMessage(params);
                                } : null);
                        if (result.submitted()) sentTargets++;
                        partial |= !result.complete();
                    }
                } finally {
                    ForwardReceipt.end();
                }
                if (sentTargets == 0) {
                    snapshot.allowRetryIfNotSubmitted();
                    fragment.showForwardingIssue(false, null);
                    return;
                }
                submittedSynchronously[0] = true;
                if (fragment.resetDelegate) fragment.setDelegate(null);
                clearForwardingSelection();
                if (partial) {
                    fragment.showForwardingIssue(true, fragment::finishFragment);
                    return;
                }
                fragment.finishFragment();
                UndoView undoView = host instanceof ProfileActivity ? ((ProfileActivity) host).getUndoView()
                        : host instanceof ChatActivity ? ((ChatActivity) host).getUndoView() : null;
                if (undoView != null) {
                    if (targets.size() == 1) undoView.showWithAction(targets.get(0).dialogId, UndoView.ACTION_FWD_MESSAGES, messages.size());
                    else undoView.showWithAction(0, UndoView.ACTION_FWD_MESSAGES, messages.size(), targets.size(), null, null);
                }
            });
            return submittedSynchronously[0];
        }
        final MessagesStorage.TopicKey target = targets.get(0);
        final long did = target.dialogId;
        Bundle args = new Bundle();
        args.putBoolean("scrollToTopOnResume", true);
        if (DialogObject.isEncryptedDialog(did)) {
            args.putInt("enc_id", DialogObject.getEncryptedChatId(did));
        } else {
            if (DialogObject.isUserDialog(did)) args.putLong("user_id", did);
            else args.putLong("chat_id", -did);
            if (!MessagesController.getInstance(forwardingAccount).checkCanOpenChat(args, fragment)) return false;
        }
        if (MessagesController.getInstance(forwardingAccount).isMonoForum(did)) {
            args.putInt("chatMode", ChatActivity.MODE_SUGGESTIONS);
            if (!MessagesController.getInstance(forwardingAccount).isMonoForumWithManageRights(did)) args.putBoolean("isSubscriberSuggestions", true);
        }
        if (closeChatsBeforePreview) {
            NotificationCenter.getInstance(forwardingAccount).postNotificationName(NotificationCenter.closeChats);
        }
        ChatActivity chatActivity = new ChatActivity(args);
        chatActivity.setCurrentAccount(forwardingAccount);
        ForumUtilities.applyTopic(chatActivity, target);
        if (!fragment.presentFragment(chatActivity, true)) return false;
        clearForwardingSelection();
        chatActivity.showFieldPanelForForward(true, messages, snapshot.hideSource);
        return true;
    }
}
