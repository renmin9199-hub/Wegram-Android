package org.telegram.messenger;

import android.os.SystemClock;
import android.util.LongSparseArray;
import android.util.SparseArray;

import java.io.File;
import java.io.IOException;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.Comparator;
import java.util.LinkedHashMap;
import java.util.Map;
import java.util.Set;
import java.util.concurrent.ConcurrentHashMap;
import java.util.concurrent.atomic.AtomicBoolean;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

public class AutoDeleteMediaTask {

    public static Set<String> usingFilePaths = Collections.newSetFromMap(new ConcurrentHashMap<>());

    private static final int CHECK_INTERVAL_SECONDS = 24 * 60 * 60;
    private static final long RETRY_INTERVAL_MS = 60 * 60 * 1000L;
    private static final String STICKER_CHECK_TIME = "lastStickerCacheCheckTime";
    private static final AtomicBoolean checkQueued = new AtomicBoolean();
    private static volatile long nextMediaAttempt;

    public static void run() {
        int time = (int) (System.currentTimeMillis() / 1000);
        if ((!shouldCheckMedia(time) && !shouldCheckStickers(time)) || !checkQueued.compareAndSet(false, true)) {
            return;
        }
        Utilities.cacheClearQueue.postRunnable(() -> {
            try {
                if (shouldCheckStickers(time)) {
                    SharedConfig.getPreferences().edit().putInt(STICKER_CHECK_TIME, time).apply();
                    clearStickerCache(FileLoader.checkDirectory(FileLoader.MEDIA_DIR_CACHE), time);
                }
                if (shouldCheckMedia(time)) {
                    nextMediaAttempt = SystemClock.elapsedRealtime() + RETRY_INTERVAL_MS;
                    if (deleteExpiredMedia(time)) {
                        SharedConfig.lastKeepMediaCheckTime = time;
                        SharedConfig.getPreferences().edit().putInt("lastKeepMediaCheckTime", time).apply();
                    }
                }
            } catch (RuntimeException error) {
                FileLog.e(error);
            } finally {
                checkQueued.set(false);
            }
        });
    }

    private static boolean shouldCheckMedia(int time) {
        return SystemClock.elapsedRealtime() >= nextMediaAttempt
                && Math.abs((long) time - SharedConfig.lastKeepMediaCheckTime) >= CHECK_INTERVAL_SECONDS;
    }

    private static boolean shouldCheckStickers(int time) {
        int lastCheck = SharedConfig.getPreferences().getInt(STICKER_CHECK_TIME, 0);
        return Math.abs((long) time - lastCheck) >= CHECK_INTERVAL_SECONDS;
    }

