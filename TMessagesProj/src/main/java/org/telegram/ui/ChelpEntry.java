/* SPDX-License-Identifier: GPL-2.0-or-later */
/*
 * Wegram project contribution: client integration for the Chelp Bot and Mini App.
 * See COPYRIGHT.md in the repository root for provenance and rights-holder status.
 */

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
import org.telegram.messenger.SharedPrefsHelper;
import org.telegram.messenger.UserConfig;
import org.telegram.tgnet.ConnectionsManager;
import org.telegram.tgnet.TLRPC;
import org.telegram.ui.ActionBar.BaseFragment;
import org.telegram.ui.ActionBar.AlertDialog;
import org.telegram.ui.ActionBar.BottomSheetTabs;
import org.telegram.ui.Components.AlertsCreator;
import org.telegram.ui.Components.BulletinFactory;
import org.telegram.ui.bots.BotWebViewAttachedSheet;
import org.telegram.ui.bots.BotWebViewSheet;
import org.telegram.ui.bots.WebViewRequestProps;
import org.telegram.utils.localization.WegramStrings;

import java.lang.ref.WeakReference;
import java.util.Objects;
import java.util.WeakHashMap;
import java.util.concurrent.atomic.AtomicBoolean;

/** Opens an approved assistant bot using the account that owns the visible page. */
public final class ChelpEntry {
    public enum BotTarget {
        CHELP("console", R.string.ChelpTitle, R.string.ChelpOpenError),
        HUWEI("guard", R.string.HuweiTitle, R.string.HuweiOpenError),
        CLONE_SUPPORT("support", R.string.WgCloneSupport, R.string.WgCloneUnavailable);

        private final String serviceId;
        @StringRes private final int title;
        @StringRes private final int openError;

        BotTarget(String serviceId, @StringRes int title, @StringRes int openError) {
            this.serviceId = serviceId;
            this.title = title;
            this.openError = openError;
        }
    }

