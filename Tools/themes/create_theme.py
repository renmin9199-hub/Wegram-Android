#!/usr/bin/env python3
"""Prepare or install one additional Wegram theme. No build, network or publishing."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys
import tempfile

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import artwork
import localize
import palette
import registry

# Template footer, minimum search alpha and profile status blend.
# WegramDialogsHeader owns the shared artwork gradient for generated themes.
STYLES = {
    "amber_sky": ("#DDEFF9", 51, .25),
    "book_pavilion": ("#F5F0DD", 115, .75),
    "pistachio_cherry": ("#E6F0E8", 179, .60),
    "apricot_rose": ("#E9E8F6", 128, 0.),
    "obsidian_gold": ("#18171C", 204, 0.),
    "misty_celadon": ("#3D4F53", 204, .35),
}
RETIRED = {"soft_comfort", "midnight_soft", "twilight_rose", "frosted_glacier", "morning_amber",
           "spring_green", "crystal_glass", "glacier_amber"}
INDEX = Path("Tools/themes/installed.json")


def require(ok, message):
    if not ok:
        raise ValueError(message)


def digest(data):
    return hashlib.sha256(data).hexdigest()


def unique(entries):
    result = {}
    for key, value in entries:
        require(key not in result, f"Duplicate JSON key: {key}")
        result[key] = value
    return result


def read_json(path):
    return json.loads(path.read_text("utf-8-sig"), object_pairs_hook=unique)


def valid_id(slug):
    localize.resource_name(slug)
    require(3 <= len(slug) <= 40 and slug not in palette.BASES and slug not in RETIRED,
            "Choose a new stable lowercase ID (3–40 characters); original and retired IDs are reserved.")
    require(not re.fullmatch(r"com[1-9]|lpt[1-9]|con|aux|prn|nul", slug), "Reserved file name")


def page_brightness(value):
    require(type(value) is int and 1 <= value <= 100, "pageBrightness must be an integer from 1 to 100")
    return value


def check_record(record, order):
    valid_id(record["id"])
    require(record["order"] == order and type(record["order"]) is int, "Invalid or duplicate sort order")
    require(record["base"] in STYLES, "Unknown base")
    for key in ("shade", "footer"):
        require(re.fullmatch(r"#[A-F0-9]{6}", record[key]), key + " must be opaque RGB")
    require(len(record["preview"]) == 4 and all(re.fullmatch(r"#[A-F0-9]{8}", v) for v in record["preview"]),
            "Invalid preview colors")
    require(type(record["searchAlpha"]) is int and 1 <= record["searchAlpha"] < 255, "Invalid search tint")
    style = STYLES[record["base"]]
    return {**record, "profileStrength": style[2], "pageBrightness": page_brightness(record.get("pageBrightness", 100)),
            "dark": record["base"] in ("misty_celadon", "obsidian_gold")}


def asset_paths(assets, slug):
    return assets / (slug + ".attheme"), assets / ("wegram_root_bg_" + slug + ".jpg")


def catalogue(repo, assets):
    index = repo / INDEX
    items = read_json(index) if index.exists() else []
    require(isinstance(items, list), "The preset index must be a list")
    seen = set()
    for number, item in enumerate(items, 12):
        check_record(item, number)
        slug = item['id']
        require(slug not in seen, "Duplicate theme ID")
        seen.add(slug)
        native, page = asset_paths(assets, slug)
        require(digest(native.read_bytes()) == item["themeSha256"] and digest(page.read_bytes()) == item["pageSha256"],
                f"Assets for {slug} were edited since generation. Preserve those changes before continuing.")
    return items


def plan(repo, config):
    repo, config = Path(repo).resolve(), Path(config).resolve()
    source = read_json(config)
    required = {"id", "base", "names", "colors"}
    optional = {"page", "wallpaper", "footer", "shade", "pageBrightness"}
    require(isinstance(source, dict) and required <= source.keys() <= required | optional,
            "Expected id, base, names, colors and optional page, wallpaper, footer, shade, pageBrightness")
    slug, base = source["id"], source["base"]
    valid_id(slug)
    require(base in STYLES, "Unknown template")
    assets = repo / "TMessagesProj/src/main/assets"
    original = catalogue(repo, assets)
    native, page_file = asset_paths(assets, slug)
    pos = next((i for i, t in enumerate(original) if t["id"] == slug), len(original))
    if pos == len(original):
        require(not native.exists() and not page_file.exists(), "A native or hand-written theme already uses this ID")
        java = (assets.parent / "java/org/telegram/ui/ActionBar/Theme.java").read_text("utf-8")
        require(f'"wegram_{slug}"' not in java, "This theme key is already registered")
    def picture(key):
        path = (config.parent / source[key]).resolve()
        require(path != native and path != page_file, "Keep input artwork separate from generated output")
        return path.read_bytes()
    prior = original[pos] if pos < len(original) else {}
    brightness = page_brightness(source.get("pageBrightness", prior.get("pageBrightness", 100)))
    footer, alpha, _ = STYLES[base]
    page = picture("page") if "page" in source else asset_paths(assets, base)[1].read_bytes()
    wallpaper = picture("wallpaper") if "wallpaper" in source else None
    payload, colors = palette.render(assets, base, source["colors"], wallpaper)
    footer = source.get("footer", footer).upper()
    shade = source.get("shade", prior.get("shade", footer)).upper()
    report = artwork.check(page, payload, colors, footer, alpha)
    # The six shipped picker swatches are deliberate. Reuse a swatch if
    # its underlying role has not been changed, even when the two differ.
    java = (assets.parent / "java/org/telegram/ui/ActionBar/Theme.java").read_text("utf-8")
    native_preview = re.search(r'registerWegramTheme\(themeConfig, \w+, "' + re.escape(base)
                               + r'\.attheme", \d+, (?:false|true),\s*([^)]*)\);', java)
    require(native_preview, "Template registration not found")
    preview = ["#" + v.upper() for v in re.findall("0x([0-9a-fA-F]{8})", native_preview[1])]
    previous = palette.render(assets, base, {})[1]
    for i, keys in enumerate((("wegram_dialogListBackground", "windowBackgroundGray"),
                              ("chat_inBubble",), ("chat_outBubble",),
                              ("windowBackgroundWhiteBlueIcon", "chat_messagePanelSend", "windowBackgroundWhiteBlueText"))):
        for key in keys:
            if colors.get(key) != previous.get(key):
                preview[i] = colors[key]
                break
    record = dict(id=slug, order=12+pos, base=base, footer=footer, shade=shade)
    if "pageBrightness" in source or "pageBrightness" in prior:
        record["pageBrightness"] = brightness
    record.update(preview=preview, searchAlpha=report["searchAlpha"], themeSha256=digest(payload), pageSha256=digest(page))
    current = original[:]
    current[pos:pos+1] = [record]
    def runtime(items):
        return [check_record(item, n) for n, item in enumerate(items, 12)]
    changes = registry.native_files(repo, runtime(original), runtime(current))
    changes.update(localize.plan(repo, slug, source['names']))
    changes.update({native: payload, page_file: page,
                    repo / INDEX: (json.dumps(current, ensure_ascii=False, indent=2)+"\n").encode()})
    for path in changes:
        require(path.resolve().is_relative_to(repo) and not path.is_symlink(), f"Invalid destination {path.name}")
    summary = {**record, "pageBrightness": brightness, **report}
    return {f: b for f, b in changes.items() if not f.exists() or f.read_bytes() != b}, summary


def _atomic(path, body):
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
        try:
            tmp.write(body)
            tmp.flush()
        except BaseException:
            tmp.close()
            Path(tmp.name).unlink(missing_ok=True)
            raise
    try:
        os.replace(tmp.name, path)
    finally:
        Path(tmp.name).unlink(missing_ok=True)


def install(changes):
    originals = {path: path.read_bytes() if path.exists() else None for path in changes}
    written = []
    try:
        for path, data in changes.items():
            require((path.read_bytes() if path.exists() else None) == originals[path], f"Concurrent edit: {path.name}")
            _atomic(path, data)
            written.append(path)
    except BaseException:
        for path in reversed(written):
            if path.read_bytes() != changes[path]:
                continue
            if originals[path] is None:
                path.unlink()
            else:
                _atomic(path, originals[path])
        raise


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("recipe", type=Path)
    parser.add_argument("--apply", action="store_true", help="Write after validation. Default is a dry run.")
    args = parser.parse_args()
    repo = HERE.parents[1]
    try:
        changes, report = plan(repo, args.recipe)
        if args.apply and changes:
            install(changes)
        print(json.dumps(report, ensure_ascii=False, indent=2))
        print("Applied" if args.apply else "Preview", len(changes), "files")
        for path in changes:
            print(path.relative_to(repo))
    except (ValueError, OSError, KeyError, TypeError, AttributeError, ImportError) as exc:
        parser.exit(1, f"Theme not installed: {exc}\n")


if __name__ == "__main__":
    main()
