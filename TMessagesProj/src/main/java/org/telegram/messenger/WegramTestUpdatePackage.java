package org.telegram.messenger;

import android.content.Context;
import android.content.Intent;
import android.content.pm.ApplicationInfo;
import android.content.pm.PackageInfo;
import android.content.pm.PackageManager;
import android.content.pm.Signature;
import android.content.res.AssetFileDescriptor;
import android.net.Uri;
import android.os.Build;
import android.os.CancellationSignal;
import android.os.SystemClock;

import androidx.core.content.FileProvider;

import org.json.JSONException;
import org.json.JSONObject;

import java.io.BufferedOutputStream;
import java.io.ByteArrayOutputStream;
import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.net.URI;
import java.net.URL;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.Arrays;
import java.util.HashSet;
import java.util.Locale;
import java.util.concurrent.TimeUnit;

import javax.net.ssl.HttpsURLConnection;

public final class WegramTestUpdatePackage {
    public static final String APK_MIME = "application/vnd.android.package-archive";
    private static final int MAX_FEED_BYTES = 32 * 1024;
    private static final long MAX_APK_BYTES = 256L * 1024 * 1024;
    private static final long STALE_FILE_AGE = TimeUnit.DAYS.toMillis(1);
    private static final int NETWORK_TIMEOUT = 15_000;
    private static final long FEED_TIMEOUT = TimeUnit.SECONDS.toMillis(45);
    private static final long APK_TIMEOUT = TimeUnit.MINUTES.toMillis(5);

    private WegramTestUpdatePackage() {
    }

    public enum Problem {
        FEED, IO, TOO_LARGE, CHECKSUM, PACKAGE, SIGNATURE, VERSION, NO_UPDATE, CANCELLED
    }

    public static final class Failure extends Exception {
        public final Problem problem;

        private Failure(Problem problem) {
            this.problem = problem;
        }
    }

    public static final class Release {
        public final long versionCode;
        private final URL apk;
        private final String sha256;
        private final long size;

        private Release(long versionCode, URL apk, String sha256, long size) {
            this.versionCode = versionCode;
            this.apk = apk;
            this.sha256 = sha256;
            this.size = size;
        }
    }

    public static final class Verified {
        public final File file;
        public final long versionCode;
        public final String versionName;

        private Verified(File file, long versionCode, String versionName) {
            this.file = file;
            this.versionCode = versionCode;
            this.versionName = versionName;
        }
    }

    public static final class Operation {
        private final CancellationSignal fileCancellation = new CancellationSignal();
        private final long deadline;
        private volatile boolean cancelled;
        private volatile HttpsURLConnection connection;

        public Operation(boolean apk) {
            deadline = SystemClock.elapsedRealtime() + (apk ? APK_TIMEOUT : FEED_TIMEOUT);
        }

        public void cancel() {
            cancelled = true;
            fileCancellation.cancel();
            HttpsURLConnection active = connection;
            if (active != null) {
                active.disconnect();
            }
        }

        private void check() throws Failure {
            if (cancelled) {
                throw new Failure(Problem.CANCELLED);
            }
            if (SystemClock.elapsedRealtime() > deadline) {
                throw new Failure(Problem.IO);
            }
        }
    }

    public static String normalizeFeedUrl(String value) throws Failure {
        return httpsUrl(value).toExternalForm();
    }

    private static URL httpsUrl(String value) throws Failure {
        if (value == null) {
            throw new Failure(Problem.FEED);
        }
        try {
            URI parsed = new URI(value.trim());
            if (!"https".equalsIgnoreCase(parsed.getScheme()) || parsed.getHost() == null
                    || parsed.getUserInfo() != null || parsed.getFragment() != null
                    || parsed.getPort() == 0 || parsed.getPort() > 65535) {
                throw new Failure(Problem.FEED);
            }
            return parsed.toURL();
        } catch (java.net.URISyntaxException | IOException e) {
            throw new Failure(Problem.FEED);
        }
    }