    private static final long RESOLVE_TIMEOUT_MS = 20000;
    private static final long MINI_APP_OPEN_GUARD_MS = 600;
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
        if (target == null) {
            return;
        }
        final PendingOpen pending = begin(fragment, target, null, null);
        if (pending == null) {
            return;
        }
        final WeakReference<BaseFragment> fragmentReference = new WeakReference<>(fragment);
        pending.catalogRequest = WegramServiceDirectoryStore.load(catalog -> {
            final BaseFragment origin = fragmentReference.get();
            if (!canContinue(origin, pending)) {
                return;
            }
            pending.catalogRequest = null;
            final WegramServiceDirectory.Service service = catalog == null ? null : catalog.getService(target.serviceId);
            resolveDestination(origin, pending, catalog, service);
        });
    }

    @UiThread
    static void openService(BaseFragment fragment, WegramServiceDirectory.Snapshot catalog, WegramServiceDirectory.Service service) {
        final PendingOpen pending = begin(fragment, null, catalog, service);
        if (pending != null) {
            resolveDestination(fragment, pending, catalog, service);
        }
    }

    private static PendingOpen begin(BaseFragment fragment, BotTarget shortcut, WegramServiceDirectory.Snapshot catalog,
                                     WegramServiceDirectory.Service service) {
        if (!isVisible(fragment)) {
            return null;
        }
        final int account = fragment.getCurrentAccount();
        final UserConfig userConfig = UserConfig.getInstance(account);
        if (UserConfig.selectedAccount != account || !userConfig.isClientActivated()) {
            return null;
        }

        final PendingOpen previous = pendingOpens.get(fragment);
        if (previous != null && previous.shortcut == shortcut && previous.catalog == catalog && previous.service == service
                && isCurrent(fragment, previous)) {
            return null;
        }
        cancel(fragment);

        final PendingOpen pending = new PendingOpen(account, userConfig.getClientUserId(), userConfig.loginTime,
                userConfig.getNotificationSessionId(), shortcut, catalog, service);
        pendingOpens.put(fragment, pending);
        final WeakReference<BaseFragment> fragmentReference = new WeakReference<>(fragment);
        pending.timeout = () -> {
            final BaseFragment origin = fragmentReference.get();
            if (canContinue(origin, pending)) {
                fail(origin, pending.openError);
            }
        };
        AndroidUtilities.runOnUIThread(pending.timeout, RESOLVE_TIMEOUT_MS);
        pending.showProgress = () -> {
            BaseFragment origin = fragmentReference.get();
            if (!canContinue(origin, pending)) return;
            pending.progress = new AlertDialog(origin.getParentActivity(), AlertDialog.ALERT_TYPE_SPINNER, origin.getResourceProvider());
            pending.progress.setOnCancelListener(dialog -> {
                BaseFragment page = fragmentReference.get();
                if (page != null && pendingOpens.get(page) == pending) cancel(page);
            });
            pending.progress.show();
        };
        AndroidUtilities.runOnUIThread(pending.showProgress, 250);
        return pending;
    }

    private static void resolveDestination(BaseFragment fragment, PendingOpen pending,
                                           WegramServiceDirectory.Snapshot catalog, WegramServiceDirectory.Service service) {
        if (!WegramServiceDirectoryStore.isCurrent(catalog, service)) {
            fail(fragment, R.string.WgServiceUnavailable);
            return;
        }
        // The clone action selects the existing bot workflow even if its catalog row simply opens chat.
        final String startParam = pending.shortcut == BotTarget.CLONE_SUPPORT && service.startParam == null
                && !service.mainApp && service.miniAppShortName == null
                ? "clone" : service.startParam;
        final int account = pending.account;
        final WeakReference<BaseFragment> fragmentReference = new WeakReference<>(fragment);
        final MessagesController controller = MessagesController.getInstance(account);
        final ConnectionsManager connections = ConnectionsManager.getInstance(account);

        // Own this request so leaving the page cancels only this entry's work.
        // The shared username resolver can retain consumers indefinitely offline
        // and show errors on whichever unrelated screen is currently on top.
        final TLRPC.TL_contacts_resolveUsername request = new TLRPC.TL_contacts_resolveUsername();
        request.username = service.botUsername;
        pending.requestId = connections.sendRequest(request, (response, error) -> AndroidUtilities.runOnUIThread(() -> {
            final BaseFragment origin = fragmentReference.get();
            if (!canContinue(origin, pending)) {
                return;
            }
            pending.requestId = 0;
            if (!WegramServiceDirectoryStore.isCurrent(catalog, service)) {
                fail(origin, R.string.WgServiceUnavailable);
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
            if (bot == null || !bot.bot || bot.deleted || bot.id != service.botId
                    || (service.mainApp && !bot.bot_has_main_app)) {
                fail(origin, pending.openError);
                return;
            }

            controller.putUsers(result.users, false);
            controller.putChats(result.chats, false);
            MessagesStorage.getInstance(account).putUsersAndChats(result.users, result.chats, false, true);
            final Bundle arguments = new Bundle();
            arguments.putLong("user_id", bot.id);
            if (controller.checkCanOpenChat(arguments, origin)) {
                if (service.miniAppShortName != null) {
                    resolveNamedMiniApp(origin, pending, catalog, service, bot);
                    return;
                }
                AndroidUtilities.cancelRunOnUIThread(pending.timeout);
                hideProgress(pending);
                if (service.mainApp) {
                    keepMiniAppOpenGuard(fragmentReference, pending);
                    controller.openApp(origin, bot, startParam, origin.getClassGuid(), null);
                    return;
                }
                if (startParam != null) {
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
                            existing.startBotFromAccountSettings(startParam, pending.userId, pending.sessionId);
                        } else {
                            cancel(origin);
                            if (isCurrent(origin, pending)) showError(origin, pending.openError);
                        }
                        return;
                    }
                    ChatActivity.putBotStartFromSettings(arguments, startParam, pending.userId, pending.sessionId);
                }
                final ChatActivity chat = new ChatActivity(arguments);
                chat.setCurrentAccount(account);
                // Keep the click guard until navigation pauses the origin page.
                if (origin.presentFragment(chat)) {
                    return;
                }
                cancel(origin);
                if (isCurrent(origin, pending)) {
                    showError(origin, pending.openError);
                }
                return;
            }
            // checkCanOpenChat supplies its own explanation when access is denied.
            cancel(origin);
        }), ConnectionsManager.RequestFlagFailOnServerErrors);
        connections.bindRequestToGuid(pending.requestId, fragment.getClassGuid());
    }

    private static void resolveNamedMiniApp(BaseFragment origin, PendingOpen pending, WegramServiceDirectory.Snapshot catalog,
                                            WegramServiceDirectory.Service service, TLRPC.User bot) {
        final TLRPC.TL_inputBotAppShortName app = new TLRPC.TL_inputBotAppShortName();
        app.bot_id = MessagesController.getInstance(pending.account).getInputUser(bot);
        app.short_name = service.miniAppShortName;
        final TLRPC.TL_messages_getBotApp request = new TLRPC.TL_messages_getBotApp();
        request.app = app;

        final WeakReference<BaseFragment> fragmentReference = new WeakReference<>(origin);
        final ConnectionsManager connections = ConnectionsManager.getInstance(pending.account);
        pending.requestId = connections.sendRequest(request, (response, error) -> AndroidUtilities.runOnUIThread(() -> {
            final BaseFragment page = fragmentReference.get();
            if (!canContinue(page, pending)) {
                return;
            }
            pending.requestId = 0;
            AndroidUtilities.cancelRunOnUIThread(pending.timeout);
            hideProgress(pending);
            if (!canOpenService(page, pending, catalog, service)) {
                return;
            }
            final TLRPC.TL_messages_botApp result = error == null && response instanceof TLRPC.TL_messages_botApp
                    ? (TLRPC.TL_messages_botApp) response : null;
            if (result == null || !(result.app instanceof TLRPC.TL_botApp) || result.app.id <= 0
                    || !service.miniAppShortName.equalsIgnoreCase(result.app.short_name)) {
                fail(page, pending.openError);
                return;
            }

            if (result.inactive) {
                // Declining terms releases the click guard without changing attachment menu membership.
                WebAppDisclaimerAlert.showForFragment(page,
                        accepted -> AndroidUtilities.runOnUIThread(() ->
                                confirmNamedMiniApp(fragmentReference, pending, catalog, service, bot, result)),
                        () -> cancelPending(fragmentReference, pending));
            } else {
                confirmNamedMiniApp(fragmentReference, pending, catalog, service, bot, result);
            }
        }), ConnectionsManager.RequestFlagFailOnServerErrors);
        connections.bindRequestToGuid(pending.requestId, origin.getClassGuid());
    }

    private static void confirmNamedMiniApp(WeakReference<BaseFragment> fragmentReference, PendingOpen pending,
                                           WegramServiceDirectory.Snapshot catalog, WegramServiceDirectory.Service service,
                                           TLRPC.User bot, TLRPC.TL_messages_botApp app) {
        final BaseFragment page = fragmentReference.get();
        if (!canOpenService(page, pending, catalog, service)) {
            return;
        }
        if (!app.request_write_access) {
            showNamedMiniApp(page, fragmentReference, pending, service, bot, app, false);
            return;
        }

        final AtomicBoolean allowWrite = new AtomicBoolean();
        final AtomicBoolean confirmed = new AtomicBoolean();
        AlertsCreator.createBotLaunchAlert(page, allowWrite, bot, () -> {
            if (!confirmed.compareAndSet(false, true)) {
                return;
            }
            final BaseFragment origin = fragmentReference.get();
            if (canOpenService(origin, pending, catalog, service)) {
                showNamedMiniApp(origin, fragmentReference, pending, service, bot, app, allowWrite.get());
            }
        }, () -> {
            if (!confirmed.get()) {
                cancelPending(fragmentReference, pending);
            }
        });
    }

    private static void showNamedMiniApp(BaseFragment origin, WeakReference<BaseFragment> fragmentReference, PendingOpen pending,
                                         WegramServiceDirectory.Service service, TLRPC.User bot, TLRPC.TL_messages_botApp app,
                                         boolean allowWrite) {
        keepMiniAppOpenGuard(fragmentReference, pending);
        final Activity activity = origin.getParentActivity();
        final WebViewRequestProps props = WebViewRequestProps.of(pending.account, bot.id, bot.id, null, null,
                BotWebViewAttachedSheet.TYPE_WEB_VIEW_BOT_APP, 0, 0L, false, app.app, allowWrite, service.startParam, bot,
                0, false, false);
        final BottomSheetTabs tabs = activity instanceof LaunchActivity ? ((LaunchActivity) activity).getBottomSheetTabs() : null;
        if (tabs != null && tabs.tryReopenTab(props) != null) {
            return;
        }
        SharedPrefsHelper.setWebViewConfirmShown(pending.account, bot.id, true);
        final BotWebViewSheet sheet = new BotWebViewSheet(activity, origin.getResourceProvider());
        sheet.setDefaultFullsize(true);
        sheet.setNeedsContext(false);
        sheet.setParentActivity(activity);
        sheet.requestWebView(origin, props);
        sheet.show();
    }

    private static void keepMiniAppOpenGuard(WeakReference<BaseFragment> fragmentReference, PendingOpen pending) {
        // A sheet may leave the origin resumed during its opening animation.
        pending.timeout = () -> cancelPending(fragmentReference, pending);
        AndroidUtilities.runOnUIThread(pending.timeout, MINI_APP_OPEN_GUARD_MS);
    }

    private static void cancelPending(WeakReference<BaseFragment> fragmentReference, PendingOpen pending) {
        final BaseFragment origin = fragmentReference.get();
        if (origin != null && pendingOpens.get(origin) == pending) {
            cancel(origin);
        }
    }

    private static boolean canOpenService(BaseFragment origin, PendingOpen pending, WegramServiceDirectory.Snapshot catalog,
                                           WegramServiceDirectory.Service service) {
        if (!canContinue(origin, pending)) {
            return false;
        }
        if (!WegramServiceDirectoryStore.isCurrent(catalog, service)) {
            fail(origin, R.string.WgServiceUnavailable);
            return false;
        }
        return true;
    }

    private static void hideProgress(PendingOpen pending) {
        AndroidUtilities.cancelRunOnUIThread(pending.showProgress);
        if (pending.progress != null) {
            pending.progress.dismiss();
            pending.progress = null;
        }
    }

    @UiThread
    public static void cancel(BaseFragment fragment) {
        final PendingOpen pending = pendingOpens.remove(fragment);
        if (pending != null) {
            AndroidUtilities.cancelRunOnUIThread(pending.timeout);
            hideProgress(pending);
            if (pending.catalogRequest != null) {
                pending.catalogRequest.cancel();
            }
            if (pending.requestId != 0) {
                ConnectionsManager.getInstance(pending.account).cancelRequest(pending.requestId, true);
                pending.requestId = 0;
            }
        }
    }

    private static boolean canContinue(BaseFragment origin, PendingOpen pending) {
        if (origin == null || pendingOpens.get(origin) != pending) {
            return false;
        }
        if (!isCurrent(origin, pending)) {
            cancel(origin);
            return false;
        }
        return true;
    }

    private static boolean isCurrent(BaseFragment origin, PendingOpen pending) {
        final UserConfig config = UserConfig.getInstance(pending.account);
        return isVisible(origin) && origin.getCurrentAccount() == pending.account
                && UserConfig.selectedAccount == pending.account && config.isClientActivated()
                && config.getClientUserId() == pending.userId && config.loginTime == pending.loginTime
                && Objects.equals(pending.sessionId, config.getNotificationSessionId());
    }

    private static void fail(BaseFragment fragment, @StringRes int error) {
        cancel(fragment);
        showError(fragment, error);
    }

    private static void showError(BaseFragment origin, @StringRes int error) {
        BulletinFactory.of(origin).createErrorBulletin(
                WegramStrings.getString(origin.getContext(), error)).show();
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
        final BotTarget shortcut;
        final WegramServiceDirectory.Snapshot catalog;
        final WegramServiceDirectory.Service service;
        @StringRes final int openError;
        WegramServiceDirectoryStore.Request catalogRequest;
        int requestId;
        Runnable timeout;
        Runnable showProgress;
        AlertDialog progress;

        PendingOpen(int account, long userId, long loginTime, String sessionId, BotTarget shortcut,
                    WegramServiceDirectory.Snapshot catalog, WegramServiceDirectory.Service service) {
            this.account = account;
            this.userId = userId;
            this.loginTime = loginTime;
            this.sessionId = sessionId;
            this.shortcut = shortcut;
            this.catalog = catalog;
            this.service = service;
            this.openError = shortcut == null ? R.string.ErrorOccurred : shortcut.openError;
        }
    }
}
