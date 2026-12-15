package org.telegram.ui;

import android.content.Context;
import android.os.Bundle;
import android.text.TextUtils;
import android.view.View;

import org.telegram.messenger.AndroidUtilities;
import org.telegram.messenger.BuildConfig;
import org.telegram.messenger.ChatObject;
import org.telegram.messenger.ManagedFolderPrefs;
import org.telegram.messenger.NotificationCenter;
import org.telegram.messenger.R;
import org.telegram.messenger.UnreadFirstSettings;
import org.telegram.messenger.UserConfig;
import org.telegram.messenger.WegramChatPreferences;
import org.telegram.messenger.WegramDeveloperTools;
import org.telegram.messenger.WegramPublicUpdateCheck;
import org.telegram.messenger.WegramTestUpdatePackage;
import org.telegram.messenger.WegramDisplayPreferences;
import org.telegram.messenger.WegramLinks;
import org.telegram.messenger.WegramUnrepliedStore;
import org.telegram.messenger.browser.Browser;
import org.telegram.tgnet.ConnectionsManager;
import org.telegram.tgnet.TLRPC;
import org.telegram.ui.ActionBar.ActionBar;
import org.telegram.ui.ActionBar.ActionBarMenuItem;
import org.telegram.ui.Cells.TextCheckCell;
import org.telegram.ui.Components.BulletinFactory;
import org.telegram.ui.Components.IconBackgroundColors;
import org.telegram.ui.Components.RecyclerListView;
import org.telegram.ui.Components.UItem;
import org.telegram.ui.Components.UniversalAdapter;
import org.telegram.ui.Components.UniversalFragment;

import java.util.ArrayList;

public final class WegramSettingsActivity extends UniversalFragment implements NotificationCenter.NotificationCenterDelegate {
    private static final int MANAGED = 1;
    private static final int MESSAGE_MENU = 4;
    private static final int UNREAD_FIRST = 5;
    private static final int DISABLE_NEXT_CHANNEL = 8;
    private static final int TEXT_LINK_PREVIEW = 9;
    private static final int HIDE_OWN_BIRTHDAY = 10;
    private static final int HIDE_OTHER_BIRTHDAYS = 11;
    private static final int INPUT_EDIT_MENU = 12;
    private static final int QUICK_REPLIES = 14;
    private static final int SHOW_USER_ID = 13;
    private static final int WEBSITE = 15;
    private static final int OFFICIAL_CHANNEL = 16;
    private static final int OPEN_SOURCE = 17;
    private static final int CONTACT_US = 18;
    private static final int PRIVACY = 19;
    private static final int ABOUT = 20;
    private static final int FORWARD_GROUPS = 21;
    private static final int TEST_UPDATES = 22;
    private static final int BOT_BOX = 23;
    private static final int PUBLIC_UPDATES = 24;
    private static final int UNREPLIED = 25;
    private static final int FEATURE_GUIDE = 26;
    private static final int SYNC = 27;
    private static final int SHOW_GROUPS = 28;
    private static final int SHOW_CHANNELS = 29;
    private static final long CHANNEL_RESOLVE_TIMEOUT_MS = 20_000L;

    private long owner;
    private long session;
    private ChannelOpen pendingChannel;
    private boolean publicUpdateAvailable;
    private ActionBarMenuItem featureGuideHelp;

    public WegramSettingsActivity(int account) {
        setCurrentAccount(account);
    }

    @Override
    public boolean onFragmentCreate() {
        if (!super.onFragmentCreate()) return false;
        owner = getUserConfig().getClientUserId();
        session = getUserConfig().getLocalDataSession(owner);
        NotificationCenter.getGlobalInstance().addObserver(this, NotificationCenter.reloadInterface);
        getNotificationCenter().addObserver(this, NotificationCenter.wegramManagedFolderVisibilityChanged);
        getNotificationCenter().addObserver(this, NotificationCenter.wegramChatTabsPreferenceChanged);
        return true;
    }

    @Override
    public void onFragmentDestroy() {
        cancelChannelOpen();
        NotificationCenter.getGlobalInstance().removeObserver(this, NotificationCenter.reloadInterface);
        getNotificationCenter().removeObserver(this, NotificationCenter.wegramManagedFolderVisibilityChanged);
        getNotificationCenter().removeObserver(this, NotificationCenter.wegramChatTabsPreferenceChanged);
        super.onFragmentDestroy();
    }

