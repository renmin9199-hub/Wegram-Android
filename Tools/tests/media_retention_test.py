#!/usr/bin/env python3
"""Exercise the actual automatic cleanup task with controlled ownership lookups."""

import argparse
from contextlib import closing
from pathlib import Path
import re
import sqlite3
import subprocess
import tempfile
from threading import Event, Thread, Timer
from time import monotonic


def extract(source, declaration):
    start = source.index(declaration)
    depth = 0
    for end in range(source.index("{", start), len(source)):
        depth += (source[end] == "{") - (source[end] == "}")
        if depth == 0:
            return source[start:end + 1]
    raise AssertionError(declaration)


def verify_readonly_lock_wait(folder, timeout_ms):
    path = folder / "retention-lock.db"
    uri = path.as_uri() + "?mode=ro"
    with closing(sqlite3.connect(path)) as writer:
        writer.execute("PRAGMA journal_mode=DELETE")
        writer.execute("CREATE TABLE paths_by_dialog_id (path TEXT PRIMARY KEY, dialog_id INTEGER)")
        writer.execute("INSERT INTO paths_by_dialog_id VALUES ('file', 1)")
        writer.commit()

    locked = Event()
    release = Event()
    failures = []

    def hold_lock():
        try:
            with closing(sqlite3.connect(path)) as writer:
                writer.execute("BEGIN EXCLUSIVE")
                locked.set()
                if not release.wait(5):
                    raise AssertionError("Test reader did not finish with the lock")
                writer.commit()
        except Exception as error:
            failures.append(error)

    holder = Thread(target=hold_lock)
    holder.start()
    start = monotonic()
    unlock = Timer(0.2, release.set)
    try:
        assert locked.wait(5), "Writer never acquired its lock"
        start = monotonic()
        unlock.start()
        with closing(sqlite3.connect(uri, uri=True, timeout=timeout_ms / 1000)) as reader:
            assert reader.execute("SELECT dialog_id FROM paths_by_dialog_id").fetchone() == (1,)
        assert monotonic() - start >= 0.1, "Reader did not wait for the short-lived lock"
    finally:
        release.set()
        unlock.cancel()
        holder.join(5)
    assert not holder.is_alive() and not failures, failures

    with closing(sqlite3.connect(path)) as writer:
        writer.execute("BEGIN EXCLUSIVE")
        with closing(sqlite3.connect(uri, uri=True, timeout=timeout_ms / 1000)) as reader:
            start = monotonic()
            try:
                reader.execute("SELECT dialog_id FROM paths_by_dialog_id").fetchone()
            except sqlite3.OperationalError as error:
                assert error.sqlite_errorcode == sqlite3.SQLITE_BUSY, error
            else:
                raise AssertionError("Read succeeded before the held lock was released")
            elapsed = monotonic() - start
            assert timeout_ms * 0.85 / 1000 <= elapsed < timeout_ms / 1000 + 1.5, elapsed
        writer.rollback()
    print("PASS: host read-only SQLite waits for short rollback-journal locks and bounds a persistent lock.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--javac", default="javac")
    parser.add_argument("--java", default="java")
    args = parser.parse_args()
    repo = Path(__file__).resolve().parents[2]
    source = repo / "TMessagesProj/src/main/java/org/telegram/messenger"
    cache = (source / "CacheByChatsController.java").read_text(encoding="utf-8")
    sqlite = (source / "../SQLite/SQLiteDatabase.java").read_text(encoding="utf-8")
    index = (source / "FilePathDatabase.java").read_text(encoding="utf-8")
    native = (repo / "TMessagesProj/jni/SqliteWrapper.cpp").read_text(encoding="utf-8")
    lookup = extract(index, "static boolean lookupRetention(")
    assert "SQLiteDatabase.openReadOnly(data.getCanonicalPath())" in lookup
    assert "reader.close()" in lookup and '"PRAGMA data_version"' in lookup
    assert "FileLoader.getInstance(" not in lookup and "MessagesStorage.getInstance(" not in lookup
    assert "openReadOnlyDatabase(fileName, ApplicationLoader.getFilesDirFixed().getPath())" in sqlite
    assert "private static native long openReadOnlyDatabase(String fileName, String tempDir)" in sqlite
    temp = extract(native, "static bool initTempDirectory(")
    assert "std::call_once(" in temp and "sqlite3_free(sqlite3_temp_directory)" not in native
    writer = extract(native, "JNIEXPORT jlong Java_org_telegram_SQLite_SQLiteDatabase_opendb(")
    assert writer.index("initTempDirectory(env, tempDir)") < writer.index("sqlite3_open(")
    opener = extract(native, "JNIEXPORT jlong Java_org_telegram_SQLite_SQLiteDatabase_openReadOnlyDatabase(")
    assert opener.index("initTempDirectory(env, tempDir)") < opener.index("sqlite3_open_v2(")
    assert "sqlite3_open_v2(path, &handle, SQLITE_OPEN_READONLY, nullptr)" in opener
    timeout = re.search(r"sqlite3_busy_timeout\(handle, (\d+)\)", opener)
    assert timeout and int(timeout.group(1)) == 2000
    retry = extract(native, 'if (sqlite3_db_readonly(db, "main") == 1)')
    assert "throw_sqlite3_exception(env, db, errcode)" in retry and "return -1;" not in retry

    stub_files = {
        "android/os/SystemClock.java": """
package android.os;
public class SystemClock {
    public static long now = 10_000;
    public static long elapsedRealtime() { return now; }
}""",
        "android/util/LongSparseArray.java": """
package android.util;
public class LongSparseArray<T> extends java.util.HashMap<Long,T> {
    public T get(long id) { return super.get(id); }
}""",
        "android/util/SparseArray.java": """
package android.util;
public class SparseArray<T> extends java.util.ArrayList<T> {
    public T valueAt(int index) { return get(index); }
}""",
        "org/telegram/messenger/CacheByChatsController.java": """
package org.telegram.messenger;
import android.util.LongSparseArray;
import java.io.File;
public class CacheByChatsController {
    static final int KEEP_MEDIA_ONE_WEEK=0, KEEP_MEDIA_ONE_MONTH=1, KEEP_MEDIA_FOREVER=2;
    static final int KEEP_MEDIA_ONE_DAY=3, KEEP_MEDIA_ONE_MINUTE=5, KEEP_MEDIA_TWO_DAY=6;
    static final int KEEP_MEDIA_TYPE_STORIES=3;
    static int getDefault(int type) { return KEEP_MEDIA_FOREVER; }
    static LongSparseArray<KeepMediaException> readKeepMediaExceptionsByDialog(int account) {
        LongSparseArray<KeepMediaException> overrides = new LongSparseArray<>();
        if (account == MediaRetentionHarness.overrideSlot) {
            overrides.put(1L, new KeepMediaException(1L, KEEP_MEDIA_FOREVER));
            overrides.put(2L, new KeepMediaException(2L, KEEP_MEDIA_ONE_DAY));
        }
        return overrides;
    }
""" + "\n".join(extract(cache, declaration) for declaration in (
            "public static long getDaysInSeconds(", "public static class KeepMediaException",
            "static class KeepMediaFile"
        )) + "\n}\n",
        "org/telegram/messenger/MediaRetentionHarness.java": """
package org.telegram.messenger;
import android.os.SystemClock;
import android.util.*;
import java.io.*;
import java.nio.file.*;
import java.util.*;

class BuildVars { static final boolean DEBUG_PRIVATE_VERSION = false; }
class FileLog { static void e(Throwable cause) { throw new AssertionError(cause); } }
class SharedConfig {
    static int lastKeepMediaCheckTime;
    static final Prefs prefs = new Prefs();
    static Prefs getPreferences() { return prefs; }
    static class Prefs {
        final Map<String, Integer> values = new HashMap<>();
        int getInt(String key, int fallback) { return values.getOrDefault(key, fallback); }
        Prefs edit() { return this; }
        Prefs putInt(String key, int value) { values.put(key, value); return this; }
        void apply() {}
    }
}
class UserConfig {
    static final UserConfig first = new UserConfig(100), last = new UserConfig(129);
    final long owner;
    long session = 1;
    UserConfig(long owner) { this.owner = owner; }
    long getClientUserId() { return owner; }
    long getLocalDataSession(long user) { return user == owner ? session : 0; }
    static UserConfig getAccountForDisplay(int account) { return account == 0 ? first : last; }
    static int[] getActivatedAccounts() { return new int[]{0, 29}; }
}
class FileLoader {
    static final int MEDIA_DIR_CACHE = 4;
    static boolean isActiveDownload(File file) {
        return file.getName().equals("unmapped-running.temp") || file.getName().equals("1_50.temp");
    }
    static File checkDirectory(int type) { return MediaRetentionHarness.root; }
}
class ImageLoader {
    static ImageLoader getInstance() { return new ImageLoader(); }
    SparseArray<File> createMediaPaths() {
        SparseArray<File> paths = new SparseArray<>();
        paths.add(MediaRetentionHarness.root);
        return paths;
    }
}
class Utilities {
    static int stickerScans;
    static long size;
    static final Map<String, Long> usage = new HashMap<>();
    static final WorkQueue cacheClearQueue = new WorkQueue();
    static class WorkQueue extends ArrayDeque<Runnable> {
        void postRunnable(Runnable task) { add(task); }
        void drain() { while (!isEmpty()) remove().run(); }
    }
    static void clearDir(String path, int type, long age, boolean flag) { stickerScans++; }
    static long getDirSize(String path, int type, boolean recursive) { return size; }
    static long getLastUsageFileTime(String path) { return usage.getOrDefault(path, 0L); }
}
class FilePathDatabase {
    static int lookups;
    static boolean available = true;
    static boolean replaceSlot;
    static Map<String, ArrayList<CacheByChatsController.KeepMediaFile>> indexFilesForRetention(
            Collection<? extends CacheByChatsController.KeepMediaFile> files) {
        Map<String, ArrayList<CacheByChatsController.KeepMediaFile>> paths = new HashMap<>();
        for (CacheByChatsController.KeepMediaFile file : files) {
            paths.computeIfAbsent(file.file.getName(), key -> new ArrayList<>()).add(file);
        }
        return paths;
    }
    static boolean lookupRetention(int account, Map<String, ArrayList<CacheByChatsController.KeepMediaFile>> paths,
            long[] durations, LongSparseArray<CacheByChatsController.KeepMediaException> overrides) {
        lookups++;
        if (account == 29 && replaceSlot) UserConfig.last.session++;
        if (account == 29 && !available) return false;
        paths.forEach((name, files) -> {
            if (!name.startsWith("unmapped")) {
                for (CacheByChatsController.KeepMediaFile file : files) {
                    long expiry = name.equals("expired") ? 3600 : Long.MAX_VALUE;
                    long id = name.equals("shared") ? 1 : name.equals("finite") ? 2 : -1;
                    file.addOwner(expiry, overrides.get(id));
                }
            }
        });
        return true;
    }
}

public class MediaRetentionHarness {
    static File root;
    static int overrideSlot = -1;
    static final long NOW = System.currentTimeMillis() / 1000;
    static final long CAP = 300L * 1024 * 1024;
    static void check(boolean condition, String message) {
        if (!condition) throw new AssertionError(message);
    }
    static File file(String name, int age) throws IOException {
        File result = new File(root, name);
        Files.write(result.toPath(), new byte[8]);
        Utilities.usage.put(result.getAbsolutePath(), NOW - age);
        return result;
    }
    static void run() {
        AutoDeleteMediaTask.run();
        Utilities.cacheClearQueue.drain();
    }
    static void expireUnmappedAfterOneDay() {
        for (int type = 0; type < 4; type++) {
            SharedConfig.getPreferences().putInt("keep_media_type_" + type, CacheByChatsController.KEEP_MEDIA_ONE_DAY);
        }
    }
    static File part(String name, int days) throws IOException {
        File path = new File(root, name);
        AutoDeleteMediaTask.beginPartial(path);
        file(name, days * 86400);
        long stamp = (NOW - days * 86400L) * 1000;
        check(path.setLastModified(stamp) && new File(root, ".wegram-incomplete/" + name).setLastModified(stamp),
                "expected a download marker for " + name);
        return path;
    }
    public static void main(String[] args) throws IOException {
        root = Files.createDirectory(Path.of(args[0], args[1])).toFile();
        Files.createDirectory(root.toPath().resolve("acache"));
        SharedConfig.getPreferences().putInt("cache_limit", 1);
        if ("shared".equals(args[1])) {
            overrideSlot = 29;
            Utilities.size = CAP + 20;
            File expired = file("expired", 7200);
            File forever = file("shared", 120_000);
            File finite = file("finite", 7200);
            File unknown = file("unmapped", 120_000);
            File ordinary = file("cap", 60);
            File activeTemp = file("unmapped-running.temp", 200_000);
            run();
            check(activeTemp.exists(), "active partial download survived cache quota eviction");
            check(!expired.exists() && !ordinary.exists(), "age and cap reclaim eligible media");
            check(!unknown.exists(), "complete lookup allows the size cap to reclaim an unindexed file");
            check(forever.exists() && finite.exists(), "overlap and current finite override remain protected");
            check(SharedConfig.lastKeepMediaCheckTime > 0, "successful scan records completion");
            run();
            check(Utilities.stickerScans == 1 && FilePathDatabase.lookups == 2, "daily success does not run again");
        } else if ("partial-downloads".equals(args[1])) {
            SharedConfig.getPreferences().putInt("cache_limit", Integer.MAX_VALUE);
            File unknown = file("unmapped-complete.temp", 8 * 86400);
            File existing = file("1_60.temp", 8 * 86400);
            AutoDeleteMediaTask.beginPartial(existing);
            File finished = part("1_40.temp", 8);
            AutoDeleteMediaTask.finishPartial(finished);
            File running = part("1_50.temp", 8);
            File runningSidecar = part("1_50_64.pt", 8);
            File locked = part("1_30.temp", 8);
            AutoDeleteMediaTask.lockFile(locked);
            File fresh = part("1_20.temp", 6);
            File freshSidecar = part("1_20_64.preload", 8);
            File body = part("1_10.temp", 8);
            File sidecar = part("1_10_64.pt", 8);
            File encrypted = part("1_11.temp.enc", 8);
            File iv = part("1_11_64.iv.enc", 8);
            File other = Files.createDirectory(root.toPath().resolve("documents")).resolve("1_10.temp").toFile();
            check(other.createNewFile(), "create unrelated document with the same name");
            AutoDeleteMediaTask.beginPartial(other);
            run();
            check(unknown.exists() && existing.exists() && finished.exists() && other.exists(),
                    "unclassified, existing, failed-rename and unrelated files remain untouched");
            check(running.exists() && locked.exists() && fresh.exists() && runningSidecar.exists() && freshSidecar.exists(),
                    "active, locked and recent partials and their resume data survive");
            check(!body.exists() && !sidecar.exists() && !encrypted.exists() && !iv.exists(),
                    "interrupted private downloads expire together with their sidecars under forever retention");
        } else if ("unindexed-age".equals(args[1])) {
            overrideSlot = 29;
            expireUnmappedAfterOneDay();
            File old = file("unmapped-old", 120_000);
            File recent = file("unmapped-recent", 60);
            File protectedFile = file("shared", 120_000);
            run();
            check(!old.exists() && recent.exists() && protectedFile.exists(),
                    "complete lookup lets unindexed files follow the default age without changing the override");
        } else if ("incomplete-allowed".equals(args[1])) {
            FilePathDatabase.available = false;
            Utilities.size = CAP + 1;
            File ordinary = file("unmapped", 60);
            run();
            check(!ordinary.exists(), "failed index without possible override does not stall the size cap");
            check(SharedConfig.lastKeepMediaCheckTime == 0, "partial metadata keeps a retry due");
        } else if ("incomplete-unindexed".equals(args[1])) {
            overrideSlot = 0;
            FilePathDatabase.available = false;
            expireUnmappedAfterOneDay();
            Utilities.size = CAP + 1;
            File unknown = file("unmapped", 120_000);
            File ordinary = file("cap", 60);
            run();
            check(unknown.exists() && !ordinary.exists(),
                    "partial ownership keeps ambiguous unindexed files while permitting known cap eviction");
        } else if ("reused-slot".equals(args[1])) {
            FilePathDatabase.replaceSlot = true;
            Utilities.size = CAP + 1;
            File changed = file("expired", 12_000);
            run();
            check(changed.exists() && SharedConfig.lastKeepMediaCheckTime == 0,
                    "logout and re-login in the same slot invalidates media ownership snapshots");
        } else {
            overrideSlot = 29;
            FilePathDatabase.available = false;
            Utilities.size = CAP + 1;
            File uncertain = file("shared", 120_000);
            AutoDeleteMediaTask.run();
            AutoDeleteMediaTask.run();
            check(Utilities.cacheClearQueue.size() == 1, "stale attempts coalesce");
            Utilities.cacheClearQueue.drain();
            check(uncertain.exists() && SharedConfig.lastKeepMediaCheckTime == 0, "failed owner index preserves potentially protected media");
            run();
            check(FilePathDatabase.lookups == 2, "shared metadata retry throttled");
            SystemClock.now += 60 * 60 * 1000;
            run();
            check(FilePathDatabase.lookups == 4 && Utilities.stickerScans == 1, "media retry does not repeat daily sticker scan");
        }
        System.out.println("PASS: " + args[1]);
    }
}""",
    }
    with tempfile.TemporaryDirectory(prefix="media-retention-", dir=Path(__file__).parent) as directory:
        folder = Path(directory)
        for name, text in stub_files.items():
            target = folder / name
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text, encoding="utf-8")
        subprocess.run(
            [args.javac, "-encoding", "UTF-8", "-d", str(folder),
             str(source / "AutoDeleteMediaTask.java"), *(str(folder / name) for name in stub_files)],
            check=True,
        )
        for scenario in ("shared", "partial-downloads", "unindexed-age", "incomplete-allowed", "incomplete-unindexed",
                         "incomplete-protected", "reused-slot"):
            subprocess.run(
                [args.java, "-cp", str(folder), "org.telegram.messenger.MediaRetentionHarness", str(folder), scenario],
                check=True,
            )
        verify_readonly_lock_wait(folder, int(timeout.group(1)))


if __name__ == "__main__":
    main()
