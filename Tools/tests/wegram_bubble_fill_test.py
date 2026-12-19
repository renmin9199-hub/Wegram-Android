"""Run the real MessageDrawable against a host-side paint/cache recorder, not an Android renderer."""
import argparse
from pathlib import Path
import re
import subprocess
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parents[2] / "TMessagesProj/src/main"
FIXTURE = r"""
import java.nio.ByteBuffer;
import java.util.Arrays;

public class BubbleFillCheck {
    static class Theme {
        static final int key_chat_inBubble=0, key_chat_outBubble=1, key_chat_outBubbleGradient1=2,
                key_chat_outBubbleGradient2=3, key_chat_outBubbleGradient3=4, key_chat_inBubbleSelected=5,
                key_chat_outBubbleSelected=6, key_chat_outBubbleGradientAnimated=7, key_chat_inBubbleShadow=8,
                key_chat_outBubbleShadow=9, key_chat_outBubbleGradientSelectedOverlay=10,
                key_chat_compact_background=11, key_chat_compact_outBackground=12;
        static boolean shouldDrawGradientIcons=true, compact;
        static int[] palette;
        record ThemeInfo(boolean isWegramBuiltIn) {}
        static ThemeInfo current = new ThemeInfo(true);
        record ResourcesProvider(ThemeInfo theme) {
            int getColor(int k) { return palette[k]; }
            int getCurrentColor(int k) { return palette[k]; }
        }
        static ThemeInfo getEffectiveTheme(ResourcesProvider p) { return p==null ? current : p.theme; }
        static boolean isCompactMode(ResourcesProvider p) { return compact; }
        static int getColor(int k) { return palette[k]; }
        static int getCurrentColor(int k) { return palette[k]; }
    }
    static class SharedConfig { static int bubbleRadius=15; }
    static class AndroidUtilities {
        static float density=3;
        static int dp(float v) { return (int)Math.ceil(v*density); }
        static int lerp(int a,int b,float f) { return Math.round(a+(b-a)*f); }
    }
    static class Color { static int WHITE=-1; static int alpha(int c) { return c>>>24; } }
    static class ColorUtils {
        static int setAlphaComponent(int c,int a) { return (c&0xffffff)|(a<<24); }
        static int compositeColors(int c,int bg) { return c|0xff000000; }
    }
    static class Shader {
        enum TileMode { CLAMP }
        void setLocalMatrix(Matrix m) {}
    }
    static class Matrix {
        void reset() {} void postScale(float x,float y) {} void postTranslate(float x,float y) {}
    }
    static class LinearGradient extends Shader {
        int[] colors; float top;
        LinearGradient(float a,float b,float c,float d,int[] colors,float[] s,TileMode m) {
            this.colors=colors.clone(); top=b;
        }
    }
    static class BitmapShader extends Shader { BitmapShader(Bitmap b,TileMode x,TileMode y) {} }
    static class MotionBackgroundDrawable {
        void setColors(int a,int b,int c,int d,Bitmap... e) {}
        int[] getColors(){ throw new AssertionError(); }
        void setBounds(int a,int b,int c,int d) {}
        void setPostInvalidateParent(boolean b) {}
        Rect getBounds(){ return null; }
        Bitmap getBitmap(){ return null; }
        BitmapShader getBitmapShader(){ throw new AssertionError("motion gradient not expected in built-ins"); }
    }
    static class Path {
        void rewind() {} void close() {} void arcTo(RectF r,float a,float b,boolean c) {}
        void lineTo(float x,float y) {} void moveTo(float x,float y) {}
    }
    static class RectF { void set(float a,float b,float c,float d) {} }
    static class Rect {
        int left,right,top,bottom;
        int width(){ return right-left; } int height(){ return bottom-top; }
        boolean isEmpty(){return width()<=0;}
        void set(Rect src){left=src.left;right=src.right;top=src.top;bottom=src.bottom;}
    }
    static class Bitmap {
        enum Config { ARGB_8888 }
        int argb;
        static Bitmap createBitmap(int w,int h,Config c){ return new Bitmap(); }
        int getWidth(){return 150;} int getHeight(){return 120;}
        void setHasAlpha(boolean b) {} void recycle() {}
    }
    static class ColorFilter {}
    static class PixelFormat { static int TRANSPARENT=0; }
    static class PorterDuff { enum Mode { CLEAR,MULTIPLY } }
    static class PorterDuffXfermode { PorterDuffXfermode(PorterDuff.Mode m) {} }
    static class PorterDuffColorFilter extends ColorFilter { PorterDuffColorFilter(int c,PorterDuff.Mode m) {} }
    static class Paint {
        static int ANTI_ALIAS_FLAG=1;
        enum Style { FILL, STROKE }
        Style style=Style.FILL;
        int argb=-1;
        Shader shader;
        Paint(int... flags) {}
        void set(Paint p){argb=p.argb;shader=p.shader;style=p.style;}
        void setColor(int c){argb=c;}
        void setAlpha(int a){argb=ColorUtils.setAlphaComponent(argb,a);}
        int getAlpha(){return argb>>>24;}
        Style getStyle(){return style;}
        void setShader(Shader s){shader=s;}
        void setColorFilter(ColorFilter c){} void setXfermode(PorterDuffXfermode m){}
        void setShadowLayer(float a,float b,float c,int d){}
    }
    static class Drawable {
        private int opacity=255;
        private Rect rect=new Rect();
        void draw(Canvas c){} void setColorFilter(ColorFilter c){} void setColorFilter(int c,PorterDuff.Mode m){}
        void setAlpha(int a){opacity=a;} int getAlpha(){return opacity;} int getOpacity(){return 0;}
        void setBounds(int a,int b,int c,int d){rect.left=a;rect.top=b;rect.right=c;rect.bottom=d;}
        void setBounds(Rect r){rect.set(r);}
        Rect getBounds(){return rect;}
    }
    static class NinePatchBuilder {
        static int NO_COLOR=1,TRANSPARENT_COLOR=0;
        static ByteBuffer createNinePatchChunk(int... a){return ByteBuffer.allocate(1);}
    }
    static class NinePatchDrawable extends Drawable {
        int fill;
        NinePatchDrawable(Bitmap b,byte[] chunk,Rect r,Object n){fill=b.argb;}
        void draw(Canvas c){c.color=fill;c.scale=getAlpha();c.patch=this;}
    }
    static class Canvas {
        int color,scale=255,draws;
        NinePatchDrawable patch;
        Bitmap target;
        Paint brush;
        LinearGradient gradient;
        Canvas(){} Canvas(Bitmap bitmap){target=bitmap;}
        void drawPath(Path path, Paint p){
            if(target!=null){target.argb=p.argb;return;}
            if(draws++==0){color=p.argb;brush=p;gradient=(LinearGradient)p.shader;}
        }
        int opacity(){return ((color>>>24)*scale+127)/255;}
    }
    /* DRAWABLE */
    static void check(boolean ok,String reason) { if(!ok)throw new AssertionError(reason); }
    static Canvas draw(MessageDrawable d,int alpha) {
        d.setBounds(0,0,360,180);
        d.setTop(19,540,900,900,25,0,false,false);
        d.setAlpha(alpha);
        Canvas c=new Canvas();
        d.drawCached(c,new MessageDrawable.PathDrawParams());
        return c;
    }
    static void runTheme(String name,int... keys) {
        Theme.palette=Arrays.copyOf(keys,13);
        Theme.palette[Theme.key_chat_outBubbleGradientSelectedOverlay]=0x33224455;
        for(boolean out:new boolean[]{false,true}) for(int type:new int[]{0,1}) {
            int base=keys[out?1:0];
            MessageDrawable d=new MessageDrawable(type,out,false);
            Canvas full=draw(d,255), half=draw(d,128), again=draw(d,255);
            check(full.opacity()==204 && half.opacity()==102 && again.opacity()==204,name+" animation");
            if(!out || keys[2]==0) {
                check(full.patch!=null && full.patch==again.patch && full.color==ColorUtils.setAlphaComponent(base,204),name+" solid cache");
                d.setRoundRadius(9);
                Canvas path=draw(d,128);
                check(path.patch==null && path.opacity()==102 && (path.color&0xffffff)==(base&0xffffff),name+" path");
            } else {
                check(full.gradient!=null && full.gradient==again.gradient && full.brush==again.brush,name+" gradient reuse");
                LinearGradient icons=(LinearGradient)d.getGradientShader();
                check(icons!=full.gradient && d.getPaint().shader==icons,name+" separate icon shader");
                int n=icons.colors.length;
                for(int i=0;i<n;i++) {
                    int original=(i==n-1)?base:keys[n-i];
                    check(icons.colors[i]==original && full.gradient.colors[i]==(original|0xff000000),name+" gradient RGB");
                }
                d.setTop(19,540,900,900,51,0,false,false);
                Canvas changed=new Canvas(); d.draw(changed);
                check(changed.gradient!=full.gradient && changed.gradient.top==51,name+" inset cache invalidation");
            }
            Paint custom=new Paint();custom.setColor(0x77221148);
            Canvas supplied=new Canvas(); d.draw(supplied,custom);
            check(supplied.brush==custom && custom.argb==0x77221148,name+" custom pass");
            Canvas selected=draw(new MessageDrawable(type,out,true),255);
            if(out && keys[2]!=0) check(selected.draws==2 && selected.gradient.colors[0]==keys[4],name+" overlay");
            else check(selected.color==keys[out?6:5],name+" selected");
        }
        System.out.println("PASS "+name);
    }
    public static void main(String[] args) {
        /* THEMES */
        Theme.palette=new int[13];
        Theme.palette[0]=0xd1ffffff;Theme.palette[1]=0xd900aacc;
        MessageDrawable d=new MessageDrawable(0,false,false);
        check(draw(d,255).opacity()==204,"active built-in");
        d.setResourceProvider(new Theme.ResourcesProvider(null));
        check(draw(d,255).opacity()==209,"separate chat palette");
        d.setResourceProvider(new Theme.ResourcesProvider(new Theme.ThemeInfo(false)));
        check(draw(d,255).opacity()==209,"native theme");
        d.setResourceProvider(new Theme.ResourcesProvider(Theme.current));
        check(draw(d,255).opacity()==204,"restored shared cache");
        d.themePreview=true;
        check(draw(d,255).opacity()==209 && draw(new MessageDrawable(2,false,false),255).opacity()==209,"previews");
        d.themePreview=false;d.overrideColor=0x43112233;
        check(draw(d,255).color==0x43112233,"explicit color");
        Theme.compact=true;
        check(draw(new MessageDrawable(0,true,false),255).opacity()==255,"compact");
        check(draw(new MessageDrawable(0,false,false),255).patch==null,"compact incoming");
        System.out.println("PASS selection, animation, custom paints, provider switches, previews, compact and explicit colors");
    }
}
"""


