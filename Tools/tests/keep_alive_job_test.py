#!/usr/bin/env python3
"""Exercise the real keep-alive job and both Android enqueue paths on a host JDK."""
import argparse
from pathlib import Path
import subprocess
import tempfile


def member(source, signature):
    start = source.index(signature)
    return source[start:source.index("\n    }", start) + len("\n    }")]


def production():
    root = Path(__file__).resolve().parents[2] / "TMessagesProj/src/main/java/org/telegram/messenger"
    keep = (root / "KeepAliveJob.java").read_text("utf-8")
    support = (root / "support/JobIntentService.java").read_text("utf-8")
    notifications = (root / "NotificationsController.java").read_text("utf-8")
    settings = (root.parent / "ui/NotificationsSettingsActivity.java").read_text("utf-8")
    assert "postRunnable(withMessageCompletion(countDownLatch," in member(notifications, "public void processNewMessages(")
    for action in ("addWeakObserver", "removeObserver"):
        assert "getGlobalInstance()." + action + "(this, NotificationCenter.backgroundConnectionPolicyChanged)" in settings
    pieces = [member(support, s) for s in (
        "abstract static class WorkEnqueuer",
        "static final class CompatWorkEnqueuer",
        "static final class JobWorkEnqueuer",
        "public static void enqueueWork(@NonNull Context context, @NonNull Class",
        "public static void enqueueWork(@NonNull Context context, @NonNull ComponentName",
        "static WorkEnqueuer getWorkEnqueuer(",
        "interface CompatJobEngine",
        "static final class JobServiceEngineImpl",
        "interface GenericWorkItem",
        "final class CommandProcessor",
        "public boolean onStopCurrentWork()",
        "boolean doStopCurrentWork()",
        "void ensureProcessorRunningLocked(",
        "void processorFinished()",
        "\n    GenericWorkItem dequeueWork() {",
    )]
    return (HOST.replace("/* ENQUEUE */", "\n".join(pieces).replace("@NonNull ", ""))
            .replace("/* COMPLETION */", member(notifications, "private static Runnable withMessageCompletion("))
            .replace("/* SETTINGS */", member(settings, "public void didReceivedNotification("))
            .replace("/* JOB */", "static " + keep[keep.index("public class KeepAliveJob"):]))