    @Override
    public void onResume() {
        super.onResume();
        refreshSettings(false);
    }

    @Override
    public void onBecomeFullyVisible() {
        super.onBecomeFullyVisible();
        if (publicUpdateAvailable != WegramPublicUpdateCheck.hasAvailableUpdate(getContext())) {
            refreshSettings(false);
        }
    }

    @Override
    public void onPause() {
        cancelChannelOpen();
        super.onPause();
    }

    @Override
    public void didReceivedNotification(int id, int account, Object... args) {
        if (id == NotificationCenter.reloadInterface) {
            refreshSettings(false);
        } else if (id == NotificationCenter.wegramManagedFolderVisibilityChanged
                || id == NotificationCenter.wegramChatTabsPreferenceChanged) {
            refreshSettings(true);
        }
    }

    @Override
    protected boolean useSimpleActionBar() {
        return true;
    }

    @Override
    public boolean isSupportEdgeToEdge() {
        return true;
    }

    @Override
    protected RecyclerListView getListViewForSimpleGlass() {
        return listView;
    }

    @Override
    public View createView(Context context) {
        setHasOwnBackground(true);
        View view = super.createView(context);
        featureGuideHelp = simpleActionBar.createMenu().addItem(FEATURE_GUIDE, R.drawable.msg_help);
        featureGuideHelp.setContentDescription(text(R.string.WgFeatureGuide));
        simpleActionBar.setActionBarMenuOnItemClick(new ActionBar.ActionBarMenuOnItemClick() {
            @Override
            public void onItemClick(int id) {
                if (id == -1) {
                    finishFragment();
                } else if (id == FEATURE_GUIDE) {
                    openFeatureGuide();
                }
            }
        });
        listView.adapter.setApplyBackground(false);
        listView.setSections();
        listView.setSectionsDrawBackground(true);
        return view;
    }

    private String text(int resource) {
        return WegramUi.text(getContext(), resource);
    }

    private void refreshSettings(boolean animated) {
        if (listView == null || getContext() == null) return;
        if (simpleActionBar != null) simpleActionBar.setTitle(getTitle());
        else if (actionBar != null) actionBar.setTitle(getTitle());
        if (featureGuideHelp != null) featureGuideHelp.setContentDescription(text(R.string.WgFeatureGuide));
        listView.adapter.update(animated);
    }

    @Override
    protected CharSequence getTitle() {
        return text(R.string.WgEnhanced);
    }