    private static boolean deleteExpiredMedia(int time) {
        long[] durationByType = new long[4];
        long longestDefault = 0;
        for (int type = 0; type < durationByType.length; type++) {
            int keepMedia = SharedConfig.getPreferences().getInt("keep_media_type_" + type, CacheByChatsController.getDefault(type));
            durationByType[type] = CacheByChatsController.getDaysInSeconds(keepMedia);
            longestDefault = Math.max(longestDefault, durationByType[type]);
        }

        int maxCacheGb = SharedConfig.getPreferences().getInt("cache_limit", Integer.MAX_VALUE);
        long maxCacheSize = maxCacheGb == Integer.MAX_VALUE ? Long.MAX_VALUE
                : maxCacheGb == 1 ? 300L * 1024 * 1024 : maxCacheGb * 1000L * 1024 * 1024;
        SparseArray<File> paths = ImageLoader.getInstance().createMediaPaths();
        expireInterruptedDownloads(FileLoader.checkDirectory(FileLoader.MEDIA_DIR_CACHE), time);
        long totalSize = 0;
        if (maxCacheSize != Long.MAX_VALUE) {
            for (int i = 0; i < paths.size(); i++) {
                totalSize += Utilities.getDirSize(paths.valueAt(i).getAbsolutePath(), 0, true);
            }
        }

        Map<String, MediaFile> candidates = new LinkedHashMap<>();
        for (int i = 0; i < paths.size(); i++) {
            collectFiles(paths.valueAt(i), candidates, true, totalSize > maxCacheSize);
        }
        if (candidates.isEmpty()) {
            return true;
        }

        boolean complete = true;
        boolean hasExceptions = false;
        int[] accounts = UserConfig.getActivatedAccounts();
        long[] owners = new long[accounts.length];
        long[] sessions = new long[accounts.length];
        for (int i = 0; i < accounts.length; i++) {
            UserConfig config = UserConfig.getAccountForDisplay(accounts[i]);
            owners[i] = config.getClientUserId();
            sessions[i] = config.getLocalDataSession(owners[i]);
            if (sessions[i] == 0) {
                return false;
            }
        }
        Map<String, ArrayList<CacheByChatsController.KeepMediaFile>> candidatesByPath =
                FilePathDatabase.indexFilesForRetention(candidates.values());
        for (int account : accounts) {
            LongSparseArray<CacheByChatsController.KeepMediaException> exceptions =
                    CacheByChatsController.readKeepMediaExceptionsByDialog(account);
            hasExceptions |= exceptions.size() != 0;
            if (!FilePathDatabase.lookupRetention(account, candidatesByPath, durationByType, exceptions)) {
                if (exceptions.size() != 0) {
                    // Every shared path is potentially owned by this account. Its
                    // explicit protection cannot be resolved until the index is readable.
                    return false;
                }
                complete = false;
            }
        }
        if (!Arrays.equals(accounts, UserConfig.getActivatedAccounts())) {
            return false;
        }
        for (int i = 0; i < accounts.length; i++) {
            if (UserConfig.getAccountForDisplay(accounts[i]).getLocalDataSession(owners[i]) != sessions[i]) {
                return false;
            }
        }

        ArrayList<MediaFile> evictionCandidates = new ArrayList<>();
        for (MediaFile file : candidates.values()) {
            boolean unclassified = file.retentionSeconds == 0;
            if (unclassified && !complete && hasExceptions) {
                continue;
            }
            file.lastUsage = Utilities.getLastUsageFileTime(file.file.getAbsolutePath());
            long duration = complete && !unclassified ? file.retentionSeconds : Math.max(file.retentionSeconds, longestDefault);
            if (file.ageCandidate && file.lastUsage > 316000000 && expired(file.lastUsage, duration, time)) {
                long size = file.file.length();
                if (deleteIfUnused(file.file)) {
                    totalSize -= size;
                    continue;
                }
            }
            if (totalSize > maxCacheSize && file.lastUsage > 0 && expired(file.lastUsage, file.exceptionSeconds, time)) {
                evictionCandidates.add(file);
            }
        }

        evictionCandidates.sort(Comparator.comparingLong(file -> file.lastUsage));
        for (MediaFile file : evictionCandidates) {
            if (totalSize <= maxCacheSize) {
                break;
            }
            long size = file.file.length();
            if (deleteIfUnused(file.file)) {
                totalSize -= size;
            }
        }
        return complete;
    }

    private static boolean expired(long lastUsage, long duration, long now) {
        return duration != Long.MAX_VALUE && lastUsage < now - duration;
    }

    private static final long PARTIAL_DOWNLOAD_TTL_SECONDS = 7L * 24 * 60 * 60;

    private static final String PARTIAL_INDEX = ".wegram-incomplete";
    private static final Pattern PARTIAL_NAME = Pattern.compile(
            "([a-fA-F0-9]{32}|-?[0-9]+_-?[0-9]+)(?:\\.temp(?:\\.enc|\\.gz)?|_64\\.(?:pt|preload|iv(?:\\.enc)?))");

    // Only the downloader can establish ownership, before opening a new file. An existing
    // unmarked .temp may have been delivered as a final file after a failed rename.
    static synchronized void beginPartial(File file) {
        if (file == null || !PARTIAL_NAME.matcher(file.getName()).matches()) return;
        File cache = FileLoader.checkDirectory(FileLoader.MEDIA_DIR_CACHE);
        if (cache == null || !cache.equals(file.getParentFile())) return;
        try {
            File index = new File(cache, PARTIAL_INDEX);
            File marker = new File(index, file.getName());
            if (file.exists()) {
                if (marker.isFile()) marker.setLastModified(System.currentTimeMillis());
                return;
            }
            if (!index.isDirectory() && !index.mkdir()) return;
            if (!marker.createNewFile()) marker.setLastModified(System.currentTimeMillis());
        } catch (IOException | SecurityException ignored) {
            // No marker means ordinary retention. Downloading still works on a full disk.
        }
    }

