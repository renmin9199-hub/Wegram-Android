// SPDX-License-Identifier: GPL-2.0-or-later

package org.telegram.ui;

import android.animation.ValueAnimator;
import android.content.res.AssetManager;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.Canvas;
import android.graphics.Paint;
import android.graphics.RectF;
import android.os.Build;
import android.os.SystemClock;
import android.view.View;

import org.telegram.messenger.AndroidUtilities;
import org.telegram.messenger.LocaleController;
import org.telegram.messenger.Utilities;
import org.telegram.ui.ActionBar.Theme;

import java.io.IOException;
import java.io.InputStream;
import java.util.Objects;
import java.util.WeakHashMap;

/** Shared viewport background for the pages with built-in theme artwork. */
final class WegramDialogsHeader {
    private static final int ARTWORK_WIDTH = 1080;
    private static final int ARTWORK_HEIGHT = 1920;
    private static final long REVEAL_DURATION_MS = 140L;
    private static final Paint artworkPaint = new Paint(Paint.FILTER_BITMAP_FLAG);
    private static final Paint surfacePaint = new Paint();
    private static final RectF artworkBounds = new RectF();
    private static final WeakHashMap<View, Boolean> waitingViews = new WeakHashMap<>();
    private static String asset;
    private static Bitmap bitmap;
    private static int bitmapSampleSize;
    private static int loadingSampleSize;
    private static Runnable pendingDecode;
    private static int failedSampleSizes;
    private static long revealUntil;
    private static long generation;

    private WegramDialogsHeader() {
    }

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
        Theme.WegramPageBackground background = Theme.getWegramPageBackground();
        return background != null ? background.color() : Theme.getColor(Theme.key_windowBackgroundGray);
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
        // The footer color is also the loading fallback for this exact theme.
        final float artworkBottom = top + width * (float) ARTWORK_HEIGHT / ARTWORK_WIDTH;
        final float imageAlpha = image != null && artworkBottom > visibleTop ? alpha * artworkAlpha : 0f;
        final int save = canvas.save();
        canvas.clipRect(0, visibleTop, width, bottom);
        if (imageAlpha == 0f || alpha == 1f && artworkAlpha < 1f) {
            surfacePaint.setColor(Theme.multAlpha(background.color(), alpha));
            canvas.drawRect(0, visibleTop, width, bottom, surfacePaint);
        } else {
            if (bottom > artworkBottom) {
                surfacePaint.setColor(Theme.multAlpha(background.color(), alpha));
                canvas.drawRect(0, artworkBottom, width, bottom, surfacePaint);
            }
            if (imageAlpha < alpha) {
                // Preserve the page transition alpha while the artwork is fading in.
                surfacePaint.setColor(Theme.multAlpha(background.color(), (alpha - imageAlpha) / (1f - imageAlpha)));
                canvas.drawRect(0, visibleTop, width, artworkBottom, surfacePaint);
            }
        }
        if (imageAlpha > 0f) {
            if (LocaleController.isRTL) {
                canvas.scale(-1, 1, width / 2f, 0);
            }
            artworkBounds.set(0, top, width, artworkBottom);
            artworkPaint.setAlpha(Math.round(255 * imageAlpha));
            canvas.drawBitmap(image, null, artworkBounds, artworkPaint);
        }
        canvas.restoreToCount(save);
        return true;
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
        if (!Objects.equals(asset, currentAsset)) {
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
        while (ARTWORK_WIDTH / (requestedSampleSize * 2) >= width) {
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
            final Bitmap preferred = decode(assets, currentAsset, requestedSample);
            final Bitmap fallback = preferred == null && tryFallback ? decode(assets, currentAsset, fallbackSample) : null;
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

    private static Bitmap decode(AssetManager assets, String name, int sample) {
        final BitmapFactory.Options options = new BitmapFactory.Options();
        options.inSampleSize = sample;
        options.inScaled = false;
        try (InputStream input = assets.open(name)) {
            return BitmapFactory.decodeStream(input, null, options);
        } catch (IOException | RuntimeException | OutOfMemoryError ignored) {
            return null;
        }
    }
}
