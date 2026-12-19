#!/usr/bin/env python3
"""Exercise the animation cache's production lifetime paths on a host JVM."""

import argparse
from pathlib import Path
import re
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parents[2]
SRC = ROOT / "TMessagesProj/src/main/java/org/telegram"


def method(text, signature):
    start = text.index("    " + signature)
    return text[start:text.index("\n    }", start) + 6]


def java_source(drawable, cache):
    # Keep the real frame guard, cache branch, exception handling and callbacks.
    # This harness has no FFmpeg decoder. Remove only its creation and frame path.
    frame = method(drawable, "private void loadFrameRunnableImpl(")
    frame = (frame[:frame.index("        if (!decoderCreated")]
             + frame[frame.index("        try {\n            if (bitmapsCache != null)"):
                     frame.index("            if (mDecoder != null || metaData")]
             + frame[frame.rindex("\n        } catch (Throwable"):])
    # Optional extraction allows a red run on the original implementation too.
    guards = [method(drawable, sig) for sig in (
        "private boolean beginCacheUse(", "private void endCacheUse(", "private void retireCache(",
        "private synchronized boolean beginDecoderUse(", "private void endDecoderUse(",
        "private void runFrameTask(", "private void releaseDecoderResources("
    ) if sig in drawable]
    fields = re.findall(r"^    private (?:volatile )?(?:int cacheUsers|int decoderUsers|boolean isRecycled|"
                        r"boolean cacheRetired|boolean cacheReleased)[^;]*;", drawable, re.M)
    production = [method(drawable, signature) for signature in (
        "public void addSecondParentView(", "public void removeSecondParentView(",
        "public void recycle(", "private void uiRunnableGenerateCacheImpl(",
        "private void uiRunnableNoFrameImpl(")]
    cleanup = cache.index("Runnable cleanupSharedBuffers =")
    cleanup_field = cache[cache.rindex("\n", 0, cleanup):cache.index("\n    };", cleanup) + 7]
    harness = HARNESS.replace("loadFrameRunnableImpl", "runFrameTask") if "void runFrameTask(" in drawable else HARNESS
    return (harness.replace("/*CACHE*/", cleanup_field + "\n" + method(cache, "public void recycle("))
            .replace("/*DRAWABLE*/", "\n".join(fields + guards + production + [frame])))


