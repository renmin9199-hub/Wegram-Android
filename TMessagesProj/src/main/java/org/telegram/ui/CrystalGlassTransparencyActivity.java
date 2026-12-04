package org.telegram.ui;

import static org.telegram.messenger.AndroidUtilities.dp;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.LinearGradient;
import android.graphics.Paint;
import android.graphics.PorterDuff;
import android.graphics.RectF;
import android.graphics.Shader;
import android.graphics.drawable.Drawable;
import android.view.Gravity;
import android.view.View;
import android.view.accessibility.AccessibilityNodeInfo;
import android.widget.LinearLayout;
import android.widget.TextView;

import androidx.core.view.accessibility.AccessibilityNodeInfoCompat;

import org.telegram.messenger.BuildConfig;
import org.telegram.messenger.LocaleController;
import org.telegram.messenger.R;
import org.telegram.ui.ActionBar.Theme;
import org.telegram.ui.ActionBar.ThemeBind;
import org.telegram.ui.Components.FloatSeekBarAccessibilityDelegate;
import org.telegram.ui.Components.LayoutHelper;
import org.telegram.ui.Components.RecyclerListView;
import org.telegram.ui.Components.SeekBarView;
import org.telegram.ui.Components.UItem;
import org.telegram.ui.Components.UniversalAdapter;
import org.telegram.ui.Components.UniversalFragment;
import org.telegram.ui.Components.glass.CrystalGlassSurface;
import org.telegram.ui.Components.glass.WegramCrystalGlass;
import org.telegram.utils.glass.GlassPerformanceTrace;

import java.text.NumberFormat;
import java.util.ArrayList;
import java.util.Locale;
import java.util.function.IntConsumer;

public final class CrystalGlassTransparencyActivity extends UniversalFragment {
    private static final int ROW_RESTORE_DEFAULTS = 1;
    private static final int ROW_DEVELOPER_TUNING = 2;
    private static final int ROW_RESET_DEVELOPER_TUNING = 3;
    private static final int ROW_BUBBLE_PREVIEW_MODE = 4;
    private static final int ROW_LEGACY_CAPTURE = 20;
    private static final int ROW_LEGACY_FADE = 21;

    private final boolean developerTuning;
    private final ArrayList<TransparencySlider> developerSliders = new ArrayList<>();
    private TransparencySlider navigationSlider;
    private TransparencySlider buttonSlider;
    private TransparencySlider cardSlider;
    private TransparencySlider bubbleSlider;
    private GlassPreview preview;
    private NumberFormat percentFormat;

    public CrystalGlassTransparencyActivity() {
        this(false);
    }

    private CrystalGlassTransparencyActivity(boolean developerTuning) {
        this.developerTuning = developerTuning;
    }

