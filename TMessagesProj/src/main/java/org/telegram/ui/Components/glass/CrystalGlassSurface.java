package org.telegram.ui.Components.glass;

import android.content.ComponentCallbacks2;
import android.content.res.Configuration;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Canvas;
import android.graphics.ColorFilter;
import android.graphics.LinearGradient;
import android.graphics.Matrix;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.PixelFormat;
import android.graphics.Rect;
import android.graphics.RectF;
import android.graphics.Shader;
import android.graphics.drawable.Drawable;
import android.view.View;

import androidx.annotation.NonNull;

import org.telegram.messenger.AndroidUtilities;
import org.telegram.messenger.ApplicationLoader;
import org.telegram.messenger.R;
import org.telegram.ui.ActionBar.Theme;
import org.telegram.ui.Components.blur3.capture.IBlur3Hash;

/** Draws only backing material. The framework draws the row, controls and message text afterward. */
public final class CrystalGlassSurface {
    private static final int ICE = 0xfff5faff;
    private static final int WATER = 0xffedf7ff;
    private static final int CARD_TINT = 0x00f9f9f9;
    private static final int FROSTED_SETTINGS_CARD_TINT = 0x00eee9e2;
    private static final float LIST_OPACITY = .27f;
    private static final Paint waterPaint = new Paint(Paint.FILTER_BITMAP_FLAG);
    private static final Paint materialPaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private static final Paint edgePaint = new Paint(Paint.ANTI_ALIAS_FLAG);
    private static final RectF backgroundBounds = new RectF();
    private static final RectF coveredImageBounds = new RectF();
    private static final RectF shadowBounds = new RectF();
    private static final Path shape = new Path();
    private static final float[] radii = new float[8];
    private static final Matrix edgeMatrix = new Matrix();
    private static final LinearGradient edge = new LinearGradient(0, 0, .24f, 1,
            new int[]{0xc0ffffff, 0x54ffffff, 0x2277828b}, new float[]{0, .47f, 1}, Shader.TileMode.CLAMP);
    private static Bitmap backing;
    private static boolean memoryCallbackRegistered;
    private static WegramCrystalGlass.ButtonMaterial buttonMaterial;

    private CrystalGlassSurface() {}

    public static Drawable pageBackground(Theme.ResourcesProvider provider, int fallbackKey) {
        return new WaterBackground(provider, fallbackKey, true);
    }

    public static Drawable revealPageBackground(Theme.ResourcesProvider provider, int fallbackKey) {
        return new WaterBackground(provider, fallbackKey, false);
    }

    public static boolean isWaterBackground(Drawable drawable) {
        return drawable instanceof WaterBackground && ((WaterBackground) drawable).active();
    }

    public static void drawWaterlight(Canvas canvas, int width, int height) {
        backgroundBounds.set(0, 0, width, height);
        drawWaterlight(canvas, backgroundBounds, 255, null);
    }

    private static void drawWaterlight(Canvas canvas, RectF bounds, int alpha, ColorFilter filter) {
        if (bounds.isEmpty()) return;
        Bitmap image = backing();
        float scale = coverScale(bounds.width(), bounds.height(), image);
        float left = coverOrigin(bounds.left, bounds.width(), image.getWidth(), scale);
        float top = coverOrigin(bounds.top, bounds.height(), image.getHeight(), scale);
        coveredImageBounds.set(left, top, left + image.getWidth() * scale, top + image.getHeight() * scale);
        waterPaint.setAlpha(alpha);
        waterPaint.setColorFilter(filter);
        int saved = canvas.save();
        canvas.clipRect(bounds);
        canvas.drawBitmap(image, null, coveredImageBounds, waterPaint);
        canvas.restoreToCount(saved);
    }

    private static float coverScale(float width, float height, Bitmap image) {
        return Math.max(width / image.getWidth(), height / image.getHeight());
    }

    private static float coverOrigin(float origin, float span, int imageSpan, float scale) {
        return origin + (span - imageSpan * scale) / 2f;
    }

