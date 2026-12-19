#!/usr/bin/env python3
"""Exercise viewer cleanup and delayed frame callbacks using production Java on a host JVM."""

import argparse
from pathlib import Path
import subprocess
import tempfile


UI = Path(__file__).resolve().parents[2] / "TMessagesProj/src/main/java/org/telegram/ui"


def block(text, signature):
    start = text.index("    " + signature)
    return text[start:text.index("\n    }", start) + 6]


def java_source():
    clip = (UI / "Components/ClippingImageView.java").read_text(encoding="utf-8")
    viewer = (UI / "PhotoViewer.java").read_text(encoding="utf-8")
    # Keep the complete release and first-frame implementations. Skip unrelated player
    # delegate methods (state transitions, subtitles and error dialogs).
    start = viewer.index("            if (firstFrameView != null) {\n                firstFrameView.clear();")
    delegate = viewer[start:viewer.index("                private boolean firstState", start)]
    first = viewer.index("                @Override\n                public void onRenderedFirstFrame() {", start)
    delegate += viewer[first:viewer.index("\n        }\n        if (!imagesArrLocals.isEmpty())", first)]
    return (HARNESS.replace("/*SET_IMAGE*/", block(clip, "public void setImageBitmap("))
            .replace("/*FIRST_FRAME*/", block(viewer, "private class FirstFrameView extends"))
            .replace("/*RELEASE*/", block(viewer, "private void releasePlayer("))
            .replace("/*DELEGATE*/", delegate))