    @Override
    public boolean onFragmentCreate() {
        return (!developerTuning || WegramCrystalGlass.isDeveloperTuningEnabled()) && super.onFragmentCreate();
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
        final Locale locale = LocaleController.getInstance().getCurrentLocale();
        percentFormat = NumberFormat.getPercentInstance(locale != null ? locale : Locale.getDefault());
        percentFormat.setMaximumFractionDigits(0);

        preview = new GlassPreview(context, developerTuning, getResourceProvider());
        if (developerTuning) {
            final int[] titles = {R.string.WgCrystalDevBackground, R.string.WgCrystalGlassButtonTransparency,
                    R.string.WgCrystalDevBlur, R.string.WgCrystalDevHighlight, R.string.WgCrystalDevRefraction};
            developerSliders.clear();
            for (WegramCrystalGlass.DeveloperControl control : WegramCrystalGlass.DeveloperControl.values()) {
                developerSliders.add(new TransparencySlider(context, titles[control.ordinal()], control.minimum, control.maximum,
                        WegramCrystalGlass.getDeveloperValue(control), value -> WegramCrystalGlass.setDeveloperValue(control, value)));
            }
        } else {
            navigationSlider = new TransparencySlider(context, R.string.WgCrystalGlassNavigationTransparency,
                    WegramCrystalGlass.NAV_TRANSPARENCY_MIN, WegramCrystalGlass.NAV_TRANSPARENCY_MAX,
                    WegramCrystalGlass.getNavigationTransparency(), WegramCrystalGlass::setNavigationTransparency);
            buttonSlider = new TransparencySlider(context, R.string.WgCrystalGlassButtonTransparency,
                    WegramCrystalGlass.BUTTON_TRANSPARENCY_MIN, WegramCrystalGlass.BUTTON_TRANSPARENCY_MAX,
                    WegramCrystalGlass.getButtonTransparency(), WegramCrystalGlass::setButtonTransparency);
            cardSlider = new TransparencySlider(context, R.string.WgCrystalGlassCardTransparency,
                    WegramCrystalGlass.CARD_TRANSPARENCY_MIN, WegramCrystalGlass.CARD_TRANSPARENCY_MAX,
                    WegramCrystalGlass.getCardTransparency(), WegramCrystalGlass::setCardTransparency);
            bubbleSlider = new TransparencySlider(context, R.string.WgCrystalGlassBubbleTransparency,
                    WegramCrystalGlass.BUBBLE_TRANSPARENCY_MIN, WegramCrystalGlass.BUBBLE_TRANSPARENCY_MAX,
                    WegramCrystalGlass.getBubbleTransparency(), WegramCrystalGlass::setBubbleTransparency);
        }

        final View view = super.createView(context);
        view.setBackground(CrystalGlassSurface.pageBackground(getResourceProvider(), Theme.key_windowBackgroundGray));
        listView.setSections();
        listView.setSectionsDrawBackground(true);
        listView.setCrystalGlassSurfaceSections();
        return view;
    }

    @Override
    protected CharSequence getTitle() {
        return WegramUi.text(getContext(), developerTuning ? R.string.WgCrystalDevTuning : R.string.WgThemeCrystalGlass);
    }

    @Override
    protected void fillItems(ArrayList<UItem> items, UniversalAdapter adapter) {
        items.add(UItem.asSpace(8));
        items.add(UItem.asHeader(WegramUi.text(getContext(), R.string.WgCrystalGlassLivePreview)));
        items.add(UItem.asCustom(preview, 102));
        if (developerTuning) {
            for (TransparencySlider slider : developerSliders) {
                items.add(UItem.asCustom(slider, LayoutHelper.WRAP_CONTENT));
            }
            items.add(UItem.asButton(ROW_RESET_DEVELOPER_TUNING, WegramUi.text(getContext(), R.string.WgCrystalDevReset)));
            items.add(UItem.asShadow(WegramUi.text(getContext(), R.string.WgCrystalDevHelp)));
            final int previewMode = WegramCrystalGlass.getBubblePreviewMode();
            items.add(UItem.asHeader(WegramUi.text(getContext(), R.string.WgCrystalDevBubblePreview)));
            items.add(UItem.asRadio(ROW_BUBBLE_PREVIEW_MODE + WegramCrystalGlass.BUBBLE_PREVIEW_FLAT,
                    WegramUi.text(getContext(), R.string.WgCrystalDevBubbleFlat))
                    .setChecked(previewMode == WegramCrystalGlass.BUBBLE_PREVIEW_FLAT));
            items.add(UItem.asRadio(ROW_BUBBLE_PREVIEW_MODE + WegramCrystalGlass.BUBBLE_PREVIEW_CURVED,
                    WegramUi.text(getContext(), R.string.WgCrystalDevBubbleCurved))
                    .setChecked(previewMode == WegramCrystalGlass.BUBBLE_PREVIEW_CURVED));
            items.add(UItem.asRadio(ROW_BUBBLE_PREVIEW_MODE + WegramCrystalGlass.BUBBLE_PREVIEW_REFRACTED,
                    WegramUi.text(getContext(), R.string.WgCrystalDevBubbleRefracted))
                    .setChecked(previewMode == WegramCrystalGlass.BUBBLE_PREVIEW_REFRACTED));
            items.add(UItem.asShadow(WegramUi.text(getContext(), R.string.WgCrystalDevBubblePreviewHelp)));
            return;
        }
        items.add(UItem.asCustom(navigationSlider, LayoutHelper.WRAP_CONTENT));
        items.add(UItem.asCustom(buttonSlider, LayoutHelper.WRAP_CONTENT));
        items.add(UItem.asCustom(cardSlider, LayoutHelper.WRAP_CONTENT));
        items.add(UItem.asCustom(bubbleSlider, LayoutHelper.WRAP_CONTENT));
        items.add(UItem.asButton(ROW_RESTORE_DEFAULTS, WegramUi.text(getContext(), R.string.WgCrystalGlassRestoreDefaults)));
        items.add(UItem.asShadow(WegramUi.text(getContext(), R.string.WgCrystalGlassTransparencyHelp)));
        if (WegramCrystalGlass.isDeveloperTuningEnabled()) {
            items.add(UItem.asButton(ROW_DEVELOPER_TUNING, WegramUi.text(getContext(), R.string.WgCrystalDevTuning)));
        }
        if (BuildConfig.WEGRAM_GLASS_DIAGNOSTICS) {
            items.add(UItem.asHeader("Glass trace diagnostics"));
            items.add(UItem.asCheck(ROW_LEGACY_CAPTURE, "Legacy host-driven capture")
                    .setChecked(GlassPerformanceTrace.useLegacyHostCapture()));
            items.add(UItem.asCheck(ROW_LEGACY_FADE, "Legacy dock fade")
                    .setChecked(GlassPerformanceTrace.useLegacyDockFade()));
        }
    }

