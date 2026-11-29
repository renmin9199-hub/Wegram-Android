package org.telegram.ui;

import android.content.Context;
import android.view.View;

import androidx.core.graphics.ColorUtils;

import org.telegram.messenger.AccountNotificationScope;
import org.telegram.messenger.ManagedFolderPrefs;
import org.telegram.messenger.NotificationCenter;
import org.telegram.messenger.NotificationsController;
import org.telegram.messenger.R;
import org.telegram.messenger.UnreadFirstSettings;
import org.telegram.messenger.WegramChatPreferences;
import org.telegram.messenger.WegramDisplayPreferences;
import org.telegram.ui.ActionBar.ActionBar;
import org.telegram.ui.ActionBar.Theme;
import org.telegram.ui.ActionBar.ThemeBind;
import org.telegram.ui.Cells.TextCheckCell;
import org.telegram.ui.Components.UItem;
import org.telegram.ui.Components.UniversalAdapter;
import org.telegram.ui.Components.UniversalFragment;

import java.util.ArrayList;

public final class WegramSettingsActivity extends UniversalFragment implements NotificationCenter.NotificationCenterDelegate {
    private static final int MANAGED = 1;
    private static final int NOTIFY_ALL = 2;
    private static final int NOTIFY_SELECTED = 3;
    private static final int MESSAGE_MENU = 4;
    private static final int UNREAD_FIRST = 5;
    private static final int HIDE_ALL_TAB = 6;
    private static final int HIDE_FOLDER_TABS = 7;
    private static final int DISABLE_NEXT_CHANNEL = 8;
    private static final int TEXT_LINK_PREVIEW = 9;
    private static final int HIDE_OWN_BIRTHDAY = 10;
    private static final int HIDE_OTHER_BIRTHDAYS = 11;
    private static final int INPUT_EDIT_MENU = 12;

    private long owner;

    public WegramSettingsActivity(int account) {
        setCurrentAccount(account);
    }

    @Override
    public boolean onFragmentCreate() {
        if (!super.onFragmentCreate()) return false;
        owner = getUserConfig().getClientUserId();
        NotificationCenter.getGlobalInstance().addObserver(this, NotificationCenter.reloadInterface);
        getNotificationCenter().addObserver(this, NotificationCenter.wegramManagedFolderVisibilityChanged);
        return true;
    }

    @Override
    public void onFragmentDestroy() {
        NotificationCenter.getGlobalInstance().removeObserver(this, NotificationCenter.reloadInterface);
        getNotificationCenter().removeObserver(this, NotificationCenter.wegramManagedFolderVisibilityChanged);
        super.onFragmentDestroy();
    }

    @Override
    public void onResume() {
        super.onResume();
        refreshSettings(false);
    }

    @Override
    public void didReceivedNotification(int id, int account, Object... args) {
        if (id == NotificationCenter.reloadInterface) {
            refreshSettings(false);
        } else if (id == NotificationCenter.wegramManagedFolderVisibilityChanged) {
            refreshSettings(true);
        }
    }

    @Override
    public View createView(Context context) {
        setHasOwnBackground(true);
        View view = super.createView(context);
        ThemeBind.backgroundColor(view, Theme.key_windowBackgroundWhite, getResourceProvider());
        ThemeBind.backgroundColor(listView, Theme.key_windowBackgroundWhite, getResourceProvider());
        listView.adapter.setApplyBackground(false);
        listView.setSections(true);
        listView.setSectionOutlineColorKey(Theme.key_divider);
        return view;
    }

    @Override
    public ActionBar createActionBar(Context context) {
        ActionBar bar = super.createActionBar(context);
        ThemeBind.backgroundColor(bar, Theme.key_windowBackgroundWhite, getResourceProvider());
        ThemeBind.actionBarTitleColor(bar, Theme.key_windowBackgroundWhiteBlackText, getResourceProvider());
        ThemeBind.actionBarItemsColor(bar, Theme.key_windowBackgroundWhiteBlackText, getResourceProvider(), false);
        ThemeBind.actionBarItemsBackgroundColor(bar, Theme.key_actionBarWhiteSelector, getResourceProvider(), false);
        bar.setCastShadows(false);
        return bar;
    }

    @Override
    public boolean isLightStatusBar() {
        return ColorUtils.calculateLuminance(getThemedColor(Theme.key_windowBackgroundWhite)) > 0.7f;
    }

    @Override
    public int getNavigationBarColor() {
        return getThemedColor(Theme.key_windowBackgroundWhite);
    }

    private String text(int resource) {
        return WegramUi.text(getContext(), resource);
    }

    private void refreshSettings(boolean animated) {
        if (listView == null || getContext() == null) return;
        if (simpleActionBar != null) simpleActionBar.setTitle(getTitle());
        else if (actionBar != null) actionBar.setTitle(getTitle());
        listView.adapter.update(animated);
    }

    @Override
    protected CharSequence getTitle() {
        return text(R.string.WgEnhanced);
    }

