package org.telegram.ui;

import android.content.Context;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.TextView;

import androidx.recyclerview.widget.RecyclerView;

import org.telegram.messenger.LocaleController;
import org.telegram.ui.ActionBar.Theme;
import org.telegram.ui.ActionBar.ThemeBind;
import org.telegram.ui.Cells.HeaderCell;
import org.telegram.ui.Cells.TextCheckCell;
import org.telegram.ui.Cells.TextDetailSettingsCell;
import org.telegram.ui.Cells.TextInfoPrivacyCell;
import org.telegram.ui.Components.IconBackgroundColors;
import org.telegram.ui.Components.LayoutHelper;
import org.telegram.ui.Components.RecyclerListView;
import org.telegram.ui.Components.UItem;
import org.telegram.ui.Components.UniversalAdapter;
import org.telegram.ui.Components.UniversalRecyclerView;
import org.telegram.ui.Components.glass.CrystalGlassSurface;

import static org.telegram.messenger.AndroidUtilities.dp;

/** Native settings cells used in the WE settings list. */
final class WegramSettingsRows {
    // Same leading column as the native Website row in SettingsActivity.SettingCell.
    private static final int ICON_INSET = 18;
    private static final int ICON_SIZE = 28;
    private static final int ICON_GLYPH_SIZE = 24;
    private static final int LABEL_INSET = ICON_INSET + ICON_SIZE + 18;
    private static final int LABEL_END_INSET = 20;

    static {
        UItem.UItemFactory.setup(new ToggleFactory());
        UItem.UItemFactory.setup(new DetailFactory());
        UItem.UItemFactory.setup(new IconToggleFactory());
        UItem.UItemFactory.setup(new IconActionFactory());
        UItem.UItemFactory.setup(new HeaderFactory());
        UItem.UItemFactory.setup(new HintFactory());
    }

    private WegramSettingsRows() {}

    static void useCrystalPageBackground(View root, RecyclerListView list, Theme.ResourcesProvider provider) {
        root.setBackground(CrystalGlassSurface.pageBackground(provider, Theme.key_windowBackgroundGray));
        list.setCrystalGlassSurfaceSections();
        if (list instanceof UniversalRecyclerView && Theme.isWegramCrystalGlass(provider)) {
            final UniversalRecyclerView rows = (UniversalRecyclerView) list;
            rows.adapter.setApplyBackground(false);
            if (!rows.hasSections()) {
                // These lists already separate their logical groups with their own shadow rows.
                rows.setSections(0, dp(16), false);
            }
        }
    }

    /** Native section decorations keep their own background on the other themes. */
    static void useCrystalNativeSettingsSurface(View root, RecyclerListView list, Theme.ResourcesProvider provider) {
        root.setBackground(CrystalGlassSurface.pageBackground(provider, -1));
        list.setCrystalGlassSurfaceSections();
    }

    static UItem toggle(int id, CharSequence text, boolean checked) {
        return makeRow(ToggleFactory.class, id, text).setChecked(checked);
    }

    static UItem toggle(int id, CharSequence text, boolean checked, IconBackgroundColors colors, int icon) {
        return withIcon(makeRow(IconToggleFactory.class, id, text), colors, icon).setChecked(checked);
    }

    static UItem action(int id, CharSequence text, CharSequence detail) {
        UItem item = makeRow(DetailFactory.class, id, text);
        item.textValue = detail;
        return item;
    }

    static UItem action(int id, CharSequence text, IconBackgroundColors colors, int icon) {
        return withIcon(makeRow(IconActionFactory.class, id, text), colors, icon);
    }

    static UItem header(CharSequence text) {
        return header(text, false);
    }

    static UItem header(CharSequence text, boolean compact) {
        UItem item = makeRow(HeaderFactory.class, 0, text);
        item.intValue = compact ? 19 : 25;
        return item;
    }

    static UItem hint(CharSequence text) {
        return makeRow(HintFactory.class, 0, text);
    }

    private static UItem makeRow(Class<? extends UItem.UItemFactory<?>> factory, int id, CharSequence text) {
        UItem item = UItem.ofFactory(factory);
        item.id = id;
        item.text = text;
        return item;
    }

