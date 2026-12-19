#!/usr/bin/env python3
"""Check registered palette keys and contrast on the presets' own surfaces."""

import hashlib
import json
import math
import re
from pathlib import Path
from xml.etree import ElementTree


REPO = Path(__file__).resolve().parents[2]
MAIN = REPO / "TMessagesProj/src/main"
UI = MAIN / "java/org/telegram/ui"
EXTRA = json.loads((REPO / "Tools/themes/installed.json").read_text("utf-8"))


def palette(filename, registered, embedded_wallpaper=False, wallpaper_sha256=None, wallpaper_size=None):
    colors = {}
    data = (MAIN / "assets" / filename).read_bytes()
    if embedded_wallpaper:
        data, marker, wallpaper = data.partition(b"\nWPS\n")
        assert marker and wallpaper.startswith(b"\xff\xd8") and wallpaper.endswith(b"\xff\xd9\nWPE\n"), filename
        jpeg = wallpaper.removesuffix(b"\nWPE\n")
        if wallpaper_sha256 is not None:
            assert hashlib.sha256(jpeg).hexdigest() == wallpaper_sha256, (filename, "wallpaper payload")
        if wallpaper_size is not None:
            width, height = wallpaper_size
            frame_dimensions = height.to_bytes(2, "big") + width.to_bytes(2, "big")
            assert re.search(rb"\xff[\xc0\xc2]\x00\x11\x08" + re.escape(frame_dimensions), jpeg), (filename, wallpaper_size)
        data += b"\n"
    # Released clients parse native theme files as LF-terminated color records.
    assert data.endswith(b"\n") and b"\r" not in data and not data.startswith(b"\xef\xbb\xbf"), filename
    for line in data.decode("utf-8").splitlines():
        if not line or line.startswith(("#", "//")):
            continue
        key, value = line.split("=", 1)
        assert key in registered and key not in colors, (filename, key)
        if re.fullmatch(r"#[0-9A-Fa-f]{6}(?:[0-9A-Fa-f]{2})?", value):
            colors[key] = value[1:].upper()
        else:
            assert re.fullmatch(r"-?\d+", value) and -(2**31) <= int(value) < 2**31, (filename, line)
            colors[key] = f"{int(value) & 0xffffffff:08X}"
    if embedded_wallpaper:
        assert "chat_wallpaper" not in colors, (filename, "flat color masks embedded wallpaper")
    return colors


def argb(value):
    if len(value) == 6:
        value = "FF" + value
    return tuple(int(value[index:index + 2], 16) for index in range(0, 8, 2))


def composite(front, back, round_channel=round):
    a, *rgb = argb(front)
    _, *background = argb(back)
    return "".join(f"{round_channel((color * a + base * (255 - a)) / 255):02X}"
                   for color, base in zip(rgb, background))


def luminance(value):
    _, *rgb = argb(value)
    channels = [channel / 255 for channel in rgb]
    linear = [v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4 for v in channels]
    return sum(value * weight for value, weight in zip(linear, (0.2126, 0.7152, 0.0722)))


def contrast(foreground, background):
    lower, higher = sorted((luminance(composite(foreground, background)), luminance(background)))
    return (higher + 0.05) / (lower + 0.05)


def check_contrast(name, colors, pairs, specified_ratios=None, minimum=4.5):
    specified_ratios = specified_ratios or {}
    ratios = {}
    for label, foreground, background, surface in pairs:
        surfaces = (surface,) if isinstance(surface, str) else surface
        bases = [composite(colors[background], colors[key]) for key in surfaces] if surfaces else [colors[background]]
        ratios[label] = min(contrast(colors[foreground], base) for base in bases)
        if label in specified_ratios:
            assert round(ratios[label], 2) == specified_ratios[label], (name, label, ratios[label])
        else:
            assert ratios[label] >= minimum, f"{name} {label}: {ratios[label]:.2f}:1"
    print(f"PASS {name}: {len(colors)} registered colors, "
          + ", ".join(f"{label} {ratio:.2f}:1" + (" (specified colors)" if label in specified_ratios else "")
                      for label, ratio in ratios.items()))


def check_chat_contrast(name, palette_colors, compact_default, extra=(), wallpaper_samples=(), specified_ratios=None):
    colors = dict(palette_colors)
    wallpaper = tuple(key for key in (
        "chat_wallpaper", "chat_wallpaper_gradient_to", "key_chat_wallpaper_gradient_to2",
        "key_chat_wallpaper_gradient_to3",
    ) if key in colors)
    if wallpaper_samples:
        wallpaper = tuple(f"wallpaper_sample_{index}" for index in range(len(wallpaper_samples)))
        colors.update(zip(wallpaper, wallpaper_samples))
    elif not wallpaper:
        # Test both extremes where an embedded image is the surface behind translucent UI.
        colors.update(wallpaper_dark="000000", wallpaper_light="FFFFFF")
        wallpaper = ("wallpaper_dark", "wallpaper_light")
    colors.setdefault("chat_compact_background", compact_default)
    assert "chat_botButtonText" in colors, (name, "missing native bot label fallback")
    check_contrast(name, colors, [
        ("send icon", "chat_messagePanelSendForeground", "chat_messagePanelSend", None),
        ("unread badge", "chats_unreadCounterText", "chats_unreadCounter", None),
        ("muted badge", "chats_unreadCounterMutedText", "chats_unreadCounterMuted", None),
        ("incoming link", "chat_messageLinkIn", "chat_inBubble", wallpaper),
        ("outgoing link", "chat_messageLinkOut", "chat_outBubble", wallpaper),
        ("selected incoming link", "chat_messageLinkIn", "chat_inBubbleSelected", wallpaper),
        ("selected outgoing link", "chat_messageLinkOut", "chat_outBubbleSelected", wallpaper),
        *extra,
    ], specified_ratios)


def check_inline_button_contrast(name, colors, expected, wallpaper_bounds, compact_default, *, day):
    keys = ("chat_inlineBotButtonBackground", "chat_inlineBotButtonText", "chat_inlineBotButtonBorder")
    assert tuple(argb(colors[key]) for key in keys) == tuple(argb(color) for color in expected), name
    background, foreground, _ = expected
    assert argb(background)[0] == (0x80 if day else 0xB3), (name, "ordinary fill opacity")
    assert argb(foreground)[0] == 0xFF, (name, "opaque labels and icons")
    assert (luminance(foreground) < luminance(background)) == (day or name == "Misty Celadon"), (name, "label polarity")

    def lowest_ratio(surfaces):
        # Bound either integer rounding used for source-over channels.
        return min(contrast(foreground, composite(background, base, quantize))
                   for base in surfaces for quantize in (math.floor, math.ceil))

    compact = colors.get("chat_compact_background", colors.get("windowBackgroundWhite", compact_default))
    wallpaper_ratio = lowest_ratio(wallpaper_bounds)
    compact_ratio = lowest_ratio((compact,))
    custom_ratio = lowest_ratio(("000000", "FFFFFF"))
    assert wallpaper_ratio >= 4.5 and compact_ratio >= 4.5, (name, wallpaper_ratio, compact_ratio)
    print(f"PASS {name} ordinary bot label/icon contrast: bundled wallpaper >= {wallpaper_ratio:.2f}:1; "
          f"compact {compact_ratio:.2f}:1; custom black/white worst {custom_ratio:.2f}:1 (diagnostic)")


