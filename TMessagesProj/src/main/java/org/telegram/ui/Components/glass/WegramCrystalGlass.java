package org.telegram.ui.Components.glass;

import android.content.Context;
import android.content.SharedPreferences;
import android.graphics.Canvas;
import android.graphics.LinearGradient;
import android.graphics.Matrix;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.RectF;
import android.graphics.Shader;
import android.graphics.drawable.Drawable;
import android.os.Build;
import android.os.PowerManager;
import android.os.SystemClock;

import androidx.core.graphics.ColorUtils;

import org.telegram.messenger.AndroidUtilities;
import org.telegram.messenger.ApplicationLoader;
import org.telegram.messenger.NotificationCenter;
import org.telegram.messenger.SharedConfig;
import org.telegram.messenger.WegramDeveloperTools;
import org.telegram.ui.ActionBar.Theme;

/** Material shared by Crystal Glass chrome. Nothing here modifies a foreground View or its render node. */
public final class WegramCrystalGlass {
    public static final int NAV_TRANSPARENCY_MIN = 30;
    public static final int NAV_TRANSPARENCY_MAX = 80;
    public static final int NAV_TRANSPARENCY_DEFAULT = 75;
    public static final int BUTTON_TRANSPARENCY_MIN = 5;
    public static final int BUTTON_TRANSPARENCY_MAX = 40;
    public static final int BUTTON_TRANSPARENCY_DEFAULT = 35;
    public static final int CARD_TRANSPARENCY_MIN = 30;
    public static final int CARD_TRANSPARENCY_MAX = 70;
    public static final int CARD_TRANSPARENCY_DEFAULT = 50;
    public static final int BUBBLE_TRANSPARENCY_MIN = 24;
    public static final int BUBBLE_TRANSPARENCY_MAX = 56;
    public static final int BUBBLE_TRANSPARENCY_DEFAULT = 42;
    public static final int BUBBLE_PREVIEW_FLAT = 0;
    public static final int BUBBLE_PREVIEW_CURVED = 1;
    public static final int BUBBLE_PREVIEW_REFRACTED = 2;

    public static final int NAV_TOP_HIGHLIGHT = 0x94ffffff;
    public static final int NAV_SIDE_EDGE = 0x3de2e2e2;
    public static final int NAV_BOTTOM_EDGE = 0x30787878;
    public static final int NAV_SHADOW = 0x16717171;

    private static final String NAV_TRANSPARENCY_KEY = "navigation_transparency";
    private static final String BUTTON_TRANSPARENCY_KEY = "button_transparency";
    private static final String CARD_TRANSPARENCY_KEY = "card_transparency";
    private static final String BUBBLE_TRANSPARENCY_KEY = "bubble_transparency";
    private static final String BUBBLE_PREVIEW_KEY = "bubble_preview";
    private static final int NAV_GLASS_TINT = 0xffededed;
    public static final int CHAT_FOLDER_FALLBACK_TINT = 0xa6f8f8f8;

    private static SharedPreferences transparencyPreferences;
    private static int navigationTransparency = NAV_TRANSPARENCY_DEFAULT;
    private static int buttonTransparency = BUTTON_TRANSPARENCY_DEFAULT;
    private static int cardTransparency = CARD_TRANSPARENCY_DEFAULT;
    private static int bubbleTransparency = BUBBLE_TRANSPARENCY_DEFAULT;
    private static SharedPreferences developerPreferences;
    private static int bubblePreviewMode = BUBBLE_PREVIEW_REFRACTED;

    public enum DeveloperControl {
        BACKGROUND("background", 0, 90),
        BUTTON("button", 0, 70),
        BLUR("blur", 0, 200),
        HIGHLIGHT("highlight", 0, 200),
        REFRACTION("refraction", 0, 200);

        private final String key;
        public final int minimum;
        public final int maximum;
        private int savedValue = -1;

        DeveloperControl(String key, int minimum, int maximum) {
            this.key = key;
            this.minimum = minimum;
            this.maximum = maximum;
        }
    }

