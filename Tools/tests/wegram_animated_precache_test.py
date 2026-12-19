#!/usr/bin/env python3
"""WebM metadata, generation scratch and preview lifetime on a host JVM."""

import argparse
from pathlib import Path
import subprocess
import tempfile


HERE = Path(__file__).resolve().parent
SRC = HERE.parents[1] / 'TMessagesProj/src/main/java/org/telegram/ui/Components/AnimatedFileDrawable.java'


def method(source, signature):
    start = source.index('    ' + signature)
    return source[start:source.index('\n    }', start) + 6]


def java_source(source):
    # Exercise the actual ImageLoader constructor and the entire asynchronous frame
    # body. Only the Android/FFmpeg, storage and UI scheduling endpoints are doubles.
    ctor = next(line.strip() for line in source.splitlines()
                if 'public AnimatedFileDrawable(' in line and 'int cacheType, boolean loop)' in line)
    methods = [method(source, sig) for sig in (
        ctor, 'public void setIsWebmSticker(', 'public void setLimitFps(',
        'private void adaptRenderingSize(', 'private void updateScaleFactor(',
        'private void loadFrameRunnableImpl(', 'private boolean canLoadFrames(',
        'private boolean beginCacheUse(', 'private void endCacheUse(', 'private void retireCache(',
        'private synchronized boolean beginDecoderUse(', 'private void endDecoderUse(',
        'private void runFrameTask(', 'public Bitmap getFrameAtTime(long ms, boolean precise)',
        'private Bitmap readFrameAtTime(', 'public int getIntrinsicWidth()', 'public int getIntrinsicHeight()',
        'public Bitmap getNextFrame(boolean', 'private Bitmap readNextFrame(', 'public void skipNextFrame(',
        'public void seekToSync(', 'public void recycle()', 'private void releaseDecoderResources()',
        'public int estimateSizeInCache()', 'public int getFps()', 'public int getDurationMs()',
        'public void prepareForGenerateCache()', 'public void releaseForGenerateCache()',
        'public int getNextFrame(Bitmap bitmap)', 'public Bitmap getFirstFrame(Bitmap bitmap)',
    )]
    if 'private void ensureSynchronousDecoder(' in source:
        methods.append(method(source, 'private void ensureSynchronousDecoder('))
    return HARNESS.replace('/*METHODS*/', '\n'.join(methods))


