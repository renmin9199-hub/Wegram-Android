"""Compile the extra preset catalogue into the existing native theme hooks."""
from pathlib import Path
import re

from localize import resource_name


def _block(tag, lines, indent):
    if not lines:
        return ""
    rows = [f"// BEGIN generated Wegram {tag}", *lines, f"// END generated Wegram {tag}"]
    return "".join(indent + row + "\n" for row in rows)


def _update(source, old, new, hook, tag, render, after=False):
    """Only replace bytes owned by this generator, never a handwritten case."""
    anchor = hook + "\n"
    if source.count(anchor) != 1:
        raise ValueError(f"{tag}: source changed; review the native hook")
    indent = re.match(" *", hook)[0]
    def expected(rows):
        body = _block(tag, [line for p in rows for line in render(p)], indent)
        return anchor + body if after else body + anchor
    if expected(old) not in source or source.count(f"// BEGIN generated Wegram {tag}\n") != int(bool(old)):
        raise ValueError(f"{tag}: refusing to replace a modified registration")
    return source.replace(expected(old), expected(new), 1)


def native_files(repo: Path, old: list, new: list) -> dict[Path, bytes]:
    ui = repo / "TMessagesProj/src/main/java/org/telegram/ui"
    theme = ui / "ActionBar/Theme.java"
    changes = {}

    def edit(path, hook, tag, formatter, after=False):
        raw = changes.get(path) or path.read_bytes()
        eol = b"\r\n" if b"\r\n" in raw else b"\n"
        if eol == b"\r\n" and b"\n" in raw.replace(eol, b""):
            raise ValueError(f"{path.name}: mixed line endings")
        src = raw.replace(eol, b"\n").decode("utf-8")
        result = _update(src, old, new, hook, tag, formatter, after)
        if src != result:
            changes[path] = result.encode("utf-8").replace(b"\n", eol)

    def key(p):
        return '"wegram_' + p['id'] + '"'

    def header(p):
        return '"wegram_root_bg_' + p['id'] + '.jpg"'

    def symbol(p):
        return 'EXTRA_' + p['id'].upper()

    def register(p):
        colors = ", ".join("0x" + color[1:].lower() for color in p["preview"])
        return [f'registerWegramTheme(themeConfig, {key(p)}, "{p["id"]}.attheme", '
                f'{p["order"]}, {str(p["dark"]).lower()}, {colors});']

    edit(theme, "            return info != null ? info.title : name;", "names",
         lambda p: [f'if ({key(p)}.equals(name)) return WegramStrings.getString(null, R.string.{resource_name(p["id"])});'])
    edit(theme, "            return pathToFile == null && (AMBER_SKY_THEME_KEY.equals(name) || BOOK_PAVILION_THEME_KEY.equals(name)",
         "membership", lambda p: [f"if (pathToFile == null && {key(p)}.equals(name)) return true;"])
    edit(theme, '        String themesString = themeConfig.getString("themes2", null);', 'registrations', register)
    edit(theme, '        result.add(getTheme(MISTY_CELADON_THEME_KEY));', 'picker',
         lambda p: [f"result.add(getTheme({key(p)}));"], True)
    edit(theme, '        private static final WegramPageBackground AMBER_SKY = new WegramPageBackground("wegram_root_bg_amber_sky.jpg", 0xffddeff9);',
         'backgrounds', lambda p: [f'private static final WegramPageBackground {symbol(p)} = '
                                   f'new WegramPageBackground({header(p)}, 0xff{p["footer"][1:].lower()});'])
    edit(theme, "            case MISTY_CELADON_THEME_KEY -> WegramPageBackground.MISTY_CELADON;", "backgroundLookup",
         lambda p: [f"case {key(p)} -> WegramPageBackground.{symbol(p)};"], True)
    edit(ui / "Components/FragmentSearchField.java",
         '            case "wegram_root_bg_amber_sky.jpg" -> 51;', "search",
         lambda p: [f'case {header(p)} -> {p["searchAlpha"]};'])
    edit(ui / "ProfileActivity.java",
         '            case "wegram_root_bg_amber_sky.jpg" -> .25f;', "profile",
         lambda p: [f'case {header(p)} -> {p["profileStrength"]}f;'])

    # Each new artwork inherits the template's opacity curve but supplies its own RGB.
    dialogs = ui / "DialogsActivity.java"
    edit(dialogs, "            BOOK_PAVILION(0xFCF6E8, ROW_SHADE_STOPS, 0, 0, 26, 119, 147, 142, 55, 0, 0),",
         "headerShades", lambda p: [f'{symbol(p)}(0x{p["shade"][1:]}, {p["stops"]}),'])
    edit(dialogs, '                case "wegram_root_bg_book_pavilion.jpg" -> Palette.BOOK_PAVILION;',
         "headerLookup", lambda p: [f"case {header(p)} -> Palette.{symbol(p)};"])
    return changes
