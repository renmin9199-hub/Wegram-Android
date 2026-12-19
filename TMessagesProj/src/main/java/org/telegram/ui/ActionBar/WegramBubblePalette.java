// SPDX-License-Identifier: GPL-2.0-or-later
package org.telegram.ui.ActionBar;

import android.util.SparseIntArray;

import androidx.core.graphics.ColorUtils;

/** Text-only contrast corrections for the built-in wallpaper and bubble combinations. */
public final class WegramBubblePalette {
    private WegramBubblePalette() {}

    public static int readableText(int text, int surface, boolean dark) {
        if (surface == 0 || (text >>> 24) == 0 || ColorUtils.calculateContrast(text, surface) >= 4.5) {
            return text;
        }
        // Preserve the hue as far as possible, leaving icons, fills and text with enough contrast alone.
        final int target = dark ? 0xffffffff : 0xff000000;
        int low = 0, high = 64;
        while (high - low > 1) {
            int mid = (low + high) >>> 1;
            int candidate = ColorUtils.blendARGB(text, target, mid / 64f);
            if (ColorUtils.calculateContrast(candidate, surface) >= 4.5) {
                high = mid;
            } else {
                low = mid;
            }
        }
        return ColorUtils.blendARGB(text, target, high / 64f);
    }

    // Conservative channel bounds of the packaged chat JPEGs (or the four Amber Sky stops).
    // The host regression rechecks them against the assets. Never sample a chat on the UI thread.
    private static int wallpaperBound(String asset) {
        return switch (asset) {
            case "amber_sky.attheme" -> 0xff7dd3fc;
            case "book_pavilion.attheme" -> 0xffd9c190;
            case "pistachio_cherry.attheme" -> 0xff947269;
            case "apricot_rose.attheme" -> 0xff968ba9;
            case "obsidian_gold.attheme" -> 0xff6b6b6b;
            case "misty_celadon.attheme" -> 0xff779fac;
            case "dragon_rider.attheme" -> 0xffad695e;
            case "misty_isle_whale.attheme" -> 0xff919587;
            case "starry_reverie.attheme" -> 0xff605c76;
            case "silver_dunes.attheme" -> 0xff99a0ac;
            default -> 0;
        };
    }

    private static final int[] IN_TEXT = {
        Theme.key_chat_messageTextIn, Theme.key_chat_messageLinkIn, Theme.key_chat_inTimeText,
        Theme.key_chat_inReplyNameText, Theme.key_chat_inReplyMessageText, Theme.key_chat_inReplyMediaMessageText,
        Theme.key_chat_inSiteNameText, Theme.key_chat_inForwardedNameText, Theme.key_chat_inViaBotNameText,
        Theme.key_chat_inFileInfoText, Theme.key_chat_inAudioDurationText, Theme.key_chat_inPreviewInstantText,
        Theme.key_chat_inAdminText, Theme.key_chat_inVenueInfoText, Theme.key_chat_inContactPhoneText,
        Theme.key_chat_inAudioPerformerText, Theme.key_chat_inAudioTitleText, Theme.key_chat_inFileNameText
    };
    private static final int[] OUT_TEXT = {
        Theme.key_chat_messageTextOut, Theme.key_chat_messageLinkOut, Theme.key_chat_outTimeText,
        Theme.key_chat_outReplyNameText, Theme.key_chat_outReplyMessageText, Theme.key_chat_outReplyMediaMessageText,
        Theme.key_chat_outSiteNameText, Theme.key_chat_outForwardedNameText, Theme.key_chat_outViaBotNameText,
        Theme.key_chat_outFileInfoText, Theme.key_chat_outAudioDurationText, Theme.key_chat_outPreviewInstantText,
        Theme.key_chat_outAdminText, Theme.key_chat_outVenueInfoText, Theme.key_chat_outContactPhoneText,
        Theme.key_chat_outAudioPerformerText, Theme.key_chat_outAudioTitleText, Theme.key_chat_outFileNameText
    };
    private static final int[] OUT_GRADIENT = {
        Theme.key_chat_outBubbleGradient1, Theme.key_chat_outBubbleGradient2, Theme.key_chat_outBubbleGradient3
    };

