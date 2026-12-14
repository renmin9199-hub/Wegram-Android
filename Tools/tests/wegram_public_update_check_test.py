"""Exercise production update check scheduling and lifecycle without contacting the server."""

import argparse
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory
from xml.etree import ElementTree


HARNESS = r"""
import java.io.File;
import java.net.URL;
import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.concurrent.TimeUnit;
import java.util.function.Consumer;

class UpdateCheckFixture {
    static final ArrayDeque<Runnable> work = new ArrayDeque<>();
    static final ArrayDeque<Runnable> ui = new ArrayDeque<>();
    static final Context app = new Context();

    static class Build {
        static class VERSION { static int SDK_INT = 35; }
    }
    static class Context {
        final JobScheduler scheduler = new JobScheduler();
        final SharedPreferences prefs = new SharedPreferences();
        boolean publicBeta = true;
        long installedVersion = 10;
        Context getApplicationContext() { return app; }
        <T> T getSystemService(Class<T> type) { return type.cast(scheduler); }
        SharedPreferences getSharedPreferences(String name, int mode) { return prefs; }
        static final int MODE_PRIVATE = 0;
    }
    static class SharedPreferences {
        final HashMap<String, Long> data = new HashMap<>();
        long getLong(String key, long fallback) { return data.getOrDefault(key, fallback); }
        SharedPreferences edit() { return this; }
        SharedPreferences putLong(String key, long value) { data.put(key, value); return this; }
        void apply() {}
    }
    record ComponentName(Context context, Class<?> type) {}
    static class JobInfo {
        static final int NETWORK_TYPE_ANY = 1;
        int id, network;
        long period;
        boolean persisted, battery;
        int getId() { return id; }
        static class Builder {
            final JobInfo job = new JobInfo();
            Builder(int id, ComponentName component) { job.id = id; }
            Builder setRequiredNetworkType(int network) { job.network = network; return this; }
            Builder setPeriodic(long period) { job.period = period; return this; }
            Builder setPersisted(boolean persisted) { job.persisted = persisted; return this; }
            Builder setRequiresBatteryNotLow(boolean battery) { job.battery = battery; return this; }
            JobInfo build() { return job; }
        }
    }
    static class JobScheduler {
        final List<JobInfo> jobs = new ArrayList<>();
        List<JobInfo> getAllPendingJobs() { return jobs; }
        int schedule(JobInfo job) { jobs.add(job); return 1; }
    }
    static abstract class JobService extends Context {
        int finished;
        void jobFinished(JobParameters params, boolean retry) {
            check(!retry, "periodic checks do not schedule immediate retries");
            finished++;
        }
        public abstract boolean onStartJob(JobParameters params);
        public abstract boolean onStopJob(JobParameters params);
    }
    static class Network {}
    record JobParameters(Network getNetwork) {}
    static class Thread {
        final Runnable task;
        Thread(Runnable task, String name) { this.task = task; }
        void start() { work.add(task); }
    }
    static class AndroidUtilities {
        static void runOnUIThread(Runnable task) { ui.add(task); }
    }
    static class WegramTestUpdatePackage {
        static boolean abi = true;
        static int calls;
        static Problem failure;
        static Network lastNetwork;
        static boolean throwIoRuntime;
        static Operation lastOperation;
        enum Problem { NO_UPDATE, IO, CANCELLED, SIGNATURE }
        static class Failure extends Exception {
            final Problem problem;
            Failure(Problem problem) { this.problem = problem; }
        }
        static class Operation {
            final Network network;
            boolean cancelled;
            Operation(boolean apk, Network network) { check(!apk, "lookup only downloads metadata"); this.network = network; }
            void cancel() { cancelled = true; }
        }
        /* RELEASE_TYPES */

        static Release release(long versionCode, String sha256) {
            return new Release(versionCode, "13.4.6", null, sha256, 123L, "signer");
        }
        static class UpdatePage {
            boolean isFinished, publicChecking = true, paused;
            Verified prepared;
            WegramPublicUpdateCheck.Result publicResult;
            boolean isPaused() { return paused; }
            int refreshes;
            void refresh() { refreshes++; }
            /* CHECK_RESULT */
        }
        static void recheck(Release latest, Problem problem, boolean retain, boolean paused) throws Exception {
            UpdatePage page = new UpdatePage();
            page.paused = paused;
            File file = File.createTempFile("verified-update-", ".apk", new File("."));
            Release original = release(11, "original");
            Verified prepared = new Verified(file, original.versionCode, original.versionName, original);
            page.prepared = prepared;
            WegramPublicUpdateCheck.Result result = new WegramPublicUpdateCheck.Result(latest, problem);
            page.onPublicCheckResult(result);
            check(!page.publicChecking && page.publicResult == result && page.refreshes == (paused ? 0 : 1),
                    "apply the result even when paused and refresh only when visible");
            check(page.prepared == (retain ? prepared : null) && file.exists() == retain,
                    "unexpected staged APK after " + (latest == null ? problem : latest.versionCode + "/" + latest.sha256));
        }
        static void checkPreparedRelease() throws Exception {
            recheck(release(11, "original"), null, true, false);
            recheck(release(12, "new"), null, false, false);
            recheck(release(11, "replacement"), null, false, true);
            recheck(null, Problem.NO_UPDATE, false, false);
            recheck(null, Problem.IO, true, true);
            recheck(null, Problem.SIGNATURE, true, false);
            recheck(null, Problem.CANCELLED, true, false);
        }
        static boolean isPublicBetaAvailable(Context context) { return context != null && context.publicBeta; }
        static boolean supportsPublicBetaAbi() { return abi; }
        static long installedVersion(Context context) throws Failure { return context.installedVersion; }

        static Release checkPublicBeta(Context context, Operation operation) throws Failure {
            check(context == app, "use application context on worker");
            calls++;
            lastNetwork = operation.network;
            lastOperation = operation;
            if (operation.cancelled) throw new Failure(Problem.CANCELLED);
            if (failure != null) throw new Failure(failure);
            if (throwIoRuntime) throw new IllegalStateException("test network error");
            return release(11, "original");
        }
    }

    /* PRODUCTION */

    static void check(boolean condition, String reason) {
        if (!condition) throw new AssertionError(reason);
    }
    static void deliver() {
        work.remove().run();
        ui.remove().run();
    }
    public static void main(String[] args) throws Exception {
        app.publicBeta = false;
        WegramPublicUpdateCheck.schedule(app);
        app.publicBeta = true;
        WegramTestUpdatePackage.abi = false;
        WegramPublicUpdateCheck.schedule(app);
        check(app.scheduler.jobs.isEmpty(), "Play and unsupported ABI do not schedule");
        WegramTestUpdatePackage.abi = true;
        WegramPublicUpdateCheck.schedule(app);
        WegramPublicUpdateCheck.schedule(app);
        check(app.scheduler.jobs.size() == 1, "merge repeated scheduling");
        JobInfo daily = app.scheduler.jobs.get(0);
        check(daily.period == TimeUnit.DAYS.toMillis(1) && daily.network == JobInfo.NETWORK_TYPE_ANY
                && daily.battery && daily.persisted, "network bound persistent daily job");

        WegramPublicUpdateCheck service = new WegramPublicUpdateCheck();
        check(!service.onStartJob(new JobParameters(null)), "skip job without assigned network on Android 9+");
        Network network = new Network();
        JobParameters params = new JobParameters(network);
        check(service.onStartJob(params), "start on assigned network");
        List<WegramPublicUpdateCheck.Result> results = new ArrayList<>();
        Consumer<WegramPublicUpdateCheck.Result> listener = results::add;
        WegramPublicUpdateCheck.request(app, listener);
        WegramPublicUpdateCheck.request(app, listener);
        check(work.size() == 1, "manual request joins the periodic request");
        deliver();
        check(service.finished == 1 && WegramTestUpdatePackage.calls == 1 && WegramTestUpdatePackage.lastNetwork == network,
                "finish a single network request");
        check(results.size() == 1 && results.get(0).release() != null && WegramPublicUpdateCheck.hasAvailableUpdate(app),
                "store and report a checked release");
        app.installedVersion = 11;
        check(!WegramPublicUpdateCheck.hasAvailableUpdate(app), "the marker clears from UI after upgrading");
        app.installedVersion = 10;

        WegramTestUpdatePackage.throwIoRuntime = true;
        WegramPublicUpdateCheck.request(app, listener);
        deliver();
        check(results.get(1).problem() == WegramTestUpdatePackage.Problem.IO
                && WegramPublicUpdateCheck.hasAvailableUpdate(app), "network failure must not erase a checked release");
        WegramTestUpdatePackage.throwIoRuntime = false;

        service.onStartJob(params);
        work.remove().run();
        check(!service.onStopJob(params) && WegramTestUpdatePackage.lastOperation.cancelled, "cancel work when the OS stops the job");
        ui.remove().run();
        check(service.finished == 1, "late job result is ignored");

        WegramTestUpdatePackage.failure = WegramTestUpdatePackage.Problem.NO_UPDATE;
        WegramPublicUpdateCheck.request(app, listener);
        deliver();
        check(results.get(2).problem() == WegramTestUpdatePackage.Problem.NO_UPDATE
                && !WegramPublicUpdateCheck.hasAvailableUpdate(app), "verified latest version clears the marker");
        WegramTestUpdatePackage.checkPreparedRelease();
        System.out.println("PASS public update schedule, network binding, deduplication, stop, result caching and staged APK rechecks");
    }
}
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--javac", default="javac")
    parser.add_argument("--java", default="java")
    args = parser.parse_args()
    main_dir = Path(__file__).resolve().parents[2] / "TMessagesProj/src/main"
    source_dir = main_dir / "java/org/telegram"
    source = (source_dir / "messenger/WegramPublicUpdateCheck.java").read_text(encoding="utf-8")
    source = re.sub(r"(?m)^(?:package|import) .*;\n", "", source)
    source = source.replace("public final class WegramPublicUpdateCheck", "static final class WegramPublicUpdateCheck")
    for symbol in ("Failure", "Operation", "Problem", "Release"):
        source = re.sub(r"\b" + symbol + r"\b", "WegramTestUpdatePackage." + symbol, source)
    activity = (source_dir / "ui/WegramTestingUpdatesActivity.java").read_text(encoding="utf-8")
    package = (source_dir / "messenger/WegramTestUpdatePackage.java").read_text(encoding="utf-8")
    release_types = package[package.index("public static final class Release {"):
                            package.index("public static final class Operation {")]
    callback = activity[activity.index("private void onPublicCheckResult("):activity.index("private void check(Job<Release>")]
    for label in ("Cancel", "OK", "Save"):
        assert not re.search(r"\btext\(R\.string\." + label + r"\)", activity), label
        assert "LocaleController.getString(R.string." + label + ")" in activity, label

    manifest = ElementTree.parse(main_dir / "AndroidManifest.xml")
    android = "{http://schemas.android.com/apk/res/android}"
    for service in manifest.findall("application/service"):
        if service.get(android + "name") == ".WegramPublicUpdateCheck":
            assert service.get(android + "exported") == "false"
            assert service.get(android + "permission") == "android.permission.BIND_JOB_SERVICE"
            break
    else:
        raise AssertionError("The system update job must be registered")

    with TemporaryDirectory(prefix="wg-public-update-") as scratch:
        fixture = Path(scratch) / "UpdateCheckFixture.java"
        fixture.write_text(HARNESS.replace("/* PRODUCTION */", source).replace("/* RELEASE_TYPES */", release_types)
                           .replace("/* CHECK_RESULT */", callback), encoding="utf-8")
        subprocess.run([args.javac, "-encoding", "UTF-8", "-d", scratch, str(fixture)], check=True, timeout=35)
        subprocess.run([args.java, "-cp", scratch, "UpdateCheckFixture"], cwd=scratch, check=True, timeout=35)


if __name__ == "__main__":
    main()
