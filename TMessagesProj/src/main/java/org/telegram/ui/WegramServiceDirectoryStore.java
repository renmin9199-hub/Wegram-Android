/* SPDX-License-Identifier: GPL-2.0-or-later */
/*
 * Wegram project contribution: the client-side service directory cache.
 * See COPYRIGHT.md in the repository root for provenance and rights-holder status.
 */

package org.telegram.ui;

import android.os.SystemClock;
import android.util.AtomicFile;

import androidx.annotation.Nullable;
import androidx.annotation.UiThread;

import org.telegram.messenger.AndroidUtilities;
import org.telegram.messenger.ApplicationLoader;
import org.telegram.messenger.FileLog;

import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileNotFoundException;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.HttpURLConnection;
import java.net.URL;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.concurrent.LinkedBlockingQueue;
import java.util.concurrent.ThreadPoolExecutor;
import java.util.concurrent.TimeUnit;

import javax.net.ssl.HttpsURLConnection;

final class WegramServiceDirectoryStore {
    private static final long BODY_TIMEOUT_MS = 8000;

    interface Callback {
        void onResult(@Nullable WegramServiceDirectory.Snapshot catalog);
    }

    static final class Request {
        private Callback callback;
        private Callback preview;

        private Request(Callback callback) {
            this.callback = callback;
        }

        @UiThread
        void cancel() {
            callback = null;
            preview = null;
            waiters.remove(this);
        }
    }

    private static final ThreadPoolExecutor worker = new ThreadPoolExecutor(
            0, 1, 10, TimeUnit.SECONDS, new LinkedBlockingQueue<>(),
            runnable -> new Thread(runnable, "WegramServiceDirectory"));
    private static final ArrayList<Request> waiters = new ArrayList<>();
    private static boolean loading;

    // The worker is serial. Keep the highest signed revision even when it can no
    // longer be displayed. Publish to UI only after the signed bytes are saved.
    private static boolean cacheRead;
    private static WegramServiceDirectory.Snapshot highest;
    private static volatile WegramServiceDirectory.Snapshot published;

    private WegramServiceDirectoryStore() {
    }

    @UiThread
    static Request load(Callback callback) {
        Request request = new Request(callback);
        waiters.add(request);
        if (!loading) {
            loading = true;
            worker.execute(() -> {
                WegramServiceDirectory.Snapshot result = loadOnWorker();
                AndroidUtilities.runOnUIThread(() -> complete(result));
            });
        }
        return request;
    }

    // Only the catalog view opts into a preliminary result. Opening a bot keeps
    // the one-shot callback and the signed version check at the time of use.
    @UiThread
    static Request loadWithPreview(Callback preview, Callback complete) {
        Request request = load(complete);
        request.preview = preview;
        deliverPreview(request);
        return request;
    }

    private static void deliverPreview(Request request) {
        WegramServiceDirectory.Snapshot cached = published;
        if (request.preview != null && cached != null && cached.isFresh(nowSeconds())) {
            Callback callback = request.preview;
            request.preview = null;
            callback.onResult(cached);
        }
    }

    @UiThread
    static boolean isCurrent(WegramServiceDirectory.Snapshot snapshot, WegramServiceDirectory.Service service) {
        final long now = nowSeconds();
        final WegramServiceDirectory.Snapshot latest = published;
        return snapshot != null && latest != null && service != null && service.enabled
                && snapshot.getService(service.id) == service
                && snapshot.isFresh(now) && latest.isFresh(now)
                && snapshot.version == latest.version && snapshot.hasSameContent(latest);
    }

    @UiThread
    private static void complete(@Nullable WegramServiceDirectory.Snapshot result) {
        final ArrayList<Request> completed = new ArrayList<>(waiters);
        waiters.clear();
        loading = false;
        for (Request request : completed) {
            Callback callback = request.callback;
            request.preview = null;
            request.callback = null;
            if (callback != null) {
                callback.onResult(result != null && result.isFresh(nowSeconds()) ? result : null);
            }
        }
    }

