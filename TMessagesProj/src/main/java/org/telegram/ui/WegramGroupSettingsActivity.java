package org.telegram.ui;

import android.content.Context;
import android.view.View;

import org.telegram.messenger.NotificationCenter;
import org.telegram.messenger.R;
import org.telegram.messenger.UserConfig;
import org.telegram.messenger.WegramGroupPositionFreeze;
import org.telegram.ui.Components.BulletinFactory;
import org.telegram.ui.Components.RecyclerListView;
import org.telegram.ui.Components.UItem;
import org.telegram.ui.Components.UniversalAdapter;
import org.telegram.ui.Components.UniversalFragment;

import java.util.ArrayList;

final class WegramGroupSettingsActivity extends UniversalFragment {
    private static final int FREEZE_POSITION = 1;
    private final int filterId;
    private long owner;
    private long session;

    WegramGroupSettingsActivity(int account, int filterId) {
        setCurrentAccount(account);
        this.filterId = filterId;
    }

    @Override
    public boolean onFragmentCreate() {
        owner = getUserConfig().getClientUserId();
        session = getUserConfig().getLocalDataSession(owner);
        return isCurrentSession() && super.onFragmentCreate();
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
        listView.adapter.setApplyBackground(false);
        listView.setSections();
        listView.setSectionsDrawBackground(true);
        return view;
    }

    @Override
    protected CharSequence getTitle() {
        return WegramUi.text(getContext(), R.string.WgGroupSettings);
    }

    @Override
    protected void fillItems(ArrayList<UItem> items, UniversalAdapter adapter) {
        items.add(WegramSettingsRows.toggle(FREEZE_POSITION, WegramUi.text(getContext(), R.string.WgFreezeGroupPosition),
                WegramGroupPositionFreeze.isEnabled(currentAccount, filterId)).setEnabled(isCurrentSession()));
        items.add(UItem.asShadow(WegramUi.text(getContext(), R.string.WgFreezeGroupPositionHint)));
    }

    @Override
    protected void onClick(UItem item, View view, int position, float x, float y) {
        if (item.id != FREEZE_POSITION || isPaused() || !isCurrentSession()) {
            return;
        }
        boolean enabled = !WegramGroupPositionFreeze.isEnabled(currentAccount, filterId);
        if (WegramGroupPositionFreeze.setEnabled(currentAccount, filterId, owner, session, enabled)) {
            listView.adapter.update(false);
            getNotificationCenter().postNotificationName(NotificationCenter.dialogsNeedReload);
        } else {
            BulletinFactory.of(this).createErrorBulletin(WegramUi.text(getContext(), R.string.WgFreezeGroupPositionSaveFailed)).show();
        }
    }

    @Override
    protected boolean onLongClick(UItem item, View view, int position, float x, float y) {
        return false;
    }

    private boolean isCurrentSession() {
        return !isFinished && currentAccount == UserConfig.selectedAccount && owner != 0 && session != 0
                && getUserConfig().getLocalDataSession(owner) == session;
    }
}
