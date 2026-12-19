// SPDX-License-Identifier: GPL-2.0-or-later
package org.telegram.messenger;

import android.content.ContentResolver;
import android.content.Context;
import android.content.res.AssetFileDescriptor;
import android.graphics.Bitmap;
import android.graphics.BitmapFactory;
import android.graphics.BitmapShader;
import android.graphics.Canvas;
import android.graphics.Matrix;
import android.graphics.Paint;
import android.graphics.Rect;
import android.graphics.RectF;
import android.graphics.Shader;
import android.net.Uri;
import android.view.View;

import androidx.exifinterface.media.ExifInterface;

import java.io.File;
import java.io.IOException;
import java.io.InputStream;
import java.io.RandomAccessFile;

/** Imports one system-picked list background, preserving the full image and its aspect ratio. */
public final class WegramListPhoto {
    private static final int WIDTH = 1080;
    private static final int HEIGHT = 2400;
    private static final int MAX_BYTES = 24 * 1024 * 1024;
    private static final int MAX_SIDE = 32768;
    private static final long MAX_DECODED_PIXELS = 4L * 1024 * 1024;

    public static final float BLUR_START = .10f;
    public static final float BLUR_END = .30f;

    // Four adjacent radii at the normal 270px sample width, equivalent to 0..16 on a 1080px page.
    private static int blurLevels(int sampleWidth) {
        return Math.max(1, Math.round(sampleWidth * 16f / WIDTH));
    }

    private static int blurRow(float start, float end, int level, int levels) {
        return Math.round(start + (end - start) * level / levels);
    }

    private static int blurWeight(int y, int from, int to) {
        float t = (y + .5f - from) / (to - from);
        return Math.round(255 * t * t * (3f - 2f * t));
    }

    private WegramListPhoto() {}

    // Measure the window, including the bars, rather than using the height of the source image.
    public static float screenAspect(View view) {
        View root = view != null ? view.getRootView() : null;
        int width = root != null ? root.getWidth() : 0, height = root != null ? root.getHeight() : 0;
        if (width <= 0 || height <= 0) {
            width = AndroidUtilities.displaySize.x;
            height = AndroidUtilities.displaySize.y;
        }
        return width > 0 && height > 0 ? Math.min(4f, (float) height / width) : 16f / 9f;
    }

    /** Leave the normalized photo untouched for local storage and later orientation changes. */
    public static Bitmap preview(Bitmap photo, float aspect) {
        int width = Math.min(photo.getWidth(), 480);
        int height = Math.max(1, Math.round(photo.getHeight() * (float) width / photo.getWidth()));
        Bitmap small = Bitmap.createBitmap(width, height, Bitmap.Config.ARGB_8888);
        new Canvas(small).drawBitmap(photo, null, new Rect(0, 0, width, height), new Paint(Paint.FILTER_BITMAP_FLAG));
        return soften(small, aspect);
    }

    /** Worker only. Soften the decoded pixels in place, leaving the saved JPEG available for other window sizes. */
    public static Bitmap soften(Bitmap image, float aspect) {
        int width = image.getWidth(), height = image.getHeight();
        float pageHeight = width * aspect;
        float start = pageHeight * BLUR_START, end = pageHeight * BLUR_END;
        int rows = Math.max(height, (int) Math.ceil(end) + 1);
        Paint paint = new Paint(Paint.FILTER_BITMAP_FLAG);
        if (rows > height) {
            // A panorama can end inside the transition. Continue its last row before softening it.
            Bitmap extended = Bitmap.createBitmap(width, rows, Bitmap.Config.ARGB_8888);
            Canvas target = new Canvas(extended);
            target.drawBitmap(image, null, new Rect(0, 0, width, height), paint);
            target.drawBitmap(image, new Rect(0, height - 1, width, height), new Rect(0, height, width, rows), paint);
            image.recycle();
            image = extended;
        }
        // Use a fresh copy of the same sample at each radius. Never blur a previous level again.
        int sampleWidth = Math.min(width, 270);
        int sampleHeight = Math.max(1, Math.round(rows * (float) sampleWidth / width));
        int levels = blurLevels(sampleWidth);
        Bitmap source = Bitmap.createBitmap(sampleWidth, sampleHeight, Bitmap.Config.ARGB_8888);
        try {
            new Canvas(source).drawBitmap(image, null, new Rect(0, 0, sampleWidth, sampleHeight), paint);
            Canvas target = new Canvas(image);
            Matrix scale = new Matrix();
            scale.setScale((float) width / sampleWidth, (float) rows / sampleHeight);
            for (int level = 1; level <= levels; level++) {
                Bitmap soft = source.copy(Bitmap.Config.ARGB_8888, true);
                try {
                    Utilities.stackBlurBitmap(soft, level);
                    BitmapShader shader = new BitmapShader(soft, Shader.TileMode.CLAMP, Shader.TileMode.CLAMP);
                    shader.setLocalMatrix(scale);
                    paint.setShader(shader);
                    // Write directly into the cached bitmap. Only the transition needs per-row interpolation.
                    int from = blurRow(start, end, level - 1, levels);
                    int to = blurRow(start, end, level, levels);
                    for (int y = from; y < to; y++) {
                        paint.setAlpha(blurWeight(y, from, to));
                        target.drawRect(0, y, width, y + 1, paint);
                    }
                    paint.setAlpha(255);
                    int next = level == levels ? rows : blurRow(start, end, level + 1, levels);
                    if (next > to) target.drawRect(0, to, width, next, paint);
                } finally {
                    paint.setShader(null);
                    soft.recycle();
                }
            }
            image.setHasAlpha(false);
            return image;
        } finally {
            source.recycle();
        }
    }

