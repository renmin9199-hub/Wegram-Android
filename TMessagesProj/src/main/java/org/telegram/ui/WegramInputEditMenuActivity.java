package org.telegram.ui;

import static org.telegram.messenger.AndroidUtilities.dp;

import android.annotation.SuppressLint;
import android.content.Context;
import android.graphics.Canvas;
import android.graphics.PorterDuff;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.View;
import android.view.accessibility.AccessibilityNodeInfo;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.TextView;

import androidx.recyclerview.widget.RecyclerView;

import org.telegram.messenger.InputMenuPreferences;
import org.telegram.messenger.InputMenuPreferences.Action;
import org.telegram.messenger.LocaleController;
import org.telegram.messenger.NotificationCenter;
import org.telegram.messenger.R;
import org.telegram.ui.ActionBar.Theme;
import org.telegram.ui.ActionBar.ThemeBind;
import org.telegram.ui.Components.CheckBoxSquare;
import org.telegram.ui.Components.LayoutHelper;
import org.telegram.ui.Components.RecyclerListView;
import org.telegram.ui.Components.UItem;
import org.telegram.ui.Components.UniversalAdapter;
import org.telegram.ui.Components.UniversalFragment;
import org.telegram.ui.Components.UniversalRecyclerView;

import java.util.ArrayList;
import java.util.LinkedHashSet;

final class WegramInputEditMenuActivity extends UniversalFragment implements NotificationCenter.NotificationCenterDelegate {
    private static final int RESTORE_ROW = 10000;

