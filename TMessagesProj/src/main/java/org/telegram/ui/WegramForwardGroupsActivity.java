package org.telegram.ui;

import android.text.TextUtils;
import android.view.View;

import org.telegram.messenger.LocaleController;
import org.telegram.messenger.MessagesStorage.TopicKey;
import org.telegram.messenger.NotificationCenter;
import org.telegram.messenger.R;
import org.telegram.ui.ActionBar.AlertDialog;
import org.telegram.ui.Components.Bulletin;
import org.telegram.ui.Components.BulletinFactory;
import org.telegram.ui.Components.UItem;
import org.telegram.ui.Components.UniversalAdapter;
import org.telegram.ui.Components.UniversalFragment;
import org.telegram.utils.localization.WegramStrings;

import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.List;
import java.util.Map;
import java.util.UUID;

public final class WegramForwardGroupsActivity extends UniversalFragment implements NotificationCenter.NotificationCenterDelegate {
    private static final int ADD_GROUP = 1;

    private final ForwardGroupStore store;
    private final Map<String, Integer> rowIds = new HashMap<>();
    private int nextRowId = ADD_GROUP + 1;
    private String initialGroupId;
    private int pendingFeedback;
    private boolean pendingError;

    public WegramForwardGroupsActivity(int account) {
        this(account, null);
    }

    public WegramForwardGroupsActivity(int account, String initialGroupId) {
        setCurrentAccount(account);
        store = new ForwardGroupStore(account);
        this.initialGroupId = initialGroupId;
    }

    @Override
    public boolean onFragmentCreate() {
        if (!store.isActive() || !super.onFragmentCreate()) {
            return false;
        }
        NotificationCenter.getGlobalInstance().addObserver(this, NotificationCenter.reloadInterface);
        getNotificationCenter().addObserver(this, NotificationCenter.appDidLogout);
        return true;
    }

    @Override
    public void onFragmentDestroy() {
        NotificationCenter.getGlobalInstance().removeObserver(this, NotificationCenter.reloadInterface);
        getNotificationCenter().removeObserver(this, NotificationCenter.appDidLogout);
        super.onFragmentDestroy();
    }

    @Override
    public void onResume() {
        super.onResume();
        if (!store.isActive()) {
            finishFragment();
            return;
        }
        refreshRows();
    }

    @Override
    public void onBecomeFullyVisible() {
        super.onBecomeFullyVisible();
        showPendingFeedback();
        if (initialGroupId != null && listView != null) {
            listView.post(() -> {
                if (canInteract() && initialGroupId != null) {
                    final String groupId = initialGroupId;
                    initialGroupId = null;
                    showGroup(groupId);
                }
            });
        }
    }

    @Override
    public void didReceivedNotification(int id, int account, Object... args) {
        if (id == NotificationCenter.appDidLogout && account == currentAccount) {
            finishFragment();
        } else if (id == NotificationCenter.reloadInterface) {
            refreshRows();
        }
    }

    @Override
    protected CharSequence getTitle() {
        return text(R.string.WgMyTargetGroups);
    }

    @Override
    protected void fillItems(ArrayList<UItem> items, UniversalAdapter adapter) {
        if (!store.isActive()) {
            return;
        }
        List<ForwardGroupStore.Group> groups = store.list();
        items.add(UItem.asButton(ADD_GROUP, R.drawable.msg_add, text(R.string.WgNewTargetGroup)).accent());
        items.add(UItem.asShadow(text(groups.isEmpty() ? R.string.WgTargetGroupSelectionHint : R.string.WgTargetGroupManagementInfo)));
        for (ForwardGroupStore.Group group : groups) {
            int rowId = rowIds.computeIfAbsent(group.id, unused -> nextRowId++);
            UItem item = WegramSettingsRows.action(rowId, group.name, text(R.string.WgTargetGroupCount, group.targets.size()));
            item.object = group.id;
            items.add(item);
        }
        if (!groups.isEmpty()) {
            items.add(UItem.asShadow(null));
        }
    }

    @Override
    protected void onClick(UItem item, View view, int position, float x, float y) {
        if (!canInteract()) {
            return;
        }
        if (item.id == ADD_GROUP) {
            createGroup();
        } else if (item.object instanceof String && Integer.valueOf(item.id).equals(view.getTag())) {
            showGroup((String) item.object);
        }
    }

    @Override
    protected boolean onLongClick(UItem item, View view, int position, float x, float y) {
        if (!canInteract() || !(item.object instanceof String) || !Integer.valueOf(item.id).equals(view.getTag())) {
            return false;
        }
        showGroup((String) item.object);
        return true;
    }

