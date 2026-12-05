package org.telegram.ui.Components.glass;

import android.graphics.Canvas;
import android.graphics.Color;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.RectF;
import android.view.View;

import org.telegram.messenger.AndroidUtilities;
import org.telegram.ui.ActionBar.MessageDrawable;
import org.telegram.ui.ActionBar.Theme;

/** Paints only the backdrop of the native message outline. */
public final class CrystalGlassBubble {
    private static final RectF bounds = new RectF();
    private static final RectF lensBody = new RectF();
    private static final float[] corners = new float[4];
    private static final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private static final CrystalGlassRim rim = new CrystalGlassRim();

    private CrystalGlassBubble() {}

    public static boolean hasDepth(boolean text) {
        return text && WegramCrystalGlass.getBubblePreviewMode() != WegramCrystalGlass.BUBBLE_PREVIEW_FLAT;
    }

    public static boolean draw(Canvas canvas, MessageDrawable drawable, Path path, View coordinateView,
                               boolean outgoing, boolean text, boolean fallbackWallpaper, boolean sampleBackdrop, float alpha) {
        if (alpha <= 0f) return false;
        path.computeBounds(bounds, true);
        if (bounds.isEmpty()) return false;

        final int mode = text ? WegramCrystalGlass.getBubblePreviewMode() : WegramCrystalGlass.BUBBLE_PREVIEW_FLAT;
        final boolean flat = mode == WegramCrystalGlass.BUBBLE_PREVIEW_FLAT;
        final int save = canvas.save();
        canvas.clipPath(path);
        paint.setStyle(Paint.Style.FILL);
        paint.setColor(Theme.multAlpha(fillColor(outgoing, text, fallbackWallpaper), alpha));
        canvas.drawPath(path, paint);

        if (flat) {
            // Preserve the baseline preview and the existing media outline.
            paint.setStyle(Paint.Style.STROKE);
            paint.setStrokeWidth(AndroidUtilities.dpf2(1f));
            paint.setColor(Theme.multAlpha(0xb8ffffff, alpha));
            canvas.drawPath(path, paint);
        }
        canvas.restoreToCount(save);
        if (!flat) {
            drawable.getGlassLensGeometry(lensBody, corners);
            final float radius = Math.max(Math.max(corners[0], corners[1]), Math.max(corners[2], corners[3]));
            rim.draw(canvas, path, bounds, radius, alpha, outgoing ? .92f : .83f);
        }
        return true;
    }

    private static int fillColor(boolean outgoing, boolean text, boolean fallbackWallpaper) {
        final int fill = outgoing ? 0xb4f0f0f0 : 0x94ffffff;
        if (!text) return fill;
        final int transparency = WegramCrystalGlass.getBubbleTransparency();
        final int opacity;
        if (fallbackWallpaper) {
            // Keep the app's purple links readable even when this part of a custom wallpaper is black.
            // Both ends of the existing slider stay translucent; the fill alone changes.
            final int linkContrastFloor = outgoing ? 215 : 202;
            opacity = linkContrastFloor + Math.round((WegramCrystalGlass.BUBBLE_TRANSPARENCY_MAX - transparency)
                    * (outgoing ? .45f : .65f));
        } else {
            opacity = (fill >>> 24) + Math.round((WegramCrystalGlass.BUBBLE_TRANSPARENCY_DEFAULT - transparency) * 2.55f);
        }
        return Color.argb(opacity, Color.red(fill), Color.green(fill), Color.blue(fill));
    }
}
