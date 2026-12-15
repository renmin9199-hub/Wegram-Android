/* SPDX-License-Identifier: GPL-2.0-or-later */

package org.telegram.ui;

import static org.telegram.messenger.AndroidUtilities.dp;
import static org.telegram.messenger.LocaleController.getString;

import android.content.Context;
import android.graphics.Color;
import android.graphics.drawable.BitmapDrawable;
import android.graphics.drawable.RippleDrawable;
import android.text.TextUtils;
import android.view.Gravity;
import android.view.View;
import android.widget.Button;
import android.widget.FrameLayout;
import android.widget.TextView;

import androidx.recyclerview.widget.RecyclerView;

import org.telegram.messenger.BackgroundConnectionPolicy;
import org.telegram.messenger.ImageLoader;
import org.telegram.messenger.LocaleController;
import org.telegram.messenger.NotificationCenter;
import org.telegram.messenger.R;
import org.telegram.messenger.UserConfig;
import org.telegram.messenger.UserObject;
import org.telegram.tgnet.TLRPC;
import org.telegram.ui.ActionBar.AlertDialog;
import org.telegram.ui.ActionBar.BaseFragment;
import org.telegram.ui.ActionBar.Theme;
import org.telegram.ui.ActionBar.ThemeBind;
import org.telegram.ui.Components.AvatarDrawable;
import org.telegram.ui.Components.BackupImageView;
import org.telegram.ui.Components.BulletinFactory;
import org.telegram.ui.Components.LayoutHelper;
import org.telegram.ui.Components.RecyclerListView;
import org.telegram.ui.Components.Switch;
import org.telegram.ui.Components.UItem;
import org.telegram.ui.Components.UniversalAdapter;
import org.telegram.ui.Components.UniversalFragment;
import org.telegram.ui.Components.UniversalRecyclerView;
import org.telegram.utils.localization.WegramStrings;

import java.util.ArrayList;
import java.util.Collections;

public final class SleepingAccountsActivity extends UniversalFragment implements NotificationCenter.NotificationCenterDelegate {
    private static final int ADD_ACCOUNT = UserConfig.MAX_ACCOUNT_COUNT;

    SleepingAccountsActivity(int account) {
        setCurrentAccount(account);
    }

    static ArrayList<Integer> getAccounts(boolean connectionEnabled, int excludedAccount) {
        final ArrayList<Integer> accounts = new ArrayList<>();
        for (int account : UserConfig.getActivatedAccounts()) {
            if (account != excludedAccount && BackgroundConnectionPolicy.isConnectionEnabled(account) == connectionEnabled) {
                accounts.add(account);
            }
        }
        Collections.sort(accounts, (a, b) -> Long.compare(
                UserConfig.getAccountForDisplay(a).loginTime, UserConfig.getAccountForDisplay(b).loginTime));
        return accounts;
    }

    static void addAccount(BaseFragment fragment) {
        final int available = UserConfig.getFirstAvailableAccount();
        if (available >= 0) {
            fragment.presentFragment(new LoginActivity(available));
        } else {
            BulletinFactory.of(fragment).createErrorBulletin(WegramUi.text(fragment.getContext(), R.string.WgAccountSlotLimit)).show();
        }
    }

    static void showChangeError(BaseFragment fragment, BackgroundConnectionPolicy.ChangeResult result) {
        final int message = result == BackgroundConnectionPolicy.ChangeResult.LIMIT_REACHED
                ? R.string.WgBackgroundConnectionLimit : R.string.WgBackgroundConnectionSaveError;
        BulletinFactory.of(fragment).createErrorBulletin(WegramUi.text(fragment.getContext(), message)).show();
    }

