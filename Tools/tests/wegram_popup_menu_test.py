#!/usr/bin/env python3
"""Exercise the real menu tint calculation with native theme data and Android stand-ins."""

import argparse
import re
import subprocess
import tempfile
from pathlib import Path

from wegram_theme_palette_test import MAIN, UI, argb, composite, contrast

PRESETS = """amber_sky book_pavilion pistachio_cherry apricot_rose misty_isle_whale
             silver_dunes obsidian_gold misty_celadon dragon_rider starry_reverie""".split()

HARNESS = """
class MenuProbe {
    static class LiteMode {
        static final int FLAG_CHAT_BLUR = 1;
        static boolean blur;
        static boolean isEnabled(int flag) { return blur; }
    }
    static class Theme {
        static final int key_actionBarDefaultSubmenuBackground = 0, key_windowBackgroundGray = 1;
        record ThemeInfo(boolean isWegramBuiltIn) {}
        record ResourcesProvider(ThemeInfo theme) {}
        static ResourcesProvider getWindowsProvider(ResourcesProvider r) { return r; }
        static ThemeInfo getEffectiveTheme(ResourcesProvider r) { return r == null ? new ThemeInfo(true) : r.theme; }
        static int menu, gray;
        static int getColor(int key, ResourcesProvider r) { return key == 0 ? menu : gray; }
    }
    static class Color {
        static int red(int c) {return (c >>> 16) & 255;}
        static int green(int c) {return (c >>> 8) & 255;}
        static int blue(int c) {return c & 255;}
        static int argb(int a,int r,int g,int b) {return (a<<24)|(r<<16)|(g<<8)|b;}
    }
    static class MathUtils {
        static int clamp(int v,int lo,int hi) { return Math.min(hi,Math.max(lo,v)); }
        static float clamp(float v,float lo,float hi) { return Math.min(hi,Math.max(lo,v)); }
    }
    static class BlurredBackgroundProviderImpl {
        /* SOLVE */
    }
    /* POLICY */
    public static void main(String[] args) {
        for (int i = 0; i < args.length; i += 2) {
            Theme.menu = Integer.parseUnsignedInt(args[i], 16);
            Theme.gray = Integer.parseUnsignedInt(args[i+1], 16);
            int original = 0x6e543201;
            for (boolean enabled : new boolean[]{false, true}) {
                LiteMode.blur = enabled;
                for (Theme.ThemeInfo theme : new Theme.ThemeInfo[]{null, new Theme.ThemeInfo(false)}) {
                    var other = new Theme.ResourcesProvider(theme);
                    assert WegramPopupMenu.glass(original, other) == original;
                    assert WegramPopupMenu.solid(Theme.menu, other) == Theme.menu;
                }
                assert WegramPopupMenu.solid(0, null) == 0;
                int flat = WegramPopupMenu.solid(Theme.menu, null);
                int glass = WegramPopupMenu.glass(original, new Theme.ResourcesProvider(new Theme.ThemeInfo(true)));
                assert glass == WegramPopupMenu.glass(Theme.menu, null);
                assert (flat >>> 24) == 255 && flat != -1 && flat != 0xff000000;
                assert (glass >>> 24) == (enabled ? 217 : 255);
                if (!enabled) assert glass == flat;
                else System.out.printf("%08X %08X%n", flat, glass);
            }
        }
    }
}
"""


def source(path):
    return (UI / (path + ".java")).read_text(encoding="utf-8")