    private static UItem withIcon(UItem item, IconBackgroundColors colors, int icon) {
        item.iconResId = icon;
        item.longValue = ((long) colors.bottom << 32) | (colors.top & 0xffffffffL);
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

    private static final class IconToggleFactory extends UItem.UItemFactory<IconToggleCell> {
        @Override
        public IconToggleCell createView(Context context, RecyclerListView listView, int account, int classGuid, Theme.ResourcesProvider theme) {
            return fullWidth(new IconToggleCell(context, theme));
        }

        @Override
        public void bindView(View view, UItem item, boolean divider, UniversalAdapter adapter, UniversalRecyclerView listView) {
            IconToggleCell cell = (IconToggleCell) view;
            cell.setTag(item.id);
            cell.updateRTL();
            cell.setTextAndCheck(item.text, item.checked, false);
            cell.icon.bind(item);
        }
    }

    private static final class IconActionFactory extends UItem.UItemFactory<IconActionCell> {
        @Override
        public IconActionCell createView(Context context, RecyclerListView listView, int account, int classGuid, Theme.ResourcesProvider theme) {
            return fullWidth(new IconActionCell(context, theme));
        }

        @Override
        public void bindView(View view, UItem item, boolean divider, UniversalAdapter adapter, UniversalRecyclerView listView) {
            ((IconActionCell) view).bind(item);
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
            TextView title = cell.getTextView();
            title.setMinHeight(dp(item.intValue));
            title.setGravity((LocaleController.isRTL ? Gravity.RIGHT : Gravity.LEFT) | Gravity.CENTER_VERTICAL);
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

    private static final class IconToggleCell extends TextCheckCell {
        private final LeadingIcon icon;

        IconToggleCell(Context context, Theme.ResourcesProvider theme) {
            super(context, LABEL_INSET, false, theme);
            enableWrappingSettingTitle();
            icon = new LeadingIcon(context, theme);
            addView(icon, iconLayoutParams());
        }
    }

    private static final class IconActionCell extends TextDetailSettingsCell {
        private final LeadingIcon icon;

        IconActionCell(Context context, Theme.ResourcesProvider theme) {
            super(context);
            setMinimumHeight(dp(50));
            setMultilineDetail(true);
            getValueTextView().setVisibility(GONE);
            TextView title = getTextView();
            wrapText(title, 16);
            ThemeBind.textColor(title, Theme.key_windowBackgroundWhiteBlackText, theme);
            FrameLayout.LayoutParams titleParams = (FrameLayout.LayoutParams) title.getLayoutParams();
            titleParams.topMargin = dp(10);
            titleParams.bottomMargin = dp(10);
            icon = new LeadingIcon(context, theme);
            addView(icon, iconLayoutParams());
        }

        void bind(UItem item) {
            setTag(item.id);
            setTextAndValue(item.text, null, false);
            alignLabel(getTextView());
            icon.bind(item);
        }
    }

    private static void alignLabel(TextView view) {
        final boolean rtl = LocaleController.isRTL;
        final int horizontalGravity = rtl ? Gravity.RIGHT : Gravity.LEFT;
        FrameLayout.LayoutParams params = (FrameLayout.LayoutParams) view.getLayoutParams();
        params.leftMargin = dp(rtl ? LABEL_END_INSET : LABEL_INSET);
        params.rightMargin = dp(rtl ? LABEL_INSET : LABEL_END_INSET);
        params.gravity = horizontalGravity | Gravity.CENTER_VERTICAL;
        view.setGravity(horizontalGravity);
        view.setLayoutParams(params);
    }

    private static FrameLayout.LayoutParams iconLayoutParams() {
        return LayoutHelper.createFrame(ICON_SIZE, ICON_SIZE, (LocaleController.isRTL ? Gravity.RIGHT : Gravity.LEFT) | Gravity.CENTER_VERTICAL,
                ICON_INSET, 0, ICON_INSET, 0);
    }

    private static final class LeadingIcon extends FrameLayout implements Theme.Colorable {
        private final Theme.ResourcesProvider theme;
        private final SettingsActivity.SettingCell.Background tile = new SettingsActivity.SettingCell.Background();
        private final ImageView glyph;
        private boolean border;

        LeadingIcon(Context context, Theme.ResourcesProvider theme) {
            super(context);
            this.theme = theme;
            setImportantForAccessibility(IMPORTANT_FOR_ACCESSIBILITY_NO_HIDE_DESCENDANTS);
            setBackground(tile);
            glyph = new ImageView(context);
            glyph.setScaleType(ImageView.ScaleType.FIT_CENTER);
            addView(glyph, LayoutHelper.createFrame(ICON_GLYPH_SIZE, ICON_GLYPH_SIZE, Gravity.CENTER));
        }

        void bind(UItem item) {
            setVisibility(item.iconResId != 0 ? VISIBLE : GONE);
            glyph.setImageResource(item.iconResId);
            tile.setColor((int) item.longValue, (int) (item.longValue >>> 32));
            setLayoutParams(iconLayoutParams());
            updateColors();
            invalidate();
        }

        @Override
        public void updateColors() {
            final boolean dark = theme != null ? theme.isDark() : Theme.isCurrentThemeDark();
            if (border != dark) {
                border = dark;
                tile.setDrawBorder(dark);
                invalidate();
            }
        }
    }
}