HARNESS = r"""
import java.io.*;
import java.lang.reflect.*;
import java.nio.file.*;
import java.util.*;
import java.util.concurrent.*;

public class AnimationCacheTest {
    static Path file;
    static int checks;
    static void check(boolean ok, String reason) {
        checks++;
        if (!ok) throw new AssertionError(reason);
    }

    // Run workers at known boundaries. No timing sleeps, GC or finalizers.
    static class Gate {
        final CountDownLatch entered = new CountDownLatch(1);
        final CountDownLatch release = new CountDownLatch(1);
        volatile boolean fail;
        void run() {
            entered.countDown();
            try {
                if (!release.await(8, TimeUnit.SECONDS)) throw new AssertionError("worker blocked");
            } catch (InterruptedException e) { throw new AssertionError(e); }
            if (fail) throw new IllegalStateException("injected cache error");
        }
        void awaitEntry() throws Exception {
            check(entered.await(4, TimeUnit.SECONDS), "worker did not enter cache");
        }
    }

    static class BitmapsCache {
        static final ConcurrentHashMap<Thread, byte[]> sharedBuffers = new ConcurrentHashMap<>();
        static volatile boolean cleanupScheduled;
        static int tasks;
        static int workerDecrements;
        static void incrementTaskCounter() { tasks++; }
        static void decrementTaskCounter() {
            if (Thread.currentThread() != AndroidUtilities.main) workerDecrements++;
            tasks--;
        }
        static class Metadata { int frame; }
        volatile boolean recycled;
        RandomAccessFile cachedFile;
        FileDescriptor descriptor;
        final Gate read = new Gate(), generate = new Gate();

        BitmapsCache() throws IOException { open(); }
        void open() throws IOException {
            cachedFile = new RandomAccessFile(file.toFile(), "r");
            descriptor = cachedFile.getFD();
        }
        int getFrame(Bitmap b, Metadata m) { read.run(); return 0; }
        void createCache() throws IOException {
            generate.run();
            // Generation publishes a newly opened read handle just before it returns.
            if (cachedFile != null) cachedFile.close();
            open();
        }
        boolean needGenCache() { return false; }
        int getFrameCount() { return 1; }
        boolean closed() { return recycled && cachedFile == null && !descriptor.valid(); }
        /*CACHE*/
    }

    static class TrackedCache extends BitmapsCache {
        int closes;
        TrackedCache() throws IOException {}
        @Override public void recycle() { closes++; super.recycle(); }
        @Override int getFrame(Bitmap b, Metadata m) { super.getFrame(b, m); return -1; }
    }

    static class View {}
    static class Bitmap {}
    static class AnimatedFileBuffer {
        Bitmap bitmap = new Bitmap();
        int time;
        boolean opaque;
        static AnimatedFileBuffer of(int w, int h) { return new AnimatedFileBuffer(); }
    }
    static class Queue {
        Runnable pending;
        void postRunnable(Runnable r) { pending = r; }
        void cancelRunnable(Runnable r) { if (r == pending) pending = null; }
        void recycle() {}
    }
    static class RLottieDrawable {
        static Queue lottieCacheGenerateQueue = new Queue();
        static void createCacheGenQueue() { lottieCacheGenerateQueue = new Queue(); }
    }
    static class AndroidUtilities {
        static Runnable delayed;
        static void runOnUIThread(Runnable r, long delay) { delayed = r; }
        static final ArrayDeque<Runnable> ui = new ArrayDeque<>();
        static boolean deferUi;
        static void runOnUIThread(Runnable r) {
            if (deferUi) ui.addLast(r);
            else r.run();
        }
        static final Thread main = Thread.currentThread();
        static void executeOnUIThread(Runnable r) {
            if (deferUi && Thread.currentThread() != main) ui.addLast(r);
            else r.run();
        }
        static void recycleBitmaps(ArrayList<Bitmap> b) {}
    }
    static class FileLog {
        static int errors;
        static void e(Throwable t) {
            if (!(t instanceof IllegalStateException) || !"injected cache error".equals(t.getMessage()))
                throw new AssertionError(t);
            errors++;
        }
    }
    static class Stream { void cancel(boolean all) {} }
    static class AnimatedFileDrawable {
        final BitmapsCache bitmapsCache;
        AnimatedFileDrawable(BitmapsCache cache) { bitmapsCache = cache; }
        final List<View> secondParentViews = new ArrayList<>();
        final ArrayList<AnimatedFileBuffer> unusedBuffers = new ArrayList<>();
        AnimatedFileBuffer renderingBuffer, nextRenderingBuffer, nextRenderingBuffer2, backgroundBuffer;
        boolean isRunning, recycleWithSecond, generatingCache, destroyWhenDone, isRestarted;
        long startTime, lastFrameDecodeTime;
        int renderingWidth = 1, renderingHeight = 1;
        int[] roundRadiusBackup, metaData = new int[5];
        int pendingSeekToUI = -1, pendingSeekTo = -1, invalidateAfter;
        Runnable cacheGenRunnable, loadFrameTask, uiRunnable = () -> {};
        final Runnable uiRunnableNoFrame = this::uiRunnableNoFrameImpl;
        final Runnable uiRunnableGenerateCache = this::uiRunnableGenerateCacheImpl;
        BitmapsCache.Metadata cacheMetadata;
        Queue mDecoder, decodeQueue;
        Stream stream;
        void checkChoreographer() {}
        void chekDestroyDecoder() {}
        void scheduleNextGetFrame() {}
        void invalidateInternal() {}
        void setRoundRadius(int[] r) {}
        AnimatedFileDrawable getPaint() { return this; }
        void setShader(Object shader) {}
        /*DRAWABLE*/
    }

    static FutureTask<Void> worker(Runnable r) {
        FutureTask<Void> result = new FutureTask<>(r, null);
        Thread thread = new Thread(result);
        thread.setDaemon(true);
        thread.start();
        return result;
    }

    static void cleanupTask() throws Exception {
        Field f = BitmapsCache.class.getDeclaredField("cleanupSharedBuffers");
        check(Modifier.isStatic(f.getModifiers()) && Modifier.isFinal(f.getModifiers()),
            "shared cleanup must not retain a cache instance");
        Runnable task = (Runnable)f.get(null);
        for (Field field : task.getClass().getDeclaredFields())
            check(Modifier.isStatic(field.getModifiers()), "cleanup captures instance state");
        Thread alive = Thread.currentThread();
        Thread dead = new Thread();
        BitmapsCache.sharedBuffers.put(alive, new byte[1]);
        BitmapsCache.sharedBuffers.put(dead, new byte[1]);
        BitmapsCache.cleanupScheduled = true;
        task.run();
        check(BitmapsCache.sharedBuffers.size() == 1 && BitmapsCache.sharedBuffers.containsKey(alive),
            "evict only dead thread buffers");
        check(AndroidUtilities.delayed == task, "repost same stateless callback");
        AndroidUtilities.delayed = null;
        BitmapsCache.sharedBuffers.clear();
        task.run();
        check(!BitmapsCache.cleanupScheduled && AndroidUtilities.delayed == null, "stop on empty pool");
    }

    static void idle() throws Exception {
        new AnimatedFileDrawable(null).recycle();
        BitmapsCache c = new BitmapsCache();
        AnimatedFileDrawable d = new AnimatedFileDrawable(c);
        View first = new View(), second = new View();
        d.addSecondParentView(first);
        d.addSecondParentView(second);
        d.recycle();
        d.removeSecondParentView(first);
        check(!d.isRecycled && c.descriptor.valid(), "retire only after last secondary parent");
        d.removeSecondParentView(second);
        check(d.isRecycled && c.closed(), "idle drawable must close its read descriptor immediately");
        d.recycle();
        check(c.closed(), "repeated recycle");
    }

    static void queued() throws Exception {
        BitmapsCache c = new BitmapsCache();
        AnimatedFileDrawable d = new AnimatedFileDrawable(c);
        d.uiRunnableGenerateCacheImpl();
        Runnable fetched = RLottieDrawable.lottieCacheGenerateQueue.pending;
        check(fetched != null && BitmapsCache.tasks == 1, "generation queued");
        d.recycle();
        check(c.closed() && RLottieDrawable.lottieCacheGenerateQueue.pending == null,
              "queued work is cancelled without pinning cache");
        c.generate.release.countDown();
        c.read.release.countDown();
        fetched.run(); // Worker already dequeued when cancellation happened.
        d.loadFrameRunnableImpl();
        check(c.generate.entered.getCount() == 1 && c.read.entered.getCount() == 1,
              "late jobs cannot use the retired cache");
        check(c.closed() && BitmapsCache.tasks == 0, "no re-open or duplicate task decrement");
    }

    static void deferredUiCompletion() throws Exception {
        TrackedCache c = new TrackedCache();
        AnimatedFileDrawable d = new AnimatedFileDrawable(c);
        AndroidUtilities.deferUi = true;
        try {
            // Workers complete one at a time, leaving both real callbacks queued.
            d.uiRunnableGenerateCacheImpl();
            c.generate.release.countDown();
            worker(d.cacheGenRunnable).get(4, TimeUnit.SECONDS);
            check(AndroidUtilities.ui.size() == 1 && BitmapsCache.tasks == 1 && d.generatingCache,
                  "generation completion waits for the UI");
            d.loadFrameTask = d::loadFrameRunnableImpl;
            c.read.release.countDown();
            worker(d.loadFrameTask).get(4, TimeUnit.SECONDS);
            check(AndroidUtilities.ui.size() == 2 && AndroidUtilities.ui.peekLast() == d.uiRunnableNoFrame
                  && d.loadFrameTask != null, "frame completion is also queued");
            check(c.descriptor.valid() && c.closes == 0, "workers released cache use without retiring it");
            d.recycle();
            check(c.closed() && c.closes == 1, "no UI completion needed to release the read handle");
            check(BitmapsCache.tasks == 0 && d.cacheGenRunnable == null,
                  "recycle balances generation accounting before completion");
            AndroidUtilities.ui.removeFirst().run();
            check(!d.generatingCache && BitmapsCache.tasks == 0 && c.closes == 1,
                  "late generation callback must not decrement twice");
            AndroidUtilities.ui.removeFirst().run();
            check(d.loadFrameTask == null && AndroidUtilities.ui.isEmpty(),
                  "late frame callback completes without more UI work");
            d.recycle();
            check(c.closed() && c.closes == 1 && BitmapsCache.tasks == 0,
                  "draining callbacks and repeated recycle cannot close twice");
        } finally {
            AndroidUtilities.deferUi = false;
            AndroidUtilities.ui.clear();
        }
    }

    static void workerRetire(boolean completionFirst) throws Exception {
        BitmapsCache otherCache = new BitmapsCache();
        AnimatedFileDrawable other = new AnimatedFileDrawable(otherCache);
        other.uiRunnableGenerateCacheImpl();
        BitmapsCache c = new BitmapsCache();
        AnimatedFileDrawable d = new AnimatedFileDrawable(c);
        d.uiRunnableGenerateCacheImpl();
        Runnable job = d.cacheGenRunnable;
        int oldErrors = BitmapsCache.workerDecrements;
        AndroidUtilities.deferUi = true;
        try {
            // The UI may receive a completion before or after retirement.
            c.generate.release.countDown();
            if (completionFirst) worker(job).get(4, TimeUnit.SECONDS);
            worker(d::recycle).get(4, TimeUnit.SECONDS);
            check(BitmapsCache.workerDecrements == oldErrors && BitmapsCache.tasks == 2,
                  "worker retirement touched the UI-owned task counter");
            check(d.cacheGenRunnable == job, "worker retirement changed the queued task");
            if (!completionFirst) worker(job).get(4, TimeUnit.SECONDS);
            while (!AndroidUtilities.ui.isEmpty()) AndroidUtilities.ui.removeFirst().run();
            check(d.cacheGenRunnable == null && BitmapsCache.tasks == 1 && c.closed(),
                  "cancel and completion must balance one task");
            check(other.cacheGenRunnable != null && otherCache.descriptor.valid(),
                  "unrelated generator must keep its reservation");
            other.recycle();
            check(BitmapsCache.tasks == 0 && otherCache.closed(), "all reservations returned");
        } finally {
            AndroidUtilities.deferUi = false;
            AndroidUtilities.ui.clear();
        }
    }

    static void inFlight(boolean reader, boolean writer, boolean readFirst, boolean fail) throws Exception {
        BitmapsCache c = new BitmapsCache();
        AnimatedFileDrawable d = new AnimatedFileDrawable(c);
        c.read.fail = c.generate.fail = fail;
        int errors = FileLog.errors;
        FutureTask<Void> gen = null, read = null;
        if (writer) {
            d.uiRunnableGenerateCacheImpl();
            gen = worker(d.cacheGenRunnable);
            c.generate.awaitEntry();
        }
        if (reader) {
            d.loadFrameTask = d::loadFrameRunnableImpl;
            read = worker(d.loadFrameTask);
            c.read.awaitEntry();
        }
        d.recycle();
        check(!c.recycled && c.descriptor.valid(), "in-flight cache handle closed early");
        if (reader && writer) {
            (readFirst ? c.read : c.generate).release.countDown();
            (readFirst ? read : gen).get(4, TimeUnit.SECONDS);
            check(!c.recycled && c.descriptor.valid(), "first completion must not retire another user's cache");
        }
        c.read.release.countDown();
        c.generate.release.countDown();
        if (read != null) read.get(4, TimeUnit.SECONDS);
        if (gen != null) gen.get(4, TimeUnit.SECONDS);
        check(c.closed(), "last worker must close the current read descriptor even on exception");
        check(BitmapsCache.tasks == 0, "no abandoned generation accounting");
        check(FileLog.errors == errors + (fail ? 1 : 0), "only the injected failure was logged");
    }

    public static void main(String[] args) throws Exception {
        file = Files.createTempFile(Path.of(args[0]), "frame", ".cache");
        idle();
        cleanupTask();
        queued();
        deferredUiCompletion();
        workerRetire(false);
        workerRetire(true);
        inFlight(true, false, true, false);
        inFlight(false, true, false, false);
        inFlight(true, true, false, false);
        inFlight(true, true, true, false);
        inFlight(true, false, true, true);
        inFlight(false, true, false, true);
        System.out.println("PASS " + checks + " checks: cache lifetime, real FD closure and stateless cleanup");
    }
}
"""


def run(args, drawable, cache):
    with tempfile.TemporaryDirectory(prefix="animation-cache-", dir=Path(__file__).parent) as tmp:
        java = Path(tmp, "AnimationCacheTest.java")
        java.write_text(java_source(drawable, cache), encoding="utf-8")
        subprocess.run([args.javac, "-encoding", "UTF-8", "-d", tmp, str(java)], check=True, timeout=90)
        subprocess.run([args.java, "-cp", tmp, "AnimationCacheTest", tmp], check=True, timeout=45)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--java", default="java")
    parser.add_argument("--javac", default="javac")
    args = parser.parse_args()
    run(args, (SRC / "ui/Components/AnimatedFileDrawable.java").read_text(encoding="utf-8"),
        (SRC / "messenger/utils/BitmapsCache.java").read_text(encoding="utf-8"))
    print("Host only: real lifetime methods, stubbed Android scheduler, animation and cache I/O operations.")


if __name__ == "__main__":
    main()
