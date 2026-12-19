"""Render a Wegram preset in memory, retaining the template's native file format."""
from pathlib import Path
import re


BASES = ("amber_sky", "book_pavilion", "pistachio_cherry", "apricot_rose",
         "obsidian_gold", "misty_celadon")

# Only edit named roles present in this template. A colour shared by a badge,
# a destructive action or a semantic bot button is not an implicit reference.
ROLES = {
    "accent": (
        "actionBarTabLine", "actionBarTabActiveText", "glass_tabSelected", "glass_tabSelectedText",
        "profile_tabSelectedLine", "profile_tabSelectedText", "profile_actionIcon",
        "windowBackgroundWhiteBlueIcon", "windowBackgroundWhiteBlueHeader", "windowBackgroundWhiteBlueButton",
        "windowBackgroundWhiteBlueText", "windowBackgroundWhiteBlueText2", "windowBackgroundWhiteBlueText3",
        "windowBackgroundWhiteBlueText4", "windowBackgroundWhiteBlueText5", "windowBackgroundWhiteBlueText6",
        "windowBackgroundWhiteBlueText7", "windowBackgroundWhiteValueText", "dialogButton",
        "dialogTextBlue", "dialogTextBlue2", "dialogTextBlue4", "chat_messagePanelSend",
        "chats_actionBackground", "switchTrackChecked", "radioBackgroundChecked", "checkbox",
    ),
    "page": (
        "windowBackgroundGray", "dialogBackgroundGray", "actionBarDefault", "actionBarDefaultArchived",
        "wegram_dialogListBackground", "wegram_settingsPageBackground", "glass_targetMainTopPanel",
    ),
    "card": (
        "windowBackgroundWhite", "dialogBackground", "profile_actionBackground", "chats_menuBackground",
        "wegram_settingsCardBackground", "glass_targetMainTabs",
    ),
    "primary": (
        "windowBackgroundWhiteBlackText", "wegram_settingsPrimaryText", "dialogTextBlack",
        "actionBarDefaultTitle", "actionBarDefaultIcon", "actionBarDefaultSearch", "actionBarDefaultSubmenuItem",
        "actionBarDefaultArchivedTitle", "actionBarDefaultArchivedIcon", "actionBarDefaultArchivedSearch",
        "chats_name", "chats_nameArchived", "chats_menuItemText", "profile_title",
        "chat_messageTextIn", "chat_messageTextOut", "chat_messagePanelText",
    ),
    "secondary": (
        "windowBackgroundWhiteGrayText", "windowBackgroundWhiteGrayText2", "windowBackgroundWhiteGrayText3",
        "windowBackgroundWhiteGrayText4", "windowBackgroundWhiteGrayText5", "windowBackgroundWhiteGrayText6",
        "windowBackgroundWhiteGrayText7", "windowBackgroundWhiteGrayText8", "windowBackgroundWhiteHintText",
        "wegram_settingsSecondaryText", "dialogTextGray", "dialogTextGray2", "dialogTextGray3", "dialogTextGray4",
        "dialogTextHint", "actionBarDefaultSubtitle", "actionBarDefaultSearchPlaceholder",
        "actionBarDefaultSearchArchivedPlaceholder", "actionBarTabUnactiveText", "profile_status", "profile_tabText",
        "chats_message", "chats_message_threeLines", "chats_messageArchived", "chats_date", "chats_date_bold",
        "chat_inTimeText", "chat_outTimeText", "chat_messagePanelHint",
    ),
    "incoming": ("chat_inBubble",),
    "outgoing": ("chat_outBubble", "chat_compact_outBackground"),
    "link": (
        "chat_messageLinkIn", "chat_messageLinkOut", "windowBackgroundWhiteLinkText", "dialogTextLink",
        "chat_inSiteNameText", "chat_outSiteNameText", "chat_inViaBotNameText", "chat_outViaBotNameText",
        "chat_inForwardedNameText", "chat_outForwardedNameText", "chat_inReplyNameText", "chat_outReplyNameText",
        "chat_inQuote", "chat_outQuote", "chat_inPreviewInstantText", "chat_outPreviewInstantText",
    ),
    "inline": ("chat_inlineBotButtonBackground",),
    "inlineText": ("chat_inlineBotButtonText",),
    "inlineBorder": ("chat_inlineBotButtonBorder",),
}

_WALLPAPER_KEYS = {"chat_wallpaper", "chat_wallpaper_gradient_to", "key_chat_wallpaper_gradient_to2",
                   "key_chat_wallpaper_gradient_to3", "chat_wallpaper_gradient_rotation"}
