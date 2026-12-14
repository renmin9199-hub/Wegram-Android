package org.telegram.ui;

import android.content.Context;
import android.graphics.Canvas;
import android.text.SpannableString;
import android.text.Spanned;
import android.text.style.RelativeSizeSpan;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.View;
import android.view.accessibility.AccessibilityNodeInfo;
import android.widget.LinearLayout;
import android.widget.TextView;

import androidx.recyclerview.widget.RecyclerView;

import org.telegram.ui.ActionBar.Theme;
import org.telegram.ui.ActionBar.ThemeBind;
import org.telegram.ui.Components.LayoutHelper;
import org.telegram.ui.Components.RadioButton;
import org.telegram.ui.Components.RecyclerListView;
import org.telegram.ui.Components.Switch;
import org.telegram.ui.Components.UItem;
import org.telegram.ui.Components.UniversalAdapter;
import org.telegram.ui.Components.UniversalRecyclerView;

import static org.telegram.messenger.AndroidUtilities.dp;

final class WegramSettingsCell extends LinearLayout {
    static final int BUTTON = 0;
    static final int TOGGLE = 1;
    static final int RADIO = 2;

    private final TextView label;
    private final TextView value;
    private final Switch toggle;
    private final RadioButton radio;
    private final Theme.ResourcesProvider theme;
    private int type;
    private boolean checked;
    private boolean divider;

    WegramSettingsCell(Context context, Theme.ResourcesProvider theme) {
        super(context);
        this.theme = theme;
        setLayoutParams(new RecyclerView.LayoutParams(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT));
        setOrientation(HORIZONTAL);
        setGravity(Gravity.CENTER_VERTICAL);
        setMinimumHeight(dp(50));
        setPaddingRelative(dp(21), dp(10), dp(21), dp(10));
        setWillNotDraw(false);

        radio = new RadioButton(context);
        radio.setSize(dp(20));
        radio.setImportantForAccessibility(IMPORTANT_FOR_ACCESSIBILITY_NO);
        ThemeBind.radioColors(radio, Theme.key_radioBackground, Theme.key_radioBackgroundChecked, theme);
        addView(radio, LayoutHelper.createLinear(38, 24, Gravity.CENTER_VERTICAL, 0, 0, 0, 0));

        LinearLayout text = new LinearLayout(context);
        text.setOrientation(VERTICAL);
        addView(text, new LayoutParams(0, LayoutParams.WRAP_CONTENT, 1));
        label = new TextView(context);
        label.setTextSize(16);
        ThemeBind.textColor(label, Theme.key_windowBackgroundWhiteBlackText, theme);
        text.addView(label, LayoutHelper.createLinear(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT));

        value = new TextView(context);
        value.setTextSize(13);
        ThemeBind.textColor(value, Theme.key_windowBackgroundWhiteGrayText2, theme);
        text.addView(value, LayoutHelper.createLinear(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT));

        toggle = new Switch(context, theme);
        toggle.setDrawIconType(1);
        toggle.setImportantForAccessibility(IMPORTANT_FOR_ACCESSIBILITY_NO);
        addView(toggle, LayoutHelper.createLinear(42, 40, Gravity.CENTER_VERTICAL, 4, 0, 0, 0));
    }

    private void bind(UItem item, boolean divider) {
        this.divider = divider;
        type = item.intValue;
        checked = item.checked;
        label.setText(item.text);
        value.setText(item.textValue);
        value.setVisibility(item.textValue == null ? GONE : VISIBLE);
        radio.setVisibility(type == RADIO ? VISIBLE : GONE);
        radio.setChecked(checked, false);
        toggle.setVisibility(type == TOGGLE ? VISIBLE : GONE);
        toggle.setChecked(checked, false);
        invalidate();
    }

    @Override
    protected void onDraw(Canvas canvas) {
        super.onDraw(canvas);
        if (divider) {
            int left = getLayoutDirection() == LAYOUT_DIRECTION_RTL ? 0 : dp(21);
            int right = getWidth() - (getLayoutDirection() == LAYOUT_DIRECTION_RTL ? dp(21) : 0);
            canvas.drawLine(left, getHeight() - 1, right, getHeight() - 1,
                    Theme.getThemePaint(Theme.key_paint_divider, theme));
        }
    }

    @Override
    public void onInitializeAccessibilityNodeInfo(AccessibilityNodeInfo info) {
        super.onInitializeAccessibilityNodeInfo(info);
        if (type == TOGGLE || type == RADIO) {
            info.setClassName(type == TOGGLE ? "android.widget.Switch" : "android.widget.RadioButton");
            info.setCheckable(true);
            info.setChecked(checked);
            info.setText(label.getText());
        }
    }

    static CharSequence scaledHint(Context context, String text) {
        SpannableString result = new SpannableString(text);
        android.util.DisplayMetrics metrics = context.getResources().getDisplayMetrics();
        float scale = TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_SP, 14, metrics) /
                TypedValue.applyDimension(TypedValue.COMPLEX_UNIT_DIP, 14, metrics);
        result.setSpan(new RelativeSizeSpan(scale), 0, result.length(), Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
        return result;
    }

    public static final class Factory extends UItem.UItemFactory<WegramSettingsCell> {
        static { setup(new Factory()); }

        @Override
        public WegramSettingsCell createView(Context context, RecyclerListView listView, int account, int classGuid, Theme.ResourcesProvider theme) {
            return new WegramSettingsCell(context, theme);
        }

        @Override
        public void bindView(View view, UItem item, boolean divider, UniversalAdapter adapter, UniversalRecyclerView listView) {
            ((WegramSettingsCell) view).bind(item, divider);
        }

        static UItem of(int id, CharSequence text, CharSequence value, int type) {
            UItem item = UItem.ofFactory(Factory.class);
            item.id = id;
            item.text = text;
            item.textValue = value;
            item.intValue = type;
            return item;
        }
    }
}
