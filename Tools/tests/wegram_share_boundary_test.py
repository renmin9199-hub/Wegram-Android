#!/usr/bin/env python3
"""Run the production sharing, contact and APK guards against small host-side Android doubles."""

import argparse
import subprocess
import tempfile
from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]
JAVA = ROOT / 'TMessagesProj/src/main/java/org/telegram'


def method(src, signature):
    begin = src.index(signature)
    return src[begin:src.index('\n    }', begin) + 6]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--javac', default='javac')
    parser.add_argument('--java', default='java')
    args = parser.parse_args()
    utils = (JAVA / 'messenger/AndroidUtilities.java').read_text(encoding='utf-8')
    launch = (JAVA / 'ui/LaunchActivity.java').read_text(encoding='utf-8')
    router = (JAVA / 'messenger/PushAccountRouter.java').read_text(encoding='utf-8')
    upload = (JAVA / 'messenger/FileUploadOperation.java').read_text(encoding='utf-8')
    native = (ROOT / 'TMessagesProj/jni/utilities.cpp').read_text(encoding='utf-8')
    assert 'std::to_string(fd)' in native and 'result < PATH_MAX' in native
    media = (JAVA / 'messenger/MediaController.java').read_text(encoding='utf-8')
    assert 'AndroidUtilities.isSafeMediaFile(stream.getFD())' in upload
    assert 'totalFileSize = stream.length();' in upload
    assert 'getInt$' not in media and media.count('checkedMediaChannel(inputStream)') == 2
    assert 'isSafeMediaFile(input.getFD())' in method(media, 'private static FileChannel checkedMediaChannel(')
    assert launch.count('AndroidUtilities.isUnsafeShareUri(') >= 4
    assert 'privateFilePath(' in method(utils, 'public static String getDataColumn(')
    assert 'isContactDataUri(data)' in launch and 'ContactsController.getSystemAccountType().equals(' in launch
    assert 'NotificationAccountIdentity.isCurrent(verified, account)' in launch
    assert 'AlertsCreator.createCallDialogAlert(' in launch
    assert 'confirmContactCall(intentAccount[0], push_user_id, videoCallUser)' in launch
    assert 'matchesMessageAccount(accountUserID, UserConfig.getInstance(intentAccount[0])' in launch
    assert 'new VoIPPendingCall(' not in launch
    assert 'return openForView(' in method(utils, 'public static boolean openForView(TLObject ')
    assert 'restrictPackageInstall(' in method(utils, 'public static boolean openForView(File ')
    assert 'restrictPackageInstall(' in method(utils, 'public static void openDocument(')
    guards = utils[utils.index('public static boolean isInternalUri(Uri uri)'):
                   utils.index('@SuppressLint', utils.index('private static boolean privateFilePath('))]
    guards += method(media, 'public static File createFileInCache(').replace('AndroidUtilities.', '')
    guards += method(media, 'public static String copyFileToCache(Uri uri, String ext, long').replace('AndroidUtilities.', '')
    guards += method(launch, 'private static boolean isContactDataUri(')
    guards += method(launch, 'private static boolean matchesMessageAccount(')
    guards += method(utils, 'private static boolean restrictPackageInstall(')
    guards += 'static class PushAccountRouter {' + method(router, 'public static long parseUserId(') + '}'
    with tempfile.TemporaryDirectory() as folder:
        fixture = Path(folder) / 'ShareChecks.java'
        fixture.write_text(JAVA_TEST.replace('/* guards */', guards), encoding='utf-8')
        subprocess.run([args.javac, '-encoding', 'UTF-8', '-d', folder, str(fixture)], check=True, timeout=60)
        subprocess.run([args.java, '-cp', folder, 'ShareChecks'], cwd=folder, check=True, timeout=30)