    private static final Paint rimPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private static final RectF rimBounds = new RectF();
    private static final Matrix rimMatrix = new Matrix();
    private static final Matrix fillMatrix = new Matrix();
    private static int rimColor;
    private static LinearGradient rimShine;
    private static int fillTopColor;
    private static int fillBottomColor;
    private static LinearGradient fill;
    private static PowerManager powerManager;
    private static long checkedPowerAt = -1000L;
    private static boolean powerSaving;

    private WegramCrystalGlass() {}

    private static void loadTransparency() {
        if (transparencyPreferences == null && ApplicationLoader.applicationContext != null) {
            transparencyPreferences = ApplicationLoader.applicationContext.getSharedPreferences("wegram_crystal_glass", Context.MODE_PRIVATE);
            navigationTransparency = Math.max(NAV_TRANSPARENCY_MIN, Math.min(NAV_TRANSPARENCY_MAX,
                    transparencyPreferences.getInt(NAV_TRANSPARENCY_KEY, NAV_TRANSPARENCY_DEFAULT)));
            buttonTransparency = Math.max(BUTTON_TRANSPARENCY_MIN, Math.min(BUTTON_TRANSPARENCY_MAX,
                    transparencyPreferences.getInt(BUTTON_TRANSPARENCY_KEY, BUTTON_TRANSPARENCY_DEFAULT)));
            cardTransparency = Math.max(CARD_TRANSPARENCY_MIN, Math.min(CARD_TRANSPARENCY_MAX,
                    transparencyPreferences.getInt(CARD_TRANSPARENCY_KEY, CARD_TRANSPARENCY_DEFAULT)));
            bubbleTransparency = Math.max(BUBBLE_TRANSPARENCY_MIN, Math.min(BUBBLE_TRANSPARENCY_MAX,
                    transparencyPreferences.getInt(BUBBLE_TRANSPARENCY_KEY, BUBBLE_TRANSPARENCY_DEFAULT)));
        }
    }

    public static int getNavigationTransparency() {
        loadTransparency();
        return navigationTransparency;
    }

    public static int getButtonTransparency() {
        loadTransparency();
        return buttonTransparency;
    }

    public static void setNavigationTransparency(int value) {
        loadTransparency();
        updateTransparency(Math.max(NAV_TRANSPARENCY_MIN, Math.min(NAV_TRANSPARENCY_MAX, value)), buttonTransparency, cardTransparency, bubbleTransparency);
    }

    public static void setButtonTransparency(int value) {
        loadTransparency();
        updateTransparency(navigationTransparency, Math.max(BUTTON_TRANSPARENCY_MIN, Math.min(BUTTON_TRANSPARENCY_MAX, value)), cardTransparency, bubbleTransparency);
    }

    public static int getCardTransparency() {
        loadTransparency();
        return cardTransparency;
    }

    public static void setCardTransparency(int value) {
        loadTransparency();
        updateTransparency(navigationTransparency, buttonTransparency, Math.max(CARD_TRANSPARENCY_MIN, Math.min(CARD_TRANSPARENCY_MAX, value)), bubbleTransparency);
    }

    public static int getBubbleTransparency() {
        loadTransparency();
        return bubbleTransparency;
    }

    public static void setBubbleTransparency(int value) {
        loadTransparency();
        updateTransparency(navigationTransparency, buttonTransparency, cardTransparency,
                Math.max(BUBBLE_TRANSPARENCY_MIN, Math.min(BUBBLE_TRANSPARENCY_MAX, value)));
    }

    public static void resetTransparency() {
        loadTransparency();
        updateTransparency(NAV_TRANSPARENCY_DEFAULT, BUTTON_TRANSPARENCY_DEFAULT, CARD_TRANSPARENCY_DEFAULT, BUBBLE_TRANSPARENCY_DEFAULT);
    }

    public static boolean isDeveloperTuningEnabled() {
        return WegramDeveloperTools.isEnabled(ApplicationLoader.applicationContext);
    }

