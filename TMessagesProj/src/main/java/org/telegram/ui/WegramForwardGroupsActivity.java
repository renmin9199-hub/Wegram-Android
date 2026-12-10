package org.telegram.ui;

import android.content.Context;
import android.graphics.PorterDuff;
import android.graphics.PorterDuffColorFilter;
import android.graphics.drawable.Drawable;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewGroup;
import android.widget.FrameLayout;

import androidx.core.content.ContextCompat;
import androidx.recyclerview.widget.DefaultItemAnimator;
import androidx.recyclerview.widget.ItemTouchHelper;
import androidx.recyclerview.widget.LinearLayoutManager;
import androidx.recyclerview.widget.RecyclerView;

import org.telegram.messenger.AndroidUtilities;
import org.telegram.messenger.LocaleController;
import org.telegram.messenger.NotificationCenter;
import org.telegram.messenger.R;
import org.telegram.ui.ActionBar.ActionBar;
import org.telegram.ui.ActionBar.BaseFragment;
import org.telegram.ui.ActionBar.Theme;
import org.telegram.ui.ActionBar.ThemeBind;
import org.telegram.ui.Cells.HeaderCell;
import org.telegram.ui.Cells.TextInfoPrivacyCell;
import org.telegram.ui.Components.BulletinFactory;
import org.telegram.ui.Components.CombinedDrawable;
import org.telegram.ui.Components.CubicBezierInterpolator;
import org.telegram.ui.Components.ItemOptions;
import org.telegram.ui.Components.LayoutHelper;
import org.telegram.ui.Components.RecyclerListView;
import org.telegram.utils.localization.WegramStrings;

import java.util.ArrayList;

public final class WegramForwardGroupsActivity extends BaseFragment implements NotificationCenter.NotificationCenterDelegate {
    private static final int HINT = 0;
    private static final int HEADER = 1;
    private static final int GROUP = 2;
    private static final int ADD = 3;
    private static final int SPACER = 4;
    private static final int FIRST_GROUP_POSITION = 2;

    private final ForwardGroupStore store;
    private final ArrayList<ForwardGroupStore.Group> groups = new ArrayList<>();
    private RecyclerListView listView;
    private GroupAdapter adapter;
    private ItemTouchHelper itemTouchHelper;
    private boolean dragging;
    private boolean orderChanged;

    public WegramForwardGroupsActivity(int account) {
        setCurrentAccount(account);
        store = new ForwardGroupStore(account);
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
        simpleActionBar.setBackButtonImage(parentLayout != null && parentLayout.isRightLayout()
                ? R.drawable.ic_ab_close : R.drawable.ic_ab_back);
        simpleActionBar.setTitle(text(R.string.WgMyTargetGroups));
        simpleActionBar.setActionBarMenuOnItemClick(new ActionBar.ActionBarMenuOnItemClick() {
            @Override
            public void onItemClick(int id) {
                if (id == -1) {
                    finishFragment();
                }
            }
        });

        FrameLayout content = new FrameLayout(context);
        ThemeBind.backgroundColor(content, Theme.key_windowBackgroundGray, getResourceProvider());
        listView = new RecyclerListView(context, getResourceProvider()) {
            @Override
            protected boolean shouldClipChildToSection(View child) {
                return !(child instanceof FiltersSetupActivity.FilterCell)
                        || ((FiltersSetupActivity.FilterCell) child).getDraggingProgress() <= 0;
            }
        };
        listView.setSections();
        listView.setClipChildren(false);
        listView.setSectionsDrawBackground(true);
        listView.setLayoutManager(new LinearLayoutManager(context, LinearLayoutManager.VERTICAL, false));
        listView.setVerticalScrollBarEnabled(false);
        DefaultItemAnimator animator = new DefaultItemAnimator();
        animator.setDurations(350);
        animator.setInterpolator(CubicBezierInterpolator.EASE_OUT_QUINT);
        animator.setDelayAnimations(false);
        animator.setSupportsChangeAnimations(false);
        listView.setItemAnimator(animator);
        content.addView(listView, LayoutHelper.createFrame(LayoutHelper.MATCH_PARENT, LayoutHelper.MATCH_PARENT));

        itemTouchHelper = new ItemTouchHelper(new GroupDragCallback());
        itemTouchHelper.attachToRecyclerView(listView);
        adapter = new GroupAdapter(context);
        listView.setAdapter(adapter);
        listView.setOnItemClickListener((view, position, x, y) -> {
            if (!canInteract() || dragging) {
                return;
            }
            if (position == FIRST_GROUP_POSITION + groups.size()) {
                openEditor(null);
            } else {
                ForwardGroupStore.Group group = groupAt(position);
                if (group != null) {
                    openEditor(group.id);
                }
            }
        });
        refreshRows();
        return fragmentView = content;
    }

