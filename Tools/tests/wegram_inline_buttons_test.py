#!/usr/bin/env python3
"""Trace the production inline button renderer with host-side Android stand-ins."""

import argparse
from pathlib import Path
import re
import subprocess
import tempfile
import textwrap


REPO = Path(__file__).resolve().parents[2]
MAIN = REPO / "TMessagesProj/src/main"
JAVA = MAIN / "java"
PRODUCTION = (
    "org/telegram/ui/Cells/BotButton.java",
    "org/telegram/messenger/BotInlineKeyboard.java",
    "org/telegram/messenger/utils/tlutils/TLKeyboardHelper.java",
)


def write_class(root, package, name, body):
    output = root.joinpath(*package.split("."), name + ".java")
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(f"package {package};\n" + textwrap.dedent(body), encoding="utf-8")


def android_stubs(root):
    def write(package, name, body):
        write_class(root, package, name, body)

    for annotation in ("DrawableRes", "NonNull", "Nullable", "StringRes"):
        write("androidx.annotation", annotation, f"public @interface {annotation} {{}}")
    write("android.animation", "Animator", "public class Animator {}")
    write("android.animation", "AnimatorListenerAdapter", """
        public class AnimatorListenerAdapter {
            public void onAnimationEnd(Animator animation) {}
        }
    """)
    write("android.animation", "ValueAnimator", """
        public class ValueAnimator extends Animator {
            public static ValueAnimator ofFloat(float... values) { return new ValueAnimator(); }
            public void addUpdateListener(java.util.function.Consumer<ValueAnimator> listener) {}
            public Object getAnimatedValue() { return 0f; }
            public void addListener(AnimatorListenerAdapter listener) {}
            public void removeAllListeners() {}
            public void cancel() {}
            public void setInterpolator(Object interpolator) {}
            public void setDuration(long duration) {}
            public void start() {}
        }
    """)
    write("android.view.animation", "OvershootInterpolator", """
        public class OvershootInterpolator { public OvershootInterpolator(float tension) {} }
    """)
    write("android.graphics", "Color", """
        public class Color {
            public static final int WHITE = 0xffffffff;
            public static final int BLACK = 0xff000000;
            public static final int TRANSPARENT = 0;
            public static int alpha(int color) { return color >>> 24; }
        }
    """)
    write("android.graphics", "ColorFilter", "public class ColorFilter {}")
    write("android.graphics", "PorterDuff", "public class PorterDuff { public enum Mode { SRC_IN } }")
    write("android.graphics", "PorterDuffColorFilter", """
        public class PorterDuffColorFilter extends ColorFilter {
            public final int color;
            public PorterDuffColorFilter(int color, PorterDuff.Mode mode) { this.color = color; }
        }
    """)
    write("android.graphics", "Paint", """
        public class Paint {
            public static final int ANTI_ALIAS_FLAG = 1;
            public enum Style { FILL, STROKE }
            public Style style = Style.FILL;
            public float width;
            public int linkColor;
            private int color;
            public Paint() {}
            public Paint(int flags) {}
            public void setColor(int color) { this.color = color; }
            public int getColor() { return color; }
            public void setStyle(Style style) { this.style = style; }
            public void setStrokeWidth(float width) { this.width = width; }
        }
    """)
    write("android.graphics", "Path", """
        public class Path {
            public enum Direction { CW }
            public void rewind() {}
            public void addRoundRect(RectF rect, float[] radii, Direction direction) {}
        }
    """)
    write("android.graphics", "RectF", """
        public class RectF {
            public float left, right, top, bottom;
            public RectF() {}
            public RectF(float left, float top, float right, float bottom) {
                this.left = left; this.top = top; this.right = right; this.bottom = bottom;
            }
            public float centerX() { return (left + right) / 2; }
            public float centerY() { return (top + bottom) / 2; }
            public float width() { return right - left; }
            public void set(RectF src) {
                left = src.left; top = src.top; right = src.right; bottom = src.bottom;
            }
            public void inset(float x, float y) {}
        }
    """)
    write("android.graphics", "Canvas", """
        import java.util.ArrayDeque;
        import java.util.ArrayList;
        import java.util.List;
        public class Canvas {
            public record Layer(int color, Paint.Style style, float width, boolean clipped) {}
            public record Icon(String name, ColorFilter filter) {}
            public final List<Layer> layers = new ArrayList<>();
            public final List<Icon> icons = new ArrayList<>();
            public final List<Integer> textColors = new ArrayList<>();
            private final ArrayDeque<Boolean> clipStates = new ArrayDeque<>();
            private boolean clipped;
            public int save() { clipStates.push(clipped); return clipStates.size(); }
            public void restore() { clipped = clipStates.pop(); }
            public void scale(float sx, float sy, float x, float y) {}
            public boolean clipPath(Path path) { clipped = true; return true; }
            public void drawPath(Path path, Paint paint) {
                layers.add(new Layer(paint.getColor(), paint.style, paint.width, clipped));
            }
        }
    """)
    write("android.graphics.drawable", "Drawable", """
        import android.graphics.Canvas;
        import android.graphics.ColorFilter;
        public class Drawable {
            private ColorFilter filter;
            private final String name;
            public Drawable() { this("icon"); }
            public Drawable(String name) { this.name = name; }
            public void setBounds(int left, int top, int right, int bottom) {}
            public void setAlpha(int alpha) {}
            public void setColorFilter(ColorFilter filter) { this.filter = filter; }
            public ColorFilter getColorFilter() { return filter; }
            public int getIntrinsicWidth() { return 12; }
            public void draw(Canvas canvas) { canvas.icons.add(new Canvas.Icon(name, getColorFilter())); }
        }
    """)
    write("android.graphics.drawable", "ColorDrawable", """
        public class ColorDrawable extends Drawable {
            private final int color;
            public ColorDrawable(int color) { this.color = color; }
            public int getColor() { return color; }
        }
    """)
    write("android.graphics.drawable", "BitmapDrawable", "public class BitmapDrawable extends Drawable {}")
    write("org.telegram.utils.wallpaper.drawable", "MotionBackgroundDrawable", """
        public class MotionBackgroundDrawable extends android.graphics.drawable.Drawable {
            private final int[] colors;
            public MotionBackgroundDrawable(int... colors) { this.colors = colors; }
            public int[] getColors() { return colors; }
        }
    """)
    write("androidx.core.graphics", "ColorUtils", """
        public class ColorUtils {
            public static int compositeColors(int foreground, int background) {
                int alpha = foreground >>> 24;
                int result = 0xff000000;
                for (int shift : new int[] {16, 8, 0}) {
                    int front = (foreground >> shift) & 255;
                    int back = (background >> shift) & 255;
                    result |= ((front * alpha + back * (255 - alpha)) / 255) << shift;
                }
                return result;
            }
            private static double toLinear(int channel) {
                double v = channel / 255.0;
                return v <= .04045 ? v / 12.92 : Math.pow((v + .055) / 1.055, 2.4);
            }
            public static double calculateContrast(int fg, int bg) {
                double a = calculateLuminance(fg) + .05, b = calculateLuminance(bg) + .05;
                return Math.max(a, b) / Math.min(a, b);
            }
            public static double calculateLuminance(int color) {
                return toLinear((color >> 16) & 255) * .2126 + toLinear((color >> 8) & 255) * .7152 + toLinear(color & 255) * .0722;
            }
        }
    """)


