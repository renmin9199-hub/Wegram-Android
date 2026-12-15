#!/usr/bin/env python3
"""Exercise the Android directory store with a deterministic HTTPS server and disk."""

import argparse
from pathlib import Path
import shutil
import subprocess
import tempfile
from textwrap import dedent


STUBS = {
    "android/os/SystemClock.java": """
        package android.os;
        public final class SystemClock {
            public static long elapsedRealtime() { return System.nanoTime() / 1_000_000; }
        }
    """,
    "android/util/AtomicFile.java": """
        package android.util;
        import java.io.*;
        import java.nio.file.*;
        public final class AtomicFile {
            private final File base, temporary;
            public AtomicFile(File base) { this.base = base; temporary = new File(base + ".new"); }
            public InputStream openRead() throws FileNotFoundException { return new FileInputStream(base); }
            public FileOutputStream startWrite() throws IOException { return new FileOutputStream(temporary); }
            public void finishWrite(FileOutputStream stream) {
                try { stream.close(); Files.move(temporary.toPath(), base.toPath(), StandardCopyOption.REPLACE_EXISTING); }
                catch (IOException ignored) {}
            }
            public void failWrite(FileOutputStream stream) {
                try { stream.close(); Files.deleteIfExists(temporary.toPath()); } catch (IOException ignored) {}
            }
        }
    """,
    "androidx/annotation/UiThread.java": "package androidx.annotation; public @interface UiThread {}",
    "androidx/annotation/Nullable.java": "package androidx.annotation; public @interface Nullable {}",
    "org/telegram/messenger/AndroidUtilities.java": """
        package org.telegram.messenger;
        import java.util.concurrent.LinkedBlockingQueue;
        public final class AndroidUtilities {
            public static final LinkedBlockingQueue<Runnable> UI = new LinkedBlockingQueue<>();
            public static void runOnUIThread(Runnable work) { UI.add(work); }
        }
    """,
    "org/telegram/messenger/ApplicationLoader.java": """
        package org.telegram.messenger;
        import java.io.File;
        public final class ApplicationLoader {
            public static final ApplicationLoader applicationContext = new ApplicationLoader();
            public static File cacheDirectory;
            public File getNoBackupFilesDir() { return cacheDirectory; }
        }
    """,
    "org/telegram/messenger/FileLog.java": """
        package org.telegram.messenger;
        public final class FileLog {
            public static void e(Throwable error) {}
            public static void d(String message) {}
        }
    """,
    "org/telegram/ui/WegramServiceDirectory.java": """
        package org.telegram.ui;
        import java.io.IOException;
        import java.nio.charset.StandardCharsets;
        final class WegramServiceDirectory {
            static final String ENDPOINT = "https://chelp.app/api/services.json";
            static final int MAX_DOCUMENT_BYTES = 1024;
            static Snapshot readSigned(byte[] body, long clock) throws IOException {
                String[] fields = new String(body, StandardCharsets.UTF_8).split(",");
                if (!fields[0].equals("verified") || fields.length != 5) throw new IOException("bad signature");
                long version = Long.parseLong(fields[1]), issuedAt = Long.parseLong(fields[2]), expiresAt = Long.parseLong(fields[3]);
                if (issuedAt - clock > 60) throw new IOException("future issue");
                return new Snapshot(version, issuedAt, expiresAt, Boolean.parseBoolean(fields[4]));
            }
            static final class Snapshot {
                final long version, issuedAt, expiresAt;
                final Service service;
                Snapshot(long version, long issuedAt, long expiresAt, boolean enabled) {
                    this.version = version;
                    this.issuedAt = issuedAt;
                    this.expiresAt = expiresAt;
                    this.service = new Service(enabled);
                }
                Service getService(String id) { return "console".equals(id) ? service : null; }
                boolean isFresh(long now) { return issuedAt - now <= 60 && now < expiresAt; }
                boolean hasSameContent(Snapshot other) { return service.enabled == other.service.enabled; }
            }
            static final class Service {
                final String id = "console";
                final boolean enabled;
                Service(boolean enabled) { this.enabled = enabled; }
            }
        }
    """,
    "org/telegram/ui/StoreHarness.java": """
        package org.telegram.ui;
        import org.telegram.messenger.AndroidUtilities;
        import org.telegram.messenger.ApplicationLoader;
        import javax.net.ssl.HttpsURLConnection;
        import java.io.*;
        import java.net.*;
        import java.nio.charset.StandardCharsets;
        import java.nio.file.*;
        import java.security.cert.Certificate;
        import java.util.concurrent.TimeUnit;
        import java.util.concurrent.atomic.AtomicInteger;
        import java.util.concurrent.atomic.AtomicReference;

        public final class StoreHarness {
            static final AtomicInteger requests = new AtomicInteger();
            static volatile int status = 200;
            static volatile byte[] response;
            static long now;

            static void require(boolean value, String message) {
                if (!value) throw new AssertionError(message);
            }
            static byte[] signed(long version, long issued, long expires, boolean enabled) {
                return ("verified," + version + "," + issued + "," + expires + "," + enabled).getBytes(StandardCharsets.UTF_8);
            }
            static void runUi() throws Exception {
                Runnable callback = AndroidUtilities.UI.poll(5, TimeUnit.SECONDS);
                require(callback != null, "load completed");
                callback.run();
            }
            static WegramServiceDirectory.Snapshot load() throws Exception {
                AtomicReference<WegramServiceDirectory.Snapshot> result = new AtomicReference<>();
                WegramServiceDirectoryStore.load(result::set);
                runUi();
                return result.get();
            }
            public static void main(String[] args) throws Exception {
                now = System.currentTimeMillis() / 1000;
                Path directory = Paths.get(args[0]);
                Path cache = directory.resolve("wegram-service-directory.json");
                ApplicationLoader.cacheDirectory = directory.toFile();
                URL.setURLStreamHandlerFactory(protocol -> new URLStreamHandler() {
                    @Override protected URLConnection openConnection(URL url) {
                        require(url.toString().equals(WegramServiceDirectory.ENDPOINT), "configured endpoint");
                        requests.incrementAndGet();
                        return new HttpsURLConnection(url) {
                            public void connect() {}
                            public void disconnect() {}
                            public boolean usingProxy() { return false; }
                            public String getCipherSuite() { return ""; }
                            public Certificate[] getLocalCertificates() { return null; }
                            public Certificate[] getServerCertificates() { return null; }
                            public int getResponseCode() {
                                require(!getInstanceFollowRedirects() && !getUseCaches(), "no redirects or HTTP cache");
                                return status;
                            }
                            public InputStream getInputStream() { return new ByteArrayInputStream(response); }
                        };
                    }
                });
                Files.write(cache, signed(2, now - 90000, now - 10, true));
                response = signed(1, now - 1, now + 120, true);
                require(load() == null, "expired disk cache blocks lower versions but is never served");
                status = 503;
                require(load() == null, "expired disk cache cannot be used offline");
                status = 200;
                response = signed(3, now - 10, now + 120, true);
                AtomicReference<WegramServiceDirectory.Snapshot> observed = new AtomicReference<>();
                int before = requests.get();
                WegramServiceDirectoryStore.Request cancelled = WegramServiceDirectoryStore.load(
                        result -> { throw new AssertionError("cancelled callback"); });
                WegramServiceDirectoryStore.load(observed::set);
                cancelled.cancel();
                runUi();
                WegramServiceDirectory.Snapshot active = observed.get();
                require(requests.get() == before + 1 && active.version == 3, "coalesced fetch respects cancellation");
                require(java.util.Arrays.equals(response, Files.readAllBytes(cache)), "highest signed bytes persist");
                require(WegramServiceDirectoryStore.isCurrent(active, active.getService("console")), "enabled row opens");
                response = "tampered".getBytes(StandardCharsets.UTF_8);
                AtomicReference<WegramServiceDirectory.Snapshot> preview = new AtomicReference<>();
                AtomicInteger finalCalls = new AtomicInteger();
                WegramServiceDirectoryStore.loadWithPreview(preview::set, result -> {
                    require(result == active, "failed refresh keeps verified data");
                    finalCalls.incrementAndGet();
                });
                require(preview.get() == active && finalCalls.get() == 0, "immediate preview precedes network completion");
                WegramServiceDirectoryStore.loadWithPreview(result -> require(result == active, "same fresh preview"),
                        result -> { throw new AssertionError("cancelled preview completed"); }).cancel();
                runUi();
                require(finalCalls.get() == 1, "only one final callback for a visible directory");
                require(load() == active, "invalid signature preserves verified cache");
                response = new byte[WegramServiceDirectory.MAX_DOCUMENT_BYTES + 1];
                require(load() == active, "oversized response preserves verified cache");
                status = 302;
                require(load() == active, "non-200 response uses valid cache");
                status = 200;
                response = signed(3, now - 5, now + 120, false);
                require(load() == active, "same version cannot change service contents");
                response = signed(3, now - 5, now + 120, true);
                require(load().issuedAt == now - 5, "same version can refresh its signature");
                response = signed(3, now - 6, now + 120, true);
                require(load().issuedAt == now - 5, "older issue cannot replace same version");
                response = signed(4, now, now + 120, false);
                WegramServiceDirectory.Snapshot disabled = load();
                require(disabled.version == 4 && !WegramServiceDirectoryStore.isCurrent(active, active.service)
                        && !WegramServiceDirectoryStore.isCurrent(disabled, disabled.service), "new disable blocks even old displayed row");
                response = signed(3, now, now + 120, true);
                require(load() == disabled, "rollback cannot re-enable service");
                System.out.println("PASS directory cache, signed revision, offline fallback, request coalescing and cancellation");
                System.exit(0);
            }
        }
    """,
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--java-home", type=Path, required=True)
    args = parser.parse_args()
    repo = Path(__file__).resolve().parents[2]
    source = "org/telegram/ui/WegramServiceDirectoryStore.java"
    with tempfile.TemporaryDirectory(prefix="service-directory-store-") as directory:
        root = Path(directory)
        for relative, contents in STUBS.items():
            path = root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(dedent(contents).strip(), encoding="utf-8")
        shutil.copyfile(repo / "TMessagesProj/src/main/java" / source, root / source)
        package_sources = sorted(root.rglob("*.java"))
        source_list = root / "sources.txt"
        source_list.write_text("\n".join(f'"{file.as_posix()}"' for file in package_sources), encoding="utf-8")
        subprocess.run([str(args.java_home / "bin/javac"), "-encoding", "UTF-8", "--release", "8",
                        "-d", str(root), "@" + str(source_list)], check=True)
        subprocess.run([str(args.java_home / "bin/java"), "-cp", str(root), "org.telegram.ui.StoreHarness", str(root)],
                       check=True, timeout=30)


if __name__ == "__main__":
    main()
