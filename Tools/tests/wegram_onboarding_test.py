#!/usr/bin/env python3
"""Check the intro assets and run the production page logic with a host JDK."""

import argparse
from pathlib import Path
import re
import subprocess
import tempfile
from xml.etree import ElementTree


MAIN = Path(__file__).resolve().parents[2] / "TMessagesProj/src/main"
RES = MAIN / "res"
INTRO = (MAIN / "java/org/telegram/ui/IntroActivity.java").read_text(encoding="utf-8")
SLIDES = (
    ("01_focus", "Get What Matters Faster"),
    ("02_manage", "Manage Contacts & Chats"),
    ("03_actions", "Faster Actions & Replies"),
    ("04_tools_themes", "Your Tools. Your Style."),
)


def check_resources():
    registered = re.findall(r"new Slide\(R\.drawable\.wegram_onboarding_(\w+),\s*"
                            r"R\.string\.(\w+),\s*R\.string\.(\w+)\)", INTRO)
    assert registered == [(art, f"WegramIntroPage{i}Title", f"WegramIntroPage{i}Alt")
                          for i, (art, _) in enumerate(SLIDES, 1)], registered
    for directory in ("values", "values-zh", "values-zh-rTW"):
        root = ElementTree.parse(RES / directory / "wegram_strings.xml")
        entries = {el.get("name"): el.text for el in root.findall("string")}
        assert all(entries["WegramIntro" + k] for k in
                   ("Disclosure", "Language", "Next", "GetStarted", "PagePosition"))
        page_keys = {k for k in entries if re.match(r"WegramIntroPage\d", k)}
        if directory == "values":
            assert entries["WegramIntroGetStarted"] == "Start Messaging"
            for (_, title, alt), (_, text) in zip(registered, SLIDES):
                assert entries[title] == text and entries[alt].strip(), title
                page_keys.difference_update((title, alt))
        assert not page_keys, (directory, page_keys)
    assert "artwork.setScaleType(ImageView.ScaleType.FIT_CENTER)" in INTRO
    assert "title.setMaxLines" not in INTRO and "title.setEllipsize" not in INTRO
    assert "selectedPage + 1, SLIDES.length" in INTRO
    assert "selectedPage == SLIDES.length - 1" in INTRO
    assert "root.scrollTo(0, 0)" not in INTRO, "A large-font footer must remain accessible across Next taps"
    assert "ViewCompat.setOnApplyWindowInsetsListener(root, this::onInsetsInternal)" in INTRO
    assert "onCustomTransitionAnimation(" not in INTRO, "Logout should use the default completed transition"


def check_artwork():
    files = list((RES / "drawable-nodpi").glob("wegram_onboarding_*"))
    assert {p.name for p in files} == {f"wegram_onboarding_{a}.webp" for a, _ in SLIDES}
    assert sum(p.stat().st_size for p in files) < 1536 * 1024
    assert "setImageResource(slide.art)" not in INTRO and "new IntroArtwork(context, slide.art)" in INTRO
    for path in files:
        with path.open("rb") as stream:
            header = stream.read(30)
        assert header[:4] == b"RIFF" and header[8:12] == b"WEBP", path
        if header[12:16] == b"VP8X":
            assert header[20] & 0x10 and not header[20] & 2, path
            width, height = (int.from_bytes(header[i:i+3], "little") + 1 for i in (24, 27))
        else:
            assert header[12:16] == b"VP8L" and header[20] == 0x2f, path
            bits = int.from_bytes(header[21:25], "little")
            width, height = (bits & 0x3fff) + 1, ((bits >> 14) & 0x3fff) + 1
        assert (width, height) == (1440, 1920), (path, width, height)


