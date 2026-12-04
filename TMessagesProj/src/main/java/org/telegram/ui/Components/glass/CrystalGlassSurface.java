package org.telegram.ui.Components.glass;

import android.content.ComponentCallbacks2;
import android.content.res.Configuration;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.BitmapShader;
import android.graphics.Canvas;
import android.graphics.ColorFilter;
import android.graphics.LinearGradient;
import android.graphics.Matrix;
import android.graphics.Paint;
import android.graphics.Path;
import android.graphics.PixelFormat;
import android.graphics.Rect;
import android.graphics.RectF;
import android.graphics.RuntimeShader;
import android.graphics.Shader;
import android.graphics.drawable.Drawable;
import android.os.Build;
import android.view.View;
import android.view.ViewParent;

import androidx.annotation.NonNull;
import androidx.annotation.RequiresApi;

import org.telegram.messenger.AndroidUtilities;
import org.telegram.messenger.ApplicationLoader;
import org.telegram.messenger.R;
import org.telegram.ui.ActionBar.Theme;
import org.telegram.ui.Components.blur3.capture.IBlur3Hash;
import org.telegram.ui.Components.SizeNotifierFrameLayout;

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
    private static final int[] contentLocation = new int[2];
    private static final int[] sampleLocation = new int[2];
    private static final Path shape = new Path();
    private static final float[] radii = new float[8];
    private static final Matrix edgeMatrix = new Matrix();
    private static final LinearGradient edge = new LinearGradient(0, 0, .24f, 1,
            new int[]{0xc0ffffff, 0x54ffffff, 0x2277828b}, new float[]{0, .47f, 1}, Shader.TileMode.CLAMP);
    private static Bitmap backing;
    private static boolean memoryCallbackRegistered;
    private static boolean hardwareResourcesUsed;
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
        // A pending display list can still draw the previous texture. Drop our references without recycling its pixels.
        backing = null;
        if (Build.VERSION.SDK_INT >= 33 && hardwareResourcesUsed) {
            Hardware.release();
            hardwareResourcesUsed = false;
        }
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
        buttonMaterial.drawWithWaterlight(canvas, coordinateView, bounds, radius, alpha, press);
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
        if (!isWaterBackground(background)) {
            // Other owners may supply a moving wallpaper through the ancestor lookup.
            return false;
        }
        hash.add(Theme.getThemeGenerationId());
        hash.add(listFillColor());
        hash.add(WegramCrystalGlass.materialHighlightAlpha(255f));
        hash.addF(AndroidUtilities.dpf2(1f));
        final boolean sample = Build.VERSION.SDK_INT >= 33 && !Hardware.unavailable
                && WegramCrystalGlass.isBackdropBlurEnabled(host);
        hash.add(sample);
        if (sample) {
            final Rect water = background.getBounds();
            hash.add(water.left);
            hash.add(water.top);
            hash.add(water.right);
            hash.add(water.bottom);
            hash.addF(WegramCrystalGlass.materialBlurStrength());
            hash.addF(WegramCrystalGlass.materialRefractionStrength());
        }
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

        int save = canvas.save();
        canvas.clipPath(shape);
        if (ownWaterlight) {
            final int width = coordinateView.getWidth();
            final int height = coordinateView.getHeight();
            if (!canSample(canvas, coordinateView, bounds) || !Hardware.draw(canvas, bounds, width, height, 0, 0, alpha)) {
                canvas.drawColor(WATER);
                backgroundBounds.set(0, 0, width, height);
                drawWaterlight(canvas, backgroundBounds, Math.round(255 * alpha), null);
            }
        } else {
            drawSample(canvas, coordinateView, bounds, alpha);
        }
        materialPaint.setColor(fill);
        materialPaint.setAlpha(Math.round((fill >>> 24) * alpha));
        canvas.drawRect(bounds, materialPaint);
        canvas.restoreToCount(save);

        edgeMatrix.setScale(bounds.width(), bounds.height());
        edgeMatrix.postTranslate(bounds.left, bounds.top);
        edge.setLocalMatrix(edgeMatrix);
        edgePaint.setShader(edge);
        edgePaint.setStyle(Paint.Style.STROKE);
        edgePaint.setStrokeWidth(AndroidUtilities.dpf2(.55f));
        edgePaint.setAlpha(WegramCrystalGlass.materialHighlightAlpha(255 * alpha));
        canvas.drawPath(shape, edgePaint);
    }

    /** Draws a lookup of the actual shared backdrop; the caller clips it to its native shape. */
    public static boolean drawSample(Canvas canvas, View coordinateView, RectF bounds, float alpha) {
        return drawBackdrop(canvas, coordinateView, bounds, null, null, false, false, alpha);
    }

    /** Draws only the refracted inner edge. The caller supplies and clips to the native bubble path. */
    public static boolean drawBubbleRefraction(Canvas canvas, View coordinateView, Path path, RectF body,
                                               float[] radii, boolean outgoing, boolean tail, float alpha) {
        if (path == null || radii == null || radii.length < 4 || alpha <= 0f) return false;
        return drawBackdrop(canvas, coordinateView, body, path, radii, outgoing, tail, alpha);
    }

    private static boolean drawBackdrop(Canvas canvas, View coordinateView, RectF bounds, Path bubblePath,
                                        float[] bubbleRadii, boolean outgoing, boolean tail, float alpha) {
        if (!canSample(canvas, coordinateView, bounds)) return false;
        View root = coordinateView;
        while (root != null) {
            View drawableOwner = root;
            Drawable background = root.getBackground();
            if (!isWaterBackground(background) && root instanceof SizeNotifierFrameLayout) {
                SizeNotifierFrameLayout wallpaperHost = (SizeNotifierFrameLayout) root;
                background = wallpaperHost.getBackgroundImage();
                drawableOwner = wallpaperHost.backgroundView;
            }
            if (isWaterBackground(background)) {
                Rect water = background.getBounds();
                if (water.isEmpty() || drawableOwner == null || !drawableOwner.isAttachedToWindow()) return false;
                drawableOwner.getLocationInWindow(sampleLocation);
                coordinateView.getLocationInWindow(contentLocation);
                final int x = sampleLocation[0] - contentLocation[0] + water.left;
                final int y = sampleLocation[1] - contentLocation[1] + water.top;
                if (bubblePath != null) {
                    return Hardware.drawBubble(canvas, bubblePath, bounds, bubbleRadii, outgoing, tail,
                            water.width(), water.height(), x, y, alpha);
                }
                return Hardware.draw(canvas, bounds, water.width(), water.height(), x, y, alpha);
            }
            ViewParent parent = root.getParent();
            root = parent instanceof View ? (View) parent : null;
        }
        return false;
    }

    private static boolean canSample(Canvas canvas, View coordinateView, RectF bounds) {
        return !bounds.isEmpty() && canvas.isHardwareAccelerated() && Build.VERSION.SDK_INT >= 33
                && WegramCrystalGlass.isBackdropBlurEnabled(coordinateView);
    }

    @RequiresApi(33)
    private static final class Hardware {
        private static Bitmap image;
        private static BitmapShader texture;
        private static final Matrix placement = new Matrix();
        private static final Paint paint = new Paint(Paint.ANTI_ALIAS_FLAG | Paint.FILTER_BITMAP_FLAG);
        private static final Paint bubblePaint = new Paint(Paint.ANTI_ALIAS_FLAG | Paint.FILTER_BITMAP_FLAG);
        private static final String BUBBLE_LENS = "uniform shader water; uniform float4 area; " +
                "uniform float4 bubbleLens; uniform float4 bubbleRadii; " +
                "half4 main(float2 p) { " +
                "float2 center = (area.xy + area.zw) * 0.5; " +
                "float2 halfSize = max((area.zw - area.xy) * 0.5, float2(1.0)); " +
                "float2 local = p - center; " +
                "float r = local.x < 0.0 ? (local.y < 0.0 ? bubbleRadii.x : bubbleRadii.w) " +
                "                          : (local.y < 0.0 ? bubbleRadii.y : bubbleRadii.z); " +
                "r = clamp(r, 0.0, min(halfSize.x, halfSize.y)); " +
                "float2 rounded = abs(local) - halfSize + float2(r); " +
                "float2 corner = max(rounded, float2(0.0)); " +
                "float cornerLength = length(corner); " +
                "float signedDistance = cornerLength + min(max(rounded.x, rounded.y), 0.0) - r; " +
                "float edge = 1.0 - smoothstep(0.0, bubbleLens.x, max(0.0, -signedDistance)); " +
                "float2 normal = cornerLength > 0.0001 ? corner / cornerLength : " +
                "    (rounded.x > rounded.y ? float2(1.0, 0.0) : float2(0.0, 1.0)); " +
                "normal *= sign(local); " +
                // The body normal does not describe the native elliptical tail. Ease into an unwarped sample there.
                "float tail = abs(bubbleLens.z) * " +
                "    smoothstep(halfSize.x - bubbleLens.x, halfSize.x, local.x * bubbleLens.z) * " +
                "    smoothstep(bubbleLens.w - bubbleLens.x, bubbleLens.w, p.y); " +
                "float2 lookup = p + normal * (edge * bubbleLens.y * (1.0 - tail)); " +
                "return half4(water.eval(lookup) * (0.72 * edge)); } ";

        private static String shaderSource(boolean developer) {
            return "uniform shader water; uniform float4 area; uniform float stepSize; " +
                (developer ? "uniform float lensStepSize; uniform float refractionStrength; " : "") +
                "half4 main(float2 p) { " +
                "float2 center = (area.xy + area.zw) * 0.5; " +
                "float2 halfSize = max((area.zw - area.xy) * 0.5, float2(1.0)); " +
                "float2 u = (p - center) / halfSize; " +
                "float edge = min(halfSize.x - abs(p.x - center.x), halfSize.y - abs(p.y - center.y)); " +
                (developer ? "float band = 1.0 - smoothstep(0.0, lensStepSize * 2.6, edge); "
                        : "float band = 1.0 - smoothstep(0.0, stepSize * 2.6, edge); ") +
                (developer ? "float2 q = p + u * band * lensStepSize * 1.65 * refractionStrength; "
                        : "float2 q = p + u * band * stepSize * 1.65; ") +
                "float2 dx = float2(stepSize, 0.0); float2 dy = float2(0.0, stepSize); " +
                "return half4(water.eval(q) * 0.40 + (water.eval(q+dx) + water.eval(q-dx) + " +
                "water.eval(q+dy) + water.eval(q-dy)) * 0.15); }";
        }
        private static RuntimeShader shader;
        private static boolean unavailable;
        private static boolean reported;
        private static boolean developerShader;
        private static RuntimeShader bubbleShader;
        private static boolean bubbleUnavailable;
        private static boolean bubbleReported;
        private static int lastWidth, lastHeight, lastX, lastY;
        private static int backdropVersion;
        private static int shaderBackdropVersion = -1;
        private static int bubbleBackdropVersion = -1;
        private static float lastBlur = -1f;
        private static float lastRefraction = -1f;

        static boolean draw(Canvas canvas, RectF bounds, int width, int height, int x, int y, float alpha) {
            if (unavailable) return false;
            hardwareResourcesUsed = true;
            try {
                prepareBackdrop(bounds, width, height, x, y);
                paint.setShader(shader);
                paint.setAlpha(Math.round(255 * alpha));
                canvas.drawRect(bounds, paint);
                reportFirstSample();
                return true;
            } catch (IllegalArgumentException | IllegalStateException e) {
                return abandonSampling();
            }
        }

        static boolean drawBubble(Canvas canvas, Path path, RectF body, float[] radii, boolean outgoing,
                                  boolean tail, int width, int height, int x, int y, float alpha) {
            if (bubbleUnavailable) return false;
            hardwareResourcesUsed = true;
            try {
                if (bubbleShader == null) {
                    bubbleShader = new RuntimeShader(BUBBLE_LENS);
                    bubblePaint.setStyle(Paint.Style.STROKE);
                    bubblePaint.setStrokeJoin(Paint.Join.ROUND);
                }
                prepareTexture(width, height, x, y);
                if (bubbleBackdropVersion != backdropVersion) {
                    bubbleShader.setInputShader("water", texture);
                    bubbleBackdropVersion = backdropVersion;
                }
                final float band = AndroidUtilities.dpf2(5f);
                final float strength = band * WegramCrystalGlass.materialRefractionStrength();
                final float tailStart = body.bottom - AndroidUtilities.dp(6) - AndroidUtilities.dp(3);
                bubbleShader.setFloatUniform("area", body.left, body.top, body.right, body.bottom);
                bubbleShader.setFloatUniform("bubbleLens", band, strength, tail ? (outgoing ? 1f : -1f) : 0f, tailStart);
                bubbleShader.setFloatUniform("bubbleRadii", radii[0], radii[1], radii[2], radii[3]);
                bubblePaint.setShader(bubbleShader);
                bubblePaint.setStrokeWidth(2f * band);
                bubblePaint.setAlpha(Math.round(255 * alpha));
                canvas.drawPath(path, bubblePaint);
                if (!bubbleReported) {
                    bubbleReported = true;
                    android.util.Log.i("WegramCrystalV41", "route=bubble-AGSL water=shared sdk=" + Build.VERSION.SDK_INT);
                }
                return true;
            } catch (IllegalArgumentException | IllegalStateException e) {
                bubbleUnavailable = true;
                android.util.Log.w("WegramCrystalV41", "route=bubble-fallback sdk=" + Build.VERSION.SDK_INT);
                return false;
            }
        }

        private static void prepareBackdrop(RectF bounds, int width, int height, int x, int y) {
            if (shader == null) {
                developerShader = WegramCrystalGlass.isDeveloperTuningEnabled();
                shader = new RuntimeShader(shaderSource(developerShader));
                shader.setFloatUniform("stepSize", AndroidUtilities.dpf2(2.8f));
                if (developerShader) shader.setFloatUniform("lensStepSize", AndroidUtilities.dpf2(2.8f));
            }
            if (developerShader) {
                final float blur = WegramCrystalGlass.materialBlurStrength();
                if (lastBlur != blur) {
                    shader.setFloatUniform("stepSize", AndroidUtilities.dpf2(2.8f) * blur);
                    lastBlur = blur;
                }
                final float refraction = WegramCrystalGlass.materialRefractionStrength();
                if (lastRefraction != refraction) {
                    shader.setFloatUniform("refractionStrength", refraction);
                    lastRefraction = refraction;
                }
            }
            prepareTexture(width, height, x, y);
            if (shaderBackdropVersion != backdropVersion) {
                shader.setInputShader("water", texture);
                shaderBackdropVersion = backdropVersion;
            }
            shader.setFloatUniform("area", bounds.left, bounds.top, bounds.right, bounds.bottom);
        }

        private static void prepareTexture(int width, int height, int x, int y) {
            if (texture == null) {
                image = backing();
                texture = new BitmapShader(image, Shader.TileMode.CLAMP, Shader.TileMode.CLAMP);
                lastWidth = 0;
            }
            if (width != lastWidth || height != lastHeight || x != lastX || y != lastY) {
                float scale = coverScale(width, height, image);
                placement.setScale(scale, scale);
                placement.postTranslate(coverOrigin(x, width, image.getWidth(), scale),
                        coverOrigin(y, height, image.getHeight(), scale));
                texture.setLocalMatrix(placement);
                lastWidth = width;
                lastHeight = height;
                lastX = x;
                lastY = y;
                backdropVersion++;
            }
        }

        static void release() {
            paint.setShader(null);
            bubblePaint.setShader(null);
            shader = null;
            bubbleShader = null;
            texture = null;
            image = null;
            shaderBackdropVersion = -1;
            bubbleBackdropVersion = -1;
            lastBlur = -1f;
            lastRefraction = -1f;
        }

        private static void reportFirstSample() {
            if (!reported) {
                reported = true;
                android.util.Log.i("WegramCrystalV4", "route=AGSL water=shared sdk=" + Build.VERSION.SDK_INT);
            }
        }

        private static boolean abandonSampling() {
            unavailable = true;
            android.util.Log.w("WegramCrystalV4", "route=fallback sdk=" + Build.VERSION.SDK_INT);
            return false;
        }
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