    static TextView createSleepButton(Context context, Theme.ResourcesProvider resourcesProvider) {
        TextView button = new TextView(context) {
            @Override
            public CharSequence getAccessibilityClassName() {
                return Button.class.getName();
            }
        };
        button.setText(WegramUi.text(context, R.string.WgMoveAccountToSleep));
        button.setTextSize(14);
        button.setGravity(Gravity.CENTER);
        button.setMinWidth(dp(48));
        button.setMaxWidth(dp(128));
        button.setSingleLine(true);
        button.setEllipsize(TextUtils.TruncateAt.END);
        button.setFocusable(true);
        final int accent = Theme.key_windowBackgroundWhiteBlueText;
        final RippleDrawable background = (RippleDrawable) Theme.createSimpleSelectorRoundRectDrawable(dp(16),
                Theme.multAlpha(Theme.getColor(accent, resourcesProvider), 0.14f),
                Theme.getColor(Theme.key_listSelector, resourcesProvider), Color.WHITE);
        // Inset the visible pill while keeping the row-height touch target.
        background.setPaddingMode(RippleDrawable.PADDING_MODE_STACK);
        background.setLayerInset(0, 0, dp(8), 0, dp(8));
        background.setLayerInset(1, 0, dp(8), 0, dp(8));
        ThemeBind.textColor(button, accent, resourcesProvider);
        ThemeBind.selectorBackground(button, background, ThemeBind.multAlpha(accent, 0.14f),
                ThemeBind.of(Theme.key_listSelector), resourcesProvider);
        button.setPadding(dp(10), 0, dp(10), 0);
        return button;
    }

    static void confirmSleep(BaseFragment fragment, int account, TLRPC.User user) {
        final Context context = fragment.getContext();
        if (context == null || fragment.isFinished || fragment.isPaused()
                || user == null || !matchesAccount(account, user.id)
                || !BackgroundConnectionPolicy.isConnectionEnabled(account)) {
            return;
        }
        final long userId = user.id;
        final CharSequence title = WegramUi.text(context, R.string.WgMoveAccountToSleep);
        final CharSequence hint = WegramUi.text(context, R.string.WgSleepingAccountsHint);
        fragment.showDialog(new AlertDialog.Builder(context, fragment.getResourceProvider())
                .setTitle(title)
                .setMessage(TextUtils.concat(UserObject.getUserName(user), "\n\n", hint))
                .setNegativeButton(getString(R.string.Cancel), null)
                .setPositiveButton(title, (dialog, which) -> {
                    if (fragment.isFinished || fragment.isPaused() || !matchesAccount(account, userId)
                            || !BackgroundConnectionPolicy.isConnectionEnabled(account)) {
                        return;
                    }
                    BackgroundConnectionPolicy.setConnectionEnabledAsync(account, userId, false, result -> {
                        if (!fragment.isFinished && !fragment.isPaused() && result != BackgroundConnectionPolicy.ChangeResult.APPLIED) {
                            showChangeError(fragment, result);
                        }
                    });
                }).create());
    }

    @Override
    public boolean onFragmentCreate() {
        if (!super.onFragmentCreate()) {
            return false;
        }
        NotificationCenter.getGlobalInstance().addWeakObserver(this, NotificationCenter.backgroundConnectionPolicyChanged);
        return true;
    }

    @Override
    public void onFragmentDestroy() {
        NotificationCenter.getGlobalInstance().removeObserver(this, NotificationCenter.backgroundConnectionPolicyChanged);
        super.onFragmentDestroy();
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
        final View view = super.createView(context);
        listView.adapter.setApplyBackground(false);
        listView.setSections();
        listView.setSectionsDrawBackground(true);
        return view;
    }

    @Override
    public void onResume() {
        super.onResume();
        if (listView != null) {
            listView.adapter.update(false);
        }
    }

    @Override
    public void didReceivedNotification(int id, int account, Object... args) {
        if (id == NotificationCenter.backgroundConnectionPolicyChanged && listView != null && !isPaused) {
            listView.adapter.update(true);
        }
    }

    @Override
    protected CharSequence getTitle() {
        return WegramUi.text(getContext(), R.string.WgManageAccounts);
    }

