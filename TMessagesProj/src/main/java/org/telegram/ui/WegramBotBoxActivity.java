/* SPDX-License-Identifier: GPL-2.0-or-later */
/*
 * Wegram project contribution: the Bot Box service list.
 * See COPYRIGHT.md in the repository root for provenance and rights-holder status.
 */

package org.telegram.ui;

import android.content.Context;
import android.view.View;

import androidx.core.os.ConfigurationCompat;

import org.telegram.messenger.LocaleController;
import org.telegram.messenger.NotificationCenter;
import org.telegram.messenger.R;
import org.telegram.messenger.UserConfig;
import org.telegram.ui.Components.RecyclerListView;
import org.telegram.ui.Components.UItem;
import org.telegram.ui.Components.UniversalAdapter;
import org.telegram.ui.Components.UniversalFragment;
import org.telegram.utils.localization.WegramStrings;

import java.util.ArrayList;
import java.util.Locale;

/** The public service directory for the active account. */
final class WegramBotBoxActivity extends UniversalFragment implements NotificationCenter.NotificationCenterDelegate {
    private static final int RETRY = 1;

    private long owner;
    private long loginTime;
    private String sessionId;
    private long loadGeneration;
    // Distinct bindings prevent a view still showing an older row from opening a new service.
    private int nextServiceRow = RETRY + 1;

    private WegramServiceDirectory.Snapshot directory;
    private WegramServiceDirectoryStore.Request request;
    private boolean loadFailed;

    WegramBotBoxActivity(int account) {
        setCurrentAccount(account);
    }

    @Override
    public boolean onFragmentCreate() {
        UserConfig config = getUserConfig();
        if (UserConfig.selectedAccount != currentAccount || !config.isClientActivated()
                || !super.onFragmentCreate()) {
            return false;
        }
        owner = config.getClientUserId();
        loginTime = config.loginTime;
        sessionId = config.getNotificationSessionId();
        NotificationCenter.getGlobalInstance().addObserver(this, NotificationCenter.reloadInterface);
        return true;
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
    public void onResume() {
        super.onResume();
        if (!hasFreshDirectory()) {
            loadDirectory();
        }
    }

    @Override
    public void onPause() {
        cancelLoad();
        ChelpEntry.cancel(this);
        super.onPause();
    }

    @Override
    public void onFragmentDestroy() {
        cancelLoad();
        ChelpEntry.cancel(this);
        NotificationCenter.getGlobalInstance().removeObserver(this, NotificationCenter.reloadInterface);
        super.onFragmentDestroy();
    }

    @Override
    public void didReceivedNotification(int id, int account, Object... args) {
        if (id == NotificationCenter.reloadInterface) {
            if (simpleActionBar != null) {
                simpleActionBar.setTitle(getTitle());
            } else if (actionBar != null) {
                actionBar.setTitle(getTitle());
            }
            updateRows();
        }
    }

    @Override
    protected CharSequence getTitle() {
        return text(R.string.WgBotBox);
    }

    @Override
    protected void fillItems(ArrayList<UItem> items, UniversalAdapter adapter) {
        if (!hasFreshDirectory()) {
            if (loadFailed || directory != null) {
                items.add(UItem.asShadow(text(R.string.WgServiceDirectoryUnavailable)));
                items.add(UItem.asButton(RETRY, LocaleController.getString(R.string.Retry)).accent());
                items.add(UItem.asShadow(null));
            } else {
                items.add(UItem.asShadow(LocaleController.getString(R.string.Loading)));
            }
            return;
        }
        if (directory.enabledServices.isEmpty()) {
            items.add(UItem.asShadow(text(R.string.WgServiceDirectoryEmpty)));
            return;
        }
        Locale locale = ConfigurationCompat.getLocales(WegramStrings.contextForLanguage(getContext())
                .getResources().getConfiguration()).get(0);
        boolean chinese = locale != null && "zh".equals(locale.getLanguage());
        for (WegramServiceDirectory.Service service : directory.enabledServices) {
            UItem row = WegramSettingsRows.action(nextServiceRow++, chinese ? service.nameZh : service.nameEn,
                    chinese ? service.descriptionZh : service.descriptionEn);
            row.object = service;
            items.add(row);
        }
        items.add(UItem.asShadow(null));
    }

    @Override
    protected void onClick(UItem item, View view, int position, float x, float y) {
        if (!isCurrentSession()) {
            return;
        }
        if (item.id == RETRY) {
            loadDirectory();
        } else if (item.object instanceof WegramServiceDirectory.Service && Integer.valueOf(item.id).equals(view.getTag())) {
            WegramServiceDirectory.Service service = (WegramServiceDirectory.Service) item.object;
            if (hasFreshDirectory() && WegramServiceDirectoryStore.isCurrent(directory, service)) {
                ChelpEntry.openService(this, directory, service);
            } else {
                loadDirectory();
            }
        }
    }

    @Override
    protected boolean onLongClick(UItem item, View view, int position, float x, float y) {
        return false;
    }

    private void loadDirectory() {
        if (request != null || !isCurrentSession()) {
            return;
        }
        directory = null;
        loadFailed = false;
        updateRows();
        long generation = ++loadGeneration;
        request = WegramServiceDirectoryStore.loadWithPreview(cached -> {
            if (generation == loadGeneration && isCurrentSession()) {
                directory = cached;
                updateRows();
            }
        }, snapshot -> {
            if (generation != loadGeneration) {
                return;
            }
            request = null;
            if (!isCurrentSession()) {
                return;
            }
            if (snapshot != null && snapshot == directory && hasFreshDirectory()) return;
            directory = snapshot;
            loadFailed = !hasFreshDirectory();
            updateRows();
        });
    }

    private void cancelLoad() {
        loadGeneration++;
        if (request != null) {
            request.cancel();
            request = null;
        }
    }

    private boolean hasFreshDirectory() {
        return directory != null && directory.isFresh(System.currentTimeMillis() / 1000);
    }

    private boolean isCurrentSession() {
        if (isFinished || isPaused() || currentAccount != UserConfig.selectedAccount || owner == 0) {
            return false;
        }
        UserConfig config = getUserConfig();
        return config.isClientActivated() && owner == config.getClientUserId()
                && loginTime == config.loginTime && sessionId.equals(config.getNotificationSessionId());
    }

    private void updateRows() {
        if (listView != null) {
            listView.adapter.update(false);
        }
    }

    private String text(int resource) {
        return WegramStrings.getString(getContext(), resource);
    }
}