    private static boolean loadDeveloperTuning() {
        if (!isDeveloperTuningEnabled()) return false;
        if (developerPreferences == null) {
            developerPreferences = ApplicationLoader.applicationContext.getSharedPreferences("wegram_crystal_glass_developer", Context.MODE_PRIVATE);
            for (DeveloperControl control : DeveloperControl.values()) {
                int value = developerPreferences.getInt(control.key, -1);
                control.savedValue = value < 0 ? -1 : Math.max(control.minimum, Math.min(control.maximum, value));
            }
            final int mode = developerPreferences.getInt(BUBBLE_PREVIEW_KEY, BUBBLE_PREVIEW_REFRACTED);
            bubblePreviewMode = mode >= BUBBLE_PREVIEW_FLAT && mode <= BUBBLE_PREVIEW_REFRACTED ? mode : BUBBLE_PREVIEW_REFRACTED;
        }
        return true;
    }

    public static int getDeveloperValue(DeveloperControl control) {
        switch (control) {
            case BACKGROUND: return materialBackgroundTransparency(getNavigationTransparency());
            case BUTTON: return materialButtonTransparency();
            default: return developerValueOr(control, 100);
        }
    }

    public static int getBubblePreviewMode() {
        return loadDeveloperTuning() ? bubblePreviewMode : BUBBLE_PREVIEW_REFRACTED;
    }

    public static void setBubblePreviewMode(int mode) {
        if (!loadDeveloperTuning() || mode < BUBBLE_PREVIEW_FLAT || mode > BUBBLE_PREVIEW_REFRACTED || bubblePreviewMode == mode) return;
        bubblePreviewMode = mode;
        developerPreferences.edit().putInt(BUBBLE_PREVIEW_KEY, mode).apply();
        NotificationCenter.getGlobalInstance().postNotificationName(NotificationCenter.wegramCrystalTransparencyChanged,
                false, false, false, true);
    }

    public static void setDeveloperValue(DeveloperControl control, int value) {
        if (!loadDeveloperTuning()) return;
        value = Math.max(control.minimum, Math.min(control.maximum, value));
        if (control.savedValue != value) {
            control.savedValue = value;
            developerPreferences.edit().putInt(control.key, value).apply();
            notifyDeveloperTuningChanged();
        }
    }

    public static void resetDeveloperTuning() {
        if (!loadDeveloperTuning()) return;
        SharedPreferences.Editor editor = developerPreferences.edit();
        for (DeveloperControl control : DeveloperControl.values()) {
            control.savedValue = -1;
            editor.remove(control.key);
        }
        bubblePreviewMode = BUBBLE_PREVIEW_REFRACTED;
        editor.remove(BUBBLE_PREVIEW_KEY).apply();
        notifyDeveloperTuningChanged();
    }

    private static void notifyDeveloperTuningChanged() {
        NotificationCenter.getGlobalInstance().postNotificationName(NotificationCenter.wegramCrystalTransparencyChanged,
                true, true, true, true);
    }

    private static int developerValueOr(DeveloperControl control, int fallback) {
        return loadDeveloperTuning() && control.savedValue >= 0 ? control.savedValue : fallback;
    }

    public static int materialBackgroundTransparency(int fallback) {
        return developerValueOr(DeveloperControl.BACKGROUND, fallback);
    }

    public static int materialButtonTransparency() {
        return developerValueOr(DeveloperControl.BUTTON, getButtonTransparency());
    }

    static float materialBlurStrength() {
        return developerValueOr(DeveloperControl.BLUR, 100) / 100f;
    }

    static float materialRefractionStrength() {
        return developerValueOr(DeveloperControl.REFRACTION, 100) / 100f;
    }

    static int materialHighlightAlpha(float alpha) {
        int strength = developerValueOr(DeveloperControl.HIGHLIGHT, 100);
        return strength == 100 ? Math.round(alpha) : Math.max(0, Math.min(255, Math.round(alpha * (strength / 100f))));
    }

