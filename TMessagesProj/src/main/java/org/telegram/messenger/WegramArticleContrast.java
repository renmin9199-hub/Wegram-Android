// SPDX-License-Identifier: GPL-2.0-or-later
package org.telegram.messenger;

import android.text.Spannable;
import android.text.TextPaint;
import android.text.style.CharacterStyle;
import android.text.style.ReplacementSpan;

import org.telegram.ui.ActionBar.WegramBubblePalette;
import org.telegram.ui.Components.TextStyleSpan;

import static org.telegram.messenger.RichMessageLayout.*;

/** Per text block. Holds colors only, never a message, view, or theme provider. */
final class WegramArticleContrast {
    private int background, markedBackground, nativeMarker, marker;
    private boolean dark;
    boolean quote;

    // Apply after native style/link spans, without changing what gets measured, clicked or copied.
    static WegramArticleContrast attach(Spannable text) {
        int end = text.length();
        QuoteRootSpan[] roots = text.getSpans(0, end, QuoteRootSpan.class);
        if (roots.length == 0) return null;
        // A collapsed quote can contain a second root for the attribution.
        boolean quote = false;
        for (QuoteRootSpan run : roots) {
            int block = run.flags & TEXT_FLAG_BLOCKS;
            // Link-style buttons have URL flags instead of BLOCK_BUTTON.
            if (block == TEXT_FLAG_BLOCK_BUTTON || (run.flags & TEXT_FLAG_URL) != 0
                    || block == TEXT_FLAG_BLOCK_CODE) return null;
            quote |= block == TEXT_FLAG_BLOCK_QUOTE || block == TEXT_FLAG_BLOCK_PULLQUOTE
                    || block == TEXT_FLAG_BLOCK_QUOTE_CAPTION;
        }

        WegramArticleContrast colors = null;
        for (TextStyleSpan span : text.getSpans(0, end, TextStyleSpan.class)) {
            if (span.getTextStyleRun() == null || (span.getStyleFlags() & (TextStyleSpan.FLAG_STYLE_ACCENT | TextStyleSpan.FLAG_STYLE_STRIKE_RED)) == 0) continue;
            if (colors == null) colors = new WegramArticleContrast();
            colors.addInk(text, span, false);
        }
        for (StyleSpan span : text.getSpans(0, end, StyleSpan.class)) {
            boolean marked = (span.flags & TEXT_FLAG_MARKED) != 0;
            int block = span.flags & TEXT_FLAG_BLOCKS;
            if (!marked && !quote && block != TEXT_FLAG_BLOCK_TABLE && block != TEXT_FLAG_BLOCK_CAPTION) continue;
            if (colors == null) colors = new WegramArticleContrast();
            colors.addInk(text, span, marked);
        }
        if (colors != null) colors.quote = quote;
        return colors;
    }

    private void addInk(Spannable text, Object span, boolean marked) {
        int start = text.getSpanStart(span), end = text.getSpanEnd(span);
        while (start >= 0 && start < end) {
            int next = text.nextSpanTransition(start, end, ReplacementSpan.class);
            if (text.getSpans(start, next, ReplacementSpan.class).length == 0) {
                text.setSpan(new Ink(marked), start, next, Spannable.SPAN_EXCLUSIVE_EXCLUSIVE);
            }
            start = next;
        }
    }

    int prepare(int surface, int markerColor, boolean night) {
        if (background != surface || nativeMarker != markerColor || dark != night) {
            background = surface;
            nativeMarker = markerColor;
            dark = night;
            marker = WegramBubblePalette.articleMarker(markerColor, surface, dark);
            markedBackground = WegramBubblePalette.articleLayer(surface, marker, dark);
        }
        return marker;
    }

    private final class Ink extends CharacterStyle {
        private final boolean marked;
        private int lastBackground, lastColor, adjusted;

        Ink(boolean marked) {
            this.marked = marked;
        }

        @Override
        public void updateDrawState(TextPaint paint) {
            int surface = marked ? markedBackground : background;
            if (surface == 0 || paint.getAlpha() == 0) return;
            int color = paint.getColor();
            if (surface != lastBackground || color != lastColor) {
                lastBackground = surface;
                lastColor = color;
                adjusted = WegramBubblePalette.articleText(color, surface, dark);
            }
            if (color != adjusted) paint.setColor(adjusted);
        }
    }
}