    @Override
    protected void fillItems(ArrayList<UItem> items, UniversalAdapter adapter) {
        final ArrayList<UItem> accounts = new ArrayList<>();
        int enabledCount = 0;
        for (int account : UserConfig.getActivatedAccounts()) {
            final UserConfig config = UserConfig.getAccountForDisplay(account);
            final TLRPC.User user = config.getCurrentUser();
            if (user != null) {
                final boolean enabled = BackgroundConnectionPolicy.isConnectionEnabled(account);
                accounts.add(AccountRow.Factory.of(account, config.loginTime, user, enabled, this));
                if (enabled) {
                    enabledCount++;
                }
            }
        }
        accounts.sort((a, b) -> a.checked != b.checked
                ? Boolean.compare(b.checked, a.checked)
                : Integer.compare(a.intValue, b.intValue));
        final Context localized = WegramStrings.contextForLanguage(getContext());
        final int limit = BackgroundConnectionPolicy.MAX_BACKGROUND_CONNECTIONS;
        items.add(UItem.asHeader(localized.getString(R.string.WgManageAccountsBackgroundCount, enabledCount, limit)));
        items.addAll(accounts);
        items.add(UItem.asShadow(localized.getString(R.string.WgManageAccountsHint, limit)));
        items.add(UItem.asButton(ADD_ACCOUNT, R.drawable.outline_add_account, getString(R.string.AddAccount)).accent());
        items.add(UItem.asShadow(null));
    }

    @Override
    protected void onClick(UItem item, View view, int position, float x, float y) {
        if (item.id == ADD_ACCOUNT) {
            addAccount(this);
        } else if (view instanceof AccountRow && LaunchActivity.instance != null) {
            final AccountRow row = (AccountRow) view;
            if (row.account == item.id && row.userId == item.longValue
                    && row.account != UserConfig.selectedAccount && matchesAccount(row.account, row.userId)) {
                LaunchActivity.instance.switchToAccount(row.account, true);
            }
        }
    }

    @Override
    protected boolean onLongClick(UItem item, View view, int position, float x, float y) {
        return false;
    }

    private static boolean matchesAccount(int account, long userId) {
        return userId != 0 && UserConfig.isAccountActivated(account)
                && UserConfig.getAccountForDisplay(account).getClientUserId() == userId;
    }

    private void toggleConnection(int account, long userId, boolean displayedState) {
        if (isFinished || isPaused() || !matchesAccount(account, userId)) {
            return;
        }
        final boolean current = BackgroundConnectionPolicy.isConnectionEnabled(account);
        if (displayedState != current) {
            if (listView != null) {
                listView.adapter.update(true);
            }
            return;
        }
        // Keep displaying the saved state while the shared policy serializes and deduplicates writes.
        // Its notification refreshes both the order and count after a successful change.
        BackgroundConnectionPolicy.setConnectionEnabledAsync(account, userId, !current, result -> {
            if (result != BackgroundConnectionPolicy.ChangeResult.APPLIED && !isFinished && !isPaused()
                    && matchesAccount(account, userId)) {
                showChangeError(this, result);
            }
        });
    }

    // Preview existing avatars without asking a sleeping account's FileLoader to fetch them.
    public static void bindLocalAvatar(BackupImageView view, AvatarDrawable fallback, TLRPC.User user) {
        if (user == null) {
            view.setImageDrawable(null);
            return;
        }
        fallback.setInfo(user.id, user.first_name, user.last_name);
        BitmapDrawable preview = null;
        if (user.photo != null) {
            preview = ImageLoader.getInstance().getImageFromMemory(user.photo.photo_small, null, "50_50");
            if (preview == null) {
                preview = user.photo.strippedBitmap;
                if (preview == null && user.photo.stripped_thumb != null && user.photo.stripped_thumb.length > 3) {
                    preview = new BitmapDrawable(view.getResources(),
                            ImageLoader.getStrippedPhotoBitmap(user.photo.stripped_thumb, "b"));
                    user.photo.strippedBitmap = preview;
                }
            }
        }
        if (preview == null || preview.getBitmap() == null || preview.getBitmap().isRecycled()) {
            view.setImageDrawable(fallback);
        } else {
            view.setImageBitmap(preview.getBitmap());
        }
    }