    @Override
    protected void fillItems(ArrayList<UItem> items, UniversalAdapter adapter) {
        items.add(WegramSettingsRows.header(text(R.string.WgChatListSection)));
        items.add(WegramSettingsRows.toggle(MANAGED, text(R.string.WgShowManaged), ManagedFolderPrefs.isVisible(currentAccount),
                IconBackgroundColors.BLUE, R.drawable.wg_settings_managed));
        items.add(WegramSettingsRows.toggle(UNREPLIED, text(R.string.WgShowUnreplied), WegramUnrepliedStore.isVisible(currentAccount),
                IconBackgroundColors.BLUE_LIGHT, R.drawable.msg_msgbubble));
        items.add(WegramSettingsRows.toggle(SHOW_GROUPS, text(R.string.WgShowGroupsFolder),
                WegramDefaultFolders.isVisible(currentAccount, WegramDefaultFolders.GROUPS_TAB_ID, false),
                IconBackgroundColors.BLUE, R.drawable.msg_groups));
        items.add(WegramSettingsRows.toggle(SHOW_CHANNELS, text(R.string.WgShowChannelsFolder),
                WegramDefaultFolders.isVisible(currentAccount, WegramDefaultFolders.CHANNELS_TAB_ID, false),
                IconBackgroundColors.BLUE_LIGHT, R.drawable.msg_channel));
        items.add(WegramSettingsRows.toggle(DISABLE_NEXT_CHANNEL, text(R.string.WgDisableNextChannel), WegramChatPreferences.isNextChannelDisabled(),
                IconBackgroundColors.PURPLE, R.drawable.wg_settings_disable_next_channel));
        items.add(WegramSettingsRows.toggle(UNREAD_FIRST, text(R.string.WgUnreadFirst), UnreadFirstSettings.isEnabled(),
                IconBackgroundColors.BLUE_LIGHT, R.drawable.wg_settings_unread_first));
        items.add(UItem.asShadow(null));

        items.add(WegramSettingsRows.header(text(R.string.WgMessageActionsSection)));
        items.add(WegramAboutActivity.infoLink(MESSAGE_MENU, IconBackgroundColors.PURPLE,
                R.drawable.wg_settings_message_menu, text(R.string.WgSettingsAdjustMessageMenu), null));
        items.add(WegramAboutActivity.infoLink(INPUT_EDIT_MENU, IconBackgroundColors.PURPLE,
                R.drawable.wg_settings_input_edit, text(R.string.WgSettingsAdjustInputEditMenu), null));
        items.add(WegramAboutActivity.infoLink(QUICK_REPLIES, IconBackgroundColors.CYAN,
                R.drawable.wg_settings_quick_replies, text(R.string.WgSettingsConfigureQuickReplies), null));
        items.add(WegramAboutActivity.infoLink(FORWARD_GROUPS, IconBackgroundColors.CYAN,
                R.drawable.wg_settings_forward_groups, text(R.string.WgSettingsConfigureForwardGroups), null));
        items.add(WegramSettingsRows.toggle(TEXT_LINK_PREVIEW, text(R.string.WgTextLinkPreview), WegramChatPreferences.isLinkPreviewEnabled(),
                IconBackgroundColors.BLUE, R.drawable.wg_settings_link_preview));
        items.add(UItem.asShadow(null));

        items.add(WegramSettingsRows.header(text(R.string.WgDisplayRemindersSection)));
        items.add(WegramSettingsRows.toggle(SHOW_USER_ID, text(R.string.WgShowUserId), WegramDisplayPreferences.showUserId(),
                IconBackgroundColors.BLUE_DEEP, R.drawable.wg_settings_user_id));
        items.add(WegramSettingsRows.toggle(HIDE_OWN_BIRTHDAY, text(R.string.WgHideOwnBirthday), WegramDisplayPreferences.hideOwnBirthdayPrompt(),
                IconBackgroundColors.ORANGE_DEEP, R.drawable.wg_settings_hide_birthday));
        items.add(WegramSettingsRows.toggle(HIDE_OTHER_BIRTHDAYS, text(R.string.WgHideOtherBirthdays), WegramDisplayPreferences.hideOthersBirthdayReminder(),
                IconBackgroundColors.ORANGE_DEEP, R.drawable.wg_settings_hide_birthday_alerts));

        items.add(UItem.asShadow(null));
        items.add(WegramAboutActivity.infoLink(SYNC, IconBackgroundColors.BLUE, R.drawable.msg_saved,
                text(R.string.WgSyncTitle), null));
        items.add(UItem.asShadow(null));
        items.add(WegramSettingsRows.header(text(R.string.WgAboutAndSupport)));
        items.add(WegramAboutActivity.infoLink(BOT_BOX, IconBackgroundColors.BLUE, R.drawable.msg_bots,
                text(R.string.WgBotBox), null));
        items.add(WegramAboutActivity.infoLink(WEBSITE, IconBackgroundColors.BLUE, R.drawable.msg_openin,
                text(R.string.WgSupportWebsite), WegramLinks.SITE));
        items.add(WegramAboutActivity.infoLink(OFFICIAL_CHANNEL, IconBackgroundColors.BLUE_DEEP, R.drawable.msg_channel,
                text(R.string.WgOfficialChannel), "@" + WegramLinks.CHANNEL_USERNAME));
        items.add(WegramAboutActivity.infoLink(OPEN_SOURCE, IconBackgroundColors.GREEN, R.drawable.msg_link,
                text(R.string.WgOpenSource), null));
        if (!TextUtils.isEmpty(WegramLinks.SUPPORT)) {
            items.add(WegramAboutActivity.infoLink(CONTACT_US, IconBackgroundColors.ORANGE, R.drawable.msg_help,
                    text(R.string.WgContactUs), null));
        }
        items.add(WegramAboutActivity.infoLink(PRIVACY, IconBackgroundColors.PURPLE, R.drawable.settings_privacy,
                text(R.string.WgSupportPrivacyPolicy), null));
        items.add(WegramAboutActivity.infoLink(ABOUT, IconBackgroundColors.CYAN, R.drawable.msg_info,
                text(R.string.WgAboutWegram), null));
        if (WegramTestUpdatePackage.isPublicBetaAvailable(getContext())) {
            publicUpdateAvailable = WegramPublicUpdateCheck.hasAvailableUpdate(getContext());
            items.add(WegramAboutActivity.infoLink(PUBLIC_UPDATES, IconBackgroundColors.BLUE, R.drawable.msg_download,
                    text(publicUpdateAvailable ? R.string.WgPublicUpdatesAvailable : R.string.WgPublicUpdatesCheck), null));
        }
        if (BuildConfig.WEGRAM_DEVELOPER_FEATURES && WegramDeveloperTools.isEnabled(getContext())) {
            items.add(WegramAboutActivity.infoLink(TEST_UPDATES, IconBackgroundColors.ORANGE, R.drawable.msg_download,
                    text(R.string.WgTestUpdatesTitle), text(R.string.WgTestUpdatesSummary)));
        }
        items.add(UItem.asShadow(null));
        items.add(WegramAboutActivity.infoLink(FEATURE_GUIDE, IconBackgroundColors.BLUE, R.drawable.msg_help,
                text(R.string.WgFeatureGuide), null));
        items.add(UItem.asShadow(null));
    }