def telegram_stubs(root):
    def write(package, name, body):
        write_class(root, f"org.telegram.{package}", name, body)

    write("messenger", "AndroidUtilities", """
        public class AndroidUtilities {
            public static final float screenRefreshRate = 60;
            public static int dp(float value) { return (int) Math.ceil(value); }
            public static float dpf2(float value) { return value; }
            public static int getAverageColor(int a, int b) {
                return 0xff000000 | (((a & 0xfefefe) + (b & 0xfefefe)) >>> 1);
            }
        }
    """)
    write("messenger", "SharedConfig", "public class SharedConfig { public static int bubbleRadius = 12; }")
    write("messenger", "MessageObject", """
        public class MessageObject {
            public static final int POSITION_FLAG_LEFT = 1;
            public static final int POSITION_FLAG_BOTTOM = 2;
            public static final int POSITION_FLAG_RIGHT = 4;
        }
    """)
    write("messenger", "Utilities", """
        public class Utilities {
            public static float clamp(float value, float max, float min) { return Math.max(min, Math.min(max, value)); }
        }
    """)
    write("messenger", "LocaleController", """
        public class LocaleController { public static String getString(int key) { return ""; } }
    """)
    button_source = (JAVA / "org/telegram/messenger/BotInlineKeyboard.java").read_text(encoding="utf-8")
    classes = {}
    for kind, name in re.findall(r"R\.(string|drawable)\.(\w+)", button_source):
        classes.setdefault(kind, {})[name] = len(classes.get(kind, {})) + 1
    declarations = "\n".join(
        f"public static class {kind} {{\n"
        + "\n".join(f"public static final int {name} = {number};" for name, number in members.items())
        + "\n}"
        for kind, members in classes.items()
    )
    write("messenger", "R", "public class R {" + declarations + "}")
    write("tgnet", "TLRPC", """
        import java.util.ArrayList;
        import org.telegram.tgnet.tl.TL_keyboard;
        public class TLRPC {
            public static class ReplyMarkup { public boolean force_reply; }
            public static class TL_replyKeyboardForceReply extends ReplyMarkup {}
            public static class TL_replyKeyboardMarkup extends ReplyMarkup {}
            public static class TL_replyInlineMarkup extends ReplyMarkup {
                public final ArrayList<Row> rows = new ArrayList<>();
            }
            public static class Row {
                public final ArrayList<TL_keyboard.KeyboardInlineButton> buttons = new ArrayList<>();
            }
            public static class TL_reactionCount {}
        }
    """)
    keyboard = (JAVA / "org/telegram/tgnet/tl/TL_keyboard.java").read_text(encoding="utf-8")
    style = re.search(r"(?ms)^    public static class KeyboardButtonStyle extends TLObject \{.+?^    \}", keyboard)
    assert style, "Production TL style declaration moved"
    write("tgnet.tl", "TL_keyboard", """
        public class TL_keyboard {
            public static final int FLAG_0 = 1, FLAG_1 = 2, FLAG_2 = 4, FLAG_3 = 8;
            public static class InputSerializedData {
                private final int flags;
                private final long icon;
                public InputSerializedData(int flags, long icon) { this.flags = flags; this.icon = icon; }
                public int readInt32(boolean exception) { return flags; }
                public long readInt64(boolean exception) { return icon; }
            }
            public static class OutputSerializedData {
                public void writeInt32(int value) {}
                public void writeInt64(long value) {}
            }
            public static class TLObject {
                public void readParams(InputSerializedData data, boolean exception) {}
                public void serializeToStream(OutputSerializedData data) {}
                protected static boolean hasFlag(int flags, int flag) { return (flags & flag) != 0; }
                protected static int setFlag(int flags, int flag, boolean enabled) {
                    return enabled ? flags | flag : flags & ~flag;
                }
                protected static <T extends TLObject> T TLdeserialize(Class<T> type, T object,
                        InputSerializedData data, int constructor, boolean exception) {
                    if (object != null) object.readParams(data, exception);
                    return object;
                }
            }
            public static class ButtonTypeProto {}
            public interface KeyboardButtonProto { ButtonTypeProto getType(); }
            public static class KeyboardInlineButton implements KeyboardButtonProto {
                public String text;
                public KeyboardButtonStyle style;
                public ButtonTypeProto type;
                public ButtonTypeProto getType() { return type; }
            }
            public static class TL_inlineButtonTypeUrl extends ButtonTypeProto { public String url = "https://example.test/"; }
            public static class TL_inlineButtonTypeCallback extends ButtonTypeProto {}
            public static class TL_inlineButtonTypeCopy extends ButtonTypeProto {}
            public static class TL_inlineButtonTypeWebView extends ButtonTypeProto {}
            public static class TL_buttonTypeSimpleWebView extends ButtonTypeProto {}
            public static class TL_inlineButtonTypeSwitchInline extends ButtonTypeProto {}
            public static class TL_buttonTypeRequestPeer extends ButtonTypeProto {}
            public static class TL_inlineButtonTypeBuy extends ButtonTypeProto {}
    """ + style.group() + "\n}")
    write("ui", "LinkManager", """
        public class LinkManager {
            public static boolean isWebAppLink(String url) { return url.startsWith("https://t.me/"); }
        }
    """)
    write("ui.Cells", "BaseCell", """
        public class BaseCell {
            public static void setDrawableBounds(android.graphics.drawable.Drawable icon, float x, float y) {}
        }
    """)
    write("ui.Components", "LoadingDrawable", """
        import android.graphics.Paint;
        import android.graphics.RectF;
        import android.graphics.drawable.Drawable;
        public class LoadingDrawable extends Drawable {
            public final Paint strokePaint = new Paint();
            public int[] colors;
            private boolean disappearing;
            public LoadingDrawable() { super("loading"); }
            public void setRadiiDp(float radius) {}
            public void setAppearByGradient(boolean gradient) {}
            public void setRadii(float[] radii) {}
            public boolean isDisappeared() { return false; }
            public boolean isDisappearing() { return disappearing; }
            public void reset() {}
            public void resetDisappear() { disappearing = false; }
            public void disappear() { disappearing = true; }
            public void setBounds(RectF rect) {}
            public void setColors(int... colors) { this.colors = colors; }
        }
    """)
    write("ui.Components", "Text", """
        import android.graphics.Canvas;
        import android.graphics.Paint;
        public class Text {
            public final Paint paint = new Paint();
            public Text(int nativeColor) { paint.setColor(nativeColor); paint.linkColor = nativeColor; }
            public float getWidth() { return 30f; }
            public void ellipsize(float width) {}
            public void draw(Canvas canvas, float x, float y, float alpha) { canvas.textColors.add(paint.getColor()); }
            public void draw(Canvas canvas, float x, float y, int color, float alpha) {
                paint.setColor(color);
                paint.linkColor = color;
                draw(canvas, x, y, alpha);
            }
        }
    """)
    write("ui.Components", "AnimatedEmojiDrawable", """
        import android.graphics.ColorFilter;
        import android.graphics.drawable.Drawable;
        public class AnimatedEmojiDrawable extends Drawable {
            private final boolean colorable;
            private boolean loaded;
            private ColorFilter pending;
            public AnimatedEmojiDrawable(boolean colorable) {
                super(colorable ? "mono-emoji" : "color-emoji");
                this.colorable = colorable;
            }
            public boolean canOverrideColor() { return loaded && colorable; }
            public void bind() {
                loaded = true;
                if (canOverrideColor()) super.setColorFilter(pending);
            }
            @Override public void setColorFilter(ColorFilter filter) {
                if (!loaded) pending = filter;
                else if (canOverrideColor()) super.setColorFilter(filter);
            }
        }
    """)
    write("ui.ActionBar", "Theme", """
        import android.graphics.Color;
        import android.graphics.Paint;
        import android.graphics.PorterDuff;
        import android.graphics.PorterDuffColorFilter;
        import android.graphics.drawable.Drawable;
        import java.util.Map;
        public class Theme {
            public static final int key_chat_inlineBotButtonBackground = 0;
            public static final int key_chat_inlineBotButtonText = 1;
            public static final int key_chat_inlineBotButtonBorder = 2;
            public static final int key_botKeyboard_button_primary = 3;
            public static final int key_botKeyboard_button_success = 4;
            public static final int key_botKeyboard_button_danger = 5;
            public static final int key_chat_serviceBackgroundSelector = 6;
            public static final int key_chat_compact_botButtonText = 7;
            public static final int key_chat_botButtonText = 8;
            public static final int key_chat_messagePanelBackground = 9, key_listSelector = 10;
            public static final int key_chat_botKeyboardButtonText = 11, key_chat_botKeyboardButtonBackground = 12;
            public static final int key_chat_botKeyboardButtonBackgroundPressed = 13;
            public static final int key_buttonNeutral = 14, key_buttonNeutralText = 15;
            public static final int key_featuredStickers_addButton = 16, key_featuredStickers_buttonText = 17;
            public static final int key_dialogButton = 18;
            public static final String key_paint_chatActionBackground = "paintChatActionBackground";
            public static final String THEME_BACKGROUND_SLUG = "t";
            private static final String[] keyNames = {
                "chat_inlineBotButtonBackground", "chat_inlineBotButtonText", "chat_inlineBotButtonBorder",
                "botKeyboard_button_primary", "botKeyboard_button_success", "botKeyboard_button_danger",
                "chat_serviceBackgroundSelector", "chat_compact_botButtonText", "chat_botButtonText",
                "chat_messagePanelBackground", "listSelector", "chat_botKeyboardButtonText", "chat_botKeyboardButtonBackground",
                "chat_botKeyboardButtonBackgroundPressed", "buttonNeutral", "buttonNeutralText",
                "featuredStickers_addButton", "featuredStickers_buttonText", "dialogButton"
            };
            public static final String key_drawable_botLink = "url";
            public static final String key_drawable_botInline = "inline";
            public static final String key_drawable_botInvite = "invite";
            public static final String key_drawable_botWebView = "webview";
            public static final String key_drawable_botLock = "lock";
            public static final Paint chat_actionBackgroundGradientDarkenPaint = new Paint();
            public static final Drawable chat_botCardDrawable = new Drawable("card");
            public static final int NATIVE_ICON = 0xffcddbeb;
            public static final int DARKEN = 0x15000000;
            public static final int NATIVE_SERVICE = 0xffeeeeee;
            public static final Paint chat_actionBackgroundPaint = new Paint();
            private static Map<String, Integer> active = Map.of();
            private static int generation;
            private static boolean gradient;
            private static boolean wegramBuiltIn;
            private static boolean dark;
            private static String backgroundSlug;
            private static Drawable wallpaper;
            public static int serviceMessageColorBackup;
            private static final ThemeInfo themeInfo = new ThemeInfo();
            public static int colorReads;
            public static class ThemeInfo {
                public boolean isWegramBuiltIn() { return wegramBuiltIn; }
            }
            public interface ResourcesProvider {
                default ThemeInfo getEffectiveTheme() { return null; }
                default boolean usesAppThemeForInlineBotButtons() { return true; }
                default boolean hasGradientService() { return false; }
                default boolean isDark() { return false; }
                default Paint getPaint(String key) { return null; }
            }
            static { chat_actionBackgroundGradientDarkenPaint.setColor(DARKEN); }
            public static void apply(Map<String, Integer> palette, boolean gradientService) {
                apply(palette, gradientService, false, false);
            }
            public static void apply(Map<String, Integer> palette, boolean gradientService, boolean builtIn, boolean night) {
                active = palette;
                gradient = gradientService;
                wegramBuiltIn = builtIn;
                dark = night;
                backgroundSlug = builtIn ? THEME_BACKGROUND_SLUG : "default";
                wallpaper = null;
                serviceMessageColorBackup = 0;
                generation++;
            }
            public static boolean mistyCeladon;
            public static boolean isWegramMistyCeladon(ResourcesProvider provider) {
                return mistyCeladon && hasWegramLinkPalette(provider);
            }
            public static boolean hasWegramLinkPalette(ResourcesProvider provider) {
                ThemeInfo theme = getEffectiveTheme(provider);
                return theme != null && theme.isWegramBuiltIn();
            }
            public static int[] createSimpleSelectorRoundRectDrawable(int a, int b, int c, int d, int fill, int pressed, int down) {
                return new int[]{fill, pressed, down};
            }
            public static ThemeInfo getActiveTheme() { return themeInfo; }
            public static ThemeInfo getEffectiveTheme(ResourcesProvider provider) {
                return provider == null ? getActiveTheme() : provider.getEffectiveTheme();
            }
            public static boolean isCurrentThemeDark() { return dark; }
            public static String getSelectedBackgroundSlug() { return backgroundSlug; }
            public static void setSelectedBackgroundSlug(String slug) { backgroundSlug = slug; }
            public static void setCachedWallpaper(Drawable drawable) { wallpaper = drawable; }
            public static Drawable getCachedWallpaperNonBlocking() { return wallpaper; }
            public static int getThemeGenerationId() { return generation; }
            public static boolean hasThemeKey(int key) { colorReads++; return active.containsKey(keyNames[key]); }
            public static int getCurrentColor(int key) { colorReads++; return active.getOrDefault(keyNames[key], 0); }
            public static int getColor(int key, ResourcesProvider provider) {
                return active.getOrDefault(keyNames[key], getDefaultColor(key));
            }
            public static int getDefaultColor(int key) {
                return switch (key) {
                    case key_botKeyboard_button_primary -> 0xff229af0;
                    case key_botKeyboard_button_success -> 0xff40b135;
                    case key_botKeyboard_button_danger -> 0xffdb4646;
                    case key_chat_serviceBackgroundSelector -> 0x20ffffff;
                    case key_chat_compact_botButtonText -> 0xff000000;
                    case key_chat_botButtonText -> Color.WHITE;
                    default -> NATIVE_SERVICE;
                };
            }
            public static int multAlpha(int color, float factor) {
                return (Math.min(255, (int) (Color.alpha(color) * factor)) << 24) | (color & 0xffffff);
            }
            public static boolean hasGradientService() { return gradient; }
            public static Paint getThemePaint(String key, ResourcesProvider provider) {
                Paint provided = provider != null ? provider.getPaint(key) : null;
                if (provided != null) {
                    return provided;
                }
                chat_actionBackgroundPaint.setColor(active.getOrDefault("chat_serviceBackground", NATIVE_SERVICE));
                return chat_actionBackgroundPaint;
            }
            public static Drawable getThemeDrawable(String key, ResourcesProvider provider) {
                Drawable drawable = new Drawable(key);
                drawable.setColorFilter(new PorterDuffColorFilter(NATIVE_ICON, PorterDuff.Mode.SRC_IN));
                return drawable;
            }
            public static Drawable createRadSelectorDrawable(int color, int top, int bottom) {
                Drawable drawable = new Drawable("ripple");
                setSelectorDrawableColor(drawable, color, true);
                return drawable;
            }
            public static void setSelectorDrawableColor(Drawable drawable, int color, boolean selected) {
                drawable.setColorFilter(new PorterDuffColorFilter(color, PorterDuff.Mode.SRC_IN));
            }
        }
    """)