    @Nullable
    private static WegramServiceDirectory.Snapshot loadOnWorker() {
        AtomicFile file = new AtomicFile(new File(
                ApplicationLoader.applicationContext.getNoBackupFilesDir(), "wegram-service-directory.json"));
        if (!cacheRead) {
            readCache(file);
            cacheRead = true;
            if (published != null && published.isFresh(nowSeconds())) {
                AndroidUtilities.runOnUIThread(() -> {
                    for (Request request : new ArrayList<>(waiters)) deliverPreview(request);
                });
            }
        }

        try {
            byte[] document = fetch();
            WegramServiceDirectory.Snapshot next = WegramServiceDirectory.readSigned(document, nowSeconds());
            if (next.isFresh(nowSeconds()) && canAccept(highest, next)
                    && (highest == null || highest != published || highest.issuedAt != next.issuedAt || highest.version != next.version)) {
                if (highest == null || highest.version != next.version) {
                    published = null;
                }
                highest = next;
                try {
                    writeCache(file, document);
                    published = next;
                } catch (IOException e) {
                    published = null;
                    FileLog.e(e);
                }
            }
        } catch (IOException e) {
            FileLog.d("Wegram service directory unavailable");
        }

        WegramServiceDirectory.Snapshot result = published;
        return result != null && result.isFresh(nowSeconds()) ? result : null;
    }

    static boolean canAccept(@Nullable WegramServiceDirectory.Snapshot previous, WegramServiceDirectory.Snapshot next) {
        return previous == null || next.version > previous.version
                || (next.version == previous.version && next.issuedAt >= previous.issuedAt
                && next.hasSameContent(previous));
    }

    private static void readCache(AtomicFile file) {
        try (InputStream input = file.openRead()) {
            // Authenticate the stored watermark independently of the local clock.
            // The clock is used when deciding whether its content can be shown.
            highest = WegramServiceDirectory.readSigned(readBounded(input, Long.MAX_VALUE), Long.MAX_VALUE);
            published = highest;
        } catch (FileNotFoundException ignored) {
            // First visit.
        } catch (IOException e) {
            FileLog.d("Wegram service directory cache invalid");
        }
    }

    private static void writeCache(AtomicFile file, byte[] bytes) throws IOException {
        FileOutputStream output = file.startWrite();
        try {
            output.write(bytes);
        } catch (IOException e) {
            file.failWrite(output);
            throw e;
        }
        file.finishWrite(output);
        // AtomicFile can log an unsuccessful rename without throwing.
        try (InputStream input = file.openRead()) {
            if (!Arrays.equals(bytes, readBounded(input, Long.MAX_VALUE))) {
                throw new IOException("Service directory cache write did not persist");
            }
        }
    }

    private static byte[] fetch() throws IOException {
        HttpsURLConnection connection = (HttpsURLConnection) new URL(WegramServiceDirectory.ENDPOINT).openConnection();
        try {
            connection.setInstanceFollowRedirects(false);
            connection.setUseCaches(false);
            connection.setConnectTimeout(5000);
            connection.setReadTimeout((int) BODY_TIMEOUT_MS);
            connection.setRequestProperty("Accept", "application/json");
            if (connection.getResponseCode() != HttpURLConnection.HTTP_OK) {
                throw new IOException("Service directory response was not successful");
            }
            try (InputStream input = connection.getInputStream()) {
                return readBounded(input, SystemClock.elapsedRealtime() + BODY_TIMEOUT_MS);
            }
        } finally {
            connection.disconnect();
        }
    }

    private static byte[] readBounded(InputStream input, long deadline) throws IOException {
        ByteArrayOutputStream output = new ByteArrayOutputStream();
        byte[] buffer = new byte[4096];
        int count;
        while ((count = input.read(buffer)) != -1) {
            if (SystemClock.elapsedRealtime() >= deadline) {
                throw new IOException("Service directory response timed out");
            }
            if (count > WegramServiceDirectory.MAX_DOCUMENT_BYTES - output.size()) {
                throw new IOException("Service directory exceeds size limit");
            }
            output.write(buffer, 0, count);
        }
        return output.toByteArray();
    }

    private static long nowSeconds() {
        return System.currentTimeMillis() / 1000L;
    }
}