HARNESS = r"""
import java.io.File;
import java.util.*;

public class WebmPrecacheTest {
    static int checks, failures;
    static void check(boolean ok, String message) {
        checks++;
        if (!ok) throw new AssertionError(message);
    }
    static class Injected extends RuntimeException {}
    static class Paint {
        static final int ANTI_ALIAS_FLAG = 1, FILTER_BITMAP_FLAG = 2;
        void setFlags(int flags) {}
        void setShader(Object ignored) {}
    }
    static class Color { static final int TRANSPARENT = 0; }
    static class Bitmap {
        enum Config { ARGB_8888 }
        final int w, h;
        boolean recycled;
        int stamp;
        Bitmap(int w, int h) { this.w = w; this.h = h; }
        static Bitmap createBitmap(int w, int h, Config config) {
            check(w > 0 && h > 0 && config == Config.ARGB_8888, "invalid scratch allocation");
            return new Bitmap(w,h);
        }
        int getWidth() { return w; }
        int getHeight() { return h; }
        void eraseColor(int color) { check(!recycled, "erasing recycled output"); stamp = 0; }
        boolean isRecycled() { return recycled; }
        void recycle() { check(!recycled, "double bitmap release"); recycled = true; }
    }
    static class Canvas {
        final Bitmap out;
        float scale;
        Canvas(Bitmap out) { this.out = out; }
        void save() {}
        void restore() {}
        void scale(float x, float y) { check(x == y, "unexpected aspect change"); scale = x; }
        void drawBitmap(Bitmap b, float x, float y, Paint p) {
            check(b != out && !b.recycled && !out.recycled, "stale or aliased scratch");
            check(Math.abs(scale * b.w - out.w) < 0.01f, "incorrect scale");
            out.stamp = b.stamp;
        }
    }
    static class ImageLocation {}
    static class TLRPC { static class Document {} }
    static class AnimatedFileDrawableStream {
        boolean cancelled;
        AnimatedFileDrawableStream(Object... args) {}
        void cancel(boolean ignored) { cancelled = true; }
        void reset() { cancelled = false; }
    }
    static class SharedConfig { static boolean deviceIsAboveAverage() { return true; } }
    static class AndroidUtilities {
        static void runOnUIThread(Runnable r) { r.run(); }
        static void executeOnUIThread(Runnable r) { r.run(); }
        static void recycleBitmaps(List<Bitmap> bitmaps) { for (Bitmap b : bitmaps) b.recycle(); }
    }
    static class Queue { void recycle() {} void cancelRunnable(Runnable r) {} }
    static class RLottieDrawable { static Queue lottieCacheGenerateQueue = new Queue(); }
    static class FileLog { static void e(Throwable e) { throw new AssertionError(e); } }
    static class AnimatedFileBuffer {
        Bitmap bitmap;
        int time;
        boolean opaque;
        static AnimatedFileBuffer of(int w, int h) {
            AnimatedFileBuffer b = new AnimatedFileBuffer();
            b.bitmap = new Bitmap(w,h);
            return b;
        }
    }
    static class AnimatedFileNative {
        static int opens, live, failOpens, width, height;
        static boolean failDecode;
        static Bitmap lastInput;
        static Runnable beforeOpenReturns;
        final int[] metadata;
        int frame, seeks;
        boolean closed;
        AnimatedFileNative(int[] data) { metadata = data; live++; }
        static AnimatedFileNative createDecoderFrom(String path, int[] data, int account,
                                                    long streamSize, AnimatedFileDrawableStream stream, boolean preview) {
            opens++;
            if (failOpens > 0) { failOpens--; return null; }
            data[0] = width; data[1] = height; data[2] = 90; data[4] = 2400; data[5] = 30;
            AnimatedFileNative decoder = new AnimatedFileNative(data);
            if (beforeOpenReturns != null) {
                Runnable callback = beforeOpenReturns;
                beforeOpenReturns = null;
                callback.run();
            }
            return decoder;
        }
        int getVideoFrame(Bitmap b, boolean preview, float start, float end, boolean loop) {
            check(!closed && (b == null || !b.recycled), "decode after release");
            lastInput = b;
            if (failDecode) throw new Injected();
            metadata[3] = (++frame) * 40;
            if (b != null) b.stamp = metadata[3];
            return 1;
        }
        void seekToMs(long ms, boolean precise) { check(!closed, "seek on closed decoder"); seeks++; }
        boolean isStaticVideoDetected() { return false; }
        boolean isLastFrameOpaque() { return false; }
        int getFrameAtTime(long ms, Bitmap b) { return getVideoFrame(b,true,0,0,false); }
        void recycle() { check(!closed, "decoder released twice"); live--; closed = true; }
    }
    static class BitmapsCache {
        static void decrementTaskCounter() { throw new AssertionError("unexpected queue"); }
        static class CacheOptions {}
        static class Metadata { int frame; }
        static boolean failInit;
        boolean miss;
        int reads;
        BitmapsCache(File file, AnimatedFileDrawable source, CacheOptions options, int w, int h, boolean full) {
            if (failInit) throw new Injected();
        }
        int getFrame(Bitmap bitmap, Metadata m) {
            check(bitmap.w == 64 && bitmap.h == 48, "cache read dimensions changed");
            m.frame = ++reads;
            return miss ? -1 : 0;
        }
        int getFrameCount() { return 60; }
        boolean needGenCache() { return miss; }
        void recycle() {}
    }
    static class AnimatedFileDrawable {
        final File path;
        final int currentAccount, streamLoadingPriority;
        final long streamFileSize;
        final boolean loop, precache;
        final TLRPC.Document document;
        final BitmapsCache bitmapsCache;
        final int[] metaData = new int[8];
        final Object sync = new Object();
        final ArrayList<AnimatedFileBuffer> unusedBuffers = new ArrayList<>();
        final ArrayList<Object> secondParentViews = new ArrayList<>();
        Runnable cacheGenRunnable, loadFrameTask;
        Queue decodeQueue;
        boolean isRunning, generatingCache, recycleWithSecond;
        AnimatedFileDrawableStream stream;
        AnimatedFileNative mDecoder, cacheGenerateDecoder;
        AnimatedFileBuffer backgroundBuffer, renderingBuffer, nextRenderingBuffer, nextRenderingBuffer2;
        BitmapsCache.Metadata cacheMetadata;
        Bitmap generatingCacheBitmap;
        boolean decoderCreated, isWebmSticker, ptrFail, precacheMetadataReady;
        boolean PRERENDER_FRAME, useSharedQueue, limitFps, isStaticVideoDetected, isRestarted;
        boolean isRecycled, destroyWhenDone;
        int renderingWidth, renderingHeight, decoderTryCount, MAX_TRIES = 15, decoderUsers, cacheUsers;
        int lastTimeStamp, lastMetadata, tryCount, posted, noFrame, generate;
        float startTime, endTime, scaleFactor = 1f;
        long lastFrameDecodeTime, cacheGenerateTimestamp, pendingSeekTo = -1;
        final Runnable uiRunnable = () -> posted++, uiRunnableNoFrame = () -> noFrame++;
        final Runnable uiRunnableGenerateCache = () -> generate++;
        void checkChoreographerInternal() {}
        void checkChoreographer() {}
        void invalidateInternal() {}
        void seekTo(long ms, boolean remove) { throw new AssertionError("unexpected initial seek"); }
        Paint getPaint() { return new Paint(); }
        int dp(int x) { return x; }
        /*METHODS*/
    }
    static AnimatedFileDrawable create(boolean cached, boolean eager, long streamSize, int w, int h) {
        AnimatedFileDrawable d = new AnimatedFileDrawable(new File("dummy.webm"), eager, streamSize, 0,
                new TLRPC.Document(), null, null, 0, 1, false, w, h,
                cached ? new BitmapsCache.CacheOptions() : null, 1, true);
        d.setIsWebmSticker(cached);
        d.setLimitFps(true);
        return d;
    }
    static AnimatedFileDrawable cached() { return create(true, false, 0, 64, 48); }
    static void hit() {
        AnimatedFileDrawable d = cached();
        check(d.canLoadFrames() && d.bitmapsCache != null, "cache not usable after probe");
        check(d.mDecoder == null && AnimatedFileNative.live == 0, "idle metadata decoder retained");
        check(!d.decoderCreated && !d.ptrFail && d.getIntrinsicWidth() == 100 && d.getIntrinsicHeight() == 100,
                "metadata-only path changed decoderCreated or dimensions");
        check(d.estimateSizeInCache() == 100 * 100 * 12, "changed LRU size");
        check(d.metaData[0] == 512 && d.metaData[1] == 384 && d.metaData[2] == 90
                && d.getDurationMs() == 2400 && d.getFps() == 30, "source metadata lost");
        d.runFrameTask();
        d.runFrameTask();
        check(d.posted == 2 && d.backgroundBuffer.time == 80 && d.generate == 0, "cached frame timing changed");
        check(AnimatedFileNative.opens == 1 && AnimatedFileNative.live == 0, "reopened probe on cache hit");
        d.bitmapsCache.miss = true;
        d.runFrameTask();
        check(d.generate == 1 && d.noFrame == 1, "miss no longer requests generation");
    }
    static void retry() {
        AnimatedFileNative.failOpens = 1;
        AnimatedFileDrawable d = cached();
        check(AnimatedFileNative.opens == 1 && d.canLoadFrames(), "probe failure blocked cache");
        d.runFrameTask();
        check(AnimatedFileNative.opens == 2 && d.getFps() == 30 && !d.ptrFail, "probe did not recover");
        d.runFrameTask();
        check(AnimatedFileNative.opens == 2 && d.mDecoder == null && AnimatedFileNative.live == 0,
              "retry held a decoder or repeated indefinitely");
    }
    static void oversized() {
        AnimatedFileNative.width = 3841;
        AnimatedFileDrawable d = cached();
        check(d.bitmapsCache == null && !d.canLoadFrames() && AnimatedFileNative.live == 0,
              "over-limit width accepted or leaked");
        AnimatedFileNative.width = 512;
        AnimatedFileNative.height = 3841;
        check(!cached().canLoadFrames() && AnimatedFileNative.live == 0, "over-limit height accepted");
        AnimatedFileNative.height = 3840;
        check(cached().canLoadFrames(), "valid boundary rejected");
    }
    static void ordinary() {
        AnimatedFileDrawable stream = create(false, true, 4321, 0, 0);
        check(stream.stream != null && !stream.stream.cancelled && stream.decoderCreated
                && stream.mDecoder != null && stream.canLoadFrames(), "ordinary streaming decoder removed");
        check(stream.getFrameAtTime(0, false).stamp == 40 && !stream.stream.cancelled, "stream preview broken");
        stream.recycle();
        AnimatedFileDrawable cachedStream = create(true, false, 4321, 64, 48);
        check(cachedStream.bitmapsCache != null && cachedStream.mDecoder != null && !cachedStream.stream.cancelled,
              "stream-backed decoder incorrectly treated as a local probe");
        cachedStream.recycle();
        AnimatedFileDrawable first = create(false, true, 0, 64, 48);
        check(first.getFrameAtTime(0, true).stamp == 40 && first.bitmapsCache == null,
              "firstframe without CacheOptions was treated as a cache");
        first.recycle();
        AnimatedFileDrawable lazy = create(true, false, 0, 0, 48);
        check(!lazy.precache && lazy.mDecoder == null && lazy.canLoadFrames(), "zero-size lazy decode broken");
        lazy.runFrameTask();
        check(lazy.mDecoder != null && lazy.posted == 1, "ordinary frame decoder no longer opens");
        lazy.recycle();
    }
    static void setupFailure() {
        BitmapsCache.failInit = true;
        try {
            cached();
            throw new AssertionError("expected constructor failure");
        } catch (Injected expected) {
            check(AnimatedFileNative.opens == 1 && AnimatedFileNative.live == 0, "cache init leaked probe");
        }
    }
    static void syncRetry() {
        AnimatedFileDrawable d = cached();
        AnimatedFileNative.failOpens = 1;
        check(d.getFrameAtTime(0, true) == null && d.canLoadFrames(), "failed sync open broke playback");
        d.runFrameTask();
        check(d.posted == 1 && AnimatedFileNative.opens == 2, "cache hit reopened decoder after sync failure");
        check(d.getFrameAtTime(80, true).stamp == 40 && AnimatedFileNative.opens == 3, "sync retry failed");
        d.recycle();
    }
    static void lateOpen(boolean retired) {
        AnimatedFileDrawable d = cached();
        // Deterministic interleaving between native creation and publication.
        AnimatedFileNative.beforeOpenReturns = retired ? d::recycle : () -> d.seekToSync(40);
        Bitmap b = d.getFrameAtTime(0, true);
        if (retired) {
            check(d.isRecycled && b == null && d.mDecoder == null && AnimatedFileNative.opens == 2,
                  "late decoder published after disposal");
        } else {
            check(b != null && d.mDecoder.seeks == 1 && AnimatedFileNative.live == 1 && AnimatedFileNative.opens == 3,
                  "second publish replaced first decoder or leaked losing decoder");
        }
        d.recycle();
    }
    static void synchronous(int first) {
        AnimatedFileDrawable d = cached();
        check(AnimatedFileNative.live == 0, "synchronous decoder was not lazy");
        switch (first) {
            case 0: check(d.getFrameAtTime(0, true).stamp == 40, "sync timestamp"); break;
            case 1: check(d.getNextFrame(false).stamp == 40, "sync next"); break;
            case 2: d.skipNextFrame(false); check(d.mDecoder.frame == 1, "sync skip"); break;
            case 3: d.seekToSync(100); check(d.mDecoder.seeks == 1, "sync seek"); break;
        }
        AnimatedFileNative opened = d.mDecoder;
        check(opened != null && AnimatedFileNative.live == 1 && AnimatedFileNative.opens == 2, "lazy open count");
        d.seekToSync(240);
        d.skipNextFrame(false);
        d.getNextFrame(true);
        Bitmap output = d.getFrameAtTime(80, false);
        check(output != null && d.mDecoder == opened && AnimatedFileNative.opens == 2, "sync decoder not reused");
        d.recycle();
        d.recycle();
        check(opened.closed && d.mDecoder == null && !output.recycled, "sync decoder or output lifetime");
        check(d.getFrameAtTime(0, true) == null && AnimatedFileNative.opens == 2, "reopened after recycle");
    }
    static void generation() {
        AnimatedFileDrawable d = cached();
        Bitmap output = new Bitmap(64,48);
        for (int round = 0; round < 2; round++) {
            d.prepareForGenerateCache();
            Bitmap scratch;
            try {
                check(d.getNextFrame(output) == 1 && output.stamp == 40, "new generation ended prematurely");
                scratch = AnimatedFileNative.lastInput;
                check(scratch.w == 512 && scratch.h == 384, "source-sized scratch changed");
                check(d.getNextFrame(output) == 1 && output.stamp == 80 && scratch == AnimatedFileNative.lastInput,
                        "scratch not reused within generation");
            } finally {
                d.releaseForGenerateCache();
            }
            check(scratch.recycled && d.generatingCacheBitmap == null && d.cacheGenerateDecoder == null,
                  "generation retained source bitmap or decoder");
            check(!output.recycled && output.stamp == 80 && AnimatedFileNative.live == 0,
                  "released caller's output or retained decoder");
            d.releaseForGenerateCache();
        }
    }
    static void independentPreview() {
        AnimatedFileDrawable d = cached();
        Bitmap frame = new Bitmap(64,48), preview = new Bitmap(64,48);
        d.prepareForGenerateCache();
        try {
            d.getNextFrame(frame);
            d.getNextFrame(frame);
            Bitmap scratch = AnimatedFileNative.lastInput;
            int[] before = d.metaData.clone();
            check(d.getFirstFrame(preview) == preview && preview.stamp == 40 && !preview.recycled,
                  "first frame output corrupted");
            check(AnimatedFileNative.lastInput != scratch && AnimatedFileNative.lastInput.recycled
                    && !scratch.recycled && scratch.stamp == 80, "preview borrowed generation scratch");
            check(Arrays.equals(before, d.metaData), "preview changed generation metadata");
            check(d.getNextFrame(frame) == 1 && frame.stamp == 120, "generation did not survive preview");
        } finally {
            d.releaseForGenerateCache();
        }
    }
    static void failure(boolean preview) {
        AnimatedFileDrawable d = cached();
        Bitmap output = new Bitmap(64,48);
        AnimatedFileNative.failDecode = true;
        if (!preview) d.prepareForGenerateCache();
        try {
            if (preview) d.getFirstFrame(output);
            else d.getNextFrame(output);
        } catch (Injected expected) {
            // BitmapsCache.createCache always calls releaseForGenerateCache in its finally block.
        } finally {
            if (!preview) d.releaseForGenerateCache();
        }
        check(AnimatedFileNative.lastInput != null && AnimatedFileNative.lastInput.recycled
                && !output.recycled && AnimatedFileNative.live == 0, "decode exception leaked scratch or decoder");
    }
    static void scenario(String name, Runnable test) {
        AnimatedFileNative.width = 512;
        AnimatedFileNative.height = 384;
        AnimatedFileNative.opens = AnimatedFileNative.live = AnimatedFileNative.failOpens = 0;
        AnimatedFileNative.failDecode = false;
        AnimatedFileNative.lastInput = null;
        AnimatedFileNative.beforeOpenReturns = null;
        BitmapsCache.failInit = false;
        try {
            test.run();
            check(AnimatedFileNative.live == 0, "native handles retained");
        } catch (AssertionError error) {
            failures++;
            System.err.println(name + ": " + error.getMessage());
        }
    }
    public static void main(String[] args) {
        scenario("metadata and hits", WebmPrecacheTest::hit);
        scenario("probe retry", WebmPrecacheTest::retry);
        scenario("dimension limit", WebmPrecacheTest::oversized);
        scenario("ordinary paths", WebmPrecacheTest::ordinary);
        scenario("cache init fault", WebmPrecacheTest::setupFailure);
        scenario("sync retry", WebmPrecacheTest::syncRetry);
        scenario("sync dispose in open", () -> lateOpen(true));
        scenario("sync competing open", () -> lateOpen(false));
        for (int i = 0; i < 4; i++) {
            int first = i;
            scenario("synchronous " + i, () -> synchronous(first));
        }
        scenario("repeat generation", WebmPrecacheTest::generation);
        scenario("independent preview", WebmPrecacheTest::independentPreview);
        scenario("generation fault", () -> failure(false));
        scenario("preview fault", () -> failure(true));
        if (failures != 0) throw new AssertionError(failures + " WebM scenarios failed");
        System.out.println("PASS " + checks + " WebM checks on host JVM (simulated decoder, bitmap and cache I/O)");
    }
}
"""


def run(args, source):
    with tempfile.TemporaryDirectory(prefix='webm-precache-', dir=HERE) as tmp:
        java = Path(tmp) / 'WebmPrecacheTest.java'
        java.write_text(java_source(source), encoding='utf-8')
        subprocess.run([args.javac, '-encoding', 'UTF-8', '-d', tmp, str(java)], check=True, timeout=60)
        subprocess.run([args.java, '-cp', tmp, 'WebmPrecacheTest'], check=True, timeout=45)


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--java', default='java')
    parser.add_argument('--javac', default='javac')
    run(parser.parse_args(), SRC.read_text(encoding='utf-8'))
