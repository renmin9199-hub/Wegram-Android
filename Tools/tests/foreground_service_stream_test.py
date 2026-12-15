"""Exercise production foreground transitions and stream dispatch with host doubles."""
from pathlib import Path
import argparse
import subprocess
import tempfile


SRC = Path(__file__).resolve().parents[2] / "TMessagesProj/src/main/java/org/telegram"


def method(source, name):
    start = source.index(name)
    pos = source.index("{", start) + 1
    depth = 1
    while depth:
        depth += (source[pos] == "{") - (source[pos] == "}")
        pos += 1
    return source[start:pos]


HARNESS = """
import java.util.concurrent.CountDownLatch;
class ForegroundCheck {
    static class Build {
        static class VERSION { static int SDK_INT = 34; }
        static class VERSION_CODES { static int O=26, S=31; }
    }
    static class Manifest { static class permission { static int CAMERA=1, RECORD_AUDIO=2; } }
    static class PackageManager { static int PERMISSION_GRANTED=0; }
    static class ServiceInfo {
        static int FOREGROUND_SERVICE_TYPE_CAMERA=1, FOREGROUND_SERVICE_TYPE_MICROPHONE=2,
                   FOREGROUND_SERVICE_TYPE_MEDIA_PLAYBACK=4, FOREGROUND_SERVICE_TYPE_MEDIA_PROJECTION=8;
    }
    static class Notification {}
    static class FileLog { static void e(Exception e, boolean... flags) {} }
    static class NotificationManager {
        int updates;
        void notify(int id, Notification notification) { ++updates; }
    }
    static class Intent {
        boolean accept;
        Intent(Intent original) {}
        Intent putExtra(String k, boolean v) { if (k.equals("accept")) accept=v; return this; }
    }
    static class Context {
        Intent seen;
        Object startForegroundService(Intent intent) {
            if (denied) throw new IllegalStateException();
            return seen=intent;
        }
        Object startService(Intent intent) { return seen=intent; }
    }
    static Intent pendingVoIP = new Intent(null);
    int ID_NOTIFICATION=1, NOTIFICATION_SERVICE=2;
    boolean foregroundServiceIsStarted, stopped;
    static boolean denied;
    int permissions=3, promotions;
    NotificationManager nm = new NotificationManager();
    Object getSystemService(int id) { return nm; }
    int checkSelfPermission(int p) { return (permissions & p) == 0 ? -1 : 0; }
    void startForeground(int id, Notification n, int... types) {
        if (denied) throw new SecurityException();
        ++promotions;
    }
    void stopForeground(boolean remove) { throw new AssertionError("unnecessary demotion"); }
    void stopSelf() { stopped=true; }
    @CALL@
    @PENDING@
    @MUSIC@

    static class FileLoadOperation {}
    static class FileLoadOperationStream {}
    static class ImageLocation { Object location; int currentSize; }
    static class TLRPC { static class Document {} }
    static class Queue extends Thread {
        boolean rejected;
        boolean postRunnable(Runnable job) {
            if (rejected) return false;
            new Thread(job).start();
            return true;
        }
    }
    Queue fileLoaderQueue = new Queue();
    FileLoadOperation loadFileInternal(Object... args) {
        if (denied) throw new IllegalStateException();
        return new FileLoadOperation();
    }
    @STREAM@
    @AWAIT@
    static void require(boolean condition) { if (!condition) throw new AssertionError(); }
    void run() {
        Notification first = new Notification();
        require(getCurrentForegroundType()==6);
        require(setCallForeground(1, first, 6));
        refreshForegroundType();
        require(promotions==1);
        denied=true;
        require(!prepareCameraForeground());
        require(!setCallForeground(2, new Notification(), 7));
        require(foregroundStarted && foregroundId==1 && foregroundNotification==first && lastForegroundType==6);
        denied=false;
        permissions=2;
        require(!prepareCameraForeground());
        permissions=3;
        require(prepareCameraForeground() && lastForegroundType==7);
        gotMediaProjection=true;
        require(refreshForegroundType() && lastForegroundType==15);
        Context ctx=new Context();
        denied=true;
        require(!startPendingCall(ctx, true) && !pendingVoIP.accept);
        denied=false;
        require(startPendingCall(ctx, false) && !ctx.seen.accept);
        require(startPendingCall(ctx, true) && ctx.seen.accept && !pendingVoIP.accept);
        denied=true;
        require(!publishPlaybackNotification(first, true) && stopped && !foregroundServiceIsStarted);
        denied=false;
        stopped=false;
        require(publishPlaybackNotification(first, true) && foregroundServiceIsStarted);
        int initial=promotions;
        require(publishPlaybackNotification(first, false) && nm.updates==1 && promotions==initial && !stopped);
        require(loadStreamFile(null,null,null,null,0,false,0,0)!=null);
        denied=true;
        require(loadStreamFile(null,null,null,null,0,false,0,0)==null);
        fileLoaderQueue.rejected=true;
        require(loadStreamFile(null,null,null,null,0,false,0,0)==null);
        System.out.println("PASS audio, camera, screen sharing, denied transitions, answer retry, playback, stream failures");
    }
    public static void main(String[] args) { new ForegroundCheck().run(); }
}
"""


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--java", default="java")
    parser.add_argument("--javac", default="javac")
    args = parser.parse_args()
    msg = SRC / "messenger"
    voip = (msg / "voip/VoIPService.java").read_text(encoding="utf8")
    pending = (msg / "voip/VoIPPreNotificationService.java").read_text(encoding="utf8")
    music = (msg / "MusicPlayerService.java").read_text(encoding="utf8")
    loader = (msg / "FileLoader.java").read_text(encoding="utf8")
    view = (SRC / "ui/Components/FragmentContextView.java").read_text(encoding="utf8")
    assert "for (int a : UserConfig.getActivatedAccounts())" in method(view, "protected void onAttachedToWindow()")
    assert "if (!startPendingCall(context, true)) return;" in pending
    assert "if (!startPendingCall(context, false)) return false;" in pending
    assert "if (loadOperation == null)" in (msg / "FileStreamLoadOperation.java").read_text(encoding="utf8")
    assert "if (loadOperation == null)" in (msg / "AnimatedFileDrawableStream.java").read_text(encoding="utf8")
    source = HARNESS.replace("@CALL@", voip[voip.index("private boolean foregroundStarted;"):voip.index("private void callFailed(String error)")])
    source = source.replace("@PENDING@", method(pending, "private static boolean startPendingCall("))
    source = source.replace("@MUSIC@", method(music, "private boolean publishPlaybackNotification("))
    source = source.replace("@STREAM@", method(loader[loader.index("protected FileLoadOperation loadStreamFile(") + 1:], "protected FileLoadOperation loadStreamFile("))
    source = source.replace("@AWAIT@", method(loader, "private void awaitFileLoadOperation("))
    with tempfile.TemporaryDirectory(prefix="wegram-service-") as folder:
        path = Path(folder) / "ForegroundCheck.java"
        path.write_text(source, encoding="utf8")
        subprocess.run([args.java, "-Dfile.encoding=UTF-8", str(path)], check=True, timeout=25)


if __name__ == "__main__":
    main()