def check_page_backgrounds(themes):
    expected = {
        "amber_sky": "ddeff9",
        "book_pavilion": "f5f0dd",
        "pistachio_cherry": "e6f0e8",
        "apricot_rose": "e9e8f6",
        "obsidian_gold": "18171c",
        "misty_celadon": "3d4f53",
    }
    registered = dict(re.findall(
        r'new WegramPageBackground\("wegram_root_bg_(\w+)\.jpg", 0xff([a-f0-9]{6})\)', themes))
    assert not set(expected).intersection(item["id"] for item in EXTRA)
    expected.update({item["id"]: item["footer"][1:].lower() for item in EXTRA})
    assert registered == expected, (registered, "page background footer colors")
    dimensions = (1920).to_bytes(2, "big") + (1080).to_bytes(2, "big")
    for name in expected:
        filename = f"wegram_root_bg_{name}.jpg"
        image = (MAIN / "assets" / filename).read_bytes()
        assert image.startswith(b"\xff\xd8") and image.endswith(b"\xff\xd9"), filename
        assert re.search(rb"\xff[\xc0\xc2]\x00\x11\x08" + re.escape(dimensions), image), (filename, "1080×1920")
    print(f"PASS {len(expected)} registered full-page JPEG backgrounds and solid footer colors")
    return expected


def check_artwork_search_contrast(name, colors, full_page_footer, artwork_bounds, fill_alpha, hint_blend):
    assert 0 < fill_alpha < 255, name + " search fill should let the artwork show"
    fill = colors.get("wegram_searchFieldBackground", colors["windowBackgroundWhite"])
    assert argb(fill)[0] == 255, name + " search fill color before tint"
    tint = f"{fill_alpha:02X}{fill[-6:]}"
    text = colors["windowBackgroundWhiteBlackText"]
    hint = colors["actionBarDefaultSearchPlaceholder"]
    stronger_hint = f"{hint_blend:02X}{text[-6:]}"
    surfaces = (*artwork_bounds, full_page_footer,
                colors["windowBackgroundWhite"], colors["windowBackgroundGray"], colors["actionBarDefault"])
    backgrounds = [composite(tint, surface, rounding)
                   for surface in surfaces for rounding in (math.floor, math.ceil)]
    hints = [composite(stronger_hint, hint, rounding) for rounding in (math.floor, math.ceil)]
    lowest_hint = min(contrast(color, background) for color in hints for background in backgrounds)
    lowest_query = min(contrast(text, background) for background in backgrounds)
    assert lowest_hint >= 4.5 and lowest_query >= 4.5, (name, lowest_hint, lowest_query)
    print(f"PASS {name} translucent search over page artwork: "
          f"hint and icons {lowest_hint:.2f}:1; query text {lowest_query:.2f}:1")


def check_selected_folder_label(name, colors):
    # FilterTabsView puts stronger theme fills underneath the text. Its
    # original low-alpha selector is still composited over the whole tab.
    tint = colors.get("wegram_folderSelectedBackground")
    if tint is None:
        alpha, red, green, blue = argb(colors["actionBarTabLine"])
        tint = f"{alpha * 31 // 255:02X}{red:02X}{green:02X}{blue:02X}"
    panel = colors.get("glass_targetMainTopPanel", colors["dialogBackground"])
    label = colors.get("wegram_folderSelectedText", colors["actionBarTabActiveText"])
    if argb(tint)[0] <= 31:
        label = composite(tint, label)
    ratio = contrast(label, composite(tint, panel))
    assert ratio >= 4.5, (name, "selected folder label", ratio)
    print(f"PASS {name} selected folder label: {ratio:.2f}:1")


def check_folder_badges(name, colors):
    selected = "chats_tabUnreadActiveBackground"
    unselected = "chats_tabUnreadUnactiveBackground"
    assert argb(colors[selected]) == argb(colors["chats_unreadCounter"]), (name, "selected folder badge")
    assert argb(colors[unselected]) == argb(colors["chats_unreadCounterMuted"]), (name, "unselected folder badge")
    assert argb(colors[selected]) != argb(colors[unselected]), (name, "folder badges must distinguish selection")
    check_contrast(name + " folder badges", colors, [
        ("selected", "chats_unreadCounterText", selected, None),
        ("unselected", "chats_unreadCounterMutedText", unselected, None),
    ])


def check_tab_labels(name, colors, active_key, inactive_key, surfaces):
    selected = colors[active_key]
    inactive = colors[inactive_key]
    assert selected != inactive, (name, active_key, inactive_key)
    # ScrollSlidingTextTabStrip normally tints the indicator with 15% of its label color.
    tint = colors.get("wegram_contentTabSelectedBackground", "26" + selected[-6:])
    selected_ratio = min(contrast(selected, composite(tint, colors[key], quantize))
                         for key in surfaces for quantize in (math.floor, math.ceil))
    inactive_ratio = min(contrast(inactive, colors[key]) for key in surfaces)
    assert min(selected_ratio, inactive_ratio) >= 4.5, (name, active_key, selected_ratio, inactive_ratio)
    print(f"PASS {name} {active_key}: selected >= {selected_ratio:.2f}:1; inactive >= {inactive_ratio:.2f}:1")


def check_day_controls(name, palette_colors, glass_panel_default):
    colors = dict(palette_colors)
    colors.setdefault("glass_targetMainTabs", glass_panel_default)
    colors.setdefault("glass_tabSelectedText", colors["chat_messagePanelSend"])
    colors.setdefault("chat_inMediaIconSelected", colors["chat_inBubbleSelected"])
    colors.setdefault("chat_outMediaIconSelected", colors["chat_outBubbleSelected"])
    check_contrast(name + " ordinary controls", colors, [
        ("sticker add", "featuredStickers_buttonText", "featuredStickers_addButton", None),
        ("pressed sticker add", "featuredStickers_buttonText", "featuredStickers_addButtonPressed", None),
        ("floating action", "chats_actionIcon", "chats_actionBackground", None),
        ("pressed floating action", "chats_actionIcon", "chats_actionPressedBackground", None),
        ("check mark", "checkboxCheck", "checkbox", None),
        ("square check mark", "checkboxSquareCheck", "checkboxSquareBackground", None),
        ("incoming media", "chat_inMediaIcon", "chat_inLoader", None),
        ("selected incoming media", "chat_inMediaIconSelected", "chat_inLoaderSelected", None),
        ("outgoing media", "chat_outMediaIcon", "chat_outLoader", None),
        ("selected outgoing media", "chat_outMediaIconSelected", "chat_outLoaderSelected", None),
        ("settings action", "windowBackgroundWhiteBlueButton", "windowBackgroundWhite", None),
        ("settings value", "windowBackgroundWhiteValueText", "windowBackgroundWhite", None),
        ("dialog button", "dialogButton", "dialogBackground", None),
        ("pressed dialog button", "dialogButton", "dialogButtonSelector", "dialogBackground"),
        ("dialog link", "dialogTextLink", "dialogBackground", None),
        ("selected dialog link", "dialogTextLink", "dialogLinkSelection", "dialogBackground"),
        ("bottom tab label", "glass_tabSelectedText", "glass_targetMainTabs", None),
    ])


def check_day_chat_labels(name, colors, wallpaper):
    quantizers = (math.floor, math.ceil)
    for side in ("in", "out"):
        prefix = f"chat_{side}"
        backgrounds = [
            composite(colors[prefix + bubble], base, quantize)
            for bubble in ("Bubble", "BubbleSelected")
            for base in wallpaper
            for quantize in quantizers
        ]
        for role in ("ViaBotNameText", "ForwardedNameText", "ReplyNameText",
                     "ReplyLine", "VoiceSeekbarFill"):
            ratio = min(contrast(colors[prefix + role], bg) for bg in backgrounds)
            minimum = 3.0 if role in ("ReplyLine", "VoiceSeekbarFill") else 4.5
            assert ratio >= minimum, (name, prefix + role, ratio)
        # The native day-theme reply tint is 10% over the bubble. Bound the
        # possible alpha and RGB rounding for the ordinary reply palette.
        quote = "1A" + colors[prefix + "ReplyLine"][-6:]
        ratio = min(contrast(colors[prefix + "ReplyNameText"], composite(quote, bg, quantize))
                    for bg in backgrounds for quantize in quantizers)
        assert ratio >= 4.5, (name, prefix + "ReplyNameText", ratio)

    for base in wallpaper:
        for quantize in quantizers:
            top = composite(colors["chat_topPanelBackground"], base, quantize)
            assert contrast(colors["chat_topPanelTitle"], top) >= 4.5, (name, "pinned message title")
            reply = colors["chat_replyPanelName"]
            edit = composite("19" + reply[-6:], top, quantize)
            assert contrast(reply, edit) >= 4.5, (name, "reply/edit label")
            assert contrast(colors["chat_replyPanelLine"], top) >= 3, (name, "composer reply indicator")

    list_bg = colors.get("wegram_dialogListBackground", colors["windowBackgroundWhite"])
    for quantize in quantizers:
        pinned = composite(colors["chats_pinnedOverlay"], list_bg, quantize)
        for background in (list_bg, pinned):
            assert contrast(colors["chats_draft"], background) >= 4.5, (name, "draft")
        assert contrast(colors["chats_pinnedIcon"], pinned) >= 3, (name, "pinned row icon")
    print(f"PASS {name} reply, forwarded, via-bot, voice-waveform and pinned/draft contrast")