    private void openFeatureGuide() {
        if (owner != 0 && currentAccount == UserConfig.selectedAccount && owner == getUserConfig().getClientUserId()
                && session != 0 && session == getUserConfig().getLocalDataSession(owner)) {
            presentFragment(new WegramFeatureGuideActivity(currentAccount));
        }
    }

    @Override
    protected void onClick(UItem item, View view, int position, float x, float y) {
        boolean bound = Integer.valueOf(item.id).equals(view.getTag()) || WegramAboutActivity.isBoundLink(item, view);
        if (owner == 0 || owner != getUserConfig().getClientUserId() || !bound) {
            return;
        }
        switch (item.id) {
            case SYNC:
                if (currentAccount == UserConfig.selectedAccount && session != 0
                        && session == getUserConfig().getLocalDataSession(owner)) {
                    presentFragment(new WegramSyncActivity(currentAccount));
                }
                return;
            case FEATURE_GUIDE:
                openFeatureGuide();
                return;
            case MANAGED:
                if (item.checked == ManagedFolderPrefs.isVisible(currentAccount)) {
                    ((TextCheckCell) view).setChecked(!item.checked);
                    ManagedFolderPrefs.setVisible(currentAccount, !item.checked);
                    if (ManagedFolderPrefs.isVisible(currentAccount) == item.checked) {
                        ((TextCheckCell) view).setChecked(item.checked);
                    }
                } else {
                    refreshSettings(false);
                }
                return;
            case SHOW_GROUPS:
            case SHOW_CHANNELS: {
                if (currentAccount != UserConfig.selectedAccount || session == 0 || getUserConfig().getLocalDataSession(owner) != session) {
                    return;
                }
                int tabId = item.id == SHOW_GROUPS ? WegramDefaultFolders.GROUPS_TAB_ID : WegramDefaultFolders.CHANNELS_TAB_ID;
                if (item.checked != WegramDefaultFolders.isVisible(currentAccount, tabId, false)) {
                    refreshSettings(false);
                } else if (WegramDefaultFolders.setVisible(currentAccount, tabId, !item.checked)) {
                    getNotificationCenter().postNotificationName(NotificationCenter.wegramChatTabsPreferenceChanged);
                } else {
                    BulletinFactory.of(this).createErrorBulletin(text(R.string.WgDefaultFolderSaveFailed)).show();
                }
                return;
            }
            case UNREPLIED:
                if (currentAccount != UserConfig.selectedAccount || session == 0 || getUserConfig().getLocalDataSession(owner) != session) {
                    return;
                }
                if (item.checked != WegramUnrepliedStore.isVisible(currentAccount)) {
                    refreshSettings(false);
                    return;
                }
                if (WegramUnrepliedStore.setVisible(currentAccount, owner, session, !item.checked)) {
                    getNotificationCenter().postNotificationName(NotificationCenter.wegramChatTabsPreferenceChanged);
                } else {
                    BulletinFactory.of(this).createErrorBulletin(text(R.string.ErrorOccurred)).show();
                }
                return;
            case UNREAD_FIRST: {
                boolean enabled = !UnreadFirstSettings.isEnabled();
                ((TextCheckCell) view).setChecked(enabled);
                UnreadFirstSettings.setEnabled(enabled);
                break;
            }
            case DISABLE_NEXT_CHANNEL:
                WegramChatPreferences.setNextChannelDisabled(!WegramChatPreferences.isNextChannelDisabled());
                break;
            case TEXT_LINK_PREVIEW:
                WegramChatPreferences.setLinkPreviewEnabled(!WegramChatPreferences.isLinkPreviewEnabled());
                break;
            case SHOW_USER_ID:
                WegramDisplayPreferences.setShowUserId(!WegramDisplayPreferences.showUserId());
                break;
            case HIDE_OWN_BIRTHDAY:
                WegramDisplayPreferences.setHideOwnBirthdayPrompt(!WegramDisplayPreferences.hideOwnBirthdayPrompt());
                break;
            case HIDE_OTHER_BIRTHDAYS:
                WegramDisplayPreferences.setHideOthersBirthdayReminder(!WegramDisplayPreferences.hideOthersBirthdayReminder());
                break;
            case INPUT_EDIT_MENU:
                presentFragment(new WegramInputEditMenuActivity(currentAccount));
                return;
            case QUICK_REPLIES:
                presentFragment(new WegramQuickRepliesActivity(currentAccount));
                return;
            case FORWARD_GROUPS:
                presentFragment(new WegramForwardGroupsActivity(currentAccount));
                return;
            case MESSAGE_MENU:
                presentFragment(new WegramMessageMenuActivity(currentAccount));
                return;
            case BOT_BOX:
                presentFragment(new WegramBotBoxActivity(currentAccount));
                return;
            case WEBSITE:
                openExternalLink(WegramLinks.SITE);
                return;
            case OFFICIAL_CHANNEL:
                openOfficialChannel();
                return;
            case OPEN_SOURCE:
                openExternalLink(WegramLinks.SOURCE);
                return;
            case CONTACT_US:
                openExternalLink(WegramLinks.SUPPORT);
                return;
            case PRIVACY:
                openExternalLink(WegramLinks.PRIVACY);
                return;
            case ABOUT:
                presentFragment(new WegramAboutActivity(currentAccount));
                return;
            case TEST_UPDATES:
                if (BuildConfig.WEGRAM_DEVELOPER_FEATURES && WegramDeveloperTools.isEnabled(getContext())) {
                    presentFragment(new WegramTestingUpdatesActivity(currentAccount));
                }
                return;
            case PUBLIC_UPDATES:
                if (WegramTestUpdatePackage.isPublicBetaAvailable(getContext())) {
                    presentFragment(new WegramTestingUpdatesActivity(currentAccount, true));
                }
                return;
            default:
                return;
        }
        refreshSettings(true);
    }