    public static Release check(Context context, String feed, Operation operation) throws Failure {
        HttpsURLConnection connection = null;
        try {
            connection = open(httpsUrl(feed), "application/json", true, operation);
            if (contentLength(connection) > MAX_FEED_BYTES) {
                throw new Failure(Problem.FEED);
            }
            ByteArrayOutputStream json = new ByteArrayOutputStream();
            try (InputStream stream = connection.getInputStream()) {
                byte[] chunk = new byte[4096];
                int count;
                while ((count = stream.read(chunk)) != -1) {
                    operation.check();
                    if (json.size() + count > MAX_FEED_BYTES) {
                        throw new Failure(Problem.FEED);
                    }
                    json.write(chunk, 0, count);
                }
            }
            operation.check();
            return readRelease(context, new String(json.toByteArray(), StandardCharsets.UTF_8));
        } catch (IOException | RuntimeException e) {
            operation.check();
            throw new Failure(Problem.IO);
        } finally {
            disconnect(connection, operation);
        }
    }

    private static Release readRelease(Context context, String json) throws Failure {
        try {
            JSONObject data = new JSONObject(json);
            if (!context.getPackageName().equals(data.getString("packageName"))) {
                throw new Failure(Problem.PACKAGE);
            }
            long version = integer(data, "versionCode");
            long size = integer(data, "sizeBytes");
            String digest = data.getString("sha256");
            if (version <= 0 || size <= 0 || !digest.matches("(?i)[0-9a-f]{64}")) {
                throw new Failure(Problem.FEED);
            }
            if (size > MAX_APK_BYTES) {
                throw new Failure(Problem.TOO_LARGE);
            }
            if (version <= installedVersion(context)) {
                throw new Failure(Problem.NO_UPDATE);
            }
            return new Release(version, httpsUrl(data.getString("apkUrl")), digest.toLowerCase(Locale.ROOT), size);
        } catch (JSONException e) {
            throw new Failure(Problem.FEED);
        }
    }

    private static long integer(JSONObject data, String key) throws JSONException {
        Object value = data.get(key);
        if (!(value instanceof Integer) && !(value instanceof Long)) {
            throw new JSONException("Expected an integer");
        }
        return ((Number) value).longValue();
    }

    public static Verified download(Context context, Release release, Operation operation) throws Failure {
        HttpsURLConnection connection = null;
        try {
            // A feed may announce a CDN-hosted APK. The stream must match its size and SHA-256.
            connection = open(release.apk, APK_MIME, false, operation);
            long length = contentLength(connection);
            if (length > MAX_APK_BYTES) {
                throw new Failure(Problem.TOO_LARGE);
            }
            if (length >= 0 && length != release.size) {
                throw new Failure(Problem.CHECKSUM);
            }
            try (InputStream payload = connection.getInputStream()) {
                return stage(context, payload, release, operation);
            }
        } catch (IOException | RuntimeException e) {
            operation.check();
            throw new Failure(Problem.IO);
        } finally {
            disconnect(connection, operation);
        }
    }

    public static Verified importFile(Context context, Uri uri, Operation operation) throws Failure {
        if (uri == null || !"content".equalsIgnoreCase(uri.getScheme())) {
            throw new Failure(Problem.PACKAGE);
        }
        try (AssetFileDescriptor file = context.getContentResolver().openAssetFileDescriptor(uri, "r", operation.fileCancellation)) {
            if (file == null) {
                throw new Failure(Problem.IO);
            }
            if (file.getLength() > MAX_APK_BYTES) {
                throw new Failure(Problem.TOO_LARGE);
            }
            try (InputStream payload = file.createInputStream()) {
                return stage(context, payload, null, operation);
            }
        } catch (IOException | RuntimeException e) {
            operation.check();
            throw new Failure(Problem.IO);
        }
    }

