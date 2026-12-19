#!/usr/bin/env python3
"""Host JVM regression for TGS cache retirement. No Android, JNI, network or GC."""

import argparse
from pathlib import Path
import re
import subprocess
import tempfile


SRC = Path(__file__).resolve().parents[2] / "TMessagesProj/src/main/java/org/telegram"


def method(source, signature):
    start = source.index("    " + signature)
    return source[start:source.index("\n    }", start) + 6]


def java_source(drawable, cache):
    dice = (SRC / "ui/Components/RLottieDiceDrawable.java").read_text(encoding="utf-8")
    slots = (SRC / "ui/Components/SlotsDrawable.java").read_text(encoding="utf-8")
    def subclass_release(source, finish):
        return "\n".join(method(source, sig) for sig in (
            "public void recycle(boolean", "protected void decodeFrameFinishedInternal(",
            "protected void afterLoadFrameImpl(", finish))

    # Keep production queue cancellation, completion, frame dispatch, cache access and cleanup.
    methods = [method(drawable, sig) for sig in (
        "private void uiRunnableNoFrameImpl(", "private void uiRunnableImpl(",
        "private void uiRunnableGenerateCacheImpl(", "private void uiRunnableCacheFinishedImpl(",
        "protected final void checkRunningTasks(", "protected void decodeFrameFinishedInternal(",
        "protected final void recycleResources(", "protected void recycleNativePtr(",
        "public final void checkCacheCancel(",
        "protected final boolean hasParentView(", "public void recycle(boolean",
        "private boolean canLoadFrames(", "public final void stop(",
        "private void loadFrameRunnableInternal(", "private int loadFrameRunnableImpl()",
        "protected int loadFrameRunnableImpl(Bitmap", "protected void afterLoadFrameImpl(",
        "private void checkDispatchOnAnimationEnd(",
    )]
    # Including only existing guards permits the same test to run against the prior revision.
    methods.extend(method(drawable, sig) for sig in (
        "private synchronized BitmapsCache beginCacheUse(", "private void endCacheUse(",
        "private void retireCache(",
    ) if sig in drawable)
    fields = re.findall(r"^    (?:private |protected )?(?:volatile )?(?:int cacheUsers|"
                        r"BitmapsCache bitmapsCache|boolean isRecycled|boolean generatingCache|"
                        r"Runnable cacheGenerateTask|Runnable loadFrameTask);", drawable, re.M)
    return (HARNESS.replace("/*DRAWABLE*/", "\n".join(fields + methods))
            .replace("/*DICE*/", subclass_release(dice, "protected void recycleNativePtr("))
            .replace("/*SLOTS*/", subclass_release(slots, "private void recycleInternal("))
            .replace("/*CACHE*/", method(cache, "public void recycle(")))


