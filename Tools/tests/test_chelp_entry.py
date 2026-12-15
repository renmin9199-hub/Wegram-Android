#!/usr/bin/env python3
"""Execute the real ChelpEntry.java against deterministic UI/network test doubles.

This exercises all bot targets, chat classification, callback ordering, account routing and locale selection. It is not
an Android instrumentation, Telegram-network or device-rendering test.
Usage: python tools/tests/test_chelp_entry.py --java-home /path/to/jdk
"""
import argparse
from pathlib import Path
import subprocess
import tempfile
import textwrap
import xml.etree.ElementTree as ET


STUBS = {
    "android/app/Activity.java": """
        package android.app;
        public class Activity {
            public boolean finishing, destroyed;
            public boolean isFinishing() { return finishing; }
            public boolean isDestroyed() { return destroyed; }
        }
    """,
    "android/content/res/Configuration.java": """
        package android.content.res;
        import java.util.Locale;
        public class Configuration {
            public Locale locale = Locale.ENGLISH;
            public Configuration() {}
            public Configuration(Configuration source) { locale = source.locale; }
            public void setLocale(Locale value) { locale = value; }
        }
    """,
    "android/content/res/Resources.java": """
        package android.content.res;
        public class Resources {
            public Configuration configuration = new Configuration();
            public Configuration getConfiguration() { return configuration; }
        }
    """,
    "android/content/Context.java": """
        package android.content;
        import android.content.res.*;
        public class Context {
            public Resources resources = new Resources();
            public Resources getResources() { return resources; }
            public String getString(int id) { return resources.configuration.locale.toLanguageTag() + "#" + id; }
            public Context createConfigurationContext(Configuration config) {
                Context result = new Context(); result.resources.configuration = config; return result;
            }
        }
    """,
    "android/os/Bundle.java": """
        package android.os;
        public class Bundle extends java.util.HashMap<String, Object> {
            public void putLong(String key, long value) { put(key, value); }
            public long getLong(String key) { return containsKey(key) ? (Long)get(key) : 0L; }
            public void putString(String key, String value) { put(key, value); }
            public String getString(String key) { return (String)get(key); }
        }
    """,
    "android/view/View.java": """
        package android.view;
        public class View {
            public boolean attached = true, shown = true;
            public boolean isAttachedToWindow() { return attached; }
            public boolean isShown() { return shown; }
        }
    """,
    "androidx/annotation/StringRes.java": "package androidx.annotation; public @interface StringRes {}",
    "androidx/annotation/UiThread.java": "package androidx.annotation; public @interface UiThread {}",
    "androidx/annotation/Nullable.java": "package androidx.annotation; public @interface Nullable {}",
    "org/telegram/messenger/ApplicationLoader.java": """
        package org.telegram.messenger;
        public class ApplicationLoader {
            public static android.content.Context applicationContext = new android.content.Context();
        }
    """,
    "org/telegram/messenger/AndroidUtilities.java": """
        package org.telegram.messenger;
        public class AndroidUtilities {
            public static java.util.Set<Runnable> timers = new java.util.HashSet<>();
            public static void runOnUIThread(Runnable r) { r.run(); }
            public static Runnable spinner;
            public static void runOnUIThread(Runnable r, long delay) { timers.add(r); if (delay == 250) spinner = r; }
            public static void cancelRunOnUIThread(Runnable r) { timers.remove(r); }
            public static void expire() {
                Runnable[] pending = timers.toArray(new Runnable[0]); timers.clear();
                for (Runnable r : pending) r.run();
            }
        }
    """,
    "org/telegram/messenger/LocaleController.java": """
        package org.telegram.messenger;
        public class LocaleController {
            private static final LocaleController INSTANCE = new LocaleController();
            public java.util.Locale locale = java.util.Locale.ENGLISH;
            public LocaleInfo info;
            public boolean followingSystem;
            public boolean isFollowingSystemLanguage() { return followingSystem; }
            public static LocaleController getInstance() { return INSTANCE; }
            public java.util.Locale getCurrentLocale() { return locale; }
            public java.util.Locale getSystemDefaultLocale() { return locale; }
            public LocaleInfo getCurrentLocaleInfo() { return info; }
            public static class LocaleInfo { public String shortName, baseLangCode, pluralLangCode; }
        }
    """,
    "org/telegram/messenger/UserConfig.java": """
        package org.telegram.messenger;
        public class UserConfig {
            private static final UserConfig[] INSTANCES = new UserConfig[10];
            static { for (int i = 0; i < 10; ++i) INSTANCES[i] = new UserConfig(i); }
            public static int selectedAccount;
            public long loginTime = 100, userId;
            public String sessionId = "initial-session";
            public boolean active = true;
            UserConfig(int account) { userId = account + 1000; }
            public static UserConfig getInstance(int account) { return INSTANCES[account]; }
            public boolean isClientActivated() { return active; }
            public long getClientUserId() { return userId; }
            public String getNotificationSessionId() { return sessionId; }
        }
    """,
    "org/telegram/messenger/R.java": """
        package org.telegram.messenger;
        public class R { public static class string {
            public static final int ChelpTitle = 1, ChelpDescription = 2, ChelpOpenError = 3, HuweiTitle = 4, HuweiOpenError = 5, WgCloneSupport = 6, WgCloneUnavailable = 7, WgCloneSupportInfo = 8, WgEnhanced = 9, ErrorOccurred = 10, WgServiceUnavailable = 11;
        } }
    """,
    "org/telegram/messenger/Utilities.java": """
        package org.telegram.messenger;
        public class Utilities { public static final java.util.Random random = new java.util.Random(17); }
    """,
    "org/telegram/messenger/browser/Browser.java": """
        package org.telegram.messenger.browser;
        public class Browser { public static class Progress {} }
    """,
    "org/telegram/messenger/MessagesController.java": """
        package org.telegram.messenger;
        import org.telegram.tgnet.TLRPC;
        import org.telegram.ui.ActionBar.BaseFragment;
        public class MessagesController {
            private static final MessagesController[] INSTANCES = new MessagesController[10];
            static { for (int i = 0; i < 10; ++i) INSTANCES[i] = new MessagesController(i); }
            final int account;
            MessagesController(int account) { this.account = account; }
            public TLRPC.User getInputUser(TLRPC.User user) { return user; }
            long getInputPeer(long peer) { return peer; }
            org.telegram.tgnet.ConnectionsManager getConnectionsManager() { return org.telegram.tgnet.ConnectionsManager.getInstance(account); }
            void processUpdates(TLRPC.Updates updates, boolean fromQueue) {}
            // PRODUCTION_START_REQUEST
            public boolean allowed = true;
            public int stores, miniAppOpens;
            public BaseFragment miniAppOrigin;
            public long miniAppBot;
            public String miniAppStartParam;
            public static MessagesController getInstance(int a) { return INSTANCES[a]; }
            public void putUsers(java.util.ArrayList<TLRPC.User> users, boolean fromCache) { ++stores; }
            public void putChats(java.util.ArrayList<TLRPC.Chat> chats, boolean fromCache) {}
            public boolean checkCanOpenChat(android.os.Bundle b, BaseFragment f) { return allowed; }
            public void openApp(BaseFragment origin, TLRPC.User bot, String startParam, int classGuid,
                                org.telegram.messenger.browser.Browser.Progress progress) {
                miniAppOpens++;
                miniAppOrigin = origin;
                miniAppBot = bot.id;
                miniAppStartParam = startParam;
            }
        }
    """,
    "org/telegram/messenger/MessagesStorage.java": """
        package org.telegram.messenger;
        import org.telegram.tgnet.TLRPC;
        public class MessagesStorage {
            private static final MessagesStorage INSTANCE = new MessagesStorage();
            public static MessagesStorage getInstance(int a) { return INSTANCE; }
            public void putUsersAndChats(java.util.ArrayList<TLRPC.User> u, java.util.ArrayList<TLRPC.Chat> c, boolean a, boolean b) {}
        }
    """,
    "org/telegram/messenger/SharedPrefsHelper.java": """
        package org.telegram.messenger;
        public class SharedPrefsHelper {
            public static int lastAccount = -1;
            public static void setWebViewConfirmShown(int account, long botId, boolean shown) { lastAccount = account; }
        }
    """,
    "org/telegram/messenger/ChatObject.java": """
        package org.telegram.messenger;
        import org.telegram.tgnet.TLRPC;
        public class ChatObject {
            public static boolean isChannelAndNotMegaGroup(TLRPC.Chat chat) {
                return (chat instanceof TLRPC.TL_channel || chat instanceof TLRPC.TL_channelForbidden) && !chat.megagroup;
            }
        }
    """,
    "org/telegram/tgnet/TLObject.java": "package org.telegram.tgnet; public class TLObject {}",
    "org/telegram/tgnet/TLRPC.java": """
        package org.telegram.tgnet;
        public class TLRPC {
            public static class Updates extends TLObject {}
            public static class TL_messages_startBot extends TLObject {
                public User bot; public long peer, random_id; public String start_param;
            }
            public static class TL_contacts_resolveUsername extends TLObject { public String username; }
            public static class TL_contacts_resolvedPeer extends TLObject {
                public Peer peer;
                public java.util.ArrayList<User> users = new java.util.ArrayList<>();
                public java.util.ArrayList<Chat> chats = new java.util.ArrayList<>();
            }
            public static class TL_inputBotAppShortName { public User bot_id; public String short_name; }
            public static class TL_messages_getBotApp extends TLObject { public TL_inputBotAppShortName app; }
            public static class BotApp { public long id; public String short_name; }
            public static class TL_botApp extends BotApp {}
            public static class TL_messages_botApp extends TLObject {
                public BotApp app;
                public boolean inactive, request_write_access;
            }
            public static class Peer { public long user_id; }
            public static class TL_peerUser extends Peer {}
            public static class User { public long id; public boolean bot, deleted, bot_has_main_app; }
            public static class Chat { public boolean megagroup, forum; }
            public static class TL_chat extends Chat {}
            public static class TL_channel extends Chat {}
            public static class TL_channelForbidden extends Chat {}
            public static class TL_error extends TLObject {}
        }
    """,
    "org/telegram/tgnet/ConnectionsManager.java": """
        package org.telegram.tgnet;
        public class ConnectionsManager {
            public interface Callback { void run(TLObject result, TLRPC.TL_error error); }
            private static final ConnectionsManager[] INSTANCES = new ConnectionsManager[10];
            static { for (int i = 0; i < 10; ++i) INSTANCES[i] = new ConnectionsManager(); }
            public static final int RequestFlagFailOnServerErrors = 1;
            public int sent, bound, startRequests;
            public TLRPC.TL_messages_startBot lastStart;
            public void sendRequest(TLRPC.TL_messages_startBot request, Callback callback) { lastStart = request; startRequests++; }
            public TLObject lastRequest;
            public final java.util.Map<Integer, Callback> callbacks = new java.util.HashMap<>();
            public final java.util.Set<Integer> canceled = new java.util.HashSet<>();
            public static ConnectionsManager getInstance(int account) { return INSTANCES[account]; }
            public int sendRequest(TLObject request, Callback callback, int flags) {
                lastRequest = request; callbacks.put(++sent, callback); return sent;
            }
            public void bindRequestToGuid(int id, int guid) { bound = id; }
            public void cancelRequest(int id, boolean notify) { canceled.add(id); }
            public void complete(int id, TLObject result, TLRPC.TL_error error) { callbacks.get(id).run(result, error); }
        }
    """,
    "org/telegram/ui/ActionBar/INavigationLayout.java": """
        package org.telegram.ui.ActionBar;
        public interface INavigationLayout {
            class NavigationParams {
                public final BaseFragment fragment;
                public boolean reuseStackEntry;
                public NavigationParams(BaseFragment f) { fragment = f; }
                public NavigationParams setCheckPresentFromDelegate(boolean value) { return this; }
            }
        }
    """,
    "org/telegram/ui/ActionBar/AlertDialog.java": """
        package org.telegram.ui.ActionBar;
        public class AlertDialog {
            public static final int ALERT_TYPE_SPINNER = 3;
            public static AlertDialog latest;
            public boolean visible;
            public interface OnCancel { void onCancel(Object d); }
            private OnCancel listener;
            public AlertDialog(Object context, int type, Object provider) { latest = this; }
            public void setOnCancelListener(OnCancel listener) { this.listener = listener; }
            public void show() { visible = true; }
            public void dismiss() { visible = false; }
            public void cancel() { listener.onCancel(this); }
        }
    """,
    "org/telegram/ui/ActionBar/BaseFragment.java": """
        package org.telegram.ui.ActionBar;
        import android.app.Activity;
        import android.content.Context;
        import android.view.View;
        public class BaseFragment {
            public boolean isFinished, paused, acceptsNavigation = true;
            public int account, presented;
            public BaseFragment lastPresented;
            public View view = new View();
            public Activity activity = new Activity();
            public NavigationLayout layout = new NavigationLayout();
            public BaseFragment() { layout.last = this; }
            public static class NavigationLayout {
                public BaseFragment last;
                public final java.util.List<BaseFragment> stack = new java.util.ArrayList<>();
                public java.util.List<BaseFragment> getFragmentStack() { return stack; }
                public BaseFragment getLastFragment() { return last; }
            }
            public int getCurrentAccount() { return account; }
            public void setCurrentAccount(int a) { account = a; }
            public int getClassGuid() { return 42; }
            public boolean isPaused() { return paused; }
            public NavigationLayout getParentLayout() { return layout; }
            public View getFragmentView() { return view; }
            public Activity getParentActivity() { return activity; }
            public Context getContext() { return new Context(); }
            public Object getResourceProvider() { return null; }
            public boolean presentFragment(INavigationLayout.NavigationParams nav) {
                if (!nav.reuseStackEntry || !layout.stack.contains(nav.fragment)) return false;
                if (!presentFragment(nav.fragment)) return false;
                layout.stack.remove(nav.fragment); layout.stack.add(nav.fragment); return true;
            }
            public boolean presentFragment(BaseFragment chat) {
                if (acceptsNavigation) { ++presented; lastPresented = chat; } return acceptsNavigation;
            }
        }
    """,
    "org/telegram/ui/WegramServiceDirectory.java": """
        package org.telegram.ui;
        import java.util.HashMap;
        import java.util.Map;
        final class WegramServiceDirectory {
            static final class Snapshot {
                boolean fresh = true;
                final Map<String, Service> services = new HashMap<>();
                Snapshot(Service... entries) { for (Service item : entries) services.put(item.id, item); }
                Service getService(String id) { return services.get(id); }
            }
            static final class Service {
                final String id, botUsername, startParam, miniAppShortName;
                final long botId;
                final boolean mainApp, enabled;
                Service(String id, String username, long botId, String start, boolean mainApp, String shortName, boolean enabled) {
                    this.id = id; this.botUsername = username; this.botId = botId; this.startParam = start;
                    this.mainApp = mainApp; this.miniAppShortName = shortName; this.enabled = enabled;
                }
            }
        }
    """,
    "org/telegram/ui/WegramServiceDirectoryStore.java": """
        package org.telegram.ui;
        import org.telegram.ui.WegramServiceDirectory.Snapshot;
        import org.telegram.ui.WegramServiceDirectory.Service;
        final class WegramServiceDirectoryStore {
            interface Callback { void onResult(Snapshot catalog); }
            static final class Request {
                boolean canceled;
                final Callback callback;
                Request(Callback callback) { this.callback = callback; }
                void cancel() { canceled = true; }
                void deliver() { callback.onResult(current); }
            }
            static final Snapshot DEFAULT = new Snapshot(
                    new Service("console", "chelp", 501, null, false, null, true),
                    new Service("guard", "huwei", 501, null, false, null, true),
                    new Service("support", "sixinbot", 501, null, false, null, true));
            static Snapshot current = DEFAULT;
            static boolean deferred;
            static Request lastRequest;
            static int loads;
            static Request load(Callback callback) {
                Request request = lastRequest = new Request(callback);
                loads++;
                if (!deferred) request.deliver();
                return request;
            }
            static boolean isCurrent(Snapshot catalog, Service service) {
                return catalog != null && catalog == current && catalog.fresh
                        && service != null && service.enabled && catalog.getService(service.id) == service;
            }
        }
    """,
    "org/telegram/ui/ActionBar/BottomSheetTabs.java": """
        package org.telegram.ui.ActionBar;
        import org.telegram.ui.bots.WebViewRequestProps;
        public class BottomSheetTabs { public Object tryReopenTab(WebViewRequestProps props) { return null; } }
    """,
    "org/telegram/ui/LaunchActivity.java": """
        package org.telegram.ui;
        public class LaunchActivity extends android.app.Activity {
            public org.telegram.ui.ActionBar.BottomSheetTabs getBottomSheetTabs() { return null; }
        }
    """,
    "org/telegram/ui/Components/AlertsCreator.java": """
        package org.telegram.ui.Components;
        import java.util.concurrent.atomic.AtomicBoolean;
        import org.telegram.tgnet.TLRPC;
        import org.telegram.ui.ActionBar.BaseFragment;
        public class AlertsCreator {
            public static Runnable confirm, dismiss;
            public static void createBotLaunchAlert(BaseFragment origin, AtomicBoolean allowWrite,
                                                     TLRPC.User bot, Runnable run, Runnable canceled) {
                allowWrite.set(true);
                confirm = run;
                dismiss = canceled;
            }
        }
    """,
    "org/telegram/ui/WebAppDisclaimerAlert.java": """
        package org.telegram.ui;
        public class WebAppDisclaimerAlert {
            public static Runnable confirm, dismiss;
            static void showForFragment(org.telegram.ui.ActionBar.BaseFragment fragment,
                                        java.util.function.Consumer<Boolean> run, Runnable canceled) {
                confirm = () -> run.accept(true);
                dismiss = canceled;
            }
        }
    """,
    "org/telegram/ui/bots/BotWebViewAttachedSheet.java": """
        package org.telegram.ui.bots;
        public class BotWebViewAttachedSheet { public static final int TYPE_WEB_VIEW_BOT_APP = 3; }
    """,
    "org/telegram/ui/bots/WebViewRequestProps.java": """
        package org.telegram.ui.bots;
        import org.telegram.tgnet.TLRPC;
        public class WebViewRequestProps {
            public int account, type;
            public long botId;
            public boolean allowWrite;
            public String startParam;
            public TLRPC.BotApp app;
            public static WebViewRequestProps of(int account, long peer, long botId, String text, String url,
                    int type, int reply, long topic, boolean silent, TLRPC.BotApp app, boolean allowWrite,
                    String startParam, TLRPC.User bot, int flags, boolean compact, boolean fullscreen) {
                WebViewRequestProps p = new WebViewRequestProps();
                p.account = account; p.type = type; p.botId = botId; p.allowWrite = allowWrite;
                p.app = app; p.startParam = startParam;
                return p;
            }
        }
    """,
    "org/telegram/ui/bots/BotWebViewSheet.java": """
        package org.telegram.ui.bots;
        import android.app.Activity;
        import org.telegram.ui.ActionBar.BaseFragment;
        public class BotWebViewSheet {
            public static int shown;
            public static BaseFragment origin;
            public static WebViewRequestProps props;
            public BotWebViewSheet(Activity activity, Object resourcesProvider) {}
            public void setDefaultFullsize(boolean value) {}
            public void setNeedsContext(boolean value) {}
            public void setParentActivity(Activity activity) {}
            public void requestWebView(BaseFragment page, WebViewRequestProps requested) { origin = page; props = requested; }
            public void show() { shown++; }
        }
    """,
    "org/telegram/ui/ViewPagerActivity.java": """
        package org.telegram.ui;
        import org.telegram.ui.ActionBar.BaseFragment;
        public class ViewPagerActivity extends BaseFragment {
            public BaseFragment visible;
            public BaseFragment getCurrentVisibleFragment() { return visible; }
        }
    """,
    "org/telegram/ui/ChatActivity.java": """
        package org.telegram.ui;
        import org.telegram.ui.ActionBar.BaseFragment;
        public class ChatActivity extends BaseFragment {
            public android.os.Bundle args;
            int mode, starts, overlays;
            boolean thread, userBlocked, sentBotStart;
            String botUser, sentValue;
            java.util.List<Object> messages = new java.util.ArrayList<>();
            public long getDialogId() { return args.getLong("user_id"); }
            public int getChatMode() { return mode; }
            public boolean isThreadChat() { return thread; }
            android.os.Bundle getArguments() { return args; }
            org.telegram.messenger.UserConfig getUserConfig() { return org.telegram.messenger.UserConfig.getInstance(account); }
            void updateBottomOverlay() { overlays++; }
            void setBotUser(String value) {
                starts++; sentValue = value;
                org.telegram.tgnet.TLRPC.User bot = new org.telegram.tgnet.TLRPC.User();
                bot.id = getDialogId(); bot.bot = true;
                org.telegram.messenger.MessagesController.getInstance(account).sendBotStart(bot, value);
            }
            void nativeStartTap() {
                if (botUser != null && hasSettingsBotStart() && validSettingsBotStart()) setBotUser(takeBotStartValue());
            }
            // PRODUCTION_BOT_METHODS
            public ChatActivity(android.os.Bundle arguments) { args = arguments; botUser = args.getString("botUser"); }
        }
    """,
    "org/telegram/ui/Components/BulletinFactory.java": """
        package org.telegram.ui.Components;
        import org.telegram.ui.ActionBar.BaseFragment;
        public class BulletinFactory {
            public static int errors;
            public static String lastError;
            public static BulletinFactory of(BaseFragment f) { return new BulletinFactory(); }
            public BulletinFactory createErrorBulletin(String text) { lastError = text; return this; }
            public void show() { ++errors; }
        }
    """,
}