    @Override
    protected void fillItems(ArrayList<UItem> items, UniversalAdapter adapter) {
        items.add(WegramSettingsRows.header(text(R.string.WgChatListSection)));
        items.add(WegramSettingsRows.toggle(MANAGED, text(R.string.WgShowManaged), ManagedFolderPrefs.isVisible(currentAccount)));
        items.add(WegramSettingsRows.hint(text(R.string.WgManagedFolderInfo) + "\n" + text(R.string.WgCurrentAccountScope)));
        boolean hideFolderTabs = WegramChatPreferences.hideFolderTabs(currentAccount);
        items.add(WegramSettingsRows.toggle(HIDE_ALL_TAB, text(R.string.WgHideAllTab), WegramChatPreferences.hideAllTab(currentAccount)));
        items.add(WegramSettingsRows.toggle(HIDE_FOLDER_TABS, text(R.string.WgHideFolderTabs), hideFolderTabs));
        String folderScope = text(R.string.WgCurrentAccountScope);
        if (hideFolderTabs) {
            folderScope += "\n" + text(R.string.WgHiddenFoldersInfo);
        }
        items.add(WegramSettingsRows.hint(folderScope));
        items.add(WegramSettingsRows.toggle(DISABLE_NEXT_CHANNEL, text(R.string.WgDisableNextChannel), WegramChatPreferences.isNextChannelDisabled()));
        items.add(WegramSettingsRows.hint(text(R.string.WgDisableNextChannelInfo) + "\n" + text(R.string.WgDeviceScope)));
        items.add(WegramSettingsRows.toggle(UNREAD_FIRST, text(R.string.WgUnreadFirst), UnreadFirstSettings.isEnabled()));
        items.add(WegramSettingsRows.hint(text(R.string.WgUnreadFirstInfo) + "\n" + text(R.string.WgDeviceScope)));

        items.add(WegramSettingsRows.header(text(R.string.WgNotificationScope)));
        boolean allAccounts = AccountNotificationScope.isAllAccounts();
        items.add(WegramSettingsRows.radio(NOTIFY_ALL, text(R.string.WgNotifyAll), allAccounts, true));
        items.add(WegramSettingsRows.radio(NOTIFY_SELECTED, text(R.string.WgNotifySelected), !allAccounts, false));
        items.add(WegramSettingsRows.hint(text(R.string.WgNotificationScopeInfo)));
        items.add(UItem.asSpace(8));

        items.add(WegramSettingsRows.header(text(R.string.WgMessageActionsSection)));
        items.add(WegramSettingsRows.action(MESSAGE_MENU, text(R.string.WgMenu), text(WegramMenu.modeLabel())));
        items.add(WegramSettingsRows.action(INPUT_EDIT_MENU, text(R.string.WgInputEditMenu), text(R.string.WgInputEditMenuSummary)));
        items.add(WegramSettingsRows.toggle(TEXT_LINK_PREVIEW, text(R.string.WgTextLinkPreview), WegramChatPreferences.isLinkPreviewEnabled()));
        items.add(WegramSettingsRows.hint(text(R.string.WgTextLinkPreviewInfo) + "\n" + text(R.string.WgDeviceScope)));
        items.add(WegramSettingsRows.divider());
        items.add(WegramSettingsRows.hint(text(R.string.WgNewAccountDownloads)));
        items.add(UItem.asSpace(20, 8));

        items.add(WegramSettingsRows.header(text(R.string.WgDisplayRemindersSection)));
        items.add(WegramSettingsRows.toggle(HIDE_OWN_BIRTHDAY, text(R.string.WgHideOwnBirthday), WegramDisplayPreferences.hideOwnBirthdayPrompt()));
        items.add(WegramSettingsRows.hint(text(R.string.WgHideOwnBirthdayInfo)));
        items.add(WegramSettingsRows.toggle(HIDE_OTHER_BIRTHDAYS, text(R.string.WgHideOtherBirthdays), WegramDisplayPreferences.hideOthersBirthdayReminder()));
        items.add(WegramSettingsRows.hint(text(R.string.WgHideOtherBirthdaysInfo) + "\n" + text(R.string.WgDeviceScope)));
    }

    @Override
    protected void onClick(UItem item, View view, int position, float x, float y) {
        if (owner == 0 || owner != getUserConfig().getClientUserId()
                || !Integer.valueOf(item.id).equals(view.getTag())) {
            return;
        }
        switch (item.id) {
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
            case UNREAD_FIRST: {
                boolean enabled = !UnreadFirstSettings.isEnabled();
                ((TextCheckCell) view).setChecked(enabled);
                UnreadFirstSettings.setEnabled(enabled);
                break;
            }
            case HIDE_ALL_TAB:
                WegramChatPreferences.setHideAllTab(currentAccount, !WegramChatPreferences.hideAllTab(currentAccount));
                break;
            case HIDE_FOLDER_TABS:
                WegramChatPreferences.setHideFolderTabs(currentAccount, !WegramChatPreferences.hideFolderTabs(currentAccount));
                break;
            case DISABLE_NEXT_CHANNEL:
                WegramChatPreferences.setNextChannelDisabled(!WegramChatPreferences.isNextChannelDisabled());
                break;
            case TEXT_LINK_PREVIEW:
                WegramChatPreferences.setLinkPreviewEnabled(!WegramChatPreferences.isLinkPreviewEnabled());
                break;
            case HIDE_OWN_BIRTHDAY:
                WegramDisplayPreferences.setHideOwnBirthdayPrompt(!WegramDisplayPreferences.hideOwnBirthdayPrompt());
                break;
            case HIDE_OTHER_BIRTHDAYS:
                WegramDisplayPreferences.setHideOthersBirthdayReminder(!WegramDisplayPreferences.hideOthersBirthdayReminder());
                break;
            case NOTIFY_ALL:
            case NOTIFY_SELECTED:
                NotificationsController.setAccountNotificationScope(item.id == NOTIFY_ALL);
                break;
            case INPUT_EDIT_MENU:
                presentFragment(new WegramInputEditMenuActivity(currentAccount));
                return;
            case MESSAGE_MENU:
                presentFragment(new WegramMessageMenuActivity(currentAccount));
                return;
            default:
                return;
        }
        refreshSettings(true);
    }

    @Override
    protected boolean onLongClick(UItem item, View view, int position, float x, float y) {
        return false;
    }
}
