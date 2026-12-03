package org.telegram.ui.Components.glass;

import android.graphics.Canvas;
import android.graphics.ColorFilter;
import android.graphics.PixelFormat;
import android.graphics.Rect;
import android.graphics.RectF;
import android.graphics.drawable.Drawable;
import android.util.StateSet;

import androidx.annotation.NonNull;
import androidx.annotation.Nullable;

import org.telegram.messenger.AndroidUtilities;

/** Gives existing buttons the same neutral glass surface and leaves their content to the caller. */
public final class CrystalGlassButtonBackground extends Drawable {
    private static final int[] PRESSED = {android.R.attr.state_pressed};
    private static final int[] ENABLED = {android.R.attr.state_enabled};
    private static final int[] FOCUSED = {android.R.attr.state_focused};

    private final WegramCrystalGlass.ButtonMaterial material = new WegramCrystalGlass.ButtonMaterial();
    private final RectF bounds = new RectF();
    private final float radiusDp;
    private int alpha = 255;
    private float press;
    private boolean enabled = true;

    public CrystalGlassButtonBackground() {
        this(Float.POSITIVE_INFINITY);
    }

    public CrystalGlassButtonBackground(float radiusDp) {
        this.radiusDp = radiusDp;
    }

    @Override
    protected void onBoundsChange(@NonNull Rect newBounds) {
        bounds.set(newBounds);
    }

    @Override
    public void draw(@NonNull Canvas canvas) {
        final float radius = Math.min(bounds.height() * .5f, AndroidUtilities.dpf2(radiusDp));
        material.draw(canvas, bounds, radius, alpha / 255f * (enabled ? 1f : .6f), press);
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
        if (this.enabled == enabled && this.press == press) {
            return false;
        }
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
            invalidateSelf();
        }
    }

    @Override
    public void setColorFilter(@Nullable ColorFilter colorFilter) {}

    @Override
    public int getOpacity() {
        return PixelFormat.TRANSLUCENT;
    }
}