HARNESS = r"""
import java.io.*;
import java.lang.ref.WeakReference;
import java.util.*;
import java.util.concurrent.*;
import java.util.concurrent.atomic.AtomicInteger;

public class RLottieCacheTest {
    static File file;
    static int checks;
    static void check(boolean ok, String message) {
        checks++;
        if (!ok) throw new AssertionError(message);
    }
    static class Queue {
        final ConcurrentLinkedQueue<Runnable> pending = new ConcurrentLinkedQueue<>();
        void postRunnable(Runnable r) { pending.add(r); }
        void cancelRunnable(Runnable r) { pending.remove(r); }
        void drain() { for (Runnable r; (r = pending.poll()) != null;) r.run(); }
    }
    static final Queue ui = new Queue(), lottieCacheGenerateQueue = new Queue();
    static class Utilities { static final Queue globalQueue = new Queue(); }
    static class DispatchQueuePoolBackground {
        static void execute(Runnable r) { Utilities.globalQueue.postRunnable(r); }
    }
    static class AndroidUtilities {
        static void runOnUIThread(Runnable r, long delay) { ui.postRunnable(r); }
        static void runOnUIThread(Runnable r) { ui.postRunnable(r); }
        static void recycleBitmaps(ArrayList<Bitmap> frames) {
            for (Bitmap frame : frames) if (frame != null) recycleBitmap(frame);
        }
        static void recycleBitmap(Bitmap frame) {
            if (frame.recycled) throw new AssertionError("double bitmap release");
            frame.recycled = true;
        }
    }
    static class Bitmap {
        boolean recycled;
        enum Config { ALPHA_8, ARGB_8888 }
        static Bitmap createBitmap(int w,int h,Config c) { return new Bitmap(); }
    }
    static class View { boolean isAttachedToWindow() { return false; } }
    static class FileLog {
        static void e(Exception e) {
            if (!(e instanceof IllegalStateException) || !"injected".equals(e.getMessage()))
                throw new AssertionError(e);
        }
    }
    static class RLottieNative {
        File file;
        Object json, colorReplacement;
        int fitzModifier;
        static RLottieNative createFromFile(Object... args) { throw new AssertionError("unexpected JNI"); }
        Gate gate;
        int closes;
        int getFrame(int i, Bitmap b, boolean clear) {
            if (gate != null) gate.block();
            return 0;
        }
        void recycle() {
            if (++closes != 1) throw new AssertionError("duplicate native release");
        }
    }
    static class Gate {
        final CountDownLatch entered = new CountDownLatch(1), release = new CountDownLatch(1);
        boolean fail;
        void pause() throws Exception {
            entered.countDown();
            if (!release.await(6, TimeUnit.SECONDS)) throw new AssertionError("worker blocked");
            if (fail) throw new IllegalStateException("injected");
        }
        void block() {
            try { pause(); } catch (InterruptedException e) { throw new AssertionError(e); }
            catch (Exception e) { throw new IllegalStateException("injected", e); }
        }
        FutureTask<Void> start(Runnable r) throws Exception {
            FutureTask<Void> task = new FutureTask<>(r, null);
            Thread worker = new Thread(task);
            worker.setDaemon(true);
            worker.start();
            check(entered.await(3, TimeUnit.SECONDS), "worker never entered cache");
            return task;
        }
        void finish(FutureTask<Void> task) throws Exception {
            release.countDown();
            task.get(3, TimeUnit.SECONDS);
        }
    }
    static class BitmapsCache {
        static int tasks;
        static void incrementTaskCounter() { tasks++; }
        static void decrementTaskCounter() { tasks--; }
        volatile boolean recycled;
        RandomAccessFile cachedFile;
        FileDescriptor descriptor;
        final Gate read = new Gate(), write = new Gate();
        boolean missing;
        BitmapsCache() throws IOException { publish(); }
        void publish() throws IOException {
            if (cachedFile != null) cachedFile.close();
            cachedFile = new RandomAccessFile(file, "r");
            descriptor = cachedFile.getFD();
        }
        void createCache() throws Exception {
            write.pause();
            publish(); // Like createCache(), publish the replacement read descriptor at completion.
            missing = false;
        }
        int getFrame(int i, Bitmap b) throws Exception { read.pause(); return missing ? -1 : 0; }
        boolean needGenCache() { return missing; }
        /*CACHE*/
    }
    static class TrackedCache extends BitmapsCache {
        final AtomicInteger closes = new AtomicInteger();
        TrackedCache() throws IOException {}
        public void recycle() { closes.incrementAndGet(); super.recycle(); }
        boolean open() { return closes.get() == 0 && !recycled && descriptor.valid(); }
        boolean closed() { return closes.get() == 1 && recycled && cachedFile == null && !descriptor.valid(); }
    }
    static class Drawable {
        boolean isRunning, genCacheSend, destroyWhenDone, waitingForNextTask;
        boolean decodeSingleFrame, singleFrameDecoded, pendingNativeInit, fallbackCache, isSingleChannel;
        boolean precache, shouldLimitFps, allowDrawFramesWhileCacheGenerating;
        int width = 1, height = 1, retryDelay, currentFrame;
        int[] metaData = {1};
        int customEndFrame = -1, autoRepeat, autoRepeatCount, autoRepeatPlayCount, isDice;
        boolean playInDirectionOfCustomEndFrame, nextFrameIsLast, resetVibrationAfterRestart;
        Object vibrationPattern;
        WeakReference<View> masterParent;
        List<View> parentViews = new ArrayList<>();
        RLottieNative nativePtr, args;
        Object layerColors;
        Bitmap nextRenderingBitmap, renderingBitmap, backgroundBitmap;
        Runnable onAnimationEndListener, whenCacheDone;
        Runnable uiRunnableCacheFinished = this::uiRunnableCacheFinishedImpl;
        Runnable uiRunnableGenerateCache = this::uiRunnableGenerateCacheImpl;
        Runnable uiRunnable = this::uiRunnableImpl, uiRunnableNoFrame = this::uiRunnableNoFrameImpl;
        CountDownLatch frameWaitSync;
        Drawable(BitmapsCache cache) { bitmapsCache = cache; precache = cache != null; }
        View getCallback() { return null; }
        void invalidateInternal() {}
        void checkChoreographer() {}
        void scheduleNextGetFrame() {
            if (!isRecycled && loadFrameTask == null && nextRenderingBitmap == null)
                throw new AssertionError("unexpected frame");
        }
        void createCacheGenQueue() { throw new AssertionError(); }
        void applyPendingColorsUpdates() {}
        final int LOAD_FRAME_RESULT_OK = 1, LOAD_FRAME_RESULT_ERROR = 2, LOAD_FRAME_RESULT_RECYCLED = 3;
        int beforeLoadFrameImpl() { return isRecycled ? LOAD_FRAME_RESULT_RECYCLED : LOAD_FRAME_RESULT_OK; }
        /*DRAWABLE*/
    }
    // Use the same controlled decoder for all three. Keep each subclass's actual
    // task completion, pointer ownership and release logic.
    static class Dice extends Drawable {
        boolean loadingInBackground, secondLoadingInBackground, destroyAfterLoading;
        RLottieNative secondNativePtr = new RLottieNative();
        int diceSwitchFramesCount = -1, secondFramesCount = 1;
        Dice() { super(null); isDice = 1; }
        /*DICE*/
    }
    static class Slots extends Dice {
        Bitmap backgroundBitmapTmp = new Bitmap();
        RLottieNative[] lottieNatives = { new RLottieNative(), new RLottieNative() };
        RLottieNative[] secondLottieNatives = { secondNativePtr };
        Slots() { nativePtr = lottieNatives[0]; }
        /*SLOTS*/
    }

    static void directFrame(Drawable d, String stage, boolean attached) throws Exception {
        if (attached) d.parentViews.add(new View());
        if (d.nativePtr == null) d.nativePtr = new RLottieNative();
        RLottieNative nativeFrame = d.nativePtr;
        RLottieNative second = d instanceof Dice dice ? dice.secondNativePtr : null;
        Bitmap scratch = d instanceof Slots slots ? slots.backgroundBitmapTmp : null;
        Bitmap rendered = d.renderingBitmap = new Bitmap();
        Gate gate = new Gate();
        if (stage.equals("finishing")) d.onAnimationEndListener = gate::block;
        else nativeFrame.gate = gate;
        gate.fail = stage.equals("failure");
        FutureTask<Void> frame = gate.start(d.loadFrameTask = d::loadFrameRunnableInternal);
        Bitmap decoding = d.backgroundBitmap;
        boolean waiting = stage.startsWith("waiting");
        if (waiting) {
            gate.finish(frame);
            if (stage.equals("waitingDraw")) ui.drain();
            check(d.nextRenderingBitmap == decoding && d.loadFrameTask != null, "live frame discarded");
        }
        d.recycle(false);
        if (!waiting) {
            check(!decoding.recycled && !rendered.recycled && d.nativePtr == nativeFrame
                    && nativeFrame.closes == 0 && d.loadFrameTask != null, "early release in " + stage);
            gate.finish(frame);
        }
        ui.drain();
        Utilities.globalQueue.drain();
        String label = d.getClass().getSimpleName() + " " + stage + " attached=" + attached;
        check(d.loadFrameTask == null && d.nativePtr == null && nativeFrame.closes == 1,
                label + " retained task or pointer");
        check(decoding.recycled && rendered.recycled && d.nextRenderingBitmap == null
                && d.renderingBitmap == null && d.backgroundBitmap == null, label + " retained bitmap");
        check(second == null || (second.closes == 1 && ((Dice)d).secondNativePtr == null),
                label + " retained second pointer");
        check(scratch == null || (scratch.recycled && ((Slots)d).backgroundBitmapTmp == null),
                label + " retained slot scratch buffer");
        d.recycle(true);
        ui.drain();
        Utilities.globalQueue.drain();
        check(BitmapsCache.tasks == 0, label + " changed cache task count");
    }
    static void inFlight(boolean reader, boolean writer, boolean detach, boolean readFirst,
                         boolean fail) throws Exception {
        TrackedCache c = new TrackedCache();
        Drawable d = new Drawable(c);
        d.allowDrawFramesWhileCacheGenerating = reader && writer;
        c.read.fail = c.write.fail = fail;
        FutureTask<Void> gen = null, frame = null;
        if (writer) {
            d.uiRunnableGenerateCacheImpl();
            gen = c.write.start(lottieCacheGenerateQueue.pending.remove());
        }
        if (reader) frame = c.read.start(d.loadFrameTask = d::loadFrameRunnableInternal);
        Bitmap inUse = d.backgroundBitmap;
        if (detach) d.checkCacheCancel();
        d.recycle(false);
        d.recycle(false);
        check(c.open(), "in-flight cache closed before its worker was done");
        if (reader && writer) {
            if (readFirst) c.read.finish(frame); else c.write.finish(gen);
            ui.drain();
            check(c.open(), "first completion closed another worker's handle");
            if (!readFirst) check(!inUse.recycled, "generator completion recycled a reader's frame");
        }
        if (reader && (!writer || !readFirst)) c.read.finish(frame);
        if (writer && (!reader || readFirst)) c.write.finish(gen);
        check(c.closed(), "last worker failed to close the current descriptor exactly once");
        ui.drain();
        check(!reader || inUse.recycled, "frame was retained after UI completion");
        check(d.bitmapsCache == null && d.loadFrameTask == null && d.cacheGenerateTask == null,
              "terminal callback retained work");
        d.recycle(false);
        check(c.closed() && BitmapsCache.tasks == 0, "duplicate cleanup or task decrement");
    }
    static void cancellationAndReuse() throws Exception {
        TrackedCache c = new TrackedCache();
        Drawable d = new Drawable(c);
        d.uiRunnableGenerateCacheImpl();
        d.checkCacheCancel();
        check(c.open() && !d.generatingCache && lottieCacheGenerateQueue.pending.isEmpty(),
              "temporary detach should preserve the cache");
        d.uiRunnableGenerateCacheImpl();
        FutureTask<Void> task = c.write.start(lottieCacheGenerateQueue.pending.remove());
        c.write.finish(task);
        ui.drain();
        check(c.open() && BitmapsCache.tasks == 0, "reattachment failed");
        d.uiRunnableGenerateCacheImpl();
        Runnable late = lottieCacheGenerateQueue.pending.peek();
        FileDescriptor original = c.descriptor;
        d.recycle(false);
        check(c.closed() && !d.generatingCache && lottieCacheGenerateQueue.pending.isEmpty(),
              "queued cancellation retained a cache or generation flag");
        late.run();
        ui.drain();
        check(c.closed() && c.descriptor == original && BitmapsCache.tasks == 0, "late job reopened cache");
    }
    static void cacheMissThenRead() throws Exception {
        TrackedCache c = new TrackedCache();
        c.missing = true;
        Drawable d = new Drawable(c);
        d.parentViews.add(new View());
        AtomicInteger completions = new AtomicInteger();
        d.whenCacheDone = completions::incrementAndGet;
        FutureTask<Void> miss = c.read.start(d.loadFrameTask = d::loadFrameRunnableInternal);
        c.read.finish(miss);
        ui.drain();
        check(d.generatingCache && BitmapsCache.tasks == 1, "cache miss did not schedule generation");
        FutureTask<Void> writer = c.write.start(lottieCacheGenerateQueue.pending.remove());
        c.write.finish(writer);
        ui.drain();
        check(c.open() && !c.missing && completions.get() == 1, "generation was not reusable");
        d.loadFrameTask = d::loadFrameRunnableInternal;
        d.loadFrameTask.run();
        check(d.nextRenderingBitmap != null && c.open(), "cached frame was not available");
        // A parent callback can still be registered during terminal recycle. There will be no draw.
        Bitmap frame = d.nextRenderingBitmap;
        d.recycle(false);
        ui.drain();
        check(c.closed() && frame.recycled && d.loadFrameTask == null, "retired frame awaits a draw");
    }
    static void independent() throws Exception {
        TrackedCache a = new TrackedCache(), b = new TrackedCache();
        Drawable first = new Drawable(a), second = new Drawable(b);
        FutureTask<Void> frame = a.read.start(first.loadFrameTask = first::loadFrameRunnableInternal);
        first.recycle(false);
        second.recycle(false);
        check(a.open() && b.closed(), "independent drawables shared retirement state");
        a.read.finish(frame);
        ui.drain();
        check(a.closed() && b.closed(), "independent descriptors did not close");
    }
    public static void main(String[] args) throws Exception {
        file = new File(args[0]);
        check(file.createNewFile(), "expected a fresh test file");
        new Drawable(null).recycle(false);
        inFlight(true, false, false, true, false);
        inFlight(true, false, false, true, true);
        inFlight(false, true, false, false, false);
        inFlight(false, true, true, false, false);
        inFlight(false, true, true, false, true);
        inFlight(true, true, true, true, false);
        inFlight(true, true, true, false, false);
        cancellationAndReuse();
        cacheMissThenRead();
        independent();
        for (String stage : List.of("waitingDraw", "waitingUi", "decode", "failure", "finishing")) {
            directFrame(new Drawable(null), stage, true);
        }
        directFrame(new Dice(), "decode", true);
        directFrame(new Dice(), "waitingDraw", true);
        directFrame(new Slots(), "decode", true);
        directFrame(new Slots(), "decode", false);
        directFrame(new Slots(), "waitingUi", true);
        directFrame(new Slots(), "waitingDraw", true);
        directFrame(new Slots(), "failure", true);
        System.out.println("PASS " + checks + " checks: RLottie cache and native frame retirement, dice and slots");
    }
}
"""


def run(args, drawable, cache):
    with tempfile.TemporaryDirectory(prefix="rlottie-cache-", dir=Path(__file__).parent) as tmp:
        path = Path(tmp)
        java = path / "RLottieCacheTest.java"
        java.write_text(java_source(drawable, cache), encoding="utf-8")
        subprocess.run([args.javac, "-encoding", "UTF-8", "-d", tmp, str(java)], check=True, timeout=60)
        subprocess.run([args.java, "-cp", tmp, "RLottieCacheTest", str(path / "one.pcache")],
                       check=True, timeout=45)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--java", default="java")
    parser.add_argument("--javac", default="javac")
    run(parser.parse_args(), (SRC / "ui/Components/RLottieDrawable.java").read_text(encoding="utf-8"),
        (SRC / "messenger/utils/BitmapsCache.java").read_text(encoding="utf-8"))
