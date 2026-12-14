#!/usr/bin/env python3
"""Exercise the real startup locale selection with package and preference stand-ins."""

import argparse
from pathlib import Path
import subprocess
import tempfile


SOURCE = (Path(__file__).resolve().parents[2] /
          "TMessagesProj/src/main/java/org/telegram/messenger/LocaleController.java")

HARNESS = r"""
import java.util.*;

final class StartupLanguageTest {
    static final class SharedPreferences {
        final Map<String, String> values = new HashMap<>();
        String getString(String key, String fallback) { return values.getOrDefault(key, fallback); }
        boolean contains(String key) { return values.containsKey(key); }
    }
    static final class MessagesController {
        static SharedPreferences settings;
        static SharedPreferences getGlobalMainSettings() { return settings; }
    }
    static final class UserConfig {
        static int selectedAccount;
        static int accounts;
        static int getActivatedAccountsCount() { return accounts; }
    }
    static final class FileLog {
        static void e(Exception exception) {}
    }
    static final class PackageInfo {
        long firstInstallTime;
        long lastUpdateTime;
    }
    static final class Context {
        final PackageInfo info = new PackageInfo();
        boolean unavailable;
        Context getPackageManager() { return this; }
        String getPackageName() { return "app.wegram.android.beta"; }
        PackageInfo getPackageInfo(String name, int flags) {
            if (unavailable) throw new IllegalStateException("package metadata unavailable");
            return info;
        }
    }
    static final class ApplicationLoader {
        static Context applicationContext;
    }
    static final class LocaleInfo {
        final String code;
        LocaleInfo(String code) { this.code = code; }
    }

    final Locale systemDefaultLocale;
    LocaleInfo active;
    boolean overriding;
    StartupLanguageTest(Locale system) { systemDefaultLocale = system; }

    LocaleInfo getLanguageFromDict(String code) {
        return Set.of("en", "fr", "zh", "zh_hans", "zh_hant").contains(code) ? new LocaleInfo(code) : null;
    }
    String getLocaleString(Locale locale) { return locale.toLanguageTag().replace('-', '_'); }
    void applyLanguage(LocaleInfo info, boolean override, boolean init, int account) {
        active = info;
        overriding = override;
        if (override) MessagesController.settings.values.put("language", info.code);
    }
    void initialize() {
        LocaleInfo currentInfo = null;
        boolean override = false;
        /* STARTUP */
    }
    /* INSTALL_DETECTION */

    static void check(Locale system, long first, long last, int accounts, boolean legacyIntro,
                      boolean unavailable, String saved, String expected, boolean explicit) {
        MessagesController.settings = new SharedPreferences();
        if (legacyIntro) MessagesController.settings.values.put("intro_crashed_time", "0");
        if (saved != null) MessagesController.settings.values.put("language", saved);
        ApplicationLoader.applicationContext = new Context();
        ApplicationLoader.applicationContext.info.firstInstallTime = first;
        ApplicationLoader.applicationContext.info.lastUpdateTime = last;
        ApplicationLoader.applicationContext.unavailable = unavailable;
        UserConfig.accounts = accounts;
        StartupLanguageTest controller = new StartupLanguageTest(system);
        controller.initialize();
        if (!controller.active.code.equals(expected) || controller.overriding != explicit) {
            throw new AssertionError("Unexpected language for " + system + " saved=" + saved
                    + ": " + controller.active.code + ", override=" + controller.overriding);
        }
        String persisted = MessagesController.settings.getString("language", null);
        if (!Objects.equals(persisted, explicit ? expected : saved)) {
            throw new AssertionError("Unexpected persisted language: " + persisted);
        }
    }

    public static void main(String[] args) {
        for (Locale system : List.of(Locale.SIMPLIFIED_CHINESE, Locale.TRADITIONAL_CHINESE, Locale.FRENCH)) {
            check(system, 100, 100, 0, false, false, null, "en", true);
            check(system, 100, 200, 0, false, false, "en", "en", true);
        }
        for (String saved : List.of("zh_hans", "zh_hant", "fr")) {
            check(Locale.ENGLISH, 100, 200, 2, true, false, saved, saved, true);
            check(Locale.ENGLISH, 100, 100, 0, false, false, saved, saved, true);
        }
        // Legacy system-following behavior survives both upgrades and restorations.
        check(Locale.SIMPLIFIED_CHINESE, 100, 200, 0, false, false, null, "zh", false);
        check(Locale.TRADITIONAL_CHINESE, 100, 100, 1, false, false, null, "zh", false);
        check(Locale.FRENCH, 100, 100, 0, true, false, null, "fr", false);
        check(Locale.FRENCH, 0, 0, 0, false, false, null, "fr", false);
        check(Locale.FRENCH, 100, 100, 0, false, true, null, "fr", false);
        check(Locale.FRENCH, 100, 100, 0, false, false, "missing", "fr", false);
        System.out.println("PASS fresh English, explicit language retention and legacy system-language retention");
    }
}
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--javac", default="javac")
    parser.add_argument("--java", default="java")
    args = parser.parse_args()
    source = SOURCE.read_text(encoding="utf-8")
    select = source.split("systemDefaultLocale = Locale.getDefault();", 1)[1]
    start = "SharedPreferences preferences = MessagesController.getGlobalMainSettings();"
    end = "applyLanguage(currentInfo, override, true, UserConfig.selectedAccount);"
    startup = select[select.index(start):select.index(end) + len(end)]
    method = "private static boolean shouldDefaultToEnglish("
    detection = method + source.split(method, 1)[1].split("\n    public static String getLanguageFlag", 1)[0]
    java = HARNESS.replace("/* STARTUP */", startup).replace("/* INSTALL_DETECTION */", detection)
    with tempfile.TemporaryDirectory(prefix="wegram-startup-language-") as scratch:
        fixture = Path(scratch) / "StartupLanguageTest.java"
        fixture.write_text(java, encoding="utf-8")
        subprocess.run([args.javac, "-encoding", "UTF-8", "-d", scratch, str(fixture)], check=True)
        subprocess.run([args.java, "-cp", scratch, "StartupLanguageTest"], check=True)


if __name__ == "__main__":
    main()
