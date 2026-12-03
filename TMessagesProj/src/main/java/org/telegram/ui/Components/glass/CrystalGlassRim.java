package org.telegram.ui.Components.glass;

import android.graphics.Canvas;
import android.graphics.LinearGradient;
import android.graphics.Matrix;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.RadialGradient;
import android.graphics.RectF;
import android.graphics.Region;
import android.graphics.Shader;
import android.graphics.drawable.Drawable;
import android.os.Build;

import org.telegram.messenger.AndroidUtilities;

/**
 * Directional light on the native silhouette. Translated contour pairs form thin crescents;
 * this needs neither a per-surface bitmap nor an offscreen layer for the foreground.
 */
public final class CrystalGlassRim {
    private final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private final Path roundOutline = new Path();
    private final Path innerOutline = new Path();
    private final Path nearerContour = new Path();
    private final Path fartherContour = new Path();
    private final Matrix gradientMatrix = new Matrix();
    private final Shader highlight = new RadialGradient(0, 0, 1,
            new int[]{0xe6ffffff, 0xc8ffffff, 0x48ffffff, 0x00ffffff},
            new float[]{0f, .42f, .76f, 1f}, Shader.TileMode.CLAMP);
    private final Shader interiorShade = new LinearGradient(0, 0, 0, 1,
            new int[]{0x4050545a, 0x0950545a, 0x2850545a},
            new float[]{0f, .54f, 1f}, Shader.TileMode.CLAMP);
    private final Shader lowerReflection = new RadialGradient(0, 0, 1,
            new int[]{0x93ffffff, 0x52ffffff, 0x00ffffff},
            new float[]{0f, .57f, 1f}, Shader.TileMode.CLAMP);
    private final Shader shadow = new LinearGradient(0, 0, 0, 1,
            new int[]{0x2450545a, 0x1050545a, 0x0050545a},
            new float[]{0f, .48f, 1f}, Shader.TileMode.CLAMP);
    private final Shader dockShadow = new LinearGradient(0, 0, 0, 1,
            new int[]{0x0050545a, 0x1850545a, 0x1050545a, 0x0050545a},
            new float[]{0f, .38f, .65f, 1f}, Shader.TileMode.CLAMP);

    public static float rimWidth(float height, float cornerRadius) {
        final float dp = AndroidUtilities.density;
        final float curvature = Math.min(Math.max(cornerRadius, 0), height * .5f);
        return Math.min(height * .12f, Math.min(1.65f * dp,
                .48f * dp + height * .014f + curvature * .018f));
    }

    public void drawRoundRect(Canvas canvas, RectF bounds, float radius, float alpha, float relief) {
        roundOutline.rewind();
        roundOutline.addRoundRect(bounds, radius, radius, Path.Direction.CW);
        draw(canvas, roundOutline, bounds, radius, alpha, relief);
    }

    void drawDockButton(Canvas canvas, RectF bounds, float radius, float alpha, float relief) {
        roundOutline.rewind();
        roundOutline.addRoundRect(bounds, radius, radius, Path.Direction.CW);
        draw(canvas, roundOutline, bounds, radius, alpha, relief, true);
    }

    /** Only the thin bevel samples the lens. The existing tint is still seen in the center. */
    void drawRefractedRoundEdge(Canvas canvas, RectF bounds, float radius, Drawable backdrop, float alpha) {
        final float inset = 2.3f * rimWidth(bounds.height(), radius);
        if (bounds.width() <= 2f * inset || bounds.height() <= 2f * inset || alpha <= 0) return;
        roundOutline.rewind();
        roundOutline.addRoundRect(bounds, radius, radius, Path.Direction.CW);
        innerOutline.rewind();
        final float innerRadius = Math.max(0, radius - inset);
        innerOutline.addRoundRect(bounds.left + inset, bounds.top + inset, bounds.right - inset, bounds.bottom - inset,
                innerRadius, innerRadius, Path.Direction.CW);
        final int save = canvas.save();
        canvas.clipPath(roundOutline);
        clipOutside(canvas, innerOutline);
        backdrop.setBounds(Math.round(bounds.left), Math.round(bounds.top), Math.round(bounds.right), Math.round(bounds.bottom));
        backdrop.setAlpha(Math.round(255 * alpha));
        backdrop.draw(canvas);
        canvas.restoreToCount(save);
    }