    private static void updateTransparency(int navigation, int button, int card, int bubble) {
        if (transparencyPreferences == null) return;
        boolean navigationChanged = navigationTransparency != navigation;
        boolean buttonChanged = buttonTransparency != button;
        boolean cardChanged = cardTransparency != card;
        boolean bubbleChanged = bubbleTransparency != bubble;
        if (!navigationChanged && !buttonChanged && !cardChanged && !bubbleChanged) return;
        navigationTransparency = navigation;
        buttonTransparency = button;
        cardTransparency = card;
        bubbleTransparency = bubble;
        transparencyPreferences.edit()
                .putInt(NAV_TRANSPARENCY_KEY, navigation)
                .putInt(BUTTON_TRANSPARENCY_KEY, button)
                .putInt(CARD_TRANSPARENCY_KEY, card)
                .putInt(BUBBLE_TRANSPARENCY_KEY, bubble)
                .apply();
        NotificationCenter.getGlobalInstance().postNotificationName(NotificationCenter.wegramCrystalTransparencyChanged,
                navigationChanged, buttonChanged, cardChanged, bubbleChanged);
    }

    public static int navigationBackgroundColor(boolean hasBackdrop) {
        final int opacity = alphaForTransparency(materialBackgroundTransparency(getNavigationTransparency()));
        // Dim the unblurred details without covering the page, and keep the slider monotonic.
        final int readableOpacity = hasBackdrop ? opacity : 142 + Math.round(opacity * .30f);
        return ColorUtils.setAlphaComponent(NAV_GLASS_TINT, readableOpacity);
    }

    private static int alphaForTransparency(int percent) {
        return Math.round(255f * (100 - percent) / 100f);
    }

    /** Shared by the live preview and the original navigation selection renderer. */
    public static final class ButtonMaterial {
        private final Paint fillPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Paint edgePaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Paint highlightPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final Paint shadowPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final RectF insetBounds = new RectF();
        private final Path buttonPath = new Path();
        private final CrystalGlassRim crystalRim = new CrystalGlassRim();
        private final float[] insetRadii = new float[8];
        private final Matrix matrix = new Matrix();
        private final Matrix shadowMatrix = new Matrix();
        private final LinearGradient fill = new LinearGradient(0, 0, 0, 1,
                new int[]{0xfff9f9f9, 0xffececec, 0xffdedede},
                new float[]{0f, 0.55f, 1f}, Shader.TileMode.CLAMP);
        private final LinearGradient edge = new LinearGradient(0, 0.15f, 1, 0.75f,
                new int[]{0x80ffffff, 0x23ffffff, 0x465a5a5a},
                new float[]{0f, 0.58f, 1f}, Shader.TileMode.CLAMP);
        private final LinearGradient highlight = new LinearGradient(0, 0, 0, 1,
                new int[]{0xe0ffffff, 0x65ffffff, 0x00ffffff},
                new float[]{0f, 0.16f, 0.42f}, Shader.TileMode.CLAMP);
        private final LinearGradient shadow = new LinearGradient(0, 0, 0, 1,
                new int[]{0x00606060, 0x20606060, 0x00606060},
                new float[]{0f, 0.60f, 1f}, Shader.TileMode.CLAMP);

        public ButtonMaterial() {
            fillPaint.setShader(fill);
            edgePaint.setShader(edge);
            edgePaint.setStyle(Paint.Style.STROKE);
            edgePaint.setStrokeWidth(AndroidUtilities.dpf2(0.85f));
            highlightPaint.setShader(highlight);
            highlightPaint.setStyle(Paint.Style.STROKE);
            highlightPaint.setStrokeWidth(AndroidUtilities.dpf2(0.65f));
            shadowPaint.setShader(shadow);
        }

        public void draw(Canvas canvas, RectF bounds, float radius, float selection, float press) {
            drawWithBackdrop(canvas, bounds, radius, selection, press, null);
        }

        public void drawWithBackdrop(Canvas canvas, RectF bounds, float radius, float selection, float press, Drawable backdrop) {
            drawWithBackdrop(canvas, bounds, radius, selection, press, backdrop, false);
        }

        public void drawDockSelection(Canvas canvas, RectF bounds, float radius, float selection, float press, Drawable backdrop) {
            drawWithBackdrop(canvas, bounds, radius, selection, press, backdrop, true);
        }

