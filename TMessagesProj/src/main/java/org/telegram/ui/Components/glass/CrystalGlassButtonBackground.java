package org.telegram.ui.Components.glass;

import android.graphics.Canvas;
import android.graphics.ColorFilter;
import android.graphics.Outline;
import android.graphics.PixelFormat;
import android.graphics.Rect;
import android.graphics.RectF;
import android.graphics.drawable.Drawable;
import android.util.StateSet;

import androidx.annotation.NonNull;
import androidx.annotation.Nullable;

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

    /** Keeps white foreground legible over photos and video while retaining the tracked sample. */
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
        if (nativeBackground != null && !Theme.isWegramCrystalGlass(resourcesProvider)) {
            nativeBackground.draw(canvas);
            return;
        }
        if (material == null) material = new WegramCrystalGlass.ButtonMaterial();
        final float radius = Math.min(bounds.height() * .5f, AndroidUtilities.dpf2(radiusDp));
        final float visibility = alpha / 255f * (enabled ? 1f : .6f);
        if (lightForeground) {
            material.drawHighContrast(canvas, bounds, radius, visibility, press, true, nativeBackground);
        } else {
            material.drawWithBackdrop(canvas, bounds, radius, visibility, press, nativeBackground);
        }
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
        boolean changed = nativeBackground != null && nativeBackground.setState(state);
        if (this.enabled == enabled && this.press == press) return changed;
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
    public void setHotspot(float x, float y) {
        if (nativeBackground != null) nativeBackground.setHotspot(x, y);
    }

    @Override
    public void getOutline(@NonNull Outline outline) {
        if (nativeBackground != null) nativeBackground.getOutline(outline);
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
        invalidateSelf();
    }

    @Override
    public void scheduleDrawable(@NonNull Drawable drawable, @NonNull Runnable task, long when) {
        scheduleSelf(task, when);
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
