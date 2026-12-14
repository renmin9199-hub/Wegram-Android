package org.telegram.ui;

import android.content.Context;
import android.view.View;

import org.telegram.messenger.NotificationCenter;
import org.telegram.messenger.R;
import org.telegram.ui.Components.RecyclerListView;
import org.telegram.ui.Components.UItem;
import org.telegram.ui.Components.UniversalAdapter;
import org.telegram.ui.Components.UniversalFragment;

import java.util.ArrayList;

final class WegramMessageMenuActivity extends UniversalFragment implements NotificationCenter.NotificationCenterDelegate {
    private static final int MODE_ROW = 10000;
    private static final int RESTORE_ROW = 10003;

    WegramMessageMenuActivity(int account) {
        setCurrentAccount(account);
    }

    @Override
    public boolean onFragmentCreate() {
        if (!super.onFragmentCreate()) return false;
        NotificationCenter.getGlobalInstance().addObserver(this, NotificationCenter.reloadInterface);
        return true;
    }

    @Override
    public void onFragmentDestroy() {
        NotificationCenter.getGlobalInstance().removeObserver(this, NotificationCenter.reloadInterface);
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
        View view = super.createView(context);
        listView.adapter.setApplyBackground(false);
        listView.setSections();
        listView.setSectionsDrawBackground(true);
        listView.listenReorder((section, rows) -> {
            ArrayList<Integer> favorites = new ArrayList<>();
            for (UItem row : rows) favorites.add((Integer) row.object);
            WegramMenu.saveOrder(favorites);
        });
        listView.allowReorder(WegramMenu.mode() == WegramMenu.CUSTOM);
        return view;
    }

    @Override
    public void didReceivedNotification(int id, int account, Object... arguments) {
        if (id != NotificationCenter.reloadInterface || listView == null || getContext() == null) return;
        if (simpleActionBar != null) simpleActionBar.setTitle(getTitle());
        else if (actionBar != null) actionBar.setTitle(getTitle());
        if (listView.isReordering()) listView.adapter.reorderDone();
        listView.adapter.update(false);
    }

    @Override
    protected CharSequence getTitle() {
        return text(R.string.WgMenu);
    }

    private String text(int resource) {
        return WegramUi.text(getContext(), resource);
    }

    @Override
    protected void fillItems(ArrayList<UItem> items, UniversalAdapter adapter) {
        int mode = WegramMenu.mode();
        for (int id = WegramMenu.DEFAULT; id <= WegramMenu.CUSTOM; id++) {
            items.add(WegramSettingsCell.Factory.of(MODE_ROW + id, text(WegramMenu.modeLabel(id)), null, WegramSettingsCell.RADIO).setChecked(mode == id));
        }
        items.add(UItem.asShadow(WegramSettingsCell.scaledHint(getContext(), text(R.string.WgDeviceScope))));
        if (mode == WegramMenu.CUSTOM) {
            ArrayList<Integer> favorites = WegramMenu.order();
            items.add(UItem.asHeader(WegramSettingsCell.scaledHint(getContext(), text(R.string.WgMenuFavorites))));
            if (!favorites.isEmpty()) {
                adapter.reorderSectionStart();
                for (int id : favorites) addAction(items, id, true);
                adapter.reorderSectionEnd();
            }
            items.add(UItem.asShadow(WegramSettingsCell.scaledHint(getContext(), text(R.string.WgOrderHint))));
            items.add(UItem.asHeader(WegramSettingsCell.scaledHint(getContext(), text(R.string.WgMenuExtra))));
            for (int id : WegramMenu.catalog()) {
                if (!favorites.contains(id)) addAction(items, id, false);
            }
            items.add(UItem.asShadow(null));
        }
        items.add(WegramSettingsCell.Factory.of(RESTORE_ROW, text(R.string.WgMenuRestore), null, WegramSettingsCell.BUTTON));
        items.add(UItem.asShadow(null));
    }

    private void addAction(ArrayList<UItem> items, int id, boolean favorite) {
        UItem row = WegramSettingsCell.Factory.of(id, WegramMenu.actionLabel(getContext(), id), null, WegramSettingsCell.TOGGLE).setChecked(favorite);
        row.object = id;
        items.add(row);
    }

    @Override
    protected void onClick(UItem item, View view, int position, float x, float y) {
        if (listView.isReordering()) return;
        if (item.id == RESTORE_ROW) {
            WegramMenu.restoreDefaults();
        } else if (item.id >= MODE_ROW && item.id < MODE_ROW + 3) {
            WegramMenu.setMode(item.id - MODE_ROW);
        } else if (item.object instanceof Integer && WegramMenu.mode() == WegramMenu.CUSTOM) {
            ArrayList<Integer> favorites = WegramMenu.order();
            Integer action = (Integer) item.object;
            if (!favorites.remove(action)) favorites.add(action);
            WegramMenu.saveOrder(favorites);
        } else {
            return;
        }
        listView.allowReorder(WegramMenu.mode() == WegramMenu.CUSTOM);
        listView.adapter.update(true);
    }

    @Override
    protected boolean onLongClick(UItem item, View view, int position, float x, float y) {
        return false;
    }
}