    private void createGroup() {
        WegramUi.input(this, R.string.WgGroupName, R.string.WgTargetGroupSelectionHint, "", false, name -> {
            if (!canInteract()) {
                return true;
            }
            if (hasNameConflict(null, name)) {
                return false;
            }
            final String id = UUID.randomUUID().toString();
            listView.post(() -> {
                if (canInteract()) {
                    DialogsActivity.editGroupTargets(this, Collections.emptyList(), selected -> saveMembers(id, name, selected));
                }
            });
            return true;
        });
    }

    private void showGroup(String id) {
        if (!canInteract()) {
            return;
        }
        ForwardGroupStore.Group group = store.get(id);
        if (group == null) {
            return;
        }
        final ArrayList<String> names = new ArrayList<>(group.targets.size());
        for (TopicKey target : group.targets) {
            names.add(ForwardGroupStore.title(currentAccount, target));
        }
        final CharSequence[] actions = {
                LocaleController.getString(R.string.Rename),
                text(R.string.WgEditGroup),
                LocaleController.getString(R.string.Delete)
        };
        showDialog(new AlertDialog.Builder(getParentActivity(), getResourceProvider())
                .setTitle(group.name)
                .setMessage(names.isEmpty() ? text(R.string.WgTargetGroupCount, 0) : TextUtils.join("\n", names))
                .setItems(actions, (dialog, which) -> {
                    if (!canInteract()) {
                        return;
                    }
                    ForwardGroupStore.Group current = store.get(id);
                    if (current == null) {
                        return;
                    }
                    if (which == 0) {
                        renameGroup(current);
                    } else if (which == 1) {
                        DialogsActivity.editGroupTargets(this, current.targets, selected -> saveMembers(id, null, selected));
                    } else if (which == 2) {
                        confirmDelete(current);
                    }
                }).create());
    }

    private void renameGroup(ForwardGroupStore.Group group) {
        WegramUi.input(this, R.string.WgGroupName, 0, group.name, false, name -> {
            if (!canInteract()) {
                return true;
            }
            ForwardGroupStore.Group current = store.get(group.id);
            if (current == null) {
                return true;
            }
            if (hasNameConflict(group.id, name)) {
                return false;
            }
            reportSave(store.save(group.id, name, current.targets));
            return true;
        });
    }

    private void saveMembers(String id, String newName, List<TopicKey> targets) {
        if (isFinished || !store.isActive()) {
            return;
        }
        if (newName != null) {
            reportSave(store.save(id, newName, targets));
        } else {
            ForwardGroupStore.Group current = store.get(id);
            if (current != null) {
                reportSave(store.save(id, current.name, targets));
            }
        }
    }

    private boolean hasNameConflict(String id, String name) {
        for (ForwardGroupStore.Group group : store.list()) {
            if (!group.id.equals(id) && group.name.equalsIgnoreCase(name)) {
                return true;
            }
        }
        return false;
    }

    private void confirmDelete(ForwardGroupStore.Group group) {
        showDialog(new AlertDialog.Builder(getParentActivity(), getResourceProvider())
                .setTitle(LocaleController.getString(R.string.Delete))
                .setMessage(text(R.string.WgTargetGroupDeleteConfirm, group.name))
                .setNegativeButton(LocaleController.getString(R.string.Cancel), null)
                .setPositiveButton(LocaleController.getString(R.string.Delete), (dialog, which) -> {
                    if (canInteract()) {
                        boolean removed = store.remove(group.id);
                        report(removed ? R.string.WgTargetGroupDeleted : R.string.WgTargetGroupDeleteError, !removed);
                    }
                }).create());
    }

    private void reportSave(boolean saved) {
        report(saved ? R.string.WgTargetGroupSaved : R.string.WgTargetGroupSaveError, !saved);
    }

    private void report(int resource, boolean error) {
        pendingFeedback = resource;
        pendingError = error;
        if (canInteract()) {
            refreshRows();
            showPendingFeedback();
        }
    }

    private void showPendingFeedback() {
        if (pendingFeedback == 0 || !canInteract()) {
            return;
        }
        final String message = text(pendingFeedback);
        BulletinFactory factory = BulletinFactory.of(this);
        Bulletin bulletin = pendingError ? factory.createErrorBulletin(message) : factory.createSimpleBulletin(R.raw.done, message);
        pendingFeedback = 0;
        bulletin.show();
    }

    private void refreshRows() {
        if (listView == null || getContext() == null) {
            return;
        }
        if (simpleActionBar != null) {
            simpleActionBar.setTitle(getTitle());
        } else if (actionBar != null) {
            actionBar.setTitle(getTitle());
        }
        listView.adapter.update(false);
    }

    private boolean canInteract() {
        return !isFinished && !isPaused() && isLastFragment() && getParentActivity() != null && store.isActive();
    }

    private String text(int res, Object... args) {
        return WegramStrings.contextForLanguage(getContext()).getString(res, args);
    }
}