    static synchronized void finishPartial(File file) {
        if (file == null) return;
        File cache = FileLoader.checkDirectory(FileLoader.MEDIA_DIR_CACHE);
        if (cache == null || !cache.equals(file.getParentFile())) return;
        try {
            new File(new File(cache, PARTIAL_INDEX), file.getName()).delete();
        } catch (SecurityException ignored) {}
    }

    private static void expireInterruptedDownloads(File cache, long now) {
        if (cache == null) return;
        File[] markers = new File(cache, PARTIAL_INDEX).listFiles();
        if (markers == null) return;
        Map<String, ArrayList<File>> groups = new LinkedHashMap<>();
        for (File marker : markers) {
            Matcher name = PARTIAL_NAME.matcher(marker.getName());
            if (name.matches()) groups.computeIfAbsent(name.group(1), id -> new ArrayList<>()).add(marker);
        }
        for (ArrayList<File> group : groups.values()) {
            expirePartialGroup(cache, group, now);
        }
    }

    private static synchronized void expirePartialGroup(File cache, ArrayList<File> markers, long now) {
        // Resume maps and IVs must survive as long as any sibling is still in use.
        for (File marker : markers) {
            if (!marker.isFile() || marker.length() != 0) return;
            File file = new File(cache, marker.getName());
            long touched = Math.max(marker.lastModified(), file.lastModified()) / 1000L;
            if (!expired(touched, PARTIAL_DOWNLOAD_TTL_SECONDS, now) || inUse(file)) return;
        }
        for (File marker : markers) {
            File file = new File(cache, marker.getName());
            if (!file.exists() || file.isFile() && deleteIfUnused(file)) marker.delete();
        }
    }

    private static boolean inUse(File file) {
        return usingFilePaths.contains(file.getAbsolutePath()) || usingFilePaths.contains(file.getPath())
                || FileLoader.isActiveDownload(file);
    }

    private static boolean deleteIfUnused(File file) {
        if (inUse(file)) return false;
        try {
            return file.delete();
        } catch (SecurityException error) {
            FileLog.e(error);
            return false;
        }
    }

    private static void clearStickerCache(File cacheDir, int time) {
        if (cacheDir == null) {
            return;
        }
        File stickersPath = new File(cacheDir, "acache");
        if (stickersPath.exists()) {
            try {
                Utilities.clearDir(stickersPath.getAbsolutePath(), 0, time - (long) CHECK_INTERVAL_SECONDS, false);
            } catch (Throwable error) {
                FileLog.e(error);
            }
        }
    }

    private static void collectFiles(File folder, Map<String, MediaFile> candidates, boolean ageCandidate, boolean recursive) {
        File[] entries = folder.listFiles();
        if (entries == null) {
            return;
        }
        for (File entry : entries) {
            if (entry.isDirectory()) {
                if (recursive && !PARTIAL_INDEX.equals(entry.getName())) {
                    collectFiles(entry, candidates, false, true);
                }
            } else if (!".nomedia".equals(entry.getName()) && !usingFilePaths.contains(entry.getAbsolutePath())) {
                MediaFile file = candidates.computeIfAbsent(entry.getAbsolutePath(), key -> new MediaFile(entry));
                file.ageCandidate |= ageCandidate;
            }
        }
    }

    private static final class MediaFile extends CacheByChatsController.KeepMediaFile {
        boolean ageCandidate;
        long lastUsage;

        MediaFile(File file) {
            super(file);
        }
    }

    public static void lockFile(File file) {
        if (file == null) {
            return;
        }
        lockFile(file.getAbsolutePath());
    }

    public static void unlockFile(File file) {
        if (file == null) {
            return;
        }
        unlockFile(file.getAbsolutePath());
    }

    public static void lockFile(String file) {
        if (file == null) {
            return;
        }
        usingFilePaths.add(file);
    }

    public static void unlockFile(String file) {
        if (file == null) {
            return;
        }
        usingFilePaths.remove(file);
    }

}