def run():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--javac", default="javac")
    parser.add_argument("--java", default="java")
    args = parser.parse_args()
    ui = ROOT / "java/org/telegram/ui/ActionBar"
    src = (ui / "MessageDrawable.java").read_text("utf-8")
    src = "static class MessageDrawable extends Drawable {" + src.split("public class MessageDrawable extends Drawable {", 1)[1]
    themes = (ui / "Theme.java").read_text("utf-8")
    ids = sorted(set(re.findall(r'new WegramPageBackground\("wegram_root_bg_(\w+)\.jpg"', themes)))
    assert "dragon_rider" in ids and len(ids) >= 10
    calls = []
    for slug in ids:
        raw = (ROOT / "assets" / (slug + ".attheme")).read_bytes().split(b"WPS", 1)[0].decode("utf-8")
        values = dict(line.split("=", 1) for line in raw.splitlines() if "=" in line)

        def color(key):
            value = values.get("chat_" + key, "0")
            if value.startswith("#"):
                value = ("ff" if len(value) == 7 else "") + value[1:]
                return "0x" + value
            return str(int(value))

        keys = ("inBubble", "outBubble", "outBubbleGradient", "outBubbleGradient2", "outBubbleGradient3",
                "inBubbleSelected", "outBubbleSelected", "outBubbleGradientAnimated")
        calls.append('runTheme("' + slug + '",' + ",".join(map(color, keys)) + ");")
    harness = FIXTURE.replace("/* DRAWABLE */", src).replace("/* THEMES */", "\n".join(calls))
    with TemporaryDirectory(prefix="wegram-bubble-") as d:
        file = Path(d) / "BubbleFillCheck.java"
        file.write_text(harness, encoding="utf-8")
        subprocess.run([args.javac, "-encoding", "UTF-8", "-d", d, str(file)], check=True)
        subprocess.run([args.java, "-cp", d, "BubbleFillCheck"], check=True)


if __name__ == "__main__":
    run()