    public void draw(Canvas canvas, Path outline, RectF bounds, float cornerRadius, float alpha, float relief) {
        draw(canvas, outline, bounds, cornerRadius, alpha, relief, false);
    }

    private void draw(Canvas canvas, Path outline, RectF bounds, float cornerRadius, float alpha, float relief,
                      boolean softDockShadow) {
        if (bounds.isEmpty() || outline.isEmpty() || alpha <= 0 || relief <= 0) return;
        final float width = rimWidth(bounds.height(), cornerRadius);
        final float rimDepth = bevelDepth(bounds.height(), cornerRadius, width);
        final int opacity = Math.round(255 * alpha * relief);
        if (width <= 0 || opacity == 0) return;

        // The displaced silhouette is visible only outside the original lower edge.
        if (softDockShadow) {
            // Fade to zero at the former strip boundary, where a hard clip left two
            // abrupt ends on the lower corners of the displaced capsule.
            gradient(dockShadow, 1, rimDepth * 1.6f, bounds.left, bounds.bottom - rimDepth, opacity);
        } else {
            gradient(shadow, 1, rimDepth, bounds.left, bounds.bottom - rimDepth * .72f, opacity);
        }
        offset(nearerContour, outline, 0, rimDepth * .62f);
        int layer = canvas.save();
        if (!softDockShadow) {
            canvas.clipRect(bounds.left, bounds.bottom - rimDepth, bounds.right, bounds.bottom + rimDepth);
        }
        clipOutside(canvas, outline);
        canvas.drawPath(nearerContour, paint);
        canvas.restoreToCount(layer);

        layer = canvas.save();
        canvas.clipPath(outline);

        // Inset the dark lip from the specular contour. The opposing shift also catches
        // the lower-right corners while leaving the center of the glass unpainted.
        gradient(interiorShade, 1, bounds.height(), bounds.left, bounds.top, opacity);
        crescent(canvas, outline, width * .23f, width * .62f,
                width * .49f, width * 1.35f);
        crescent(canvas, outline, -width * .22f, -width * .38f,
                -width * .66f, -width * 1.18f);

        final int light = WegramCrystalGlass.materialHighlightAlpha(opacity);
        final float reflectionX = bounds.left + bounds.width() * .42f;
        final float reflectionY = Math.min(bounds.height() * .45f, 32f * AndroidUtilities.density);
        gradient(highlight, Math.max(width, bounds.width() * .77f), reflectionY,
                reflectionX, bounds.top + width * .28f, light);
        crescent(canvas, outline, 0, 0, width * .32f, width);

        gradient(lowerReflection, Math.max(width, bounds.width() * .59f),
                Math.max(width * 2f, reflectionY * .66f),
                bounds.left + bounds.width() * .65f, bounds.bottom, light);
        crescent(canvas, outline, 0, 0, -width * .16f, -width * .64f);
        canvas.restoreToCount(layer);
        paint.setShader(null);
    }

    private static float bevelDepth(float height, float cornerRadius, float width) {
        return Math.min(height * .17f,
                width + Math.min(Math.max(cornerRadius, 0) * .045f, AndroidUtilities.dpf2(.85f)));
    }

    private void crescent(Canvas canvas, Path outline, float nearX, float nearY, float farX, float farY) {
        offset(fartherContour, outline, farX, farY);
        int save = canvas.save();
        clipOutside(canvas, fartherContour);
        if (nearX == 0 && nearY == 0) {
            canvas.drawPath(outline, paint);
        } else {
            offset(nearerContour, outline, nearX, nearY);
            canvas.drawPath(nearerContour, paint);
        }
        canvas.restoreToCount(save);
    }

    private void gradient(Shader shader, float scaleX, float scaleY, float x, float y, int alpha) {
        gradientMatrix.setScale(scaleX, scaleY);
        gradientMatrix.postTranslate(x, y);
        shader.setLocalMatrix(gradientMatrix);
        paint.setShader(shader);
        paint.setAlpha(Math.min(255, alpha));
    }

    private static void offset(Path target, Path outline, float dx, float dy) {
        target.rewind();
        target.addPath(outline, dx, dy);
    }

    @SuppressWarnings("deprecation")
    public static void clipOutside(Canvas canvas, Path path) {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            canvas.clipOutPath(path);
        } else {
            canvas.clipPath(path, Region.Op.DIFFERENCE);
        }
    }
}