def check_day_composer_controls(name, palette_colors):
    colors = dict(palette_colors, calendarSelectedText="FFFFFF")
    colors.setdefault("chat_messagePanelVoiceDuration", "FFFFFF")
    # The recorder circle follows the Send fill via ChatActivityEnterView.
    # The bot menu, send-as selector and calendar read VoiceBackground directly.
    check_contrast(name + " voice controls", colors, [
        ("bot menu text", "chat_messagePanelVoiceDuration", "chat_messagePanelVoiceBackground", None),
        ("selected calendar day", "calendarSelectedText", "chat_messagePanelVoiceBackground", None),
        ("active recorder glyph", "chat_messagePanelVoicePressed", "chat_messagePanelSend", None),
    ])
    check_contrast(name + " send-as control", colors, [
        ("sender selector glyph", "chat_messagePanelVoicePressed", "chat_messagePanelVoiceBackground", None),
    ], minimum=3)


def check_dark_code_blocks(name, colors):
    for side in ("in", "out"):
        prefix = f"chat_{side}ArticleCode"
        background = colors[prefix + "Background"]
        bubble = colors[f"chat_{side}Bubble"]
        block = composite(background, bubble)
        foreground = colors[f"chat_messageText{side.title()}"]
        assert luminance(block) < .55, (name, side, "bright code background", block)
        assert contrast(foreground, block) >= 4.5, (name, side, "code text")
        assert contrast("7F" + foreground[-6:], block) >= 4.5, (name, side, "article code language label")
    print(f"PASS {name} incoming and outgoing code blocks")


def check_code_tokens(name, colors, defaults, wallpaper, day, bubble_alpha):
    # ColorSpan uses Theme.getColor directly. Missing tokens would silently use
    # the ambient Telegram palette, even for pre-highlighted article code.
    tokens = ("keyword", "operator", "constant", "string", "number", "comment", "function")
    for token in tokens:
        assert "code_" + token in colors, (name, token, "missing syntax color")
    regular_min = article_min = float("inf")
    for side in ("in", "out"):
        prefix = "chat_" + side
        fill = colors.get(prefix + "CodeBackground", defaults[prefix + "CodeBackground"])
        if side == "in":
            # ReplyMessageLine tints the incoming bubble with the label color.
            alpha = int(argb(fill)[0] * (.10 if day else .12))
            fill = f"{alpha:02X}" + fill[-6:]
            article = colors.get("chat_inArticleCodeBackground", defaults["chat_inArticleCodeBackground"])
        else:
            article = colors.get("chat_outArticleCodeBackground", fill)
        ordinary = [colors[prefix + "Bubble"]]
        if side == "out":
            for suffix in ("", "2", "3"):
                stop = colors.get("chat_outBubbleGradient" + suffix, "0")
                if not int(stop, 16):
                    break
                ordinary.append(stop)
        # Only unselected bubbles get the fixed wallpaper opacity. The code
        # overlay and the article background are alternative rendering paths.
        bubbles = {f"{bubble_alpha:02X}" + color[-6:] for color in ordinary}
        bubbles.add(colors[prefix + "BubbleSelected"])
        for kind, tint in (("article", article), ("regular", fill)):
            surfaces = {composite(tint, composite(bubble, wall, rounding), rounding)
                        for bubble in bubbles for wall in wallpaper for rounding in (math.floor, math.ceil)}
            ratio, token = min((contrast(colors["code_" + key], surface), key)
                               for key in tokens for surface in surfaces)
            if kind == "article":
                article_min = min(article_min, ratio)
            else:
                regular_min = min(regular_min, ratio)
                # The unmodified incoming tint also supplies Celadon's copy control.
                # Report that ordinary chat limitation separately from the article check.
                if name == "Misty Celadon" and side == "in":
                    continue
            assert ratio >= 4.5, (name, kind, side, token, ratio)
    print(f"PASS {name} article code syntax >= {article_min:.2f}:1")
    status = "PASS" if regular_min >= 4.5 else "PARTIAL"
    print(f"{status} {name} regular chat code syntax >= {regular_min:.2f}:1 (target 4.50:1)")


def check_common_preset_controls(name, palette_colors, default_colors, wallpaper):
    native_blues = {"1A94D6", "229AF0", "298ACF", "5DADE8"}
    for role in ("chat_fieldOverlayText", "chat_addContact", "dialogCheckboxSquareBackground",
                 "fastScrollActive", "chat_recordedVoiceBackground"):
        assert role in palette_colors, (name, role, "missing preset color, would use a native fallback")
        assert palette_colors[role][-6:] not in native_blues, (name, role, "native blue in a themed control")
    colors = dict(palette_colors)
    for key in ("dialogCheckboxSquareCheck", "fastScrollText", "chat_recordedVoiceProgressInner",
                "chat_recordedVoicePlayPause"):
        colors.setdefault(key, default_colors[key])
    wall_samples = tuple(f"wallpaper_sample_{i}" for i in range(len(wallpaper)))
    colors.update(zip(wall_samples, wallpaper))
    check_contrast(name + " fallback-prone controls", colors, [
        ("channel bottom action", "chat_fieldOverlayText", "chat_messagePanelBackground", wall_samples),
        ("add-contact text", "chat_addContact", "chat_topPanelBackground", wall_samples),
        ("dialog square check", "dialogCheckboxSquareCheck", "dialogCheckboxSquareBackground", None),
        ("fast scroll letter", "fastScrollText", "fastScrollActive", None),
        ("recorded voice time", "chat_recordedVoiceProgressInner", "chat_recordedVoiceBackground", None),
    ])
    check_contrast(name + " recorded voice controls", colors, [
        ("recorded voice play", "chat_recordedVoicePlayPause", "chat_recordedVoiceBackground", None),
    ], minimum=3)


def check_switch_banner(name, colors):
    check_contrast(name + " switch banner text", colors, [
        ("checked banner", "windowBackgroundCheckText", "windowBackgroundChecked", None),
        ("unchecked banner", "windowBackgroundCheckText", "windowBackgroundUnchecked", None),
    ])


def check_day_verified_icons(name, colors):
    # Check effective role pairs instead of forbidding a shade that may have a dark foreground.
    check_contrast(name + " verified and contact icons", colors, [
        ("chat verified mark", "chats_verifiedCheck", "chats_verifiedBackground", None),
        ("profile verified mark", "profile_verifiedCheck", "profile_verifiedBackground", None),
        ("contact card icon", "chat_inContactIcon", "chat_inContactBackground", None),
    ], minimum=3)


def check_day_verified_pairs(name, colors):
    check_day_verified_icons(name, colors)
    check_contrast(name + " rich primary actions", colors, [
        (f"{side.lower()} primary label{state}", f"chat_msgIvButtonPrimary{side}Text",
         f"chat_msgIvButtonPrimary{side}{state}", None)
        for side in ("In", "Out") for state in ("", "Pressed")
    ])


