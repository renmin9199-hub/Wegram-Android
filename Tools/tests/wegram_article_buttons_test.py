"""Check native rich button roles against all shipped Wegram bubbles and editor surfaces."""
import colorsys
import math
from pathlib import Path
import re

from wegram_theme_palette_test import contrast, composite, argb
from wegram_bubble_contrast_test import wallpaper_bound, argb as to_int

MAIN = Path(__file__).resolve().parents[2] / "TMessagesProj/src/main"
JAVA = MAIN / "java/org/telegram"
BAR = JAVA / "ui/ActionBar"


def read_colors(asset):
    head, _, wall = (MAIN / "assets" / asset).read_bytes().partition(b"\nWPS\n")
    colors = {k: f"{to_int(v):08X}" for line in head.decode().splitlines()
              if "=" in line and not line.startswith(("#", "//")) for k, v in [line.split("=", 1)]}
    return colors, wall


def gradient(colors, side):
    stops = [colors["chat_" + side.lower() + "Bubble"]]
    if side == "Out":
        for suffix in ("", "2", "3"):
            stop = colors.get("chat_outBubbleGradient" + suffix, "00000000")
            if int(stop, 16) == 0:
                break
            stops.append(stop)
    return stops


def table_header(colors, dark, side, stops):
    key = "chat_" + side.lower() + "TableBackground"
    if key in colors:
        return colors[key]
    if dark and side == "Out":
        return "11FFFFFF"
    channels = list(zip(*(argb(v) for v in stops)))
    rgb = [sum(c) // len(c) / 255 for c in channels[1:]]
    h, s, v = colorsys.rgb_to_hsv(*rgb)
    if side == "Out" and s > .02:
        s = min(1, s + .02)
    v = min(1, max(0, v + (.07 if dark else -.06 if side == "Out" else -.03)))
    return stops[0][:2] + "".join(f"{round(channel*255):02X}" for channel in colorsys.hsv_to_rgb(h, s, v))


def check_theme(asset, dark, fallback):
    colors, wall = read_colors(asset)
    values = {k: int(v, 16) for k, v in colors.items()}
    bound = f"{wallpaper_bound(values, wall, dark) & 0xffffff:06X}"

    def get(key):
        return colors[key] if key in colors else colors[fallback[key]]

    neutral = contrast(colors["buttonNeutralText"], colors["buttonNeutral"])
    assert neutral >= 4.5, (asset, neutral)
    minimum = (100.0, "")
    for side in ("In", "Out"):
        stops = gradient(colors, side)
        if dark and side == "Out":
            # A nonzero stop activates Telegram's SRC_OUT branch for sent dark messages.
            assert not any(int(colors.get("chat_outBubbleGradient" + s, "0"), 16)
                           for s in ("", "2", "3")), asset
        header = table_header(colors, dark, side, stops)
        bases = {composite("CC" + fill[2:], bound, math.ceil if dark else math.floor) for fill in stops}
        tables = {composite(layer, bg) for bg in bases for layer in ("0A000000", header)}
        if side == "In":
            bases.update((colors["windowBackgroundWhite"], colors["dialogBackground"]))
        roles = {}
        for role in ("Default", "DefaultInline", "Primary", "Danger", "Success"):
            key = "chat_msgIvButton" + role + side
            ink = get(key + "Text")
            if key in colors or role == "Primary":
                base = get(key)
                # The native fallback blends 10% label into the normal fill.
                press = colors.get(key + "Pressed") or "FF" + composite("19" + ink[2:], base)
            else:
                base = ("14" if role == "Default" else "19") + ink[2:]
                press = "28" + ink[2:]
            roles[role] = (ink, base)
            # In a table the normal button is DEFAULT_IN_TEXT, never a page button row.
            for bg in (bases if role == "Default" else bases | tables):
                for state in (base, press):
                    for rounding in (math.floor, math.ceil):
                        ratio = contrast(ink, composite(state, bg, rounding))
                        minimum = min(minimum, (ratio, key, state, bg))
        assert roles["Primary"] != roles["Default"], asset
        _, r, g, b = argb(roles["Danger"][0])
        assert r > max(g, b), (asset, "danger")
        _, r, g, b = argb(roles["Success"][0])
        assert g > max(r, b), (asset, "success")
    assert minimum[0] >= 4.5, (asset, minimum)
    print(f"PASS {asset} 5 native styles in both directions, neutral={neutral:.2f}, min={minimum[0]:.3f}")


def run():
    themes = (BAR / "Theme.java").read_text("utf8")
    rich = (JAVA / "messenger/RichMessageLayout.java").read_text("utf8")
    fallback = dict(re.findall(r"^\s*fallbackKeys.put\(key_(chat_msgIvButton\w+),\s*key_(\w+)\s*\);", themes, re.M))
    ids = re.findall(r'registerWegramTheme\(themeConfig,\s*[^,]+,\s*"(\w+\.attheme)",\s*\d+,\s*(true|false)', themes)
    assert len(ids) >= 10
    for asset, mode in ids:
        check_theme(asset, mode == "true", fallback)
    assert "getSpanEnd(codeSpans[i])" in rich
    assert "final boolean saveLayer = needSaveLayer && drawBackground;" in rich
    assert "paletteGeneration != Theme.getThemeGenerationId()" in rich
    assert "Theme.hasThemeKey(backgroundColorKey, resourcesProvider)" in rich
    assert "providerIdentity != System.identityHashCode(layout.articleProvider())" in rich
    assert "updateArticleCheckbox(checkbox, root.articleProvider())" in rich
    assert "WegramBubblePalette.articleText(ink, surface, root.articleDark)" in rich


if __name__ == "__main__":
    run()
