// SPDX-License-Identifier: GPL-2.0-or-later

package org.telegram.ui;

import android.animation.ValueAnimator;
import android.content.res.AssetManager;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Canvas;
import android.graphics.LinearGradient;
import android.graphics.Paint;
import android.graphics.Rect;
import android.graphics.RectF;
import android.graphics.Shader;
import android.os.Build;
import android.os.SystemClock;
import android.view.View;

import androidx.core.graphics.ColorUtils;

import org.telegram.messenger.AndroidUtilities;
import org.telegram.messenger.LocaleController;
import org.telegram.messenger.Utilities;
import org.telegram.messenger.WegramListBackgrounds;
import org.telegram.messenger.WegramListPhoto;
import org.telegram.ui.ActionBar.Theme;
import org.telegram.ui.ActionBar.WegramBubblePalette;
import org.telegram.utils.glass.GlassCaptureSignature;

import java.io.IOException;
import java.io.InputStream;
import java.util.Objects;
import java.util.WeakHashMap;

/** Shared viewport background for built-in and user-selected list artwork. */
final class WegramDialogsHeader {
    private static final int ARTWORK_WIDTH = 1080;
    private static final float TINT_END = .50f;
    private static final long REVEAL_DURATION_MS = 140L;
    private static final Paint artworkPaint = new Paint(Paint.FILTER_BITMAP_FLAG);
    private static final Paint surfacePaint = new Paint();
    private static final RectF artworkBounds = new RectF();
    private static final Rect bottomRow = new Rect();
    private static final WeakHashMap<View, Boolean> waitingViews = new WeakHashMap<>();
    private static String asset;
    private static Bitmap bitmap;
    private static float artworkAspect;
    private static int bitmapSampleSize;
    private static int loadingSampleSize;
    private static Runnable pendingDecode;
    private static int failedSampleSizes;
    private static long revealUntil;
    private static long generation;

    private WegramDialogsHeader() {
    }

    // The six original illustrations have their own baked softness and tuned color stops.
    // Generated artwork follows the same window-relative recipe on every page.
    private enum Palette {
        // BEGIN generated Wegram headerShades
        EXTRA_DRAGON_RIDER(0x1A1116, 100),
        EXTRA_MISTY_ISLE_WHALE(0xF6F9F8, 100),
        EXTRA_STARRY_REVERIE(0x0B1730, 78),
        EXTRA_SILVER_DUNES(0xF5F6F8, 100),
        // END generated Wegram headerShades
        BOOK_PAVILION(0xFCF6E8, ROW_SHADE_STOPS, 0, 0, 26, 119, 147, 142, 55, 0, 0),
        PISTACHIO_CHERRY(0xFFFFFF, LIST_STOPS, 120, 145, 204, 198, 110, 69, 0),
        LAVENDER_ROSE(0xF2EDFA, LIST_STOPS, 0, 38, 188, 137, 26, 0, 0),
        OBSIDIAN_GOLD(0x18171C, LIST_STOPS, 140, 170, 195, 182, 38, 0, 0),
        MISTY_CELADON(0x34484B, ROW_SHADE_STOPS, 0, 0, 26, 128, 129, 88, 66, 0, 0);

        final int dim;
        final int[] colors;
        final float[] stops;

        Palette(int rgb, int brightness) {
            dim = Math.round(255 * (100 - brightness) / 100f) << 24;
            stops = null;
            colors = new int[33];
            float peak = (WegramListPhoto.BLUR_END - WegramListPhoto.BLUR_START) / (TINT_END - WegramListPhoto.BLUR_START);
            for (int i = 0; i < colors.length; i++) {
                // Match the blur ramp, then ease the tint back into the artwork by mid-screen.
                float t = i / (float) (colors.length - 1);
                t = Math.min(t / peak, (1f - t) / (1f - peak));
                colors[i] = rgb | (Math.round(94 * t * t * (3f - 2f * t)) << 24);
            }
        }

        Palette(int rgb, float[] stops, int... opacity) {
            dim = 0;
            this.stops = stops;
            colors = new int[opacity.length];
            for (int i = 0; i < colors.length; i++) {
                colors[i] = rgb | (opacity[i] << 24);
            }
        }

        static Palette forAsset(String name) {
            if (name == null) return null;
            return switch (name) {
                // BEGIN generated Wegram headerLookup
                case "wegram_root_bg_dragon_rider.jpg" -> Palette.EXTRA_DRAGON_RIDER;
                case "wegram_root_bg_misty_isle_whale.jpg" -> Palette.EXTRA_MISTY_ISLE_WHALE;
                case "wegram_root_bg_starry_reverie.jpg" -> Palette.EXTRA_STARRY_REVERIE;
                case "wegram_root_bg_silver_dunes.jpg" -> Palette.EXTRA_SILVER_DUNES;
                // END generated Wegram headerLookup
                case "wegram_root_bg_book_pavilion.jpg" -> Palette.BOOK_PAVILION;
                case "wegram_root_bg_pistachio_cherry.jpg" -> PISTACHIO_CHERRY;
                case "wegram_root_bg_apricot_rose.jpg" -> LAVENDER_ROSE;
                case "wegram_root_bg_obsidian_gold.jpg" -> OBSIDIAN_GOLD;
                case "wegram_root_bg_misty_celadon.jpg" -> MISTY_CELADON;
                default -> null;
            };
        }