HARNESS = r"""
import java.util.*;
import java.io.File;

public class ViewerTest {
    static final Queue<Runnable> ui = new ArrayDeque<>(), worker = new ArrayDeque<>();
    static void drain(Queue<Runnable> q) { while (!q.isEmpty()) q.remove().run(); }
    static class Bitmap {}
    static class Shader { enum TileMode { CLAMP } }
    record BitmapShader(Bitmap bitmap, Shader.TileMode x, Shader.TileMode y) {}
    static class Paint {
        BitmapShader shader;
        void setShader(BitmapShader s) { shader = s; }
    }
    static class ImageReceiver {
        static class BitmapHolder {
            Bitmap bitmap = new Bitmap();
            int releases;
            void release() { releases++; bitmap = null; }
            boolean isRecycled() { return bitmap == null; }
            int getWidth() { return 20; }
            int getHeight() { return 30; }
        }
    }
    static class Clip {
        ImageReceiver.BitmapHolder bmp;
        Paint roundPaint = new Paint();
        BitmapShader bitmapShader;
        static class Rect { void set(int a,int b,int c,int d) {} }
        Rect bitmapRect = new Rect();
        void invalidate() {}
        /*SET_IMAGE*/
    }
    static class Context {}
    static class View { View parent; void invalidate() {} }
    static class Layout extends View { void removeView(View view) { view.parent = null; } }
    static class VideoEditTextureView extends View { void release() {} }
    static class ImageView extends View {
        Bitmap image; int alphaChanges;
        ImageView(Context context) {}
        void setAlpha(float f) { alphaChanges++; }
        void setImageResource(int id) { image = null; }
        void setImageBitmap(Bitmap b) { image = b; }
    }
    static class android { static class R { static class color { static int transparent; } } }
    static class TimeInterpolator {}
    static class CubicBezierInterpolator { static TimeInterpolator EASE_IN; }
    static class ValueAnimator {
        boolean canceled;
        static ValueAnimator ofFloat(float x,float y) { return new ValueAnimator(); }
        void addUpdateListener(java.util.function.Consumer<ValueAnimator> listener) {}
        float getAnimatedValue() { return 0; }
        void setDuration(long duration) {}
        void setInterpolator(TimeInterpolator t) {}
        void start() {}
        void cancel() { canceled = true; }
    }
    static class AnalyticsListener { static class EventTime { long eventPlaybackPositionMs; } }
    static class SurfaceTexture {}
    static class C { static long TIME_UNSET = -1; }
    static class Uri { String getPath() { return "fixture"; } }
    static class VideoPlayer {
        interface VideoPlayerDelegate {
            void onRenderedFirstFrame();
            void onRenderedFirstFrame(AnalyticsListener.EventTime time);
            void onSurfaceTextureUpdated(SurfaceTexture surface);
        }
        VideoPlayerDelegate delegate; int releases;
        void setDelegate(VideoPlayerDelegate d) { delegate = d; }
        long getDuration() { return 1000; }
        long getCurrentPosition() { return 950; }
        Uri getCurrentUri() { return new Uri(); }
        boolean isHDR() { return false; }
        boolean isLooping() { return false; }
        boolean isPlaying() { return true; }
        void releasePlayer(boolean async) { releases++; }
    }
    static class UserConfig { static int selectedAccount; }
    static class FileLog { static void e(Throwable t) { throw new AssertionError(t); } }
    static class AndroidUtilities {
        static class Size { int x,y; }
        static Size displaySize = new Size();
        static void removeFromParent(View v) { v.parent = null; }
        static void cancelRunOnUIThread(Runnable r) {}
        static void runOnUIThread(Runnable r, long... delay) { ui.add(r); }
    }
    static class Utilities {
        static class Jobs { void postRunnable(Runnable r) { worker.add(r); } }
        static Jobs globalQueue = new Jobs();
    }
    static class AnimatedFileDrawable {
        AnimatedFileDrawable(Object... args) {}
        Bitmap getFrameAtTime(long ms) { return new Bitmap(); }
        void recycle() {}
    }
    static class Services {
        float cachedSavedTimestamp;
        void setVideo(int account, Object v) {}
        void disable() {}
        void close() {}
        void resetBitmap() {}
        boolean isEnabled() { return false; }
        void setEnabled(boolean enabled) {}
        Services animate() { return this; }
        Services alpha(float a) { return this; }
        Services setDuration(int d) { return this; }
        Services withEndAction(Runnable r) { return this; }
        void start() {}
        Services getWindow() { return this; }
        void clearFlags(int f) {}
        void resetAlphas() {}
    }
    static class WindowManager { static class LayoutParams { static int FLAG_KEEP_SCREEN_ON; } }
    Services playerCaptions, currentMessageObject, orientationEventListener, parentActivity;
    Services videoPreviewFrame = new Services(), pipItem = new Services(), blurManager = new Services();
    Services[] photoProgressViews = { new Services() };
    Runnable retryPlayerCaptionsVideo, setLoadingRunnable, hideActionBarRunnable, updateProgressRunnable;
    Object playerCaptionsQualityUri, shouldSavePositionForCurrentVideoShortTerm, photoViewerWebView;
    int currentAccount;
    boolean usedSurfaceView, playerWasPlaying, playerInjected, keepScreenOnFlagSet, pipAvailable;
    boolean isPlaying, inPreview, requestingPreview, textureUploaded;
    long captureFrameReadyAtTime, needCaptureFrameReadyAtTime = -1;
    Layout containerView = new Layout(), aspectRatioFrameLayout;
    View videoTextureView, videoSurfaceView, flashView;
    VideoPlayer videoPlayer;
    FirstFrameView firstFrameView;
    void hidePipFrame() {}
    void releasePipSession() {}
    void cancelVideoPlayRunnable() {}
    void rememberVideoPosition(float p) {}
    int getCurrentVideoPosition() { return 0; }
    int getVideoDuration() { return 1; }
    void toggleMiniProgress(boolean a,boolean b) {}
    void cancelFlashAnimations() {}
    void setVideoPlayerControlVisible(boolean a, boolean b) {}
    void checkChangedTextureView(boolean enter) {}
    void captureCurrentFrame() {}
    /*FIRST_FRAME*/
    /*RELEASE*/
    VideoPlayer open(boolean surface) {
        videoPlayer = new VideoPlayer();
        aspectRatioFrameLayout = new Layout();
        aspectRatioFrameLayout.parent = containerView;
        firstFrameView = new FirstFrameView(new Context());
        firstFrameView.parent = aspectRatioFrameLayout;
        usedSurfaceView = surface;
        if (surface) videoSurfaceView = new View(); else videoTextureView = new View();
        /*DELEGATE*/
        return videoPlayer;
    }

    static int failures;
    static void check(boolean ok, String label) {
        System.out.println((ok ? "PASS " : "FAIL ") + label);
        if (!ok) failures++;
    }
    void test() {
        Clip c = new Clip();
        ImageReceiver.BitmapHolder thumb = new ImageReceiver.BitmapHolder();
        c.setImageBitmap(thumb);
        check(c.roundPaint.shader.bitmap() == thumb.bitmap, "active animation uses its thumbnail");
        c.setImageBitmap(null);
        c.setImageBitmap(null);
        check(thumb.releases == 1 && c.bmp == null && c.bitmapShader == null, "holder released once");
        check(c.roundPaint.shader == null, "paint drops thumbnail shader");
        VideoPlayer p = open(true);
        Layout surfaceLayout = aspectRatioFrameLayout;
        p.delegate.onRenderedFirstFrame();
        p.delegate.onRenderedFirstFrame(new AnalyticsListener.EventTime());
        releasePlayer(true);
        releasePlayer(true);
        drain(ui);
        check(surfaceLayout.parent == null && videoSurfaceView == null && p.releases == 1, "idempotent surface close");
        check(firstFrameView == null, "viewer drops detached surface layout through first frame");

        p = open(false);
        FirstFrameView old = firstFrameView;
        p.delegate.onSurfaceTextureUpdated(null);
        p.delegate.onRenderedFirstFrame();
        drain(ui);
        drain(worker);
        drain(ui);
        check(old.image != null && old.containsFrame() && old.fadeAnimator != null, "live texture frame and fade");
        ValueAnimator fade = old.fadeAnimator;
        releasePlayer(false);
        check(firstFrameView == null && old.currentVideoPlayer == null && old.image == null && fade.canceled,
                "texture close releases frame, player reference and fade");

        p = open(false);
        old = firstFrameView;
        p.delegate.onSurfaceTextureUpdated(null);
        drain(ui);
        drain(worker); // Decoded, UI callback still queued.
        p.delegate.onRenderedFirstFrame();
        p.delegate.onRenderedFirstFrame(new AnalyticsListener.EventTime());
        p.delegate.onSurfaceTextureUpdated(null);
        releasePlayer(true);
        VideoPlayer next = open(false);
        drain(ui);
        check(old.image == null && !old.containsFrame(), "late decode cannot repopulate the retired view");
        check(firstFrameView.fadeAnimator == null && worker.isEmpty(), "old UI callbacks cannot touch the new video");
        drain(worker);
        drain(ui);
        next.delegate.onSurfaceTextureUpdated(null);
        drain(ui);
        drain(worker);
        drain(ui);
        check(firstFrameView.containsFrame(), "reopened viewer can still decode");
        releasePlayer(true);
        if (failures != 0) throw new AssertionError(failures + " failed checks");
    }
    public static void main(String[] args) { new ViewerTest().test(); }
}
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--java", default="java")
    parser.add_argument("--javac", default="javac")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="viewer-release-") as tmp:
        java = Path(tmp, "ViewerTest.java")
        java.write_text(java_source(), encoding="utf-8")
        subprocess.run([args.javac, "-encoding", "UTF-8", "-d", tmp, str(java)], check=True, timeout=90)
        subprocess.run([args.java, "-cp", tmp, "ViewerTest"], check=True, timeout=45)


if __name__ == "__main__":
    main()