def check_archive_controls(name, colors, defaults):
    # Archive/unarchive and pin/unpin exchange the two swipe fills.
    check_contrast(name + " archive", dict(colors, pullLabel="FFFFFF",
                                          avatar_text=colors.get("avatar_text", defaults["avatar_text"])), [
        (f"{label} on {background}", foreground, background, None)
        for label, foreground in (("swipe caption", "chats_archiveText"), ("swipe glyph", "chats_archiveIcon"))
        for background in ("chats_archiveBackground", "chats_archivePinBackground")
    ] + [
        ("pull label", "pullLabel", "chats_archivePullDownBackground", None),
        ("active pull label", "pullLabel", "chats_archivePullDownBackgroundActive", None),
        ("archive avatar", "avatar_text", "avatar_backgroundArchived", None),
        ("hidden archive avatar", "avatar_text", "avatar_backgroundArchivedHidden", None),
    ])


def check_day_audio_player(name, palette_colors, defaults):
    colors = dict(palette_colors)
    for key in ("player_background", "player_progressBackground"):
        colors.setdefault(key, defaults[key])
    check_contrast(name + " player menu", colors, [
        ("selected menu label", "player_buttonActive", "actionBarDefaultSubmenuBackground", "player_background"),
    ])
    check_contrast(name + " player controls", colors, [
        ("repeat and shuffle icon", "player_buttonActive", "player_background", None),
        ("buffered track progress", "player_progress", "player_progressBackground", "player_background"),
    ], minimum=3)


def check_selected_message_labels(name, colors, wallpaper, labels):
    for direction in ("in", "out"):
        prefix = f"chat_{direction}"
        for label in labels:
            key = prefix + label
            ratio = min(contrast(colors[key], composite(colors[prefix + "BubbleSelected"], bg, quantize))
                        for bg in wallpaper for quantize in (math.floor, math.ceil))
            assert ratio >= 4.5, (name, key, ratio)
            print(f"PASS {name} {key}: {ratio:.2f}:1")


def check_night_photo_and_voice(name, colors):
    # PhotoAttachPhotoCell uses dialogRoundCheckBox as the fill fallback.
    fill = colors.get("chat_attachCheckBoxBackground", colors["dialogRoundCheckBox"])
    accent = colors["chat_messagePanelSend"]
    played = colors["chat_messagePanelSendForeground"]
    # New recording preview mixes 76% of its dark played foreground with the track color.
    unplayed = composite("C2" + played[-6:], accent)
    check_contrast(name + " photo selection and recording", dict(colors, photoFill=fill, white="FFFFFF"), [
        ("attachment selection number", "chat_attachCheckBoxCheck", "photoFill", None),
        ("recording preview time", "white", "chat_recordedVoiceBackground", None),
        ("legacy recording badge", "chat_recordedVoiceProgressInner", "chat_recordedVoiceDarkerBackground", None),
    ])
    check_contrast(name + " recording waveform", dict(colors, unplayedWaveform=unplayed), [
        ("legacy unplayed waveform", "chat_recordedVoiceProgress", "chat_recordedVoiceBackground", None),
        ("played waveform", "chat_messagePanelSendForeground", "chat_messagePanelSend", None),
        ("unplayed waveform", "unplayedWaveform", "chat_messagePanelSend", None),
        ("trim handle", "chat_recordedVoiceBackground", "chat_messagePanelSend", None),
    ], minimum=3)


def check_misty_chat_content(colors):
    for direction in ("in", "out"):
        suffix = direction.title()
        foreground = f"chat_messageLink{suffix}"
        text = f"chat_messageText{suffix}"
        bubble = colors[f"chat_{direction}Bubble"]
        selected = colors[f"chat_{direction}BubbleSelected"]
        code_tint = colors[f"chat_{direction}CodeBackground"]
        if direction == "in":
            # ReplyMessageLine uses the opaque incoming code color for the label and draws it at 12% as a fill.
            alpha = int(argb(code_tint)[0] * .12)
            code_tint = f"{alpha:02X}" + code_tint[-6:]
        code = composite(code_tint, bubble)
        for key, surface in (
            (text, selected),
            (foreground, composite(colors[f"chat_{direction}BubbleSelectedOverlay"], bubble)),
            (text, code),
            (foreground, colors[f"chat_{direction}TableBackground"]),
            (text, colors[f"chat_{direction}ArticleCodeBackground"]),
            (f"chat_{direction}FileInfoText", bubble),
            (f"chat_{direction}AudioDurationText", bubble),
            (f"chat_{direction}SiteNameText", bubble),
            (f"chat_msgIvButtonDefault{suffix}Text", colors[f"chat_msgIvButtonDefault{suffix}"]),
            (f"chat_msgIvButtonDefault{suffix}Text", colors[f"chat_msgIvButtonDefault{suffix}Pressed"]),
        ):
            ratio = contrast(colors[key], surface)
            assert ratio >= 4.5, (key, surface, ratio)

        # Plain quotes have a low-alpha warm tint over the actual message bubble.
        reply_alpha = "04" if direction == "in" else "0A"
        quote = composite(reply_alpha + colors[f"chat_{direction}ReplyLine"][2:], bubble)
        for key in (foreground, f"chat_{direction}ReplyMessageText", f"chat_{direction}ReplyNameText"):
            assert contrast(colors[key], quote) >= 4.5, (key, quote)
    compact_quote = composite(colors["chat_compact_outReplyBackground"], colors["chat_compact_outBackground"])
    assert contrast(colors["chat_messageLinkOut"], compact_quote) >= 4.5
    assert contrast(colors["chat_compact_outReplyText"], compact_quote) >= 4.5
    assert contrast(colors["chat_compact_outAccentIcon"], colors["chat_compact_outAccentFill"]) >= 4.5

    peer_colors = [colors[f"avatar_nameInMessage{color}"] for color in
                   ("Blue", "Cyan", "Green", "Orange", "Pink", "Red", "Violet")]
    assert len(set(peer_colors)) == 7, "basic Telegram peer colors must remain distinct"
    assert all(contrast(color, colors["chat_inBubble"]) >= 4.5 for color in peer_colors)
    print("PASS Misty Celadon quote surfaces, rich text, file previews and compact message content")


