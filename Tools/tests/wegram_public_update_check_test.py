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
import java.util.concurrent.atomic.AtomicReference;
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
        ComponentName service;
        int getId() { return id; }
        ComponentName getService() { return service; }
        boolean isPersisted() { return persisted; }
        boolean isPeriodic() { return period > 0; }
        long getIntervalMillis() { return period; }
        int getNetworkType() { return network; }
        boolean isRequireBatteryNotLow() { return battery; }
        static class Builder {
            final JobInfo job = new JobInfo();
            Builder(int id, ComponentName component) { job.id = id; job.service = component; }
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
        void cancel(int id) { jobs.removeIf(job -> job.id == id); }
        int schedule(JobInfo job) { cancel(job.id); jobs.add(job); return 1; }
    }
    static abstract class JobService extends Context {
        int finished;
        void jobFinished(JobParameters params, boolean retry) {
            check(!retry, "periodic checks do not schedule immediate retries");
            finished++;
        }
        public abstract boolean onStartJob(JobParameters params);
        public abstract boolean onStopJob(JobParameters params);
        public void onNetworkChanged(JobParameters params) {}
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
    static class InstallFixture {
        static final int INSTALL_APK_REQUEST = 19747;
        static class Uri {}
        static class ClipData { static ClipData newRawUri(String label, Uri uri) { return new ClipData(); } }
        static class Intent {
            static final String ACTION_VIEW = "view";
            static final int FLAG_GRANT_READ_URI_PERMISSION = 1;
            ComponentName component;
            Intent(String action) {}
            Intent setDataAndType(Uri uri, String type) { return this; }
            void setClipData(ClipData data) {}
            void addFlags(int flags) { check(flags == 1, "read access only"); }
            void putExtra(String key, boolean value) {}
            static final String EXTRA_RETURN_RESULT = "result";
            void setComponent(ComponentName value) { component = value; }
        }
        record ComponentName(String pkg, String activity) {}
        static class ApplicationInfo {
            static final int FLAG_SYSTEM = 1, FLAG_UPDATED_SYSTEM_APP = 2;
            int flags = FLAG_SYSTEM;
            boolean enabled = true;
        }
        static class ActivityInfo {
            final ApplicationInfo applicationInfo = new ApplicationInfo();
            String permission, name, packageName;
            boolean enabled = true, exported = true;
        }
        static class ResolveInfo {
            ActivityInfo activityInfo = new ActivityInfo();
            ResolveInfo(String name) { activityInfo.name = activityInfo.packageName = name; }
        }
        static class PackageManager {
            static final int MATCH_DEFAULT_ONLY = 1, PERMISSION_GRANTED = 0;
            final List<ResolveInfo> matches = new ArrayList<>();
            List<ResolveInfo> queryIntentActivities(Intent intent, int flags) { return matches; }
            int checkPermission(String permission, String pkg) { return pkg.equals("installer") ? 0 : -1; }
        }
        static class Activity {
            final PackageManager pm = new PackageManager();
            final ArrayList<String> tried = new ArrayList<>();
            PackageManager getPackageManager() { return pm; }
            int checkSelfPermission(String permission) { return -1; }
            void startActivityForResult(Intent intent, int code) {
                tried.add(intent.component.pkg());
                if ("missing".equals(intent.component.pkg())) throw new SecurityException();
            }
        }
        /* TRY_INSTALLER */
        static void verify() {
            Activity a = new Activity();
            ResolveInfo hidden = new ResolveInfo("hidden"), gated = new ResolveInfo("gated"), foreign = new ResolveInfo("foreign");
            hidden.activityInfo.exported = false;
            gated.activityInfo.permission = "private";
            foreign.activityInfo.applicationInfo.flags = 0;
            a.pm.matches.addAll(List.of(hidden, gated, foreign, new ResolveInfo("missing"), new ResolveInfo("installer")));
            check(tryInstaller(a, new Uri(), "install") && a.tried.equals(List.of("missing", "installer")),
                    "skip ineligible handlers and try another system installer after a failure");
            a.tried.clear();
            check(tryInstaller(a, new Uri(), "view") && a.tried.equals(List.of("installer")),
                    "generic VIEW never opens an archive browser");
        }
    }
    static class CancellationFixture {
        static class CancellationSignal {
            int count;
            void cancel() { count++; }
        }
        static final class Utilities {
            static final Utilities externalNetworkQueue = new Utilities();
            void postRunnable(Runnable task) { work.add(task); }
        }
        static final class HttpsURLConnection {
            int count;
            void disconnect() { count++; }
        }
        static final class Operation {
            final AtomicReference<HttpsURLConnection> connection = new AtomicReference<>();
            final CancellationSignal fileCancellation = new CancellationSignal();
            boolean cancelled;
            /* CANCEL */
        }
        /* DISCONNECT */
        static void verify() {
            Operation op = new Operation();
            HttpsURLConnection connection = new HttpsURLConnection();
            op.connection.set(connection);
            op.cancel();
            op.cancel();
            check(op.cancelled && op.fileCancellation.count == 0 && connection.count == 0 && work.size() == 1,
                    "immediate marker without blocking main-thread disconnect");
            disconnect(connection, op);
            work.remove().run();
            check(connection.count == 1 && op.fileCancellation.count == 1, "disconnect exactly once across races");
        }
    }
    static class WegramTestUpdatePackage {
        static final String APK_MIME = "application/vnd.android.package-archive";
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
            boolean pickerOpen;
            Verified prepared, installing;
            WegramPublicUpdateCheck.Result publicResult;
            boolean isPaused() { return paused; }
            int refreshes;
            void refresh() { refreshes++; }
            boolean isForeground() { return !paused && !isFinished; }
            Runnable pendingResult;
            Operation operation;
            Progress progress;
            static class Progress { void dismiss() {} }
            /* FINISH_OPERATION */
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
            UpdatePage page = new UpdatePage();
            page.operation = new Operation(false, null);
            page.paused = true;
            page.finishOperation(page.operation, null, page::refresh);
            page.deliverPendingResult();
            check(page.refreshes == 0 && page.pendingResult != null, "results never launch UI while paused");
            page.paused = false;
            page.deliverPendingResult();
            page.deliverPendingResult();
            check(page.refreshes == 1 && page.operation == null, "deliver once on return");
            page.operation = new Operation(false, null);
            page.paused = true;
            File abandoned = File.createTempFile("verified-update-", ".apk", new File("."));
            page.finishOperation(page.operation, new Verified(abandoned, 11, "13.4.6", release(11, "original")), page::refresh);
            page.cancelOperation();
            check(!abandoned.exists() && page.refreshes == 1, "closing during pause releases only unused staging");
            recheck(release(11, "original"), null, true, false);
            recheck(release(12, "new"), null, false, false);
            recheck(release(11, "replacement"), null, false, true);
            recheck(null, Problem.NO_UPDATE, false, false);
            recheck(null, Problem.IO, true, true);
            recheck(null, Problem.SIGNATURE, true, false);
            recheck(null, Problem.CANCELLED, true, false);
            File shared = File.createTempFile("verified-update-", ".apk", new File("."));
            Verified handedOff = new Verified(shared, 11, "13.4.6", release(11, "original"));
            handedOff.markHandedToInstaller();
            handedOff.discardUnused();
            check(shared.isFile(), "installer can still read after an ambiguous result or page close");
            page.installing = handedOff;
            page.recoverExternalResult();
            check(page.installing == handedOff && page.prepared == null, "no recovery while away");
            page.paused = false;
            page.recoverExternalResult();
            check(page.installing == null && page.prepared == handedOff && shared.isFile(),
                    "installer result delivered to a different fragment permits manual retry");
            page.pickerOpen = true;
            page.recoverExternalResult();
            check(!page.pickerOpen && page.prepared == handedOff, "missed picker result unblocks actions");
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
        InstallFixture.verify();
        CancellationFixture.verify();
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
        daily.network = 0;
        WegramPublicUpdateCheck.schedule(app);
        check(app.scheduler.jobs.size() == 1 && app.scheduler.jobs.get(0).network == JobInfo.NETWORK_TYPE_ANY,
                "replace stale periodic work");
        app.publicBeta = false;
        WegramPublicUpdateCheck.schedule(app);
        check(app.scheduler.jobs.isEmpty(), "remove obsolete update work only on the updater's service");
        app.publicBeta = true;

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
        WegramTestUpdatePackage.failure = null;
        WegramPublicUpdateCheck.request(app, listener);
        check(!service.onStartJob(params), "a manual lookup already in progress stays manual");
        deliver();
        int count = results.size();
        check(service.onStartJob(params), "network-bound request before stop");
        WegramPublicUpdateCheck.request(app, listener);
        work.remove().run();
        service.onStopJob(params);
        check(WegramTestUpdatePackage.lastOperation.cancelled, "stop cancels bound operation even with a joined UI");
        ui.remove().run();
        check(results.size() == count, "ignore stale result from stopped job");
        deliver();
        check(results.size() == count + 1 && WegramTestUpdatePackage.lastNetwork == null && service.finished == 1,
                "manual listener continued on default route");
        check(service.onStartJob(params), "bound job before route change");
        Network next = new Network();
        service.onNetworkChanged(new JobParameters(next));
        deliver();
        check(service.finished == 1, "old network response ignored");
        deliver();
        check(service.finished == 2 && WegramTestUpdatePackage.lastNetwork == next, "follow new assigned network");
        System.out.println("PASS update job rebinding, stale results, async cancellation, pause/resume, staged APK lifetime and installer filtering");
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
    finish = activity[activity.index("private boolean recoverExternalResult("):activity.index("private void message(int text)")]
    assert 'recoverExternalResult();' in activity.split("public void onResume()", 1)[1].split("@Override", 1)[0]
    installer = activity[activity.index("private static boolean tryInstaller("):activity.index("private interface Job")]
    installer = installer.replace("android.content.pm.ActivityInfo", "ActivityInfo").replace(
        "android.Manifest.permission.INSTALL_PACKAGES", '"android.permission.INSTALL_PACKAGES"')
    cancel = package[package.index("public synchronized void cancel("):package.index("private void check() throws Failure")]
    disconnect = package[package.index("private static void disconnect("):package.index("private static Verified stage(")]
    for label in ("Cancel", "OK", "Save"):
        assert not re.search(r"\btext\(R\.string\." + label + r"\)", activity), label
        assert "LocaleController.getString(R.string." + label + ")" in activity, label

    manifest = ElementTree.parse(main_dir / "AndroidManifest.xml")
    android = "{http://schemas.android.com/apk/res/android}"
    website = main_dir.parents[2] / "TMessagesProj_App/src/websiteRelease/AndroidManifest.xml"
    queries = ElementTree.parse(website).findall("queries/intent")
    assert {"android.intent.action.VIEW", "android.intent.action.INSTALL_PACKAGE"} <= {
        item.find("action").get(android + "name") for item in queries
        if item.find("data") is not None and item.find("data").get(android + "scheme") == "content"
        and item.find("data").get(android + "mimeType") == "application/vnd.android.package-archive"
    }
    assert 'WegramTestUpdatePackage.discardInstallerFile(context, installing.file)' not in activity
    assert 'progress.setCanceledOnTouchOutside(false)' in activity
    assert 'getUsableSpace() < release.size' in package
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
                           .replace("/* CHECK_RESULT */", callback).replace("/* FINISH_OPERATION */", finish)
                           .replace("/* TRY_INSTALLER */", installer).replace("/* CANCEL */", cancel)
                           .replace("/* DISCONNECT */", disconnect), encoding="utf-8")
        subprocess.run([args.javac, "-encoding", "UTF-8", "-d", scratch, str(fixture)], check=True, timeout=35)
        subprocess.run([args.java, "-cp", scratch, "UpdateCheckFixture"], cwd=scratch, check=True, timeout=35)


if __name__ == "__main__":
    main()
