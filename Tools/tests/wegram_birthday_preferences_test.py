"""Test device-wide display preferences and profile ID copying with Android host doubles."""

import argparse
from pathlib import Path
import runpy
import subprocess
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2] / "TMessagesProj/src/main/java/org/telegram"

HARNESS = r"""
package org.telegram.messenger;

import android.content.Context;
import android.content.SharedPreferences;
import java.util.Map;

public final class BirthdayPreferenceHarness {
    private static final String OWN = "hide_own_birthday_prompt";
    private static final String OTHERS = "hide_others_birthday_reminder";
    private static int assertions;

    static void check(boolean valid, String description) {
        if (!valid) throw new AssertionError(description);
        assertions++;
    }

    static SharedPreferences storage(long owner) {
        return ApplicationLoader.applicationContext.getSharedPreferences("wegram_display_" + owner, 0);
    }

    static void settingsAre(boolean own, boolean others) {
        check(WegramDisplayPreferences.hideOwnBirthdayPrompt() == own, "own birthday choice");
        check(WegramDisplayPreferences.hideOthersBirthdayReminder() == others, "contacts' birthday choice");
    }

    public static void main(String[] args) {
        SharedPreferences device = storage(0);
        settingsAre(false, false);
        settingsAre(false, false);
        check(device.getAll().isEmpty() && device.edits == 0 && NotificationCenter.posts == 0,
                "reading absent defaults keeps both keys absent and posts no refresh");

        WegramDisplayPreferences.setHideOwnBirthdayPrompt(false);
        WegramDisplayPreferences.setHideOthersBirthdayReminder(false);
        check(device.edits == 0 && NotificationCenter.posts == 0, "unchanged fresh defaults are no-ops");

        device.failNextCommit = true;
        WegramDisplayPreferences.setHideOwnBirthdayPrompt(true);
        settingsAre(false, false);
        check(!device.contains(OWN) && device.failedWrites == 1 && device.rollbackWrites == 1
                && FileLog.errors == 1 && NotificationCenter.posts == 0,
                "failed first write restores absence even though commit changed live memory");

        SharedPreferences accountA = storage(101);
        SharedPreferences accountB = storage(202);
        accountA.edit().putBoolean(OWN, false).putBoolean(OTHERS, true).commit();
        accountB.edit().putBoolean(OWN, true).putBoolean(OTHERS, false).commit();
        UserConfig.selectedAccount = 0;
        WegramDisplayPreferences.setHideOwnBirthdayPrompt(true);
        settingsAre(true, false);
        check(device.getAll().equals(Map.of(OWN, true)) && NotificationCenter.posts == 1,
                "only the own key changed and one global refresh was posted");
        check(NotificationCenter.lastDiskSnapshot.equals(Map.of(OWN, true)), "durable state precedes refresh");

        UserConfig.selectedAccount = 1;
        settingsAre(true, false);
        WegramDisplayPreferences.setHideOthersBirthdayReminder(true);
        check(device.getAll().equals(Map.of(OWN, true, OTHERS, true)) && NotificationCenter.posts == 2,
                "contacts choice is also device-wide and independently addresses its own key");
        WegramDisplayPreferences.setHideOthersBirthdayReminder(true);
        check(NotificationCenter.posts == 2, "redundant setter posts no extra refresh");

        ApplicationLoader.applicationContext = new Context();
        device = storage(0);
        settingsAre(true, true);
        check(device.edits == 0 && NotificationCenter.posts == 2, "restart and read both persisted values without writing");
        check(storage(101).getAll().equals(Map.of(OWN, false, OTHERS, true))
                && storage(202).getAll().equals(Map.of(OWN, true, OTHERS, false)), "account-scoped files are untouched");

        device.failNextCommit = true;
        WegramDisplayPreferences.setHideOthersBirthdayReminder(false);
        settingsAre(true, true);
        check(device.failedWrites == 1 && device.rollbackWrites == 1 && NotificationCenter.posts == 2
                && FileLog.errors == 2, "failed change restores saved true and posts no refresh");
        WegramDisplayPreferences.setHideOthersBirthdayReminder(false);
        settingsAre(true, false);
        check(NotificationCenter.posts == 3 && NotificationCenter.lastDiskSnapshot.equals(Map.of(OWN, true, OTHERS, false)),
                "contacts can be restored without affecting own restriction");

        ApplicationLoader.applicationContext = new Context();
        device = storage(0);
        settingsAre(true, false);
        check(device.contains(OTHERS), "stored explicit false survives restart");
        device.failNextCommit = true;
        WegramDisplayPreferences.setHideOthersBirthdayReminder(true);
        check(device.contains(OTHERS) && !device.getBoolean(OTHERS, true) && NotificationCenter.posts == 3
                && FileLog.errors == 3, "failed change retains an explicit false key");

        WegramDisplayPreferences.setHideOwnBirthdayPrompt(false);
        settingsAre(false, false);
        check(NotificationCenter.posts == 4 && device.getAll().equals(Map.of(OWN, false, OTHERS, false)),
                "both choices can return independently to native visibility");
        check(WegramDisplayPreferences.showUserId() && !device.contains("show_user_id"),
                "show ID defaults on without writing a key");
        WegramDisplayPreferences.setShowUserId(true);
        check(NotificationCenter.posts == 4 && !device.contains("show_user_id"), "no-op leaves the default implicit");
        device.failNextCommit = true;
        WegramDisplayPreferences.setShowUserId(false);
        check(WegramDisplayPreferences.showUserId() && NotificationCenter.posts == 4 && !device.contains("show_user_id"),
                "failed first write restores default on with no event");
        WegramDisplayPreferences.setShowUserId(false);
        check(!WegramDisplayPreferences.showUserId() && NotificationCenter.posts == 5
                && NotificationCenter.lastEvent == NotificationCenter.wegramUserIdDisplayChanged
                && !NotificationCenter.lastDiskSnapshot.get("show_user_id"),
                "explicit off is durable before the dedicated refresh event");
        ApplicationLoader.applicationContext = new Context();
        UserConfig.selectedAccount = 1;
        check(!WegramDisplayPreferences.showUserId() && !WegramDisplayPreferences.hideOwnBirthdayPrompt()
                && !WegramDisplayPreferences.hideOthersBirthdayReminder(),
                "off survives restart and account selection independently of both birthday choices");
        WegramDisplayPreferences.setShowUserId(true);
        check(WegramDisplayPreferences.showUserId() && NotificationCenter.posts == 6,
                "showing IDs again triggers one refresh");
        System.out.println("PASS " + assertions + " display preference/rollback/global refresh assertions.");
    }
}
"""