    // Work only on the unpublished theme table. Compact-mode keys and independent palettes stay intact.
    static void apply(Theme.ThemeInfo theme, SparseIntArray colors) {
        if (theme == null || !theme.isWegramBuiltIn() || theme.assetName == null) return;
        final int bound = wallpaperBound(theme.assetName);
        if (bound == 0) return;
        final boolean dark = theme.isDark();
        int incoming = colors.get(Theme.key_chat_inBubble);
        int outgoing = colors.get(Theme.key_chat_outBubble);
        if (incoming == 0 || outgoing == 0) return;
        for (int key : OUT_GRADIENT) {
            int stop = colors.get(key);
            if (stop == 0) continue;
            outgoing = limitingFill(outgoing, stop, dark);
        }
        applyText(colors, IN_TEXT, incoming, bound, dark);
        applyText(colors, OUT_TEXT, outgoing, bound, dark);
    }

    private static void applyText(SparseIntArray colors, int[] keys, int fill, int bound, boolean dark) {
        int surface = bubbleSurface(fill, bound, dark);
        for (int key : keys) {
            int index = colors.indexOfKey(key);
            if (index < 0) continue;
            int text = colors.valueAt(index);
            int readable = readableText(text, surface, dark);
            if (text != readable) colors.setValueAt(index, readable);
        }
    }

    private static int limitingFill(int fill, int stop, boolean dark) {
        int limited = 0xff000000;
        for (int shift = 0; shift <= 16; shift += 8) {
            int x = (fill >>> shift) & 255, y = (stop >>> shift) & 255;
            limited |= (dark ? Math.max(x, y) : Math.min(x, y)) << shift;
        }
        return limited;
    }

    private static int bubbleSurface(int fill, int bound, boolean dark) {
        return overlay(fill, MessageDrawable.WEGRAM_BUBBLE_ALPHA, bound, dark);
    }

    private static int overlay(int fill, int alpha, int bound, boolean dark) {
        // Round towards the limiting side of the wallpaper for both renderer rounding modes.
        int surface = 0xff000000;
        for (int shift = 0; shift <= 16; shift += 8) {
            int x = (fill >>> shift) & 255, y = (bound >>> shift) & 255;
            int value = x * alpha + y * (255 - alpha);
            surface |= ((value + (dark ? 254 : 0)) / 255) << shift;
        }
        return surface;
    }

    /** Limit for text inside an ordinary rich message. Never sample the wallpaper on the draw thread. */
    public static int articleSurface(Theme.ThemeInfo theme, int fill, int first, int second, int third) {
        if (theme == null || !theme.isWegramBuiltIn() || theme.assetName == null || fill == 0) return 0;
        final int bound = wallpaperBound(theme.assetName);
        if (bound == 0) return 0;
        final boolean dark = theme.isDark();
        if (first != 0) {
            fill = limitingFill(fill, first, dark);
            if (second != 0) {
                fill = limitingFill(fill, second, dark);
                if (third != 0) fill = limitingFill(fill, third, dark);
            }
        }
        return bubbleSurface(fill, bound, dark);
    }

    public static int articleLayer(int surface, int layer, boolean dark) {
        return surface == 0 ? 0 : overlay(layer, layer >>> 24, surface, dark);
    }

    // Keep the native marker tint. Reduce only its opacity if even black/white ink would fail.
    public static int articleMarker(int marker, int surface, boolean dark) {
        if (surface == 0) return marker;
        final int ink = dark ? 0xffffffff : 0xff000000;
        int high = marker >>> 24;
        if (high == 0 || ColorUtils.calculateContrast(ink, overlay(marker, high, surface, dark)) >= 4.5) return marker;
        int low = 0;
        while (high - low > 1) {
            int mid = (low + high) >>> 1;
            if (ColorUtils.calculateContrast(ink, overlay(marker, mid, surface, dark)) >= 4.5) low = mid;
            else high = mid;
        }
        return (marker & 0xffffff) | (low << 24);
    }

    // Captions use half-opacity ink. Restore opacity before moving the original hue.
    public static int articleText(int text, int surface, boolean dark) {
        int alpha = text >>> 24;
        if (surface == 0 || alpha == 0) return text;
        if (alpha < 255) {
            // Round translucent ink toward the background, including the light-theme ceiling.
            if (ColorUtils.calculateContrast(overlay(text, alpha, surface, !dark), surface) >= 4.5) return text;
            final int rgb = text & 0xffffff;
            int high = 255;
            while (high - alpha > 1) {
                int mid = (alpha + high) >>> 1;
                if (ColorUtils.calculateContrast(overlay(rgb, mid, surface, !dark), surface) >= 4.5) high = mid;
                else alpha = mid;
            }
            text = rgb | (high << 24);
        }
        return readableText(text, surface, dark);
    }
}
