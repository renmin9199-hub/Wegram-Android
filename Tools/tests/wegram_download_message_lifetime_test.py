#!/usr/bin/env python3
"""Run DownloadController's actual message registration and notification paths on a host JVM."""

import argparse
from pathlib import Path
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "TMessagesProj/src/main/java/org/telegram/messenger/DownloadController.java"


def source():
    controller = SOURCE.read_text(encoding="utf-8")

    def section(start, stop):
        left = controller.index(start)
        return controller[left:controller.index(stop, left)]

    # Drop Android preferences, the network queue implementation and the unrelated
    # upload/typing branch. Keep the real observer fields, lifecycle and callbacks.
    return HARNESS.replace("/*PRODUCTION*/", "\n".join([
        section("    public interface FileDownloadProgressListener", "    public static final int AUTODOWNLOAD_TYPE_PHOTO"),
        section("    private HashMap<String, ArrayList<WeakReference<FileDownloadProgressListener>>>", "    private boolean loadingAutoDownloadConfig"),
        section("    public void prepareLogin(long userId)", "        SharedPreferences stored") + "    }",
        section("    public void cleanup()", "    public int getMaxVideoBitrate()"),
        section("    public int generateObserverTag()", "    @Override\n    public void didReceivedNotification("),
        section("    public void didReceivedNotification(", "        } else if (id == NotificationCenter.fileUploadProgressChanged)") + "        }\n    }",
    ]))