HARNESS = r"""
package org.telegram.ui;
import org.telegram.ui.ActionBar.BaseFragment;
import org.telegram.ui.Components.BulletinFactory;
import org.telegram.messenger.*;
import org.telegram.tgnet.*;
import org.telegram.ui.WegramServiceDirectory.Service;
import org.telegram.ui.WegramServiceDirectory.Snapshot;
import org.telegram.ui.Components.AlertsCreator;
import org.telegram.ui.bots.BotWebViewSheet;
import java.util.Locale;

public class ChelpEntryHarness {
    static int assertions;
    static void require(boolean ok, String message) {
        ++assertions;
        if (!ok) throw new AssertionError(message);
    }
    static BaseFragment page(int account) {
        UserConfig.selectedAccount = account;
        BaseFragment page = new BaseFragment(); page.account = account; return page;
    }
    static TLRPC.TL_contacts_resolvedPeer bot() {
        return bot(501);
    }
    static TLRPC.TL_contacts_resolvedPeer bot(long id) {
        TLRPC.TL_contacts_resolvedPeer result = new TLRPC.TL_contacts_resolvedPeer();
        result.peer = new TLRPC.TL_peerUser(); result.peer.user_id = id;
        TLRPC.User user = new TLRPC.User(); user.id = id; user.bot = true;
        result.users.add(user); return result;
    }
    static void complete(BaseFragment p) {
        ConnectionsManager c = ConnectionsManager.getInstance(p.account);
        c.complete(c.sent, bot(), null);
    }
    static void verifiedServices() {
        int a = 0, b = 9;
        ConnectionsManager firstNetwork = ConnectionsManager.getInstance(a);
        ConnectionsManager secondNetwork = ConnectionsManager.getInstance(b);
        MessagesController first = MessagesController.getInstance(a);
        MessagesController second = MessagesController.getInstance(b);
        BaseFragment firstPage = page(a);
        int before = firstNetwork.sent, stored = first.stores, errors = BulletinFactory.errors;
        Service chat = new Service("chat", "catalog_bot", 501, null, false, null, true);
        Service wrongId = new Service("wrong_id", "catalog_bot", 502, null, false, null, true);
        Service app = new Service("panel", "catalog_bot", 501, "panel", true, null, true);
        Service disabled = new Service("disabled", "catalog_bot", 501, null, false, null, false);
        Snapshot catalog = new Snapshot(chat, app, wrongId, disabled);
        WegramServiceDirectoryStore.current = catalog;
        ChelpEntry.openService(firstPage, catalog, disabled);
        ChelpEntry.openService(firstPage, new Snapshot(chat), chat);
        ChelpEntry.openService(firstPage, catalog, new Service("chat", "catalog_bot", 501, null, false, null, true));
        catalog.fresh = false;
        ChelpEntry.openService(firstPage, catalog, chat);
        catalog.fresh = true;
        require(firstNetwork.sent == before && BulletinFactory.errors == errors + 4, "disabled, missing, foreign and expired entries never resolve");

        ChelpEntry.openService(firstPage, catalog, wrongId);
        ChelpEntry.openService(firstPage, catalog, wrongId);
        require(firstNetwork.sent == before + 1, "same verified service resolves once");
        complete(firstPage);
        require(firstPage.presented == 0 && first.stores == stored && BulletinFactory.errors == errors + 5,
                "username resolving to a different bot never opens or writes peer data");

        ChelpEntry.openService(firstPage, catalog, chat);
        WegramServiceDirectoryStore.current = new Snapshot();
        complete(firstPage);
        require(firstPage.presented == 0 && first.stores == stored,
                "new catalog revision invalidates an obsolete bot result before storage and navigation");
        WegramServiceDirectoryStore.current = catalog;
        ChelpEntry.openService(firstPage, catalog, chat);
        complete(firstPage);
        require(firstPage.presented == 1 && firstPage.lastPresented.account == a
                && ((ChatActivity) firstPage.lastPresented).getDialogId() == 501, "verified ID opens the matching native chat");
        ChelpEntry.cancel(firstPage);

        ChelpEntry.openService(firstPage, catalog, app);
        int old = firstNetwork.sent;
        TLRPC.TL_contacts_resolvedPeer mainApp = bot();
        mainApp.users.get(0).bot_has_main_app = true;
        BaseFragment secondPage = page(b);
        ChelpEntry.openService(secondPage, catalog, app);
        firstNetwork.complete(old, mainApp, null);
        require(first.miniAppOpens == 0, "stale account cannot open a Mini App");

        secondNetwork.complete(secondNetwork.sent, mainApp, null);
        require(second.miniAppOpens == 1 && second.miniAppOrigin == secondPage && second.miniAppBot == 501
                && "panel".equals(second.miniAppStartParam), "verified Mini App opens through the second account controller");
        before = secondNetwork.sent;
        ChelpEntry.openService(secondPage, catalog, app);
        require(secondNetwork.sent == before && second.miniAppOpens == 1, "Mini App transition suppresses duplicate tap");
        AndroidUtilities.expire();
        ChelpEntry.openService(secondPage, catalog, app);
        complete(secondPage);
        require(secondNetwork.sent == before + 1 && second.miniAppOpens == 1 && secondPage.presented == 0,
                "retry permitted but a bot without a Main Mini App never falls back to chat");

        ChelpEntry.openService(secondPage, catalog, app);
        old = secondNetwork.sent;
        AndroidUtilities.expire();
        secondNetwork.complete(old, mainApp, null);
        require(secondNetwork.canceled.contains(old) && second.miniAppOpens == 1 && AndroidUtilities.timers.isEmpty(),
                "verified destination times out and discards a late response");
        WegramServiceDirectoryStore.current = WegramServiceDirectoryStore.DEFAULT;
    }
    static TLRPC.TL_messages_botApp namedApp(String shortName, boolean inactive, boolean writeAccess) {
        TLRPC.TL_messages_botApp result = new TLRPC.TL_messages_botApp();
        result.app = new TLRPC.TL_botApp();
        result.app.id = 123;
        result.app.short_name = shortName;
        result.inactive = inactive;
        result.request_write_access = writeAccess;
        return result;
    }
    static void namedMiniApp() {
        Service app = new Service("panel", "catalog_bot", 501, "payload", false, "panel", true);
        Snapshot catalog = new Snapshot(app);
        WegramServiceDirectoryStore.current = catalog;
        BaseFragment first = page(0);
        BaseFragment second = page(9);
        ConnectionsManager a = ConnectionsManager.getInstance(0), b = ConnectionsManager.getInstance(9);
        UserConfig.selectedAccount = 0;
        ChelpEntry.openService(first, catalog, app);
        complete(first);
        TLRPC.TL_messages_getBotApp query = (TLRPC.TL_messages_getBotApp)a.lastRequest;
        require(query.app.bot_id.id == 501 && "panel".equals(query.app.short_name) && a.bound == a.sent,
                "named Mini App is requested by verified Bot ID and bound to the originating fragment");
        UserConfig.selectedAccount = 9;
        ChelpEntry.openService(second, catalog, app);
        complete(second);
        a.complete(a.sent, namedApp("panel", true, true), null);
        require(WebAppDisclaimerAlert.confirm == null, "named response cannot prompt an inactive account");
        b.complete(b.sent, namedApp("substitute", false, false), null);
        require(BotWebViewSheet.shown == 0, "mismatched Mini App short name is rejected");

        ChelpEntry.openService(second, catalog, app);
        complete(second);
        b.complete(b.sent, namedApp("panel", true, true), null);
        require(WebAppDisclaimerAlert.confirm != null && AlertsCreator.confirm == null && BotWebViewSheet.shown == 0,
                "native disclaimer waits for user acceptance");
        WebAppDisclaimerAlert.confirm.run();
        require(AlertsCreator.confirm != null && BotWebViewSheet.shown == 0, "native write permission awaits confirmation");
        AlertsCreator.dismiss.run();
        int previous = b.sent;
        ChelpEntry.openService(second, catalog, app);
        require(b.sent == previous + 1, "declining permission releases the click guard");
        complete(second);
        b.complete(b.sent, namedApp("panel", false, true), null);
        catalog.fresh = false;
        AlertsCreator.confirm.run();
        require(BotWebViewSheet.shown == 0, "expired catalog is rechecked after permission confirmation");
        catalog.fresh = true;

        ChelpEntry.openService(second, catalog, app);
        complete(second);
        b.complete(b.sent, namedApp("panel", false, true), null);
        AlertsCreator.confirm.run();
        AlertsCreator.dismiss.run();
        require(BotWebViewSheet.shown == 1 && BotWebViewSheet.origin == second
                && BotWebViewSheet.props.account == 9 && BotWebViewSheet.props.botId == 501
                && BotWebViewSheet.props.allowWrite && "payload".equals(BotWebViewSheet.props.startParam)
                && SharedPrefsHelper.lastAccount == 9, "native named Mini App uses verified account and optional write permission");
        AndroidUtilities.expire();
        ChelpEntry.openService(second, catalog, app);
        complete(second);
        int late = b.sent;
        AndroidUtilities.expire();
        b.complete(late, namedApp("panel", false, false), null);
        require(b.canceled.contains(late) && BotWebViewSheet.shown == 1 && AndroidUtilities.timers.isEmpty(),
                "named Mini App request shares the timeout and ignores late completion");
        WegramServiceDirectoryStore.current = WegramServiceDirectoryStore.DEFAULT;
    }
    static void verifiedShortcuts() {
        BaseFragment origin = page(0);
        ConnectionsManager connection = ConnectionsManager.getInstance(0);
        int sent = connection.sent, loads = WegramServiceDirectoryStore.loads;
        WegramServiceDirectoryStore.deferred = true;
        Service console = new Service("console", "new_console_bot", 633, "console", false, null, true);
        WegramServiceDirectoryStore.current = new Snapshot(console);
        ChelpEntry.open(origin, ChelpEntry.BotTarget.CHELP);
        ChelpEntry.open(origin, ChelpEntry.BotTarget.CHELP);
        require(WegramServiceDirectoryStore.loads == loads + 1 && connection.sent == sent, "shortcut coalesces directory requests");
        WegramServiceDirectoryStore.Request old = WegramServiceDirectoryStore.lastRequest;
        AndroidUtilities.expire();
        old.deliver();
        require(old.canceled && connection.sent == sent && origin.presented == 0, "expired shortcut cancels catalog request and ignores late callback");

        ChelpEntry.open(origin, ChelpEntry.BotTarget.CHELP);
        old = WegramServiceDirectoryStore.lastRequest;
        UserConfig.selectedAccount = 9;
        old.deliver();
        require(old.canceled && connection.sent == sent, "catalog callback cannot resolve after account switch");
        UserConfig.selectedAccount = 0;

        ChelpEntry.open(origin, ChelpEntry.BotTarget.HUWEI);
        WegramServiceDirectoryStore.lastRequest.deliver();
        require(connection.sent == sent && BulletinFactory.lastError.endsWith("#11"), "missing guard service refuses hardcoded fallback");
        ChelpEntry.open(origin, ChelpEntry.BotTarget.CHELP);
        WegramServiceDirectoryStore.lastRequest.deliver();
        require("new_console_bot".equals(((TLRPC.TL_contacts_resolveUsername)connection.lastRequest).username), "shortcut uses signed username");
        connection.complete(connection.sent, bot(633), null);
        ChatActivity chat = (ChatActivity) origin.lastPresented;
        require(chat.getDialogId() == 633 && "console".equals(chat.args.getString("botUser")), "shortcut uses signed Bot ID and start parameter");
        ChelpEntry.cancel(origin);
        WegramServiceDirectoryStore.deferred = false;
        WegramServiceDirectoryStore.current = WegramServiceDirectoryStore.DEFAULT;
    }
    static void locale(String pack, String base, Locale current, String expected) {
        locale(pack, base, current, expected, false);
    }
    static void locale(String pack, String base, Locale current, String expected, boolean followingSystem) {
        LocaleController lc = LocaleController.getInstance();
        lc.locale = current;
        lc.followingSystem = followingSystem;
        lc.info = new LocaleController.LocaleInfo(); lc.info.shortName = pack; lc.info.baseLangCode = base;
        android.content.Context original = new android.content.Context();
        original.resources.configuration.locale = Locale.TRADITIONAL_CHINESE;
        final int account = UserConfig.selectedAccount;
        final ConnectionsManager network = ConnectionsManager.getInstance(account);
        final int before = network.sent;
        final int starts = network.startRequests;
        require(ChelpEntry.getTitle(original).equals(expected + "#1"), "Chelp locale " + pack);
        require(ChelpEntry.getTitle(original, ChelpEntry.BotTarget.HUWEI).equals(expected + "#4"), "Huwei locale " + pack);
        require(ChelpEntry.getTitle(original, ChelpEntry.BotTarget.CLONE_SUPPORT).equals(expected + "#6"), "Clone locale " + pack);
        require(org.telegram.utils.localization.WegramStrings.getString(original, R.string.WgCloneSupportInfo).equals(expected + "#8"), "Clone subtitle locale " + pack);
        require(org.telegram.utils.localization.WegramStrings.getString(original, R.string.WgEnhanced).equals(expected + "#9"), "WE Settings locale " + pack);
        require(original.resources.configuration.locale.equals(Locale.TRADITIONAL_CHINESE), "override leaves source context locale unchanged");
        require(UserConfig.selectedAccount == account && network.sent == before && network.startRequests == starts, "display language does not touch account or network");
    }
    public static void main(String[] args) {
        for (int account = 0; account < 10; ++account) {
            BaseFragment p = page(account); ConnectionsManager c = ConnectionsManager.getInstance(account);
            int before = c.sent; ChelpEntry.open(p); ChelpEntry.open(p); ChelpEntry.open(p);
            require(c.sent == before + 1, "coalesces repeated clicks " + account);
            require(c.bound == c.sent, "request bound to page lifetime");
            require(((TLRPC.TL_contacts_resolveUsername)c.lastRequest).username.equals("chelp"), "resolve only chelp");
            complete(p);
            require(p.presented == 1 && p.lastPresented.getCurrentAccount() == account, "routes account " + account);
            ChatActivity chat = (ChatActivity)p.lastPresented;
            require(chat.args.size() == 1 && chat.args.getLong("user_id") == 501, "native Start: no start or send argument");
            ChelpEntry.open(p);
            require(c.sent == before + 1, "guard remains until navigation pauses origin");
            ChelpEntry.cancel(p);
        }
        BaseFragment p = page(9); ConnectionsManager c = ConnectionsManager.getInstance(9);
        ChelpEntry.open(p); int old = c.sent; ChelpEntry.cancel(p); ChelpEntry.open(p);
        c.complete(old, bot(), null);
        require(p.presented == 0, "stale callback cannot consume replacement request");
        complete(p); require(p.presented == 1, "new request survives stale callback"); ChelpEntry.cancel(p);

        p = page(9); ChelpEntry.open(p); old = c.sent;
        int stores = MessagesController.getInstance(9).stores;
        UserConfig.selectedAccount = 0; c.complete(old, bot(), null);
        require(p.presented == 0 && MessagesController.getInstance(9).stores == stores, "account switch rejects callback and storage");
        p = page(9); ChelpEntry.open(p); old = c.sent;
        ChelpEntry.cancel(p); UserConfig.selectedAccount = 0; UserConfig.selectedAccount = 9;
        c.complete(old, bot(), null); require(p.presented == 0 && c.canceled.contains(old), "leave and return rejects old request");
        p = page(9); ChelpEntry.open(p); UserConfig.getInstance(9).active = false;
        complete(p); require(p.presented == 0, "logout rejects callback"); UserConfig.getInstance(9).active = true;
        p = page(9); ChelpEntry.open(p); UserConfig.getInstance(9).userId++;
        complete(p); require(p.presented == 0, "slot reused by different user rejects callback");
        p = page(9); ChelpEntry.open(p); UserConfig.getInstance(9).loginTime++;
        complete(p); require(p.presented == 0, "same-user relogin rejects callback");
        p = page(9); ChelpEntry.open(p); UserConfig.getInstance(9).sessionId = "new-session-same-user-same-second";
        complete(p); require(p.presented == 0, "same-user same-second relogin rejects callback using session identity");
        p = page(9); ChelpEntry.open(p); old = c.sent;
        UserConfig.getInstance(9).sessionId = "another-session-same-user-same-second";
        ChelpEntry.open(p);
        require(c.sent == old + 1 && c.canceled.contains(old), "new session replaces pending click guard");
        c.complete(old, bot(), null); require(p.presented == 0, "previous-session result cannot consume new pending request");
        complete(p); require(p.presented == 1, "new session opens its own native chat"); ChelpEntry.cancel(p);

        p = page(9); ChelpEntry.open(p); p.paused = true; complete(p);
        require(p.presented == 0, "paused page rejects callback");
        p = page(9); ChelpEntry.open(p); p.isFinished = true; complete(p);
        require(p.presented == 0, "destroyed page rejects callback");
        p = page(9); ChelpEntry.open(p); p.view.attached = false; complete(p);
        require(p.presented == 0, "detached page rejects callback");
        p = page(9); ChelpEntry.open(p); p.activity.destroyed = true; complete(p);
        require(p.presented == 0, "destroyed activity rejects callback");
        p = page(9); ChelpEntry.open(p); p.layout.last = new BaseFragment(); complete(p);
        require(p.presented == 0, "covered navigation page rejects callback before onPause");
        p = page(9); ViewPagerActivity tabs = new ViewPagerActivity(); p.layout.last = tabs; tabs.visible = p;
        ChelpEntry.open(p); tabs.visible = new BaseFragment(); complete(p);
        require(p.presented == 0, "tab switch rejects callback before onPause");

        p = page(9); ChelpEntry.open(p); old = c.sent;
        require(AndroidUtilities.timers.remove(AndroidUtilities.spinner), "progress is delayed by 250 ms");
        AndroidUtilities.spinner.run();
        org.telegram.ui.ActionBar.AlertDialog spinner = org.telegram.ui.ActionBar.AlertDialog.latest;
        require(spinner.visible, "delayed progress shown");
        spinner.cancel();
        c.complete(old, bot(), null);
        require(!spinner.visible && c.canceled.contains(old) && p.presented == 0, "cancel dismisses progress and ignores late reply");
        p = page(9); ChelpEntry.open(p); old = c.sent; int errors = BulletinFactory.errors;
        AndroidUtilities.expire(); require(c.canceled.contains(old) && BulletinFactory.errors == errors + 1, "offline timeout cancels and reports");
        ChelpEntry.open(p); c.complete(old, bot(), null);
        require(p.presented == 0, "late timeout response ignored"); complete(p);
        require(p.presented == 1, "retry after timeout works"); ChelpEntry.cancel(p);
        p = page(9); ChelpEntry.open(p); errors = BulletinFactory.errors;
        c.complete(c.sent, null, new TLRPC.TL_error());
        require(p.presented == 0 && BulletinFactory.errors == errors + 1, "resolve failure reports locally");
        ChelpEntry.open(p); complete(p); require(p.presented == 1, "retry after resolve failure works"); ChelpEntry.cancel(p);
        p = page(9); ChelpEntry.open(p); old = c.sent; errors = BulletinFactory.errors; ChelpEntry.cancel(p);
        c.complete(old, null, new TLRPC.TL_error()); AndroidUtilities.expire();
        require(p.presented == 0 && BulletinFactory.errors == errors, "no stale error after leaving");
        p = page(9); ChelpEntry.open(p); TLRPC.TL_contacts_resolvedPeer nonBot = bot(); nonBot.users.get(0).bot = false;
        c.complete(c.sent, nonBot, null); require(p.presented == 0, "rejects non-bot username target");
        p = page(9); ChelpEntry.open(p); TLRPC.TL_contacts_resolvedPeer deleted = bot(); deleted.users.get(0).deleted = true;
        c.complete(c.sent, deleted, null); require(p.presented == 0, "rejects deleted bot");
        p = page(9); p.acceptsNavigation = false; errors = BulletinFactory.errors;
        ChelpEntry.open(p); complete(p); old = c.sent;
        require(BulletinFactory.errors == errors + 1 && BulletinFactory.lastError.endsWith("#3"), "Chelp navigation rejection explains failure");
        p.acceptsNavigation = true; ChelpEntry.open(p); require(c.sent == old + 1, "rejected navigation releases click guard");
        complete(p); require(p.presented == 1, "retry after navigation rejection opens chat"); ChelpEntry.cancel(p);
        require(AndroidUtilities.timers.isEmpty(), "all terminal paths clear timeout");

        // The new management target shares the same resolver, but has its own username and errors.
        for (int account = 0; account < 10; ++account) {
            BaseFragment managementPage = page(account);
            ConnectionsManager manager = ConnectionsManager.getInstance(account);
            int before = manager.sent;
            ChelpEntry.open(managementPage, ChelpEntry.BotTarget.HUWEI);
            ChelpEntry.open(managementPage, ChelpEntry.BotTarget.HUWEI);
            require(manager.sent == before + 1, "Huwei repeated clicks coalesced " + account);
            require(((TLRPC.TL_contacts_resolveUsername)manager.lastRequest).username.equals("huwei"), "Huwei resolves its own username");
            complete(managementPage);
            require(managementPage.presented == 1 && managementPage.lastPresented.getCurrentAccount() == account, "Huwei uses page account " + account);
            ChatActivity chat = (ChatActivity)managementPage.lastPresented;
            require(chat.args.size() == 1 && chat.args.getLong("user_id") == 501, "Huwei keeps native Start with no message or admin payload");
            ChelpEntry.cancel(managementPage);
        }
        require(ChelpEntry.getManagementBot(new TLRPC.TL_chat()) == ChelpEntry.BotTarget.HUWEI, "basic group uses Huwei");
        TLRPC.TL_channel channel = new TLRPC.TL_channel();
        require(ChelpEntry.getManagementBot(channel) == ChelpEntry.BotTarget.CHELP, "broadcast channel uses Chelp");
        channel.megagroup = true;
        require(ChelpEntry.getManagementBot(channel) == ChelpEntry.BotTarget.HUWEI, "supergroup uses Huwei");
        // Linked discussion groups use the same megagroup type, regardless of their linked channel.
        TLRPC.TL_channel discussion = new TLRPC.TL_channel(); discussion.megagroup = true;
        require(ChelpEntry.getManagementBot(discussion) == ChelpEntry.BotTarget.HUWEI, "discussion group uses Huwei");
        discussion.forum = true;
        require(ChelpEntry.getManagementBot(discussion) == ChelpEntry.BotTarget.HUWEI, "forum group uses Huwei");
        require(ChelpEntry.getManagementBot(null) == null, "no chat has no management target");
        p = page(9); old = c.sent; ChelpEntry.open(p, null);
        require(c.sent == old, "null target never resolves");

        for (ChelpEntry.BotTarget from : ChelpEntry.BotTarget.values()) {
            ChelpEntry.BotTarget to = from == ChelpEntry.BotTarget.CHELP ? ChelpEntry.BotTarget.HUWEI : ChelpEntry.BotTarget.CHELP;
            p = page(9); ChelpEntry.open(p, from); old = c.sent; ChelpEntry.open(p, to);
            require(c.sent == old + 1 && c.canceled.contains(old), "changing target cancels old request " + from);
            c.complete(old, bot(), null); require(p.presented == 0, "previous target cannot open late " + from);
            complete(p); require(p.presented == 1, "replacement target still opens " + to); ChelpEntry.cancel(p);
        }
        p = page(9); ChelpEntry.open(p, ChelpEntry.BotTarget.HUWEI); errors = BulletinFactory.errors;
        c.complete(c.sent, null, new TLRPC.TL_error());
        require(BulletinFactory.errors == errors + 1 && BulletinFactory.lastError.endsWith("#5"), "Huwei resolve error uses Huwei message");
        ChelpEntry.open(p, ChelpEntry.BotTarget.HUWEI); complete(p);
        require(p.presented == 1, "Huwei retry works"); ChelpEntry.cancel(p);
        p = page(9); ChelpEntry.open(p, ChelpEntry.BotTarget.HUWEI); old = c.sent; errors = BulletinFactory.errors;
        AndroidUtilities.expire();
        require(c.canceled.contains(old) && BulletinFactory.errors == errors + 1 && BulletinFactory.lastError.endsWith("#5"), "Huwei timeout is canceled and names Huwei");
        c.complete(old, bot(), null); require(p.presented == 0, "Huwei late timeout result ignored");
        p = page(9); ChelpEntry.open(p, ChelpEntry.BotTarget.HUWEI); p.paused = true; complete(p);
        require(p.presented == 0, "Huwei rejects paused page");
        p = page(9); ChelpEntry.open(p, ChelpEntry.BotTarget.HUWEI); UserConfig.selectedAccount = 0; complete(p);
        require(p.presented == 0, "Huwei rejects account switch");
        p = page(9); ChelpEntry.open(p, ChelpEntry.BotTarget.HUWEI); UserConfig.getInstance(9).active = false; complete(p);
        require(p.presented == 0, "Huwei rejects logout"); UserConfig.getInstance(9).active = true;
        p = page(9); ChelpEntry.open(p, ChelpEntry.BotTarget.HUWEI); UserConfig.getInstance(9).sessionId = "huwei-relogin"; complete(p);
        require(p.presented == 0, "Huwei rejects same-user relogin");
        p = page(9); ChelpEntry.open(p, ChelpEntry.BotTarget.HUWEI); old = c.sent; ChelpEntry.cancel(p);
        UserConfig.selectedAccount = 0; UserConfig.selectedAccount = 9; c.complete(old, bot(), null);
        require(p.presented == 0 && c.canceled.contains(old), "Huwei A-B-A navigation cannot reopen an old result");
        p = page(9); p.acceptsNavigation = false; errors = BulletinFactory.errors;
        ChelpEntry.open(p, ChelpEntry.BotTarget.HUWEI); complete(p); old = c.sent;
        require(BulletinFactory.errors == errors + 1 && BulletinFactory.lastError.endsWith("#5"), "Huwei navigation rejection names Huwei");
        p.acceptsNavigation = true; ChelpEntry.open(p, ChelpEntry.BotTarget.HUWEI); complete(p);
        require(c.sent == old + 1 && p.presented == 1, "Huwei retry after navigation rejection works"); ChelpEntry.cancel(p);
        p = page(9); MessagesController.getInstance(9).allowed = false; errors = BulletinFactory.errors;
        ChelpEntry.open(p, ChelpEntry.BotTarget.HUWEI); complete(p);
        require(p.presented == 0 && BulletinFactory.errors == errors, "access denial does not duplicate the native alert");
        MessagesController.getInstance(9).allowed = true; ChelpEntry.open(p, ChelpEntry.BotTarget.HUWEI); complete(p);
        require(p.presented == 1, "native access rejection releases click guard"); ChelpEntry.cancel(p);
        p = new BaseFragment() {
            @Override public boolean presentFragment(BaseFragment chat) { paused = true; return false; }
        };
        p.account = 9; errors = BulletinFactory.errors; ChelpEntry.open(p, ChelpEntry.BotTarget.HUWEI); complete(p);
        require(p.presented == 0 && BulletinFactory.errors == errors, "no navigation failure bulletin after page leaves");
        require(AndroidUtilities.timers.isEmpty(), "all bot targets leave no outstanding timeout");

        ChelpEntry.BotTarget clone = ChelpEntry.BotTarget.CLONE_SUPPORT;
        for (int a = 0; a < 10; a++) {
            BaseFragment settings = page(a);
            ConnectionsManager network = ConnectionsManager.getInstance(a);
            int before = network.sent, beforeStart = network.startRequests;
            ChelpEntry.open(settings, clone); ChelpEntry.open(settings, clone);
            require(network.sent == before + 1, "clone rapid tap resolves once " + a);
            require("sixinbot".equals(((TLRPC.TL_contacts_resolveUsername)network.lastRequest).username), "bare bot name");
            complete(settings);
            ChatActivity opened = (ChatActivity)settings.lastPresented;
            require(opened.account == a && opened.getDialogId() == 501 && "clone".equals(opened.args.getString("botUser")), "new native chat parameter");
            require(opened.args.getLong("wegramBotOwner") == UserConfig.getInstance(a).userId && UserConfig.getInstance(a).sessionId.equals(opened.args.getString("wegramBotSession")), "new chat bound to login");
            require(opened.starts == 0, "first use waits for native Start");
            opened.nativeStartTap(); opened.nativeStartTap();
            require(opened.starts == 1 && "clone".equals(opened.sentValue) && !opened.args.containsKey("botUser"), "native Start consumes clone once");
            require(network.startRequests == beforeStart + 1 && network.lastStart.bot.id == 501 && network.lastStart.peer == 501 &&
                "clone".equals(network.lastStart.start_param) && network.lastStart.random_id != 0, "native TL_messages_startBot uses bound account, peer and clone");
            require(!opened.args.containsKey("wegramBotSession") && !opened.args.containsKey("wegramBotOwner"), "recreation cannot replay consumed launch");
            ChelpEntry.cancel(settings);

            ChatActivity foreign = new ChatActivity(opened.args); foreign.account = (a + 1) % 10;
            settings.layout.stack.add(foreign);
            ChelpEntry.open(settings, clone); complete(settings);
            require(settings.lastPresented != foreign && settings.lastPresented != opened && settings.lastPresented.account == a, "same bot on different account never reused");
            ChelpEntry.cancel(settings);
            opened.messages.add(new Object()); settings.layout.stack.add(0, opened);
            ChelpEntry.open(settings, clone); complete(settings); ChelpEntry.open(settings, clone);
            require(settings.lastPresented == opened && java.util.Collections.frequency(settings.layout.stack, opened) == 1, "reuses account and bot once");
            require(opened.starts == 2 && "clone".equals(opened.sentValue), "existing chat dispatches once");
            ChelpEntry.cancel(settings); ChelpEntry.open(settings, clone); complete(settings);
            require(opened.starts == 3, "return and tap explicitly starts again"); ChelpEntry.cancel(settings);
            opened.userBlocked = true; ChelpEntry.open(settings, clone); complete(settings);
            require(opened.starts == 3 && "clone".equals(opened.botUser) && opened.overlays > 0, "blocked chat keeps native unblock flow pending");
            ChelpEntry.cancel(settings);
            String session = UserConfig.getInstance(a).sessionId; UserConfig.getInstance(a).sessionId += "-changed";
            opened.nativeStartTap(); require(opened.starts == 3, "old start button invalid after relogin");
            UserConfig.getInstance(a).sessionId = session;
            settings = page(a); ChelpEntry.open(settings, clone); UserConfig.getInstance(a).userId++; complete(settings);
            require(settings.presented == 0, "clone resolve rejected on slot reuse"); UserConfig.getInstance(a).userId--;
            settings = page(a); ChelpEntry.open(settings, clone);
            TLRPC.TL_contacts_resolvedPeer person = bot(); person.users.get(0).bot = false;
            network.complete(network.sent, person, null);
            require(settings.presented == 0 && BulletinFactory.lastError.endsWith("#7"), "clone target must be a bot");
            ChelpEntry.open(settings, clone); complete(settings);
            require(settings.presented == 1, "clone failure permits retry"); ChelpEntry.cancel(settings);
        }
        verifiedServices();
        namedMiniApp();
        verifiedShortcuts();
        locale("zh_hant", "", Locale.CHINESE, "zh-TW");
        locale("zh-hant-raw", "", Locale.CHINESE, "zh-TW");
        locale("zh_tw", "", Locale.CHINESE, "zh-TW");
        locale("zh-HK", "", Locale.CHINESE, "zh-TW");
        locale("custom", "zh_hant", Locale.CHINESE, "zh-TW");
        locale("zh_hans", "", Locale.CHINESE, "zh-CN");
        locale("zh-CN", "", Locale.CHINESE, "zh-CN");
        locale("custom", "zh_hans", Locale.CHINESE, "zh-CN");
        locale("en", "", Locale.ENGLISH, "en");
        locale("custom", "", Locale.TRADITIONAL_CHINESE, "zh-TW");
        locale("zh", "", Locale.CHINESE, "zh-CN");
        locale("zh-hant-CN", "", Locale.CHINESE, "zh-TW");
        locale("ZH_HANS_HK", "", Locale.CHINESE, "zh-CN");
        locale("en", "zh-hant", Locale.CHINESE, "en");
        locale("fr", "en", Locale.CHINESE, "fr");
        locale("pt_br", "en", Locale.CHINESE, "pt-BR");
        locale("en", "", Locale.SIMPLIFIED_CHINESE, "zh-CN", true);
        locale("zh_hans", "", Locale.TRADITIONAL_CHINESE, "zh-TW", true);
        locale("zh_hant", "", Locale.ENGLISH, "en", true);
        locale(null, null, null, "en", true);
        System.out.println("PASS " + assertions + " assertions against actual ChelpEntry.java; Android UI/network/storage are test doubles.");
    }
}
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--java-home", type=Path)
    parser.add_argument("--base-source", type=Path, help="Read unchanged wiring files from a full checkout when testing a staged patch")
    args = parser.parse_args()
    repo = Path(__file__).resolve().parents[2]
    java_root = args.java_home / "bin" if args.java_home else Path("")
    suffix = ".exe" if __import__("os").name == "nt" else ""
    javac = str(java_root / ("javac" + suffix)) if args.java_home else "javac"
    java = str(java_root / ("java" + suffix)) if args.java_home else "java"
    with tempfile.TemporaryDirectory(prefix="chelp-entry-") as temporary:
        source = Path(temporary) / "src"
        chat_source = (repo / "TMessagesProj/src/main/java/org/telegram/ui/ChatActivity.java").read_text(encoding="utf-8")
        native_methods = chat_source[chat_source.index("    static void putBotStartFromSettings("):chat_source.index("    public void setBotUser(")]
        controller_source = (repo / "TMessagesProj/src/main/java/org/telegram/messenger/MessagesController.java").read_text(encoding="utf-8")
        start_request = controller_source[controller_source.index("    public void sendBotStart("):controller_source.index("    public boolean isJoiningChannel(")]
        for relative, contents in STUBS.items():
            if relative == "org/telegram/messenger/MessagesController.java":
                contents = contents.replace("// PRODUCTION_START_REQUEST", start_request)
            if relative == "org/telegram/ui/ChatActivity.java":
                contents = contents.replace("// PRODUCTION_BOT_METHODS", native_methods.replace("Bundle args", "android.os.Bundle args"))
            path = source / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(textwrap.dedent(contents), encoding="utf-8")
        for relative in ("org/telegram/ui/ChelpEntry.java", "org/telegram/utils/localization/WegramStrings.java"):
            path = source / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes((repo / "TMessagesProj/src/main/java" / relative).read_bytes())
        harness = source / "org/telegram/ui/ChelpEntryHarness.java"
        harness.write_text(HARNESS, encoding="utf-8")
        classes = Path(temporary) / "classes"
        sources = [str(path).replace("\\", "/") for path in source.rglob("*.java")]
        arguments = Path(temporary) / "sources.txt"
        arguments.write_text("\n".join('"' + path + '"' for path in sources), encoding="utf-8")
        subprocess.run([javac, "-J-Duser.language=en", "-encoding", "UTF-8", "-Xlint:-options", "--release", "8", "-d", str(classes), "@" + str(arguments)], check=True)
        subprocess.run([java, "-cp", str(classes), "org.telegram.ui.ChelpEntryHarness"], check=True)
    def read_java(name):
        relative = f"TMessagesProj/src/main/java/org/telegram/ui/{name}.java"
        path = repo / relative
        if not path.exists() and args.base_source:
            path = args.base_source / relative
        return path.read_text(encoding="utf-8")

    for name in ("ChatEditActivity", "DialogsActivity"):
        code = read_java(name)
        for signature in ("onPause()", "onFragmentDestroy()", "onTransitionAnimationStart(boolean isOpen, boolean backward)", "onBeginSlide()", "onSlideProgress(boolean isOpen, float progress)"):
            body = code.split("public void " + signature + " {", 1)[1].lstrip()
            save_folder_order = "persistLocalFolderTabOrder();"
            if name == "DialogsActivity" and signature == "onPause()" and body.startswith(save_folder_order):
                body = body[len(save_folder_order):].lstrip()
            assert body.startswith("ChelpEntry.cancel(this);"), f"{name}.{signature} cancellation missing"
    profile = read_java("UserInfoActivity")
    row = profile.index("items.add(InfoCell.Factory.of(BUTTON_CLONE_SUPPORT")
    automation = profile.index("UItem.asShadow(-3, getString(R.string.EditProfileChatAutomationInfo)")
    active = profile.index("if (getUserConfig().isClientActivated())", automation)
    separator = profile.index("items.add(UItem.asShadow(-6, null));", row)
    accounts = profile.index("SleepingAccountsActivity.getAccounts(true, currentAccount)")
    account_header = profile.index("items.add(UItem.asHeader(getString(R.string.SettingsAccounts)))")
    add_account = profile.index("items.add(InfoCell.Factory.of(BUTTON_ADD_ACCOUNT")
    assert automation < active < row < separator < accounts < account_header < add_account
    assert "SleepingAccountsActivity.addAccount(this);" in profile.split("item.id == BUTTON_ADD_ACCOUNT", 1)[1].split("}", 1)[0]
    assert "listView.setSections();" in profile and "listView.setSectionsDrawBackground(true);" in profile
    assert "ChelpEntry.open(this, ChelpEntry.BotTarget.CLONE_SUPPORT)" in profile and "TypedValue.COMPLEX_UNIT_SP" in profile
    for signature in ("onPause()", "onBeginSlide()", "onFragmentDestroy()"):
        assert "ChelpEntry.cancel(this);" in profile.split("public void " + signature + " {", 1)[1].split("}", 1)[0]
    assert "bottomOverlayStartButton.setOnClickListener(v -> bottomOverlayChatText.callOnClick())" in chat_source
    assert "if (hasSettingsBotStart() && !validSettingsBotStart()) return;" in chat_source
    assert "String botUserLast = takeBotStartValue();" in chat_source and "sendBotStart(currentUser, botUserLast)" in chat_source
    assert "(!hasSettingsBotStart() || !userBlocked && validSettingsBotStart())" in chat_source
    assert "getMessagesController().sendBotStart(currentUser, takeBotStartValue());" in chat_source
    print("PASS active account row before account controls, native Start and history/unblock wiring.")
    settings = read_java("SettingsActivity")
    channel = read_java("WegramSettingsActivity")
    assert "runOnUIThread(open.showProgress, 250)" in channel
    assert "if (pendingChannel != open || !canOpenChannel(open)) return;" in channel
    assert "open.progress.setOnCancelListener" in channel and "cancelRunOnUIThread(open.showProgress)" in channel
    assert "open.progress.dismiss()" in channel and "open.connections.cancelRequest(open.requestId, true)" in channel
    assert "WegramServiceDirectoryStore.loadWithPreview(" in read_java("WegramBotBoxActivity")
    assert "CHELP_ROW_ID" not in settings and "ChelpEntry" not in settings, "main settings still contains old bot entry"
    chat_edit = read_java("ChatEditActivity")
    admin = chat_edit.index("infoContainer.addView(adminCell,")
    assistant = chat_edit.index("infoContainer.addView(botManagementCell,")
    members = chat_edit.index("infoContainer.addView(membersCell,")
    assert admin < assistant < members, "bot management entry must follow Administrators"
    assert "ChelpEntry.open(this, ChelpEntry.getManagementBot(currentChat))" in chat_edit
    assert "ThemeBind.selectorBackground(botManagementCell," in chat_edit
    assert "botTarget == ChelpEntry.BotTarget.CHELP ? R.drawable.msg_channel : R.drawable.msg_groups, true)" in chat_edit
    dialogs = read_java("DialogsActivity")
    assert "ChelpEntry.open(" not in dialogs, "legacy chat-list Chelp shortcut still appears outside channel settings"
    entry = read_java("ChelpEntry")
    assert "origin.presentFragment(chat)" in entry and "removeSelfFromStack" not in entry, "bot chat must preserve return navigation"
    for fragment in (chat_edit, profile):
        assert "getGlobalInstance().addWeakObserver(this, NotificationCenter.reloadInterface)" in fragment
        assert "getGlobalInstance().removeObserver(this, NotificationCenter.reloadInterface)" in fragment
        locale_branch = fragment.split("id == NotificationCenter.reloadInterface", 1)[1].split("else if", 1)[0]
        assert "ChelpEntry.open(" not in locale_branch and "sendBotStart" not in locale_branch
    assert "updateBotManagementTitle()" in chat_edit.split("id == NotificationCenter.reloadInterface", 1)[1].split("else if", 1)[0]
    assert "listView.adapter.update(true)" in profile.split("id == NotificationCenter.reloadInterface", 1)[1].split("else if", 1)[0]
    required = {"ChelpTitle", "ChelpDescription", "ChelpOpenError", "HuweiTitle", "HuweiOpenError"}
    expected_by_folder = {
        "values": ("Chelp Channel Assistant", "Huwei Group Manager", "Clone Support Bot", "Create or connect your own support bot", "WE Settings", "Hide"),
        "values-zh": ("Chelp 频道助手", "Huwei 群组管理", "克隆双向客服", "创建或接入自己的客服机器人", "WE设置", "隐藏"),
        "values-zh-rCN": ("Chelp 频道助手", "Huwei 群组管理", "克隆双向客服", "创建或接入自己的客服机器人", "WE设置", "隐藏"),
        "values-zh-rTW": ("Chelp 頻道助手", "Huwei 群組管理", "克隆雙向客服", "建立或接入自己的客服機器人", "WE設定", "隱藏"),
    }
    expected_keys = ("ChelpTitle", "HuweiTitle", "WgCloneSupport", "WgCloneSupportInfo", "WgEnhanced", "WgHideManaged")
    for folder, expected in expected_by_folder.items():
        resources = ET.parse(repo / f"TMessagesProj/src/main/res/{folder}/chelp_strings.xml").getroot()
        values = {value.attrib["name"]: value.text for value in resources.findall("string")}
        assert set(values) == required and all(values.values()), f"bot translations missing in {folder}"
        assert "@huwei" in values["HuweiOpenError"] and "@chelp" in values["ChelpOpenError"]
        tools = ET.parse(repo / f"TMessagesProj/src/main/res/{folder}/wegram_tools.xml").getroot()
        values.update({value.attrib["name"]: value.text for value in tools.findall("string")})
        assert tuple(values[key] for key in expected_keys) == expected, (folder, "Incorrect exact labels")
        assert all(values.get(key) for key in (
            "WgCloneUnavailable", "WgShowManaged", "WgDeviceScope",
            "WgMenuFavorites", "WgMenuExtra", "WgMenuRestore", "WgMenuUnknownAction",
        )), (folder, "Incomplete settings or robot language resources")
    print("PASS native entry locations, display-only live language refresh and exact robot/WE Settings strings in four bundled locales.")


if __name__ == "__main__":
    main()