    @Override
    public void onResume() {
        super.onResume();
        if (!store.isActive()) {
            finishFragment();
        } else {
            refreshRows();
        }
    }

    @Override
    public void onPause() {
        persistOrder();
        super.onPause();
    }

    @Override
    public void didReceivedNotification(int id, int account, Object... args) {
        if (id == NotificationCenter.appDidLogout && account == currentAccount) {
            finishFragment();
        } else if (id == NotificationCenter.reloadInterface) {
            refreshRows();
        }
    }

    private void refreshRows() {
        if (adapter == null || dragging || orderChanged || !store.isActive() || store.isWriting()) {
            return;
        }
        simpleActionBar.setTitle(text(R.string.WgMyTargetGroups));
        groups.clear();
        groups.addAll(store.list());
        if (listView.forcedSections == null) {
            listView.forcedSections = new ArrayList<>();
        } else {
            listView.forcedSections.clear();
        }
        listView.forcedSections.add(AndroidUtilities.pack(HEADER, FIRST_GROUP_POSITION + groups.size()));
        adapter.notifyDataSetChanged();
    }

    private void persistOrder() {
        if (!orderChanged) {
            return;
        }
        orderChanged = false;
        if (!store.isActive()) {
            return;
        }
        ArrayList<String> ids = new ArrayList<>(groups.size());
        for (ForwardGroupStore.Group group : groups) {
            ids.add(group.id);
        }
        store.reorder(ids, result -> {
            if (isFinished || result == ForwardGroupStore.WriteResult.STALE) {
                return;
            }
            if (result != ForwardGroupStore.WriteResult.SAVED && canInteract()) {
                BulletinFactory.of(this).createErrorBulletin(text(R.string.WgTargetGroupSaveError)).show();
            }
            refreshRows();
        });
    }

    private void openEditor(String id) {
        if (canInteract()) {
            presentFragment(new WegramForwardGroupEditActivity(currentAccount, id, null));
        }
    }

    private void showGroupOptions(FiltersSetupActivity.FilterCell cell) {
        if (!canInteract() || dragging) {
            return;
        }
        ForwardGroupStore.Group group = groupAt(listView.getChildAdapterPosition(cell));
        if (group == null) {
            return;
        }
        ItemOptions options = ItemOptions.makeOptions(this, cell)
                .add(R.drawable.msg_edit, LocaleController.getString(R.string.FilterEditItem), () -> openEditor(group.id))
                .add(R.drawable.msg_delete, LocaleController.getString(R.string.FilterDeleteItem), true, () -> {
                    if (canInteract()) {
                        WegramForwardGroupEditActivity.confirmDelete(this, store, group, this::refreshRows);
                    }
                });
        if (LocaleController.isRTL) {
            options.setGravity(Gravity.LEFT);
        }
        options.setScrimViewBackground(listView.getClipBackground(cell));
        options.show();
    }

    private ForwardGroupStore.Group groupAt(int position) {
        int index = position - FIRST_GROUP_POSITION;
        return index >= 0 && index < groups.size() ? groups.get(index) : null;
    }

    private boolean canInteract() {
        return !isFinished && !isPaused() && isLastFragment() && getParentActivity() != null
                && store.isActive() && !store.isWriting();
    }

    private String text(int id) {
        return WegramStrings.contextForLanguage(getContext()).getString(id);
    }

    private final class GroupAdapter extends RecyclerListView.SelectionAdapter {
        private final Context context;

        GroupAdapter(Context context) {
            this.context = context;
        }

        @Override
        public boolean isEnabled(RecyclerView.ViewHolder holder) {
            int type = holder.getItemViewType();
            return type == GROUP || type == ADD;
        }

        @Override
        public int getItemCount() {
            return FIRST_GROUP_POSITION + groups.size() + 2;
        }

        @Override
        public int getItemViewType(int position) {
            if (position < FIRST_GROUP_POSITION) {
                return position == 0 ? HINT : HEADER;
            }
            int addPosition = FIRST_GROUP_POSITION + groups.size();
            if (position < addPosition) {
                return GROUP;
            }
            return position == addPosition ? ADD : SPACER;
        }

