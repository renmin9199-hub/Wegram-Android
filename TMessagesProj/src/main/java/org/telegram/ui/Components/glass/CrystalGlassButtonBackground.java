package org.telegram.ui.Components.glass;

import android.content.res.ColorStateList;
import android.graphics.BlendMode;
import android.graphics.BlendModeColorFilter;
import android.graphics.Canvas;
import android.graphics.ColorFilter;
import android.graphics.Outline;
import android.graphics.Paint;
import android.graphics.PixelFormat;
import android.graphics.PorterDuff;
import android.graphics.PorterDuffColorFilter;
import android.graphics.Rect;
import android.graphics.RectF;
import android.graphics.drawable.Drawable;
import android.os.Build;
import android.util.StateSet;

import androidx.annotation.NonNull;
import androidx.annotation.Nullable;
import androidx.annotation.RequiresApi;

import org.telegram.messenger.AndroidUtilities;
import org.telegram.ui.ActionBar.Theme;
import org.telegram.ui.Components.blur3.drawable.BlurredBackgroundDrawable;

/** Gives existing buttons the same neutral glass surface and leaves their content to the caller. */
public final class CrystalGlassButtonBackground extends Drawable implements Drawable.Callback {
    private static final int[] PRESSED = {android.R.attr.state_pressed};
    private static final int[] ENABLED = {android.R.attr.state_enabled};
    private static final int[] FOCUSED = {android.R.attr.state_focused};

    private WegramCrystalGlass.ButtonMaterial material;
    private final RectF bounds = new RectF();
    private final float radiusDp;
    private final Theme.ResourcesProvider resourcesProvider;
    private final Drawable nativeBackground;
    private final boolean lightForeground;
    private int alpha = 255;
    private float press;
    private boolean enabled = true;
    private Paint filterPaint;
    private ColorFilter colorFilter;
    private ColorStateList tintList;
    private PorterDuff.Mode tintMode = PorterDuff.Mode.SRC_IN;
    private boolean usesTintBlendMode;
    private Object tintBlendMode;
    private ColorFilter tintFilter;
    private int tintColor;

    public CrystalGlassButtonBackground() {
        this(Float.POSITIVE_INFINITY);
    }

    public CrystalGlassButtonBackground(float radiusDp) {
        this(radiusDp, null, null, false);
    }

    private CrystalGlassButtonBackground(float radiusDp, Theme.ResourcesProvider resourcesProvider,
                                         Drawable nativeBackground, boolean lightForeground) {
        this.radiusDp = radiusDp;
        this.resourcesProvider = resourcesProvider;
        this.nativeBackground = nativeBackground;
        this.lightForeground = lightForeground;
        if (nativeBackground != null) nativeBackground.setCallback(this);
    }

    /** Keeps native drawing and stateful feedback available when the effective theme changes. */
    public static Drawable adapt(Theme.ResourcesProvider provider, float radiusDp, @NonNull Drawable nativeBackground) {
        return new CrystalGlassButtonBackground(radiusDp, provider, nativeBackground, false);
    }

    /** Keeps white foreground legible over photos and video with the same static finish. */
    public static Drawable adaptMedia(Theme.ResourcesProvider provider, float radiusDp, @NonNull Drawable nativeBackground) {
        return new CrystalGlassButtonBackground(radiusDp, provider, nativeBackground, true);
    }

    @Override
    protected void onBoundsChange(@NonNull Rect newBounds) {
        if (nativeBackground != null) nativeBackground.setBounds(newBounds);
        if (nativeBackground instanceof BlurredBackgroundDrawable) {
            ((BlurredBackgroundDrawable) nativeBackground).getBoundsWithPaddingInset(sampleBounds);
            bounds.set(sampleBounds);
        } else {
            bounds.set(newBounds);
        }
    }

    private final Rect sampleBounds = new Rect();

