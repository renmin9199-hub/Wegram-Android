package org.telegram.ui.Components;

import android.graphics.Bitmap;
import android.graphics.BitmapShader;
import android.graphics.Canvas;
import android.graphics.Matrix;
import android.graphics.Paint;
import android.graphics.Shader;
import android.graphics.drawable.BitmapDrawable;

/** A bitmap whose edge artwork is kept visible when the chat is taller than the image. */
public final class WegramEdgeWallpaperDrawable extends BitmapDrawable {
    private final float heightPerWidth;
    private final BitmapShader fittedShader;
    private final Matrix fittedMatrix = new Matrix();
    private int fittedWidth;
    private int fittedHeight;
    private int fittedTop;

    public WegramEdgeWallpaperDrawable(Bitmap bitmap) {
        super(bitmap);
        heightPerWidth = (float) bitmap.getHeight() / bitmap.getWidth();
        fittedShader = new BitmapShader(bitmap, Shader.TileMode.CLAMP, Shader.TileMode.CLAMP);
        setFilterBitmap(true);
    }

    public void drawFitted(Canvas canvas, int width, int height, int top) {
        if (width <= 0 || height <= 0) {
            return;
        }
        if (fittedWidth != width || fittedHeight != height || fittedTop != top) {
            fittedWidth = width;
            fittedHeight = height;
            fittedTop = top;
            applyFittedShader(getBitmap(), fittedShader, fittedMatrix, width, height, 0, -top);
        }

        final Paint paint = getPaint();
        final Shader nativeShader = paint.getShader();
        paint.setShader(fittedShader);
        canvas.drawRect(0, top, width, top + height, paint);
        paint.setShader(nativeShader);
    }

    public void applyFittedShader(Bitmap bitmap, BitmapShader shader, Matrix matrix,
                                  int width, int height, float translationX, float translationY) {
        // Downsampled service textures can have a rounded aspect ratio. Use the wallpaper bounds.
        final float fittedHeight = width * heightPerWidth;
        final float top = (height - fittedHeight) / 2f;
        matrix.setTranslate(-translationX, top - translationY);
        matrix.preScale((float) width / bitmap.getWidth(), fittedHeight / bitmap.getHeight());
        shader.setLocalMatrix(matrix);
    }
}