        @Override
        public RecyclerView.ViewHolder onCreateViewHolder(ViewGroup parent, int viewType) {
            View view;
            switch (viewType) {
                case HINT:
                    view = new FiltersSetupActivity.HintInnerCell(context, R.raw.filters, text(R.string.WgTargetGroupManagementInfo));
                    break;
                case HEADER:
                    view = new HeaderCell(context);
                    break;
                case GROUP:
                    FiltersSetupActivity.FilterCell cell = new FiltersSetupActivity.FilterCell(context, getResourceProvider());
                    cell.setOnReorderButtonTouchListener((v, event) -> {
                        if (event.getActionMasked() == MotionEvent.ACTION_DOWN && groups.size() > 1 && canInteract()) {
                            itemTouchHelper.startDrag(listView.getChildViewHolder(cell));
                        }
                        return false;
                    });
                    cell.setOnOptionsClick(v -> showGroupOptions(cell));
                    view = cell;
                    break;
                case ADD:
                    view = new FiltersSetupActivity.TextCell(context);
                    break;
                default:
                    view = new TextInfoPrivacyCell(context);
                    break;
            }
            return new RecyclerListView.Holder(view);
        }

        @Override
        public void onBindViewHolder(RecyclerView.ViewHolder holder, int position) {
            switch (holder.getItemViewType()) {
                case HINT:
                    ((FiltersSetupActivity.HintInnerCell) holder.itemView).setText(text(R.string.WgTargetGroupManagementInfo));
                    break;
                case HEADER:
                    ((HeaderCell) holder.itemView).setText(text(R.string.WgMyTargetGroups));
                    break;
                case GROUP:
                    ((FiltersSetupActivity.FilterCell) holder.itemView).setLocalGroup(groups.get(position - FIRST_GROUP_POSITION).name, true);
                    break;
                case ADD:
                    Drawable circle = ContextCompat.getDrawable(context, R.drawable.poll_add_circle).mutate();
                    Drawable plus = ContextCompat.getDrawable(context, R.drawable.poll_add_plus).mutate();
                    circle.setColorFilter(new PorterDuffColorFilter(getThemedColor(Theme.key_switchTrackChecked), PorterDuff.Mode.MULTIPLY));
                    plus.setColorFilter(new PorterDuffColorFilter(getThemedColor(Theme.key_checkboxCheck), PorterDuff.Mode.MULTIPLY));
                    ((FiltersSetupActivity.TextCell) holder.itemView)
                            .setTextAndIcon(text(R.string.WgNewTargetGroup), new CombinedDrawable(circle, plus), false);
                    break;
                default:
                    TextInfoPrivacyCell spacer = (TextInfoPrivacyCell) holder.itemView;
                    spacer.setFixedSize(12);
                    break;
            }
        }
    }

    private final class GroupDragCallback extends ItemTouchHelper.Callback {
        @Override
        public boolean isLongPressDragEnabled() {
            return true;
        }

        @Override
        public int getMovementFlags(RecyclerView recyclerView, RecyclerView.ViewHolder holder) {
            if (holder.getItemViewType() != GROUP || groups.size() < 2 || !canInteract()) {
                return 0;
            }
            return makeMovementFlags(ItemTouchHelper.UP | ItemTouchHelper.DOWN, 0);
        }

        @Override
        public boolean onMove(RecyclerView recyclerView, RecyclerView.ViewHolder source, RecyclerView.ViewHolder target) {
            int from = source.getAdapterPosition();
            int to = target.getAdapterPosition();
            if (groupAt(from) == null || groupAt(to) == null || !canInteract()) {
                return false;
            }
            ForwardGroupStore.Group moved = groups.remove(from - FIRST_GROUP_POSITION);
            groups.add(to - FIRST_GROUP_POSITION, moved);
            adapter.notifyItemMoved(from, to);
            orderChanged = true;
            return true;
        }

        @Override
        public void onSelectedChanged(RecyclerView.ViewHolder holder, int actionState) {
            super.onSelectedChanged(holder, actionState);
            dragging = actionState == ItemTouchHelper.ACTION_STATE_DRAG;
            if (holder != null && dragging) {
                listView.cancelClickRunnables(false);
                holder.itemView.setPressed(true);
                holder.itemView.setTag(R.id.dragging, true);
                ((FiltersSetupActivity.FilterCell) holder.itemView).setDragging(true);
            } else if (actionState == ItemTouchHelper.ACTION_STATE_IDLE && orderChanged) {
                listView.post(WegramForwardGroupsActivity.this::persistOrder);
            }
        }

        @Override
        public void clearView(RecyclerView recyclerView, RecyclerView.ViewHolder holder) {
            super.clearView(recyclerView, holder);
            holder.itemView.setPressed(false);
            holder.itemView.setTag(R.id.dragging, null);
            if (holder.itemView instanceof FiltersSetupActivity.FilterCell) {
                ((FiltersSetupActivity.FilterCell) holder.itemView).setDragging(false);
            }
        }

        @Override
        public void onSwiped(RecyclerView.ViewHolder holder, int direction) {
        }
    }
}