def colors(name):
    data = (MAIN / "assets" / (name+".attheme")).read_bytes().partition(b"\nWPS\n")[0].decode()
    roles = dict(line.split("=", 1) for line in data.splitlines() if "=" in line and not line.startswith("//"))

    def color(key):
        raw = roles[key]
        if raw.startswith("#"):
            return "".join(f"{channel:02X}" for channel in argb(raw[1:]))
        return f"{int(raw) & 0xffffffff:08X}"

    return tuple(color(k) for k in ("actionBarDefaultSubmenuBackground", "windowBackgroundGray",
                                     "actionBarDefaultSubmenuItem", "actionBarDefaultTitle"))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--javac", default="javac")
    parser.add_argument("--java", default="java")
    args = parser.parse_args()
    policy = source("ActionBar/WegramPopupMenu")
    assert "Theme.getEffectiveTheme(Theme.getWindowsProvider(provider))" in policy and "theme.isWegramBuiltIn()" in policy
    provider = source("Components/blur3/drawable/color/impl/BlurredBackgroundProviderImpl")
    solve = re.search(r"public static int solveSrcColor\(.*?\n    }", provider, re.S).group()
    probe = HARNESS.replace("/* SOLVE */", solve).replace("/* POLICY */",
        "static " + policy[policy.index("public final class WegramPopupMenu"):])
    palettes = [colors(name) for name in PRESETS]
    with tempfile.TemporaryDirectory() as d:
        java = Path(d) / "MenuProbe.java"
        java.write_text(probe, encoding="utf-8")
        subprocess.run([args.javac, "-encoding", "UTF-8", str(java)], check=True)
        output = subprocess.check_output([args.java, "-ea", "-cp", d, "MenuProbe",
                                         *(v for row in palettes for v in row[:2])], text=True)
    ratios = []
    for name, (menu, page, text, title), line in zip(PRESETS, palettes, output.splitlines(), strict=True):
        flat, glass = line.split()
        assert flat == ("FF" + (page if menu[2:] in ("FFFFFF", "000000") else menu)[2:]), name
        surfaces = [flat, *(composite(glass, base) for base in (page, "000000", "FFFFFF"))]
        minimum = min(contrast(fg, bg) for fg in (text, title) for bg in surfaces)
        assert minimum >= 4.5, (name, minimum)
        ratios.append(minimum)

    assert "WegramPopupMenu.solid(" in source("ActionBar/ActionBarPopupWindow")
    overlay = source("ActionBar/SimpleActionBarMenuOverlay")
    assert "WegramPopupMenu.glass(" in overlay and "WegramPopupMenu.solid(" in overlay
    assert "bar.getButtonsGlassBackgroundColor(), menuColor, glassColorsFactor" in overlay
    assert "WegramPopupMenu.glass(" in source("ProfileActivity")
    assert "items != null && progressViewStyle == ALERT_TYPE_MESSAGE" in source("ActionBar/AlertDialog")
    dialogs = source("DialogsActivity")
    assert "menu.setBlur(false, true);" in dialogs and "makeListMenu(optionsItem)" in dialogs
    assert dialogs.count("filterOptions = makeListMenu(tabView)") == 2  # regular and managed tabs
    assert "filterOptions = makeListMenu(tab)" in dialogs  # unreplied
    assert "messageMenuBackground(themeDelegate)" in source("ChatActivity")
    tabs = source("MainTabsActivity")
    assert "tabs[INDEX_CHATS].setOnLongClickListener(this::openFoldersSelector)" in tabs
    folders = tabs.split("boolean openFoldersSelector(View anchor)", 1)[1].split("\n    }", 1)[0]
    assert "WegramPopupMenu.canBlur(getResourceProvider())" in folders
    assert "openFolder(folder.id);" in folders
    for selector in ("openFoldersSelector", "openContactsSelector", "openCallsSelector", "openAccountSelector"):
        selector_body = tabs.split("boolean " + selector + "(", 1)[1].split("\n    }", 1)[0]
        assert "ItemOptions.makeOptions(this," in selector_body and "o.setBlur(true);" in selector_body, selector
    assert "items != null && customView == null" in source("ActionBar/BottomSheet")
    assert provider.count("return menuBuilder(resourcesProvider)") == 2
    assert "return messageMenuBackground(resourcesProvider)" in provider
    assert "getBackgroundColorWithoutSource" in source("Components/blur3/drawable/BlurredBackgroundDrawable")
    assert "bitmaps.run(null, null)" in next(UI.rglob("ScrimOptions.java")).read_text(encoding="utf-8").split(
        "makeGlobalBlurBitmaps(View cutToContainer", 1)[1]
    print(f"PASS {len(PRESETS)} preset popup surfaces, minimum normal text contrast {min(ratios):.2f}:1")
    print("PASS alpha, stock/independent providers, transparent spacers, source fallback and popup routing")


if __name__ == "__main__":
    main()