    WegramInputEditMenuActivity(int account) {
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
            ArrayList<Action> order = new ArrayList<>(rows.size());
            for (UItem row : rows) {
                order.add((Action) row.object);
            }
            if (!InputMenuPreferences.save(order, InputMenuPreferences.load().favorites)) {
                listView.post(() -> {
                    if (!isFinished) listView.adapter.update(false);
                });
            }
        });
        listView.setReorderLongPressEnabled(false);
        listView.allowReorder(true);
        return view;
    }

    @Override
    public void didReceivedNotification(int id, int account, Object... args) {
        if (id != NotificationCenter.reloadInterface || listView == null || getContext() == null) return;
        if (simpleActionBar != null) simpleActionBar.setTitle(getTitle());
        else if (actionBar != null) actionBar.setTitle(getTitle());
        if (listView.isReordering()) listView.adapter.reorderDone();
        listView.adapter.update(false);
    }

    @Override
    protected CharSequence getTitle() {
        return text(R.string.WgInputEditMenu);
    }

    @Override
    protected void fillItems(ArrayList<UItem> items, UniversalAdapter adapter) {
        items.add(UItem.asShadow(WegramSettingsCell.scaledHint(getContext(),
                text(R.string.WgInputEditMenuInfo) + "\n" + text(R.string.WgDeviceScope))));
        InputMenuPreferences.Layout layout = InputMenuPreferences.load();
        adapter.reorderSectionStart();
        for (Action action : layout.order) {
            items.add(ActionCell.Factory.of(action, actionLabel(action), layout.favorites.contains(action)));
        }
        adapter.reorderSectionEnd();
        items.add(UItem.asShadow(null));
        items.add(WegramSettingsCell.Factory.of(RESTORE_ROW, text(R.string.WgMenuRestore), null, WegramSettingsCell.BUTTON));
        items.add(UItem.asShadow(null));
    }

    private String actionLabel(Action action) {
        if (action == Action.CUT || action == Action.PASTE_PLAIN || action == Action.CLEAR_FORMATTING || action == Action.UNDO) {
            return text(action.labelRes);
        }
        return LocaleController.getString(action.labelRes);
    }

    private String text(int key) {
        return WegramUi.text(getContext(), key);
    }

    @Override
    protected void onClick(UItem item, View view, int position, float x, float y) {
        if (listView.isReordering()) return;
        if (item.id == RESTORE_ROW) {
            InputMenuPreferences.reset();
        } else if (item.object instanceof Action && view instanceof ActionCell
                && ((ActionCell) view).boundAction == item.object) {
            Action action = (Action) item.object;
            InputMenuPreferences.Layout layout = InputMenuPreferences.load();
            LinkedHashSet<Action> favorites = new LinkedHashSet<>(layout.favorites);
            if (!favorites.remove(action)) favorites.add(action);
            InputMenuPreferences.save(layout.order, favorites);
        } else {
            return;
        }
        listView.adapter.update(true);
    }

    @Override
    protected boolean onLongClick(UItem item, View view, int position, float x, float y) {
        return false;
    }

    private static final class ActionCell extends LinearLayout {
        private final CheckBoxSquare checkbox;
        private final TextView label;
        private final ImageView dragHandle;
        private final Theme.ResourcesProvider theme;
        private Action boundAction;
        private boolean divider;

        ActionCell(Context context, Theme.ResourcesProvider theme) {
            super(context);
            this.theme = theme;
            setLayoutParams(new RecyclerView.LayoutParams(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT));
            setOrientation(HORIZONTAL);
            setGravity(Gravity.CENTER_VERTICAL);
            setPaddingRelative(dp(21), dp(4), dp(8), dp(4));
            setMinimumHeight(dp(50));
            setWillNotDraw(false);
            setImportantForAccessibility(IMPORTANT_FOR_ACCESSIBILITY_YES);

            checkbox = new CheckBoxSquare(context, false, theme);
            checkbox.setImportantForAccessibility(IMPORTANT_FOR_ACCESSIBILITY_NO);
            addView(checkbox, new LayoutParams(dp(18), dp(18)));

            label = new TextView(context);
            label.setTextSize(16);
            label.setGravity(Gravity.START | Gravity.CENTER_VERTICAL);
            label.setImportantForAccessibility(IMPORTANT_FOR_ACCESSIBILITY_NO);
            ThemeBind.textColor(label, Theme.key_windowBackgroundWhiteBlackText, theme);
            LayoutParams labelParams = new LayoutParams(0, LayoutParams.WRAP_CONTENT, 1f);
            labelParams.setMarginStart(dp(18));
            addView(label, labelParams);

            dragHandle = new ImageView(context);
            dragHandle.setImageResource(R.drawable.list_reorder);
            dragHandle.setScaleType(ImageView.ScaleType.CENTER);
            dragHandle.setImportantForAccessibility(IMPORTANT_FOR_ACCESSIBILITY_NO);
            ThemeBind.colorFilter(dragHandle, Theme.key_stickers_menu, theme, PorterDuff.Mode.MULTIPLY);
            addView(dragHandle, new LayoutParams(dp(48), dp(42)));
        }

        private void bind(UItem item, boolean hasDivider) {
            // ItemTouchHelper uses and clears the view tag during drag cleanup.
            boundAction = (Action) item.object;
            setLayoutDirection(LocaleController.isRTL ? LAYOUT_DIRECTION_RTL : LAYOUT_DIRECTION_LTR);
            checkbox.setChecked(item.checked, false);
            label.setText(item.text);
            divider = hasDivider;
            invalidate();
        }

        @Override
        protected void onDraw(Canvas canvas) {
            super.onDraw(canvas);
            if (divider) {
                boolean rtl = getLayoutDirection() == LAYOUT_DIRECTION_RTL;
                int inset = dp(57);
                canvas.drawLine(rtl ? 0 : inset, getHeight() - 1, getWidth() - (rtl ? inset : 0),
                        getHeight() - 1, Theme.getThemePaint(Theme.key_paint_divider, theme));
            }
        }

        @Override
        public void onInitializeAccessibilityNodeInfo(AccessibilityNodeInfo info) {
            super.onInitializeAccessibilityNodeInfo(info);
            info.setClassName("android.widget.CheckBox");
            info.setCheckable(true);
            info.setChecked(checkbox.isChecked());
            info.setText(label.getText());
        }

        private static final class Factory extends UItem.UItemFactory<ActionCell> {
            static { setup(new Factory()); }

            @SuppressLint("ClickableViewAccessibility")
            @Override
            public ActionCell createView(Context context, RecyclerListView listView, int account, int classGuid,
                                         Theme.ResourcesProvider theme) {
                ActionCell cell = new ActionCell(context, theme);
                if (listView instanceof UniversalRecyclerView) {
                    UniversalRecyclerView recycler = (UniversalRecyclerView) listView;
                    cell.dragHandle.setOnTouchListener((view, event) -> {
                        if (event.getActionMasked() != MotionEvent.ACTION_DOWN || !recycler.isReorderAllowed()
                                || recycler.itemTouchHelper == null) return false;
                        RecyclerView.ViewHolder holder = recycler.findContainingViewHolder(cell);
                        if (holder == null) return false;
                        recycler.itemTouchHelper.startDrag(holder);
                        return true;
                    });
                }
                return cell;
            }

            @Override
            public void bindView(View view, UItem item, boolean divider, UniversalAdapter adapter,
                                 UniversalRecyclerView listView) {
                ((ActionCell) view).bind(item, divider);
            }

            static UItem of(Action action, String text, boolean favorite) {
                UItem item = UItem.ofFactory(Factory.class);
                item.id = action.menuItemId;
                item.object = action;
                item.text = text;
                return item.setChecked(favorite);
            }
        }
    }
}
