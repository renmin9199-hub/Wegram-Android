/* SPDX-License-Identifier: GPL-2.0-or-later */
package org.telegram.messenger;

import java.io.File;
import java.io.FileNotFoundException;
import java.io.FileOutputStream;
import java.io.IOException;
import java.util.ArrayList;
import java.util.Collections;
import java.util.regex.Pattern;

/** Private diagnostics only. No traversal into storage owned by another module. */
final class WegramDiagnosticRetention {
    private static final long TEN_DAYS = 10L * 24 * 60 * 60 * 1000;
    private static final long BUDGET = 100L * 1024 * 1024;
    private static final long STREAM_LIMIT = 16L * 1024 * 1024;
    private static final Pattern LOG = Pattern.compile(
            "[0-9]{2}_[0-9]{2}_[0-9]{4}_[0-9]{2}_[0-9]{2}_[0-9]{2}(?:\\.[0-9]{3})?(?:(?:_mtproto|_net|_tonlib)?\\.txt|_heap\\.hprof)|logs\\.zip");

    private WegramDiagnosticRetention() {}

    static void prune(File directory, long now, File... active) {
        if (directory == null) return;
        File[] files = directory.listFiles();
        if (files == null) return;
        ArrayList<File> closed = new ArrayList<>();
        long bytes = 0;
        for (File f : files) {
            if (!f.isFile() || !LOG.matcher(f.getName()).matches()) continue;
            boolean open = false;
            for (File keep : active) if (f.equals(keep)) open = true;
            if (open) bytes += f.length();
            else closed.add(f);
        }
        Collections.sort(closed, (a, b) -> Long.compare(b.lastModified(), a.lastModified()));
        int dumps = 0;
        for (File f : closed) {
            long size = f.length();
            boolean dump = f.getName().endsWith("_heap.hprof");
            // A heap dump is usually larger than the whole text-log budget. Keep the two newest
            // dumps within the retention window instead of deleting a fresh dump immediately.
            boolean expired = now - f.lastModified() > TEN_DAYS;
            if (expired || (dump ? dumps >= 2 : size > BUDGET - bytes)) {
                if (f.delete()) continue;
            }
            if (dump) dumps++;
            else bytes += size;
        }
    }

    // Only copies made by the debug logger in its dedicated directory. Never the live database.
    static void pruneDatabaseCopies(File directory, long now) {
        File[] files = directory.listFiles();
        if (files == null) return;
        for (File file : files) {
            if (file.isFile() && file.getName().matches("cache4\\.db(?:-wal|-shm|-journal)?")
                    && now - file.lastModified() > TEN_DAYS) file.delete();
        }
    }

    static final class CappedLogStream extends FileOutputStream {
        private long remaining = STREAM_LIMIT;
        CappedLogStream(File file) throws FileNotFoundException { super(file); }
        @Override public void write(int b) throws IOException {
            if (remaining > 0) {
                super.write(b);
                remaining--;
            }
        }
        @Override public void write(byte[] bytes) throws IOException {
            write(bytes, 0, bytes.length);
        }
        @Override public void write(byte[] bytes, int off, int length) throws IOException {
            if (remaining <= 0) return;
            int count = (int) Math.min(length, remaining);
            super.write(bytes, off, count);
            remaining -= count;
        }
    }
}