    @Override
    public void draw(@NonNull Canvas canvas) {
        if (!isVisible() || alpha == 0) return;
        if (usesNativeBackground()) {
            nativeBackground.draw(canvas);
            return;
        }
        if (bounds.isEmpty()) return;
        if (material == null) material = new WegramCrystalGlass.ButtonMaterial();
        final ColorFilter filter = colorFilter != null ? colorFilter : tintFilter;
        if (filter == null) {
            drawFace(canvas);
            return;
        }
        if (filterPaint == null) filterPaint = new Paint();
        filterPaint.setColorFilter(filter);
        // Keep filtering inside the background drawable; button icons and text are drawn by the view.
        final int layer = canvas.saveLayer(bounds, filterPaint);
        try {
            drawFace(canvas);
        } finally {
            canvas.restoreToCount(layer);
        }
    }

    private void drawFace(Canvas canvas) {
        final float radius = getDrawRadius();
        final float visibility = getVisibilityAlpha();
        if (lightForeground) {
            material.drawHighContrast(canvas, bounds, radius, visibility, press, true);
        } else {
            material.draw(canvas, bounds, radius, visibility, press);
        }
    }

    private boolean usesNativeBackground() {
        return nativeBackground != null && !Theme.isWegramCrystalGlass(resourcesProvider);
    }

    private float getDrawRadius() {
        return Math.min(Math.min(bounds.width(), bounds.height()) * .5f, AndroidUtilities.dpf2(radiusDp));
    }

    private float getVisibilityAlpha() {
        return alpha / 255f * (enabled ? 1f : .6f);
    }

    @Override
    public boolean isStateful() {
        return true;
    }

    @Override
    protected boolean onStateChange(@NonNull int[] state) {
        final boolean enabled = StateSet.stateSetMatches(ENABLED, state);
        float press = 0f;
        if (enabled) {
            if (StateSet.stateSetMatches(PRESSED, state)) {
                press = 1f;
            } else if (StateSet.stateSetMatches(FOCUSED, state)) {
                press = .38f;
            }
        }
        final boolean changed = nativeBackground != null && nativeBackground.setState(state);
        final boolean tintChanged = updateTintFilter(false);
        if (this.enabled == enabled && this.press == press && !tintChanged) return changed;
        this.enabled = enabled;
        this.press = press;
        invalidateSelf();
        return true;
    }

    @Override
    public int getAlpha() {
        return alpha;
    }

    @Override
    public void setAlpha(int alpha) {
        if (this.alpha != alpha) {
            this.alpha = alpha;
            if (nativeBackground != null) nativeBackground.setAlpha(alpha);
            invalidateSelf();
        }
    }

    @Override
    public void setColorFilter(@Nullable ColorFilter colorFilter) {
        if (nativeBackground != null) nativeBackground.setColorFilter(colorFilter);
        if (this.colorFilter == colorFilter) return;
        this.colorFilter = colorFilter;
        invalidateSelf();
    }

    @Override
    public ColorFilter getColorFilter() {
        return usesNativeBackground() ? nativeBackground.getColorFilter() : colorFilter;
    }

    @Override
    public void setTintList(@Nullable ColorStateList tint) {
        tintList = tint;
        if (nativeBackground != null) nativeBackground.setTintList(tint);
        if (updateTintFilter(false)) invalidateSelf();
    }

    @Override
    public void setTintMode(PorterDuff.Mode mode) {
        if (nativeBackground != null) nativeBackground.setTintMode(mode);
        if (!usesTintBlendMode && tintMode == mode) return;
        tintMode = mode;
        usesTintBlendMode = false;
        tintBlendMode = null;
        if (updateTintFilter(true)) invalidateSelf();
    }

    @RequiresApi(Build.VERSION_CODES.Q)
    @Override
    public void setTintBlendMode(@Nullable BlendMode mode) {
        if (nativeBackground != null) nativeBackground.setTintBlendMode(mode);
        if (usesTintBlendMode && tintBlendMode == mode) return;
        tintBlendMode = mode;
        usesTintBlendMode = true;
        if (updateTintFilter(true)) invalidateSelf();
    }