        // Worker only. The last row, visible artwork and glass captures share these exact pixels.
        void apply(Bitmap image, float aspect) {
            Canvas canvas = new Canvas(image);
            if (dim != 0) canvas.drawColor(dim);
            final int width = image.getWidth();
            final float start = stops == null ? width * aspect * WegramListPhoto.BLUR_START : 0f;
            final float end = stops == null ? width * aspect * TINT_END : width * 990f / ARTWORK_WIDTH;
            Paint paint = new Paint();
            paint.setShader(new LinearGradient(0, start, 0, end, colors, stops, Shader.TileMode.CLAMP));
            canvas.drawRect(0, start, width, end, paint);
        }
    }

    private static final float[] LIST_STOPS = {0f, .15f, .29f, .45f, .60f, .77f, 1f};
    private static final float[] ROW_SHADE_STOPS = {0f, .24f, .26f, .305f, .36f, .45f, .60f, .77f, 1f};

    static boolean usesAppTheme(Theme.ResourcesProvider resourcesProvider) {
        return Theme.getEffectiveTheme(resourcesProvider) == Theme.getActiveTheme();
    }

    static Bitmap bitmap() {
        return asset != null && asset.equals(Theme.getWegramDialogsHeaderAsset()) ? bitmap : null;
    }

    static float getReadyAlpha(View view) {
        if (bitmap() == null) {
            return 0f;
        }
        final long timeLeft = revealUntil - SystemClock.uptimeMillis();
        if (timeLeft <= 0) {
            return 1f;
        }
        if (view != null && view.isShown()) {
            view.postInvalidateOnAnimation();
        }
        return 1f - (float) timeLeft / REVEAL_DURATION_MS;
    }

    static int getBackgroundColor() {
        return getBackgroundColor(Theme.getWegramPageBackground());
    }

    private static int getBackgroundColor(Theme.WegramPageBackground background) {
        return background == null || WegramListBackgrounds.isPhoto(background.asset())
                ? Theme.getColor(Theme.key_windowBackgroundGray) : background.color();
    }

    /** A single translucent fill over the already softened artwork, including in glass captures. */
    static int cardColor(int nativeColor, float progress) {
        if (progress <= 0f) return nativeColor;
        final Theme.WegramPageBackground background = Theme.getWegramPageBackground();
        if (background == null) return nativeColor;
        final boolean dark = Theme.isCurrentThemeDark();
        int base = getBackgroundColor(background);
        int tint = dark ? liftNightColor(base) : ColorUtils.blendARGB(base, 0xffffffff, .50f);
        int panel = (tint & 0x00ffffff) | 0x80000000;
        return progress >= 1f ? panel : ColorUtils.blendARGB(nativeColor, panel, progress);
    }

    private static int liftNightColor(int base) {
        // Scale all three channels together to preserve the hue and saturation without adding white.
        int r = (base >> 16) & 255, g = (base >> 8) & 255, b = base & 255;
        int peak = Math.max(r, Math.max(g, b));
        if (peak == 0) return base;
        float scale = Math.min(1.25f, Math.min(255, peak + 10) / (float) peak);
        return 0xff000000 | (Math.round(r * scale) << 16) | (Math.round(g * scale) << 8) | Math.round(b * scale);
    }

