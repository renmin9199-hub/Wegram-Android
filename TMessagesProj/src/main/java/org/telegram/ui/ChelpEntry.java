/* SPDX-License-Identifier: GPL-2.0-or-later */

package org.telegram.ui;

import android.app.Activity;
import android.content.Context;
import android.os.Bundle;

import androidx.annotation.StringRes;
import androidx.annotation.UiThread;

import org.telegram.messenger.AndroidUtilities;
import org.telegram.messenger.ChatObject;
import org.telegram.messenger.MessagesController;
import org.telegram.messenger.MessagesStorage;
import org.telegram.messenger.R;
import org.telegram.messenger.UserConfig;
import org.telegram.tgnet.ConnectionsManager;
import org.telegram.tgnet.TLRPC;
import org.telegram.ui.ActionBar.BaseFragment;
import org.telegram.ui.Components.BulletinFactory;
import org.telegram.utils.localization.WegramStrings;

import java.lang.ref.WeakReference;
import java.util.WeakHashMap;

/** Opens an approved assistant bot using the account that owns the visible page. */
public final class ChelpEntry {
    public enum BotTarget {
        CHELP("chelp", R.string.ChelpTitle, R.string.ChelpOpenError),
        HUWEI("huwei", R.string.HuweiTitle, R.string.HuweiOpenError),
        CLONE_SUPPORT("sixinbot", R.string.WgCloneSupport, R.string.WgCloneUnavailable, "clone");

        private final String username;
        @StringRes private final int title;
        @StringRes private final int openError;

        private final String startParam;

        BotTarget(String username, int title, int openError) {
            this(username, title, openError, null);
        }

        BotTarget(String username, int title, int openError, String startParam) {
            this.startParam = startParam;
            this.username = username;
            this.title = title;
            this.openError = openError;
        }
    }

    private static final long RESOLVE_TIMEOUT_MS = 20000;
    private static final WeakHashMap<BaseFragment, PendingOpen> pendingOpens = new WeakHashMap<>();

    private ChelpEntry() {
    }

    public static String getTitle(Context context) {
        return getTitle(context, BotTarget.CHELP);
    }

    public static String getTitle(Context context, BotTarget target) {
        return WegramStrings.getString(context, target.title);
    }

    public static BotTarget getManagementBot(TLRPC.Chat chat) {
        if (chat == null) {
            return null;
        }
        return ChatObject.isChannelAndNotMegaGroup(chat) ? BotTarget.CHELP : BotTarget.HUWEI;
    }

    public static String getDescription(Context context) {
        return WegramStrings.getString(context, R.string.ChelpDescription);
    }

    @UiThread
    public static void open(BaseFragment fragment) {
        open(fragment, BotTarget.CHELP);
    }

