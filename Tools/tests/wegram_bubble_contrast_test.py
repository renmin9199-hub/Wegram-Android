"""Run WegramBubblePalette on the shipped theme tables with a host-side Android color shim."""
import argparse
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

MAIN = Path(__file__).resolve().parents[2] / "TMessagesProj/src/main"
BAR = MAIN / "java/org/telegram/ui/ActionBar"
HARNESS = r"""
import java.util.*;

class BubbleContrastCheck {
    static class Theme {
        /* KEYS */
        record ThemeInfo(String assetName, boolean isDark, boolean isWegramBuiltIn) {}
        /* NATIVE_STYLES */
        record ResourcesProvider(SparseIntArray palette, boolean isDark) {}
        static ResourcesProvider provider;
        static int generation;
        static boolean preset;
        static int getThemeGenerationId() { return generation; }
        static boolean hasWegramLinkPalette() { return preset; }
        static boolean isAnimatingColor() { return false; }
        static boolean isCurrentThemeDark() { return provider.isDark; }
        static boolean hasThemeKey(int k,ResourcesProvider p) {
            return (p==null ? provider : p).palette.containsKey(k);
        }
        static int getColor(int k,ResourcesProvider p) {
            SparseIntArray t=(p==null ? provider : p).palette;
            if(t.containsKey(k))return t.get(k);
            if(k==key_chat_outBubbleGradient1 || k==key_chat_outBubbleGradient2 || k==key_chat_outBubbleGradient3)return 0;
            return switch(k) {
                /* NATIVE_FALLBACKS */
                default -> throw new AssertionError("Missing native role: "+names[k]);
            };
        }

        static int[] defaultColors=new int[names.length];
        static float[] getTempHsv(int n) { return new float[n]; }
        static int multAlpha(int c,float factor) { return (c&0xffffff) | ((int)((c>>>24)*factor)<<24); }
        /* TABLE_COLORS */
    }
    static class MessageDrawable { /* ALPHA */ }
    static class SparseIntArray extends TreeMap<Integer,Integer> {
        int get(int key) { return getOrDefault(key,0); }
        int get(int key,int fallback) { return getOrDefault(key,fallback); }
        int indexOfKey(int key) { return containsKey(key) ? key : -1; }
        int valueAt(int index) { return get(index); }
        void setValueAt(int index,int value) { put(index,value); }
    }
    static class ColorUtils {
        static int blendARGB(int a,int b,float t) {
            int result=0;
            for(int s=0;s<32;s+=8) result|=(int)(((a>>>s)&255)*(1-t)+((b>>>s)&255)*t)<<s;
            return result;
        }
        static double linear(int v) {
            double c=(v&255)/255.;
            return c<=.04045 ? c/12.92 : Math.pow((c+.055)/1.055,2.4);
        }
        static double luminance(int c) {
            return .2126*linear(c>>>16)+.7152*linear(c>>>8)+.0722*linear(c);
        }
        static double calculateContrast(int text,int surface) {
            check((surface>>>24)==255,"opaque surface");
            double a=luminance(over(text,surface,text>>>24,0))+.05, b=luminance(surface)+.05;
            return Math.max(a,b)/Math.min(a,b);
        }
    }
    /* PRODUCTION */
    /* ARTICLE_SPANS */
    /* NATIVE_BUTTON_PROBE */

    static class TL_keyboard {
        static class RichButtonStyle { boolean bg_primary, bg_danger, bg_success, link; }
    }
    static void checkNativeButtons() {
        var style=new TL_keyboard.RichButtonStyle();
        check(Theme.IvButtonColors.of(null)==Theme.IvButtonColors.DEFAULT, "missing style");
        for (int flag=0;flag<=4;flag++) {
            style.bg_primary=flag==1;
            style.bg_danger=flag==2;
            style.bg_success=flag==3;
            style.link=flag==4;
            var selected=Theme.IvButtonColors.of(style);
            var expected=switch(flag) {
                case 1 -> Theme.IvButtonColors.PRIMARY;
                case 2 -> Theme.IvButtonColors.DANGER;
                case 3 -> Theme.IvButtonColors.SUCCESS;
                default -> Theme.IvButtonColors.DEFAULT;
            };
            check(selected==expected,"native style selection");
            for (boolean out:new boolean[]{false,true}) {
                var side=out ? "Out" : "In";
                var name=switch(flag) {
                    case 1 -> "Primary"; case 2 -> "Danger"; case 3 -> "Success"; default -> "Default";
                };
                String prefix="chat_msgIvButton"+name+side;
                check(Theme.names[selected.getBackgroundKey(out)].equals(prefix),"native fill");
                check(Theme.names[selected.getBackgroundPressedKey(out)].equals(prefix+"Pressed"),"native press");
                check(Theme.names[selected.getTextKey(out)].equals(prefix+"Text"),"native label");
                check(Theme.names[Theme.IvButtonColors.DEFAULT_IN_TEXT.getTextKey(out)].equals(
                    "chat_msgIvButtonDefaultInline"+side+"Text"),"native inline label");
            }
        }
        System.out.println("PASS native rich message button style selection and incoming/outgoing keys");
    }

    static int over(int front,int back,int alpha,int round) {
        int rgb=0xff000000;
        for(int s=0;s<24;s+=8) rgb|=((((front>>>s)&255)*alpha+((back>>>s)&255)*(255-alpha)+round)/255)<<s;
        return rgb;
    }
    static void check(boolean ok,String reason) {
        if(!ok) throw new AssertionError(reason);
    }

    // The Android shim uses the same HSV value ranges and ARGB channel rounding.
    static class Color {
        static final int WHITE = -1;
        static int red(int c) { return (c>>>16)&255; }
        static int green(int c) { return (c>>>8)&255; }
        static int blue(int c) { return c&255; }
        static int alpha(int c) { return c>>>24; }
        static int rgb(int r,int g,int b) { return 0xff000000 | (r<<16) | (g<<8) | b; }
        static void colorToHSV(int c,float[] hsv) {
            java.awt.Color.RGBtoHSB(red(c),green(c),blue(c),hsv);
        }
        static int HSVToColor(int a,float[] hsv) {
            return (a<<24) | (java.awt.Color.HSBtoRGB(hsv[0],hsv[1],hsv[2])&0xffffff);
        }
    }

    static void checkArticle(String asset, Theme.ThemeInfo theme, SparseIntArray table, boolean out) {
        boolean dark=theme.isDark;
        String direction=asset+(out?" outgoing":" incoming");
        int fill=table.get(out ? Theme.key_chat_outBubble : Theme.key_chat_inBubble);
        int base=WegramBubblePalette.articleSurface(theme,fill,
            out ? table.get(Theme.key_chat_outBubbleGradient1) : 0,
            out ? table.get(Theme.key_chat_outBubbleGradient2) : 0,
            out ? table.get(Theme.key_chat_outBubbleGradient3) : 0);
        check((base>>>24)==255,direction+" background");
        check(WegramBubblePalette.articleSurface(new Theme.ThemeInfo(asset,dark,false),fill,0,0,0)==0,"official");
        check(WegramBubblePalette.articleSurface(null,fill,0,0,0)==0,"independent");
        int text=table.get(out ? Theme.key_chat_messageTextOut : Theme.key_chat_messageTextIn);
        int link=table.get(out ? Theme.key_chat_messageLinkOut : Theme.key_chat_messageLinkIn);
        int tableBase=out ? Theme.tableOutBubble(table,true) : fill;
        int header=table.get(out ? Theme.key_chat_outTableBackground : Theme.key_chat_inTableBackground,
                Theme.calculatedTableBackground(tableBase,dark,out));
        if(out && (asset.equals("book_pavilion.attheme") || asset.equals("silver_dunes.attheme")
                || asset.equals("misty_isle_whale.attheme"))) {
            int legacy=Theme.calculatedTableBackground(Theme.tableOutBubble(table,false),false,true);
            check(ColorUtils.calculateContrast(text,legacy)<1.5,direction+" missing regression case");
            check(tableBase==fill && ColorUtils.calculateContrast(text,header)>7,direction+" table zeros");
        }
        checkNativeRichColors(asset,dark,table,out,base,header);
        double min=100;
        for(int layer:new int[]{0,0x0a000000,header}) {
            int surface=WegramBubblePalette.articleLayer(base,layer,dark);
            for(int tint:new int[]{0,0x33ffc8b6,0x33ffffff,0x33000000,0x3300ff00,0x33ff0044,0x330599ff}) {
                int marker=WegramBubblePalette.articleMarker(tint,surface,dark);
                check((marker>>>24)<=(tint>>>24) && ((marker^tint)&0xffffff)==0,"marker hue");
                int bg=WegramBubblePalette.articleLayer(surface,marker,dark);
                for(int ink:new int[]{text,link,(text&0xffffff)|0x7f000000,0xffcc4747,0xff3b625e}) {
                    int corrected=WegramBubblePalette.articleText(ink,bg,dark);
                    if(ColorUtils.calculateContrast(ink,bg)>=4.5) check(corrected==ink,"readable ink");
                    check(WegramBubblePalette.articleText(0x00123456,bg,dark)==0x00123456,"spoiler");
                    check(WegramBubblePalette.articleText(ink,0,dark)==ink,"unrelated theme");
                    double ratio=ColorUtils.calculateContrast(corrected,bg);
                    check(ratio>=4.5,direction+" article "+Integer.toHexString(bg)+" "+ratio);
                    min=Math.min(min,ratio);
                }
            }
        }
        if(asset.equals("misty_celadon.attheme") && !out) {
            int marker=WegramBubblePalette.articleMarker(0x33ffc8b6,base,dark);
            check((marker>>>24)>0 && (marker>>>24)<51,"celadon marker attenuation");
        }
        System.out.printf(Locale.ROOT,"PASS article %s header=%08x min=%.4f%n",direction,header,min);
    }
    static void run(String asset,boolean dark,int expectedBound,int... pairs) {
        int bound=WegramBubblePalette.wallpaperBound(asset);
        check(bound!=0 && (expectedBound==0 || expectedBound==bound),asset+" wallpaper bounds");
        SparseIntArray table=new SparseIntArray();
        for(int i=0;i<pairs.length;i+=2) table.put(pairs[i],pairs[i+1]);
        Map<Integer,Integer> original=new TreeMap<>(table);
        WegramBubblePalette.apply(new Theme.ThemeInfo(asset,dark,false),table);
        WegramBubblePalette.apply(new Theme.ThemeInfo("unknown.attheme",dark,true),table);
        WegramBubblePalette.apply(null,table);
        check(original.equals(table),asset+" unrelated themes");
        Theme.ThemeInfo theme=new Theme.ThemeInfo(asset,dark,true);
        WegramBubblePalette.apply(theme,table);
        check(original.keySet().equals(table.keySet()),asset+" absent keys");
        int count=0, changed=0, gradients=0;
        double minimum=Double.MAX_VALUE;
        Set<Integer> allowed=new HashSet<>();
        for(boolean out:new boolean[]{false,true}) {
            checkArticle(asset,theme,table,out);
            int[] keys=out ? WegramBubblePalette.OUT_TEXT : WegramBubblePalette.IN_TEXT;
            List<Integer> fills=new ArrayList<>();
            fills.add(original.get(out ? Theme.key_chat_outBubble : Theme.key_chat_inBubble));
            if(out) for(int key:WegramBubblePalette.OUT_GRADIENT) {
                int stop=original.getOrDefault(key,0);
                if(stop!=0) { fills.add(stop); gradients++; }
            }
            for(int key:keys) {
                allowed.add(key);
                if(!original.containsKey(key)) continue;
                int text=table.get(key);
                count++;
                if(text!=original.get(key)) changed++;
                for(int fill:fills) for(int rounding:new int[]{0,254}) {
                int surface=over(fill,bound,MessageDrawable.WEGRAM_BUBBLE_ALPHA,rounding);
                    double ratio=ColorUtils.calculateContrast(text,surface);
                    check(ratio>=4.5,asset+" "+Theme.names[key]+" "+ratio);
                    minimum=Math.min(minimum,ratio);
                }
            }
        }
        check(count>=32,asset+" foreground coverage");
        for(int key:original.keySet()) if(!allowed.contains(key))
            check(original.get(key).equals(table.get(key)),asset+" changed "+Theme.names[key]);
        Map<Integer,Integer> corrected=new TreeMap<>(table);
        WegramBubblePalette.apply(theme,table);
        check(corrected.equals(table),asset+" repeat apply");
        System.out.printf(Locale.ROOT,"PASS %s texts=%d changed=%d stops=%d min=%.4f%n",asset,count,changed,gradients,minimum);
    }
    public static void main(String[] args) {
        check(MessageDrawable.WEGRAM_BUBBLE_ALPHA==204,"80% ordinary bubble fill");
        for(boolean dark:new boolean[]{false,true}) {
            int surface=dark ? 0xff162234 : 0xffe6eef8, good=dark ? 0xffffffff : 0xff000000;
            check(WegramBubblePalette.readableText(good,surface,dark)==good,"readable text retained");
            check(WegramBubblePalette.readableText(surface,0,dark)==surface,"unknown surface retained");
            check(WegramBubblePalette.readableText(0x00123456,surface,dark)==0x00123456,"transparent text retained");
            int adjusted=WegramBubblePalette.readableText(surface,surface,dark);
            check(ColorUtils.calculateContrast(adjusted,surface)>=4.5,"poor contrast corrected");
        }
        // The real day gradients happen to be no darker than their base. Make each stop limiting.
        Theme.ThemeInfo day=new Theme.ThemeInfo("amber_sky.attheme",false,true);
        SparseIntArray sample=new SparseIntArray();
        sample.put(Theme.key_chat_inBubble,0xffffffff);
        sample.put(Theme.key_chat_outBubble,0xffffffff);
        sample.put(Theme.key_chat_messageTextIn,0xff000000);
        sample.put(Theme.key_chat_messageTextOut,0xff666666);
        WegramBubblePalette.apply(day,sample);
        check(sample.get(Theme.key_chat_messageTextOut)==0xff666666,"readable base color");
        for(int stop:WegramBubblePalette.OUT_GRADIENT) {
            sample.put(stop,0x00bbbbbb);
            sample.put(Theme.key_chat_messageTextOut,0xff666666);
            WegramBubblePalette.apply(day,sample);
            check(sample.get(Theme.key_chat_messageTextIn)==0xff000000,"incoming unchanged");
            check(sample.get(Theme.key_chat_messageTextOut)!=0xff666666,"limiting gradient "+Theme.names[stop]);
            sample.put(stop,0xffffffff);
        }
        checkNativeButtons();
        checkArticleSpans();
        /* CASES */
    }
}
"""