HARNESS = r"""
import java.lang.ref.*;
import java.util.*;

public class DownloadLifetime {
    static class MessageObject {
        boolean mediaExists;
        // Equal-looking messages can still have different owners of their UI state.
        public boolean equals(Object o) { return o instanceof MessageObject; }
        public int hashCode() { return 1; }
    }
    static class SparseArray<T> extends HashMap<Integer, T> {}
    static class NotificationCenter {
        static final int fileLoadFailed=1, httpFileDidFailedLoad=2, fileLoaded=3,
                httpFileDidLoad=4, fileLoadProgressChanged=5;
    }
    int lastCheckMask;
    boolean loadingAutoDownloadConfig;
    long presetRevision, presetOwner;
    List<Object> photoDownloadQueue=new ArrayList<>(), audioDownloadQueue=new ArrayList<>(),
        documentDownloadQueue=new ArrayList<>(), videoDownloadQueue=new ArrayList<>(),
        downloadQueueKeys=new ArrayList<>(), downloadQueuePairs=new ArrayList<>(),
        typingTimes=new ArrayList<>(), downloadingFiles=new ArrayList<>(),
        recentDownloadingFiles=new ArrayList<>(), unviewedDownloads=new ArrayList<>();
    void checkDownloadFinished(String fileName, int status) {}
    /*PRODUCTION*/

    class Row implements FileDownloadProgressListener {
        final int tag = generateObserverTag();
        int successes;
        Runnable progress, success;
        public int getObserverTag() { return tag; }
        public void onSuccessDownload(String name) {
            successes++;
            if (success != null) success.run();
        }
        public void onProgressDownload(String name,long n,long total) {
            if (progress != null) progress.run();
        }
        public void onFailedDownload(String name,boolean canceled) {}
        public void onProgressUpload(String name,long n,long total,boolean encrypted) {}
    }

    static int failures, checks;
    static void check(boolean ok, String label) {
        checks++;
        if (!ok) {
            failures++;
            System.out.println("FAIL " + label);
        }
    }
    List<?> tracked(String file) {
        List<?> refs = loadingFileMessagesObservers.get(file);
        return refs == null ? Collections.emptyList() : refs;
    }

    void repeatVisits() {
        Row row = new Row();
        MessageObject one = new MessageObject();
        for (int i = 0; i < 50; i++) {
            addLoadingFileObserver("pending", one, row);
            removeLoadingFileObserver(row);
        }
        check(tracked("pending").size() == 1, "same instance registered 50 times");
        Object ref = tracked("pending").get(0);
        check(ref instanceof WeakReference<?> && ((Reference<?>) ref).get() == one,
                "a detached row must not keep the message alive");
        MessageObject other = new MessageObject();
        addLoadingFileObserver("pending", other, row);
        check(tracked("pending").size() == 2, "distinct instances for the same file");
        row.success = () -> check(one.mediaExists && other.mediaExists, "all live messages marked before callback");
        didReceivedNotification(NotificationCenter.fileLoaded, 0, "pending");
        check(row.successes == 1 && !loadingFileMessagesObservers.containsKey("pending"), "one success and bucket removed");
    }

    void deferredAndRetry() {
        Row active = new Row(), deferred = new Row(), another = new Row();
        MessageObject first = new MessageObject(), second = new MessageObject(), third = new MessageObject();
        addLoadingFileObserver("active", active);
        active.progress = () -> {
            addLoadingFileObserver("active", first, deferred);
            addLoadingFileObserver("other", second, another);
            addLoadingFileObserver("other", third, another);
        };
        didReceivedNotification(NotificationCenter.fileLoadProgressChanged, 0, "active", 10L, 20L);
        didReceivedNotification(NotificationCenter.fileLoadFailed, 0, "active", 1);
        check(!first.mediaExists, "cancel is not success");
        didReceivedNotification(NotificationCenter.fileLoaded, 0, "active");
        check(first.mediaExists && !second.mediaExists && !third.mediaExists, "deferred registration is file specific");
        didReceivedNotification(NotificationCenter.httpFileDidFailedLoad, 0, "other", 0);
        check(!second.mediaExists && !third.mediaExists, "error is not success");
        addLoadingFileObserver("other", another);
        another.success = () -> check(second.mediaExists && third.mediaExists, "retry marks all deferred instances");
        didReceivedNotification(NotificationCenter.httpFileDidLoad, 0, "other");
        check(another.successes == 1, "HTTP completion delivered once");
    }

    void drainReferences() {
        Row row = new Row();
        MessageObject live = new MessageObject();
        MessageObject gone = new MessageObject(), sibling = new MessageObject();
        addLoadingFileObserver("gone", gone, row);
        addLoadingFileObserver("shared", sibling, row);
        addLoadingFileObserver("shared", live, row);
        for (String key : List.of("gone", "shared")) {
            Object entry = tracked(key).get(0);
            if (entry instanceof Reference<?> r) {
                r.clear();
                r.enqueue();
            }
        }
        Reference.reachabilityFence(gone);
        Reference.reachabilityFence(sibling);
        addLoadingFileObserver("next", live, row);
        check(!loadingFileMessagesObservers.containsKey("gone"), "remove empty file bucket on next registration");
        check(tracked("shared").size() == 1, "pruning stale siblings keeps live messages");
        didReceivedNotification(NotificationCenter.fileLoaded, 0, "shared");
        check(live.mediaExists, "same live message can watch separate files");
        cleanup();
        check(loadingFileMessagesObservers.isEmpty(), "cleanup drops outstanding watches");
    }

    void relogin() {
        Row row = new Row();
        MessageObject old = new MessageObject(), current = new MessageObject();
        addLoadingFileObserver("same", old, row);
        Object stale = tracked("same").get(0);
        removeLoadingFileObserver(row);
        prepareLogin(42);
        check(loadingFileMessagesObservers.isEmpty(), "new login clears old message registrations");
        addLoadingFileObserver("same", current, row);
        if (stale instanceof Reference<?> r) {
            r.clear();
            r.enqueue();
        }
        addLoadingFileObserver("same", current, row);
        didReceivedNotification(NotificationCenter.fileLoaded, 0, "same");
        check(!old.mediaExists && current.mediaExists, "late stale reference cannot affect a reused file key");
    }

    public static void main(String[] args) {
        new DownloadLifetime().repeatVisits();
        new DownloadLifetime().deferredAndRetry();
        new DownloadLifetime().drainReferences();
        new DownloadLifetime().relogin();
        if (failures > 0) throw new AssertionError(failures + " of " + checks + " checks failed");
        System.out.println("PASS " + checks + " checks: identity, lifecycle, deferred registration, retry and login");
    }
}
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--java", default="java")
    parser.add_argument("--javac", default="javac")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="download-lifetime-") as tmp:
        test = Path(tmp, "DownloadLifetime.java")
        test.write_text(source(), encoding="utf-8")
        subprocess.run([args.javac, "-encoding", "UTF-8", "-d", tmp, str(test)], check=True, timeout=90)
        subprocess.run([args.java, "-cp", tmp, "DownloadLifetime"], check=True, timeout=45)


if __name__ == "__main__":
    main()
