#!/usr/bin/env python3
"""Exercise production theme migration and mode fallback on a host JVM."""

import argparse
from pathlib import Path
import re
import subprocess
import tempfile


REPO = Path(__file__).resolve().parents[2]
THEME = REPO / "TMessagesProj/src/main/java/org/telegram/ui/ActionBar/Theme.java"


def production_method(source, name):
    pattern = rf"^    (?:private|public) static \w+(?:<ThemeInfo>)? {name}\([^\n]*\) \{{\n.*?^    \}}"
    return re.search(pattern, source, re.M | re.S).group()


HARNESS = r'''
import java.io.File;
import java.nio.file.Files;
import java.nio.file.Path;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.Map;

class ThemeMigrationCheck {
    @CONSTANTS@

    static final Map<String, ThemeInfo> themesDict = new HashMap<>();
    static int checks;
    static final int AUTO_NIGHT_TYPE_NONE = 0, AUTO_NIGHT_TYPE_SYSTEM = 3;
    static int selectedAutoNightType;
    static ThemeInfo defaultTheme, previousTheme, currentTheme, currentDayTheme, currentNightTheme;
    static int themeSwitches, autoChoice, autoNightDisabled;
    static boolean isInNigthMode, switchingNightTheme;
    static long lastThemeSwitchTime;
    static boolean autoNightScheduleByLocation;
    static float autoNightBrighnessThreshold;
    static int autoNightDayStartTime, autoNightDayEndTime, autoNightSunriseTime, autoNightSunsetTime, autoNightLastSunCheckDay;
    static String autoNightCityName;
    static double autoNightLocationLatitude, autoNightLocationLongitude;

    @interface Nullable {}
    static class BaseFragment {}
    static class View {}

    static class SystemClock {
        static long elapsedRealtime() { return 1; }
    }

    static class MessagesController {
        static final SharedPreferences settings = new SharedPreferences();
        static SharedPreferences getGlobalMainSettings() { return settings; }
    }

    static void switchThemeWithReveal(ThemeInfo theme, boolean night, int accent, Object from) {
        themeSwitches++;
        currentTheme = theme;
    }

    static int needSwitchToTheme() { return autoChoice; }

    static void turnOffAutoNight(BaseFragment fragment) {
        ++autoNightDisabled;
        selectedAutoNightType = AUTO_NIGHT_TYPE_NONE;
    }

    static class TextUtils {
        static boolean isEmpty(String value) { return value == null || value.isEmpty(); }
    }

    static class Activity {
        static final int MODE_PRIVATE = 0;
    }

    static class ApplicationLoader {
        static final ApplicationLoader applicationContext = new ApplicationLoader();
        SharedPreferences config = new SharedPreferences();

        SharedPreferences getSharedPreferences(String key, int mode) {
            if (!"themeconfig".equals(key) || mode != Activity.MODE_PRIVATE) {
                throw new AssertionError("Wrong preference file");
            }
            return config;
        }
    }

    static class SharedPreferences {
        final Map<String, String> values = new HashMap<>();

        String getString(String key, String fallback) { return values.getOrDefault(key, fallback); }
        boolean getBoolean(String key, boolean fallback) {
            return values.containsKey(key) ? Boolean.parseBoolean(values.get(key)) : fallback;
        }
        Map<String, String> getAll() { return new HashMap<>(values); }
        boolean contains(String key) { return values.containsKey(key); }

        Editor edit() { return new Editor(); }

        class Editor {
            final Map<String, String> pending = new HashMap<>();

            Editor putString(String key, String value) {
                pending.put(key, value);
                return this;
            }

            Editor putInt(String key, int value) { return putString(key, Integer.toString(value)); }
            Editor putLong(String key, long value) { return putString(key, Long.toString(value)); }
            Editor putFloat(String key, float value) { return putString(key, Float.toString(value)); }
            Editor putBoolean(String key, boolean value) { return putString(key, Boolean.toString(value)); }
            Editor remove(String key) { return putString(key, null); }

            void apply() {
                pending.forEach((key, value) -> {
                    if (value == null) values.remove(key);
                    else values.put(key, value);
                });
            }

            boolean commit() { apply(); return true; }
        }
    }

    static class ThemeInfo {
        final String name;
        final boolean dark;
        int currentAccentId, sortIndex;
        String pathToFile;
        String loadedWallpaper;

        ThemeInfo(String name, boolean dark) {
            this.name = name;
            this.dark = dark;
        }
        String getKey() { return name; }
        boolean isDark() { return dark; }
        boolean isWegramBuiltIn() { return pathToFile == null && name.startsWith("wegram_"); }

        void loadWallpapers(SharedPreferences config) {
            loadedWallpaper = config.getString(name + "_owp", null);
        }
    }

    static ThemeInfo getTheme(String key) { return themesDict.get(key); }

    @PRODUCTION@

    static void expect(String actual, String expected, String label) {
        checks++;
        if (!java.util.Objects.equals(actual, expected)) {
            throw new AssertionError(label + ": " + actual + " != " + expected);
        }
    }

    static void migrate(SharedPreferences settings, SharedPreferences config) {
        migrateBuiltInThemeSelections(settings, config);
    }

    static void checkPickerOrder() {
        themesDict.clear();
        @PICKER_REGISTRATIONS@
        var picker = getWegramBuiltInThemes();
        expect(Integer.toString(picker.size()), Integer.toString(themesDict.size()), "all presets");
        var expected = new ArrayList<>(themesDict.values());
        expected.sort(java.util.Comparator.comparing(ThemeInfo::isDark).thenComparingInt(t -> t.sortIndex));
        for (int i = 0; i < expected.size(); i++) {
            expect(picker.get(i).getKey(), expected.get(i).getKey(), "day before night at " + i);
        }
        var nativeNight = new ThemeInfo("Night", true);
        nativeNight.sortIndex = 2;
        var nativeDay = new ThemeInfo("Day", false);
        nativeDay.sortIndex = 3;
        var newerDay = new ThemeInfo("wegram_future_day", false);
        newerDay.sortIndex = 1000;
        picker.add(nativeDay);
        picker.add(nativeNight);
        picker.add(newerDay);
        Collections.reverse(picker);
        picker.sort(ThemeMigrationCheck::compareBuiltInThemes);
        expect(picker.get(0).name, "Night", "native night keeps its index");
        expect(picker.get(1).name, "Day", "native day keeps its index");
        expect(picker.get(picker.indexOf(newerDay) + 1).name, OBSIDIAN_GOLD_THEME_KEY, "new day before first night");
    }

    static void checkGlacierUpgrade() {
        // 74309 seeded these history keys even on a fresh install with no explicit selections.
        for (boolean via74389 : new boolean[]{false, true}) {
            var settings = new SharedPreferences();
            var config = new SharedPreferences();
            String from = via74389 ? AMBER_SKY_THEME_KEY : "wegram_frosted_glacier";
            config.edit().putString("lastDayTheme", from).putString("lastDarkTheme", "Dark Blue")
                    .putBoolean("retired_builtin_theme_cache_cleaned", via74389)
                    .putString(from + "_owp", "my-photo").apply();
            migrate(settings, config);
            expect(getRememberedThemeForMode(config, false).name, AMBER_SKY_THEME_KEY, "upgrade in daylight");
            expect(resolveInitialNightTheme(null, config).name, OBSIDIAN_GOLD_THEME_KEY, "upgrade in system dark mode");
            expect(config.getString(AMBER_SKY_THEME_KEY + "_owp", null), "my-photo", "keep chosen wallpaper");
            expect(settings.getString("selectedAutoNightType", null), null, "keep system mode");
            migrate(settings, config);
            expect(resolveInitialNightTheme(null, config).name, OBSIDIAN_GOLD_THEME_KEY, "next cold start");
            settings.edit().putString("nighttheme", "Dark Blue").apply();
            config.edit().putString("lastDarkTheme", "Dark Blue").apply();
            migrate(settings, config);
            expect(config.getString("lastDarkTheme", null), "Dark Blue", "explicit night survives restart");
        }
        for (String guard : new String[]{"nighttheme", "theme", "accent_current_darkblue.attheme",
                "Dark Blue_0_owp", "lastDarkCustomThemeAccentId"}) {
            var settings = new SharedPreferences();
            var config = new SharedPreferences();
            config.edit().putString("lastDayTheme", "wegram_frosted_glacier").putString("lastDarkTheme", "Dark Blue").apply();
            if (guard.equals("nighttheme") || guard.equals("theme")) {
                settings.edit().putString(guard, "Dark Blue").apply();
            } else {
                config.edit().putString(guard, "user-choice").apply();
            }
            migrate(settings, config);
            expect(config.getString("lastDarkTheme", null), "Dark Blue", "preserve " + guard);
        }
    }

    static void migrateSlots(String oldKey, String day, String active, String night) {
        var settings = new SharedPreferences();
        var config = new SharedPreferences();
        settings.edit().putString("theme", oldKey).putString("nighttheme", oldKey).apply();
        config.edit().putString("lastDayTheme", oldKey).putString("lastDarkTheme", oldKey).apply();
        migrate(settings, config);
        expect(settings.getString("theme", null), active, oldKey + " active");
        expect(settings.getString("nighttheme", null), night, oldKey + " night");
        expect(config.getString("lastDayTheme", null), day, oldKey + " remembered day");
        expect(config.getString("lastDarkTheme", null), night, oldKey + " remembered night");
    }

    public static void main(String[] args) throws Exception {
        themesDict.put(AMBER_SKY_THEME_KEY, new ThemeInfo(AMBER_SKY_THEME_KEY, false));
        themesDict.put(OBSIDIAN_GOLD_THEME_KEY, new ThemeInfo(OBSIDIAN_GOLD_THEME_KEY, true));
        themesDict.put(BOOK_PAVILION_THEME_KEY, new ThemeInfo(BOOK_PAVILION_THEME_KEY, false));
        expect(getWegramDefaultTheme(false).getKey(), "wegram_amber_sky", "default day");
        expect(getWegramDefaultTheme(true).getKey(), "wegram_obsidian_gold", "default night");
        for (String key : new String[] {"wegram_soft_comfort", "wegram_frosted_glacier",
                "wegram_morning_amber", "wegram_spring_green", "wegram_crystal_glass"}) {
            migrateSlots(key, AMBER_SKY_THEME_KEY, AMBER_SKY_THEME_KEY, OBSIDIAN_GOLD_THEME_KEY);
        }
        for (String key : new String[] {"wegram_midnight_soft", "wegram_twilight_rose"}) {
            migrateSlots(key, AMBER_SKY_THEME_KEY, OBSIDIAN_GOLD_THEME_KEY, OBSIDIAN_GOLD_THEME_KEY);
        }
        migrateSlots("wegram_glacier_amber", BOOK_PAVILION_THEME_KEY, BOOK_PAVILION_THEME_KEY, OBSIDIAN_GOLD_THEME_KEY);
        for (String key : new String[] {"Blue", "Night", "custom.attheme", AMBER_SKY_THEME_KEY}) {
            migrateSlots(key, key, key, key);
        }

        var settings = new SharedPreferences();
        var config = new SharedPreferences();
        migrate(settings, config);
        expect(settings.getString("theme", null), null, "unset preference");

        settings.edit().putString("theme", "wegram_spring_green").apply();
        config.edit().putString("wegram_spring_green_owp", "old_wallpaper.json").apply();
        migrate(settings, config);
        expect(config.getString(AMBER_SKY_THEME_KEY + "_owp", null), "old_wallpaper.json", "carried wallpaper");
        expect(getWegramDefaultTheme(false).loadedWallpaper, "old_wallpaper.json", "reloaded replacement wallpaper");
        expect(config.getString("wegram_spring_green_owp", null), "old_wallpaper.json", "preserved old wallpaper record");
        settings.edit().putString("theme", "wegram_spring_green").apply();
        config.edit().putString(AMBER_SKY_THEME_KEY + "_owp", "new_wallpaper.json").apply();
        migrate(settings, config);
        expect(config.getString(AMBER_SKY_THEME_KEY + "_owp", null), "new_wallpaper.json", "preserved existing replacement wallpaper");

        var restored = new ThemeInfo("wegram_glacier_amber", false);
        var themeFile = Files.createFile(Path.of(args[0]).resolve("restored.attheme"));
        restored.pathToFile = themeFile.toString();
        themesDict.put(restored.getKey(), restored);
        migrateSlots(restored.getKey(), restored.getKey(), restored.getKey(), restored.getKey());

        var remembered = ApplicationLoader.applicationContext.config;
        expect(getWegramThemeForMode(false).getKey(), AMBER_SKY_THEME_KEY, "no remembered day");
        expect(getWegramThemeForMode(true).getKey(), OBSIDIAN_GOLD_THEME_KEY, "no remembered night");
        themesDict.put("Blue", new ThemeInfo("Blue", false));
        themesDict.put("Dark Blue", new ThemeInfo("Dark Blue", true));
        checkGlacierUpgrade();
        remembered.edit().putString("lastDayTheme", "Blue").putString("lastDarkTheme", "Dark Blue").apply();
        expect(getWegramThemeForMode(false).getKey(), "Blue", "keep valid native day");
        expect(getWegramThemeForMode(true).getKey(), "Dark Blue", "keep valid native night");
        remembered.edit().putString("lastDayTheme", "Dark Blue").putString("lastDarkTheme", "unknown").apply();
        expect(getWegramThemeForMode(false).getKey(), AMBER_SKY_THEME_KEY, "refuse mismatched mode");
        expect(getWegramThemeForMode(true).getKey(), OBSIDIAN_GOLD_THEME_KEY, "fallback for unknown key");
        remembered.edit().putString("lastDayTheme", restored.getKey()).apply();
        expect(getWegramThemeForMode(false).getKey(), restored.getKey(), "keep valid imported theme");

        Files.delete(themeFile);
        expect(getWegramThemeForMode(false).getKey(), AMBER_SKY_THEME_KEY, "fallback for missing imported file");
        expect(remembered.getString("lastDayTheme", null), restored.getKey(), "resolve without changing preference");
        migrateSlots(restored.getKey(), BOOK_PAVILION_THEME_KEY, BOOK_PAVILION_THEME_KEY, OBSIDIAN_GOLD_THEME_KEY);

        defaultTheme = getTheme("Blue");
        var officialDark = getTheme("Dark Blue");
        var officialNight = new ThemeInfo("Night", true);
        themesDict.put(officialNight.getKey(), officialNight);
        var autoSettings = MessagesController.getGlobalMainSettings();
        var modeHistory = new SharedPreferences();
        expect(resolveInitialNightTheme(null, modeHistory).getKey(), OBSIDIAN_GOLD_THEME_KEY, "first-start night default");
        modeHistory.edit().putString("lastDayTheme", "Blue").putString("lastDarkTheme", "Dark Blue").apply();
        expect(resolveInitialNightTheme("Night", modeHistory).getKey(), "Night", "keep persisted official night after restart");
        expect(resolveInitialNightTheme("unknown", modeHistory).getKey(), "Dark Blue", "repair missing persisted night");
        expect(resolveInitialNightTheme("Blue", modeHistory).getKey(), "Dark Blue", "reject light theme in persisted night");
        expect(resolveInitialNightTheme("Dark", modeHistory).getKey(), "Dark Blue", "preserve legacy dark alias");
        expect(Integer.toString(officialDark.currentAccentId), "9", "preserve legacy dark accent");

        autoSettings.edit().putString("theme", "Dark Blue").apply();
        expect(restoreDayThemeForAutoMode(officialDark, modeHistory, autoSettings).getKey(),
                "Dark Blue", "manual official dark persists while auto mode is off");
        expect(autoSettings.getString("theme", null), "Dark Blue", "manual primary slot stays dark");
        selectedAutoNightType = AUTO_NIGHT_TYPE_SYSTEM;
        expect(restoreDayThemeForAutoMode(officialDark, modeHistory, autoSettings).getKey(),
                "Blue", "system mode restores remembered official light");
        expect(autoSettings.getString("theme", null), "Blue", "system mode persists restored light");
        expect(restoreDayThemeForAutoMode(officialDark, new SharedPreferences(), autoSettings).getKey(),
                AMBER_SKY_THEME_KEY, "system mode uses default when no light theme is remembered");
        expect(restoreDayThemeForAutoMode(defaultTheme, new SharedPreferences(), autoSettings).getKey(),
                "Blue", "system mode keeps existing official light");

        currentDayTheme = defaultTheme;
        currentTheme = currentNightTheme = officialDark;
        autoSettings.edit().putString("nighttheme", "Dark Blue").apply();
        setCurrentNightTheme(officialNight);
        expect(currentTheme.getKey(), "Night", "same-darkness official night switch applies immediately");
        expect(autoSettings.getString("nighttheme", null), "Night", "official night persists before leaving settings");
        expect(resolveInitialNightTheme(autoSettings.getString("nighttheme", null), modeHistory).getKey(),
                "Night", "restart keeps the new official night");
        expect(Integer.toString(themeSwitches), "1", "night preference triggers one switch");
        applyDayNightThemeMaybe(false);
        expect(currentTheme.getKey(), "Blue", "system to day restores official light");
        applyDayNightThemeMaybe(true);
        expect(currentTheme.getKey(), "Night", "system to night restores newly selected official dark");
        applyDayNightThemeMaybe(false);
        setCurrentNightTheme(officialDark);
        expect(currentTheme.getKey(), "Blue", "selecting preferred night keeps current system day");
        expect(autoSettings.getString("nighttheme", null), "Dark Blue", "persist night wanted from daytime");

        var study = getTheme(BOOK_PAVILION_THEME_KEY);
        selectedAutoNightType = AUTO_NIGHT_TYPE_SYSTEM;
        autoChoice = 2;
        currentTheme = currentNightTheme;
        selectWegramTheme(study, false, new BaseFragment(), null);
        expect(currentTheme.getKey(), study.getKey(), "a manual light selection applies during automatic night");
        expect(Integer.toString(selectedAutoNightType), "0", "manual light selection turns off automatic night");
        expect(remembered.getString("lastDayTheme", null), study.getKey(), "remember the selected light theme");

        selectedAutoNightType = AUTO_NIGHT_TYPE_SYSTEM;
        autoChoice = 0;
        currentTheme = currentNightTheme;
        selectWegramTheme(study, false, new BaseFragment(), null);
        expect(currentTheme.getKey(), study.getKey(), "a pending sensor switch does not swallow a light selection");
        expect(Integer.toString(autoNightDisabled), "2", "disable automatic night while its dark theme is visible");

        selectedAutoNightType = AUTO_NIGHT_TYPE_SYSTEM;
        autoChoice = 1;
        currentTheme = currentDayTheme = defaultTheme;
        selectWegramTheme(study, false, new BaseFragment(), null);
        expect(currentTheme.getKey(), study.getKey(), "a manual day style applies during automatic day");
        expect(Integer.toString(selectedAutoNightType), "3", "automatic night remains scheduled during daytime");
        checkPickerOrder();
        System.out.println("PASS " + checks + " production theme migration, mode fallback and picker checks");
    }
}
'''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--javac", default="javac")
    parser.add_argument("--java", default="java")
    args = parser.parse_args()
    source = THEME.read_text(encoding="utf-8")
    # Cold start calls applyTheme() in this static block, which reads built-in assets.
    startup = source.index("    static {\n        defaultColors = ThemeColors.createDefaultColors();")
    cache_lock = source.index("private static final Object themeAssetCacheLock = new Object();")
    assert cache_lock < startup, "built-in theme asset cache lock is null during cold start"
    constants = re.findall(r'^    private static final String (?:AMBER_SKY|OBSIDIAN_GOLD|BOOK_PAVILION|'
                           r'RETIRED_GLACIER_AMBER)_THEME_KEY = "[^"]+";', source, re.M)
    assert len(constants) == 4
    constants.extend(re.findall(r'^    private static final String (?:PISTACHIO_CHERRY|APRICOT_ROSE|'
                                r'MISTY_CELADON)_THEME_KEY = "[^"]+";', source, re.M))
    registrations = re.findall(r'registerWegramTheme\(themeConfig, ([^,]+), "[^"]+\.attheme", (\d+), (true|false),', source)
    assert len(registrations) >= 6
    setup = "\n".join(f'themesDict.put({key}, new ThemeInfo({key}, {night})); themesDict.get({key}).sortIndex = {order};'
                      for key, order, night in registrations)
    browser = (THEME.parent.parent / "ThemeActivity.java").read_text(encoding="utf-8")
    assert "Collections.sort(defaultThemes, Theme::compareBuiltInThemes);" in browser
    production = "\n\n".join(production_method(source, name) for name in (
        "getWegramBuiltInThemes", "compareBuiltInThemes",
        "getWegramDefaultTheme", "getWegramThemeForMode", "isThemeAvailable", "getRememberedThemeForMode",
        "resolveThemeForMode", "resolveInitialNightTheme", "restoreDayThemeForAutoMode", "migrateRetiredTheme",
        "migrateBuiltInThemeSelections",
        "setCurrentNightTheme", "saveAutoNightThemeConfig", "applyDayNightThemeMaybe",
        "selectWegramTheme", "isCurrentThemeNight",
    ))
    migration = source.index("migrateBuiltInThemeSelections(preferences, themeConfig);", startup)
    assert migration < source.index("clearRetiredThemeAssetCache(themeConfig);", startup)
    assert migration < source.index("currentNightTheme = resolveInitialNightTheme(", startup)
    harness = HARNESS.replace("@CONSTANTS@", "\n".join(constants)).replace("@PRODUCTION@", production)
    harness = harness.replace("@PICKER_REGISTRATIONS@", setup).replace("Theme::compareBuiltInThemes", "ThemeMigrationCheck::compareBuiltInThemes")
    with tempfile.TemporaryDirectory(prefix="wegram-theme-", dir=Path(__file__).parent) as directory:
        main_file = Path(directory) / "ThemeMigrationCheck.java"
        main_file.write_text(harness, encoding="utf-8")
        subprocess.run([args.javac, "-encoding", "UTF-8", "-d", directory, str(main_file)], check=True)
        subprocess.run([args.java, "-cp", directory, "ThemeMigrationCheck", directory], check=True)


if __name__ == "__main__":
    main()
