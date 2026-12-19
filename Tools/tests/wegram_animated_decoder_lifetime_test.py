#!/usr/bin/env python3
"""Inspect local non-precache frame teardown on a host JVM. Never run Android, JNI, or GC."""
from pathlib import Path
import argparse
import subprocess
import tempfile

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SRC = ROOT / 'TMessagesProj/src/main/java/org/telegram/ui/Components'


def method(source, signature):
    start = source.index('    ' + signature)
    return source[start:source.index('\n    }', start) + 6]


def build(src, native):
    methods = [method(src, sig) for sig in (
        'public void recycle()', 'private void uiRunnableImpl()', 'private void uiRunnableNoFrameImpl()',
        'private void chekDestroyDecoder()', 'private boolean canLoadFrames()', 'private void loadFrameRunnableImpl()',
        'private void scheduleNextGetFrame()', 'private void scheduleNextGetFrame(boolean',
        'public void seekTo(long ms, boolean removeLoading, boolean force)', 'public void setAllowDecodeSingleFrame(',
        'public void addSecondParentView(', 'public void removeSecondParentView(')]
    # The same harness can replay the original code as a negative control.
    methods.extend(method(src, sig) for sig in (
        'private boolean beginCacheUse(', 'private void endCacheUse(', 'private void retireCache(',
        'private synchronized boolean beginDecoderUse(', 'private void endDecoderUse(',
        'private void runFrameTask(', 'private void releaseDecoderResources(', 'private synchronized void submitFrame(',
        'public Bitmap getFrameAtTime(long ms, boolean precise)', 'private Bitmap readFrameAtTime(', 'private void ensureSynchronousDecoder(',
        'public Bitmap getNextFrame(boolean', 'private Bitmap readNextFrame(', 'public void skipNextFrame(',
        'public void seekToSync(', 'public void resetStream(', 'public void start(',
    ) if sig in src)
    methods.append(next(line for line in src.splitlines() if 'final Runnable loadFrameRunnable =' in line))
    if 'private void drawFrame(' in src:
        methods.append(method(src, 'public void drawInternal('))
    else:
        methods.append('void drawInternal(Canvas c, boolean b, long t, int i) { drawFrame(c,b,t,i); }')
    wrapper = [method(native, sig) for sig in (
        'public int getVideoFrame(', 'public void recycle()', 'public void prepareToSeek(',
        'public void seekToMs(', 'public int getFrameAtTime(', 'public void stopDecoder(', 'private void checkNotDestroyed(')]
    source = HARNESS.replace('/*DRAWABLE*/', '\n'.join(methods)).replace('/*NATIVE*/', '\n'.join(wrapper))
    return source


