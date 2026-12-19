// SPDX-License-Identifier: GPL-2.0-or-later
package org.telegram.messenger;

import android.content.res.AssetManager;
import android.graphics.Bitmap;
import android.os.Looper;
import android.util.AtomicFile;

import org.telegram.ui.ActionBar.Theme;
import org.telegram.ui.ActionBar.ThemeBind;
import org.telegram.ui.LaunchActivity;

import java.io.DataInputStream;
import java.io.DataOutputStream;
import java.io.File;
import java.io.FileInputStream;
import java.io.FileOutputStream;
import java.io.IOException;
import java.io.InputStream;
import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.security.NoSuchAlgorithmException;
import java.util.LinkedHashMap;
import java.util.Map;

/** A local override belongs to a login owner and a stable theme key, never a slot or translated label. */
public final class WegramListBackgrounds {
    private static final String PHOTO = "local-list:";
    private static final Object filesLock = new Object();
    private record Key(long owner, String name) {}

    // Only keys and the small, atomic .bg header are cached. Null records a missing override.
    private static final Map<Key, String> metadata = new LinkedHashMap<>(32, .75f, true) {
        @Override protected boolean removeEldestEntry(Map.Entry<Key, String> eldest) {
            return size() > 256;
        }
    };
    private static volatile Entry activeEntry;
    private static long revision;

    private WegramListBackgrounds() {}

    private static String themeKey(Theme.ThemeInfo theme) {
        if (theme.pathToFile == null) return "builtin:" + theme.getKey();
        if (theme.info == null) return "local:" + new File(theme.pathToFile).getName();
        return "file:" + theme.getKey();
    }

    private static String legacyKey(Theme.ThemeInfo theme) {
        return theme.pathToFile != null && theme.info == null ? "file:" + theme.getKey() : null;
    }

    private static final class Entry {
        final LocalAccountSession session;
        final Theme.ThemeInfo theme;
        final Key key;
        final String legacy;
        Theme.WegramPageBackground override;

        Entry(LocalAccountSession session, Theme.ThemeInfo theme) {
            this.session = session;
            this.theme = theme;
            key = new Key(session.owner(), themeKey(theme));
            legacy = legacyKey(theme);
        }

        boolean matches(int account, Theme.ThemeInfo activeTheme) {
            return theme == activeTheme && session.account() == account
                    && session.generation() == UserConfig.getInstance(account).getSessionGeneration();
        }

        boolean canCommit() {
            return session.account() == UserConfig.selectedAccount && session.isCurrent()
                    && key.name.equals(themeKey(theme));
        }

        boolean active() {
            return theme == Theme.getActiveTheme() && canCommit();
        }

        File file(String name) {
            return new File(directory(key.owner), fileName(name));
        }
    }

    private static File directory(long owner) {
        return new File(ApplicationLoader.applicationContext.getNoBackupFilesDir(), "wegram-list-" + owner);
    }

    private static String fileName(String key) {
        try {
            byte[] digest = MessageDigest.getInstance("SHA-256").digest(key.getBytes(StandardCharsets.UTF_8));
            return Utilities.bytesToHex(digest) + ".bg";
        } catch (NoSuchAlgorithmException impossible) {
            throw new AssertionError(impossible);
        }
    }

    // On older Android versions AtomicFile preserves the last committed value in .bak during a write.
    // A plain read never touches an in-progress .new file or waits on the JPEG encoder's lock.
    private static File committed(File file) {
        File backup = new File(file + ".bak");
        return backup.isFile() ? backup : file;
    }