    private void openExternalLink(String url) {
        if (!TextUtils.isEmpty(url) && getParentActivity() != null) {
            Browser.openInExternalBrowser(getParentActivity(), url, false);
        }
    }

    private void openOfficialChannel() {
        if (pendingChannel != null || UserConfig.selectedAccount != currentAccount || !getUserConfig().isClientActivated()) {
            return;
        }
        ChannelOpen open = new ChannelOpen(currentAccount, owner, getUserConfig().loginTime,
                getUserConfig().getNotificationSessionId());
        if (!canOpenChannel(open)) {
            return;
        }
        pendingChannel = open;
        open.timeout = () -> {
            if (pendingChannel != open) {
                return;
            }
            cancelChannelOpen();
            if (canOpenChannel(open)) {
                showChannelError();
            }
        };
        AndroidUtilities.runOnUIThread(open.timeout, CHANNEL_RESOLVE_TIMEOUT_MS);
        open.showProgress = () -> {
            if (pendingChannel != open || !canOpenChannel(open)) return;
            open.progress = new org.telegram.ui.ActionBar.AlertDialog(getParentActivity(),
                    org.telegram.ui.ActionBar.AlertDialog.ALERT_TYPE_SPINNER, getResourceProvider());
            open.progress.setOnCancelListener(dialog -> {
                if (pendingChannel == open) cancelChannelOpen();
            });
            open.progress.show();
        };
        AndroidUtilities.runOnUIThread(open.showProgress, 250);
        TLRPC.TL_contacts_resolveUsername request = new TLRPC.TL_contacts_resolveUsername();
        request.username = WegramLinks.CHANNEL_USERNAME;
        open.requestId = open.connections.sendRequest(request, (response, error) -> AndroidUtilities.runOnUIThread(() -> {
            if (pendingChannel != open) {
                return;
            }
            open.requestId = 0;
            cancelChannelOpen();
            if (!canOpenChannel(open)) {
                return;
            }
            if (error != null || !(response instanceof TLRPC.TL_contacts_resolvedPeer)) {
                showChannelError();
                return;
            }
            TLRPC.TL_contacts_resolvedPeer peer = (TLRPC.TL_contacts_resolvedPeer) response;
            TLRPC.Chat channel = findBroadcastChannel(peer);
            if (channel == null) {
                showChannelError();
                return;
            }
            getMessagesController().putUsers(peer.users, false);
            getMessagesController().putChats(peer.chats, false);
            getMessagesStorage().putUsersAndChats(peer.users, peer.chats, false, true);
            Bundle args = new Bundle();
            args.putLong("chat_id", channel.id);
            if (getMessagesController().checkCanOpenChat(args, this)) {
                ChatActivity chat = new ChatActivity(args);
                chat.setCurrentAccount(open.account);
                if (!presentFragment(chat)) {
                    showChannelError();
                }
            }
        }), ConnectionsManager.RequestFlagFailOnServerErrors);
        open.connections.bindRequestToGuid(open.requestId, getClassGuid());
    }

