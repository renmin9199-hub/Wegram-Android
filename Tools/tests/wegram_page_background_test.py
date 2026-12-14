#!/usr/bin/env python3
"""Exercise the shared page background with deterministic Android stand-ins."""

import argparse
from pathlib import Path
import re
import subprocess
import tempfile


HARNESS = """
import java.io.*;
import java.util.*;

class PageBackgroundCheck {
    static long now = 1_000;
    static final ArrayDeque<Runnable> ui = new ArrayDeque<>();
    static class AndroidUtilities {
        static void runOnUIThread(Runnable work) { ui.add(work); }
        static float getAnimatorDurationScale() { return 1; }
    }
    static class ValueAnimator { static boolean areAnimatorsEnabled() { return true; } }
    static class SystemClock { static long uptimeMillis() { return now; } }
    static class Build {
        static class VERSION { static final int SDK_INT = 36; }
        static class VERSION_CODES { static final int O = 26; }
    }
    static class LocaleController { static boolean isRTL; }
    static class Theme {
        static final int key_windowBackgroundGray = 0;
        static final int key_wegram_searchFieldBackground = 1;
        static class ThemeInfo {}
        interface ResourcesProvider {
            ThemeInfo getEffectiveTheme();
            default boolean hasThemeKey(int key) { return false; }
        }
        static final ThemeInfo activeTheme = new ThemeInfo();
        record WegramPageBackground(String asset, int color) {}
        static WegramPageBackground current;
        static ThemeInfo getActiveTheme() { return activeTheme; }
        static ThemeInfo getEffectiveTheme(ResourcesProvider provider) {
            return provider == null ? activeTheme : provider.getEffectiveTheme();
        }
        static boolean hasThemeKey(int key, ResourcesProvider provider) {
            return provider != null && provider.hasThemeKey(key);
        }
        static WegramPageBackground getWegramPageBackground() { return current; }
        static String getWegramDialogsHeaderAsset() { return current == null ? null : current.asset(); }
        static int getColor(int key) { return 0xffeeeeee; }
        static int multAlpha(int color, float alpha) {
            return (color & 0xffffff) | (Math.round((color >>> 24) * alpha) << 24);
        }
    }
    static class Utilities {
        static final Queue themeQueue = new Queue();
        static class Queue extends ArrayDeque<Runnable> {
            boolean postRunnable(Runnable work) { return add(work); }
            void cancelRunnable(Runnable work) { remove(work); }
        }
    }
    static class AssetInput extends ByteArrayInputStream {
        final String name;
        AssetInput(String name) { super(new byte[0]); this.name = name; }
    }
    static class AssetManager {
        InputStream open(String asset) throws IOException { return new AssetInput(asset); }
    }
    static class Context { AssetManager getAssets() { return new AssetManager(); } }
    static class View {
        final int width;
        int invalidates, frames;
        float y;
        View(int width) { this.width = width; }
        Context getContext() { return new Context(); }
        int getWidth() { return width; }
        int getHeight() { return 100; }
        float getY() { return y; }
        boolean isShown() { return true; }
        void invalidate() { invalidates++; }
        void postInvalidateOnAnimation() { frames++; }
    }
    static class DialogCell extends View { DialogCell() { super(100); } }
    static class UserCell extends View { UserCell() { super(100); } }
    static class DialogMeUrlCell extends View { DialogMeUrlCell() { super(100); } }
    static class RecyclerView extends View {
        final View[] rows;
        RecyclerView(View... rows) { super(100); this.rows = rows; }
        int getChildCount() { return rows.length; }
        View getChildAt(int index) { return rows[index]; }
    }
    record Bitmap(String asset) {}
    static class BitmapFactory {
        static final List<String> decoded = new ArrayList<>();
        static class Options { int inSampleSize; boolean inScaled; }
        static Bitmap decodeStream(InputStream file, Object padding, Options options) {
            String name = ((AssetInput) file).name;
            decoded.add(name);
            return new Bitmap(name);
        }
    }
    static class Paint {
        static final int FILTER_BITMAP_FLAG = 2;
        int color, alpha;
        Shader shader;
        Paint() {}
        Paint(int flags) {}
        void setColor(int color) { this.color = color; }
        void setAlpha(int alpha) { this.alpha = alpha; }
        void setShader(Shader shader) { this.shader = shader; }
    }
    static class Shader {
        enum TileMode { CLAMP }
    }
    static class Matrix {
        void setScale(float x, float y) {}
    }
    static class LinearGradient extends Shader {
        final int[] colors;
        final float[] stops;
        LinearGradient(float x1, float y1, float x2, float y2, int[] colors, float[] stops, TileMode tileMode) {
            this.colors = colors;
            this.stops = stops;
        }
        void setLocalMatrix(Matrix matrix) {}
    }
    static class RectF {
        float left, top, right, bottom;
        void set(float l, float t, float r, float b) { left=l; top=t; right=r; bottom=b; }
    }
    static class Canvas {
        int color, bitmapAlpha, fillCount;
        LinearGradient shade;
        float fillTop, fillBottom, imageTop, imageBottom, imageWidth;
        Bitmap image;
        int save() { return 1; }
        void restoreToCount(int save) {}
        void clipRect(float l, float t, float r, float b) {}
        void scale(float x, float y, float cx, float cy) {}
        void drawRect(float l, float t, float r, float b, Paint paint) {
            color = paint.color; fillTop=t; fillBottom=b; fillCount++;
            if (paint.shader instanceof LinearGradient gradient) shade = gradient;
        }
        void drawBitmap(Bitmap bitmap, Object source, RectF bounds, Paint paint) {
            image=bitmap; imageTop=bounds.top; imageBottom=bounds.bottom;
            imageWidth=bounds.right-bounds.left; bitmapAlpha=paint.alpha;
        }
    }

    /* PRODUCTION */
    /* READABILITY */

    static class SearchFieldBackground {
        boolean explicitSearch, isWhiteBackground, isSectionBackground;
        float blurredBackgroundVisibility;
        final Layer bg = new Layer(), blurredBackgroundDrawable = new Layer();
        final Theme.ResourcesProvider resourcesProvider = new Theme.ResourcesProvider() {
            public Theme.ThemeInfo getEffectiveTheme() { return Theme.activeTheme; }
            public boolean hasThemeKey(int key) { return key == Theme.key_wegram_searchFieldBackground && explicitSearch; }
        };
        void invalidate() {}
        static class Layer {
            int alpha = 255;
            int getAlpha() { return alpha; }
            void setAlpha(int value) { alpha = value; }
        }
        /* SEARCH_VISIBILITY */
    }

    static void check(boolean condition, String reason) {
        if (!condition) throw new AssertionError(reason);
    }
    static Canvas frame(View page, int height, float alpha) {
        Canvas canvas = new Canvas();
        WegramDialogsHeader.draw(canvas, page, 0, height, alpha);
        return canvas;
    }
    static void decode() {
        Utilities.themeQueue.remove().run();
        ui.remove().run();
    }
    public static void main(String[] args) {
        int blue=0xffddeff9, pink=0xffe9e8f6, green=0xffe6f0e8;
        SearchFieldBackground search = new SearchFieldBackground();
        search.setBlurredBackgroundVisibility(0f);
        check(search.bg.alpha == 255 && search.blurredBackgroundDrawable.alpha == 0,
              "the resting field keeps its theme fill");
        search.setBlurredBackgroundVisibility(.5f);
        check(search.bg.alpha == 128 && search.blurredBackgroundDrawable.alpha == 127,
              "the light search field crossfades to the native glass");
        search.explicitSearch = true;
        search.setBlurredBackgroundVisibility(1f);
        check(search.bg.alpha == 255 && search.blurredBackgroundDrawable.alpha == 0,
              "the explicit search palette keeps its fill on an expanded field");
        search.explicitSearch = false;
        search.setBlurredBackgroundVisibility(search.blurredBackgroundVisibility);
        check(search.bg.alpha == 0 && search.blurredBackgroundDrawable.alpha == 255,
              "the open field restores its native glass when switching away from an explicit palette");
        View emptyPlaceholder = new View(100);
        View offscreenSuggestion = new UserCell();
        offscreenSuggestion.y = 100;
        check(!ThemedPageReadability.hasVisibleContentRows(new RecyclerView(emptyPlaceholder, offscreenSuggestion)),
              "the empty placeholder and offscreen rows only need the toolbar shade");
        check(ThemedPageReadability.hasVisibleContentRows(new RecyclerView(new DialogCell()))
                  && ThemedPageReadability.hasVisibleContentRows(new RecyclerView(emptyPlaceholder, new UserCell()))
                  && ThemedPageReadability.hasVisibleContentRows(new RecyclerView(new DialogMeUrlCell())),
              "visible chats, contact suggestions and preview rows keep the full readability shade");
        View readabilityPage = new View(540);
        Theme.current = new Theme.WegramPageBackground("wegram_root_bg_misty_celadon.jpg", green);
        Canvas emptyChat = new Canvas(), populatedChat = new Canvas(), emptyContacts = new Canvas();
        ThemedPageReadability.draw(emptyChat, readabilityPage, false, false, 1);
        ThemedPageReadability.draw(populatedChat, readabilityPage, true, false, 1);
        ThemedPageReadability.draw(emptyContacts, readabilityPage, false, true, 1);
        check(emptyChat.fillCount == 0, "the left Celadon title does not need an empty-list mask");
        check(populatedChat.shade.colors[0] >>> 24 == 0 && populatedChat.shade.colors[1] >>> 24 == 0
                  && populatedChat.shade.stops[1] >= .24f && populatedChat.shade.colors[2] >>> 24 > 0,
              "the Celadon chat shade starts below the title and still protects early rows");
        check(emptyContacts.shade != null && emptyContacts.shade.colors[1] >>> 24 > 0,
              "the centered Celadon title still has protection over the moon");
        Theme.current = new Theme.WegramPageBackground("wegram_root_bg_book_pavilion.jpg", blue);
        Canvas emptyStudy = new Canvas(), populatedStudy = new Canvas();
        ThemedPageReadability.draw(emptyStudy, readabilityPage, false, true, 1);
        ThemedPageReadability.draw(populatedStudy, readabilityPage, true, true, 1);
        check(emptyStudy.fillCount == 0 && populatedStudy.shade != null,
              "Imperial Study preserves content-row readability without masking the empty header");
        Theme.current = new Theme.WegramPageBackground("sky.jpg", blue);
        Theme.ThemeInfo localTheme = new Theme.ThemeInfo();
        check(WegramDialogsHeader.usesAppTheme(null) && WegramDialogsHeader.usesAppTheme(Theme::getActiveTheme),
              "only the global theme and its transparent providers may use the shared artwork");
        check(!WegramDialogsHeader.usesAppTheme(() -> localTheme) && !WegramDialogsHeader.usesAppTheme(() -> null),
              "independent or unnamed providers must not inherit the global artwork");
        View[] pages={new View(540), new View(540), new View(540), new View(540)};
        Canvas earlyCapture = new Canvas();
        check(WegramDialogsHeader.drawForCapture(earlyCapture, pages[0], 0, 1200, 1)
                  && earlyCapture.image == null && earlyCapture.color == blue && Utilities.themeQueue.isEmpty(),
              "glass samples the fallback during a cold start without requesting a separate decode");
        for (View page : pages) {
            Canvas pending=frame(page, 1200, 1);
            check(pending.image == null && pending.color == blue && pending.fillBottom == 1200,
                  "cold page uses matching solid color across the viewport");
        }
        check(Utilities.themeQueue.size() == 1, "four pages share one outstanding decode");
        decode();
        check(frame(pages[0], 1200, 1).color == blue, "fade starts on matching solid");
        now += 70;
        Canvas transition = frame(pages[0], 960, .5f);
        int composedAlpha = transition.bitmapAlpha + Math.round((transition.color >>> 24) * (1 - transition.bitmapAlpha / 255f));
        check(composedAlpha == 128, "loading and page transitions must blend at the requested overall alpha");
        Canvas artCapture = new Canvas();
        int framesBeforeCapture = pages[0].frames;
        check(WegramDialogsHeader.drawForCapture(artCapture, pages[0], 0, 960, .5f)
                  && artCapture.image == transition.image && artCapture.bitmapAlpha == transition.bitmapAlpha
                  && pages[0].frames == framesBeforeCapture && Utilities.themeQueue.isEmpty(),
              "glass samples the visible image and fade without creating another frame or decode");
        now += 70;
        for (View page : pages) {
            check(page.invalidates == 1, "shared decode invalidates each waiting viewport once");
            int frames=page.frames;
            Canvas tall=frame(page, 1200, 1);
            check(tall.image.asset().equals("sky.jpg") && tall.imageTop == 0 && tall.imageWidth == 540
                  && tall.imageBottom == 960 && tall.fillTop == 960 && tall.fillBottom == 1200,
                  "image stays fixed at the top, scaled by width, with a solid continuation");
            check(page.frames == frames, "steady state must not schedule animation redraws");
            check(frame(page, 960, 1).fillCount == 0, "no solid overdraw on a 16:9 frame");
        }
        Bitmap cached = WegramDialogsHeader.bitmap();
        View recreatedPage = new View(540);
        WegramDialogsHeader.onResume(recreatedPage);
        check(cached != null && frame(recreatedPage, 1200, 1).image == cached,
              "a recreated page after an account switch should reuse the same bitmap");
        check(Utilities.themeQueue.isEmpty() && BitmapFactory.decoded.equals(List.of("sky.jpg")),
              "shared cache survives page recreation at the same width");

        Theme.current = new Theme.WegramPageBackground("rose.jpg", pink);
        check(frame(pages[0], 1200, 1).color == pink, "theme switch uses its own color immediately");
        Utilities.themeQueue.remove().run();
        Theme.current = new Theme.WegramPageBackground("cherry.jpg", green);
        Canvas changed=frame(pages[0], 1200, 1);
        check(changed.image == null && changed.color == green, "old artwork is cleared before the new decode");
        ui.remove().run();
        check(WegramDialogsHeader.bitmap() == null, "late callback from old theme cannot replace active artwork");
        decode();
        now += 140;
        check(frame(pages[0], 1200, 1).image.asset().equals("cherry.jpg"), "new theme is the only visible artwork");

        Theme.current = null;
        Canvas nativePage=frame(pages[0], 1200, 1);
        check(nativePage.image == null && nativePage.fillCount == 0, "official and imported themes keep native backgrounds");
        check(!WegramDialogsHeader.drawForCapture(new Canvas(), pages[0], 0, 1200, 1),
              "native theme glass does not sample Wegram artwork");
        System.out.println("PASS page background scaling, footer, shared decode, bounded repaint and rapid theme switching");
    }
}
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--javac", default="javac")
    parser.add_argument("--java", default="java")
    args = parser.parse_args()
    repo = Path(__file__).resolve().parents[2]
    ui = repo / "TMessagesProj/src/main/java/org/telegram/ui"
    news = (ui / "NewsActivity.java").read_text(encoding="utf-8")
    search_field = news.split("private FragmentSearchField createSearchField(", 1)[1].split("\n    }", 1)[0]
    assert re.search(r"if\s*\(hasThemedBackground\(\)\)\s*\{\s*"
                     r"field\.setOverThemePageArtwork\(\);\s*\}", search_field), (
        "The Premium news search field must opt in wherever the page artwork is supported"
    )
    feed_cell = (ui / "Cells/FeedItemCell.java").read_text(encoding="utf-8")
    for text_view in ("body", "translateLine"):
        assert f"ThemeBind.linkTextColor({text_view}, " in feed_cell, (
            f"Cached news rows must refresh {text_view} links after a theme change"
        )
    assert "ThemeBind.drawableColorFilter(views, viewsEye, " in feed_cell, (
        "Cached news rows must refresh the views icon after a theme change"
    )
    renderer = ui / "WegramDialogsHeader.java"
    source = renderer.read_text(encoding="utf-8").split("final class WegramDialogsHeader", 1)[1]
    fixture = HARNESS.replace("/* PRODUCTION */", "static final class WegramDialogsHeader" + source)
    dialogs = (ui / "DialogsActivity.java").read_text(encoding="utf-8")
    readability = dialogs.split("static final class ThemedPageReadability", 1)[1].split("\n    }", 1)[0]
    fixture = fixture.replace("/* READABILITY */", "static final class ThemedPageReadability" + readability + "\n    }")
    field_source = (ui / "Components/FragmentSearchField.java").read_text(encoding="utf-8")
    visibility = field_source.split("public void setBlurredBackgroundVisibility(", 1)[1].split("\n    }", 1)[0]
    fixture = fixture.replace("/* SEARCH_VISIBILITY */", "public void setBlurredBackgroundVisibility(" + visibility + "\n    }")
    with tempfile.TemporaryDirectory(prefix="wegram-page-bg-") as scratch:
        java = Path(scratch) / "PageBackgroundCheck.java"
        java.write_text(fixture, encoding="utf-8")
        subprocess.run([args.javac, "-encoding", "UTF-8", "-d", scratch, str(java)], check=True)
        subprocess.run([args.java, "-cp", scratch, "PageBackgroundCheck"], check=True)


if __name__ == "__main__":
    main()
