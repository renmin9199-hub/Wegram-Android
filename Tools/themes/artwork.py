"""Offline artwork bounds and minimum foreground contrast for generated Wegram themes."""

from io import BytesIO
import math
import re


_GRADIENT = ("chat_wallpaper", "chat_wallpaper_gradient_to",
             "key_chat_wallpaper_gradient_to2", "key_chat_wallpaper_gradient_to3")
_MIN_RATIO = 4.5
_HINT_BLEND = 153  # FragmentSearchField.ARTWORK_SEARCH_HINT_BLEND = .60f
_BUILTIN_BUBBLE_ALPHA = 191  # Ordinary Wegram built-in bubbles use round(255 * 0.75).


def _argb(value, name):
    if not isinstance(value, str) or not re.fullmatch(r"#[a-fA-F0-9]{8}", value):
        raise ValueError(f"{name} requires a color in #AARRGGBB format")
    return tuple(bytes.fromhex(value[1:]))


def _composite(front, back, quantize=round):
    alpha = front[0]
    return (255, *(quantize((f * alpha + b * (255 - alpha)) / 255) for f, b in zip(front[1:], back[1:])))


def _surfaces(fill, bases):
    # Cover either integer rounding of the composited Android channels.
    return {_composite(fill, base, rounding) for base in bases for rounding in (math.floor, math.ceil)}


def _luminance(color):
    channels = (value / 255 for value in color[1:])
    linear = (v / 12.92 if v <= .04045 else ((v + .055) / 1.055) ** 2.4 for v in channels)
    return sum(v * weight for v, weight in zip(linear, (.2126, .7152, .0722)))


def _contrast(text, bases):
    ratios = []
    polarities = set()
    for base in bases:
        foreground, background = _luminance(_composite(text, base)), _luminance(base)
        polarities.add(foreground > background)
        # If the text falls between the extrema, an intermediate pixel can
        # match its luminance even when both endpoints alone would pass.
        if len(polarities) > 1:
            return 1.0
        low, high = sorted((foreground, background))
        ratios.append((high + .05) / (low + .05))
    return min(ratios)


def _builtin_bubble_contrast(text, fills, wallpaper):
    # The client replaces the saved alpha. Check all gradient stops together
    # so a polarity reversal between two individually readable stops fails.
    surfaces = set()
    for fill in fills:
        surfaces.update(_surfaces((_BUILTIN_BUBBLE_ALPHA, *fill[1:]), wallpaper))
    return _contrast(text, surfaces)