    static int cardTextColor(int key, int original) {
        if (key != Theme.key_windowBackgroundWhiteGrayText && key != Theme.key_windowBackgroundWhiteGrayText2
                && key != Theme.key_windowBackgroundWhiteGrayText3 && key != Theme.key_windowBackgroundWhiteGrayText4
                && key != Theme.key_windowBackgroundWhiteHintText && key != Theme.key_windowBackgroundWhiteValueText
                && key != Theme.key_windowBackgroundWhiteBlueHeader && key != Theme.key_windowBackgroundWhiteBlueButton
                && key != Theme.key_windowBackgroundWhiteBlueText && key != Theme.key_windowBackgroundWhiteBlueText2
                && key != Theme.key_windowBackgroundWhiteBlueText3 && key != Theme.key_windowBackgroundWhiteBlueText4
                && key != Theme.key_windowBackgroundWhiteLinkText && key != Theme.key_telegram_color_text
                && key != Theme.key_chats_date && key != Theme.key_chats_message
                && key != Theme.key_chats_attachMessage && key != Theme.key_chats_actionMessage) {
            return original;
        }
        String name = Theme.getWegramDialogsHeaderAsset();
        if (name == null) return original;
        // Limiting 50% panel samples on the shipped illustrations, including the first card.
        // Use the selected artwork, not the account's default, and leave personal photos alone.
        int sample = switch (name) {
            case "wegram_root_bg_dragon_rider.jpg" -> 0xff753922;
            case "wegram_root_bg_misty_isle_whale.jpg" -> 0xffc8a897;
            case "wegram_root_bg_starry_reverie.jpg" -> 0xff404655;
            case "wegram_root_bg_silver_dunes.jpg" -> 0xffc3cad6;
            case "wegram_root_bg_amber_sky.jpg" -> 0xffded5cc;
            case "wegram_root_bg_book_pavilion.jpg" -> 0xffe0dfd2;
            case "wegram_root_bg_pistachio_cherry.jpg" -> 0xffecf3ee;
            case "wegram_root_bg_apricot_rose.jpg" -> 0xffe7e4ee;
            case "wegram_root_bg_obsidian_gold.jpg" -> 0xff222024;
            case "wegram_root_bg_misty_celadon.jpg" -> 0xff485d61;
            default -> 0;
        };
        return sample == 0 ? original : WegramBubblePalette.readableText(original, sample, Theme.isCurrentThemeDark());
    }

    /** Record the inputs used by drawForCapture without starting a load or driving the reveal animation. */
    static void addCaptureSignature(GlassCaptureSignature out, View root, float alpha) {
        out.add(alpha);
        if (alpha <= 0f || root == null) return;
        final Bitmap image = bitmap();
        out.add(getBackgroundColor());
        out.add(image != null ? image.getGenerationId() : 0);
        out.add(image != null ? getReadyAlpha(null) : 0f);
        out.add(root.getWidth());
        out.add(root.getHeight());
        out.add(LocaleController.isRTL);
    }

    static boolean draw(Canvas canvas, View view, float top, float bottom, float alpha) {
        final int width = view.getWidth();
        if (width <= 0 || bottom <= Math.max(0, top) || alpha <= 0f) {
            return false;
        }
        prepare(view, width);
        return draw(canvas, bitmap(), width, top, bottom, alpha, getReadyAlpha(view));
    }

    /** Samples the visible page's cached artwork without loading or scheduling a redraw. */
    static boolean drawForCapture(Canvas canvas, View view, float top, float bottom, float alpha) {
        return draw(canvas, bitmap(), view.getWidth(), top, bottom, alpha, getReadyAlpha(null));
    }

    private static boolean draw(Canvas canvas, Bitmap image, int width, float top, float bottom, float alpha, float artworkAlpha) {
        final Theme.WegramPageBackground background = Theme.getWegramPageBackground();
        final float visibleTop = Math.max(0, top);
        if (background == null || width <= 0 || bottom <= visibleTop || alpha <= 0f) {
            return false;
        }
        final float imageAlpha = image != null ? alpha * artworkAlpha : 0f;
        final int save = canvas.save();
        canvas.clipRect(0, visibleTop, width, bottom);
        if (imageAlpha < alpha) {
            // Blend the loading surface under both parts of the image at the same page alpha.
            final float surfaceAlpha = (alpha - imageAlpha) / (1f - imageAlpha);
            surfacePaint.setColor(Theme.multAlpha(getBackgroundColor(background), surfaceAlpha));
            canvas.drawRect(0, visibleTop, width, bottom, surfacePaint);
        }
        if (imageAlpha > 0f) {
            drawArtwork(canvas, image, width, top, bottom, imageAlpha, WegramListBackgrounds.isPhoto(background.asset()));
        }
        canvas.restoreToCount(save);
        return true;
    }

    // Used by the preview, all five root pages and their glass captures. The caller clips to its viewport.
    static void drawArtwork(Canvas canvas, Bitmap image, int width, float top, float bottom, float alpha, boolean photo) {
        final float visibleTop = Math.max(0, top);
        final float artworkBottom = top + width * (float) image.getHeight() / image.getWidth();
        if (!photo && LocaleController.isRTL) {
            canvas.scale(-1, 1, width / 2f, 0);
        }
        artworkPaint.setAlpha(Math.round(255 * alpha));
        if (artworkBottom > visibleTop) {
            artworkBounds.set(0, top, width, artworkBottom);
            canvas.drawBitmap(image, null, artworkBounds, artworkPaint);
        }
        if (bottom > artworkBottom) {
            // Extend the actual last row column by column, without stretching the subject.
            bottomRow.set(0, image.getHeight() - 1, image.getWidth(), image.getHeight());
            artworkBounds.set(0, Math.max(visibleTop, artworkBottom), width, bottom);
            canvas.drawBitmap(image, bottomRow, artworkBounds, artworkPaint);
        }
    }

