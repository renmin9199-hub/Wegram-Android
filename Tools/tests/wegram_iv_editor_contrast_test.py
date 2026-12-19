#!/usr/bin/env python3
"""Host-side palette and binding checks for the two article editors."""

from pathlib import Path
import re

from wegram_theme_palette_test import MAIN, UI, argb, composite, contrast, palette


IV = UI / "iv"
PRESETS = (
    "amber_sky", "book_pavilion", "pistachio_cherry", "apricot_rose",
    "misty_isle_whale", "silver_dunes", "dragon_rider", "starry_reverie",
    "misty_celadon", "obsidian_gold",
)


def source(name):
    return (IV / (name + ".java")).read_text("utf8")


def test_editor_palette():
    registry = (UI / "ActionBar/ThemeColors.java").read_text("utf8")
    keys = set(re.findall(r'colorKeysMap\.put\(\w+,\s*"([^"]+)"\)', registry))
    headers = set()
    for name in PRESETS:
        filename = name + ".attheme"
        embedded = b"\nWPS\n" in (MAIN / "assets" / filename).read_bytes()
        colors = palette(filename, keys, embedded_wallpaper=embedded)
        page = colors["windowBackgroundWhite"]
        celadon = name == "misty_celadon"
        fill = colors["featuredStickers_addButton"]
        ink = colors["windowBackgroundWhiteValueText"] if celadon else fill
        dot = colors["checkboxCheck" if celadon else "featuredStickers_buttonText"]
        assert contrast(ink, page) >= 4.5, (name, "editor accent")
        assert contrast(dot, ink) >= 3, (name, "table handles")
        assert contrast(colors["checkbox"], page) >= 3, (name, "checkbox border")
        assert contrast(colors["checkboxCheck"], colors["checkbox"]) >= 3, (name, "check")
        for base in (page, colors.get("glass_targetMainTabs", page)):
            selected = composite("1A" + ink[-6:], base, int)
            assert contrast(ink, selected) >= 3, (name, "selected toolbar icon")
        if celadon:
            for alpha in ("1A", "1F"):
                assert contrast(ink, composite(alpha + fill[-6:], page, int)) >= 4.5
        if "table_background" in colors and argb(colors["table_background"]) == argb(page):
            headers.add(name)
            tint = "28000000" if celadon else "1A" + ink[-6:]
            header = composite(tint, page, int)
            assert contrast(header, page) > 1.1, name
            assert contrast(colors["windowBackgroundWhiteBlackText"], header) >= 4.5, name
        # The native highlight alpha is masked, not replaced. None of these presets lose it.
        assert argb(colors["windowBackgroundWhiteLinkSelection"])[0] & 0x33, name
    assert headers == {"misty_celadon", "misty_isle_whale", "silver_dunes"}


def test_binding_and_refresh():
    chrome = source("RichBlockChrome")
    assert "Theme.getEffectiveTheme(provider)" in chrome and "theme.isWegramBuiltIn()" in chrome
    assert "Theme.isWegramMistyCeladon(provider)" in chrome
    assert "Theme.key_windowBackgroundWhiteValueText : Theme.key_featuredStickers_addButton" in chrome
    assert "line.setSimpleColor(editorAccent(resourcesProvider), dark)" in chrome
    editor = source("RichEditor")
    refresh = editor.split("public void onThemeColorsChanged()", 1)[1]
    for container in ("blocksContainer", "formattingStylesContainer"):
        assert container + ".setBackground(withShadow(" in refresh
    assert "RichBlockChrome.editorAccent(resourcesProvider)" in editor
    assert "RichEditor.Button" in source("RichEditorToolbar")
    listing = source("RichEditorListView")
    assert "extends UniversalRecyclerView implements Theme.Colorable" in listing
    assert "applyEditorQuoteColor(quoteLine, resourcesProvider)" in listing.split(
        "public void updateColors()", 1)[1].split("protected void dispatchDraw", 1)[0]
    text = source("RichTextCell")
    assert "checkBoxView.updateColors(resourcesProvider)" in text
    assert "checkBox.setColor(Theme.key_checkbox, Theme.key_checkbox, Theme.key_checkboxCheck)" in text
    assert "checkBox.setColor(Theme.key_telegram_color, Theme.key_dialogCheckboxSquareDisabled, Theme.key_checkboxCheck)" in text
    assert "RichBlockChrome.editorAccent(resourcesProvider)" in source("RichEditText")
    assert "authorEditText.setTextColor(" not in source("RichQuoteAuthorCell")
    row = source("RichButtonRowCell")
    assert "tintAddLabel(ink)" in row and "RichMessageLayout.createEditorPageButton(" in row
    grid = source("RichTableCellGrid")
    assert "RichBlockChrome.usesPreset(resourcesProvider)" in grid
    assert "header == Theme.getColor(Theme.key_windowBackgroundWhite, resourcesProvider)" in grid
    assert "header = Theme.blendOver(header, shade)" in grid
    assert "selectedStrokePaint.setColor(accent)" in grid and "bulgeFillPaint.setColor(accent)" in grid


if __name__ == "__main__":
    test_editor_palette()
    test_binding_and_refresh()
    print("PASS 10 editor palettes, checkbox states, toolbar, quotes and table header bindings")

