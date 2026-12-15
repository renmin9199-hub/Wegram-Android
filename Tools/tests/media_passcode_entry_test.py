"""Check car media caller validation, app lock and delayed browser replies on the host."""

import argparse
from pathlib import Path
import re
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parents[2] / "TMessagesProj/src/main/java/org/telegram"


def read(name):
    return (ROOT / (name + ".java")).read_text(encoding="utf8")


def method(source, signature):
    start = source.index(signature)
    pos = source.index("{", start)
    depth = 0
    for token in re.finditer(r'"(?:\\.|[^"\\])*"|//[^\n]*|/\*.*?\*/|[{}]', source[pos:], re.S):
        depth += (token[0] == "{") - (token[0] == "}")
        if depth == 0:
            return source[start:pos + token.end()]
    raise AssertionError(signature)


HARNESS = r'''
import java.util.*;

public class MediaEntry {
    static int checks;
    static void check(boolean value, String message) {
        checks++;
        if (!value) throw new AssertionError(message);
    }
    static class Process {
        static final int SYSTEM_UID = 1000;
        static int myUid() { return 10001; }
    }
    static class ApplicationInfo {
        static final int FLAG_SYSTEM = 1, FLAG_UPDATED_SYSTEM_APP = 128;
        int flags, uid = 12345;
    }
    static class PackageInfo {
        ApplicationInfo applicationInfo = new ApplicationInfo();
        boolean googleSigned;
    }
    static class PackageManager {
        static final int GET_SIGNATURES = 64, PERMISSION_GRANTED = 0;
        static class NameNotFoundException extends Exception {}
        boolean privileged;
        PackageInfo installed = new PackageInfo();
        PackageInfo getPackageInfo(String name, int flags) throws NameNotFoundException {
            if (installed == null) throw new NameNotFoundException();
            return installed;
        }
        int checkPermission(String permission, String name) { return privileged ? 0 : -1; }
    }
    static class Context {
        PackageManager pm = new PackageManager();
        PackageManager getPackageManager() { return pm; }
    }
    static class GoogleSignatureVerifier {
        static boolean unavailable;
        static GoogleSignatureVerifier getInstance(Context context) {
            if (unavailable) throw new NoClassDefFoundError();
            return new GoogleSignatureVerifier();
        }
        boolean isGooglePublicSignedPackage(PackageInfo info) { return info.googleSigned; }
    }
    @VALIDATOR@

    static void callers() {
        var ctx = new Context();
        String car = "com.google.android.projection.gearhead";
        check(PackageValidator.isKnownCaller(ctx, car, Process.SYSTEM_UID), "system");
        check(PackageValidator.isKnownCaller(ctx, "self", Process.myUid()), "self");
        check(!PackageValidator.isKnownCaller(ctx, car, 12345), "name alone");
        ctx.pm.installed.googleSigned = true;
        check(PackageValidator.isKnownCaller(ctx, car, 12345), "trusted Auto");
        check(!PackageValidator.isKnownCaller(ctx, car, 12346), "UID mismatch");
        check(!PackageValidator.isKnownCaller(ctx, "com.google.android.mediasimulator", 12345), "simulator");
        check(!PackageValidator.isKnownCaller(ctx, "com.google.android.car.kitchensink", 12345), "sample app");
        GoogleSignatureVerifier.unavailable = true;
        check(!PackageValidator.isKnownCaller(ctx, car, 12345), "missing verifier");
        ctx.pm.installed.googleSigned = false;
        ctx.pm.installed.applicationInfo.flags = ApplicationInfo.FLAG_UPDATED_SYSTEM_APP;
        check(PackageValidator.isKnownCaller(ctx, "com.android.car.media", 12345), "OEM automotive");
        ctx.pm.installed.applicationInfo.flags = 0;
        ctx.pm.privileged = true;
        check(PackageValidator.isKnownCaller(ctx, "privileged", 12345), "existing media permission");
        check(!PackageValidator.isKnownCaller(ctx, "privileged", 67890), "wrong privilege owner");
        ctx.pm.installed = null;
        check(!PackageValidator.isKnownCaller(ctx, car, 12345), "missing app");
    }

    static class SharedConfig {
        static boolean appLocked, isWaitingForPasscodeEnter;
        static String passcodeHash = "set";
        static int autoLockIn, lastPauseTime;
    }
    static class SystemClock { static long elapsedRealtime() { return 120000; } }
    static class AndroidUtilities { static boolean needShowPasscode() { return backgroundLock; } }
    static boolean backgroundLock;
    @WEAR_LOCK@
    static class MediaBrowser { static class MediaItem {} }
    static class Session {
        boolean queue=true, title=true, metadata=true;
        void setQueue(Object value) { queue = value != null; }
        void setQueueTitle(Object value) { title = value != null; }
        void setMetadata(Object value) { metadata = value != null; }
    }
    static class Loads extends LinkedHashMap<Long, ArrayList<Runnable>> {
        ArrayList<Runnable> valueAt(int i) { return new ArrayList<>(values()).get(i); }
    }
    final Session session = new Session();
    boolean chatsLoaded, loadingChats;
    long browseGeneration;
    final List<PendingBrowseRequest> pendingBrowseRequests = new ArrayList<>();
    final Loads pendingMusicLoads = new Loads();
    final Map<Long, Object> musicObjects = new HashMap<>();
    void loadChats() { loadingChats = true; }
    void loadMusicForDialog(long did, Runnable done) {
        pendingMusicLoads.computeIfAbsent(did, k -> new ArrayList<>()).add(done);
    }
    long getDialogIdFromMediaId(String parent) { return parent.equals("chat") ? 23L : 0L; }
    List<MediaBrowser.MediaItem> loadChildrenSync(String parentMediaId) {
        @CONTENT_GATE@
        return List.of(new MediaBrowser.MediaItem());
    }
    @MEDIA_METHODS@
    void exercise() {
        List<Integer> responses = new ArrayList<>();
        BrowseChildrenCallback record = items -> responses.add(items.size());
        SharedConfig.isWaitingForPasscodeEnter = true;
        check(locked() && isPasscodeLocked(), "unlock pending");
        loadBrowseChildren("root", record);
        check(!loadingChats && responses.equals(List.of(0)), "no browse on lock screen");
        SharedConfig.isWaitingForPasscodeEnter = false;
        SharedConfig.lastPauseTime = 100;
        SharedConfig.autoLockIn = 20;
        check(isPasscodeLocked(), "background lock timeout");
        SharedConfig.lastPauseTime = 0;
        backgroundLock = true;
        check(locked(), "Wear rejects while passcode is due");
        backgroundLock = false;
        check(!isPasscodeLocked() && !locked(), "unlocked");
        loadBrowseChildren("root", record);
        check(loadingChats, "pending chat read");
        SharedConfig.appLocked = true;
        invalidateBrowseRequests();
        check(!loadingChats && pendingBrowseRequests.isEmpty() && responses.equals(List.of(0,0)),
                "detached chat request completed empty");
        check(!session.queue && !session.title && !session.metadata, "lock clears media session");
        SharedConfig.appLocked = false;
        chatsLoaded = true;
        loadBrowseChildren("root", record);
        loadBrowseChildren("chat", record);
        SharedConfig.appLocked = true;
        pendingMusicLoads.remove(23L).get(0).run();
        check(responses.equals(List.of(0,0,1,0)), "lock while songs load");
        SharedConfig.appLocked = false;
        loadBrowseChildren("chat", record);
        invalidateBrowseRequests();
        check(pendingMusicLoads.isEmpty() && responses.equals(List.of(0,0,1,0,0)), "switch completes empty");
    }
    public static void main(String[] args) {
        callers();
        new MediaEntry().exercise();
        System.out.println("PASS " + checks + " media caller, passcode and deferred response checks");
    }
}
'''


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--jdk", type=Path, required=True)
    jdk = parser.parse_args().jdk.resolve()
    media = read("messenger/TelegramMediaSession")
    source = HARNESS.replace("@VALIDATOR@", "static " + method(read("messenger/PackageValidator"),
                                                               "public final class PackageValidator"))
    source = source.replace("@MEDIA_METHODS@", "\n".join(method(media, signature) for signature in (
        "private static final class PendingBrowseRequest", "public interface BrowseChildrenCallback",
        "public void loadBrowseChildren(", "public boolean isPasscodeLocked()", "private void invalidateBrowseRequests()")))
    content = method(media, "private List<MediaBrowser.MediaItem> loadChildrenSync(")
    source = source.replace("@CONTENT_GATE@", content.split("{", 1)[1].split("List<MediaBrowser.MediaItem> mediaItems", 1)[0])
    wear = read("ui/WearAuthSheet")
    source = source.replace("@WEAR_LOCK@", method(wear, "private static boolean locked()"))
    assert "PendingIntent.FLAG_IMMUTABLE" in media and "PendingIntent.FLAG_MUTABLE" not in media
    assert "isPasscodeLocked()" in method(media, "public void onPlayFromMediaId(")
    assert "isPasscodeLocked()" in method(media, "public void onPlayFromSearch(")
    assert "result.sendResult(java.util.Collections.emptyList())" in read("messenger/MusicBrowserService")
    share = method(read("ui/ShareActivity"), "protected void onCreate(")
    for gate in ("SharedConfig.appLocked", "SharedConfig.isWaitingForPasscodeEnter", "AndroidUtilities.needShowPasscode()"):
        assert share.index(gate) < share.index("getSharedPreferences(")
    assert wear.index("if (locked()) return;", wear.index("void onOfferReceived(")) < wear.index("new AuthSession(sid")
    assert wear.index("if (locked()", wear.index("pendingAuth[0] = ConnectionsManager")) < wear.index("final String tgWebAuthToken")
    launch = read("ui/LaunchActivity")
    assert "TelegramMediaSession.onAppLocked();" in launch and "WearAuthSheet.onAppLocked();" in launch
    with tempfile.TemporaryDirectory(prefix="wg-media-lock-") as folder:
        harness = Path(folder) / "MediaEntry.java"
        harness.write_text(source, encoding="utf8")
        subprocess.run([jdk / "bin/java", "-Dfile.encoding=UTF-8", harness], cwd=folder, check=True, timeout=45)


if __name__ == "__main__":
    main()