def check(page: bytes, theme: bytes, colors: dict[str, str], footer: str, min_search_alpha: int) -> dict:
    """Inspect the original JPEG bytes and return the lightest permitted search tint."""
    try:
        from PIL import Image
    except ImportError:
        raise ValueError("Artwork validation requires Pillow in the generator's Python environment") from None

    warnings = []

    def jpeg(data, name, *, is_page=False):
        if not isinstance(data, bytes) or not data.startswith(b"\xff\xd8\xff") or not data.endswith(b"\xff\xd9"):
            raise ValueError(f"{name} must be a complete JPEG")
        budget = 1 if is_page else 2
        if len(data) > budget * 1024 * 1024:
            warnings.append(f"{name} exceeds the recommended {budget} MiB compressed size")
        try:
            with Image.open(BytesIO(data), formats=["JPEG"]) as image:
                width, height = image.size
                if is_page and image.size != (1080, 1920):
                    raise ValueError("Page artwork must be 1080 x 1920 pixels")
                if not is_page and (width >= height or max(width, height) > 4096):
                    raise ValueError("Chat wallpaper must be a portrait JPEG up to 4096 pixels per side")
                image.load()
                extrema = image.convert("RGB").getextrema() if image.mode != "RGB" else image.getextrema()
                return [width, height], [(255, *rgb) for rgb in zip(*extrema)]
        except (OSError, SyntaxError, Image.DecompressionBombError) as exc:
            raise ValueError(f"Cannot decode {name} as a safe JPEG") from exc

    if type(min_search_alpha) is not int or not 0 <= min_search_alpha < 255:
        raise ValueError("Minimum search alpha must be an integer from 0 through 254")
    if not isinstance(footer, str) or not re.fullmatch(r"#[a-fA-F0-9]{6}", footer):
        raise ValueError("Page footer requires #RRGGBB")
    if not isinstance(theme, bytes) or not isinstance(colors, dict):
        raise ValueError("Expected native theme bytes and a normalized color table")

    def color(key, fallback=None):
        name = fallback if fallback and key not in colors else key
        return _argb(colors.get(name), name)

    page_size, artwork = jpeg(page, "Page artwork", is_page=True)
    _, marker, embedded = theme.partition(b"\nWPS\n")
    if marker:
        if not embedded.endswith(b"\nWPE\n") or any(key in colors for key in _GRADIENT):
            raise ValueError("Expected one complete WPS/WPE JPEG without conflicting wallpaper colors")
        wallpaper_size, wallpaper = jpeg(embedded[:-5], "Chat wallpaper")
    else:
        wallpaper_size = None
        stops = [color(key) for key in _GRADIENT]
        channels = tuple(zip(*(stop[1:] for stop in stops)))
        wallpaper = [(255, *map(bound, channels)) for bound in (min, max)]

    white = color("windowBackgroundWhite")
    text = color("windowBackgroundWhiteBlackText")
    button = color("chat_inlineBotButtonBackground")
    label = color("chat_inlineBotButtonText")
    incoming, outgoing = color("chat_inBubble"), color("chat_outBubble")
    in_text, out_text = color("chat_messageTextIn"), color("chat_messageTextOut")
    gradient_keys = ("chat_outBubbleGradient", "chat_outBubbleGradient2", "chat_outBubbleGradient3")
    stops = [color(key) for key in gradient_keys if key in colors]
    saved_fills = [outgoing] + [stop for stop in stops if stop[0]]
    # A packed color of zero disables a stop. Other colors receive the built-in alpha.
    builtin_fills = [outgoing] + [stop for stop in stops if any(stop)]
    ratios = {
        "inlineWallpaper": _contrast(label, _surfaces(button, wallpaper)),
        "inlineCompact": _contrast(label, _surfaces(button, [color("chat_compact_background", "windowBackgroundWhite")])),
        "incomingText": _contrast(in_text, _surfaces(incoming, wallpaper)),
        "outgoingText": min(_contrast(out_text, _surfaces(fill, wallpaper)) for fill in saved_fills),
        "builtInIncomingText": _builtin_bubble_contrast(in_text, [incoming], wallpaper),
        "builtInOutgoingText": _builtin_bubble_contrast(out_text, builtin_fills, wallpaper),
        "settingsText": _contrast(color("wegram_settingsPrimaryText", "windowBackgroundWhiteBlackText"),
                                  [color("wegram_settingsCardBackground", "windowBackgroundWhite")]),
        "listText": _contrast(color("chats_message"), [color("wegram_dialogListBackground", "windowBackgroundWhite")]),
    }
    for name, ratio in ratios.items():
        if ratio < _MIN_RATIO:
            raise ValueError(f"{name} contrast {ratio:.3f}:1 is below {_MIN_RATIO}:1")

    fill = color("wegram_searchFieldBackground", "windowBackgroundWhite")
    if fill[0] != 255:
        raise ValueError("Search background must be opaque before the artwork tint is applied")
    surfaces = [*artwork, _argb("#FF" + footer[1:], "footer"), white,
                color("windowBackgroundGray"), color("actionBarDefault")]
    # Android ColorUtils.blendARGB interpolates the hint's alpha too.
    placeholder = color("actionBarDefaultSearchPlaceholder")
    hints = {tuple(rounding((a * (255 - _HINT_BLEND) + b * _HINT_BLEND) / 255)
                   for a, b in zip(placeholder, text)) for rounding in (math.floor, math.ceil)}
    best = 0
    for alpha in range(max(1, min_search_alpha), 255):
        fields = _surfaces((alpha, *fill[1:]), surfaces)
        hint = min(_contrast(c, fields) for c in hints)
        query = _contrast(text, fields)
        best = max(best, min(hint, query))
        if min(hint, query) >= _MIN_RATIO:
            ratios.update(searchHint=hint, searchText=query)
            return {"searchAlpha": alpha, "ratios": {k: round(v, 4) for k, v in ratios.items()},
                    "pageSize": page_size, "wallpaperSize": wallpaper_size, "warnings": warnings}
    raise ValueError(f"No translucent search tint reaches {_MIN_RATIO}:1 for both hint and text (best {best:.3f}:1)")
