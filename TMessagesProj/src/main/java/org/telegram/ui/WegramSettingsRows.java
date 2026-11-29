package org.telegram.ui;

import android.content.Context;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.FrameLayout;
import android.widget.TextView;

import androidx.recyclerview.widget.RecyclerView;

import org.telegram.messenger.LocaleController;
import org.telegram.ui.ActionBar.Theme;
import org.telegram.ui.ActionBar.ThemeBind;
import org.telegram.ui.Cells.DividerCell;
import org.telegram.ui.Cells.HeaderCell;
import org.telegram.ui.Cells.RadioCell;
import org.telegram.ui.Cells.TextCheckCell;
import org.telegram.ui.Cells.TextDetailSettingsCell;
import org.telegram.ui.Cells.TextInfoPrivacyCell;
import org.telegram.ui.Components.RecyclerListView;
import org.telegram.ui.Components.UItem;
import org.telegram.ui.Components.UniversalAdapter;
import org.telegram.ui.Components.UniversalRecyclerView;

import static org.telegram.messenger.AndroidUtilities.dp;

/** Native settings cells used in the WE settings list. */
final class WegramSettingsRows {
    static {
        UItem.UItemFactory.setup(new ToggleFactory());
        UItem.UItemFactory.setup(new RadioFactory());
        UItem.UItemFactory.setup(new DetailFactory());
        UItem.UItemFactory.setup(new HeaderFactory());
        UItem.UItemFactory.setup(new HintFactory());
        UItem.UItemFactory.setup(new DividerFactory());
    }

    private WegramSettingsRows() {}

    static UItem toggle(int id, CharSequence text, boolean checked) {
        return makeRow(ToggleFactory.class, id, text).setChecked(checked);
    }

    static UItem radio(int id, CharSequence text, boolean checked, boolean divider) {
        UItem item = makeRow(RadioFactory.class, id, text).setChecked(checked);
        item.intValue = divider ? 1 : 0;
        return item;
    }

    static UItem action(int id, CharSequence text, CharSequence detail) {
        UItem item = makeRow(DetailFactory.class, id, text);
        item.textValue = detail;
        return item;
    }

    static UItem header(CharSequence text) {
        return makeRow(HeaderFactory.class, 0, text);
    }

    static UItem hint(CharSequence text) {
        return makeRow(HintFactory.class, 0, text);
    }

    static UItem divider() {
        return UItem.ofFactory(DividerFactory.class);
    }

    private static UItem makeRow(Class<? extends UItem.UItemFactory<?>> factory, int id, CharSequence text) {
        UItem item = UItem.ofFactory(factory);
        item.id = id;
        item.text = text;
        return item;
    }

    private static <T extends View> T fullWidth(T cell) {
        cell.setLayoutParams(new RecyclerView.LayoutParams(
                ViewGroup.LayoutParams.MATCH_PARENT, ViewGroup.LayoutParams.WRAP_CONTENT));
        return cell;
    }

    private static final class ToggleFactory extends UItem.UItemFactory<TextCheckCell> {
        @Override
        public TextCheckCell createView(Context context, RecyclerListView listView, int account, int classGuid, Theme.ResourcesProvider theme) {
            TextCheckCell cell = new TextCheckCell(context, theme);
            cell.enableWrappingSettingTitle();
            return fullWidth(cell);
        }

        @Override
        public void bindView(View view, UItem item, boolean divider, UniversalAdapter adapter, UniversalRecyclerView listView) {
            TextCheckCell cell = (TextCheckCell) view;
            cell.setTag(item.id);
            cell.updateRTL();
            cell.setTextAndCheck(item.text, item.checked, false);
        }
    }

    private static final class RadioFactory extends UItem.UItemFactory<RadioCell> {
        @Override
        public RadioCell createView(Context context, RecyclerListView listView, int account, int classGuid, Theme.ResourcesProvider theme) {
            RadioCell cell = new RadioCell(context, theme);
            cell.enableWrappingSettingTitle();
            return fullWidth(cell);
        }

        @Override
        public void bindView(View view, UItem item, boolean divider, UniversalAdapter adapter, UniversalRecyclerView listView) {
            RadioCell cell = (RadioCell) view;
            cell.setTag(item.id);
            cell.updateWrappingSettingLayout();
            cell.setText(item.text, item.checked, item.intValue != 0);
        }
    }

    private static final class DetailFactory extends UItem.UItemFactory<DetailCell> {
        @Override
        public DetailCell createView(Context context, RecyclerListView listView, int account, int classGuid, Theme.ResourcesProvider theme) {
            return fullWidth(new DetailCell(context, theme));
        }