    @Override
    protected void onClick(UItem item, View view, int position, float x, float y) {
        if (BuildConfig.WEGRAM_GLASS_DIAGNOSTICS && (item.id == ROW_LEGACY_CAPTURE || item.id == ROW_LEGACY_FADE)) {
            if (item.id == ROW_LEGACY_CAPTURE) {
                GlassPerformanceTrace.toggleLegacyHostCapture();
            } else {
                GlassPerformanceTrace.toggleLegacyDockFade();
            }
            listView.adapter.update(true);
            return;
        }
        if (item.id == ROW_DEVELOPER_TUNING && !developerTuning && WegramCrystalGlass.isDeveloperTuningEnabled()) {
            presentFragment(new CrystalGlassTransparencyActivity(true));
        } else if (item.id == ROW_RESET_DEVELOPER_TUNING && developerTuning) {
            WegramCrystalGlass.resetDeveloperTuning();
            for (WegramCrystalGlass.DeveloperControl control : WegramCrystalGlass.DeveloperControl.values()) {
                developerSliders.get(control.ordinal()).showValue(WegramCrystalGlass.getDeveloperValue(control));
            }
            preview.invalidate();
            listView.invalidate();
            listView.adapter.update(true);
        } else if (developerTuning && item.id >= ROW_BUBBLE_PREVIEW_MODE + WegramCrystalGlass.BUBBLE_PREVIEW_FLAT
                && item.id <= ROW_BUBBLE_PREVIEW_MODE + WegramCrystalGlass.BUBBLE_PREVIEW_REFRACTED) {
            WegramCrystalGlass.setBubblePreviewMode(item.id - ROW_BUBBLE_PREVIEW_MODE);
            listView.adapter.update(true);
        } else if (item.id == ROW_RESTORE_DEFAULTS && !developerTuning) {
            WegramCrystalGlass.resetTransparency();
            navigationSlider.showValue(WegramCrystalGlass.getNavigationTransparency());
            buttonSlider.showValue(WegramCrystalGlass.getButtonTransparency());
            cardSlider.showValue(WegramCrystalGlass.getCardTransparency());
            bubbleSlider.showValue(WegramCrystalGlass.getBubbleTransparency());
            preview.invalidate();
        }
    }

    @Override
    protected boolean onLongClick(UItem item, View view, int position, float x, float y) {
        return false;
    }

    private final class TransparencySlider extends LinearLayout {
        private final SeekBarView seekBar;
        private final TextView percentage;
        private final int minimum;
        private final int maximum;
        private final IntConsumer setter;
        private int value;