    @UiThread
    public static void open(BaseFragment fragment, BotTarget target) {
        if (target == null || !isVisible(fragment)) {
            return;
        }
        final int account = fragment.getCurrentAccount();
        final UserConfig userConfig = UserConfig.getInstance(account);
        if (UserConfig.selectedAccount != account || !userConfig.isClientActivated()) {
            return;
        }

        final long userId = userConfig.getClientUserId();
        final String sessionId = userConfig.getNotificationSessionId();
        final PendingOpen previous = pendingOpens.get(fragment);
        if (previous != null && previous.target == target && previous.account == account && previous.userId == userId
                && previous.loginTime == userConfig.loginTime && previous.sessionId.equals(sessionId)) {
            return;
        }
        cancel(fragment);

        final PendingOpen pending = new PendingOpen(account, userId, userConfig.loginTime, sessionId, target);
        pendingOpens.put(fragment, pending);
        final WeakReference<BaseFragment> fragmentReference = new WeakReference<>(fragment);
        final MessagesController controller = MessagesController.getInstance(account);
        final ConnectionsManager connections = ConnectionsManager.getInstance(account);
        pending.timeout = () -> {
            final BaseFragment origin = fragmentReference.get();
            if (origin != null && pendingOpens.get(origin) == pending) {
                cancel(origin);
                if (isCurrent(origin, pending)) {
                    showError(origin, pending.target);
                }
            }
        };
        AndroidUtilities.runOnUIThread(pending.timeout, RESOLVE_TIMEOUT_MS);

        // Own this request so leaving the page cancels only this entry's work.
        // The shared username resolver can retain consumers indefinitely offline
        // and show errors on whichever unrelated screen is currently on top.
        final TLRPC.TL_contacts_resolveUsername request = new TLRPC.TL_contacts_resolveUsername();
        request.username = target.username;
        pending.requestId = connections.sendRequest(request, (response, error) -> AndroidUtilities.runOnUIThread(() -> {
            final BaseFragment origin = fragmentReference.get();
            if (origin == null || pendingOpens.get(origin) != pending) {
                return;
            }
            pending.requestId = 0;
            AndroidUtilities.cancelRunOnUIThread(pending.timeout);
            if (!isCurrent(origin, pending)) {
                cancel(origin);
                return;
            }

            final TLRPC.TL_contacts_resolvedPeer result = error == null && response instanceof TLRPC.TL_contacts_resolvedPeer
                    ? (TLRPC.TL_contacts_resolvedPeer) response : null;
            TLRPC.User bot = null;
            if (result != null && result.peer instanceof TLRPC.TL_peerUser) {
                for (TLRPC.User user : result.users) {
                    if (user.id == result.peer.user_id) {
                        bot = user;
                        break;
                    }
                }
            }
            if (bot == null || !bot.bot || bot.deleted) {
                cancel(origin);
                showError(origin, pending.target);
                return;
            }

            controller.putUsers(result.users, false);
            controller.putChats(result.chats, false);
            MessagesStorage.getInstance(account).putUsersAndChats(result.users, result.chats, false, true);
            final Bundle arguments = new Bundle();
            arguments.putLong("user_id", bot.id);
            if (controller.checkCanOpenChat(arguments, origin)) {
                if (target.startParam != null) {
                    java.util.List<BaseFragment> stack = origin.getParentLayout().getFragmentStack();
                    for (int i = stack.size() - 1; i >= 0; i--) {
                        BaseFragment page = stack.get(i);
                        if (!(page instanceof ChatActivity) || page.isFinished || page.getCurrentAccount() != account) continue;
                        ChatActivity existing = (ChatActivity) page;
                        if (existing.getDialogId() != bot.id || existing.getChatMode() != 0 || existing.isThreadChat()) continue;
                        org.telegram.ui.ActionBar.INavigationLayout.NavigationParams nav =
                            new org.telegram.ui.ActionBar.INavigationLayout.NavigationParams(existing).setCheckPresentFromDelegate(false);
                        nav.reuseStackEntry = true;
                        if (origin.presentFragment(nav)) {
                            existing.startBotFromAccountSettings(target.startParam, pending.userId, pending.sessionId);
                        } else {
                            cancel(origin);
                            if (isCurrent(origin, pending)) showError(origin, target);
                        }
                        return;
                    }
                    ChatActivity.putBotStartFromSettings(arguments, target.startParam, pending.userId, pending.sessionId);
                }
                final ChatActivity chat = new ChatActivity(arguments);
                chat.setCurrentAccount(account);
                // Keep the click guard until navigation pauses the origin page.
                if (origin.presentFragment(chat)) {
                    return;
                }
                cancel(origin);
                if (isCurrent(origin, pending)) {
                    showError(origin, pending.target);
                }
                return;
            }
            // checkCanOpenChat supplies its own explanation when access is denied.
            cancel(origin);
        }), ConnectionsManager.RequestFlagFailOnServerErrors);
        connections.bindRequestToGuid(pending.requestId, fragment.getClassGuid());
    }

    @UiThread
    public static void cancel(BaseFragment fragment) {
        final PendingOpen pending = pendingOpens.remove(fragment);
        if (pending != null) {
            AndroidUtilities.cancelRunOnUIThread(pending.timeout);
            if (pending.requestId != 0) {
                ConnectionsManager.getInstance(pending.account).cancelRequest(pending.requestId, true);
                pending.requestId = 0;
            }
        }
    }

    private static boolean isCurrent(BaseFragment origin, PendingOpen pending) {
        final UserConfig config = UserConfig.getInstance(pending.account);
        return isVisible(origin) && origin.getCurrentAccount() == pending.account
                && UserConfig.selectedAccount == pending.account && config.isClientActivated()
                && config.getClientUserId() == pending.userId && config.loginTime == pending.loginTime
                && pending.sessionId.equals(config.getNotificationSessionId());
    }

    private static void showError(BaseFragment origin, BotTarget target) {
        BulletinFactory.of(origin).createErrorBulletin(
                WegramStrings.getString(origin.getContext(), target.openError)).show();
    }

    private static boolean isVisible(BaseFragment fragment) {
        if (fragment == null || fragment.isFinished || fragment.isPaused()
                || fragment.getParentLayout() == null || fragment.getFragmentView() == null
                || !fragment.getFragmentView().isAttachedToWindow()
                || !fragment.getFragmentView().isShown()) {
            return false;
        }
        BaseFragment visible = fragment.getParentLayout().getLastFragment();
        while (visible instanceof ViewPagerActivity) {
            visible = ((ViewPagerActivity) visible).getCurrentVisibleFragment();
        }
        if (visible != fragment) {
            return false;
        }
        final Activity activity = fragment.getParentActivity();
        return activity != null && !activity.isFinishing() && !activity.isDestroyed();
    }

    private static final class PendingOpen {
        final int account;
        final long userId;
        final long loginTime;
        final String sessionId;
        final BotTarget target;
        int requestId;
        Runnable timeout;

        PendingOpen(int account, long userId, long loginTime, String sessionId, BotTarget target) {
            this.account = account;
            this.userId = userId;
            this.loginTime = loginTime;
            this.sessionId = sessionId;
            this.target = target;
        }
    }
}