    static void onResume(View view) {
        if (view != null) {
            failedSampleSizes = 0;
            prepare(view, view.getWidth());
            view.invalidate();
        }
    }

    static void prepare(View view, int width) {
        final String currentAsset = Theme.getWegramDialogsHeaderAsset();
        final boolean photo = WegramListBackgrounds.isPhoto(currentAsset);
        final Palette palette = Palette.forAsset(currentAsset);
        final float aspect = photo || palette != null && palette.stops == null ? WegramListPhoto.screenAspect(view) : 0f;
        if (!Objects.equals(asset, currentAsset) || aspect != artworkAspect) {
            artworkAspect = aspect;
            if (pendingDecode != null) {
                Utilities.themeQueue.cancelRunnable(pendingDecode);
                pendingDecode = null;
            }
            asset = currentAsset;
            bitmap = null;
            bitmapSampleSize = 0;
            loadingSampleSize = 0;
            failedSampleSizes = 0;
            revealUntil = 0;
            generation++;
            waitingViews.clear();
        }
        if (currentAsset == null || width <= 0) {
            return;
        }

        int requestedSampleSize = 1;
        while (!photo && ARTWORK_WIDTH / (requestedSampleSize * 2) >= width) {
            requestedSampleSize *= 2;
        }
        if (bitmapSampleSize != 0 && bitmapSampleSize <= requestedSampleSize
                || (failedSampleSizes & requestedSampleSize) != 0) {
            return;
        }

        waitingViews.put(view, Boolean.TRUE);
        if (loadingSampleSize != 0) {
            return;
        }
        final int requestedSample = loadingSampleSize = requestedSampleSize;
        final int fallbackSample = requestedSample * 2;
        final boolean tryFallback = (bitmapSampleSize == 0 || bitmapSampleSize > fallbackSample)
                && (failedSampleSizes & fallbackSample) == 0;
        final long currentGeneration = ++generation;
        final AssetManager assets = view.getContext().getAssets();
        pendingDecode = () -> {
            final Bitmap preferred = decode(assets, currentAsset, requestedSample, aspect);
            final Bitmap fallback = preferred == null && tryFallback ? decode(assets, currentAsset, fallbackSample, aspect) : null;
            AndroidUtilities.runOnUIThread(() -> {
                if (currentGeneration != generation) {
                    return;
                }
                pendingDecode = null;
                if (!currentAsset.equals(Theme.getWegramDialogsHeaderAsset())) {
                    asset = null;
                    bitmap = null;
                    bitmapSampleSize = 0;
                    failedSampleSizes = 0;
                    revealUntil = 0;
                } else {
                    if (preferred == null) {
                        failedSampleSizes |= requestedSample;
                        if (tryFallback && fallback == null) {
                            failedSampleSizes |= fallbackSample;
                        }
                    }
                    final Bitmap decoded = preferred != null ? preferred : fallback;
                    if (decoded != null) {
                        if (bitmap == null && areAnimationsEnabled()) {
                            revealUntil = SystemClock.uptimeMillis() + REVEAL_DURATION_MS;
                        }
                        bitmap = decoded;
                        bitmapSampleSize = preferred != null ? requestedSample : fallbackSample;
                    }
                }
                loadingSampleSize = 0;
                for (View waitingView : waitingViews.keySet()) {
                    waitingView.invalidate();
                }
                waitingViews.clear();
            });
        };
        if (!Utilities.themeQueue.postRunnable(pendingDecode)) {
            pendingDecode = null;
            loadingSampleSize = 0;
            failedSampleSizes |= requestedSample;
            waitingViews.clear();
        }
    }

    private static boolean areAnimationsEnabled() {
        return Build.VERSION.SDK_INT >= Build.VERSION_CODES.O ? ValueAnimator.areAnimatorsEnabled()
                : AndroidUtilities.getAnimatorDurationScale() > 0f;
    }

    private static Bitmap decode(AssetManager assets, String name, int sample, float aspect) {
        final BitmapFactory.Options options = new BitmapFactory.Options();
        options.inSampleSize = sample;
        options.inScaled = false;
        final Palette palette = Palette.forAsset(name);
        options.inMutable = aspect > 0f || palette != null;
        try (InputStream input = WegramListBackgrounds.open(assets, name)) {
            Bitmap decoded = BitmapFactory.decodeStream(input, null, options);
            if (decoded == null) return null;
            if (aspect > 0f) decoded = WegramListPhoto.soften(decoded, aspect);
            if (palette != null) palette.apply(decoded, aspect);
            return decoded;
        } catch (IOException | RuntimeException | OutOfMemoryError ignored) {
            return null;
        }
    }
}