HOST = r"""
import java.util.*;
import java.util.concurrent.*;

class KeepAliveHost {
    static class Build { static class VERSION { static int SDK_INT; } }
    static class BuildVars { static final boolean LOGS_ENABLED = false; }
    static class Log { static void d(String tag, String line) {} }
    static class FileLog { static void d(String line) {} static void e(Throwable error) {} }
    static class ApplicationLoader { static Context applicationContext = new Context(); }
    static class Utilities {
        static final Utilities globalQueue = new Utilities();
        final BlockingQueue<Runnable> timers = new LinkedBlockingQueue<>();
        void postRunnable(Runnable work) { work.run(); }
        void postRunnable(Runnable work, long delay) {
            require(delay == 60_000, "changed job timeout");
            timers.add(work);
        }
        void cancelRunnable(Runnable work) { timers.remove(work); }
    }
    record ComponentName(Context context, Class<?> cls) {
        String getClassName() { return cls.getName(); }
    }
    static class Intent {
        Intent() {} Intent(Intent src) {}
        void setComponent(ComponentName component) {}
        void setExtrasClassLoader(ClassLoader loader) {}
    }
    static class PowerManager {
        static final int PARTIAL_WAKE_LOCK = 1;
        WakeLock newWakeLock(int level, String name) { return new WakeLock(); }
        static class WakeLock {
            void acquire(long timeout) {} void release() {} void setReferenceCounted(boolean value) {}
        }
    }
    static class JobInfo {
        static final int NETWORK_TYPE_ANY = 1;
        static class Builder {
            Builder(int id, ComponentName component) { require(id == 1000, "changed job id"); }
            Builder setOverrideDeadline(long deadline) { return this; }
            Builder setRequiredNetworkType(int type) { return this; }
            JobInfo build() { return new JobInfo(); }
        }
    }
    record JobWorkItem(Intent intent) { Intent getIntent() { return intent; } }
    static class JobParameters {
        JobWorkItem pending = new JobWorkItem(new Intent());
        int completed;
        JobWorkItem dequeueWork() { var work = pending; pending = null; return work; }
        void completeWork(JobWorkItem item) { completed++; }
    }
    interface IBinder {}
    abstract static class JobServiceEngine {
        JobServiceEngine(JobIntentService service) {}
        IBinder getBinder() { return null; }
        public abstract boolean onStartJob(JobParameters params);
        public abstract boolean onStopJob(JobParameters params);
    }
    abstract static class AsyncTask<P, A, R> {
        static final Object THREAD_POOL_EXECUTOR = new Object();
        boolean cancelled;
        void cancel(boolean interrupt) { cancelled = true; }
        boolean isCancelled() { return cancelled; }
        void executeOnExecutor(Object executor) {} // Run work and UI completions separately below.
        @SuppressWarnings("unchecked")
        protected abstract R doInBackground(P... params);
        protected abstract void onCancelled(R result);
        protected abstract void onPostExecute(R result);
    }
    enum Outcome { REJECT, THROW, ACCEPT }
    static Outcome outcome;
    static int attempts;
    static boolean accepted() {
        attempts++;
        if (outcome == Outcome.THROW) throw new IllegalStateException("scheduler unavailable");
        return outcome == Outcome.ACCEPT;
    }
    static class JobScheduler {
        static final int RESULT_SUCCESS = 1, RESULT_FAILURE = 0;
        int enqueue(JobInfo info, JobWorkItem item) {
            require(Build.VERSION.SDK_INT >= 26, "wrong scheduler");
            return accepted() ? RESULT_SUCCESS : RESULT_FAILURE;
        }
    }
    static class Context {
        static final String POWER_SERVICE = "power", JOB_SCHEDULER_SERVICE = "job";
        Context getApplicationContext() { return this; }
        Object getSystemService(String name) { return POWER_SERVICE.equals(name) ? new PowerManager() : new JobScheduler(); }
        ComponentName startService(Intent intent) {
            require(Build.VERSION.SDK_INT < 26, "wrong service");
            return accepted() ? new ComponentName(this, KeepAliveJob.class) : null;
        }
    }
    abstract static class JobIntentService {
        static final String TAG = "host";
        static final boolean DEBUG = false;
        static final Object sLock = new Object();
        static final HashMap<ComponentName, WorkEnqueuer> sClassWorkEnqueuer = new HashMap<>();
        CompatJobEngine mJobImpl;
        WorkEnqueuer mCompatWorkEnqueuer;
        List<GenericWorkItem> mCompatQueue;
        CommandProcessor mCurProcessor;
        boolean mDestroyed, mStopped, mInterruptIfStopped;
        ClassLoader getClassLoader() { return null; }
        /* ENQUEUE */
        protected abstract void onHandleWork(Intent intent);
    }
    /* JOB */
    /* COMPLETION */
    static class NotificationCenter {
        static final int notificationsSettingsUpdated = 1, backgroundConnectionPolicyChanged = 2;
    }
    static class Settings {
        Settings adapter = this;
        int notificationsServiceRow = -1, notificationsServiceConnectionRow = 7;
        List<Integer> changed = new ArrayList<>();
        void notifyItemChanged(int index) { changed.add(index); }
        void notifyDataSetChanged() { changed.add(-1); }
        /* SETTINGS */
    }
    static void pushCompletion() {
        var latch = new CountDownLatch(2);
        withMessageCompletion(latch, () -> {}).run();
        require(latch.getCount() == 1, "normal queue completion");
        try {
            withMessageCompletion(latch, () -> { throw new IllegalStateException(); }).run();
            throw new AssertionError("failure swallowed");
        } catch (IllegalStateException expected) {}
        require(latch.getCount() == 0, "failed processing must unblock push listener");
        var screen = new Settings();
        screen.didReceivedNotification(2, -1);
        require(screen.changed.equals(List.of(7)), "Play must not refresh absent service row");
        screen.notificationsServiceRow = 6;
        screen.didReceivedNotification(2, -1);
        require(screen.changed.equals(List.of(7, 7, 6)), "Direct must refresh both controls");
    }
    static void reentry() throws Exception {
        Build.VERSION.SDK_INT = 35;
        JobIntentService.sClassWorkEnqueuer.clear();
        outcome = Outcome.ACCEPT;
        var job = new KeepAliveJob();
        var engine = new JobIntentService.JobServiceEngineImpl(job);
        job.mJobImpl = engine;
        var first = new JobParameters();
        engine.onStartJob(first);
        var old = job.mCurProcessor;
        old.doInBackground();
        require(first.completed == 1, "first work");
        var second = new JobParameters();
        engine.onStartJob(second);
        old.onPostExecute(null);
        require(job.mCurProcessor != null && job.mCurProcessor != old, "start before UI completion was lost");
        job.mCurProcessor.doInBackground();
        job.mCurProcessor.onPostExecute(null);
        require(second.completed == 1 && job.mCurProcessor == null, "idle processor retained");
        KeepAliveJob.startJob();
        var interrupted = new JobParameters();
        engine.onStartJob(interrupted);
        var prior = job.mCurProcessor;
        var work = engine.dequeueWork();
        Thread worker = new Thread(() -> job.onHandleWork(work.getIntent()));
        worker.setDaemon(true);
        worker.start();
        require(Utilities.globalQueue.timers.poll(2, TimeUnit.SECONDS) != null, "missing stop timer");
        require(engine.onStopJob(interrupted), "changed reschedule decision");
        worker.join(2000);
        require(!worker.isAlive() && !KeepAliveJob.startingJob, "stopped job kept waiting");
        var fresh = new JobParameters();
        engine.onStartJob(fresh);
        work.complete();
        require(fresh.completed == 0 && interrupted.completed == 0, "stale completion reached new job");
        require(engine.dequeueWork() == null, "cancelled processor stole work");
        prior.onCancelled(null);
        require(job.mCurProcessor != null && !job.mStopped, "new job stranded after preemption");
        job.mCurProcessor.doInBackground();
        job.mCurProcessor.onPostExecute(null);
        require(fresh.completed == 1 && job.mCurProcessor == null, "preemption recovery");
    }
    static void require(boolean condition, String msg) {
        if (!condition) throw new AssertionError(msg);
    }
    static void handle(boolean timeout) throws Exception {
        int before = attempts;
        var job = new KeepAliveJob();
        Thread worker = new Thread(() -> job.onHandleWork(new Intent()));
        worker.setDaemon(true);
        worker.start();
        var timer = Utilities.globalQueue.timers.poll(2, TimeUnit.SECONDS);
        require(timer != null, "accepted work must start its timeout");
        KeepAliveJob.startJob();
        require(attempts == before, "running work must coalesce");
        if (timeout) {
            timer.run();
        } else {
            Utilities.globalQueue.timers.add(timer);
            KeepAliveJob.finishJob();
        }
        worker.join(2000);
        require(!worker.isAlive() && Utilities.globalQueue.timers.isEmpty(), "running work or stale timer left behind");
    }
    public static void main(String[] args) throws Exception {
        var stuck = new ArrayList<String>();
        for (int sdk : new int[]{26, 35, 23}) {
            Build.VERSION.SDK_INT = sdk;
            JobIntentService.sClassWorkEnqueuer.clear();
            for (Outcome failure : List.of(Outcome.THROW, Outcome.REJECT)) {
                int before = attempts;
                outcome = failure;
                KeepAliveJob.startJob();
                require(attempts == before + 1 && Utilities.globalQueue.timers.isEmpty(), "unexpected retry or timer");
                outcome = Outcome.ACCEPT;
                KeepAliveJob.startJob();
                if (attempts != before + 2) {
                    stuck.add(sdk + "/" + failure);
                    KeepAliveJob.finishJob();
                    continue;
                }
                KeepAliveJob.startJob();
                require(attempts == before + 2, "queued work must coalesce");
                handle(failure == Outcome.REJECT);
            }
        }
        require(stuck.isEmpty(), "next trigger swallowed after " + stuck);
        reentry();
        pushCompletion();
        System.out.println("PASS API 26+ processor reentry, preemption, push completion and policy row refresh");
        System.out.println("PASS keep-alive enqueue failures, exceptions, coalescing, completion and timeout");
    }
}
"""


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jdk", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="wegram-keep-alive-") as folder:
        java = Path(folder) / "KeepAliveHost.java"
        java.write_text(production(), encoding="utf-8")
        subprocess.run([args.jdk / "bin/java", "-Dfile.encoding=UTF-8", java], check=True, timeout=30)