    /** Worker thread only. The caller owns the returned mutable software bitmap. */
    public static Bitmap read(Uri uri, int backgroundColor) throws IOException {
        if (uri == null || !ContentResolver.SCHEME_CONTENT.equals(uri.getScheme())
                || AndroidUtilities.isUnsafeShareUri(uri)) {
            throw new IOException("Invalid list background source");
        }
        Context app = ApplicationLoader.applicationContext;
        File scratch = File.createTempFile("wg-list-", ".tmp", app.getCacheDir());
        try (RandomAccessFile file = new RandomAccessFile(scratch, "rw")) {
            // Keep a single seekable snapshot even for a pipe. Unlink before copying any private bytes.
            if (!scratch.delete()) throw new IOException("Cannot isolate list background");
            copy(app.getContentResolver(), uri, file);
            file.seek(0);
            ExifInterface exif = new ExifInterface(file.getFD());
            int rotation = exif.getRotationDegrees();
            boolean flipped = exif.isFlipped();
            file.seek(0);
            Bitmap source = decode(file);
            try {
                return render(source, rotation, flipped, backgroundColor);
            } finally {
                source.recycle();
            }
        } catch (RuntimeException | OutOfMemoryError error) {
            throw new IOException("Could not decode list background", error);
        }
    }

    private static void copy(ContentResolver resolver, Uri uri, RandomAccessFile file) throws IOException {
        try (AssetFileDescriptor asset = resolver.openAssetFileDescriptor(uri, "r")) {
            if (asset == null || !AndroidUtilities.isSafeShareDescriptor(uri, asset.getParcelFileDescriptor())
                    || asset.getLength() > MAX_BYTES) {
                throw new IOException("Invalid list background file");
            }
            try (InputStream stream = asset.createInputStream()) {
                byte[] buffer = new byte[32768];
                int total = 0;
                for (int n; (n = stream.read(buffer)) != -1;) {
                    if (n == 0 || n > MAX_BYTES - total) throw new IOException("Invalid list background size");
                    file.write(buffer, 0, n);
                    total += n;
                }
                if (total == 0) throw new IOException("Empty list background");
            }
        }
    }

    private static Bitmap decode(RandomAccessFile file) throws IOException {
        BitmapFactory.Options options = new BitmapFactory.Options();
        options.inJustDecodeBounds = true;
        options.inScaled = false;
        BitmapFactory.decodeFileDescriptor(file.getFD(), null, options);
        int w = options.outWidth, h = options.outHeight;
        if (w < 1 || h < 1 || w > MAX_SIDE || h > MAX_SIDE) {
            throw new IOException("Invalid list background dimensions");
        }
        int sample = 1;
        while ((long) ((w + sample - 1) / sample) * ((h + sample - 1) / sample) > MAX_DECODED_PIXELS) {
            sample *= 2;
        }
        file.seek(0);
        options.inJustDecodeBounds = false;
        options.inPreferredConfig = Bitmap.Config.ARGB_8888;
        options.inSampleSize = sample;
        Bitmap image = BitmapFactory.decodeFileDescriptor(file.getFD(), null, options);
        if (image == null) throw new IOException("Cannot decode list background");
        if ((long) image.getWidth() * image.getHeight() > MAX_DECODED_PIXELS) {
            image.recycle();
            throw new IOException("List background exceeds the decoded size limit");
        }
        return image;
    }

    private static float outputScale(int width, int height) {
        return Math.min(1f, Math.min((float) WIDTH / width, (float) HEIGHT / height));
    }

    private static Bitmap render(Bitmap source, int rotation, boolean flipped, int backgroundColor) {
        boolean swap = rotation == 90 || rotation == 270;
        int width = swap ? source.getHeight() : source.getWidth();
        int height = swap ? source.getWidth() : source.getHeight();
        float scale = outputScale(width, height);
        int outWidth = Math.max(1, Math.round(width * scale));
        int outHeight = Math.max(1, Math.round(height * scale));
        Bitmap output = Bitmap.createBitmap(outWidth, outHeight, Bitmap.Config.ARGB_8888);
        Canvas canvas = new Canvas(output);
        // Flatten transparency onto the active page color before preview and JPEG encoding.
        canvas.drawColor(backgroundColor | 0xff000000);
        canvas.translate(outWidth / 2f, outHeight / 2f);
        canvas.rotate(rotation);
        // ExifInterface expresses mirrored rotations as a horizontal flip before rotation.
        if (flipped) canvas.scale(-1f, 1f);
        // Map to the rounded output bounds exactly, including half-pixel centers for odd dimensions.
        float halfW = (swap ? outHeight : outWidth) / 2f;
        float halfH = (swap ? outWidth : outHeight) / 2f;
        canvas.drawBitmap(source, null, new RectF(-halfW, -halfH, halfW, halfH), new Paint(Paint.FILTER_BITMAP_FLAG));
        output.setHasAlpha(false);
        return output;
    }
}