    private static Bitmap backing() {
        if (backing == null && ApplicationLoader.applicationContext != null) {
            if (!memoryCallbackRegistered) {
                ApplicationLoader.applicationContext.registerComponentCallbacks(new ComponentCallbacks2() {
                    @Override public void onConfigurationChanged(@NonNull Configuration config) {}
                    @Override public void onLowMemory() { releaseBacking(); }
                    @Override public void onTrimMemory(int level) {
                        if (level >= TRIM_MEMORY_UI_HIDDEN) releaseBacking();
                    }
                });
                memoryCallbackRegistered = true;
            }
            backing = BitmapFactory.decodeResource(ApplicationLoader.applicationContext.getResources(),
                    R.drawable.wegram_crystal_glass_wallpaper);
        }
        if (backing == null) {
            backing = Bitmap.createBitmap(4, 8, Bitmap.Config.ARGB_8888);
            Paint paint = new Paint();
            paint.setShader(new LinearGradient(0, 0, 4, 8, ICE, WATER, Shader.TileMode.CLAMP));
            new Canvas(backing).drawRect(0, 0, 4, 8, paint);
        }
        return backing;
    }

    private static void releaseBacking() {
        // A pending display list can still draw the previous bitmap.
        backing = null;
    }

    public static int cardFillColor() {
        return cardFillColor(CARD_TINT);
    }

    private static int cardFillColor(int tint) {
        final int transparency = WegramCrystalGlass.materialBackgroundTransparency(WegramCrystalGlass.getCardTransparency());
        return tint | Math.round((100 - transparency) * 2.55f) << 24;
    }

    public static void drawCard(Canvas canvas, View coordinateView, RectF bounds, float radius, Theme.ResourcesProvider provider) {
        drawCard(canvas, coordinateView, bounds, radius, provider, 1f);
    }

    public static void drawCard(Canvas canvas, View coordinateView, RectF bounds, float radius, Theme.ResourcesProvider provider, float alpha) {
        drawCard(canvas, coordinateView, bounds, radius, radius, alpha, provider);
    }

    public static void drawCard(Canvas canvas, View coordinateView, RectF bounds, float topRadius, float bottomRadius,
                                float alpha, Theme.ResourcesProvider provider) {
        drawMaterial(canvas, coordinateView, bounds, topRadius, bottomRadius, alpha, cardFillColor(), provider);
    }

    public static void drawFrostedSettingsCard(Canvas canvas, View coordinateView, RectF bounds, float topRadius,
                                               float bottomRadius, float alpha, Theme.ResourcesProvider provider) {
        drawMaterial(canvas, coordinateView, bounds, topRadius, bottomRadius, alpha,
                cardFillColor(FROSTED_SETTINGS_CARD_TINT), provider);
    }

    public static void drawButton(Canvas canvas, View coordinateView, RectF bounds, float radius,
                                  Theme.ResourcesProvider provider, float alpha) {
        drawButton(canvas, coordinateView, bounds, radius, provider, alpha, WegramCrystalGlass.ButtonMaterial.pressFor(coordinateView));
    }

    public static void drawButton(Canvas canvas, View coordinateView, RectF bounds, float radius,
                                  Theme.ResourcesProvider provider, float alpha, float press) {
        if (!Theme.isWegramCrystalGlass(provider) || alpha <= 0f || bounds.isEmpty()) return;
        if (buttonMaterial == null) buttonMaterial = new WegramCrystalGlass.ButtonMaterial();
        buttonMaterial.draw(canvas, bounds, radius, alpha, press);
    }

    public static void drawListSurface(Canvas canvas, View coordinateView, RectF bounds, float radius, Theme.ResourcesProvider provider) {
        drawListSurface(canvas, coordinateView, bounds, radius, provider, 1f);
    }

    public static void drawListSurface(Canvas canvas, View coordinateView, RectF bounds, float radius, Theme.ResourcesProvider provider, float alpha) {
        drawMaterial(canvas, coordinateView, bounds, radius, radius, alpha, listFillColor(), provider);
    }

    /** A floating list owns its waterlight without filling the rest of its transparent window. */
    public static void drawListPage(Canvas canvas, View coordinateView, RectF bounds, float topRadius, Theme.ResourcesProvider provider) {
        drawMaterial(canvas, coordinateView, bounds, topRadius, 0, 1f, listFillColor(), provider, true);
    }

    /** Inputs baked into the main list's stationary waterlight and surface display list. */
    public static boolean addListBackdropCaptureHash(IBlur3Hash hash, View host) {
        final Drawable background = host.getBackground();
        if (!isWaterBackground(background)) return false;
        hash.add(Theme.getThemeGenerationId());
        hash.add(listFillColor());
        hash.add(WegramCrystalGlass.materialHighlightAlpha(255f));
        hash.addF(AndroidUtilities.dpf2(1f));
        final Rect water = background.getBounds();
        hash.add(water.left);
        hash.add(water.top);
        hash.add(water.right);
        hash.add(water.bottom);
        return true;
    }