HARNESS = r"""
import java.io.*;
import java.util.*;
import java.util.concurrent.*;
import java.util.concurrent.atomic.*;

public class FrameTiming {
    static File file;
    static int cases;
    static final Thread main = Thread.currentThread();
    static class Canvas {}
    static void check(boolean ok, String reason) { if (!ok) throw new AssertionError(reason); }
    static class Bitmap {
        boolean recycled;
        enum Config { ARGB_8888 }
        static Bitmap createBitmap(int w, int h, Config c) { return new Bitmap(); }
        void recycle() { recycled = true; }
    }
    static class AnimatedFileBuffer {
        Bitmap bitmap = new Bitmap();
        boolean opaque;
        int time;
        static AnimatedFileBuffer of(int w,int h) { return new AnimatedFileBuffer(); }
        void recycle() { bitmap.recycled = true; }
    }
    static class View { void invalidate() {} }
    static class BuildConfig { static boolean DEBUG_PRIVATE_VERSION = false; }
    static class Queue {
        final ConcurrentLinkedQueue<Runnable> pending = new ConcurrentLinkedQueue<>();
        int quits;
        void execute(Runnable r) { postRunnable(r, 0); }
        void remove(Runnable r) { pending.remove(r); }
        void cancelRunnable(Runnable r) { remove(r); }
        void postRunnable(Runnable r, long delay) {
            check(quits == 0, "post after queue shutdown");
            pending.add(r);
        }
        void recycle() { quits++; pending.clear(); }
        void drain() {
            int left = 40;
            while (!pending.isEmpty()) {
                check(--left > 0, "callback loop");
                pending.remove().run();
            }
        }
    }
    static class DispatchQueue extends Queue { DispatchQueue(String name) {} }
    static final Queue ui = new Queue(), executor = new Queue(), pool = new Queue();
    static class DispatchQueuePoolBackground { static void execute(Runnable r) { pool.execute(r); } }
    static class RLottieDrawable { static Queue lottieCacheGenerateQueue = new Queue(); }
    static class AndroidUtilities {
        static void runOnUIThread(Runnable r) { ui.execute(r); }
        static void executeOnUIThread(Runnable r) { if (Thread.currentThread() == main) r.run(); else ui.execute(r); }
        static void recycleBitmaps(ArrayList<Bitmap> bs) { for (Bitmap b : bs) b.recycled = true; }
    }
    static class BitmapsCache {
        static class Metadata { int frame; }
        int getFrame(Bitmap b, Metadata m) { throw new AssertionError(); }
        int getFrameCount() { throw new AssertionError(); }
        boolean needGenCache() { throw new AssertionError(); }
        void recycle() { throw new AssertionError(); }
        static void decrementTaskCounter() { throw new AssertionError(); }
    }
    static class Stream { void cancel(boolean b) {} void reset() {} Object getDocument() { return null; } }
    static class FileLoader {
        static FileLoader getInstance(int account) { return new FileLoader(); }
        void removeLoadingVideo(Object o, boolean a, boolean b) {}
    }
    static class FileLog {
        static void e(Throwable e) {
            if (!(e instanceof IllegalStateException && "injected".equals(e.getMessage()))) throw new AssertionError(e);
        }
    }
    static class AnimatedFileNative {
        final AtomicBoolean mRecycled = new AtomicBoolean(false);
        long mNativePtr = 1;
        final int[] mMetaData = new int[8];
        final CountDownLatch entered = new CountDownLatch(1), release = new CountDownLatch(1);
        final CountDownLatch previewEntered = new CountDownLatch(1), previewRelease = new CountDownLatch(1);
        final AtomicInteger active = new AtomicInteger();
        boolean pauseSeek, pauseStop;
        AnimatedFileDrawable owner;
        final RandomAccessFile fd;
        final FileDescriptor descriptor;
        volatile boolean earlyClose, earlyBitmap, fail;
        int closes, calls, seeks, prepares, result = 1;
        AnimatedFileNative() throws Exception {
            fd = new RandomAccessFile(file, "r");
            descriptor = fd.getFD();
        }
        static AnimatedFileNative opening;
        static AnimatedFileNative createDecoderFrom(Object... args) {
            AnimatedFileNative n = opening;
            check(n != null, "unexpected open");
            n.pause(1, null, false);
            return n;
        }
        void checkLock() {
            check(!Thread.holdsLock(owner) && !Thread.holdsLock(owner.sync), "JNI under drawable lock");
        }
        void prepareToSeek(long ptr) { checkLock(); check(ptr != 0, "prepare after close"); prepares++; }
        void stopDecoder(long ptr) { checkLock(); if (pauseStop) pause(ptr, null, false); }
        void seekToMs(long ptr, long ms, int[] data, boolean precise) {
            checkLock();
            check(ptr != 0, "seek after close");
            seeks++;
            if (pauseSeek) pause(ptr, null, false);
        }
        int getFrameAtTime(long ptr, long ms, Bitmap b, int[] data) { return pause(ptr, b, true); }
        int getVideoFrame(long ptr, Bitmap b, int[] data, boolean preview, float s, float e, boolean l) {
            calls++;
            return pause(ptr, b, preview);
        }
        int pause(long ptr, Bitmap b, boolean preview) {
            checkLock();
            check(ptr != 0, "decode after destroy");
            active.incrementAndGet();
            (preview ? previewEntered : entered).countDown();
            try {
                check((preview ? previewRelease : release).await(5, TimeUnit.SECONDS), "worker timed out");
                earlyBitmap |= b != null && b.recycled;
                if (fail) throw new IllegalStateException("injected");
                return result;
            } catch (InterruptedException ex) { throw new AssertionError(ex); }
            finally { active.decrementAndGet(); }
        }
        boolean isStaticVideoDetected() { return false; }
        boolean isLastFrameOpaque() { return true; }
        void destroyDecoder(long ptr) {
            checkLock();
            if (active.get() != 0) earlyClose = true;
            closes++;
            try { fd.close(); } catch(IOException e) { throw new AssertionError(e); }
        }
        /*NATIVE*/
    }
    static class AnimatedFileDrawable {
        volatile boolean isRecycled, isRunning;
        volatile AnimatedFileNative mDecoder;
        volatile long pendingSeekTo = -1, pendingSeekToUI = -1;
        boolean decoderCreated = true, precacheMetadataReady, decodeSingleFrame, singleFrameDecoded, isStaticVideoDetected;
        boolean destroyWhenDone, recycleWithSecond, forceDecodeAfterNextFrame, PRERENDER_FRAME;
        boolean isRestarted, pendingRemoveLoading, generatingCache, scheduledForSeek, limitFps, useSharedQueue;
        boolean isWebmSticker, ptrFail, loop = true, precache;
        int cacheUsers, repeatCount, lastTimeStamp, invalidateAfter, currentAccount, pendingRemoveLoadingFramesReset;
        int renderingWidth = 4, renderingHeight = 4, decoderTryCount, MAX_TRIES = 15;
        long streamFileSize, lastFrameDecodeTime;
        float startTime, endTime, scaleFactor = 1;
        File path = file;
        Object sync = new Object();
        int[] metaData = {4, 4, 0, 0, 0, 0, 0, 0}, roundRadiusBackup;
        BitmapsCache bitmapsCache;
        BitmapsCache.Metadata cacheMetadata;
        Stream stream;
        final List<View> secondParentViews = new ArrayList<>(), parents = new ArrayList<>();
        ArrayList<AnimatedFileBuffer> unusedBuffers = new ArrayList<>();
        AnimatedFileBuffer backgroundBuffer, renderingBuffer, nextRenderingBuffer, nextRenderingBuffer2;
        DispatchQueue decodeQueue;
        Runnable cacheGenRunnable, loadFrameTask;
        final Runnable mStartTask = () -> {};
        boolean isPaused;
        int decoderUsers;
        final Runnable uiRunnableNoFrame = this::uiRunnableNoFrameImpl, uiRunnable = this::uiRunnableImpl;
        final Runnable uiRunnableGenerateCache = () -> { throw new AssertionError("unexpected cache"); };
        AnimatedFileDrawable(AnimatedFileNative n) { n.owner = this; mDecoder = n; parents.add(new View()); }
        void invalidateInternal() {} void checkChoreographer() {} void checkChoreographerInternal() {}
        void checkRepeat() {} void setRoundRadius(int[] ignored) {}
        void adaptRenderingSize() {} void updateScaleFactor() {}
        AnimatedFileDrawable getPaint() { return this; } void setShader(Object o) {}
        void drawFrame(Canvas c, boolean bg, long time, int index) {
            mDecoder.pause(1, renderingBuffer.bitmap, false);
        }
        /*DRAWABLE*/
    }
    static FutureTask<Void> worker(AnimatedFileNative n, Runnable r) throws Exception {
        FutureTask<Void> task = new FutureTask<>(r, null);
        Thread t = new Thread(task);
        t.setDaemon(true);
        t.start();
        check(n.entered.await(3, TimeUnit.SECONDS), "worker did not enter");
        return task;
    }
    static void finish(AnimatedFileNative n, FutureTask<Void> task) throws Exception {
        n.release.countDown();
        task.get(3, TimeUnit.SECONDS);
    }
    static void one(String name, int kind) throws Exception {
        AnimatedFileNative n = new AnimatedFileNative();
        AnimatedFileDrawable d = new AnimatedFileDrawable(n);
        d.useSharedQueue = kind != 0;
        d.limitFps = kind == 2;
        d.setAllowDecodeSingleFrame(true);
        Queue q = kind == 0 ? d.decodeQueue : kind == 1 ? executor : pool;
        check(q.pending.size() == 1, "one scheduled task");
        Runnable first = q.pending.remove();
        if (name.equals("queued")) {
            d.recycle();
            first.run(); // dequeued just before recycle, not yet inside decode
        } else if (name.equals("dropped")) {
            d.recycle(); // no callback will follow
        } else if (name.equals("late-ui")) {
            n.release.countDown();
            first.run();
            d.recycle();
        } else if (name.equals("seek")) {
            n.release.countDown();
            first.run();
            ui.drain();
            // Consume the ready frame as the next draw normally does.
            d.renderingBuffer = d.nextRenderingBuffer;
            d.nextRenderingBuffer = null;
            d.seekTo(10, false, true);
            check(q.pending.size() == 1, "forced seek not scheduled");
            q.pending.remove().run();
            check(n.seeks == 1 && n.calls == 2, "normal seek changed");
            d.recycle();
        } else {
            n.result = name.equals("no-frame") ? 0 : 1;
            n.fail = name.equals("throw");
            FutureTask<Void> t = worker(n, first);
            if (name.equals("seek-busy")) {
                d.seekTo(17, true, true);
                check(n.prepares == 1 && q.pending.isEmpty(), "duplicate in-flight seek");
            }
            View second = new View();
            if (name.equals("parent")) d.addSecondParentView(second);
            d.recycle();
            if (name.equals("parent")) {
                check(!d.isRecycled && n.descriptor.valid(), "secondary parent ignored");
                d.removeSecondParentView(second);
            }
            if (name.equals("duplicate")) {
                // Fault injection: an obsolete completion arrives during a real frame.
                d.uiRunnableNoFrame.run();
                d.recycle();
            }
            finish(n, t);
        }
        ui.drain();
        check(!n.descriptor.valid() && d.mDecoder == null, name + ": retained decoder after callbacks");
        check(kind != 0 || q.quits == 1, name + ": private queue not quit");
        check(!n.earlyBitmap && !n.earlyClose, name + ": early destruction");
        check(d.loadFrameTask == null && d.backgroundBuffer == null && d.nextRenderingBuffer == null,
                name + ": stale frame");
        d.recycle();
        d.start();
        d.seekTo(123, true, true);
        d.uiRunnable.run();
        d.uiRunnableNoFrame.run();
        ui.drain();
        check(!d.isRunning && q.pending.isEmpty() && n.closes == 1 && (kind != 0 || q.quits == 1),
              name + ": restart or duplicate cleanup");
        cases++;
    }
    static void synchronous(String name) throws Exception {
        AnimatedFileNative n = new AnimatedFileNative();
        AnimatedFileDrawable d = new AnimatedFileDrawable(n);
        n.pauseSeek = name.equals("seek-sync");
        n.pauseStop = name.equals("reset");
        d.renderingBuffer = AnimatedFileBuffer.of(4, 4);
        FutureTask<Void> task = worker(n, () -> {
            switch (name) {
                case "next": d.getNextFrame(false); break;
                case "skip": d.skipNextFrame(false); break;
                case "seek-sync": d.seekToSync(1); break;
                case "reset": d.resetStream(true); break;
                case "draw": d.drawInternal(new Canvas(), true, 0L, 1); break;
                default: throw new AssertionError();
            }
        });
        d.recycle();
        check(n.descriptor.valid() && n.closes == 0, name + ": synchronous consumer lost resources");
        finish(n, task);
        ui.drain();
        check(n.closes == 1 && !n.earlyClose && !n.earlyBitmap, name + ": cleanup failed");
        cases++;
    }
    static void opening() throws Exception {
        AnimatedFileNative n = new AnimatedFileNative();
        AnimatedFileDrawable d = new AnimatedFileDrawable(n);
        d.mDecoder = null;
        d.decoderCreated = false;
        AnimatedFileNative.opening = n;
        d.setAllowDecodeSingleFrame(true);
        Queue q = d.decodeQueue;
        FutureTask<Void> t = worker(n, q.pending.remove());
        d.recycle();
        check(q.quits == 0 && n.descriptor.valid(), "retired during initialization");
        finish(n, t);
        ui.drain();
        check(!n.descriptor.valid() && n.closes == 1 && q.quits == 1 && !n.earlyClose,
                "late decoder initialization retained resources");
        AnimatedFileNative.opening = null;
        cases++;
    }
    static void overlap(boolean frameFirst, boolean precise) throws Exception {
        AnimatedFileNative n = new AnimatedFileNative();
        AnimatedFileDrawable d = new AnimatedFileDrawable(n);
        d.setAllowDecodeSingleFrame(true);
        Queue q = d.decodeQueue;
        FutureTask<Void> frame = worker(n, q.pending.remove());
        FutureTask<Bitmap> preview = new FutureTask<>(() -> d.getFrameAtTime(12, precise));
        Thread t = new Thread(preview);
        t.setDaemon(true);
        t.start();
        check(n.previewEntered.await(3, TimeUnit.SECONDS), "preview not entered");
        d.recycle();
        if (frameFirst) {
            finish(n, frame);
        } else {
            n.previewRelease.countDown();
            preview.get(3, TimeUnit.SECONDS);
        }
        ui.drain();
        check(n.descriptor.valid() && n.closes == 0 && q.quits == 0, "first return released another reader");
        n.previewRelease.countDown();
        Bitmap produced = preview.get(3, TimeUnit.SECONDS);
        if (!frameFirst) finish(n,frame);
        ui.drain();
        check(!produced.recycled && q.quits == 1 && n.closes == 1 && !n.earlyClose, "preview lifetime");
        cases++;
    }
    public static void main(String[] args) throws Exception {
        file = new File(args[0]);
        check(file.createNewFile(), "fresh file");
        for (int kind = 0; kind < 3; kind++)
            for (String n : new String[]{"worker", "no-frame", "throw", "queued", "late-ui", "seek", "seek-busy", "parent", "duplicate", "dropped"})
                one(n, kind);
        for (String n : new String[]{"next", "skip", "seek-sync", "reset", "draw"}) synchronous(n);
        opening();
        for (boolean first : new boolean[]{true, false}) {
            overlap(first, true);
            overlap(first, false);
        }
        System.out.println("PASS " + cases + " decoder lifetime scenarios (JVM, real file handles, simulated native calls and queues)");
    }
}
"""


def run(args, src, native):
    with tempfile.TemporaryDirectory(prefix='decoder-', dir=HERE) as tmp:
        java = Path(tmp) / 'FrameTiming.java'
        java.write_text(build(src, native), encoding='utf-8')
        subprocess.run([args.javac, '-encoding', 'UTF-8', '-d', tmp, str(java)], check=True, timeout=60)
        subprocess.run([args.java, '-cp', tmp, 'FrameTiming', str(Path(tmp)/'probe.fd')], check=True, timeout=45)


if __name__ == '__main__':
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--java', default='java')
    p.add_argument('--javac', default='javac')
    args = p.parse_args()
    run(args, (SRC / 'AnimatedFileDrawable.java').read_text(encoding='utf-8'),
        (SRC / 'AnimatedFileNative.java').read_text(encoding='utf-8'))
