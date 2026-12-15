package org.telegram.messenger;

import android.app.job.JobInfo;
import android.app.job.JobParameters;
import android.app.job.JobScheduler;
import android.app.job.JobService;
import android.content.ComponentName;
import android.content.Context;
import android.content.SharedPreferences;
import android.net.Network;
import android.os.Build;

import org.telegram.messenger.WegramTestUpdatePackage.Failure;
import org.telegram.messenger.WegramTestUpdatePackage.Operation;
import org.telegram.messenger.WegramTestUpdatePackage.Problem;
import org.telegram.messenger.WegramTestUpdatePackage.Release;

import java.util.ArrayList;
import java.util.concurrent.TimeUnit;
import java.util.function.Consumer;

/** Checks signed website releases. Only the periodic job runs when there is no UI. */
public final class WegramPublicUpdateCheck extends JobService {
    private static final int JOB_ID = 0x57475550;
    private static final String PREFS = "wegram_public_update";
    private static final String AVAILABLE_VERSION = "available_version";
    private static final long INTERVAL_MS = TimeUnit.DAYS.toMillis(1);

    public record Result(Release release, Problem problem) {}

    private static final class Request {
        final Operation operation;
        final Network network;
        final ArrayList<Consumer<Result>> listeners = new ArrayList<>();

        Request(Network network) {
            this.network = network;
            operation = new Operation(false, network);
        }
    }

    // Owned by the main thread, including onStartJob/onStopJob.
    private static Request current;
    private Consumer<Result> jobListener;

    @SuppressWarnings("deprecation")
    static void schedule(Context context) {
        boolean enabled = WegramTestUpdatePackage.isPublicBetaAvailable(context)
                && WegramTestUpdatePackage.supportsPublicBetaAbi();
        try {
            JobScheduler scheduler = context.getSystemService(JobScheduler.class);
            if (scheduler == null) {
                return;
            }
            ComponentName service = new ComponentName(context, WegramPublicUpdateCheck.class);
            for (JobInfo pending : scheduler.getAllPendingJobs()) {
                if (pending.getId() == JOB_ID) {
                    if (!service.equals(pending.getService())) return;
                    if (!enabled) {
                        scheduler.cancel(JOB_ID);
                        return;
                    }
                    if (pending.isPeriodic() && pending.getIntervalMillis() == INTERVAL_MS && pending.isPersisted()
                            && pending.getNetworkType() == JobInfo.NETWORK_TYPE_ANY
                            && (Build.VERSION.SDK_INT < 26 || pending.isRequireBatteryNotLow())) return;
                    break; // Replace a stale schedule with the same ID.
                }
            }
            if (!enabled) return;
            JobInfo.Builder job = new JobInfo.Builder(JOB_ID, service)
                    .setRequiredNetworkType(JobInfo.NETWORK_TYPE_ANY)
                    .setPeriodic(INTERVAL_MS)
                    .setPersisted(true);
            if (Build.VERSION.SDK_INT >= 26) {
                job.setRequiresBatteryNotLow(true);
            }
            scheduler.schedule(job.build());
        } catch (RuntimeException ignored) {
            // Manual checks are independent of whether this device permits periodic work.
        }
    }

    @Override
    public boolean onStartJob(JobParameters params) {
        if (current != null || !WegramTestUpdatePackage.isPublicBetaAvailable(this)
                || !WegramTestUpdatePackage.supportsPublicBetaAbi()) {
            return false;
        }
        final Network network = Build.VERSION.SDK_INT >= 28 ? params.getNetwork() : null;
        if (Build.VERSION.SDK_INT >= 28 && network == null) {
            return false;
        }
        jobListener = result -> {
            if (jobListener != null) {
                jobListener = null;
                jobFinished(params, false);
            }
        };
        request(getApplicationContext(), network, jobListener);
        return true;
    }

    @Override
    public boolean onStopJob(JobParameters params) {
        Consumer<Result> stopped = jobListener;
        jobListener = null;
        if (current != null && current.listeners.remove(stopped)) {
            // A joined UI check must not keep using the stopped job's network.
            restartOn(null);
        }
        return false;
    }

    @Override
    public void onNetworkChanged(JobParameters params) {
        if (jobListener == null || current == null || !current.listeners.contains(jobListener)) return;
        Network network = params.getNetwork();
        if (network == null) {
            onStopJob(params);
            jobFinished(params, false);
        } else if (!network.equals(current.network)) {
            restartOn(network);
        }
    }

    private void restartOn(Network network) {
        Request previous = current;
        current = null;
        previous.operation.cancel();
        for (Consumer<Result> listener : previous.listeners) {
            request(getApplicationContext(), network, listener);
        }
    }

    public static void request(Context context, Consumer<Result> listener) {
        request(context.getApplicationContext(), null, listener);
    }

    private static void request(Context app, Network network, Consumer<Result> listener) {
        if (current != null) {
            if (!current.listeners.contains(listener)) {
                current.listeners.add(listener);
            }
            return;
        }
        Request request = new Request(network);
        request.listeners.add(listener);
        current = request;
        new Thread(() -> {
            Result result;
            try {
                result = new Result(WegramTestUpdatePackage.checkPublicBeta(app, request.operation), null);
            } catch (Failure failure) {
                result = new Result(null, failure.problem);
            } catch (RuntimeException ignored) {
                result = new Result(null, Problem.IO);
            }
            final Result outcome = result;
            AndroidUtilities.runOnUIThread(() -> complete(app, request, outcome));
        }, "WegramUpdateCheck").start();
    }

    public static void removeListener(Consumer<Result> listener) {
        if (current != null && current.listeners.remove(listener) && current.listeners.isEmpty()) {
            Request abandoned = current;
            current = null;
            abandoned.operation.cancel();
        }
    }

    private static void complete(Context app, Request request, Result result) {
        if (request != current) {
            return;
        }
        current = null;
        if (result.release() != null || result.problem() == Problem.NO_UPDATE) {
            prefs(app).edit().putLong(AVAILABLE_VERSION, result.release() != null ? result.release().versionCode : 0).apply();
        }
        for (Consumer<Result> listener : request.listeners) {
            listener.accept(result);
        }
    }

    public static boolean hasAvailableUpdate(Context context) {
        if (!WegramTestUpdatePackage.isPublicBetaAvailable(context)) {
            return false;
        }
        long latestVersion = prefs(context).getLong(AVAILABLE_VERSION, 0);
        if (latestVersion == 0) {
            return false;
        }
        try {
            return latestVersion > WegramTestUpdatePackage.installedVersion(context);
        } catch (Failure ignored) {
            return false;
        }
    }

    private static SharedPreferences prefs(Context context) {
        return context.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }
}