        TransparencySlider(Context context, int titleRes, int minimum, int maximum, int initialValue, IntConsumer setter) {
            super(context);
            this.minimum = minimum;
            this.maximum = maximum;
            this.setter = setter;
            setOrientation(VERTICAL);
            setPadding(dp(18), dp(9), dp(18), dp(5));

            final LinearLayout labels = new LinearLayout(context);
            labels.setGravity(Gravity.CENTER_VERTICAL);
            labels.setImportantForAccessibility(IMPORTANT_FOR_ACCESSIBILITY_NO_HIDE_DESCENDANTS);
            addView(labels, LayoutHelper.createLinear(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT));

            final CharSequence title = WegramUi.text(context, titleRes);
            final TextView name = new TextView(context);
            name.setText(title);
            name.setTextSize(16);
            ThemeBind.textColor(name, Theme.key_windowBackgroundWhiteBlackText, getResourceProvider());
            labels.addView(name, new LinearLayout.LayoutParams(0, LayoutHelper.WRAP_CONTENT, 1));

            percentage = new TextView(context);
            percentage.setTextSize(16);
            percentage.setPaddingRelative(dp(8), 0, 0, 0);
            ThemeBind.textColor(percentage, Theme.key_windowBackgroundWhiteBlueText, getResourceProvider());
            labels.addView(percentage, LayoutHelper.createLinear(LayoutHelper.WRAP_CONTENT, LayoutHelper.WRAP_CONTENT));

            seekBar = new SeekBarView(context, getResourceProvider());
            seekBar.setReportChanges(true);
            seekBar.setDelegate((stop, progress) -> {
                applyValue(Math.round(minimum + progress * (maximum - minimum)));
                if (stop) {
                    seekBar.setProgress(normalizedProgress());
                }
            });
            seekBar.setAccessibilityDelegate(new FloatSeekBarAccessibilityDelegate(true) {
                @Override
                protected float getProgress() {
                    return value;
                }

                @Override
                protected void setProgress(float progress) {
                    applyValue(Math.round(progress));
                    seekBar.setProgress(normalizedProgress());
                }

                @Override
                protected float getMinValue() {
                    return minimum;
                }

                @Override
                protected float getMaxValue() {
                    return maximum;
                }

                @Override
                protected float getDelta() {
                    return 1f;
                }

                @Override
                public CharSequence getContentDescription(View host) {
                    return title;
                }

                @Override
                public void onInitializeAccessibilityNodeInfoInternal(View host, AccessibilityNodeInfo info) {
                    super.onInitializeAccessibilityNodeInfoInternal(host, info);
                    final AccessibilityNodeInfoCompat node = AccessibilityNodeInfoCompat.wrap(info);
                    node.setRangeInfo(AccessibilityNodeInfoCompat.RangeInfoCompat.obtain(
                            AccessibilityNodeInfoCompat.RangeInfoCompat.RANGE_TYPE_INT, minimum, maximum, value));
                    node.setStateDescription(percentage.getText());
                }
            });
            addView(seekBar, LayoutHelper.createLinear(LayoutHelper.MATCH_PARENT, 44));
            showValue(initialValue);
        }

        private float normalizedProgress() {
            return (value - minimum) / (float) (maximum - minimum);
        }

        private void applyValue(int next) {
            next = Math.max(minimum, Math.min(maximum, next));
            if (value != next) {
                value = next;
                percentage.setText(percentFormat.format(value / 100.0));
                setter.accept(next);
                preview.invalidate();
                listView.invalidate();
            }
        }

        private void showValue(int value) {
            this.value = value;
            percentage.setText(percentFormat.format(value / 100.0));
            seekBar.setProgress(normalizedProgress());
        }
    }

    private static final class GlassPreview extends View {
        private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final RectF panel = new RectF();
        private final RectF navigation = new RectF();
        private final RectF button = new RectF();
        private final RectF card = new RectF();
        private final WegramCrystalGlass.ButtonMaterial buttonMaterial = new WegramCrystalGlass.ButtonMaterial();
        private final Drawable[] icons;
        private final boolean developerTuning;
        private final Theme.ResourcesProvider resourcesProvider;
        private LinearGradient background;