PREFERENCES = r"""
package android.content;

import java.util.HashMap;
import java.util.Map;

public class SharedPreferences {
    private final Map<String, Boolean> disk;
    private final Map<String, Boolean> memory;
    public int edits, failedWrites, rollbackWrites;
    public boolean failNextCommit;

    SharedPreferences(Map<String, Boolean> disk) {
        this.disk = disk;
        memory = new HashMap<>(disk);
    }

    public boolean getBoolean(String key, boolean fallback) { return memory.getOrDefault(key, fallback); }
    public boolean contains(String key) { return memory.containsKey(key); }
    public Map<String, Boolean> getAll() { return new HashMap<>(memory); }
    public Map<String, Boolean> diskSnapshot() { return new HashMap<>(disk); }
    public Editor edit() { edits++; return new Editor(); }

    public class Editor {
        private final Map<String, Boolean> changes = new HashMap<>();
        public Editor putBoolean(String key, boolean value) { changes.put(key, value); return this; }
        public Editor remove(String key) { changes.put(key, null); return this; }
        private void applyChanges(Map<String, Boolean> destination) {
            changes.forEach((key, value) -> {
                if (value == null) destination.remove(key);
                else destination.put(key, value);
            });
        }
        public boolean commit() {
            applyChanges(memory);
            if (failNextCommit) {
                failNextCommit = false;
                failedWrites++;
                return false;
            }
            applyChanges(disk);
            return true;
        }
        public void apply() {
            rollbackWrites++;
            applyChanges(memory);
            applyChanges(disk);
        }
    }
}
"""

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jdk", required=True, type=Path)
    args = parser.parse_args()

    extract = runpy.run_path(str(Path(__file__).with_name("wegram_chat_preferences_test.py")))["method"]
    local_source = (ROOT / "messenger/WegramLocal.java").read_text(encoding="utf-8")
    local_settings = extract(local_source, "public static SharedPreferences settings(") + "\n" + extract(
        local_source, "private static String settingsName(")
    files = {
        "org/telegram/messenger/WegramDisplayPreferences.java": (ROOT / "messenger/WegramDisplayPreferences.java").read_text(encoding="utf-8"),
        "org/telegram/messenger/WegramLocal.java": "package org.telegram.messenger; import android.content.*; class WegramLocal {" + local_settings + "}",
        "org/telegram/messenger/BirthdayPreferenceHarness.java": HARNESS,
        "android/content/SharedPreferences.java": PREFERENCES,
        "android/content/Context.java": """
            package android.content;
            import java.util.*;
            public class Context {
                public static final int MODE_PRIVATE = 0;
                private static final Map<String, Map<String, Boolean>> disk = new HashMap<>();
                private final Map<String, SharedPreferences> open = new HashMap<>();
                public SharedPreferences getSharedPreferences(String name, int mode) {
                    if (mode != MODE_PRIVATE) throw new AssertionError("must be private");
                    return open.computeIfAbsent(name, key -> new SharedPreferences(disk.computeIfAbsent(key, unused -> new HashMap<>())));
                }
            }
        """,
        "org/telegram/messenger/TestApp.java": """
            package org.telegram.messenger;
            import android.content.Context;
            import java.util.Map;
            class ApplicationLoader { static Context applicationContext = new Context(); }
            class UserConfig { static int selectedAccount; }
            class FileLog { static int errors; static void e(String message) { errors++; } }
            class NotificationCenter {
                static final NotificationCenter GLOBAL = new NotificationCenter();
                static final int wegramBirthdayDisplayChanged = 42;
                static final int wegramUserIdDisplayChanged = 43;
                static int posts, lastEvent;
                static Map<String, Boolean> lastDiskSnapshot;
                static NotificationCenter getGlobalInstance() { return GLOBAL; }
                void postNotificationName(int event) {
                    if (this != GLOBAL || (event != wegramBirthdayDisplayChanged && event != wegramUserIdDisplayChanged)) {
                        throw new AssertionError("wrong refresh");
                    }
                    lastEvent = event;
                    posts++;
                    lastDiskSnapshot = ApplicationLoader.applicationContext
                        .getSharedPreferences("wegram_display_0", 0).diskSnapshot();
                }
            }
        """,
    }
    with TemporaryDirectory(prefix="wg-birthday-prefs-") as tmp:
        out = Path(tmp)
        for relative, content in files.items():
            path = out / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        subprocess.run([str(args.jdk / "bin/javac"), "-encoding", "UTF-8", "-d", str(out),
                        *map(str, out.rglob("*.java"))], check=True)
        subprocess.run([str(args.jdk / "bin/java"), "-cp", str(out), "org.telegram.messenger.BirthdayPreferenceHarness"], check=True)

if __name__ == "__main__":
    main()
