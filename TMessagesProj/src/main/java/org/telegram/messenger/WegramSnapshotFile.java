/* SPDX-License-Identifier: GPL-2.0-or-later */
package org.telegram.messenger;

import java.io.*;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;

/** Saved Messages is cloud storage. The digest detects damaged files, not their author. */
public final class WegramSnapshotFile {
    private static final long FORMAT = 0x5747534e41503031L; // WGSNAP01
    private static final int HEADER = 8 + 8 + 4 + 32;
    public static final int MAX_BYTES = 14 * 1024 * 1024;
    private WegramSnapshotFile() {}

    public static File createStagingFile(File cache) throws IOException {
        File dir = new File(cache, "wegram-sync");
        if (!dir.isDirectory() && !dir.mkdirs() && !dir.isDirectory()) throw new IOException();
        return File.createTempFile("send-", ".wgsnap", dir);
    }

    static File createDownloadDirectory(File cache) throws IOException {
        File root = new File(cache, "wegram-sync");
        if (!root.isDirectory() && !root.mkdirs() && !root.isDirectory()) throw new IOException();
        File dir = new File(root, "receive-" + java.util.UUID.randomUUID());
        if (!dir.mkdir()) throw new IOException();
        return dir;
    }

    static void discardDownload(File dir) {
        if (dir == null || !dir.getName().matches("receive-[0-9a-f]{8}-(?:[0-9a-f]{4}-){3}[0-9a-f]{12}")) return;
        try {
            if (!dir.getCanonicalFile().equals(new File(dir.getParentFile().getCanonicalFile(), dir.getName()))) return;
            File[] files = dir.listFiles();
            if (files != null) {
                for (File file : files) if (file.isFile()) file.delete();
            }
            dir.delete();
        } catch (IOException | SecurityException ignored) {
            // Retry old staging directories during startup.
        }
    }

    /** Interrupted transfers only. Never touch files in Saved Messages or the media download cache. */
    public static void cleanup(File cache) {
        if (cache == null) return;
        File[] files = new File(cache, "wegram-sync").listFiles();
        if (files == null) return;
        long cutoff = System.currentTimeMillis() - 86_400_000L;
        for (File file : files) {
            String name = file.getName();
            if (name.startsWith("send-") && name.endsWith(".wgsnap") && file.isFile()
                    && file.lastModified() < cutoff) file.delete();
            if (name.startsWith("receive-") && file.isDirectory() && file.lastModified() < cutoff) discardDownload(file);
        }
    }

    public static void write(File file, long owner, String data) throws IOException {
        byte[] payload = data.getBytes(StandardCharsets.UTF_8);
        if (owner <= 0 || payload.length == 0 || payload.length > MAX_BYTES - HEADER) throw new IOException();
        try (DataOutputStream out = new DataOutputStream(new BufferedOutputStream(new FileOutputStream(file)))) {
            out.writeLong(FORMAT);
            out.writeLong(owner);
            out.writeInt(payload.length);
            out.write(hash(payload));
            out.write(payload);
        }
    }

    public static final class DamagedPayload extends IOException {}

    public static String read(File file, long owner) throws IOException {
        long size = file.length();
        if (owner <= 0 || size <= HEADER || size > MAX_BYTES) throw new IOException();
        try (DataInputStream in = new DataInputStream(new BufferedInputStream(new FileInputStream(file)))) {
            if (in.readLong() != FORMAT || in.readLong() != owner) throw new IOException();
            int length = in.readInt();
            if (length != size - HEADER) throw new IOException();
            byte[] digest = new byte[32];
            in.readFully(digest);
            byte[] payload = new byte[length];
            in.readFully(payload);
            if (in.read() != -1 || !MessageDigest.isEqual(digest, hash(payload))) throw new DamagedPayload();
            return new String(payload, StandardCharsets.UTF_8);
        }
    }

    private static byte[] hash(byte[] bytes) {
        try {
            return MessageDigest.getInstance("SHA-256").digest(bytes);
        } catch (NoSuchAlgorithmException missing) {
            throw new IllegalStateException(missing);
        }
    }
}