    // The existing UTF header doubles as the on-disk index. Photo = empty, presets = ASCII theme keys.
    private static String readSelection(Entry entry) {
        File file = committed(entry.file(entry.key.name));
        boolean legacy = entry.legacy != null && !file.exists();
        if (legacy) file = committed(entry.file(entry.legacy));
        if (!file.isFile()) return null;
        try (DataInputStream stream = new DataInputStream(new FileInputStream(file))) {
            int length = stream.readUnsignedShort();
            if (length > 128 || (length == 0 && stream.read() < 0)) return null;
            byte[] encoded = new byte[length];
            stream.readFully(encoded);
            if (legacy) Utilities.themeQueue.postRunnable(() -> migrate(entry));
            return new String(encoded, StandardCharsets.UTF_8);
        } catch (IOException | RuntimeException missing) {
            return null;
        }
    }

    private static void migrate(Entry entry) {
        synchronized (filesLock) {
            File target = entry.file(entry.key.name);
            File old = entry.file(entry.legacy);
            if (!committed(target).exists() && committed(old).renameTo(target)) {
                new AtomicFile(old).delete();
            }
        }
    }

    // Hot draws only check the current session. A cold activation selects the target before decoding.
    public static Theme.WegramPageBackground resolve(Theme.ThemeInfo theme, Theme.WegramPageBackground fallback) {
        int account = UserConfig.selectedAccount;
        Entry entry = activeEntry;
        if (entry == null || !entry.matches(account, theme)) {
            if (ApplicationLoader.applicationContext == null || Looper.myLooper() != Looper.getMainLooper()) return fallback;
            LocalAccountSession session = LocalAccountSession.capture(account);
            if (!session.isCurrent()) return fallback;
            entry = new Entry(session, theme);
            synchronized (metadata) {
                if (!metadata.containsKey(entry.key)) metadata.put(entry.key, readSelection(entry));
                publish(entry, metadata.get(entry.key));
            }
        }
        return entry.override == null ? fallback : entry.override;
    }

    public static boolean hasOverride(Theme.ThemeInfo theme) {
        return theme != null && theme == Theme.getActiveTheme() && resolve(theme, null) != null;
    }

    public static boolean isPhoto(String asset) {
        return asset != null && asset.startsWith(PHOTO);
    }

    public static InputStream open(AssetManager assets, String name) throws IOException {
        if (!isPhoto(name)) return assets.open(name);
        synchronized (filesLock) {
            Entry entry = activeEntry;
            if (entry == null || entry.override == null || !name.equals(entry.override.asset())
                    || !entry.active()) throw new IOException("Expired list photo");
            File file = entry.file(entry.key.name);
            if (entry.legacy != null && !committed(file).exists()) file = entry.file(entry.legacy);
            DataInputStream stream = new DataInputStream(new AtomicFile(file).openRead());
            try {
                if (!stream.readUTF().isEmpty()) throw new IOException("Not a photo");
                return stream;
            } catch (IOException | RuntimeException e) {
                stream.close();
                throw e;
            }
        }
    }

    private static boolean allowed(Entry entry, Theme.ThemeInfo preset) {
        return preset != null && preset.isDark() == entry.theme.isDark()
                && Theme.getBuiltInPageBackground(preset) != null
                && !Theme.getBuiltInPageBackground(preset).equals(Theme.getBuiltInPageBackground(entry.theme));
    }

    private static void publish(Entry entry, String selected) {
        if (selected != null && selected.isEmpty()) {
            entry.override = new Theme.WegramPageBackground(PHOTO + (++revision), Theme.getColor(Theme.key_windowBackgroundGray));
        } else if (selected != null) {
            Theme.ThemeInfo preset = Theme.getTheme(selected);
            if (allowed(entry, preset)) entry.override = Theme.getBuiltInPageBackground(preset);
        }
        activeEntry = entry;
    }

