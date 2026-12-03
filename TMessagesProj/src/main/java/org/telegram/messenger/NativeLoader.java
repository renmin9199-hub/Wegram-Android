/*
 * This is the source code of Telegram for Android v. 1.3.x.
 * It is licensed under GNU GPL v. 2 or later.
 * You should have received a copy of the license in this archive (see LICENSE).
 *
 * Copyright Nikolai Kudashov, 2013-2018.
 */

package org.telegram.messenger;

import android.annotation.SuppressLint;
import android.content.Context;
import android.os.Build;

import java.io.File;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.util.zip.ZipEntry;
import java.util.zip.ZipFile;

public class NativeLoader {

    private final static int LIB_VERSION = 49;
    private final static String LIB_NAME = "tmessages." + LIB_VERSION;
    private final static String LIB_SO_NAME = "lib" + LIB_NAME + ".so";
    private final static String FALLBACK_LIB_SO_NAME = "lib" + LIB_NAME + "loc.so";

    private static volatile boolean nativeLoaded = false;

    private static void extractFromApk(Context context, File destination, String folder) throws IOException {
        final String entryName = "lib/" + folder + "/" + LIB_SO_NAME;
        try (ZipFile apk = new ZipFile(context.getApplicationInfo().sourceDir)) {
            final ZipEntry entry = apk.getEntry(entryName);
            if (entry == null) {
                throw new IOException("Native library missing from APK: " + entryName);
            }
            final File temporary = File.createTempFile(LIB_NAME, ".so", destination.getParentFile());
            try {
                try (InputStream input = apk.getInputStream(entry); FileOutputStream output = new FileOutputStream(temporary)) {
                    // Write through the open descriptor while keeping the extracted file read-only.
                    if (!temporary.setReadOnly()) {
                        throw new IOException("Could not mark extracted native library read-only: " + temporary);
                    }
                    final byte[] buffer = new byte[8192];
                    int length;
                    while ((length = input.read(buffer)) != -1) {
                        output.write(buffer, 0, length);
                    }
                }
                if (!temporary.renameTo(destination)) {
                    throw new IOException("Could not install extracted native library: " + destination);
                }
            } finally {
                temporary.delete();
            }
        }
    }

    private static void recordLoadFailure(Throwable primaryFailure, Throwable failure) {
        if (primaryFailure != failure) {
            primaryFailure.addSuppressed(failure);
        }
        FileLog.e(failure);
    }

    /** Returns the load failure and its retry errors if no attempt succeeded. */
    @SuppressLint("UnsafeDynamicallyLoadedCode")
    public static synchronized Throwable initNativeLibs(Context context) {
        if (nativeLoaded) {
            return null;
        }

        final Throwable primaryFailure;
        try {
            System.loadLibrary(LIB_NAME);
            nativeLoaded = true;
            return null;
        } catch (UnsatisfiedLinkError | SecurityException e) {
            primaryFailure = e;
            FileLog.e(e);
        }

        try {
            final File directory = new File(context.getFilesDir(), "lib");
            directory.mkdirs();
            final File fallback = new File(directory, FALLBACK_LIB_SO_NAME);
            if (fallback.isFile()) {
                try {
                    if (!fallback.setReadOnly()) {
                        throw new IOException("Could not mark cached native library read-only: " + fallback);
                    }
                    System.load(fallback.getAbsolutePath());
                    nativeLoaded = true;
                    return null;
                } catch (IOException | UnsatisfiedLinkError | SecurityException e) {
                    recordLoadFailure(primaryFailure, e);
                    fallback.delete();
                }
            }
            extractFromApk(context, fallback, getAbiFolder());
            try {
                System.load(fallback.getAbsolutePath());
            } catch (UnsatisfiedLinkError | SecurityException e) {
                fallback.delete();
                throw e;
            }
            nativeLoaded = true;
            return null;
        } catch (IOException | UnsatisfiedLinkError | SecurityException e) {
            recordLoadFailure(primaryFailure, e);
        }

        try {
            System.loadLibrary(LIB_NAME);
            nativeLoaded = true;
            return null;
        } catch (UnsatisfiedLinkError | SecurityException e) {
            recordLoadFailure(primaryFailure, e);
            return primaryFailure;
        }
    }

    public static String getAbiFolder() {
        String folder;
        try {
            String str = Build.CPU_ABI;
            if (Build.CPU_ABI.equalsIgnoreCase("x86_64")) {
                folder = "x86_64";
            } else if (Build.CPU_ABI.equalsIgnoreCase("arm64-v8a")) {
                folder = "arm64-v8a";
            } else if (Build.CPU_ABI.equalsIgnoreCase("armeabi-v7a")) {
                folder = "armeabi-v7a";
            } else if (Build.CPU_ABI.equalsIgnoreCase("armeabi")) {
                folder = "armeabi";
            } else if (Build.CPU_ABI.equalsIgnoreCase("x86")) {
                folder = "x86";
            } else if (Build.CPU_ABI.equalsIgnoreCase("mips")) {
                folder = "mips";
            } else {
                folder = "armeabi";
                if (BuildVars.LOGS_ENABLED) {
                    FileLog.e("Unsupported arch: " + Build.CPU_ABI);
                }
            }
        } catch (Exception e) {
            FileLog.e(e);
            folder = "armeabi";
        }

        String javaArch = System.getProperty("os.arch");
        if (javaArch != null && javaArch.contains("686")) {
            folder = "x86";
        }
        return folder;
    }

    public static boolean loaded() {
        return nativeLoaded;
    }
    //public static native void crash();
}