    private boolean updateTintFilter(boolean modeChanged) {
        if (tintList == null || (usesTintBlendMode ? tintBlendMode == null : tintMode == null)) {
            if (tintFilter == null) return false;
            tintFilter = null;
            return true;
        }
        final int color = tintList.getColorForState(getState(), tintList.getDefaultColor());
        if (!modeChanged && tintFilter != null && tintColor == color) return false;
        tintColor = color;
        tintFilter = usesTintBlendMode && Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q
                ? createBlendModeTint(color, tintBlendMode) : new PorterDuffColorFilter(color, tintMode);
        return true;
    }

    @RequiresApi(Build.VERSION_CODES.Q)
    private static ColorFilter createBlendModeTint(int color, Object mode) {
        return new BlendModeColorFilter(color, (BlendMode) mode);
    }

    @Override
    public boolean getPadding(@NonNull Rect padding) {
        return nativeBackground != null ? nativeBackground.getPadding(padding) : super.getPadding(padding);
    }

    @Override
    public int getMinimumWidth() {
        return nativeBackground == null ? 0 : nativeBackground.getMinimumWidth();
    }

    @Override
    public int getMinimumHeight() {
        return nativeBackground == null ? 0 : nativeBackground.getMinimumHeight();
    }

    @Override
    public int getIntrinsicWidth() {
        return nativeBackground == null ? -1 : nativeBackground.getIntrinsicWidth();
    }

    @Override
    public int getIntrinsicHeight() {
        return nativeBackground == null ? -1 : nativeBackground.getIntrinsicHeight();
    }

    @Override
    public void setHotspot(float x, float y) {
        if (nativeBackground != null) nativeBackground.setHotspot(x, y);
    }

    @Override
    public void setHotspotBounds(int left, int top, int right, int bottom) {
        if (nativeBackground != null) nativeBackground.setHotspotBounds(left, top, right, bottom);
    }

    @Override
    public void getHotspotBounds(@NonNull Rect outRect) {
        if (nativeBackground == null) {
            super.getHotspotBounds(outRect);
        } else {
            nativeBackground.getHotspotBounds(outRect);
        }
    }

    @Override
    protected boolean onLevelChange(int level) {
        return nativeBackground != null && nativeBackground.setLevel(level);
    }

    @Override
    public void getOutline(@NonNull Outline outline) {
        if (!isVisible() || alpha == 0) {
            outline.setEmpty();
        } else if (usesNativeBackground()) {
            nativeBackground.getOutline(outline);
        } else {
            final int inset = AndroidUtilities.dp(WegramCrystalGlass.ButtonMaterial.SOFT_INSET_DP);
            final int left = Math.round(bounds.left) + inset;
            final int top = Math.round(bounds.top) + inset;
            final int right = Math.round(bounds.right) - inset;
            final int bottom = Math.round(bounds.bottom) - inset;
            if (left >= right || top >= bottom) {
                outline.setEmpty();
            } else {
                outline.setRoundRect(left, top, right, bottom, Math.max(0f, getDrawRadius() - inset));
                outline.setAlpha(getVisibilityAlpha());
            }
        }
    }

    @Override
    public boolean setVisible(boolean visible, boolean restart) {
        boolean changed = super.setVisible(visible, restart);
        if (nativeBackground != null) changed |= nativeBackground.setVisible(visible, restart);
        return changed;
    }

    @Override
    public boolean onLayoutDirectionChanged(int layoutDirection) {
        return nativeBackground != null && nativeBackground.setLayoutDirection(layoutDirection);
    }

    @Override
    public void jumpToCurrentState() {
        if (nativeBackground != null) nativeBackground.jumpToCurrentState();
    }

    @Override
    public void invalidateDrawable(@NonNull Drawable drawable) {
        if (usesNativeBackground()) invalidateSelf();
    }

    @Override
    public void scheduleDrawable(@NonNull Drawable drawable, @NonNull Runnable task, long when) {
        if (usesNativeBackground()) scheduleSelf(task, when);
    }

    @Override
    public void unscheduleDrawable(@NonNull Drawable drawable, @NonNull Runnable task) {
        unscheduleSelf(task);
    }

    @Override
    public int getOpacity() {
        return PixelFormat.TRANSLUCENT;
    }
}