def render_fixture():
    # Execute the same foreground updates and bounds arithmetic used by the Android controls.
    fixture = Path(__file__).with_name("WegramInlineButtonsFixture.java.in").read_text(encoding="utf-8")
    for token, source, start, end in (
        ("// REPLY_KEYS", "bots/BotKeyboardView", "        public void updateColors() {", "        }"),
        ("// COUNTER", "Stories/recorder/ButtonWithCounterView", "    public void updateColors() {", "    }"),
        ("// BOUNDS", "Cells/ChatMessageCell", "    public int getBoundsLeft() {", "    }"),
    ):
        java = (JAVA / ("org/telegram/ui/" + source + ".java")).read_text(encoding="utf-8")
        match = re.search("(?ms)^" + re.escape(start) + ".+?^" + re.escape(end) + "$", java)
        assert match and fixture.count(token) == 1, source
        fixture = fixture.replace(token, match[0])
    return fixture


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--javac", default="javac")
    parser.add_argument("--java", default="java")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="wegram-inline-buttons-") as directory:
        root = Path(directory)
        android_stubs(root)
        telegram_stubs(root)
        write_class(root, "org.telegram.ui.Cells", "WegramInlineButtonsFixture", render_fixture())
        classes = root / "classes"
        sources = [str(path) for path in sorted(root.rglob("*.java"))]
        sources += [str(JAVA / source) for source in PRODUCTION]
        subprocess.run([args.javac, "-encoding", "UTF-8", "-d", str(classes), *sources], check=True)
        subprocess.run([args.java, "-cp", str(classes), "org.telegram.ui.Cells.WegramInlineButtonsFixture",
                        str(MAIN / "assets")], check=True)


if __name__ == "__main__":
    main()