    private static final class AccountRow extends FrameLayout {
        private final BackupImageView avatar;
        private final AvatarDrawable fallback = new AvatarDrawable();
        private final TextView name;
        private final Switch connection;
        private SleepingAccountsActivity page;
        private int account;
        private long userId;

        AccountRow(Context context, Theme.ResourcesProvider resourcesProvider) {
            super(context);
            setLayoutParams(new RecyclerView.LayoutParams(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT));
            setMinimumHeight(dp(56));

            avatar = new BackupImageView(context);
            avatar.setRoundRadius(dp(18));
            addView(avatar, LayoutHelper.createFrameRelatively(36, 36, Gravity.START | Gravity.CENTER_VERTICAL, 16, 0, 0, 0));

            name = new TextView(context);
            name.setTextSize(16);
            name.setMaxLines(2);
            name.setEllipsize(TextUtils.TruncateAt.END);
            name.setGravity(Gravity.CENTER_VERTICAL | (LocaleController.isRTL ? Gravity.RIGHT : Gravity.LEFT));
            ThemeBind.textColor(name, Theme.key_windowBackgroundWhiteBlackText, resourcesProvider);
            addView(name, LayoutHelper.createFrameRelatively(
                    LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT, Gravity.START | Gravity.CENTER_VERTICAL, 64, 8, 72, 8));

            connection = new Switch(context, resourcesProvider) {
                @Override
                public void setPressed(boolean pressed) {
                    super.setPressed(pressed);
                    setDrawRipple(pressed);
                }
            };
            connection.setColors(Theme.key_switchTrack, Theme.key_switchTrackChecked,
                    Theme.key_windowBackgroundWhite, Theme.key_windowBackgroundWhite);
            connection.setFocusable(true);
            connection.setOnClickListener(view -> {
                if (page != null) {
                    page.toggleConnection(account, userId, connection.isChecked());
                }
            });
            addView(connection, LayoutHelper.createFrameRelatively(56, 56, Gravity.END | Gravity.CENTER_VERTICAL, 0, 0, 8, 0));
        }

        private void bind(UItem item) {
            final boolean sameAccount = page != null && account == item.id && userId == item.longValue;
            page = (SleepingAccountsActivity) item.object2;
            account = item.id;
            userId = item.longValue;
            name.setText(item.text);
            connection.setChecked(item.checked, sameAccount);
            connection.setContentDescription(getString(R.string.NotificationsServiceConnection) + ", " + item.text);
            bindLocalAvatar(avatar, fallback, (TLRPC.User) item.object);
        }

        public static class Factory extends UItem.UItemFactory<AccountRow> {
            static { setup(new Factory()); }

            static UItem of(int account, int loginTime, TLRPC.User user, boolean enabled, SleepingAccountsActivity page) {
                final UItem item = UItem.ofFactory(Factory.class);
                item.id = account;
                item.intValue = loginTime;
                item.longValue = user.id;
                item.text = UserObject.getUserName(user);
                item.object = user;
                item.object2 = page;
                item.checked = enabled;
                return item;
            }

            @Override
            public boolean equals(UItem a, UItem b) {
                return a.id == b.id && a.longValue == b.longValue;
            }

            @Override
            public boolean contentsEquals(UItem a, UItem b) {
                return a.itemEquals(b) && a.checked == b.checked;
            }

            @Override
            public AccountRow createView(Context context, RecyclerListView listView, int currentAccount, int classGuid,
                    Theme.ResourcesProvider resourcesProvider) {
                return new AccountRow(context, resourcesProvider);
            }

            @Override
            public void bindView(View view, UItem item, boolean divider, UniversalAdapter adapter, UniversalRecyclerView listView) {
                ((AccountRow) view).bind(item);
            }
        }
    }
}
