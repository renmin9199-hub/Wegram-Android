"""Exercise one-time cleanup of retired forward-error preferences on a host JVM."""

from argparse import ArgumentParser
from pathlib import Path
import subprocess
from tempfile import TemporaryDirectory


REPO = Path(__file__).resolve().parents[2]
PACKAGE = "org/telegram/messenger"
FILES = {
    "android/content/pm/ApplicationInfo.java": r"""package android.content.pm;
public class ApplicationInfo { public String dataDir; }
""",
    "android/os/Build.java": r"""package android.os;
public class Build {
    public static class VERSION { public static int SDK_INT; }
    public static class VERSION_CODES { public static final int N = 24; }
}
""",
    "android/content/SharedPreferences.java": r"""package android.content;
public class SharedPreferences {
    public boolean done, clearSucceeded, failCommit;
    public boolean getBoolean(String key, boolean fallback) { return done || fallback; }
    public Editor edit() { return new Editor(); }
    public class Editor {
        private boolean cleared, markDone;
        public Editor clear() { cleared = true; return this; }
        public Editor putBoolean(String key, boolean value) { markDone = value; return this; }
        public boolean commit() {
            if (failCommit) return false;
            if (cleared) clearSucceeded = true;
            if (markDone) done = true;
            return true;
        }
        public void apply() { commit(); }
    }
}
""",
    "android/content/Context.java": r"""package android.content;
import android.content.pm.ApplicationInfo;
import java.io.File;
import java.util.*;
public class Context {
    public static final int MODE_PRIVATE = 0;
    private final ApplicationInfo app = new ApplicationInfo();
    public final File preferences;
    public final Map<String, Integer> deletions = new HashMap<>();
    private final Map<String, SharedPreferences> loaded = new HashMap<>();
    public String rejectDeletion;
    public Context(String dataDir) {
        app.dataDir = dataDir;
        preferences = new File(dataDir, "shared_prefs");
    }
    public ApplicationInfo getApplicationInfo() { return app; }
    public SharedPreferences getSharedPreferences(String name, int flags) {
        return loaded.computeIfAbsent(name, key -> new SharedPreferences());
    }
    public boolean deleteSharedPreferences(String name) {
        deletions.merge(name, 1, Integer::sum);
        if (name.equals(rejectDeletion)) return false;
        loaded.remove(name);
        return (!new File(preferences, name + ".xml").exists() || new File(preferences, name + ".xml").delete())
             && (!new File(preferences, name + ".xml.bak").exists() || new File(preferences, name + ".xml.bak").delete());
    }
}
""",
    f"{PACKAGE}/WegramLocal.java": r"""package org.telegram.messenger;
import android.content.*;
class WegramLocal {
    static Context context;
    static SharedPreferences settings(String section, long user) {
        return context.getSharedPreferences("wegram_" + section + "_" + user, Context.MODE_PRIVATE);
    }
    static boolean commitDeletion(SharedPreferences prefs, SharedPreferences.Editor edit) { return edit.commit(); }
}
""",
    f"{PACKAGE}/FileLog.java": r"""package org.telegram.messenger;
class FileLog { static void e(String message) {} }
""",
    f"{PACKAGE}/LegacyForwardErrorsTest.java": r"""package org.telegram.messenger;
import android.content.Context;
import android.os.Build;
import java.io.File;
import java.nio.file.*;
class LegacyForwardErrorsTest {
    private static Context make(Path root, String name) throws Exception {
        Path app = Files.createDirectory(root.resolve(name));
        Context context = new Context(app.toString());
        Files.createDirectory(context.preferences.toPath());
        WegramLocal.context = context;
        return context;
    }
    private static boolean complete() { return WegramLocal.settings("migrations", 0).done; }
    private static void expect(boolean result, String description) {
        if (!result) throw new AssertionError(description);
    }
    private static File prefs(Context ctx, String name) throws Exception {
        return Files.writeString(ctx.preferences.toPath().resolve(name), "legacy entry").toFile();
    }
    public static void main(String[] args) throws Exception {
        Path root = Path.of(args[0]);
        Build.VERSION.SDK_INT = 24;
        Context modern = make(root, "modern");
        var account = prefs(modern, "wegram_forward_errors_42.xml");
        var accountBackup = prefs(modern, "wegram_forward_errors_42.xml.bak");
        var loggedOut = prefs(modern, "wegram_forward_errors_9007199254740997.xml.bak");
        var malformed = prefs(modern, "wegram_forward_errors_0.xml");
        var unrelated = prefs(modern, "wegram_targets_42.xml");
        var newer = prefs(modern, "wegram_forward_errors_next_42.xml");
        modern.rejectDeletion = "wegram_forward_errors_42";
        LegacyForwardErrors.cleanup(modern);
        expect(!complete() && account.exists(), "a failed deletion must remain retryable");
        expect(!loggedOut.exists() && !malformed.exists(), "include backup-only and malformed legacy data");
        expect(modern.deletions.get("wegram_forward_errors_42") == 1, "both files represent one owner preference");
        modern.rejectDeletion = null;
        LegacyForwardErrors.cleanup(modern);
        expect(complete() && !account.exists() && !accountBackup.exists(), "retry removes primary and backup");
        expect(unrelated.exists() && newer.exists(), "unrelated preference namespaces are preserved");
        var createdAfterCompletion = prefs(modern, "wegram_forward_errors_42.xml");
        LegacyForwardErrors.cleanup(modern);
        expect(createdAfterCompletion.exists(), "completed migration does not delete on future startups");

        Build.VERSION.SDK_INT = 23;
        Context older = make(root, "older");
        prefs(older, "wegram_forward_errors_123.xml");
        var oldPreferences = WegramLocal.settings("forward_errors", 123);
        oldPreferences.failCommit = true;
        LegacyForwardErrors.cleanup(older);
        expect(!complete() && !oldPreferences.clearSucceeded, "API 23 waits for a durable clear");
        oldPreferences.failCommit = false;
        LegacyForwardErrors.cleanup(older);
        expect(complete() && oldPreferences.clearSucceeded && older.deletions.isEmpty(), "API 23 uses checked preference clear");

        Context unavailable = new Context(Files.createDirectory(root.resolve("unavailable")).toString());
        WegramLocal.context = unavailable;
        Files.writeString(unavailable.preferences.toPath(), "not a directory");
        LegacyForwardErrors.cleanup(unavailable);
        expect(!complete(), "a failed directory listing does not mark completion");
        System.out.println("PASS retired forward-error cleanup, account namespaces, backup handling, retry and API 23 fallback.");
    }
}
""",
}


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--jdk", type=Path, required=True)
    jdk = parser.parse_args().jdk.resolve()
    production = REPO / f"TMessagesProj/src/main/java/{PACKAGE}/LegacyForwardErrors.java"
    with TemporaryDirectory(prefix="wegram-forward-errors-") as scratch:
        root = Path(scratch)
        for relative, contents in FILES.items():
            target = root / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(contents, encoding="utf-8")
        classes = root / "classes"
        classes.mkdir()
        suffix = ".exe" if (jdk / "bin/javac.exe").is_file() else ""
        subprocess.run([jdk / f"bin/javac{suffix}", "-encoding", "UTF-8", "-d", classes,
                        production, *root.rglob("*.java")], check=True)
        subprocess.run([jdk / f"bin/java{suffix}", "-cp", classes,
                        "org.telegram.messenger.LegacyForwardErrorsTest", root], check=True)


if __name__ == "__main__":
    main()