    private static HttpsURLConnection open(URL start, String accept, boolean sameOriginOnly, Operation operation)
            throws IOException, Failure {
        URL url = start;
        for (int redirects = 0; redirects <= 4; redirects++) {
            operation.check();
            HttpsURLConnection connection = (HttpsURLConnection) url.openConnection();
            connection.setInstanceFollowRedirects(false);
            connection.setUseCaches(false);
            connection.setConnectTimeout(NETWORK_TIMEOUT);
            connection.setReadTimeout(NETWORK_TIMEOUT);
            connection.setRequestProperty("Accept", accept);
            connection.setRequestProperty("Accept-Encoding", "identity");
            connection.setRequestProperty("Cache-Control", "no-cache");
            operation.connection = connection;
            boolean keep = false;
            try {
                operation.check();
                int status = connection.getResponseCode();
                if (status == 200) {
                    keep = true;
                    return connection;
                }
                String redirect = connection.getHeaderField("Location");
                if (status != 301 && status != 302 && status != 303 && status != 307 && status != 308 || redirect == null) {
                    throw new Failure(Problem.IO);
                }
                URL target = httpsUrl(new URL(url, redirect).toExternalForm());
                if (sameOriginOnly && (!start.getHost().equalsIgnoreCase(target.getHost())
                        || httpsPort(start) != httpsPort(target))) {
                    throw new Failure(Problem.FEED);
                }
                url = target;
            } finally {
                if (!keep) {
                    disconnect(connection, operation);
                }
            }
        }
        throw new Failure(Problem.IO);
    }

    private static int httpsPort(URL url) {
        return url.getPort() == -1 ? url.getDefaultPort() : url.getPort();
    }

    private static long contentLength(HttpsURLConnection connection) {
        if (Build.VERSION.SDK_INT >= 24) {
            return connection.getContentLengthLong();
        }
        String header = connection.getHeaderField("Content-Length");
        if (header != null) {
            try {
                return Long.parseLong(header);
            } catch (NumberFormatException ignored) {
                // An unspecified length is bounded by the stream reader.
            }
        }
        return -1;
    }

    private static void disconnect(HttpsURLConnection connection, Operation operation) {
        if (connection != null) {
            connection.disconnect();
            if (operation.connection == connection) {
                operation.connection = null;
            }
        }
    }

    private static Verified stage(Context context, InputStream stream, Release release, Operation operation)
            throws IOException, Failure {
        // The existing FileProvider serves app-private files/cache; only the resulting APK URI is granted.
        File directory = stageDirectory(context);
        if (!directory.isDirectory() && !directory.mkdirs() && !directory.isDirectory()) {
            throw new Failure(Problem.IO);
        }
        cleanupExpiredFiles(context);
        File stage = File.createTempFile("update-", ".apk", directory);
        try {
            streamToFile(stream, stage, release, operation);
            Verified checked = verify(context, stage, release);
            operation.check();
            File ready = new File(directory, "verified-" + stage.getName());
            if (!stage.renameTo(ready)) {
                throw new Failure(Problem.IO);
            }
            return new Verified(ready, checked.versionCode, checked.versionName);
        } finally {
            stage.delete();
        }
    }

    private static File stageDirectory(Context context) {
        return new File(context.getFilesDir(), "cache/wegram-test-updates");
    }

    public static void cleanupExpiredFiles(Context context) {
        File[] files = stageDirectory(context).listFiles();
        if (files == null) {
            return;
        }
        long cutoff = System.currentTimeMillis() - STALE_FILE_AGE;
        for (File file : files) {
            String name = file.getName();
            if (!name.endsWith(".apk") || !file.isFile() || file.lastModified() >= cutoff) {
                continue;
            }
            if (name.startsWith("verified-update-")) {
                discardInstallerFile(context, file);
            } else if (name.startsWith("update-")) {
                file.delete();
            }
        }
    }

    public static Uri installerUri(Context context, File file) {
        return FileProvider.getUriForFile(context, context.getPackageName() + ".provider", file);
    }

    public static void discardInstallerFile(Context context, File file) {
        try {
            context.revokeUriPermission(installerUri(context, file), Intent.FLAG_GRANT_READ_URI_PERMISSION);
        } catch (RuntimeException ignored) {
            // An unavailable URI must not prevent deletion of the app-private copy.
        }
        file.delete();
    }