        GlassPreview(Context context, boolean developerTuning, Theme.ResourcesProvider resourcesProvider) {
            super(context);
            this.developerTuning = developerTuning;
            this.resourcesProvider = resourcesProvider;
            setImportantForAccessibility(IMPORTANT_FOR_ACCESSIBILITY_NO);
            final int[] resources = {R.drawable.msg_discussion, R.drawable.msg_contacts,
                    R.drawable.msg_settings, R.drawable.msg_openprofile};
            icons = new Drawable[resources.length];
            for (int i = 0; i < icons.length; i++) {
                icons[i] = context.getDrawable(resources[i]).mutate();
                icons[i].setColorFilter(i == 0 ? 0xFF2789E8 : 0xFF172B3B, PorterDuff.Mode.SRC_IN);
            }
        }

        @Override
        protected void onSizeChanged(int width, int height, int oldWidth, int oldHeight) {
            super.onSizeChanged(width, height, oldWidth, oldHeight);
            final float center = width / 2f;
            final float halfPanelWidth = Math.min(width / 2f - dp(16), dp(212));
            panel.set(center - halfPanelWidth, dp(2), center + halfPanelWidth, height - dp(8));
            final float halfNavigationWidth = Math.min(halfPanelWidth - dp(14), dp(156));
            navigation.set(center - halfNavigationWidth, panel.bottom - dp(51),
                    center + halfNavigationWidth, panel.bottom - dp(10));
            background = new LinearGradient(panel.left, panel.top, panel.right, panel.bottom,
                    0xFFF1F5F8, 0xFFB9C8D4, Shader.TileMode.CLAMP);
        }

        @Override
        protected void onDraw(Canvas canvas) {
            super.onDraw(canvas);
            if (panel.isEmpty() || navigation.isEmpty()) {
                return;
            }

            paint.setColor(0xFFFFFFFF);
            paint.setShader(background);
            canvas.drawRoundRect(panel, dp(17), dp(17), paint);
            paint.setShader(null);
            final float sampleWidth = panel.width();
            card.set(panel.left + dp(10), panel.top + dp(9), panel.right - dp(10), panel.top + dp(35));
            if (developerTuning && Theme.isWegramCrystalGlass(resourcesProvider)) {
                CrystalGlassSurface.drawCard(canvas, this, card, dp(9), resourcesProvider);
            } else {
                paint.setColor(CrystalGlassSurface.cardFillColor());
                canvas.drawRoundRect(card, dp(9), dp(9), paint);
                WegramCrystalGlass.drawRim(canvas, card, dp(9), WegramCrystalGlass.NAV_SIDE_EDGE, WegramCrystalGlass.NAV_TOP_HIGHLIGHT);
            }
            paint.setColor(0x56838C94);
            canvas.drawRoundRect(panel.left + dp(17), panel.top + dp(17),
                    panel.left + sampleWidth * 0.59f, panel.top + dp(27), dp(5), dp(5), paint);
            // The same sample line crosses the selected chip and its surrounding tray.
            paint.setColor(0xB4758696);
            canvas.drawRoundRect(navigation.left - dp(8), navigation.top + dp(10),
                    navigation.right - dp(18), navigation.top + dp(23), dp(6.5f), dp(6.5f), paint);

            final float radius = navigation.height() / 2f;
            paint.setColor(WegramCrystalGlass.navigationBackgroundColor(true));
            canvas.drawRoundRect(navigation, radius, radius, paint);
            WegramCrystalGlass.drawRim(canvas, navigation, radius,
                    WegramCrystalGlass.NAV_SIDE_EDGE, WegramCrystalGlass.NAV_TOP_HIGHLIGHT);

            final float slotWidth = navigation.width() / icons.length;
            button.set(navigation.left + dp(4), navigation.top + dp(4),
                    navigation.left + slotWidth - dp(2), navigation.bottom - dp(4));
            buttonMaterial.draw(canvas, button, button.height() / 2f, 1f, 0f);

            final int iconSize = dp(21);
            final int iconTop = Math.round(navigation.centerY() - iconSize / 2f);
            for (int i = 0; i < icons.length; i++) {
                final int iconLeft = Math.round(navigation.left + slotWidth * (i + 0.5f) - iconSize / 2f);
                icons[i].setBounds(iconLeft, iconTop, iconLeft + iconSize, iconTop + iconSize);
                icons[i].draw(canvas);
            }
        }
    }
}
