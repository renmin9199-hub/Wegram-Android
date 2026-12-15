"""Plan localized Wegram theme resources and guide entries without writing files."""

import hashlib
from html import escape
from pathlib import Path
import re
import unicodedata
from xml.etree import ElementTree as ET


_LOCALES = {"values": "en", "values-zh": "zh", "values-zh-rCN": "zh", "values-zh-rTW": "zh-TW"}
_GUIDE = {
    "en": ("Use the {name} color palette in chats and settings.", "Tap the theme card to apply it."),
    "zh": ("在聊天和设置中使用「{name}」配色。", "点选主题卡片即可应用。"),
    "zh-TW": ("在聊天與設定中使用「{name}」配色。", "點選主題卡片即可套用。"),
}
_ROW = re.compile(r"^\| `([a-z][a-z0-9_]*)` \|", re.M)


def resource_name(slug: str) -> str:
    if not isinstance(slug, str) or not re.fullmatch(r"[a-z][a-z0-9]*(?:_[a-z0-9]+)*", slug):
        raise ValueError("Use a lowercase theme slug such as polar_night.")
    return "WgTheme" + "".join(word.capitalize() for word in slug.split("_"))


def _string(key, text):
    # AAPT processes quoting and backslashes after XML entity decoding.
    formatted = ' formatted="false"' if "%" in text else ""
    text = text.replace("\\", "\\\\").replace("'", "\\'").replace('"', '\\"')
    if text.startswith(("@", "?")):
        text = "\\" + text
    return f'    <string name="{key}"{formatted}>{escape(text, quote=False)}</string>'


def _markdown(name):
    return re.sub(r"[\\|`*_~\[\]]", lambda m: f"&#{ord(m[0])};", escape(name, quote=False))


def _stamp(line, slug):
    # Refuse to replace entries subsequently edited by hand. In Markdown the
    # invisible ownership comment must stay inside the final table cell.
    digest = hashlib.sha256(line.encode("utf-8")).hexdigest()[:16]
    comment = f" <!-- wg-theme:{slug}:{digest} -->"
    return line[:-2] + comment + " |" if line.startswith("|") else line + comment


def _merge(original, slug, rows, anchor):
    lines = original.splitlines(keepends=True)
    marker = f"<!-- wg-theme:{slug}:"
    owned = [i for i, line in enumerate(lines) if marker in line]
    if owned:
        if len(owned) != len(rows):
            raise ValueError(f"Incomplete generated theme entry for {slug}.")
        for i, row in zip(owned, rows):
            current = lines[i].rstrip("\r\n")
            plain = re.sub(r" <!-- wg-theme:" + slug + r":[0-9a-f]{16} -->", "", current)
            if not plain or _stamp(plain, slug) != current:
                raise ValueError(f"Manually edited theme entry for {slug}.")
            lines[i] = _stamp(row, slug) + lines[i][len(current):]
    else:
        matches = [i for i, line in enumerate(lines) if anchor in line]
        if len(matches) != 1:
            raise ValueError(f"Missing or ambiguous insertion point for {slug}.")
        newline = "\r\n" if "\r\n" in original else "\n"
        lines[matches[0]:matches[0]] = [_stamp(row, slug) + newline for row in rows]
    return "".join(lines)


def _xml(text, path):
    if "<!DOCTYPE" in text or "<!ENTITY" in text:
        raise ValueError(f"Unexpected XML declaration in {path.name}.")
    try:
        return ET.fromstring(text)
    except ET.ParseError as exc:
        raise ValueError(f"Malformed XML in {path.name}.") from exc


def plan(repo: Path, slug: str, names: dict[str, str]) -> dict[Path, bytes]:
    """Return only changed paths. Reject collisions before the caller writes anything."""
    title = resource_name(slug)
    if not isinstance(names, dict) or set(names) != set(_GUIDE):
        raise ValueError("Supply theme names for en, zh and zh-TW.")
    for lang, name in names.items():
        if (not isinstance(name, str) or not name or name != name.strip()
                or any(unicodedata.category(c) in {"Cc", "Cf", "Cs", "Zl", "Zp"} or c in "\ufffe\uffff"
                       for c in name) or "  " in name):
            raise ValueError(f"Invalid theme name for {lang}.")
    repo = Path(repo).resolve()
    res = repo / "TMessagesProj/src/main/res"
    changes = {}
    feature = "theme_" + slug
    prefix = "WgGuide_" + feature
    aliases = " ".join(dict.fromkeys([names["en"], names["zh"], names["zh-TW"], slug.replace("_", " ")]))

    def edit(path, rows, anchor, keys=()):
        if not path.resolve().is_relative_to(repo) or path.is_symlink():
            raise ValueError("Theme output must stay in the repository.")
        original = path.read_bytes().decode("utf-8")
        updated = _merge(original, slug, rows, anchor)
        if keys:
            attr = "id" if path.parent.name == "xml" else "name"
            root = _xml(updated, path)
            fields = [node.get(attr) for node in root]
            if root.tag != ("guide" if attr == "id" else "resources") or any(fields.count(k) != 1 for k in keys):
                raise ValueError(f"Resource or guide ID collision for {slug} in {path.name}.")
        else:
            ids = _ROW.findall(updated)
            if ids.count(feature) != 1 or len(set(ids)) != len(ids):
                raise ValueError(f"Guide inventory ID collision for {slug}.")
            updated, count = re.subn(r"指南共收录 \d+ 项", f"指南共收录 {len(ids)} 项", updated)
            if count != 1:
                raise ValueError("Missing or ambiguous guide inventory count.")
        if original != updated:
            changes[path] = updated.encode("utf-8")

    for directory, lang in _LOCALES.items():
        edit(res / directory / "wegram_theme.xml", [_string(title, names[lang])], "</resources>", [title])
        service = res / directory / "wegram_guide_services.xml"
        if directory == "values-zh-rCN" and not service.exists():
            continue  # This qualifier inherits the guide from values-zh.
        purpose, usage = _GUIDE[lang]
        strings = {prefix + "_purpose": purpose.format(name=names[lang]),
                   prefix + "_usage": usage, prefix + "_aliases": aliases}
        edit(service, [_string(k, v) for k, v in strings.items()], 'name="WgGuide_LauncherIconTitle"', strings)

    entry = (f'    <feature id="{feature}" category="appearance" title="@string/{title}" '
             f'purpose="@string/{prefix}_purpose" entry="@string/WgGuide_ThemeEntry" '
             f'usage="@string/{prefix}_usage" aliases="@string/{prefix}_aliases" action="themes" />')
    edit(res / "xml/wegram_guide_services.xml", [entry], 'id="launcher_icons"', [feature])
    row = f"| `{feature}` | {_markdown(names['zh'])} / {_markdown(names['en'])} | 设置 → 聊天设置 → 主题颜色。 | 共用 |"
    edit(repo / "docs/WEGRAM_FEATURE_GUIDE.md", [row], "| `launcher_icons` |")
    return changes