JAVA_TEST = r'''
import java.io.*;
import java.util.*;
import java.util.regex.Pattern;

class ShareChecks {
    // Keep simulated Android paths independent of the host filesystem and drive letters.
    record File(String getPath) {
        File(String parent, String name) { this(parent + "/" + name); }
        File(File parent, String name) { this(parent.getPath() + "/" + name); }
        String getAbsolutePath() { return getPath.startsWith("/") ? getPath : "/fixture/" + getPath; }
        String getCanonicalPath() throws IOException { return java.net.URI.create(getAbsolutePath()).normalize().getPath(); }
        File getCanonicalFile() throws IOException { return new File(getCanonicalPath()); }
        File getParentFile() { return new File(getPath.substring(0, getPath.lastIndexOf('/'))); }
        String getName() { return getPath.substring(getPath.lastIndexOf('/') + 1); }
        // Only the simulated sharing directory is backed by files in the test's temporary folder.
        java.io.File local() { return new java.io.File("sharing", getName()); }
        void mkdirs() { new java.io.File("sharing").mkdirs(); }
        boolean exists() { return local().exists(); }
        boolean createNewFile() throws IOException { return local().createNewFile(); }
        boolean delete() { return local().delete(); }
    }
    static class FileOutputStream extends java.io.FileOutputStream {
        FileOutputStream(File file) throws IOException { super(file.local()); }
    }
    static class Context {
        final String dataDir = new File("private").getAbsolutePath();
        Context getApplicationInfo() { return this; }
        String getPackageName() { return "test.app"; }
        File getCacheDir() { return new File(dataDir, "cache"); }
        File getFilesDir() { return new File(dataDir, "files"); }
        ContentResolver getContentResolver() { return new ContentResolver(); }
    }
    static class ApplicationLoader { static Context applicationContext = new Context(); }
    static File getCacheDir() { return ApplicationLoader.applicationContext.getCacheDir(); }
    static File sharing = new File(getCacheDir(), "sharing");
    static File getSharingDirectory() { return sharing; }
    static class SharedConfig { static int getLastLocalId() { return 42; } static void saveConfig() {} }
    static class FileLoader { static String fixFileName(String name) { return name; } }
    static class FileLog { static void e(Exception e) { if (!(e instanceof IOException)) throw new AssertionError(e); } }
    static String getFileName(Uri uri) { return "fixture.txt"; }
    static class ErrnoException extends Exception {}
    record FileDescriptor(int mode) {}
    static class OsConstants {
        static boolean S_ISREG(int mode) { return mode == 1; }
        static boolean S_ISFIFO(int mode) { return mode == 2; }
        static boolean S_ISSOCK(int mode) { return mode == 3; }
    }
    static class Os {
        int st_mode;
        static Os fstat(FileDescriptor fd) throws ErrnoException {
            if (fd.mode() < 0) throw new ErrnoException();
            Os result = new Os();
            result.st_mode = fd.mode();
            return result;
        }
    }
    record ParcelFileDescriptor(FileDescriptor getFileDescriptor) implements AutoCloseable {
        static int duplicates;
        static ParcelFileDescriptor dup(FileDescriptor fd) throws IOException {
            duplicates++;
            return new ParcelFileDescriptor(fd);
        }
        int getFd() { return 4; }
        public void close() { duplicates--; }
    }
    static class AssetFileDescriptor implements AutoCloseable {
        final int mode;
        boolean closed;
        AssetFileDescriptor(int mode) { this.mode = mode; }
        ParcelFileDescriptor getParcelFileDescriptor() { return new ParcelFileDescriptor(new FileDescriptor(mode)); }
        InputStream createInputStream() {
            // A subrange provided by a cloud document. Do not copy adjacent bytes.
            return new ByteArrayInputStream(new byte[]{0, 1, 2, 3, 4}, 1, 3);
        }
        public void close() throws IOException {
            closed = true;
            if (ContentResolver.failClose) throw new IOException("provider disconnected");
        }
    }
    static class ContentResolver {
        static String SCHEME_FILE = "file", SCHEME_CONTENT = "content";
        static boolean failClose;
        static int mode, opens;
        static AssetFileDescriptor last;
        AssetFileDescriptor openAssetFileDescriptor(Uri uri, String access) {
            check("r".equals(access));
            opens++;
            return last = new AssetFileDescriptor(mode);
        }
    }
    static class ContactsContract { static String AUTHORITY = "com.android.contacts"; }
    static class TextUtils { static boolean isEmpty(String text) { return text == null || text.isEmpty(); } }
    static class Utilities { static String path; static String readlinkFd(int fd) { return path; } }
    record Uri(String getScheme, String getAuthority, String getPath) {
        static Uri fromFile(File f) { return new Uri("file", null, f.getAbsolutePath()); }
        List<String> getPathSegments() { return Arrays.asList(getPath.substring(1).split("/")); }
    }
    static class Theme { static class ResourcesProvider {} }
    static class Activity {
        boolean canInstall;
        Activity getPackageManager() { return this; }
        boolean canRequestPackageInstalls() { return canInstall; }
        boolean isFinishing() { return false; }
        boolean isDestroyed() { return false; }
    }
    static class AlertsCreator {
        static int permissions;
        static AlertsCreator createApkRestrictedDialog(Activity a, Theme.ResourcesProvider p) {
            ++permissions; return new AlertsCreator();
        }
        void show() {}
    }
    static class AlertDialog {
        static int blocked;
        static class Builder {
            Builder(Activity a) {}
            Builder setMessage(String s) { return this; }
            Builder setPositiveButton(String s, Object o) { return this; }
            void show() { ++blocked; }
        }
    }
    static class R { static class string { static int WgPlayApkUnavailable, OK; } }
    static String getString(int id) { return ""; }
    static class WegramTestUpdatePackage { static String APK_MIME = "application/vnd.android.package-archive"; }
    static class BuildConfig { static boolean WEGRAM_PLAY_RELEASE; }
    static class Build { static class VERSION { static int SDK_INT = 36; } static class VERSION_CODES { static int O = 26; } }
    /* guards */
    static int count;
    static void check(boolean ok) { if (!ok) throw new AssertionError("check " + count); count++; }
    static void mediaCopies() throws IOException {
        Uri document = new Uri("content", "documents.provider", "/images/1");
        Uri local = new Uri("file", null, "/public/fixture.txt");
        File staged = new File(sharing, "fixture.txt");
        FileDescriptor regular = new FileDescriptor(1);
        Utilities.path = staged.getAbsolutePath();
        check(!isInternalUri(Uri.fromFile(staged)) && isSafeMediaFile(regular));
        check(isUnsafeShareUri(Uri.fromFile(staged)));
        check(copyFileToCache(Uri.fromFile(staged), "txt", -1) == null);
        check(copyFileToCache(new Uri("content", "test.app.provider", "/1"), "txt", -1) == null);
        check(ContentResolver.opens == 0);
        File original = sharing;
        sharing = new File("/public/cache/sharing");
        check(!isSafeMediaFile(regular));
        sharing = original;
        for (String relative : List.of("sharing-other/file", "sharing/sub/file", "sharing/../other/file")) {
            Utilities.path = new File(getCacheDir(), relative).getAbsolutePath();
            check(!isSafeMediaFile(regular));
        }
        ContentResolver.mode = 1;
        for (String path : Arrays.asList(null, staged.getAbsolutePath(), new File(getCacheDir(), "photo.jpg").getPath(),
                new File(getCacheDir(), "wegram-sync/send-123.wgsnap").getPath(), new File(getCacheDir(), "other/file").getPath())) {
            Utilities.path = path;
            check(copyFileToCache(document, "txt", -1) == null && ContentResolver.last.closed && !staged.exists());
        }
        Utilities.path = "/public/fixture.txt";
        for (int mode : new int[]{-1, 0, 2, 3}) {
            ContentResolver.mode = mode;
            check(!isSafeMediaFile(new FileDescriptor(mode)));
            check(copyFileToCache(local, "txt", -1) == null && ContentResolver.last.closed);
            if (mode <= 0) check(copyFileToCache(document, "txt", -1) == null && ContentResolver.last.closed);
        }
        check(ParcelFileDescriptor.duplicates == 0);
        for (int mode : new int[]{1, 2, 3}) {
            ContentResolver.mode = mode;
            Utilities.path = mode == 1 ? local.getPath() : null;
            check(copyFileToCache(document, "txt", 2) == null && ContentResolver.last.closed && !staged.exists());
            ContentResolver.failClose = true;
            check(copyFileToCache(document, "txt", 3) == null && !staged.exists());
            ContentResolver.failClose = false;
            int before = ContentResolver.opens;
            check(staged.getPath().equals(copyFileToCache(document, "txt", 3)));
            check(ContentResolver.last.closed && ContentResolver.opens == before + 1);
            check(Arrays.equals(java.nio.file.Files.readAllBytes(staged.local().toPath()), new byte[]{1,2,3}));
            check(staged.delete());
        }
    }
    public static void main(String[] argv) throws IOException {
        mediaCopies();
        Context app = ApplicationLoader.applicationContext;
        for (String path : List.of(app.dataDir, app.dataDir + "/files/test.dat", "/data/data/test.app",
                "/data/user/0/test.app", "/data/user_de/10/test.app", "/mnt/expand/disk/user/12/test.app")) {
            check(isUnsafeShareUri(new Uri("file", null, path)));
            Utilities.path = path;
            check(isInternalUri(4));
        }
        check(!isUnsafeShareUri(new Uri("file", null, app.dataDir + "-public/photo.jpg")));
        check(!isUnsafeShareUri(new Uri("content", "documents.provider", "/images/1")));
        check(isUnsafeShareUri(new Uri("content", "test.app.provider", "/images/1")));
        check(isUnsafeShareUri(new Uri("content", "10@test.app.provider", "/images/1")));
        check(isUnsafeShareUri(null));
        check(isUnsafeShareUri(new Uri("file", "", "missing-root")));
        Utilities.path = null;
        check(isInternalUri(4));
        Utilities.path = new File("public-photo.jpg").getAbsolutePath();
        check(!isInternalUri(4));
        for (String relative : List.of("cache/wegram-sync/send-123.wgsnap", "cache/voip_logs/123.log",
                "files/test.attheme", "cache/photo.jpg")) {
            Utilities.path = new File(app.dataDir, relative).getAbsolutePath();
            check(!isInternalUri(4));
            check(isUnsafeShareUri(new Uri("file", null, Utilities.path)));
        }
        check(isContactDataUri(new Uri("content", ContactsContract.AUTHORITY, "/data/4")));
        check(!isContactDataUri(new Uri("content", "unknown.provider", "/data/4")));
        check(!isContactDataUri(new Uri("content", ContactsContract.AUTHORITY, "/contacts/4")));
        check(!isContactDataUri(new Uri("content", ContactsContract.AUTHORITY, "/data/0")));
        check(matchesMessageAccount(null, 19));
        check(matchesMessageAccount("19", 19));
        check(!matchesMessageAccount("18", 19));
        check(!matchesMessageAccount("0", 0));
        check(!matchesMessageAccount("not-an-id", 19));
        Activity a = new Activity();
        BuildConfig.WEGRAM_PLAY_RELEASE = true;
        check(!restrictPackageInstall(a, "guide.pdf", "application/pdf", null, false));
        check(restrictPackageInstall(a, "package.APK", null, null, false));
        check(restrictPackageInstall(a, "download", WegramTestUpdatePackage.APK_MIME, null, false));
        check(AlertDialog.blocked == 2 && AlertsCreator.permissions == 0);
        BuildConfig.WEGRAM_PLAY_RELEASE = false;
        check(restrictPackageInstall(a, "package.apk", null, null, false));
        check(AlertsCreator.permissions == 1);
        a.canInstall = true;
        check(!restrictPackageInstall(a, "package.apk", null, null, false));
        System.out.println("Media, share and contact boundaries: " + count + " checks passed");
    }
}
'''


if __name__ == '__main__':
    main()