def check_artwork_lifecycle(java):
    # Exercise the actual request and cancellation code with deterministic dispatch queues.
    artwork = INTRO[INTRO.index("private static final class IntroArtwork"):INTRO.index("private class SlideContent")]
    code = """
import java.io.IOException;
import java.util.ArrayDeque;
class ArtworkTest {
    static class Context {}
    static class Resources {}
    static class Build { static class VERSION { static int SDK_INT = 36; } }
    static int recycled;
    record Bitmap(int width) { void recycle() { recycled++; } }
    static class ImageView {
        boolean attached;
        Bitmap image;
        ImageView(Context c) {}
        int getWidth() { return 1080; }
        int getHeight() { return 1440; }
        boolean isAttachedToWindow() { return attached; }
        Resources getResources() { return new Resources(); }
        void setImageBitmap(Bitmap b) { image = b; }
        void setImageDrawable(Bitmap b) { image = b; }
        protected void onAttachedToWindow() { attached = true; }
        protected void onDetachedFromWindow() { attached = false; }
        protected void onSizeChanged(int w, int h, int oldw, int oldh) {}
    }
    static class Queue extends ArrayDeque<Runnable> {
        boolean postRunnable(Runnable r) { return add(r); }
        void cancelRunnable(Runnable r) { remove(r); }
        void tick() { remove().run(); }
    }
    static final Queue worker = new Queue(), ui = new Queue();
    static class Utilities { static Queue themeQueue = worker; }
    static class AndroidUtilities { static void runOnUIThread(Runnable r) { ui.add(r); } }
    static class BitmapFactory {
        static class Options { boolean inScaled = true, inJustDecodeBounds; int inSampleSize, outWidth, outHeight; }
        static boolean fail;
        static Bitmap decodeResource(Resources r, int id, Options o) {
            if (o.inScaled) throw new AssertionError();
            if (o.inJustDecodeBounds) { o.outWidth = 1440; o.outHeight = 1920; return null; }
            return fail ? null : new Bitmap(1440 / o.inSampleSize);
        }
    }
    static class ImageDecoder {
        static final int ALLOCATOR_SOFTWARE = 1;
        int allocator;
        void setAllocator(int mode) { allocator = mode; }
        static boolean fail;
        int width;
        interface Header { void onHeader(ImageDecoder d, Object info, Object source); }
        static Object createSource(Resources r, int id) { return r; }
        static Bitmap decodeBitmap(Object source, Header onHeader) throws IOException {
            if (fail) throw new OutOfMemoryError("simulated allocation failure");
            ImageDecoder d = new ImageDecoder();
            onHeader.onHeader(d, null, source);
            if (d.allocator != ALLOCATOR_SOFTWARE) throw new AssertionError("software canvas incompatibility");
            return new Bitmap(d.width);
        }
        void setTargetSize(int w, int h) {
            if (h * 3 != w * 4) throw new AssertionError();
            width = w;
        }
    }
    /* artwork */
    static void check(boolean ok) { if (!ok) throw new AssertionError(); }
    public static void main(String[] args) {
        check(IntroArtwork.targetWidth(1440, 1920, true) == 720);
        check(IntroArtwork.targetWidth(1080, 400, false) == 360);
        IntroArtwork v = new IntroArtwork(new Context(), 1);
        v.onAttachedToWindow();
        v.onSizeChanged(1080, 1440, 0, 0);
        check(worker.size() == 1 && v.image == null);
        worker.tick();
        v.onDetachedFromWindow();
        v.onAttachedToWindow();
        ui.tick();
        check(v.image == null && recycled == 1);
        worker.tick(); ui.tick();
        check(v.image.width() == 1080);
        v.onSizeChanged(540, 720, 1080, 1440);
        v.onDetachedFromWindow();
        check(v.image == null && worker.isEmpty());
        ImageDecoder.fail = true;
        v.onAttachedToWindow(); worker.tick(); ui.tick();
        check(v.image.width() == 360);
        v.onDetachedFromWindow();
        Build.VERSION.SDK_INT = 23;
        v.onAttachedToWindow(); worker.tick(); ui.tick();
        check(v.image.width() == 720);
        v.onDetachedFromWindow();
        BitmapFactory.fail = true;
        v.onAttachedToWindow(); worker.tick(); ui.tick();
        check(v.image == null && worker.isEmpty() && ui.isEmpty());
    }
}
""".replace("/* artwork */", artwork)
    with tempfile.TemporaryDirectory(prefix="wegram-artwork-") as directory:
        path = Path(directory) / "ArtworkTest.java"
        path.write_text(code, encoding="utf-8")
        subprocess.run([java, "-Xmx384m", str(path)], check=True, timeout=45)


def check_navigation(java):
    restore = re.search(r"selectedPage = isOnLogout [^;]+;", INTRO).group()
    rtl = INTRO[INTRO.index("private int toPhysicalPage"):INTRO.index("private void switchTheme")]
    action = INTRO[INTRO.index("private void onActionClick"):INTRO.index("private void selectPage")]
    harness = """
class IntroTest {
    static final int[] SLIDES = new int[4];
    static final String PAGE_SETTING = "page";
    boolean rightToLeft, loginOpening, isOnLogout, accept, cleared;
    int selectedPage, saved, launches;
    IntroTest preferences = this, pager = this, MessagesController = this;
    void setCurrentItem(int position, boolean animate) { selectedPage = toLogicalPage(position); }
    static class LoginActivity {}
    boolean presentFragment(LoginActivity login, boolean remove) { launches++; return accept && remove; }
    IntroTest getGlobalMainSettings() { return this; }
    IntroTest edit() { return this; }
    IntroTest remove(String key) { cleared = true; return this; }
    void apply() {}
    int getInt(String key, int fallback) { return saved; }
    void restore() { /*restore*/ }
    /*rtl*/
    /*action*/
    void check(boolean ok) { if (!ok) throw new AssertionError(); }
    void run(boolean rtl) {
        rightToLeft = rtl;
        for (saved = -1; saved <= 6; saved++) {
            restore();
            check(selectedPage == Math.max(0, Math.min(3, saved)));
        }
        isOnLogout = true;
        restore();
        for (int page = 0; page < 4; page++) {
            check(selectedPage == page && launches == 0 && !cleared);
            check(toPhysicalPage(page) == (rtl ? 3 - page : page));
            if (page < 3) onActionClick();
        }
        onActionClick();
        check(!cleared && !loginOpening && launches == 1);
        accept = true;
        onActionClick();
        onActionClick();
        check(cleared && launches == 2);
    }
    public static void main(String[] args) { new IntroTest().run(false); new IntroTest().run(true); }
}
""".replace("/*restore*/", restore).replace("/*rtl*/", rtl).replace("/*action*/", action)
    with tempfile.TemporaryDirectory(prefix="wegram-intro-") as directory:
        path = Path(directory) / "IntroTest.java"
        path.write_text(harness, encoding="utf-8")
        subprocess.run([java, str(path)], check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--java", default="java")
    check_resources()
    java = parser.parse_args().java
    check_navigation(java)
    check_artwork()
    check_artwork_lifecycle(java)
    print("PASS English intro, WebP decoding lifecycle, locale fallback, resume, RTL and login")