    private static TLRPC.Chat findBroadcastChannel(TLRPC.TL_contacts_resolvedPeer peer) {
        if (!(peer.peer instanceof TLRPC.TL_peerChannel)) {
            return null;
        }
        for (TLRPC.Chat chat : peer.chats) {
            if (chat.id == peer.peer.channel_id && chat.broadcast && ChatObject.isChannelAndNotMegaGroup(chat)
                    && !(chat instanceof TLRPC.TL_channelForbidden)
                    && ChatObject.hasPublicLink(chat, WegramLinks.CHANNEL_USERNAME)) {
                return chat;
            }
        }
        return null;
    }

    private boolean canOpenChannel(ChannelOpen open) {
        UserConfig config = UserConfig.getInstance(open.account);
        return !isFinished && !isPaused() && isLastFragment() && getParentActivity() != null
                && currentAccount == open.account && UserConfig.selectedAccount == open.account
                && config.isClientActivated() && open.userId == config.getClientUserId()
                && open.loginTime == config.loginTime && open.session.equals(config.getNotificationSessionId());
    }

    private void showChannelError() {
        BulletinFactory.of(this).createErrorBulletin(text(R.string.WgOfficialChannelUnavailable)).show();
    }

    private void cancelChannelOpen() {
        ChannelOpen open = pendingChannel;
        pendingChannel = null;
        if (open != null) {
            AndroidUtilities.cancelRunOnUIThread(open.timeout);
            AndroidUtilities.cancelRunOnUIThread(open.showProgress);
            if (open.progress != null) open.progress.dismiss();
            if (open.requestId != 0) {
                open.connections.cancelRequest(open.requestId, true);
            }
        }
    }

    private static final class ChannelOpen {
        final int account;
        final long userId;
        final int loginTime;
        final String session;
        final ConnectionsManager connections;
        int requestId;
        Runnable timeout;
        Runnable showProgress;
        org.telegram.ui.ActionBar.AlertDialog progress;

        ChannelOpen(int account, long userId, int loginTime, String session) {
            this.account = account;
            this.userId = userId;
            this.loginTime = loginTime;
            this.session = session;
            connections = ConnectionsManager.getInstance(account);
        }
    }

    @Override
    protected boolean onLongClick(UItem item, View view, int position, float x, float y) {
        return false;
    }
}