    /** Takes ownership of the submitted photo, including rejected or failed writes. */
    public static void save(LocalAccountSession session, Theme.ThemeInfo theme, Theme.ThemeInfo preset,
                            Bitmap photo, Utilities.Callback<Boolean> done) {
        Entry entry = new Entry(session, theme);
        if (!entry.active() || (preset != null && (photo != null || !allowed(entry, preset)))) {
            if (photo != null) photo.recycle();
            done.run(false);
            return;
        }
        // Only the explicit Reset action supplies neither a photo nor a preset.
        String selected = photo != null ? "" : preset != null ? preset.getKey() : null;
        if (!Utilities.themeQueue.postRunnable(() -> {
            boolean success;
            try {
                synchronized (filesLock) {
                    // A theme change after Apply must not cancel a write to the captured owner and key.
                    success = entry.canCommit() && write(entry, selected, photo);
                    if (success) {
                        if (entry.legacy != null) new AtomicFile(entry.file(entry.legacy)).delete();
                        synchronized (metadata) {
                            metadata.put(entry.key, selected);
                            if (activeEntry != null && activeEntry.key.equals(entry.key)) activeEntry = null;
                        }
                    }
                }
            } catch (IOException | RuntimeException | OutOfMemoryError error) {
                success = false;
            } finally {
                if (photo != null) photo.recycle();
            }
            final boolean written = success;
            AndroidUtilities.runOnUIThread(() -> {
                // Resolve from the latest commit, never republish a stale selection from this callback.
                if (written && entry.active()) {
                    ThemeBind.updateAll();
                    if (LaunchActivity.instance != null) LaunchActivity.instance.notifyThemeColorsChanged();
                }
                done.run(written);
            });
        })) {
            if (photo != null) photo.recycle();
            done.run(false);
        }
    }

    private static boolean write(Entry entry, String selected, Bitmap photo) throws IOException {
        File file = entry.file(entry.key.name);
        AtomicFile target = new AtomicFile(file);
        if (selected == null) {
            target.delete();
            return !file.exists();
        }
        FileOutputStream stream = target.startWrite();
        try {
            DataOutputStream output = new DataOutputStream(stream);
            output.writeUTF(selected);
            if (photo != null) {
                if (!photo.compress(Bitmap.CompressFormat.JPEG, 90, output)) throw new IOException("List photo encoding failed");
            }
            output.flush();
            stream.getFD().sync();
            if (!entry.canCommit()) return false;
            target.finishWrite(stream);
            stream = null;
            return true;
        } finally {
            if (stream != null) target.failWrite(stream);
        }
    }

    private static void evictTheme(String key) {
        synchronized (metadata) {
            metadata.keySet().removeIf(id -> id.name.equals(key));
            if (activeEntry != null && activeEntry.key.name.equals(key)) activeEntry = null;
        }
    }

    public static void forgetTheme(Theme.ThemeInfo theme) {
        String key = themeKey(theme);
        String oldKey = legacyKey(theme);
        evictTheme(key);
        Utilities.themeQueue.postRunnable(() -> {
            synchronized (filesLock) {
                File root = ApplicationLoader.applicationContext.getNoBackupFilesDir();
                File[] dirs = root.listFiles(f -> f.isDirectory() && f.getName().matches("wegram-list-[1-9][0-9]*"));
                if (dirs != null) {
                    String name = fileName(key);
                    String oldName = oldKey == null ? null : fileName(oldKey);
                    for (File dir : dirs) {
                        new AtomicFile(new File(dir, name)).delete();
                        if (oldName != null) new AtomicFile(new File(dir, oldName)).delete();
                    }
                }
                evictTheme(key);
            }
        });
    }

    static boolean clearDeletedOwner(long owner) {
        if (owner <= 0) return false;
        synchronized (filesLock) {
            try {
                File dir = directory(owner);
                if (!dir.exists()) return true;
                File[] files = dir.listFiles();
                if (files == null) return false;
                for (File file : files) if (!file.delete() && file.exists()) return false;
                return dir.delete() || !dir.exists();
            } finally {
                synchronized (metadata) {
                    metadata.keySet().removeIf(id -> id.owner == owner);
                    if (activeEntry != null && activeEntry.key.owner == owner) activeEntry = null;
                }
            }
        }
    }
}