        private void drawWithBackdrop(Canvas canvas, RectF bounds, float radius, float selection, float press,
                                      Drawable backdrop, boolean dockSelection) {
            if (bounds.isEmpty() || selection <= 0f) return;
            matrix.setScale(bounds.width(), bounds.height());
            matrix.postTranslate(bounds.left, bounds.top);
            fill.setLocalMatrix(matrix);
            fillPaint.setAlpha(Math.round(alphaForTransparency(materialButtonTransparency()) * selection * (1f - 0.05f * press)));
            canvas.drawRoundRect(bounds, radius, radius, fillPaint);
            if (backdrop != null && canvas.isHardwareAccelerated()) {
                crystalRim.drawRefractedRoundEdge(canvas, bounds, radius, backdrop, .53f * selection);
            }
            if (dockSelection) {
                crystalRim.drawDockButton(canvas, bounds, radius, selection, 1f - .26f * press);
            } else {
                crystalRim.drawRoundRect(canvas, bounds, radius, selection, 1f - .26f * press);
            }
        }

        /** Keep the established inline keyboard button material and its native corner radii. */
        public void draw(Canvas canvas, RectF bounds, float[] cornerRadii, float selection, float press) {
            draw(canvas, bounds, 0f, cornerRadii, selection, press);
        }

        private void draw(Canvas canvas, RectF bounds, float radius, float[] cornerRadii, float selection, float press) {
            if (bounds.isEmpty() || selection <= 0f) return;

            matrix.setScale(bounds.width(), bounds.height());
            matrix.postTranslate(bounds.left, bounds.top);
            fill.setLocalMatrix(matrix);
            edge.setLocalMatrix(matrix);
            highlight.setLocalMatrix(matrix);

            insetBounds.set(bounds);
            insetBounds.inset(AndroidUtilities.dpf2(0.8f), 0);
            insetBounds.offset(0, AndroidUtilities.dpf2(0.9f) * (1f - press));
            final float shadowHeight = AndroidUtilities.dpf2(3.5f);
            final float shadowTop = insetBounds.bottom - shadowHeight;
            shadowMatrix.setScale(1f, shadowHeight);
            shadowMatrix.postTranslate(0, shadowTop);
            shadow.setLocalMatrix(shadowMatrix);
            shadowPaint.setAlpha(Math.round(255 * selection * (1f - 0.60f * press)));
            int shadowLayer = canvas.save();
            canvas.clipRect(insetBounds.left, shadowTop, insetBounds.right, insetBounds.bottom);
            drawShape(canvas, insetBounds, radius, cornerRadii, shadowPaint);
            canvas.restoreToCount(shadowLayer);

            fillPaint.setAlpha(Math.round(alphaForTransparency(materialButtonTransparency()) * selection * (1f - 0.05f * press)));
            drawShape(canvas, bounds, radius, cornerRadii, fillPaint);

            float inset = edgePaint.getStrokeWidth() / 2f;
            insetBounds.set(bounds);
            insetBounds.inset(inset, inset);
            if (!insetBounds.isEmpty()) {
                edgePaint.setAlpha(Math.round(255 * selection));
                highlightPaint.setAlpha(materialHighlightAlpha(255 * selection * (1f - 0.33f * press)));
                if (cornerRadii == null) {
                    float rimRadius = Math.max(0, radius - inset);
                    canvas.drawRoundRect(insetBounds, rimRadius, rimRadius, edgePaint);
                    canvas.drawRoundRect(insetBounds, rimRadius, rimRadius, highlightPaint);
                } else {
                    for (int i = 0; i < insetRadii.length; i++) {
                        insetRadii[i] = Math.max(0, cornerRadii[i] - inset);
                    }
                    setButtonPath(insetBounds, insetRadii);
                    canvas.drawPath(buttonPath, edgePaint);
                    canvas.drawPath(buttonPath, highlightPaint);
                }
            }
        }