        @Override
        public void bindView(View view, UItem item, boolean divider, UniversalAdapter adapter, UniversalRecyclerView listView) {
            DetailCell cell = (DetailCell) view;
            cell.setTag(item.id);
            cell.setTextAndValue(item.text, item.textValue, false);
            int gravity = LocaleController.isRTL ? Gravity.RIGHT : Gravity.LEFT;
            cell.getTextView().setGravity(gravity);
            cell.getValueTextView().setGravity(gravity);
        }
    }

    private static final class HeaderFactory extends UItem.UItemFactory<HeaderCell> {
        @Override
        public HeaderCell createView(Context context, RecyclerListView listView, int account, int classGuid, Theme.ResourcesProvider theme) {
            HeaderCell cell = new HeaderCell(context, Theme.key_windowBackgroundWhiteBlueHeader, 21, 15, false, theme);
            TextView title = cell.getTextView();
            wrapText(title, 14);
            ViewGroup.LayoutParams params = title.getLayoutParams();
            params.height = ViewGroup.LayoutParams.WRAP_CONTENT;
            title.setLayoutParams(params);
            return fullWidth(cell);
        }

        @Override
        public void bindView(View view, UItem item, boolean divider, UniversalAdapter adapter, UniversalRecyclerView listView) {
            HeaderCell cell = (HeaderCell) view;
            cell.getTextView().setGravity((LocaleController.isRTL ? Gravity.RIGHT : Gravity.LEFT) | Gravity.CENTER_VERTICAL);
            cell.setText(item.text);
        }

        @Override
        public boolean isClickable() {
            return false;
        }
    }

    private static final class HintFactory extends UItem.UItemFactory<TextInfoPrivacyCell> {
        @Override
        public TextInfoPrivacyCell createView(Context context, RecyclerListView listView, int account, int classGuid, Theme.ResourcesProvider theme) {
            TextInfoPrivacyCell cell = new TextInfoPrivacyCell(context, 21, theme);
            cell.getTextView().setTextSize(TypedValue.COMPLEX_UNIT_SP, 14);
            cell.setTopPadding(4);
            cell.setBottomPadding(12);
            return fullWidth(cell);
        }

        @Override
        public void bindView(View view, UItem item, boolean divider, UniversalAdapter adapter, UniversalRecyclerView listView) {
            TextInfoPrivacyCell cell = (TextInfoPrivacyCell) view;
            cell.updateRTL();
            cell.setText(item.text);
        }

        @Override
        public boolean isClickable() {
            return false;
        }
    }

    private static final class DividerFactory extends UItem.UItemFactory<DividerCell> {
        @Override
        public DividerCell createView(Context context, RecyclerListView listView, int account, int classGuid, Theme.ResourcesProvider theme) {
            DividerCell cell = new DividerCell(context, theme);
            cell.setPadding(dp(21), dp(4), dp(21), dp(4));
            cell.setImportantForAccessibility(View.IMPORTANT_FOR_ACCESSIBILITY_NO);
            return fullWidth(cell);
        }

        @Override
        public void bindView(View view, UItem item, boolean divider, UniversalAdapter adapter, UniversalRecyclerView listView) {}

        @Override
        public boolean isClickable() {
            return false;
        }
    }

    private static void wrapText(TextView view, int sizeSp) {
        view.setTextSize(TypedValue.COMPLEX_UNIT_SP, sizeSp);
        view.setSingleLine(false);
        view.setMaxLines(Integer.MAX_VALUE);
        view.setEllipsize(null);
    }

    private static final class DetailCell extends TextDetailSettingsCell {
        DetailCell(Context context, Theme.ResourcesProvider theme) {
            super(context);
            setMinimumHeight(dp(64));
            setMultilineDetail(true);
            wrapText(getTextView(), 16);
            wrapText(getValueTextView(), 13);
            ThemeBind.textColor(getTextView(), Theme.key_windowBackgroundWhiteBlackText, theme);
            ThemeBind.textColor(getValueTextView(), Theme.key_windowBackgroundWhiteGrayText2, theme);
        }

        @Override
        protected void onMeasure(int widthMeasureSpec, int heightMeasureSpec) {
            TextView title = getTextView();
            FrameLayout.LayoutParams titleParams = (FrameLayout.LayoutParams) title.getLayoutParams();
            int availableWidth = Math.max(0, MeasureSpec.getSize(widthMeasureSpec)
                    - getPaddingLeft() - getPaddingRight() - titleParams.leftMargin - titleParams.rightMargin);
            title.measure(MeasureSpec.makeMeasureSpec(availableWidth, MeasureSpec.AT_MOST),
                    MeasureSpec.makeMeasureSpec(0, MeasureSpec.UNSPECIFIED));
            FrameLayout.LayoutParams detailParams = (FrameLayout.LayoutParams) getValueTextView().getLayoutParams();
            detailParams.topMargin = titleParams.topMargin + title.getMeasuredHeight() + dp(2);
            super.onMeasure(widthMeasureSpec, heightMeasureSpec);
        }
    }
}

