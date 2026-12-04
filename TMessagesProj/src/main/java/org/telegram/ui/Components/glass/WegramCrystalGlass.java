package org.telegram.ui.Components.glass;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.IntentFilter;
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
import android.view.View;

import androidx.core.graphics.ColorUtils;

import org.telegram.messenger.AndroidUtilities;
import org.telegram.messenger.ApplicationLoader;
import org.telegram.messenger.NotificationCenter;
import org.telegram.messenger.SharedConfig;
import org.telegram.messenger.WegramDeveloperTools;
import org.telegram.ui.ActionBar.Theme;
import org.telegram.ui.Components.ForegroundDetector;
import org.telegram.ui.Components.blur3.drawable.BlurredBackgroundDrawable;

import java.util.Collections;
import java.util.Iterator;
import java.util.Set;
import java.util.WeakHashMap;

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
    // UI-thread only. Weak owners are used only to redraw a visible surface when device policy changes.
    private static final Set<View> backdropOwners = Collections.newSetFromMap(new WeakHashMap<>());
    private static PowerManager powerManager;
    private static boolean policyInitialized;
    private static boolean powerEventsAvailable;
    private static boolean thermalEventsAvailable;
    private static boolean powerStateDirty = true;
    private static long lastPowerCheck;
    private static boolean powerSaving;
    private static boolean severeThermalStatus;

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

    /** Shared neutral finish for button faces, leaving content and touch handling with the caller. */
    public static final class ButtonMaterial {
        public static final int SOFT_INSET_DP = 1;

        private final Paint fillPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
        private final RectF insetBounds = new RectF();
        private final Path buttonPath = new Path();
        private SoftRim softRim;
        private final Matrix matrix = new Matrix();
        private final LinearGradient fill = new LinearGradient(0, 0, 0, 1,
                new int[]{0xfff9f9f9, 0xffececec, 0xffdedede},
                new float[]{0f, 0.55f, 1f}, Shader.TileMode.CLAMP);
        private LinearGradient darkFill;

        public static float pressFor(View view) {
            return !view.isEnabled() ? 0f : view.isPressed() ? 1f : view.isFocused() ? .38f : 0f;
        }

        public void draw(Canvas canvas, RectF bounds, float radius, float selection, float press) {
            drawSoftPill(canvas, bounds, radius, selection, press);
        }

        public void drawWithBackdrop(Canvas canvas, RectF bounds, float radius, float selection, float press, Drawable backdrop) {
            drawSoftButton(canvas, bounds, radius, null, selection, press, false, false, backdrop, null);
        }

        public void drawSoftPill(Canvas canvas, RectF bounds, float radius, float selection, float press) {
            drawSoftButton(canvas, bounds, radius, null, selection, press, false, false, null, null);
        }

        public void drawSoftFloatingButton(Canvas canvas, RectF bounds, float radius, float press) {
            drawFloatingButton(canvas, bounds, radius, 1f, press, null);
        }

        public void drawFloatingButton(Canvas canvas, RectF bounds, float radius, float selection, float press, Drawable backdrop) {
            drawSoftButton(canvas, bounds, radius, null, selection, press, true, false, backdrop, null);
        }

        public void drawHighContrast(Canvas canvas, RectF bounds, float radius, float selection, float press, boolean lightForeground) {
            drawHighContrast(canvas, bounds, radius, selection, press, lightForeground, null);
        }

        public void drawHighContrast(Canvas canvas, RectF bounds, float radius, float selection, float press,
                                     boolean lightForeground, Drawable backdrop) {
            drawSoftButton(canvas, bounds, radius, null, selection, press, true, lightForeground, backdrop, null);
        }

        void drawWithWaterlight(Canvas canvas, View owner, RectF bounds, float radius, float selection, float press) {
            drawSoftButton(canvas, bounds, radius, null, selection, press, false, false, null, owner);
        }

        /** Uses the native joined corners of inline keyboards, including top and bottom rows. */
        public void draw(Canvas canvas, RectF bounds, float[] cornerRadii, float selection, float press) {
            drawSoftButton(canvas, bounds, 0f, cornerRadii, selection, press, false, false, null, null);
        }

        private void drawSoftButton(Canvas canvas, RectF bounds, float radius, float[] cornerRadii, float selection, float press,
                                    boolean strongerFill, boolean darkFace, Drawable backdrop, View waterlightOwner) {
            if (bounds.isEmpty() || selection <= 0f) return;
            final float inset = AndroidUtilities.dp(SOFT_INSET_DP);
            insetBounds.set(bounds);
            insetBounds.inset(inset, inset);
            if (insetBounds.isEmpty()) return;

            final float faceRadius = Math.max(0f, Math.min(radius, Math.min(bounds.width(), bounds.height()) * .5f) - inset);
            if (softRim == null) {
                softRim = new SoftRim();
            }
            softRim.drawShadow(canvas, insetBounds, faceRadius, cornerRadii, inset * (1f - .55f * press), selection);

            if (backdrop instanceof BlurredBackgroundDrawable && canvas.isHardwareAccelerated()) {
                ((BlurredBackgroundDrawable) backdrop).drawBackdrop(canvas, insetBounds, faceRadius, selection);
            } else if (waterlightOwner != null) {
                final int saved = canvas.save();
                buttonPath.rewind();
                buttonPath.addRoundRect(insetBounds, faceRadius, faceRadius, Path.Direction.CW);
                canvas.clipPath(buttonPath);
                CrystalGlassSurface.drawSample(canvas, waterlightOwner, insetBounds, selection);
                canvas.restoreToCount(saved);
            }

            matrix.setScale(insetBounds.width(), insetBounds.height());
            matrix.postTranslate(insetBounds.left, insetBounds.top);
            if (darkFace && darkFill == null) {
                darkFill = new LinearGradient(0, 0, 0, 1, 0xff34383f, 0xff24262b, Shader.TileMode.CLAMP);
            }
            final LinearGradient face = darkFace ? darkFill : fill;
            face.setLocalMatrix(matrix);
            fillPaint.setShader(face);
            int opacity = alphaForTransparency(materialButtonTransparency());
            if (strongerFill) {
                // Keep some background color without exposing the underlying list text at full contrast.
                opacity = (255 + opacity) / 2;
            }
            fillPaint.setAlpha(Math.round(opacity * selection * (1f - .05f * press)));
            softRim.drawShape(canvas, insetBounds, faceRadius, cornerRadii, inset, fillPaint);

            softRim.drawEdge(canvas, insetBounds, faceRadius, cornerRadii, inset, selection, press);
        }

        private static final class SoftRim {
            private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
            private final RectF contour = new RectF();
            private final Matrix matrix = new Matrix();
            private final Path path = new Path();
            private final float[] radii = new float[8];
            private final LinearGradient shadow = new LinearGradient(0, 0, 0, 1,
                    new int[]{0x00545860, 0x00545860, 0x28545860, 0x00545860},
                    new float[]{0f, .78f, .94f, 1f}, Shader.TileMode.CLAMP);
            private final LinearGradient edge = new LinearGradient(0, 0, 0, 1,
                    new int[]{0x54ffffff, 0x16ffffff, 0x1a545860, 0x2a545860},
                    new float[]{0f, .40f, .82f, 1f}, Shader.TileMode.CLAMP);

            void drawShadow(Canvas canvas, RectF face, float radius, float[] cornerRadii, float offset, float selection) {
                contour.set(face);
                contour.offset(0f, offset);
                matrix.setScale(1f, contour.height());
                matrix.postTranslate(0f, contour.top);
                shadow.setLocalMatrix(matrix);
                paint.setShader(shadow);
                paint.setStyle(Paint.Style.FILL);
                paint.setAlpha(Math.round(255f * selection));
                drawShape(canvas, contour, radius, cornerRadii, AndroidUtilities.dp(SOFT_INSET_DP), paint);
            }

            void drawEdge(Canvas canvas, RectF face, float radius, float[] cornerRadii, float inset, float selection, float press) {
                final float strokeWidth = AndroidUtilities.dpf2(.64f);
                final float halfStroke = strokeWidth * .5f;
                contour.set(face);
                contour.inset(halfStroke, halfStroke);
                if (contour.isEmpty()) return;
                matrix.setScale(1f, contour.height());
                matrix.postTranslate(0f, contour.top);
                edge.setLocalMatrix(matrix);
                paint.setShader(edge);
                paint.setStyle(Paint.Style.STROKE);
                paint.setStrokeWidth(strokeWidth);
                paint.setAlpha(materialHighlightAlpha(255f * selection * (1f - .23f * press)));
                final float insetRadius = Math.max(0f, radius - halfStroke);
                drawShape(canvas, contour, insetRadius, cornerRadii, inset + halfStroke, paint);
            }
            void drawShape(Canvas canvas, RectF bounds, float radius, float[] cornerRadii, float inset, Paint paint) {
                if (cornerRadii == null) {
                    canvas.drawRoundRect(bounds, radius, radius, paint);
                } else {
                    for (int i = 0; i < radii.length; i++) {
                        radii[i] = Math.max(0, cornerRadii[i] - inset);
                    }
                    path.rewind();
                    path.addRoundRect(bounds, radii, Path.Direction.CW);
                    canvas.drawPath(path, paint);
                }
            }
        }
    }

    public static boolean isBackdropBlurEnabled(Context context) {
        if (context == null || Build.VERSION.SDK_INT < Build.VERSION_CODES.S || !SharedConfig.chatBlurEnabled()) {
            return false;
        }
        final ForegroundDetector foreground = ForegroundDetector.getInstance();
        if (foreground != null && foreground.isBackground()) {
            return false;
        }
        if (!policyInitialized) initializeBackdropPolicy(context, foreground);
        if (powerStateDirty || ((!powerEventsAvailable || !thermalEventsAvailable)
                && SystemClock.elapsedRealtime() - lastPowerCheck >= 1000L)) {
            readPowerPolicy();
        }
        return !powerSaving && !severeThermalStatus;
    }

    public static boolean isBackdropBlurEnabled(View owner) {
        if (owner == null || Build.VERSION.SDK_INT < Build.VERSION_CODES.S || !owner.isHardwareAccelerated()
                || !owner.isAttachedToWindow() || owner.getWindowVisibility() != View.VISIBLE
                || owner.getVisibility() != View.VISIBLE) {
            return false;
        }
        backdropOwners.add(owner);
        return isBackdropBlurEnabled(owner.getContext());
    }

    @android.annotation.TargetApi(Build.VERSION_CODES.S)
    private static void initializeBackdropPolicy(Context context, ForegroundDetector foreground) {
        final Context app = context.getApplicationContext();
        if (app == null) return;
        policyInitialized = true;
        powerManager = app.getSystemService(PowerManager.class);
        if (powerManager != null) {
            final BroadcastReceiver receiver = new BroadcastReceiver() {
                @Override
                public void onReceive(Context context, Intent intent) {
                    if (PowerManager.ACTION_POWER_SAVE_MODE_CHANGED.equals(intent.getAction())) readPowerPolicy();
                }
            };
            final IntentFilter filter = new IntentFilter(PowerManager.ACTION_POWER_SAVE_MODE_CHANGED);
            try {
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.TIRAMISU) {
                    app.registerReceiver(receiver, filter, Context.RECEIVER_NOT_EXPORTED);
                } else {
                    app.registerReceiver(receiver, filter);
                }
                powerEventsAvailable = true;
            } catch (RuntimeException ignored) {
                // Some Android builds restrict process receivers. Retain a bounded fallback check.
            }
            try {
                powerManager.addThermalStatusListener(app.getMainExecutor(), status -> {
                    final boolean limited = status >= PowerManager.THERMAL_STATUS_SEVERE;
                    if (limited != severeThermalStatus) {
                        severeThermalStatus = limited;
                        onBackdropPolicyChanged();
                    }
                });
                thermalEventsAvailable = true;
            } catch (RuntimeException ignored) {
                // A device can omit thermal callbacks without omitting the current status.
            }
        }
        if (foreground != null) {
            foreground.addListener(new ForegroundDetector.Listener() {
                @Override
                public void onBecameForeground() {
                    if (!readPowerPolicy()) onBackdropPolicyChanged();
                }

                @Override
                public void onBecameBackground() {
                    backdropOwners.clear();
                }
            });
        }
    }

    @android.annotation.TargetApi(Build.VERSION_CODES.S)
    private static boolean readPowerPolicy() {
        powerStateDirty = false;
        lastPowerCheck = SystemClock.elapsedRealtime();
        if (powerManager == null) return false;
        final boolean saving = powerManager.isPowerSaveMode();
        boolean limited = severeThermalStatus;
        try {
            limited = powerManager.getCurrentThermalStatus() >= PowerManager.THERMAL_STATUS_SEVERE;
        } catch (RuntimeException ignored) {
            // Preserve an already reported thermal state if synchronous querying is unavailable.
        }
        if (powerSaving != saving || severeThermalStatus != limited) {
            powerSaving = saving;
            severeThermalStatus = limited;
            onBackdropPolicyChanged();
            return true;
        }
        return false;
    }

    private static void onBackdropPolicyChanged() {
        final Iterator<View> iterator = backdropOwners.iterator();
        while (iterator.hasNext()) {
            final View owner = iterator.next();
            if (!owner.isAttachedToWindow()) {
                iterator.remove();
            } else if (owner.getWindowVisibility() == View.VISIBLE) {
                owner.invalidate();
            }
        }
    }

    public static void invalidatePowerSaveCache() {
        powerStateDirty = true;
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