        private void drawShape(Canvas canvas, RectF bounds, float radius, float[] cornerRadii, Paint paint) {
            if (cornerRadii == null) {
                canvas.drawRoundRect(bounds, radius, radius, paint);
            } else {
                setButtonPath(bounds, cornerRadii);
                canvas.drawPath(buttonPath, paint);
            }
        }

        private void setButtonPath(RectF bounds, float[] cornerRadii) {
            buttonPath.rewind();
            buttonPath.addRoundRect(bounds, cornerRadii, Path.Direction.CW);
        }
    }

    public static boolean isBackdropBlurEnabled(Context context) {
        if (context == null || Build.VERSION.SDK_INT < Build.VERSION_CODES.S || !SharedConfig.chatBlurEnabled()) {
            return false;
        }
        long now = SystemClock.elapsedRealtime();
        if (now - checkedPowerAt >= 1000L) {
            if (powerManager == null) {
                powerManager = context.getSystemService(PowerManager.class);
            }
            powerSaving = powerManager != null && powerManager.isPowerSaveMode();
            checkedPowerAt = now;
        }
        return !powerSaving;
    }

    public static void invalidatePowerSaveCache() {
        checkedPowerAt = -1000L;
    }

    /** The settings lists are static-toned surfaces; use a cached, opaque material instead of sampling each row. */
    public static void configureSettingsFill(Paint paint, RectF bounds, float alpha, Theme.ResourcesProvider provider) {
        int top = Theme.getColor(Theme.key_windowBackgroundWhite, provider);
        int bottom = Theme.getColor(Theme.key_wegramGlassTint, provider);
        if (fill == null || top != fillTopColor || bottom != fillBottomColor) {
            fillTopColor = top;
            fillBottomColor = bottom;
            fill = new LinearGradient(0, 0, 0.72f, 1, top, bottom, Shader.TileMode.CLAMP);
        }
        fillMatrix.setScale(Math.max(1, bounds.width()), Math.min(Math.max(1, bounds.height()), AndroidUtilities.dpf2(240)));
        fillMatrix.postTranslate(bounds.left, bounds.top);
        fill.setLocalMatrix(fillMatrix);
        paint.setColor(0xffffffff);
        paint.setAlpha(Math.round(255 * alpha));
        paint.setShader(fill);
    }

    /** Draws a thin edge and a fading top highlight in local surface coordinates. */
    public static void drawRim(Canvas canvas, RectF bounds, float radius, Theme.ResourcesProvider provider) {
        if (!Theme.isWegramCrystalGlass(provider)) return;
        drawRim(canvas, bounds, radius, Theme.getColor(Theme.key_wegramGlassEdge, provider),
                Theme.getColor(Theme.key_wegramGlassRim, provider));
    }

    public static void drawRim(Canvas canvas, RectF bounds, float radius, int edge, int shine) {
        float width = AndroidUtilities.dpf2(0.8f);
        rimBounds.set(bounds);
        rimBounds.inset(width / 2, width / 2);
        if (rimBounds.isEmpty()) return;
        float corner = Math.max(0, radius - width / 2);

        rimPaint.setStyle(Paint.Style.STROKE);
        rimPaint.setStrokeWidth(width);
        rimPaint.setColor(edge);
        canvas.drawRoundRect(rimBounds, corner, corner, rimPaint);

        shine = ColorUtils.setAlphaComponent(shine, materialHighlightAlpha(shine >>> 24));
        if (rimShine == null || rimColor != shine) {
            rimColor = shine;
            rimShine = new LinearGradient(0, 0, 0, 1, shine, shine & 0x00ffffff, Shader.TileMode.CLAMP);
        }
        rimMatrix.setScale(1, Math.min(rimBounds.height() * 0.68f, AndroidUtilities.dpf2(72)));
        rimMatrix.postTranslate(0, rimBounds.top);
        rimShine.setLocalMatrix(rimMatrix);
        rimPaint.setColor(0xffffffff);
        rimPaint.setShader(rimShine);
        canvas.drawRoundRect(rimBounds, corner, corner, rimPaint);
        rimPaint.setShader(null);
    }
}