    private static int listFillColor() {
        final int transparency = WegramCrystalGlass.materialBackgroundTransparency(Math.round((1f - LIST_OPACITY) * 100f));
        return CARD_TINT | Math.round((100 - transparency) * 2.55f) << 24;
    }

    private static void drawMaterial(Canvas canvas, View coordinateView, RectF bounds, float topRadius, float bottomRadius,
                                     float alpha, int fill, Theme.ResourcesProvider provider) {
        drawMaterial(canvas, coordinateView, bounds, topRadius, bottomRadius, alpha, fill, provider, false);
    }

    private static void drawMaterial(Canvas canvas, View coordinateView, RectF bounds, float topRadius, float bottomRadius,
                                     float alpha, int fill, Theme.ResourcesProvider provider, boolean ownWaterlight) {
        if (!Theme.isWegramCrystalGlass(provider) || bounds.isEmpty() || alpha <= 0f) return;
        for (int i = 0; i < 4; i++) radii[i] = topRadius;
        for (int i = 4; i < 8; i++) radii[i] = bottomRadius;
        shape.rewind();
        shape.addRoundRect(bounds, radii, Path.Direction.CW);

        if (bottomRadius > 0) {
            shadowBounds.set(bounds.left + AndroidUtilities.dpf2(.6f), bounds.bottom - AndroidUtilities.dpf2(1.2f),
                    bounds.right - AndroidUtilities.dpf2(.6f), bounds.bottom + AndroidUtilities.dpf2(1f));
            materialPaint.setColor(0x63696c);
            materialPaint.setAlpha(Math.round(13 * alpha));
            canvas.drawRoundRect(shadowBounds, bottomRadius, bottomRadius, materialPaint);
        }

        if (ownWaterlight) {
            final int save = canvas.save();
            canvas.clipPath(shape);
            canvas.drawColor(WATER);
            backgroundBounds.set(0, 0, coordinateView.getWidth(), coordinateView.getHeight());
            drawWaterlight(canvas, backgroundBounds, Math.round(255 * alpha), null);
            canvas.restoreToCount(save);
        }
        materialPaint.setColor(fill);
        materialPaint.setAlpha(Math.round((fill >>> 24) * alpha));
        canvas.drawPath(shape, materialPaint);

        edgeMatrix.setScale(bounds.width(), bounds.height());
        edgeMatrix.postTranslate(bounds.left, bounds.top);
        edge.setLocalMatrix(edgeMatrix);
        edgePaint.setShader(edge);
        edgePaint.setStyle(Paint.Style.STROKE);
        edgePaint.setStrokeWidth(AndroidUtilities.dpf2(.55f));
        edgePaint.setAlpha(WegramCrystalGlass.materialHighlightAlpha(255 * alpha));
        canvas.drawPath(shape, edgePaint);
    }

    private static final class WaterBackground extends Drawable {
        private final Theme.ResourcesProvider provider;
        private final int fallbackKey;
        private final boolean drawsArtwork;
        private int alpha = 255;
        private ColorFilter filter;

        WaterBackground(Theme.ResourcesProvider provider, int fallbackKey, boolean drawsArtwork) {
            this.provider = provider;
            this.fallbackKey = fallbackKey;
            this.drawsArtwork = drawsArtwork;
        }

        boolean active() { return drawsArtwork && Theme.isWegramCrystalGlass(provider); }

        @Override
        public void draw(@NonNull Canvas canvas) {
            backgroundBounds.set(getBounds());
            if (Theme.isWegramCrystalGlass(provider)) {
                if (drawsArtwork) drawWaterlight(canvas, backgroundBounds, alpha, filter);
            } else {
                if (fallbackKey < 0) return;
                int color = Theme.getColor(fallbackKey, provider);
                waterPaint.setColor(color);
                waterPaint.setAlpha(Math.round(alpha * (color >>> 24) / 255f));
                waterPaint.setColorFilter(filter);
                canvas.drawRect(backgroundBounds, waterPaint);
            }
        }

        @Override public void setAlpha(int value) {
            if (alpha != value) { alpha = value; invalidateSelf(); }
        }
        @Override public void setColorFilter(ColorFilter value) { filter = value; invalidateSelf(); }
        @Override public int getOpacity() { return PixelFormat.TRANSLUCENT; }
    }
}