_NON_COLORS = {"chat_wallpaper_gradient_rotation", "chat_outBubbleGradientAnimated"}
_BUBBLE_STOPS = ("chat_outBubbleGradient", "chat_outBubbleGradient2", "chat_outBubbleGradient3")


def _argb(value, name):
    if not isinstance(value, str) or not re.fullmatch(r"#[0-9a-fA-F]{6}(?:[0-9a-fA-F]{2})?", value):
        raise ValueError(f"{name} expects #RRGGBB or #AARRGGBB")
    return ("#FF" + value[1:] if len(value) == 7 else value).upper()


def _template_value(value, name):
    if re.fullmatch(r"-?[0-9]+", value) and -(2**31) <= int(value) < 2**31:
        return f"#{int(value) & 0xffffffff:08X}"
    return _argb(value, name)


def render(assets: Path, base: str, colors: dict, wallpaper: bytes | None = None) -> tuple[bytes, dict[str, str]]:
    """Return the native file and its normalized palette. Exact overrides win over roles."""
    if base not in BASES:
        raise ValueError(f"Unknown Wegram template: {base!r}")
    if not isinstance(colors, dict) or not isinstance(colors.get("overrides", {}), dict):
        raise ValueError("colors and colors.overrides must be objects")
    if wallpaper is not None and (not isinstance(wallpaper, bytes) or
                                  not wallpaper.startswith(b"\xff\xd8\xff") or not wallpaper.endswith(b"\xff\xd9")):
        raise ValueError("Expected a JPEG wallpaper")

    data = (assets / f"{base}.attheme").read_bytes()
    header, marker, payload = data.partition(b"\nWPS\n")
    if marker:
        if not payload.startswith(b"\xff\xd8") or not payload.endswith(b"\xff\xd9\nWPE\n"):
            raise ValueError(f"Malformed embedded wallpaper in {base}")
        header += b"\n"
    if not header.endswith(b"\n") or b"\r" in header or header.startswith(b"\xef\xbb\xbf"):
        raise ValueError(f"Invalid theme header in {base}")

    lines = header.decode("utf-8").split("\n")
    positions, palette = {}, {}
    for index, line in enumerate(lines):
        if not line or line.startswith(("#", "//")):
            continue
        key, sep, value = line.partition("=")
        if not sep or not key or key in palette:
            raise ValueError(f"Invalid or duplicate entry in {base} at line {index + 1}")
        positions[key] = index
        palette[key] = _template_value(value, key)

    patches = {}
    for role, value in colors.items():
        if role == "overrides":
            continue
        if role not in ROLES:
            raise ValueError(f"Unknown color role: {role!r}")
        color = _argb(value, role)
        patches.update((key, color) for key in ROLES[role] if key in palette)
        if role == "outgoing":
            # Keep intentional highlights and disabled gradient stops intact.
            patches.update((k, color) for k in _BUBBLE_STOPS if palette.get(k) == palette["chat_outBubble"])
    # Keep secondary actions readable on a new card color instead of inheriting the old accent.
    if ("card" in colors or "primary" in colors) and {"buttonNeutral", "buttonNeutralText"} <= palette.keys():
        surface = patches.get("dialogBackground", palette["dialogBackground"])
        ink = patches.get("windowBackgroundWhiteBlackText", palette["windowBackgroundWhiteBlackText"])
        patches["buttonNeutral"] = "#FF" + "".join(
            f"{round(.92 * int(surface[i:i+2], 16) + .08 * int(ink[i:i+2], 16)):02X}"
            for i in (3, 5, 7)
        )
        patches["buttonNeutralText"] = ink

    for key, value in colors.get("overrides", {}).items():
        if key not in palette or key in _NON_COLORS:
            raise ValueError(f"{key!r} is not a color in {base}")
        if wallpaper is not None and key in _WALLPAPER_KEYS:
            raise ValueError(f"{key} conflicts with a replacement JPEG")
        patches[key] = _argb(value, key)

    for key, value in patches.items():
        if palette[key] != value:
            lines[positions[key]] = f"{key}={value}"
            palette[key] = value
    if wallpaper is not None:
        for key in _WALLPAPER_KEYS & palette.keys():
            lines[positions[key]] = None
            del palette[key]
        payload = wallpaper + b"\nWPE\n"
    header = "\n".join(line for line in lines if line is not None).encode("utf-8")
    return header + (b"WPS\n" + payload if payload else b""), palette