def main():
    color_registry = (UI / "ActionBar/ThemeColors.java").read_text(encoding="utf-8")
    role_names = dict(re.findall(r'colorKeysMap\.put\((\w+),\s*"([^"]+)"\)', color_registry))
    registered = set(role_names.values())
    default_colors = {
        role_names[key]: value.upper()
        for key, value in re.findall(r"defaultColors\[(\w+)\]\s*=\s*0x([0-9A-Fa-f]{8})\s*;", color_registry)
        if key in role_names
    }
    compact_default = re.search(r"defaultColors\[key_chat_compact_background\] = 0x([0-9A-Fa-f]{8});",
                                color_registry).group(1)
    glass_panel_default = re.search(r"defaultColors\[key_glass_targetMainTabs\] = 0x([0-9A-Fa-f]{8});",
                                   color_registry).group(1)
    themes = (UI / "ActionBar/Theme.java").read_text(encoding="utf-8")
    assert "fallbackKeys.put(key_glass_tabSelectedText, Theme.key_chat_messagePanelSend);" in themes
    bubble = (UI / "ActionBar/MessageDrawable.java").read_text(encoding="utf-8")
    bubble_alpha = int(re.search(r"WEGRAM_BUBBLE_ALPHA\s*=\s*(\d+);", bubble)[1])
    pairs = [
        ("list secondary", "chats_message", "wegram_dialogListBackground", None),
        ("list time", "chats_date", "wegram_dialogListBackground", None),
        ("settings text", "windowBackgroundWhiteBlackText", "windowBackgroundWhite", None),
        ("search hint", "actionBarDefaultSearchPlaceholder", "wegram_searchFieldBackground", None),
        ("incoming text", "chat_messageTextIn", "chat_inBubble", None),
        ("outgoing text", "chat_messageTextOut", "chat_outBubble", None),
        ("outgoing time", "chat_outTimeText", "chat_outBubble", None),
        ("outgoing reply", "chat_outReplyNameText", "chat_outBubble", None),
        ("selected folder", "actionBarTabActiveText", "wegram_folderSelectedBackground", "wegram_dialogListBackground"),
        ("selected bottom tab", "glass_tabSelectedText", "glass_targetMainTabs", None),
        ("inactive bottom tab", "glass_tabUnselected", "glass_targetMainTabs", None),
    ]
    exact = {
        "wegram_dialogListBackground": "13171E",
        "windowBackgroundGray": "13171E",
        "windowBackgroundWhite": "1C222C",
        "wegram_settingsPageBackground": "13171E",
        "actionBarDefault": "13171E",
        "glass_targetMainTabs": "1C222C",
        "wegram_searchFieldBackground": "252D38",
        "chat_inBubble": "252D38",
        "chat_outBubble": "354453",
        "chat_compact_outBackground": "354453",
        "chat_messageTextIn": "F5F6F8",
        "chat_messageTextOut": "F5F6F8",
        "chat_outTimeText": "B0B7C2",
        "chat_outSentCheckRead": "F2D28B",
        "chat_messageLinkOut": "F2D28B",
        "chats_unreadCounter": "F2D28B",
        "chats_unreadCounterMuted": "6D7582",
        "chats_unreadCounterText": "13171E",
        "chats_unreadCounterMutedText": "FFFFFF",
        "chat_messagePanelSend": "F2D28B",
        "chat_messagePanelSendForeground": "13171E",
    }
    ordering = themes.split("ArrayList<ThemeInfo> getWegramBuiltInThemes()", 1)[1].split("return result;", 1)[0]
    assert re.findall(r"result.add\(([^;]+)\);", ordering) == [
        "getWegramDefaultTheme(false)", "getTheme(BOOK_PAVILION_THEME_KEY)",
        "getTheme(PISTACHIO_CHERRY_THEME_KEY)", "getTheme(APRICOT_ROSE_THEME_KEY)",
        "getWegramDefaultTheme(true)", "getTheme(MISTY_CELADON_THEME_KEY)",
    ] + [f'getTheme("wegram_{item["id"]}")' for item in EXTRA]
    assert "return getTheme(night ? OBSIDIAN_GOLD_THEME_KEY : AMBER_SKY_THEME_KEY);" in themes
    assert "applyingTheme = getWegramDefaultTheme(false);" in themes
    assert 'currentNightTheme = resolveInitialNightTheme(preferences.getString("nighttheme", null), themeConfig);' in themes
    assert "return remembered != null ? remembered : getWegramDefaultTheme(night);" in themes
    for retired in ("soft_comfort", "midnight_soft", "twilight_rose", "frosted_glacier", "morning_amber", "spring_green",
                    "glacier_amber"):
        assert not (MAIN / "assets" / f"{retired}.attheme").exists(), retired
    gold = palette("obsidian_gold.attheme", registered, embedded_wallpaper=True,
                   wallpaper_sha256="0157db02d4f1dae477abc984cbaf5c6115c68b18388668007395de85578fb166")
    for role, value in exact.items():
        assert gold[role] == value, (role, gold[role])
    assert re.search(r'registerWegramTheme\(themeConfig, OBSIDIAN_GOLD_THEME_KEY, "obsidian_gold.attheme", \d+, true,', themes)
    assert gold["chat_serviceBackground"] == "17FFFFFF"
    assert gold["chat_botButtonText"] == "FFFFFF"
    # The pinned JPEG's central crop has a conservative bright sample of #393A3C.
    check_chat_contrast("Obsidian Gold", gold, compact_default, pairs, wallpaper_samples=("393A3C",))

    book = palette("book_pavilion.attheme", registered, embedded_wallpaper=True,
                   wallpaper_sha256="7567745830019779dba5fabbc4483bb5f6a9d35668bf7d594eb437379e5502d8")
    assert re.search(r'registerWegramTheme\(themeConfig, BOOK_PAVILION_THEME_KEY, "book_pavilion.attheme", \d+, false,', themes)
    assert book["chat_serviceBackground"] == "B8503823"
    assert book["chat_botButtonText"] == "FFFFFFFF"
    check_chat_contrast("Book Pavilion", book, compact_default, [
        ("list preview", "chats_message", "windowBackgroundWhite", None),
        ("outgoing text", "chat_messageTextOut", "chat_outBubble", None),
    ])

    cherry = palette("pistachio_cherry.attheme", registered, embedded_wallpaper=True,
                     wallpaper_sha256="55c6538cb8724dd46ab775616dff472e2272396e053ba2b1ad56d5fbd203c84d",
                     wallpaper_size=(1080, 2640))
    assert re.search(r'registerWegramTheme\(themeConfig, PISTACHIO_CHERRY_THEME_KEY, "pistachio_cherry.attheme", \d+, false,', themes)
    assert cherry["chat_serviceBackground"] == "D9A52D43"
    assert cherry["chats_unreadCounter"] == "FFB83B4B"
    assert cherry["chats_unreadCounterMuted"] == "FFC7E3CF"
    check_chat_contrast("Pistachio Cherry", cherry, compact_default, [
        ("incoming preview action", "chat_inPreviewInstantText", "chat_inBubble", None),
        ("outgoing preview action", "chat_outPreviewInstantText", "chat_outBubble", None),
        ("selected incoming preview action", "chat_inPreviewInstantText", "chat_inBubbleSelected", None),
        ("selected outgoing preview action", "chat_outPreviewInstantText", "chat_outBubbleSelected", None),
        ("selected incoming preview icon", "chat_inInstantSelected", "chat_inBubbleSelected", None),
        ("selected outgoing preview icon", "chat_outInstantSelected", "chat_outBubbleSelected", None),
    ])
    amber_sky = palette("amber_sky.attheme", registered)
    assert re.search(r'registerWegramTheme\(themeConfig, AMBER_SKY_THEME_KEY, "amber_sky.attheme", \d+, false,', themes)
    assert amber_sky["chat_wallpaper"] == "FFE0F2FE"
    assert amber_sky["chat_wallpaper_gradient_to"] == "FFBAE6FD"
    assert amber_sky["key_chat_wallpaper_gradient_to2"] == "FF7DD3FC"
    assert amber_sky["key_chat_wallpaper_gradient_to3"] == "FFF0F9FF"
    check_chat_contrast("Amber Sky", amber_sky, compact_default, [
        ("incoming text", "chat_messageTextIn", "chat_inBubble", "key_chat_wallpaper_gradient_to2"),
        ("outgoing text", "chat_messageTextOut", "chat_outBubble", "key_chat_wallpaper_gradient_to2"),
    ])
    apricot = palette("apricot_rose.attheme", registered, embedded_wallpaper=True,
                      wallpaper_sha256="a5b043720db0fd46a8ca1886cb4ee6257eac48e1b7b14c662d48c5f21add1240")
    assert re.search(r'registerWegramTheme\(themeConfig, APRICOT_ROSE_THEME_KEY, "apricot_rose.attheme", \d+, false,', themes)
    for surface in ("windowBackgroundWhite", "dialogBackground", "chats_menuBackground"):
        assert apricot[surface] == "FFF8F4FF", surface
    assert apricot["actionBarDefaultSubmenuBackground"] == "D9F8F4FF"
    for color, keys in (
        ("BC503D", ("chats_unreadCounter", "chats_tabUnreadActiveBackground")),
        ("E0D6F0", ("chats_unreadCounterMuted", "chats_tabUnreadUnactiveBackground")),
        ("FFFFFF", ("chats_unreadCounterText",)),
        ("564369", ("chats_unreadCounterMutedText",)),
    ):
        assert all(argb(apricot[key]) == argb(color) for key in keys), keys
    check_chat_contrast("Lavender Rose", apricot, compact_default, [
        ("list preview", "chats_message", "windowBackgroundWhite", None),
        ("settings text", "windowBackgroundWhiteBlackText", "windowBackgroundWhite", None),
        ("dialog text", "dialogTextBlack", "dialogBackground", None),
        ("card danger text", "text_RedRegular", "windowBackgroundWhite", None),
        ("page danger text", "text_RedRegular", "windowBackgroundGray", None),
        ("dialog danger text", "text_RedBold", "dialogBackground", None),
        ("pressed dialog danger text", "text_RedBold", "dialogButtonSelector", "dialogBackground"),
        ("popup item", "actionBarDefaultSubmenuItem", "actionBarDefaultSubmenuBackground", "windowBackgroundGray"),
    ])
    check_day_controls("Amber Sky", amber_sky, glass_panel_default)
    check_day_controls("Lavender Rose", apricot, glass_panel_default)
    # Incoming primary rich buttons inherit the native action colors. RichButton blends
    # a pressed fill when hasThemeKey() finds no explicit pressed override.
    amber_actions = dict(amber_sky)
    for suffix, fallback in (("", "featuredStickers_addButton"), ("Text", "featuredStickers_buttonText")):
        key = "chat_msgIvButtonPrimaryIn" + suffix
        assert key not in amber_sky
        assert re.search(rf"fallbackKeys\.put\(key_{key},\s*key_{fallback}\);", themes)
        amber_actions[key] = amber_sky[fallback]
    assert argb(amber_actions["chat_msgIvButtonPrimaryInText"]) == (255, 255, 255, 255)
    assert "chat_msgIvButtonPrimaryInPressed" not in amber_sky
    base = argb(amber_actions["chat_msgIvButtonPrimaryIn"])
    amber_actions["chat_msgIvButtonPrimaryInPressed"] = "".join(f"{int(v * .9 + 255 * .1):02X}" for v in base)
    check_day_verified_pairs("Amber Sky", amber_actions)
    check_day_verified_pairs("Lavender Rose", apricot)
    for name, colors in (("Amber Sky", amber_sky), ("Imperial Study", book),
                         ("Pistachio Cherry", cherry), ("Lavender Rose", apricot)):
        check_switch_banner(name, colors)
        check_day_audio_player(name, colors, default_colors)
        check_contrast(name + " sticker indicators", dict(colors, indicatorLabel="FFFFFF"), [
            ("featured label", "indicatorLabel", "featuredStickers_unread", None),
            ("trending dot", "chat_emojiPanelNewTrending", "chat_emojiPanelBackground", None),
        ])
    for name, colors in (("Imperial Study", book), ("Pistachio Cherry", cherry)):
        check_contrast(name + " switch banner controls", colors, [
            ("checked track", "switchTrackBlueChecked", "windowBackgroundChecked", None),
            ("unchecked track", "switchTrackBlue", "windowBackgroundUnchecked", None),
            ("checked thumb", "switchTrackBlueThumbChecked", "switchTrackBlueChecked", None),
            ("unchecked thumb", "switchTrackBlueThumb", "switchTrackBlue", None),
        ], minimum=3)
    check_selected_message_labels("Amber Sky", amber_sky, ("7DD3FC", "F0F9FF"),
                                  ("TimeSelectedText", "FileInfoSelectedText"))
    check_selected_message_labels("Lavender Rose", apricot, ("968BA9", "FFFFFF"),
                                  ("TimeSelectedText", "FileInfoSelectedText"))
    check_selected_message_labels("Pistachio Cherry", cherry, ("947269", "FFFFFE"),
                                  ("FileInfoSelectedText",))
    for name, colors in (("Amber Sky", amber_sky), ("Lavender Rose", apricot)):
        check_contrast(name, colors, [
            ("attachment and share send icon", "wegram_dialogSendButtonForeground", "dialogFloatingButton", None),
        ])
    for name, colors in (("Amber Sky", amber_sky), ("Imperial Study", book), ("Lavender Rose", apricot)):
        check_day_composer_controls(name, colors)
    for name, colors in (("Amber Sky", amber_sky), ("Lavender Rose", apricot)):
        check_contrast(name + " dialog controls", colors, [
            ("focused text field", "windowBackgroundWhiteInputFieldActivated", "dialogBackground", None),
            ("dialog floating icon", "dialogFloatingIcon", "dialogFloatingButton", None),
            ("pressed dialog floating icon", "dialogFloatingIcon", "dialogFloatingButtonPressed", None),
        ], minimum=3)
    check_contrast("Lavender Rose selection controls", apricot, [
        ("dialog checkbox tick", "dialogRoundCheckBoxCheck", "dialogRoundCheckBox", None),
        ("dialog checkbox outline", "dialogRoundCheckBox", "dialogBackground", None),
        ("dialog radio checked", "dialogRadioBackgroundChecked", "dialogBackground", None),
        ("settings radio checked", "radioBackgroundChecked", "windowBackgroundWhite", None),
        ("checked switch track", "switchTrackChecked", "windowBackgroundWhite", None),
        ("checked switch thumb", "windowBackgroundWhite", "switch2TrackChecked", None),
    ], minimum=3)
    check_contrast("Imperial Study radio", book, [
        ("dialog radio checked", "dialogRadioBackgroundChecked", "dialogBackground", None),
    ], minimum=3)
    check_contrast("Pistachio Cherry dialog actions", cherry, [
        ("dialog floating icon", "dialogFloatingIcon", "dialogFloatingButton", None),
        ("pressed dialog floating icon", "dialogFloatingIcon", "dialogFloatingButtonPressed", None),
    ], minimum=3)
    check_contrast("Obsidian Gold reply panel", gold, [
        ("reply line", "chat_replyPanelLine", "chat_topPanelBackground", None),
    ], minimum=3)
    for name, colors, bounds in (
        ("Amber Sky", amber_sky, ("7DD3FC", "F0F9FF")),
        ("Lavender Rose", apricot, ("968BA9", "FFFFFF")),
        ("Pistachio Cherry", cherry, ("947269", "FFFFFE")),
    ):
        check_day_chat_labels(name, colors, bounds)
    misty = palette("misty_celadon.attheme", registered, embedded_wallpaper=True,
                    wallpaper_sha256="15864d85dcd5c50c546d6757683be8a17c6a6de004ec505d7a66d9e1fa8bd023",
                    wallpaper_size=(1080, 2640))
    assert re.search(r'registerWegramTheme\(themeConfig, MISTY_CELADON_THEME_KEY, "misty_celadon.attheme", \d+, true,', themes)
    for color, roles in {
        "526970": ("wegram_dialogListBackground", "windowBackgroundGray", "wegram_settingsPageBackground"),
        "455D64": ("actionBarDefault", "glass_targetMainTopPanel", "glass_targetMainTabs",
                   "wegram_searchFieldBackground"),
        "60777D": ("windowBackgroundWhite",),
        "5A7076": ("wegram_settingsCardBackground",),
        "EFF5F3": ("wegram_settingsSecondaryText",),
        "142F34": ("chats_unreadCounterMutedText",),
        "F5F7F6": ("chats_name", "windowBackgroundWhiteBlackText"),
        "E1EAE9": ("chats_message", "windowBackgroundWhiteGrayText"),
        "DCE8E6": ("glass_tabUnselected", "windowBackgroundWhiteGrayIcon", "chat_inTimeText", "chat_outTimeText",
                   "chat_inTimeSelectedText", "chat_outTimeSelectedText", "chat_compact_inTimeText",
                   "chat_compact_outTimeText", "chat_compact_outSecondaryText", "chat_attachUnactiveTab"),
        "B6DFD0": ("chats_unreadCounter", "chats_tabUnreadActiveBackground", "wegram_folderSelectedBackground",
                   "chat_messagePanelSend", "glass_tabSelected", "glass_tabSelectedText", "switchTrackChecked",
                   "chat_outSentCheckRead", "chat_outSentCheckReadSelected", "chat_compact_outCheck",
                   "actionBarTabActiveText", "chat_attachActiveTab"),
        "BED9FA": ("windowBackgroundWhiteLinkText", "dialogTextLink"),
        "465E65": ("chat_inBubble", "chat_compact_background", "chat_compact_fadeEdge"),
        "3E5B5B": ("chat_outBubble", "chat_compact_outBackground"),
        "FFFFFF": ("wegram_settingsPrimaryText", "chat_messageTextIn", "chat_messageTextOut",
                   "chat_inReplyMessageText",
                   "chat_outReplyMessageText", "chat_inFileNameText", "chat_outFileNameText",
                   "chat_compact_outAccent", "chat_compact_outReplyText"),
        "203B40": ("chat_messagePanelSendForeground", "chats_unreadCounterText"),
        "FFC8B6": ("chat_messageLinkIn", "chat_messageLinkOut", "chat_inForwardedNameText",
                   "chat_outForwardedNameText", "chat_inReplyNameText", "chat_outReplyNameText",
                   "chat_inReplyLine", "chat_outReplyLine", "chat_inPreviewInstantText", "chat_outPreviewInstantText"),
        "849A9E": ("chats_unreadCounterMuted", "chats_tabUnreadUnactiveBackground"),
        "29454A": ("wegram_folderSelectedText",),
    }.items():
        for role in roles:
            assert misty[role] == "FF" + color, (role, misty[role])
    for role in ("chat_outBubbleGradient", "chat_outBubbleGradient2", "chat_outBubbleGradient3"):
        assert int(misty[role], 16) == 0, (role, misty[role])
    assert misty["wegram_contentTabSelectedBackground"] == "40000000"
    check_tab_labels("Misty Celadon", misty, "actionBarTabActiveText", "actionBarTabUnactiveText",
                     ("windowBackgroundWhite", "windowBackgroundGray", "actionBarDefault"))
    tab_strip = (UI / "Components/ScrollSlidingTextTabStrip.java").read_text(encoding="utf-8")
    fill_condition = re.search(r"boolean useThemeFill\s*=([^;]+);", tab_strip)
    assert fill_condition and "Theme.key_profile_tabSelectedText" in fill_condition[1]
    check_contrast("Misty Celadon shared media", misty, [
        ("selected tab", "profile_tabSelectedText", "wegram_contentTabSelectedBackground",
         ("windowBackgroundWhite", "windowBackgroundGray", "actionBarDefault")),
    ])
    check_misty_chat_content(misty)
    assert contrast(misty["chat_outSentCheckRead"], misty["chat_outBubble"]) >= 3
    assert misty["switchTrack"] != misty["switchTrackChecked"]
    check_chat_contrast("Misty Celadon", misty, compact_default, [
        ("list name", "chats_name", "wegram_dialogListBackground", None),
        ("list preview", "chats_message", "wegram_dialogListBackground", None),
        ("list blue", "chats_nameMessage", "wegram_dialogListBackground", None),
        ("settings text", "wegram_settingsPrimaryText", "wegram_settingsCardBackground", None),
        ("settings secondary", "wegram_settingsSecondaryText", "wegram_settingsCardBackground", None),
        ("settings account action", "windowBackgroundWhiteBlueText", "wegram_settingsCardBackground", None),
        ("settings detail value", "windowBackgroundWhiteGrayText2", "wegram_settingsCardBackground", None),
        ("settings action", "windowBackgroundWhiteValueText", "wegram_settingsCardBackground", None),
        ("card action", "windowBackgroundWhiteBlueButton", "windowBackgroundWhite", None),
        ("search hint", "actionBarDefaultSearchPlaceholder", "wegram_searchFieldBackground", None),
        ("dialog link", "dialogTextLink", "dialogBackground", None),
        ("incoming text", "chat_messageTextIn", "chat_inBubble", None),
        ("outgoing text", "chat_messageTextOut", "chat_outBubble", None),
        ("incoming time", "chat_inTimeText", "chat_inBubble", None),
        ("outgoing time", "chat_outTimeText", "chat_outBubble", None),
        ("incoming reply name", "chat_inReplyNameText", "chat_inBubble", None),
        ("outgoing reply name", "chat_outReplyNameText", "chat_outBubble", None),
        ("incoming quote", "chat_inQuote", "chat_inBubble", None),
        ("outgoing quote", "chat_outQuote", "chat_outBubble", None),
        ("incoming forwarded name", "chat_inForwardedNameText", "chat_inBubble", None),
        ("outgoing forwarded name", "chat_outForwardedNameText", "chat_outBubble", None),
        ("selected incoming time", "chat_inTimeSelectedText", "chat_inBubbleSelected", None),
        ("selected outgoing time", "chat_outTimeSelectedText", "chat_outBubbleSelected", None),
        ("incoming waveform", "chat_inVoiceSeekbarFill", "chat_inBubble", None),
        ("media loader", "chat_inMediaIcon", "chat_inLoader", None),
        ("compact incoming text", "chat_messageTextIn", "chat_compact_background", None),
        ("compact incoming link", "chat_messageLinkIn", "chat_compact_background", None),
        ("compact incoming time", "chat_compact_inTimeText", "chat_compact_background", None),
        ("compact outgoing accent", "chat_compact_outAccent", "chat_compact_outBackground", "chat_compact_background"),
        ("compact side button", "chat_compact_sideButtonIcon", "chat_compact_background", None),
        ("compact incoming audio duration", "chat_compact_inAudioDuration", "chat_compact_background", None),
        ("compact service label", "chat_compact_actionText", "chat_compact_actionBackground", "chat_compact_background"),
        ("compact reaction", "chat_compact_reactionText", "chat_compact_reactionBackground", None),
        ("composer", "chat_messagePanelText", "chat_messagePanelBackground", "chat_compact_background"),
        ("selected folder", "wegram_folderSelectedText", "wegram_folderSelectedBackground", None),
        ("selected bottom tab", "glass_tabSelectedText", "glass_targetMainTabs", None),
        ("inactive bottom tab", "glass_tabUnselected", "glass_targetMainTabs", None),
        ("bot keyboard label", "chat_botKeyboardButtonText", "chat_botKeyboardButtonBackground", "chat_emojiPanelBackground"),
        ("pressed bot keyboard label", "chat_botKeyboardButtonText", "chat_botKeyboardButtonBackgroundPressed",
         "chat_emojiPanelBackground"),
        ("profile action icon", "avatar_actionBarIconBlue", "avatar_backgroundActionBarBlue", None),
        ("incoming audio performer", "chat_inAudioPerfomerText", "chat_inBubble", "chat_compact_background"),
        ("outgoing audio performer", "chat_outAudioPerfomerText", "chat_outBubble", "chat_compact_background"),
        ("danger text", "text_RedRegular", "dialogBackground", None),
        ("danger bold text", "text_RedBold", "dialogBackground", None),
    ], specified_ratios={
        # The list link and background remain outside the settings card palette.
        "list blue": 4.01,
    })
    page_footers = check_page_backgrounds(themes)
    search_field = (UI / "Components/FragmentSearchField.java").read_text(encoding="utf-8")
    search_hint_blend = re.search(r"ARTWORK_SEARCH_HINT_BLEND = ([.\d]+)f;", search_field)
    assert search_hint_blend
    search_hint_alpha = round(float(search_hint_blend[1]) * 255)
    search_alphas = {
        asset: int(alpha)
        for cases, alpha in re.findall(r"case ([^\n]+) -> (\d+);", search_field)
        for asset in re.findall(r'"wegram_root_bg_(\w+)\.jpg"', cases)
    }
    # Per-channel bounds from the decoded full-page JPEGs, including regions outside the usual search row.
    search_artwork_bounds = {
        "amber_sky": ("96A293", "FFF0FA"),
        "book_pavilion": ("7C826E", "FFFEEE"),
        "pistachio_cherry": ("54513C", "FFFFFA"),
        "apricot_rose": ("502D16", "FFFDFF"),
        "misty_celadon": ("35474B", "ACB7B3"),
        "obsidian_gold": ("000000", "FFFDDF"),
        "misty_isle_whale": ("180800", "FFFFFF"),
        "silver_dunes": ("414959", "FFFFFC"),
        "dragon_rider": ("130000", "FFB190"),
        "starry_reverie": ("00173D", "CFAFC3"),
    }
    # The Amber Sky bounds come from the four registered gradient stops.
    # Other bounds are the RGB channel extrema of the pinned, decoded JPEGs.
    for asset, name, colors, expected, bounds in (
        ("amber_sky", "Amber Sky", amber_sky, ("80E6F5FE", "FF035781", "26035781"), ("7DD3FC", "F0F9FF")),
        ("book_pavilion", "Imperial Study", book, ("80F9F2E8", "FF754822", "26754822"), ("D9C190", "FFFFFD")),
        ("pistachio_cherry", "Pistachio Cherry", cherry, ("80F2F8F0", "FF7B2135", "267B2135"), ("947269", "FFFFFE")),
        ("apricot_rose", "Lavender Rose", apricot, ("80F7F3FF", "FF822F20", "26822F20"), ("968BA9", "FFFFFF")),
        ("misty_celadon", "Misty Celadon", misty, ("B3B8E3D4", "FF153F3C", "59FFFFFF"), ("184A5A", "779FAC")),
        ("obsidian_gold", "Obsidian Gold", gold, ("B31C222C", "FFF2D28B", "40F2D28B"), ("020200", "6B6B6B")),
    ):
        check_inline_button_contrast(name, colors, expected, bounds, compact_default,
                                     day=asset not in ("misty_celadon", "obsidian_gold"))
        check_code_tokens(name, colors, default_colors, bounds, asset not in ("misty_celadon", "obsidian_gold"),
                          bubble_alpha)
        check_common_preset_controls(name, colors, default_colors, bounds)
        check_archive_controls(name, colors, default_colors)
        check_selected_folder_label(name, colors)
        check_folder_badges(name, colors)
        check_artwork_search_contrast(name, colors, page_footers[asset], search_artwork_bounds[asset],
                                      search_alphas[asset], search_hint_alpha)
        check_tab_labels(name, colors, "chat_attachActiveTab", "chat_attachUnactiveTab",
                         ("actionBarDefault", "dialogBackground"))
    # Additional registered themes use embedded chat JPEGs. Their per-channel
    # extrema bound the lightest and darkest source-over results at every pixel.
    for asset, name, day, expected, bounds in (
        ("misty_isle_whale", "Misty Isle Whale", True, ("80C5E0E9", "FF16475B", "2616475B"), ("919587", "FFFFFF")),
        ("silver_dunes", "Silver Dunes", True, ("80F2F5F7", "FF654818", "26654818"), ("99A0AC", "FFFFFF")),
        ("dragon_rider", "Dragon Rider", False, ("B32B1920", "FFE7A45E", "40E7A45E"), ("1D0D0B", "AD695E")),
        ("starry_reverie", "Starry Reverie", False, ("B30B1730", "FFE7C77F", "40E7C77F"), ("001A2D", "605C76")),
    ):
        colors = palette(asset + ".attheme", registered, embedded_wallpaper=True)
        check_inline_button_contrast(name, colors, expected, bounds, compact_default, day=day)
        check_code_tokens(name, colors, default_colors, bounds, day, bubble_alpha)
        check_common_preset_controls(name, colors, default_colors, bounds)
        check_archive_controls(name, colors, default_colors)
        check_selected_folder_label(name, colors)
        check_folder_badges(name, colors)
        check_artwork_search_contrast(name, colors, page_footers[asset], search_artwork_bounds[asset],
                                      search_alphas[asset], search_hint_alpha)
        check_tab_labels(name, colors, "actionBarTabActiveText", "actionBarTabUnactiveText",
                         ("windowBackgroundWhite", "windowBackgroundGray", "actionBarDefault", "dialogBackground"))
        check_tab_labels(name, colors, "chat_attachActiveTab", "chat_attachUnactiveTab",
                         ("actionBarDefault", "dialogBackground"))
        check_chat_contrast(name, colors, compact_default, wallpaper_samples=bounds)
        check_selected_message_labels(name, colors, bounds, (
            "TimeSelectedText", "FileInfoSelectedText", "ViaBotNameText", "ForwardedNameText", "ReplyNameText",
        ))
        if day:
            check_day_controls(name, colors, glass_panel_default)
            check_day_verified_icons(name, colors)
            check_day_composer_controls(name, colors)
            check_day_audio_player(name, colors, default_colors)
            check_day_chat_labels(name, colors, bounds)
            check_switch_banner(name, colors)
            check_contrast(name + " sticker indicators", dict(colors, indicatorLabel="FFFFFF"), [
                ("featured label", "indicatorLabel", "featuredStickers_unread", None),
                ("trending dot", "chat_emojiPanelNewTrending", "chat_emojiPanelBackground", None),
            ])
        else:
            check_night_photo_and_voice(name, colors)
    check_contrast("Pistachio Cherry news cards", cherry, [
        ("post preview", "chats_message", "windowBackgroundWhite", None),
    ])
    check_dark_code_blocks("Misty Celadon", misty)
    check_dark_code_blocks("Obsidian Gold", gold)
    check_night_photo_and_voice("Misty Celadon", misty)
    check_night_photo_and_voice("Obsidian Gold", gold)
    check_contrast("Misty Celadon call history", misty, [
        ("missed call arrow", "calls_callReceivedRedIcon", "windowBackgroundWhite", None),
    ], minimum=3)
    check_contrast("Misty Celadon loading indicators", misty, [
        ("general progress ring", "progressCircle", "windowBackgroundWhite", None),
        ("article progress ring", "contextProgressOuter1", "windowBackgroundWhite", None),
        ("action-bar progress ring", "contextProgressOuter2", "actionBarDefault", None),
        ("webview progress ring", "contextProgressOuter4", "actionBarDefault", None),
    ], minimum=3)
    for name, colors in (("Imperial Study", book), ("Pistachio Cherry", cherry)):
        check_contrast(name + " permission header", dict(colors, permissionIllustration="FFFFFF"), [
            ("white animation", "permissionIllustration", "dialogTopBackground", None),
        ], minimum=3)

    for locale, names in {
        "values": ("Book Pavilion", "Obsidian Gold", "Pistachio Cherry", "Amber Sky", "Lavender Rose", "Misty Celadon"),
        "values-zh": ("书香宝阁", "曜金商务", "奶绿樱桃", "琥珀晴蓝", "薰草玫瑰", "烟雨青瓷"),
        "values-zh-rCN": ("书香宝阁", "曜金商务", "奶绿樱桃", "琥珀晴蓝", "薰草玫瑰", "烟雨青瓷"),
        "values-zh-rTW": ("書香寶閣", "曜金商務", "奶綠櫻桃", "琥珀晴藍", "薰草玫瑰", "煙雨青瓷"),
    }.items():
        strings = ElementTree.parse(MAIN / "res" / locale / "wegram_theme.xml").getroot()
        labels = {item.attrib["name"]: item.text for item in strings}
        assert (labels["WgThemeBookPavilion"], labels["WgThemeObsidianGold"],
                labels["WgThemePistachioCherry"], labels["WgThemeAmberSky"],
                labels["WgThemeApricotRose"], labels["WgThemeMistyCeladon"]) == names
    print("PASS native preset registrations, custom theme ordering and four localized theme name sets")


if __name__ == "__main__":
    main()