    private static void streamToFile(InputStream stream, File file, Release release, Operation operation)
            throws IOException, Failure {
        MessageDigest sha256 = null;
        if (release != null) {
            try {
                sha256 = MessageDigest.getInstance("SHA-256");
            } catch (NoSuchAlgorithmException e) {
                throw new IllegalStateException(e);
            }
        }
        long size = 0;
        try (FileOutputStream raw = new FileOutputStream(file); BufferedOutputStream output = new BufferedOutputStream(raw)) {
            byte[] buffer = new byte[64 * 1024];
            int count;
            while ((count = stream.read(buffer)) != -1) {
                operation.check();
                size += count;
                if (size > MAX_APK_BYTES) {
                    throw new Failure(Problem.TOO_LARGE);
                }
                if (release != null && size > release.size) {
                    throw new Failure(Problem.CHECKSUM);
                }
                output.write(buffer, 0, count);
                if (sha256 != null) {
                    sha256.update(buffer, 0, count);
                }
            }
            output.flush();
            raw.getFD().sync();
        }
        if (size == 0) {
            throw new Failure(Problem.PACKAGE);
        }
        if (release != null && (size != release.size || !release.sha256.equals(hex(sha256.digest())))) {
            throw new Failure(Problem.CHECKSUM);
        }
    }

    private static String hex(byte[] bytes) {
        char[] digits = "0123456789abcdef".toCharArray();
        char[] text = new char[bytes.length * 2];
        for (int i = 0; i < bytes.length; i++) {
            text[i * 2] = digits[(bytes[i] & 0xff) >>> 4];
            text[i * 2 + 1] = digits[bytes[i] & 15];
        }
        return new String(text);
    }

    @SuppressWarnings("deprecation")
    private static Verified verify(Context context, File file, Release release) throws Failure {
        PackageManager pm = context.getPackageManager();
        int flags = Build.VERSION.SDK_INT >= 28 ? PackageManager.GET_SIGNING_CERTIFICATES : PackageManager.GET_SIGNATURES;
        PackageInfo archive;
        PackageInfo installed;
        try {
            archive = pm.getPackageArchiveInfo(file.getAbsolutePath(), flags);
            installed = pm.getPackageInfo(context.getPackageName(), flags);
        } catch (PackageManager.NameNotFoundException | RuntimeException e) {
            throw new Failure(Problem.PACKAGE);
        }
        if (archive == null || !installed.packageName.equals(archive.packageName) || archive.applicationInfo == null
                || (archive.applicationInfo.flags & ApplicationInfo.FLAG_TEST_ONLY) != 0
                || archive.splitNames != null && archive.splitNames.length != 0) {
            throw new Failure(Problem.PACKAGE);
        }
        Signature[] expected = currentSigners(installed);
        Signature[] actual = currentSigners(archive);
        if (expected == null || actual == null || expected.length == 0 || actual.length != expected.length
                || !new HashSet<>(Arrays.asList(expected)).equals(new HashSet<>(Arrays.asList(actual)))) {
            throw new Failure(Problem.SIGNATURE);
        }
        long version = versionCode(archive);
        if (version <= versionCode(installed) || release != null && version != release.versionCode) {
            throw new Failure(Problem.VERSION);
        }
        return new Verified(file, version, archive.versionName);
    }

    @SuppressWarnings("deprecation")
    public static long installedVersion(Context context) throws Failure {
        try {
            return versionCode(context.getPackageManager().getPackageInfo(context.getPackageName(), 0));
        } catch (PackageManager.NameNotFoundException e) {
            throw new Failure(Problem.PACKAGE);
        }
    }

    @SuppressWarnings("deprecation")
    private static Signature[] currentSigners(PackageInfo info) {
        if (Build.VERSION.SDK_INT >= 28) {
            return info.signingInfo == null ? null : info.signingInfo.getApkContentsSigners();
        }
        return info.signatures;
    }

    @SuppressWarnings("deprecation")
    private static long versionCode(PackageInfo info) {
        return Build.VERSION.SDK_INT >= 28 ? info.getLongVersionCode() : info.versionCode;
    }
}
