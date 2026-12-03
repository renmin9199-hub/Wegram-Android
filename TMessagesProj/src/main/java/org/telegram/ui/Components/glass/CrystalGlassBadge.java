package org.telegram.ui.Components.glass;

import android.graphics.Canvas;
import android.graphics.LinearGradient;
import android.graphics.Matrix;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.RectF;
import android.graphics.Shader;

import androidx.annotation.Nullable;

import org.telegram.messenger.AndroidUtilities;

/** Unread counts are painted on the UI thread; the lightweight static material is shared. */
public final class CrystalGlassBadge {
    private static final int UNREAD = 0xff36b6f5;
    private static final int UNREAD_TEXT = 0xff083a61;
    private static final int MUTED = 0xffdcdcef;
    // Slightly deepen the muted ink to keep small digits above 4.5:1 after compositing.
    private static final int MUTED_TEXT = 0xff5c5e7b;

    private static final Paint fill = new Paint(Paint.ANTI_ALIAS_FLAG);
    private static final Paint shine = new Paint(Paint.ANTI_ALIAS_FLAG);
    private static final RectF inset = new RectF();
    private static final Matrix transform = new Matrix();
    private static final Shader reflection = new LinearGradient(0, 0, .16f, 1,
            new int[]{0x96edfaff, 0x28ffffff, 0x00ffffff},
            new float[]{0f, .25f, .66f}, Shader.TileMode.CLAMP);

    private CrystalGlassBadge() {}

    public static int backgroundColor(boolean muted) {
        return muted ? MUTED : UNREAD;
    }

    public static int textColor(boolean muted) {
        return muted ? MUTED_TEXT : UNREAD_TEXT;
    }

    public static void draw(Canvas canvas, RectF bounds, float radius, boolean muted, float alpha) {
        draw(canvas, bounds, radius, muted, alpha, null);
    }

    public static void draw(Canvas canvas, RectF bounds, float radius, boolean muted, float alpha, @Nullable Path outline) {
        if (bounds.isEmpty() || alpha <= 0) return;
        final int opacity = Math.round(255 * Math.min(1f, alpha));
        fill.setColor(backgroundColor(muted));
        fill.setAlpha(Math.round(opacity * .98f));
        if (outline != null) {
            canvas.drawPath(outline, fill);
        } else {
            canvas.drawRoundRect(bounds, radius, radius, fill);
        }

        final float lineWidth = Math.min(AndroidUtilities.dpf2(.65f), bounds.height() * .05f);
        inset.set(bounds);
        inset.inset(lineWidth * .5f, lineWidth * .5f);
        transform.setScale(bounds.width(), bounds.height());
        transform.postTranslate(bounds.left, bounds.top);
        reflection.setLocalMatrix(transform);
        shine.setShader(reflection);
        shine.setStyle(Paint.Style.STROKE);
        shine.setStrokeWidth(lineWidth);
        shine.setAlpha(opacity);
        final float insideRadius = Math.max(0, radius - lineWidth * .5f);
        if (outline != null) {
            final int save = canvas.save();
            canvas.clipPath(outline);
            canvas.drawPath(outline, shine);
            canvas.restoreToCount(save);
        } else {
            canvas.drawRoundRect(inset, insideRadius, insideRadius, shine);
        }
    }
}
