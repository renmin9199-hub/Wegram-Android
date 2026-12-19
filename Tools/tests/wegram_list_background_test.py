#!/usr/bin/env python3
"""Run the production list-background store on disk with deterministic UI/worker queues."""
import argparse
from pathlib import Path
import subprocess
import tempfile
from xml.etree import ElementTree


HARNESS = r"""
import java.io.*;
import java.nio.file.*;
import java.nio.charset.StandardCharsets;
import java.security.*;
import java.util.*;

class BackgroundTest {
    static final ArrayDeque<Runnable> ui = new ArrayDeque<>();
    static final class Looper {
        static int myLooper() { return 1; }
        static int getMainLooper() { return 1; }
    }
    static class AndroidUtilities {
        static void runOnUIThread(Runnable r) { ui.add(r); }
    }
    static class Utilities {
        interface Callback<T> { void run(T result); }
        static class Worker extends ArrayDeque<Runnable> {
            boolean reject;
            boolean postRunnable(Runnable r) { return !reject && add(r); }
        }
        static final Worker themeQueue = new Worker();
        static String bytesToHex(byte[] bytes) { return HexFormat.of().formatHex(bytes); }
    }
    static class UserConfig {
        static final int MAX_ACCOUNT_COUNT = 30;
        static int selectedAccount = 29;
        static final UserConfig[] slots = new UserConfig[30];
        long owner, generation = 1;
        UserConfig(long id) {owner = id;}
        static UserConfig getInstance(int account) { return slots[account]; }
        long getClientUserId() { return owner; }
        long getLocalDataSession(long id) { return id == owner ? generation : 0; }
        long getSessionGeneration() { return generation; }
    }
    static class ApplicationLoader {
        static final ApplicationLoader applicationContext = new ApplicationLoader();
        File getNoBackupFilesDir() { return new File("."); }
    }
    static class ThemeBind { static void updateAll() {} }
    static class LaunchActivity {
        static LaunchActivity instance;
        void notifyThemeColorsChanged() {}
    }
    static class AssetManager {
        InputStream open(String name) { return new ByteArrayInputStream(name.getBytes(StandardCharsets.UTF_8)); }
    }
    static class AtomicFile {
        final File path, tmp;
        AtomicFile(File f) { path = f; tmp = new File(f + ".new"); }
        FileInputStream openRead() throws IOException { return new FileInputStream(path); }
        FileOutputStream startWrite() throws IOException {
            path.getParentFile().mkdirs();
            return new FileOutputStream(tmp);
        }
        void finishWrite(FileOutputStream out) throws IOException {
            out.close();
            Files.move(tmp.toPath(), path.toPath(), StandardCopyOption.REPLACE_EXISTING);
        }
        void failWrite(FileOutputStream out) throws IOException { out.close(); tmp.delete(); }
        void delete() { path.delete(); }
    }
    static class Bitmap {
        final int value;
        boolean recycled;
        Bitmap(int value) { this.value = value; }
        void recycle() { check(!recycled); recycled = true; }
        enum CompressFormat {JPEG}
        boolean compress(CompressFormat format, int quality, OutputStream out) throws IOException {
            check(!recycled);
            out.write(value);
            return value > 0;
        }
    }
    static class Theme {
        static final int key_windowBackgroundGray = 123;
        static class ThemeInfo {
            final String pathToFile, name;
            final boolean dark;
            Object info;
            ThemeInfo(String key, String path, boolean dark) { name=key; pathToFile=path; this.dark=dark; }
            String getKey() { return name; }
            boolean isDark() { return dark; }
        }
        record WegramPageBackground(String asset, int color) {}
        static final ThemeInfo sky = new ThemeInfo("wegram_starry_reverie", null, true);
        static final ThemeInfo light = new ThemeInfo("wegram_silver_dunes", null, false);
        static final ThemeInfo imported = new ThemeInfo("../test.attheme", "my/stable.attheme", true);
        static final ThemeInfo day = new ThemeInfo("Day", null, false);
        static final WegramPageBackground stars = new WegramPageBackground("stars.jpg", 1);
        static final WegramPageBackground dunes = new WegramPageBackground("sand.jpg", 2);
        static ThemeInfo active = imported;
        static int getColor(int key) { return 42; }
        static ThemeInfo getActiveTheme() { return active; }
        static ThemeInfo getTheme(String key) { return key.equals(sky.name) ? sky : key.equals(light.name) ? light : null; }
        static WegramPageBackground getBuiltInPageBackground(ThemeInfo t) { return t == sky ? stars : t == light ? dunes : null; }
    }
    // Exercise the actual preview and soften loops. Track the blur radius per row in place of real pixels.
    static class PhotoCheck {
        /* PHOTO_LIMITS */
        static class Bitmap {
            static class Config { static final int ARGB_8888=1; }
            static int live;
            final int width, height;
            final float[] radii;
            boolean recycled, opaque;
            Bitmap(int width,int height) {
                this.width=width; this.height=height;
                radii=new float[height]; live++;
            }
            static Bitmap createBitmap(int w, int h, int config) { return new Bitmap(w, h); }
            Bitmap copy(int config,boolean mutable) {
                check(!recycled && mutable);
                Bitmap copy=new Bitmap(width,height);
                System.arraycopy(radii,0,copy.radii,0,height);
                return copy;
            }
            void setHasAlpha(boolean alpha) { check(!alpha); opaque=true; }
            int getWidth() { return width; }
            int getHeight() { return height; }
            void recycle() { check(!recycled); recycled=true; live--; }
        }
        static class Utilities {
            static int passes;
            static void stackBlurBitmap(Bitmap bitmap,int radius) {
                check(!bitmap.recycled && radius==++passes);
                for (float old : bitmap.radii) check(old==0); // No cumulative blur.
                Arrays.fill(bitmap.radii,radius);
            }
        }
        static class Matrix {
            float sx,sy;
            void setScale(float x,float y) { sx=x; sy=y; }
        }
        static class Shader { enum TileMode { CLAMP } }
        static class BitmapShader extends Shader {
            final Bitmap source;
            Matrix matrix;
            BitmapShader(Bitmap b,TileMode x,TileMode y) { source=b; }
            void setLocalMatrix(Matrix scale) { matrix=scale; }
        }
        record Rect(int left, int top, int right, int bottom) {}
        record RectF(float left, float top, float right, float bottom) {}
        static class Paint {
            static final int FILTER_BITMAP_FLAG=2;
            BitmapShader shader;
            int alpha=255;
            Paint(int flags) {}
            void setShader(BitmapShader value) { shader=value; }
            void setAlpha(int value) { check(value>=0 && value<=255); alpha=value; }
        }
        static class Canvas {
            static int fill,extensions;
            static boolean drawn;
            final Bitmap target;
            Canvas(Bitmap output) { target=output; fill=0; drawn=false; }
            void drawColor(int color) { check(!drawn); fill=color; }
            void translate(float x,float y) {}
            void rotate(float angle) {}
            void scale(float x,float y) {}
            void drawBitmap(Bitmap source,Object src,RectF rect,Paint paint) {
                check((fill>>>24)==255); drawn=true;
            }
            void drawBitmap(Bitmap source,Rect src,Rect dest,Paint paint) {
                check(!source.recycled && !target.recycled && dest.left==0 && dest.right==target.width);
                if (src!=null) {
                    check(src.equals(new Rect(0,source.height-1,source.width,source.height)));
                    check(dest.top==source.height && dest.bottom==target.height);
                    extensions++;
                }
                for (int y=dest.top;y<dest.bottom;y++) {
                    int row=src==null ? y*source.height/dest.bottom : src.top;
                    target.radii[y]=source.radii[row];
                }
            }
            void drawRect(int x,int top,int right,int bottom,Paint paint) {
                Bitmap sample=paint.shader.source;
                Matrix m=paint.shader.matrix;
                check(!target.recycled && !sample.recycled && x==0 && right==target.width);
                check(Math.round(sample.width*m.sx)==right && Math.round(sample.height*m.sy)==target.height);
                for (int y=top;y<bottom;y++) {
                    float old=target.radii[y], next=sample.radii[0];
                    if (paint.alpha<255) check(next==old+1);
                    target.radii[y]=old+(next-old)*paint.alpha/255f;
                }
            }
        }
        static class BitmapFactory {
            static class Options {
                int inPreferredConfig, inSampleSize, outWidth, outHeight;
                boolean inJustDecodeBounds, inScaled;
            }
            static int w,h,reads;
            static boolean wrongSize;
            static Bitmap decodeFileDescriptor(FileDescriptor fd, Object padding, Options options) {
                reads++;
                if (options.inJustDecodeBounds) {
                    options.outWidth=w;
                    options.outHeight=h;
                    return null;
                }
                int step=options.inSampleSize;
                check(step>0 && Integer.bitCount(step)==1 && !options.inScaled);
                if (wrongSize) return new Bitmap(32768,32768);
                return new Bitmap((w+step-1)/step,(h+step-1)/step);
            }
        }
        /* PHOTO_DECODE */
        /* PHOTO_SOFTEN */
        static void checkSoftening(int width,int height,float aspect,boolean thumbnail) {
            int before=Bitmap.live;
            Bitmap original=new Bitmap(width,height);
            Utilities.passes=Canvas.extensions=0;
            Bitmap result=thumbnail ? preview(original,aspect) : soften(original,aspect);
            int w=thumbnail ? Math.min(480,width) : width;
            int h=Math.max(1,Math.round(height*(float)w/width));
            float start=w*aspect*.10f, end=w*aspect*.30f;
            int expectedRows=Math.max(h,(int)Math.ceil(end)+1);
            check(result.width==w && result.height==expectedRows && result.opaque && !result.recycled);
            check(Canvas.extensions==(expectedRows>h ? 1 : 0));
            if (thumbnail) {
                check(result!=original && !original.recycled);
                for (float radius : original.radii) check(radius==0);
                original.recycle();
            } else {
                check(original.recycled==(h<expectedRows) && (result==original)==(h==expectedRows));
            }
            int levels=Math.max(1,Math.round(Math.min(270,w)*16f/1080));
            check(blurLevels(Math.min(270,w))==levels && Utilities.passes==levels);
            int from=blurRow(start,end,0,levels);
            check(from==Math.round(start));
            for (int y=0;y<from;y++) check(result.radii[y]==0);
            for (int level=1;level<=levels;level++) {
                int to=blurRow(start,end,level,levels);
                check(to==Math.round(start+(end-start)*level/levels) && to>=from);
                for (int y=from;y<to;y++) {
                    double t=(y+.5-from)/(to-from);
                    int weight=blurWeight(y,from,to);
                    check(Math.abs(weight-255*t*t*(3-2*t))<=.501);
                    check(Math.abs(result.radii[y]-(level-1+weight/255f))<.00001f);
                    if (y>0) check(result.radii[y]>=result.radii[y-1]);
                }
                from=to;
            }
            check(from==Math.round(end));
            for (int y=from;y<result.height;y++) check(result.radii[y]==levels);
            result.recycle();
            check(Bitmap.live==before);
        }
        static void run() throws Exception {
            for (int color : new int[]{0x7ff6f9f8,0xff11213b}) {
                Bitmap result=render(new Bitmap(640,480),90,true,color);
                check(Canvas.drawn && Canvas.fill==(color|0xff000000) && result.width==480 && result.height==640);
            }
            try (RandomAccessFile f=new RandomAccessFile("test-source", "rw")) {
                int[] sides={1,9,64,575,1080,1440,1920,2160,8192,32768};
                for (boolean swap : new boolean[]{false,true}) {
                    for (int w : sides) for (int h : sides) {
                        BitmapFactory.w=w; BitmapFactory.h=h; BitmapFactory.reads=0;
                        Bitmap b=decode(f);
                        check(BitmapFactory.reads==2 && (long)b.width*b.height<=MAX_DECODED_PIXELS);
                        int ow=swap ? b.height : b.width, oh=swap ? b.width : b.height;
                        float scale=outputScale(ow,oh);
                        int rw=Math.max(1,Math.round(ow*scale)), rh=Math.max(1,Math.round(oh*scale));
                        check(scale>0 && scale<=1 && rw<=WIDTH && rh<=HEIGHT);
                        check(Math.abs((long)rw*oh - (long)rh*ow)<=ow+oh);
                        if (ow<=WIDTH && oh<=HEIGHT) check(rw==ow && rh==oh);
                    }
                }
                for (int w : new int[]{0, MAX_SIDE+1, 1080}) {
                    BitmapFactory.w=w; BitmapFactory.h=1920; BitmapFactory.reads=0;
                    BitmapFactory.wrongSize=w==1080;
                    try { decode(f); throw new AssertionError("invalid image not rejected"); }
                    catch (IOException expected) { check(BitmapFactory.reads==(w==1080 ? 2 : 1)); }
                }
                check(Math.round(BLUR_START*1280)==128 && Math.round(BLUR_END*1280)==384);
                check(blurLevels(270)==4 && blurLevels(1080)==16);
                for (int height : new int[]{581,720,1280,1920,2400,3200}) {
                    checkSoftening(1080,1920,height/1080f,false);
                    checkSoftening(1080,1920,height/1080f,true);
                }
                for (int width : new int[]{1,67,135,202,270,1080}) {
                    checkSoftening(width,1,2.2f,false);
                    checkSoftening(width,1,2.2f,true);
                }
                System.out.println("PASS 200 photo sizes/orientations and 24 production blur/preview runs, adjacent radii, row extension and recycling");
            }
        }
    }
    /* SESSION */
    /* STORE */
    static class PreviewCheck {
        static class Context {}
        static class Canvas {}
        static class View {
            View(Context context) {}
            void onDraw(Canvas c) {}
            void onDetachedFromWindow() {}
            int getHeight() { return 400; }
            int getWidth() { return 200; }
        }
        static class WegramDialogsHeader {
            static void drawArtwork(Canvas c, Bitmap b, int width, int top, int height, float alpha, boolean photo) {
                check(!b.recycled && photo && alpha==1f);
            }
        }
        Bitmap submitted;
        void save(Theme.ThemeInfo preset,Bitmap image) { check(submitted==null); submitted=image; }
        /* PREVIEW_IMAGE */
        void run() {
            for (boolean apply : new boolean[]{false,true}) {
                Bitmap image=new Bitmap(40), thumb=new Bitmap(11);
                PreviewImage view=new PreviewImage(new Context(),image,thumb);
                view.onDraw(new Canvas());
                if (apply) { view.apply(); view.apply(); }
                view.onDraw(new Canvas());
                view.onDetachedFromWindow();
                view.release();
                view.onDraw(new Canvas());
                check(thumb.recycled && image.recycled!=apply && submitted==(apply ? image : null));
                if (apply) BackgroundTest.save(null,image,true);
            }
            System.out.println("PASS preview cancel/apply ownership, double dismissal and save recycling");
        }
    }
    static void check(boolean condition) { if (!condition) throw new AssertionError(); }
    static LocalAccountSession identity() { return LocalAccountSession.capture(UserConfig.selectedAccount); }
    static void drain() {
        while (!Utilities.themeQueue.isEmpty()) Utilities.themeQueue.remove().run();
        while (!ui.isEmpty()) ui.remove().run();
    }
    static Theme.WegramPageBackground choice() {
        return WegramListBackgrounds.resolve(Theme.active, Theme.getBuiltInPageBackground(Theme.active));
    }
    static void save(Theme.ThemeInfo preset, Bitmap bitmap, boolean expected) {
        List<Boolean> result = new ArrayList<>();
        WegramListBackgrounds.save(identity(), Theme.active, preset, bitmap, result::add);
        drain();
        check(result.equals(List.of(expected)));
        if (bitmap != null) check(bitmap.recycled);
    }
    static int pixel(String asset) throws Exception {
        try (InputStream source = WegramListBackgrounds.open(new AssetManager(),asset)) {
            return source.read();
        }
    }
    static void cold() {
        check(ui.isEmpty() && Utilities.themeQueue.isEmpty());
        WegramListBackgrounds.activeEntry = null;
        WegramListBackgrounds.metadata.clear();
    }
    static Path stored(long owner, String key) throws Exception {
        byte[] hash=MessageDigest.getInstance("SHA-256").digest(key.getBytes(StandardCharsets.UTF_8));
        return Path.of("wegram-list-"+owner,Utilities.bytesToHex(hash)+".bg");
    }
    static void seed(long owner, String key, String selection, int photo) throws Exception {
        Path file=stored(owner,key);
        Files.createDirectories(file.getParent());
        try (DataOutputStream out=new DataOutputStream(Files.newOutputStream(file))) {
            out.writeUTF(selection);
            if (photo>0) out.write(photo);
        }
    }
    public static void main(String[] args) throws Exception {
        PhotoCheck.run();
        UserConfig.slots[29] = new UserConfig(111);
        UserConfig.slots[0] = new UserConfig(222);
        check(choice()==null);
        for (int i=0; i<30; i++) check(choice()==null);
        check(Utilities.themeQueue.isEmpty() && !WegramListBackgrounds.hasOverride(Theme.active));
        save(Theme.light, null, false);
        check(choice()==null);
        save(Theme.sky, null, true);
        check(choice()==Theme.stars && WegramListBackgrounds.hasOverride(Theme.active));
        cold();
        check(choice()==Theme.stars && Utilities.themeQueue.isEmpty());
        Theme.active = Theme.light;
        save(Theme.sky, null, false);
        check(choice()==Theme.dunes);
        save(null,new Bitmap(36),true);
        cold();
        check(pixel(choice().asset())==36 && Utilities.themeQueue.isEmpty());
        save(Theme.light,null,false);
        check(WegramListBackgrounds.hasOverride(Theme.active) && pixel(choice().asset())==36);
        // Submit before a theme change, run both the worker and UI callback after switching.
        Bitmap pending = new Bitmap(91);
        List<Boolean> written = new ArrayList<>();
        WegramListBackgrounds.save(identity(),Theme.light,null,pending,written::add);
        Theme.active=Theme.sky;
        check(choice()==Theme.stars);
        drain();
        check(written.equals(List.of(true)) && pending.recycled && choice()==Theme.stars);
        save(null,new Bitmap(73),true);
        Theme.active=Theme.light;
        check(pixel(choice().asset())==91);
        cold();
        check(pixel(choice().asset())==91);
        Theme.active=Theme.sky;
        check(pixel(choice().asset())==73);
        // Round-trip through an unmodified Telegram theme and another owner on the same preset.
        Theme.active=Theme.day;
        check(choice()==null && !WegramListBackgrounds.hasOverride(Theme.day));
        cold();
        check(choice()==null);
        Theme.active=Theme.sky;
        check(pixel(choice().asset())==73);
        UserConfig.selectedAccount=0;
        check(choice()==Theme.stars);
        save(null,new Bitmap(64),true);
        cold();
        check(pixel(choice().asset())==64);
        UserConfig.selectedAccount=29;
        check(pixel(choice().asset())==73);
        save(null,null,true);
        cold();
        check(choice()==Theme.stars);
        UserConfig.selectedAccount=0;
        check(pixel(choice().asset())==64);
        save(null,null,true);
        UserConfig.selectedAccount=29;
        System.out.println("PASS Day round trip, persisted photos on the same preset and owner-only reset");
        check(choice()==Theme.stars && !WegramListBackgrounds.hasOverride(Theme.active));
        Theme.active=Theme.light;
        check(pixel(choice().asset())==91);
        new PreviewCheck().run();
        save(null,null,true);
        check(choice()==Theme.dunes && !WegramListBackgrounds.hasOverride(Theme.active));
        check(!Files.exists(stored(111,"builtin:"+Theme.light.name)));
        seed(111,"builtin:"+Theme.light.name,Theme.sky.name,0);
        cold();
        check(choice()==Theme.dunes && !WegramListBackgrounds.hasOverride(Theme.active));
        seed(111,"builtin:"+Theme.sky.name,Theme.light.name,0);
        Theme.active=Theme.sky;
        check(choice()==Theme.stars && !WegramListBackgrounds.hasOverride(Theme.active));
        save(Theme.light,new Bitmap(22),false);
        System.out.println("PASS captured theme write, theme round trip, cold restart, explicit reset isolation and incompatible presets");
        Theme.active = Theme.day;
        check(choice()==null); drain();
        save(null,new Bitmap(25),true);
        String first=choice().asset();
        check(WegramListBackgrounds.isPhoto(first) && pixel(first)==25);
        save(null,new Bitmap(0),false);
        check(pixel(first)==25);
        save(null,new Bitmap(50),true);
        String second=choice().asset();
        check(!first.equals(second) && pixel(second)==50);
        try { pixel(first); throw new AssertionError(); } catch (IOException expected) {}
        Theme.active = Theme.imported;
        check(choice()==Theme.stars);
        // A committed write can be waiting for its UI callback when the selected account changes.
        List<Boolean> committed=new ArrayList<>();
        WegramListBackgrounds.save(identity(),Theme.active,Theme.sky,null,committed::add);
        Utilities.themeQueue.remove().run();
        UserConfig.selectedAccount=0;
        check(choice()==null); drain();
        check(choice()==null && committed.equals(List.of(true)));
        save(null,new Bitmap(77),true);
        String other=choice().asset();
        UserConfig.selectedAccount=29;
        check(choice()==Theme.stars && Utilities.themeQueue.isEmpty());
        try { pixel(other); throw new AssertionError(); } catch (IOException expected) {}
        List<Boolean> stale=new ArrayList<>();
        Bitmap aborted = new Bitmap(90);
        WegramListBackgrounds.save(identity(),Theme.active,null,aborted,stale::add);
        UserConfig.slots[29].owner=333; UserConfig.slots[29].generation++;
        check(choice()==null); drain();
        check(stale.equals(List.of(false)) && choice()==null && aborted.recycled);
        UserConfig.slots[29].owner=111; UserConfig.slots[29].generation++;
        choice(); drain(); check(choice()==Theme.stars);
        save(null,null,true); check(choice()==null);
        Utilities.themeQueue.reject=true;
        save(null,new Bitmap(42),false);
        Utilities.themeQueue.reject=false;
        String old="file:"+Theme.imported.name;
        String stable="local:stable.attheme";
        seed(111,old,"",91);
        cold();
        check(pixel(choice().asset())==91);
        drain();
        check(Files.exists(stored(111,stable)) && !Files.exists(stored(111,old)));
        Theme.active=new Theme.ThemeInfo("renamed",Theme.imported.pathToFile,true);
        cold();
        check(pixel(choice().asset())==91);
        seed(111,old,Theme.sky.name,0);
        Theme.active=Theme.imported;
        cold();
        check(pixel(choice().asset())==91);
        seed(333,old,Theme.sky.name,0);
        seed(333,"local:other.attheme",Theme.sky.name,0);
        Theme.ThemeInfo remote = new Theme.ThemeInfo("remote73","remote/stable.attheme",true);
        remote.info=new Object();
        Theme.active=remote;
        check(choice()==null);
        save(Theme.sky,null,true);
        Theme.active=Theme.imported;
        check(pixel(choice().asset())==91);
        UserConfig.selectedAccount=0;
        check(pixel(choice().asset())==77);
        WegramListBackgrounds.forgetTheme(Theme.active); drain();
        check(choice()==null && !Files.exists(stored(222,stable)));
        UserConfig.selectedAccount=29;
        check(choice()==null && !Files.exists(stored(111,stable)) && !Files.exists(stored(111,old)));
        check(!Files.exists(stored(333,old)) && Files.exists(stored(333,"local:other.attheme")));
        Theme.active=remote;
        cold();
        check(choice()==Theme.stars);
        check(WegramListBackgrounds.clearDeletedOwner(333));
        for (int i=0; i<270; i++) {
            Theme.active=new Theme.ThemeInfo("theme"+i,null,false);
            check(choice()==null);
        }
        check(WegramListBackgrounds.metadata.size()<=256);
        System.out.println("PASS stable local names, legacy migration, remote isolation, all-owner theme removal, bounded cache");
        Theme.active=Theme.day; choice(); drain(); check(pixel(choice().asset())==50);
        Theme.active=Theme.sky; check(choice()==Theme.stars); drain();
        check(WegramListBackgrounds.clearDeletedOwner(111));
        check(!new File("wegram-list-111").exists());
        UserConfig.selectedAccount=0; Theme.active=Theme.imported; choice(); drain();
        check(choice()==null);
        check(WegramListBackgrounds.clearDeletedOwner(222));
        System.out.println("PASS local list artwork, owner isolation, theme switching, delayed work, replace, reset and cleanup");
    }
}
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--javac", default="javac")
    parser.add_argument("--java", default="java")
    args = parser.parse_args()
    main_dir = Path(__file__).resolve().parents[2] / "TMessagesProj/src/main"
    root = main_dir / "java/org/telegram"
    store = (root / "messenger/WegramListBackgrounds.java").read_text(encoding="utf-8")
    session = (root / "messenger/LocalAccountSession.java").read_text(encoding="utf-8")
    picker = (root / "ui/WegramListBackgroundPicker.java").read_text(encoding="utf-8")
    theme = (root / "ui/ActionBar/Theme.java").read_text(encoding="utf-8")
    assert "WegramListBackgrounds.resolve(theme, fallback)" in theme
    assert "WegramListBackgrounds.forgetTheme(themeInfo)" in theme
    assert "WegramListBackgrounds.clearDeletedOwner(userId)" in (root / "messenger/WegramLocal.java").read_text(encoding="utf-8")
    assert "Intent.ACTION_OPEN_DOCUMENT" in picker and "overrideWallpaper" not in picker
    assert "setImageAlpha" not in picker and "item.isDark() == theme.isDark()" in picker
    assert "WegramListBackgrounds.hasOverride(theme)" in picker and "if (canReset) options[2]" in picker
    assert "item != theme &&" in picker and picker.count("save(null, null)")==1
    activity = (root / "ui/ThemeActivity.java").read_text(encoding="utf-8")
    browser, basic = activity.split("if (currentType == THEME_TYPE_THEMES_BROWSER) {", 1)[1].split(
        "} else if (currentType == THEME_TYPE_BASIC) {", 1)
    assert "listBackgroundRow = rowCount++" in browser and "listBackgroundRow = rowCount++" in basic
    assert "onDetachedFromWindow()" in picker and "if (host.showDialog(dialog) == null) image.release()" in picker
    assert picker.index("pending = null;") < picker.index("save(null, photo)")
    assert "if (pending != null) pending.recycle()" in picker and "if (thumbnail != null) thumbnail.recycle()" in picker
    assert "drawColor" not in store
    assert "CENTER_CROP" not in picker and "WegramDialogsHeader.drawArtwork" in picker
    assert "WegramListPhoto.preview(loaded, aspect)" in picker and "save(null, photo)" in picker
    photo = (root / "messenger/WegramListPhoto.java").read_text(encoding="utf-8")
    assert "Theme.key_windowBackgroundWhite" in picker and "WegramListPhoto.read(uri, backgroundColor)" in picker
    assert "drawColor(backgroundColor | 0xff000000)" in photo and "drawColor(Color.BLACK)" not in photo
    assert "AndroidUtilities.isUnsafeShareUri(uri)" in photo
    assert "PorterDuff.Mode.DST_IN" not in photo and "saveLayer(" not in photo
    header = (root / "ui/WegramDialogsHeader.java").read_text(encoding="utf-8")
    assert "WegramListPhoto.soften(decoded, aspect)" in header
    assert "AndroidUtilities.isSafeShareDescriptor" in photo
    assert "n > MAX_BYTES - total" in photo and "exif.getRotationDegrees()" in photo
    assert "getCurrentAccount()" in picker and "theme == Theme.getActiveTheme()" in picker
    locales = []
    for locale in ("values", "values-zh", "values-zh-rCN", "values-zh-rTW"):
        items = ElementTree.parse(main_dir / "res" / locale / "wegram_list_background.xml")
        locales.append({s.get("name"): s.text for s in items.getroot()})
    assert all(set(t) == set(locales[0]) and all(t.values()) for t in locales)
    assert locales[1] == locales[2]
    source = HARNESS.replace("/* SESSION */", session[session.index("public record"):])
    source = source.replace("/* STORE */", "static " + store[store.index("public final class"):])
    source = source.replace("/* PHOTO_LIMITS */", photo[photo.index("private static final int WIDTH"):photo.index("private WegramListPhoto()")])
    source = source.replace("/* PHOTO_SOFTEN */", photo[photo.index("public static Bitmap preview("):photo.index("public static Bitmap read(")])
    source = source.replace("/* PHOTO_DECODE */", photo[photo.index("private static Bitmap decode("):photo.rindex("}")])
    source = source.replace("/* PREVIEW_IMAGE */", picker[picker.index("private final class PreviewImage"):picker.index("private void preview(")])
    with tempfile.TemporaryDirectory(prefix="wegram-list-") as tmp:
        path = Path(tmp) / "BackgroundTest.java"
        path.write_text(source, encoding="utf-8")
        subprocess.run([args.javac, "-encoding", "UTF-8", str(path)], cwd=tmp, check=True)
        subprocess.run([args.java, "-cp", tmp, "BackgroundTest"], cwd=tmp, check=True)


if __name__ == "__main__":
    main()