def argb(value):
    if value.startswith("#"):
        return int(value[1:], 16) | (0xff000000 if len(value) == 7 else 0)
    return int(value) & 0xffffffff


def wallpaper_bound(values, jpeg, dark):
    if jpeg:
        from io import BytesIO
        from PIL import Image
        with Image.open(BytesIO(jpeg)) as image:
            rgb = [pair[int(dark)] for pair in image.convert("RGB").getextrema()]
    else:
        keys = ("chat_wallpaper", "chat_wallpaper_gradient_to",
                "key_chat_wallpaper_gradient_to2", "key_chat_wallpaper_gradient_to3")
        rgb = [(max if dark else min)((values[k] >> s) & 255 for k in keys) for s in (16, 8, 0)]
    return int.from_bytes(bytes([255, *rgb]), "big")


def run():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--javac", default="javac")
    parser.add_argument("--java", default="java")
    parser.add_argument("--artwork", action="store_true", help="Read embedded JPEG bounds with Pillow")
    args = parser.parse_args()
    prod = (BAR / "WegramBubblePalette.java").read_text("utf8")
    rich = (MAIN / "java/org/telegram/messenger/RichMessageLayout.java").read_text("utf8")
    buttons = rich[rich.index("public static class RichButton {"):rich.index("public static class RichButtonSpan ")]
    assert "Theme.IvButtonColors.of(style)" in buttons
    assert "styleKeys = Theme.IvButtonColors.DEFAULT_IN_TEXT;" in buttons
    assert "colors.getBackgroundKey(out)" in buttons and "colors.getTextKey(out)" in buttons
    assert "ColorUtils.blendARGB(backgroundColor, textColor, 0.1f)" in buttons
    assert "textButton.style != null && textButton.style.link" in rich
    assert re.search(r"final boolean drawBackground = [^;]*!link;", buttons)
    assert "tableButton" not in rich and "updateTableButtonColors" not in rich
    assert "isWegramBuiltIn()" not in buttons and "updateMessageButtonColors" not in buttons
    themes = (BAR / "Theme.java").read_text("utf8")
    table_colors = themes[themes.index("private static int tableOutBubble("):themes.index("    private static void applyCalculatedTableColors(")]
    table_colors += themes[themes.index("private static int calculatedTableBackground("):themes.index("    private static int calculatedTableBorder(")]
    assert "applyCalculatedTableColors(currentColorsNoAccent, colors, currentTheme.isDark(), currentTheme.isWegramBuiltIn());" in themes
    assert "tableOutBubble(colors, wegram)" in themes
    assert "Theme.getEffectiveTheme(provider)" in rich and "host.isCompactMode()" in rich
    assert "text.tableHeader = cell.header;" in rich and "block.striped && child.rowspan % 2 == 0" in rich
    assert "prepareArticleColors(true)" in rich and "prepareArticleColors(false)" in rich
    native_styles = themes[themes.index("public enum IvButtonColors {"):themes.index("    public interface Colorable {")]
    definitions = (BAR / "ThemeColors.java").read_text("utf8")
    names = dict(re.findall(r'colorKeysMap\.put\(key_(\w+), "(\w+)"\);', definitions))
    venue_defaults = dict(re.findall(r'defaultColors\[key_(chat_(?:in|out)VenueInfoText)\] = (0x[0-9a-f]+);', definitions))
    assert len(venue_defaults) == 2
    ids = re.findall(r'registerWegramTheme\(themeConfig,\s*[^,]+,\s*"(\w+\.attheme)",\s*\d+,\s*(true|false)', themes)
    assert len(ids) >= 10 and len(dict(ids)) == len(ids)
    assert "WegramBubblePalette.apply(currentTheme, colors);" in themes
    fallbacks = dict(re.findall(r"^\s*fallbackKeys.put\(key_(chat_msgIvButton\w+),\s*key_(\w+)\s*\);", themes, re.M))
    keys = sorted(set(fallbacks.values()) | set(re.findall(r"Theme\.key_(\w+)", prod + native_styles)) | {"chat_inBubbleSelected", "chat_inlineBotButtonText", "chat_inTableBackground", "chat_outTableBackground"})
    for side in ("in", "out"):
        for suffix in ("messageText"+side.title(), "messageLink"+side.title(), side+"TimeText",
                       side+"ReplyNameText", side+"ReplyMessageText", side+"ReplyMediaMessageText"):
            assert "chat_"+suffix in keys
    key_defs = "static final int " + ",".join(f"key_{k}={i}" for i, k in enumerate(keys)) + ";"
    key_defs += "static final String[] names={" + ",".join(f'"{k}"' for k in keys) + "};"
    calls = []
    for asset, mode in ids:
        header, _, jpeg = (MAIN / "assets" / asset).read_bytes().partition(b"\nWPS\n")
        values = {k: argb(v) for line in header.decode("utf8").splitlines()
                  if "=" in line and not line.startswith(("#", "//")) for k, v in [line.split("=", 1)]}
        for key, default in venue_defaults.items():
            assert f"getColorFromTable(colors, key_{key}, null)" in themes
            values.setdefault(names[key], int(default, 16))
        pairs = [f"{i},0x{values[names[k]]:08x}" for i, k in enumerate(keys) if names[k] in values]
        bound = wallpaper_bound(values, jpeg, mode == "true") if args.artwork else 0
        calls.append(f'run("{asset}",{mode},0x{bound:08x},' + ",".join(pairs) + ");")
    alpha = re.search(r"static final int WEGRAM_BUBBLE_ALPHA = \d+;", (BAR / "MessageDrawable.java").read_text("utf8"))[0]
    java = HARNESS.replace("/* KEYS */", key_defs).replace("/* ALPHA */", alpha)
    java = java.replace("/* NATIVE_STYLES */", native_styles).replace("/* TABLE_COLORS */", table_colors)
    java = java.replace("/* PRODUCTION */", "static " + prod[prod.index("public final class WegramBubblePalette"):])
    adapter = (MAIN / "java/org/telegram/messenger/WegramArticleContrast.java").read_text("utf8")
    flags = re.findall(r"public static final int (TEXT_FLAG_\w+)\s*=\s*([^;]+);", rich)
    declarations = "\n".join(f"static final int {k} = {v};" for k, v in flags if k in adapter)
    spans = Path(__file__).with_name("WegramArticleContrastFixture.java.in").read_text("utf8")
    spans += declarations + "\nstatic " + adapter[adapter.index("final class WegramArticleContrast"):]
    java = java.replace("/* ARTICLE_SPANS */", spans)
    probe = Path(__file__).with_name("WegramRichButtonProbe.java.in").read_text("utf8")
    updates = buttons[buttons.index("public void updateColors()"):buttons.index("public void setTextColorKey")]
    before_draw = buttons.split("public void draw(Canvas canvas) {", 1)[1].split("final float s = getPressScale();", 1)[0]
    probe = probe.replace("/* UPDATE_NATIVE_COLORS */", updates).replace("/* INVALIDATE_NATIVE_COLORS */", before_draw)
    java = java.replace("/* NATIVE_BUTTON_PROBE */", probe)
    switches = [f"case key_{k} -> t.get(key_{v});" for k, v in fallbacks.items()]
    java = java.replace("/* NATIVE_FALLBACKS */", "\n".join(switches))
    java = java.replace("/* CASES */", "\n".join(calls))
    with TemporaryDirectory(prefix="wegram-bubble-contrast-") as work:
        path = Path(work) / "BubbleContrastCheck.java"
        path.write_text(java, encoding="utf8")
        subprocess.run([args.javac, "-encoding", "UTF-8", "-d", work, str(path)], check=True)
        subprocess.run([args.java, "-cp", work, "BubbleContrastCheck"], check=True)


if __name__ == "__main__":
    run()
