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
    static int dp(int value) { return value; }
    static final ArrayDeque<Runnable> ui = new ArrayDeque<>();
    static class AndroidUtilities {
        static float dpf2(float value) { return value; }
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
    static class WegramBubblePalette {
        /* TEXT_CONTRAST */
    }
    static class ColorUtils {
        static double channel(int v) {
            double c=(v & 255)/255.;
            return c<=.04045 ? c/12.92 : Math.pow((c+.055)/1.055,2.4);
        }
        static double luminance(int c) {
            return .2126*channel(c>>>16)+.7152*channel(c>>>8)+.0722*channel(c);
        }
        static double calculateContrast(int a,int b) {
            double x=luminance(a),y=luminance(b);
            return (Math.max(x,y)+.05)/(Math.min(x,y)+.05);
        }
        static int blendARGB(int a,int b,float t) {
            int result=0;
            for (int shift=0;shift<=24;shift+=8) {
                int x=(a>>>shift)&255, y=(b>>>shift)&255;
                result|=((int)(x*(1-t)+y*t))<<shift;
            }
            return result;
        }
    }
    static class Theme {
        static boolean dark;
        static boolean isCurrentThemeDark(){return dark;}
        static final int key_windowBackgroundGray = 0;
        static final int key_wegram_searchFieldBackground = 1;
        static final int key_windowBackgroundWhite = 2;
        static final int key_windowBackgroundWhiteGrayText=3, key_windowBackgroundWhiteGrayText2=4,
            key_windowBackgroundWhiteBlueText=5, key_windowBackgroundWhiteValueText=6,
            key_windowBackgroundWhiteLinkText=7, key_telegram_color_text=8, key_chats_date=9,
            key_chats_message=10, key_chats_attachMessage=11, key_chats_actionMessage=12,
            key_windowBackgroundWhiteBlueHeader=13, key_windowBackgroundWhiteBlueButton=14,
            key_windowBackgroundWhiteBlueText2=15, key_windowBackgroundWhiteBlueText3=16,
            key_windowBackgroundWhiteBlueText4=17, key_windowBackgroundWhiteHintText=18,
            key_windowBackgroundWhiteGrayText3=19, key_windowBackgroundWhiteGrayText4=20,
            key_windowBackgroundWhiteGrayIcon=21;
        static class ThemeInfo { String assetName, pathToFile; }
        /* EMBEDDED_CHAT_WALLPAPER */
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
        static int pageColor = 0xffeeeeee;
        static int getColor(int key) { return pageColor; }
        static int getColor(int key, ResourcesProvider provider) { return pageColor; }
        static int multAlpha(int color, float alpha) {
            return (color & 0xffffff) | ((int)((color >>> 24) * alpha) << 24);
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
    static class WegramListBackgrounds {
        static boolean isPhoto(String name) { return name != null && name.startsWith("local-list:"); }
        static InputStream open(AssetManager assets, String name) throws IOException { return assets.open(name); }
    }
    static class WegramListPhoto {
        /* BLUR_BOUNDS */
        static int blurs;
        static float aspect=1280f/581;
        static float screenAspect(View v) { return aspect; }
        static Bitmap soften(Bitmap image, float ratio) {
            check(ratio == aspect, "blur uses window aspect");
            blurs++;
            return image;
        }
    }
    static class AssetManager {
        InputStream open(String asset) throws IOException { return new AssetInput(asset); }
    }
    static class Context { AssetManager getAssets() { return new AssetManager(); } }
    static class View {
        final int width;
        Object background;
        Object getBackground() { return background; }
        void setBackground(Object value) { background=value; }
        static final int VISIBLE=0, GONE=8;
        int visibility=VISIBLE;
        float drawnTop=-1;
        int getVisibility() { return visibility; }
        boolean isAttachedToWindow() { return true; }
        float getAlpha() { return 1f; }
        protected void dispatchDraw(Canvas canvas) {}
        protected boolean drawChild(Canvas canvas, View child, long time) {
            child.drawnTop=canvas.clipTop;
            return true;
        }
        int invalidates, frames;
        float y;
        View(int width) { this.width = width; }
        Context getContext() { return new Context(); }
        int getWidth() { return width; }
        int getHeight() { return 100; }
        float getX() { return 0; }
        float getY() { return y; }
        boolean isShown() { return true; }
        void invalidate() { invalidates++; }
        void postInvalidateOnAnimation() { frames++; }
    }
    static class DialogCell extends View {
        int refreshes;
        DialogCell() { super(100); }
        void refreshWallpaperText() { refreshes++; }
    }
    static class UserCell extends View {
        int refreshes;
        UserCell() { super(100); }
        void updateColors() { refreshes++; }
    }
    static class DialogMeUrlCell extends View { DialogMeUrlCell() { super(100); } }
    static class RecyclerView extends View {
        final View[] rows;
        int drawerChanges, roundedDraws;
        interface Drawer { void draw(Canvas c,RectF r,float t,float b,float a); }
        Drawer drawer;
        void setSectionsBackgroundDrawer(Drawer value) { drawer = value; drawerChanges++; }
        RecyclerView(View... rows) { super(100); this.rows = rows; }
        int getChildCount() { return rows.length; }
        View getChildAt(int index) { return rows[index]; }
    }
    static class RecyclerListView {
        static int roundedDraws, fill;
        static void drawBackgroundRect(Canvas c,RectF r,float t,float b,float a,int color) {
            roundedDraws++;
            fill=color;
        }
    }
    record ColorMatrixColorFilter(float[] matrix) {
        int channel(int index,int r,int g,int b) {
            int i=index*5;
            return Math.round(matrix[i]*r+matrix[i+1]*g+matrix[i+2]*b+matrix[i+3]*255+matrix[i+4]);
        }
    }
    static class BitmapDrawable {
        final Bitmap source;
        ColorMatrixColorFilter filter;
        BitmapDrawable(Bitmap image) { source=image; }
        void setColorFilter(ColorMatrixColorFilter value) { filter=value; }
    }
    static void checkDunes() {
        Theme.ThemeInfo info=new Theme.ThemeInfo();
        info.assetName="silver_dunes.attheme";
        Bitmap image=new Bitmap("embedded",1);
        BitmapDrawable wallpaper=Theme.embeddedChatWallpaper(image,info);
        ColorMatrixColorFilter filter=wallpaper.filter;
        check(wallpaper.source==image && filter!=null,"filter only the original drawable");
        // Sun, warm crest and silver sand from the shipped artwork.
        int[] sun={255,252,246,255}, crest={255,246,237,255}, sand={190,202,220,255};
        for (int i=0;i<4;i++) {
            check(filter.channel(i,255,252,246)==sun[i]-(i==3 ? 0 : 13),"soften the sun without color shift");
            check(filter.channel(i,255,246,237)==crest[i]-(i==3 ? 0 : 14),"soften gold ridges");
            check(filter.channel(i,190,202,220)==sand[i],"preserve cool sand");
        }
        info.pathToFile="/imported/silver_dunes.attheme";
        check(Theme.embeddedChatWallpaper(image,info).filter==null,"imported file left alone");
        info.pathToFile=null;
        info.assetName="starry_reverie.attheme";
        check(Theme.embeddedChatWallpaper(image,info).filter==null,"Starry chat keeps its original brightness");
        info.assetName=null;
        check(Theme.embeddedChatWallpaper(image,info).filter==null,"native theme left alone");
        System.out.println("PASS Silver Dunes chat highlights, neutral sand and independent wallpaper paths");
    }
    record Bitmap(String asset, int sample) {
        int getGenerationId() { return System.identityHashCode(this); }
        int getWidth() { return 1080 / sample; }
        int getHeight() { return (asset.equals("wide") ? 720 : asset.equals("tall") ? 2600 : 1920) / sample; }
    }
    static class Rect {
        int left, top, right, bottom;
        void set(int l, int t, int r, int b) { left=l; top=t; right=r; bottom=b; }
    }
    static class BitmapFactory {
        static final List<String> decoded = new ArrayList<>();
        static class Options { int inSampleSize; boolean inScaled, inMutable; }
        static Bitmap decodeStream(InputStream file, Object padding, Options options) {
            String name = ((AssetInput) file).name;
            check(options.inMutable == (WegramListBackgrounds.isPhoto(name) || WegramDialogsHeader.Palette.forAsset(name)!=null),
                   "only worker-processed bitmaps are mutable");
            decoded.add(name);
            return new Bitmap(name, options.inSampleSize);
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
        float scaleY;
        void setScale(float x, float y) { scaleY=y; }
    }
    static class LinearGradient extends Shader {
        final int[] colors;
        final float[] stops;
        final float end;
        float scaledEnd;
        LinearGradient(float x1, float y1, float x2, float y2, int[] colors, float[] stops, TileMode tileMode) {
            end = y2;
            this.colors = colors;
            this.stops = stops;
        }
        void setLocalMatrix(Matrix matrix) { scaledEnd = end * matrix.scaleY; }
    }
    static class RectF {
        float left, top, right, bottom;
        void set(float l, float t, float r, float b) { left=l; top=t; right=r; bottom=b; }
    }
    static class Canvas {
        static Canvas lastWorker;
        int dim;
        Canvas() {}
        Canvas(Bitmap image) { lastWorker=this; }
        int color, bitmapAlpha, fillCount;
        LinearGradient shade;
        float fillTop, fillBottom, imageTop, imageBottom, imageWidth;
        Bitmap image, edge;
        int edgeAlpha, edgeCount;
        float edgeTop, edgeBottom;
        boolean mirrored, edgeMirrored;
        final ArrayDeque<Float> clips=new ArrayDeque<>();
        float clipTop, surfaceTop=-1;
        int getSaveCount() { return 1+clips.size(); }
        int save() { int count=getSaveCount(); clips.push(clipTop); return count; }
        void restoreToCount(int save) {
            check(save>0 && save<=getSaveCount(), "balanced canvas");
            while (getSaveCount()>save) clipTop=clips.pop();
        }
        void clipRect(float l, float t, float r, float b) { clipTop=Math.max(clipTop,t); }
        void clipRect(Rect rect) { clipRect(rect.left,rect.top,rect.right,rect.bottom); }
        void drawColor(int c) { color=dim=c; }
        void drawRoundRect(float l, float t, float r, float b, float rx, float ry, Paint paint) {
            drawRect(l,t,r,b,paint);
        }
        void scale(float x, float y, float cx, float cy) { mirrored = x < 0; }
        void drawRect(float l, float t, float r, float b, Paint paint) {
            surfaceTop=clipTop;
            color = paint.color; fillTop=t; fillBottom=b; fillCount++;
            if (paint.shader instanceof LinearGradient gradient) shade = gradient;
        }
        void drawBitmap(Bitmap bitmap, Rect source, RectF bounds, Paint paint) {
            if (source != null) {
                check(source.left == 0 && source.right == bitmap.getWidth()
                      && source.top == bitmap.getHeight() - 1 && source.bottom == bitmap.getHeight(),
                      "only the last decoded row spans the footer");
                edge = bitmap; edgeAlpha = paint.alpha; edgeCount++; edgeMirrored = mirrored;
                edgeTop = bounds.top; edgeBottom = bounds.bottom;
                check(bounds.left == 0 && (image == null || bounds.right == imageWidth), "edge width");
                return;
            }
            image=bitmap; imageTop=bounds.top; imageBottom=bounds.bottom;
            imageWidth=bounds.right-bounds.left; bitmapAlpha=paint.alpha;
        }
    }

    /* PRODUCTION */
    /* READABILITY */

    static class GlassCaptureSignature extends ArrayList<Float> {
        void add(float n) { super.add(n); }
        void add(boolean flag) { add(flag ? 1f : 0f); }
    }
    static GlassCaptureSignature captureKey(View view, float alpha) {
        GlassCaptureSignature sig = new GlassCaptureSignature();
        WegramDialogsHeader.addCaptureSignature(sig, view, alpha);
        return sig;
    }
    static class Profile {
        boolean myProfile=true;
        float themedBackgroundProgress=1f;
        float contentLight;
        Theme.ResourcesProvider resourcesProvider;
        int getContentColor(int key) { return Theme.getColor(key); }
        class ContentColors {
            final boolean forCards;
            ContentColors(boolean cards) { forCards=cards; }
            /* PROFILE_PROVIDER */
        }
        boolean eligible = true, newDesign, hasColorById;
        Profile topView = this;
        boolean hasThemedBackground() { return eligible; }
        int cards;
        interface Card { void draw(Canvas c, RectF r, float top, float bottom, float alpha); }
        static class RecyclerListView extends View {
            boolean sections, opaque;
            Card drawer;
            RecyclerListView(boolean sections) { super(540); this.sections=sections; }
            boolean hasSections() { return sections; }
            void setSectionsDrawBackground(boolean fill) { opaque=fill; }
            void setSectionsBackgroundDrawer(Card value) { drawer=value; }
        }
        static class MediaPage extends View {
            final RecyclerListView listView;
            int selectedType;
            boolean opaque;
            MediaPage(boolean sections) { super(540); listView=new RecyclerListView(sections); }
            void setDrawPageBackground(boolean draw) { opaque=draw; }
        }
        static class SharedMediaLayout {
            interface PagesBackground {
                boolean usesArtworkCards();
                void drawCard(Canvas c, View v, RectF r, float top, float bottom, float alpha);
            }
            static class DialogCell extends View {
                DialogCell() { super(540); }
                boolean isSavedDialog=true;
                int applied;
                Object parent;
                Object getParent() { return parent; }
                java.util.function.IntUnaryOperator color;
                int fill() { return color.applyAsInt(Theme.key_windowBackgroundWhite); }
            }
            static class Color { static final int TRANSPARENT=0; }
            static class ThemeBind {
                static void backgroundColor(DialogCell cell, int key, java.util.function.IntUnaryOperator color) {
                    cell.color=color;
                    update(cell);
                }
                static void update(View child) {
                    DialogCell cell=(DialogCell)child;
                    cell.applied=cell.fill();
                }
            }
            static class AttachListener { public void onChildAttachedToWindow(View child) {} }
            final AttachListener list=new AttachListener() {
                /* SAVED_ATTACH */
            };
            int getThemedColor(int key) { return Theme.getColor(key); }
            void invalidatePagesBackground() {}
            /* SAVED_ROW_BACKGROUND */
            static final int TAB_POLL=77;
            boolean pagesFullscreen=true;
            PagesBackground pagesBackground;
            final MediaPage[] mediaPages={new MediaPage(false),new MediaPage(true),null};
            /* MEDIA_BACKGROUND */
        }
        final SharedMediaLayout sharedMediaLayout=new SharedMediaLayout();
        final SharedMediaLayout.PagesBackground profilePagesBackground=new SharedMediaLayout.PagesBackground() {
            public boolean usesArtworkCards() { return Profile.this.usesArtworkCards(); }
            public void drawCard(Canvas c, View v, RectF r, float t, float b, float a) { cards++; }
        };
        /* PROFILE_BACKGROUND */
        void exercise() {
            MediaPage posts=sharedMediaLayout.mediaPages[0], groups=sharedMediaLayout.mediaPages[1];
            SharedMediaLayout.DialogCell row=new SharedMediaLayout.DialogCell();
            sharedMediaLayout.bindSavedDialogBackground(row);
            check(row.applied==Theme.pageColor, "unattached saved rows use their native fill");
            sharedMediaLayout.updatePageBackground(posts);
            sharedMediaLayout.updatePageBackground(groups);
            check(posts.opaque && groups.listView.opaque,"native media and sections start opaque");
            for (String asset : new String[]{"wegram_root_bg_starry_reverie.jpg","local-list:sample"}) {
                Theme.current=new Theme.WegramPageBackground(asset, 0xff0b1730);
                updateProfilePagesBackground();
                check(!posts.opaque && !groups.listView.opaque,"the profile artwork continues under both media pages");
                row.parent=groups.listView;
                check(row.applied==Theme.pageColor,"parent assignment alone does not reapply the binding");
                sharedMediaLayout.list.onChildAttachedToWindow(row);
                check(row.applied==0,"attachment clears the row fill even without a change of artwork");
                row.parent=posts.listView;
                sharedMediaLayout.list.onChildAttachedToWindow(row);
                check(row.applied==Theme.pageColor,"rows moved out of sections regain their own fill");
                row.parent=groups.listView;
                themedBackgroundProgress=0f;
                check(row.fill()==Theme.pageColor,"no transparent row when artwork is hidden");
                themedBackgroundProgress=1f;
                Card card=groups.listView.drawer;
                int changes=posts.invalidates;
                updateProfilePagesBackground();
                check(changes==posts.invalidates && card==groups.listView.drawer,"resume keeps the same decoration");
                card.draw(null,null,1,1,1);
                Theme.current=null;
                updateProfilePagesBackground();
                check(posts.opaque && groups.listView.opaque && groups.listView.drawer==null,"reset restores media and native cards");
                check(row.fill()==Theme.pageColor,"native sections regain their row fill on reset");
                card.draw(null,null,1,1,1); // a finishing animation can still hold the former drawer
            }
            check(cards==4,"card drawing survives wallpaper changes");
            Theme.current=new Theme.WegramPageBackground("wegram_root_bg_starry_reverie.jpg",0xff0b1730);
            Theme.dark=true;
            int button=0x59365c88, nativeCard=0xff11213b;
            int night=profilePanelColor(button);
            check(night==profileCardColor(nativeCard) && night==0x800d1c3a, "shared lifted night fill without white");
            check(WegramDialogsHeader.liftNightColor(0xff000000)==0xff000000
                    && WegramDialogsHeader.liftNightColor(0xff003062)==0xff00356c
                    && WegramDialogsHeader.liftNightColor(0xfffe0000)==0xffff0000,
                  "no white in a missing color channel and no overflow");
            themedBackgroundProgress=.5f;
            check((profileCardColor(nativeCard)>>>24)==191,
                  "native card and artwork crossfade");
            themedBackgroundProgress=0;
            check(profilePanelColor(button)==button && profileCardColor(nativeCard)==nativeCard,
                  "no tint over the expanded avatar or search");
            themedBackgroundProgress=1;
            myProfile=false;
            check(profilePanelColor(button)==button,"other profiles keep their own actions");
            check(profileCardColor(nativeCard)==night,"other profiles share the same artwork card");
            ContentColors grid=new ContentColors(true), other=new ContentColors(false);
            int original=Theme.pageColor;
            Theme.pageColor=0xff404655;
            int gray=Theme.key_windowBackgroundWhiteGrayText3;
            check(grid.getCardColor()==night && other.getCardColor()==Theme.pageColor,
                  "only artwork gift tiles use the translucent panel");
            check(ColorUtils.calculateContrast(grid.getColor(gray),Theme.pageColor)>=4.5
                  && other.getColor(gray)==Theme.pageColor, "only profile content gets the text correction");
            myProfile=true;
            eligible=false;
            updateProfilePagesBackground();
            check(posts.opaque,"non-themed profiles keep the native background");
            eligible=true;
            hasColorById=true;
            updateProfilePagesBackground();
            check(posts.opaque,"native peer colors retain priority");
            check(grid.getCardColor()==Theme.pageColor && grid.getColor(gray)==Theme.pageColor,
                  "no artwork color adjustment over a Telegram peer background");
            contentLight=1f;
            check(grid.getCardColor()==0x12ffffff, "light content keeps the peer gift tint");
            contentLight=0f;
            Theme.pageColor=original;
            for (int gift : new int[]{0x73463328,0x73612359}) {
                check(profilePanelColor(gift)==gift && profileCardColor(nativeCard)==nativeCard,
                      "switching gifts never reuses the themed action or card fill");
            }
            hasColorById=false;
            updateProfilePagesBackground();
            check(!posts.opaque,"removing peer colors restores the wallpaper");
            check(profilePanelColor(button)==night,"remove gift returns to the shared night panel");
            Theme.dark=false;
            Theme.current=new Theme.WegramPageBackground("wegram_root_bg_misty_isle_whale.jpg",0xfff6f9f8);
            int day=profilePanelColor(button);
            check(day==0x80fafcfb,"day and night both use a half-transparent fill");
            int previous=Theme.pageColor;
            Theme.pageColor=0xfff6f9f8;
            Theme.current=new Theme.WegramPageBackground("local-list:dark-photo",0xff000000);
            check(profilePanelColor(button)==day, "personal photos use the theme base for button brightness");
            Theme.pageColor=previous;
            Theme.current=new Theme.WegramPageBackground("wegram_root_bg_pistachio_cherry.jpg",0xffecf3ee);
            check(grid.getColor(Theme.key_windowBackgroundWhiteGrayText)==ThemedPageReadability.PISTACHIO_CHERRY_SECONDARY_TEXT,
                  "empty posts and secondary text share the Pistachio foreground");
            Theme.current=null;
            check(profileCardColor(nativeCard)==nativeCard,"no artwork restores native cards");
            newDesign=true;
            updateProfilePagesBackground();
            check(!posts.opaque,"native full-screen profile backdrop remains supported");
            System.out.println("PASS profile wallpaper across posts, sections, switching, reset and native peer colors");
        }
    }
    static class News {
        boolean inPreviewMode, withNativeFeeds;
        float searchFieldOpen;
        Theme.ResourcesProvider provider;
        Theme.ResourcesProvider getResourceProvider() { return provider; }
        int headerHeight=32;
        int getHeaderHeight() { return headerHeight; }
        int getThemedColor(int key) { return Theme.getColor(key); }
        static final int SEARCH=1;
        static class UniversalRecyclerView extends View { UniversalRecyclerView() { super(540); } }
        static class TextCell extends View { TextCell(){ super(540); } }
        static class FeedItemCell extends View {
            FeedItemCell(){ super(540); }
            boolean isScrimHidden() { return false; }
        }
        static class FeedAdCell extends FeedItemCell {}
        static class FeedCategoriesCell extends View { FeedCategoriesCell(){ super(540); } }
        static class FeedPromptCell extends View { FeedPromptCell(){ super(540); } }
        class FeedList extends UniversalRecyclerView {
            int page;
            boolean capturing;
            Paint artworkCardPaint=new Paint();
            /* NEWS_FEED_DRAW */
        }
        void checkButtons() {
            FeedList list=new FeedList();
            TextCell button=new TextCell();
            for (boolean capture : new boolean[]{false,true}) {
                list.capturing=capture;
                Canvas canvas=new Canvas();
                list.drawChild(canvas,button,0);
                check(canvas.fillCount==1 && canvas.color>>>24==128, "following and retry buttons share the post fill");
                list.drawChild(canvas,new View(540),0);
                list.page=SEARCH;
                list.drawChild(canvas,button,0);
                list.page=0;
                searchFieldOpen=1f;
                list.drawChild(canvas,button,0);
                searchFieldOpen=0f;
                inPreviewMode=true;
                list.drawChild(canvas,button,0);
                inPreviewMode=false;
                check(canvas.fillCount==1, "search, preview and spacer rows keep their own backgrounds");
            }
        }
        static class FeedState { UniversalRecyclerView list=new UniversalRecyclerView(); }
        final FeedState[] feeds={new FeedState(),new FeedState()};
        final View pager=new View(540);
        final View root=new View(540) {
            /* NEWS_DRAW_CHILD */
        };
        static class Blur3Utils {
            static void captureRelativeParent(View child, Canvas canvas, Rect position, View item, View root, int alpha) {
                child.drawnTop=canvas.clipTop;
            }
        }
        /* NEWS_ELIGIBILITY */
        void capture(Canvas canvas, Rect position) {
            /* NEWS_CAPTURE */
        }
        void checkClip(float expected) {
            Canvas canvas=new Canvas();
            View search=feeds[SEARCH].list;
            check(root.drawChild(canvas,pager,0) && pager.drawnTop==expected, "pager uses the animated header edge");
            check(root.drawChild(canvas,search,0) && search.drawnTop==0, "search and header siblings are not clipped");
            check(canvas.clips.isEmpty(), "pager restores the canvas");
            Rect area=new Rect();
            area.set(0,0,root.getWidth(),root.getHeight());
            search.drawnTop=feeds[0].list.drawnTop=-1;
            capture(canvas,area);
            check(feeds[0].list.drawnTop==expected && search.drawnTop==0, "glass clips only non-search feeds");
            check(canvas.clipTop==0 && canvas.clips.isEmpty(), "glass restores the canvas");
            if (expected>0) check(canvas.surfaceTop==0, "artwork covers the entire header behind the pager");
        }
    }
    static class Hint {
        boolean eligible=true;
        boolean isThemedHeaderPage() { return eligible; }
        Hint parentFragment=this;
        void applySectionShadow(View view) { view.setBackground("greydivider"); }
        /* HINT_STYLE */
        void exercise() {
            View row=new View(540);
            int gray=Theme.key_windowBackgroundWhiteGrayText4;
            int previous=Theme.pageColor;
            Theme.pageColor=0xff657362;
            Theme.current=null;
            updateNewChatHintBackground(row);
            check(row.background!=null && getNewChatHintColor(gray)==Theme.pageColor,"native hint and color");
            Theme.current=new Theme.WegramPageBackground("wegram_root_bg_misty_isle_whale.jpg",0xfff6f9f8);
            updateNewChatHintBackground(row);
            check(row.background==null && ColorUtils.calculateContrast(getNewChatHintColor(gray),0xffc8a897)>=4.5,
                  "wallpaper hint uses the corrected text and arrow color without a divider");
            eligible=false;
            updateNewChatHintBackground(row);
            check(row.background!=null && getNewChatHintColor(gray)==Theme.pageColor,"non-main list retains native styling");
            eligible=true;
            Theme.current=new Theme.WegramPageBackground("local-list:photo",0xffeeeeee);
            updateNewChatHintBackground(row);
            check(row.background==null && getNewChatHintColor(gray)==Theme.pageColor,"photo keeps the theme text color");
            Theme.current=null;
            updateNewChatHintBackground(row);
            check(row.background!=null,"reset or switch to an official theme restores the divider");
            Theme.pageColor=previous;
            System.out.println("PASS chat hint on native, preset, photo and recycled rows");
        }
    }
    static class PageRows extends View {
        PageRows() { super(540); }
        boolean wallpaperTextTinted;
        float themedBackgroundAlpha;
        boolean isThemedHeaderPage() { return true; }
        static class ViewPage extends View { ViewPage() { super(540); } RecyclerView listView; }
        ViewPage[] viewPages;
        RecyclerView listView;
        boolean wallpaperContactCards, themedContacts;
        static class SimpleTextView extends View {
            SimpleTextView() { super(100); }
            boolean shadow;
            SimpleTextView getTextPaint() { return this; }
            void setShadowLayer(float radius,float dx,float dy,int color) { shadow=radius>0 && color!=0; }
            void clearShadowLayer() { shadow=false; }
        }
        static class Bar {
            final SimpleTextView title=new SimpleTextView();
            SimpleTextView getTitleTextView() { return title; }
        }
        final Bar simpleActionBar=new Bar();
        static class ContactsAdapter {
            int refreshes;
            void refreshContactCardColors(RecyclerView list) { refreshes++; }
        }
        final ContactsAdapter listViewAdapter=new ContactsAdapter();
        boolean hasThemedHeader() { return themedContacts; }
        int getThemedColor(int key) { return Theme.getColor(key); }
        /* CONTACT_CARDS */
        /* CONTACT_REFRESH */
        /* DIALOG_REFRESH */
        /* HEADER_PREPARE */
        /* UPDATE_ARTWORK_ALPHA */
    }

    static class ContactsSearch extends View {
        ContactsSearch() { super(540); }
        static class FactorAnimator {}
        static class BoolAnimator {
            boolean target, animated;
            float value;
            void setValue(boolean next, boolean animate) {
                target=next;
                animated=animate;
                if (!animate) value=next?1f:0f;
            }
            float getFloatValue() { return value; }
        }
        static class MathUtils {
            static float clamp(float f,float min,float max) { return Math.max(min,Math.min(max,f)); }
        }
        static class GlassFadeBlurredDrawable {
            int alpha;
            int getAlpha() { return alpha; }
            void setAlpha(int value) { alpha=value; }
        }
        static class Bar {
            float search, action;
            final GlassFadeBlurredDrawable fade=new GlassFadeBlurredDrawable();
            Object getBackground() { return fade; }
            float getSearchFactor() { return search; }
            float getActionModeFactor() { return action; }
        }
        static class Blur3Utils {
            static void captureRelativeParent(View child, Canvas c, Rect area, View item, View root) {
                child.drawnTop=c.clipTop;
            }
        }
        final Bar simpleActionBar=new Bar();
        final View contentView=this;
        final RecyclerView listView=new RecyclerView();
        final BoolAnimator animatorSearchPageVisible=new BoolAnimator();
        static final int ANIMATOR_ID_SEARCH_PAGE_VISIBLE=1, ANIMATOR_ID_SECTION_LETTERS=0;
        final ContactsSearch listViewAdapter=this;
        boolean searching, searchWas, wallpaperContactCards=true;
        float themedBackgroundAlpha, themedToolbarListClip;
        int foregroundUpdates;
        Object contactFolderTabs=new Object();
        String searchQuery;
        void notifyDataSetChanged() {}
        void setSectionLettersProgress(float f) {}
        void searchContactResults(String text) {}
        void applyContactsAdapter() {}
        void checkUi_floatingButtonVisible() {}
        void updateContactFolderTabsVisibility() {}
        void refreshWallpaperContactColors() { foregroundUpdates++; }
        float toolbarClipBottom() { return 48f; }
        int getThemedColor(int key) { return Theme.getColor(key); }
        boolean hasThemedHeader() { return wallpaperContactCards; }
        /* CONTACT_SEARCH */
        void capture(Canvas canvas,Rect position) {
            /* CONTACT_CAPTURE */
        }
        void signature(GlassCaptureSignature out) {
            /* CONTACT_SIGNATURE */
        }
        void toggle(boolean open) {
            int root=invalidates, list=listView.invalidates, tint=foregroundUpdates;
            if (open) onSearchExpand(); else onSearchCollapse();
            check(searching==open && animatorSearchPageVisible.target==open
                    && animatorSearchPageVisible.animated==wallpaperContactCards, "contact search starts on toggle");
            check(invalidates>root && listView.invalidates>list && foregroundUpdates==tint+1,
                  "toggle refreshes both layers and visible contact colors");
        }
        void frameAt(float page, float bar, float action, float expected) {
            int root=invalidates, list=listView.invalidates;
            animatorSearchPageVisible.value=page;
            simpleActionBar.search=bar;
            simpleActionBar.action=action;
            onFactorChanged(ANIMATOR_ID_SEARCH_PAGE_VISIBLE,page,0,null);
            check(invalidates>root && listView.invalidates>list,"page animation redraws list and wallpaper");
            float old=themedBackgroundAlpha;
            list=listView.invalidates;
            Canvas screen=new Canvas();
            dispatchDraw(screen);
            check(themedBackgroundAlpha==expected && (old==expected || listView.invalidates>list),
                  "contact cards follow wallpaper changes including the last toolbar frames");
            if (action==0f) check(expected==themedBackgroundAlpha(),"same progress as Settings");
            check(simpleActionBar.fade.alpha==Math.round(255*(1f-expected))
                    && themedToolbarListClip==48f*expected,"contact fade and list clip follow search");
            GlassCaptureSignature hash=new GlassCaptureSignature();
            signature(hash);
            check(expected==0f ? hash.isEmpty() : hash.get(0)==expected
                    && hash.get(hash.size()-2)==(float)contactCardColor()
                    && hash.get(hash.size()-1)==themedToolbarListClip, "contact glass includes the current card and clip");
            Canvas glass=new Canvas();
            Rect area=new Rect();
            area.set(0,0,getWidth(),getHeight());
            capture(glass,area);
            check(listView.drawnTop==themedToolbarListClip && glass.clips.isEmpty()
                    && glass.color==screen.color && glass.bitmapAlpha==screen.bitmapAlpha && glass.image==screen.image,
                  "contact glass agrees with the current frame on entry and exit");
        }
        void exercise() {
            Theme.current=new Theme.WegramPageBackground("sky.jpg",0xff304050);
            frameAt(0,0,0,1);
            toggle(true);
            frameAt(.25f,0,0,.75f);
            frameAt(.5f,.75f,0,.25f);
            frameAt(1,1,0,0);
            toggle(false);
            frameAt(.75f,1,0,0);
            frameAt(.25f,.5f,0,.5f);
            toggle(true);
            frameAt(.75f,.5f,0,.25f);
            toggle(false);
            frameAt(.25f,.25f,.75f,.25f);
            frameAt(0,.125f,0,.875f);
            frameAt(0,0,0,1);
            check(foregroundUpdates==4,"fast reversals do not refresh text every frame");
            wallpaperContactCards=false;
            toggle(true);
            toggle(false);
            Theme.current=null;
            WegramDialogsHeader.prepare(this,getWidth());
            System.out.println("PASS contact search follows Settings, including first frame, reverse, action mode and glass");
        }
    }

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
        /* SEARCH_ALPHA */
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
        checkDunes();
        new Hint().exercise();
        new Profile().exercise();
        for (Object[] row : new Object[][]{
              /* PRESET_SURFACES */
        }) {
            String name=(String)row[0];
            Theme.current=new Theme.WegramPageBackground("wegram_root_bg_"+name+".jpg",(int)row[1]);
            Theme.dark=(boolean)row[2];
            check(WegramDialogsHeader.cardColor(0xff123456,1)>>>24==128,"50% "+name);
            check(WegramDialogsHeader.cardColor(0xff123456,0)==0xff123456,"native restoration "+name);
            int sample=(int)row[3];
            int[] keys={/* CARD_KEYS */};
            for (int j=0;j<keys.length;j++) {
                int input=(int)row[j+4];
                int corrected=WegramDialogsHeader.cardTextColor(keys[j],input);
                check(ColorUtils.calculateContrast(corrected,sample)>=4.5,"card text contrast "+name+" key "+keys[j]);
                check(ColorUtils.calculateContrast(WegramDialogsHeader.cardTextColor(keys[j],sample),sample)>=4.5,
                      "adjust low-contrast text even if this preset usually supplies a readable value");
                if (ColorUtils.calculateContrast(input,sample)>=4.5) check(input==corrected,"already readable "+name);
            }
            check(WegramDialogsHeader.cardTextColor(Theme.key_windowBackgroundWhite,sample)==sample,"non-text unchanged");
            check(WegramDialogsHeader.cardTextColor(Theme.key_windowBackgroundWhiteGrayIcon,sample)==sample,
                  "decorative icon color unchanged");
        }
        Theme.dark=false;
        Theme.current=new Theme.WegramPageBackground("local-list:qa",0xffeeeeee);
        check(WegramDialogsHeader.cardTextColor(Theme.key_chats_message,0xffdddddd)==0xffdddddd,
                "personal photos do not borrow another preset's text adjustments");
        Theme.current=null;
        System.out.println("PASS half-opacity panels and sampled card text contrast across ten themes");
        int blue=0xffddeff9, pink=0xffe9e8f6, green=0xffe6f0e8;
        SearchFieldBackground search = new SearchFieldBackground();
        Theme.WegramPageBackground localPhoto = new Theme.WegramPageBackground("local-list:123", blue);
        check(SearchFieldBackground.getArtworkSearchFillAlpha(localPhoto,false)==165
                  && SearchFieldBackground.getArtworkSearchFillAlpha(localPhoto,true)==204,
              "photos use translucent day and night search fills");
        check(SearchFieldBackground.getArtworkSearchFillAlpha(new Theme.WegramPageBackground(
                  "wegram_root_bg_amber_sky.jpg",blue),false)==51,
              "built-in search palette remains intact");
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
        for (String name : new String[]{"dragon_rider","misty_isle_whale","starry_reverie","silver_dunes"}) {
            String asset = "wegram_root_bg_" + name + ".jpg";
            WegramDialogsHeader.Palette palette=WegramDialogsHeader.Palette.forAsset(asset);
            for (int height : new int[]{1280, 900, 2640, 1280}) {
                palette.apply(new Bitmap(asset,1),height / 1080f);
                Canvas result=Canvas.lastWorker;
                LinearGradient g=result.shade;
                check(result.fillCount==1 && Math.abs(result.fillTop-height*.10f)<.01f
                        && Math.abs(result.fillBottom-height*.50f)<.01f && g.stops==null,
                      "one smooth window-relative tint for "+name);
                check(g.colors[0]>>>24==0 && g.colors[16]>>>24==94 && g.colors[32]>>>24==0,
                      "tint eases into the first rows and out to the original colors");
                for(int k=1;k<g.colors.length;k++){
                    int delta=(g.colors[k]>>>24)-(g.colors[k-1]>>>24);
                    check(Math.abs(delta)<=9 && (k<=16 ? delta>=0 : delta<=0),"smooth shade at "+k);
                }
                check(result.dim==(name.equals("starry_reverie") ? 0x38000000 : 0),
                      "only Starry Reverie uses 78 percent brightness");
            }
        }
        for (String source : new String[]{"book_pavilion","obsidian_gold","apricot_rose","pistachio_cherry","misty_celadon"}) {
            String asset="wegram_root_bg_"+source+".jpg";
            WegramDialogsHeader.Palette.forAsset(asset).apply(new Bitmap(asset,2),0);
            Canvas original=Canvas.lastWorker;
            check(original.shade.stops!=null && original.fillBottom==495f && original.dim==0,
                  "original presets keep their width-based color curves without dimming");
            if (source.equals("obsidian_gold")) check(original.shade.colors[0]>>>24==140,"gold tint preserved");
        }
        check(WegramDialogsHeader.Palette.forAsset("wegram_root_bg_amber_sky.jpg")==null,"Amber keeps its unshaded artwork");
        System.out.println("PASS generated backgrounds, smooth tint, Starry brightness and six original palettes");
        Theme.current = new Theme.WegramPageBackground("sky.jpg", blue);
        Theme.ThemeInfo localTheme = new Theme.ThemeInfo();
        News news = new News();
        news.checkButtons();
        check(news.artworkAlpha()==1f, "following-only feed inherits the root artwork");
        news.checkClip(32f);
        news.withNativeFeeds=true;
        news.searchFieldOpen=.25f;
        check(news.artworkAlpha()==.75f, "native feed uses same search fade");
        news.checkClip(24f);
        news.headerHeight=45;
        news.checkClip(33.75f);
        news.searchFieldOpen=1f;
        news.checkClip(0f);
        news.searchFieldOpen=0f;
        news.inPreviewMode=true;
        check(news.artworkAlpha()==0f, "preview opts out");
        news.checkClip(0f);
        news.inPreviewMode=false;
        news.provider=()->localTheme;
        check(news.artworkAlpha()==0f, "independent news provider opts out");
        news.checkClip(0f);
        news.provider=null;
        Theme.current=null;
        news.checkClip(0f);
        Theme.current=new Theme.WegramPageBackground("sky.jpg",blue);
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
        Canvas transition = frame(pages[0], 1200, .5f);
        int composedAlpha = transition.bitmapAlpha + Math.round((transition.color >>> 24) * (1 - transition.bitmapAlpha / 255f));
        check(composedAlpha == 128 && transition.fillBottom == 1200
                  && transition.edge == transition.image && transition.edgeAlpha == transition.bitmapAlpha,
              "loading and page transitions must blend both parts at the requested overall alpha");
        Canvas artCapture = new Canvas();
        int framesBeforeCapture = pages[0].frames;
        check(WegramDialogsHeader.drawForCapture(artCapture, pages[0], 0, 1200, .5f)
                  && artCapture.edge == transition.image && artCapture.edgeAlpha == transition.bitmapAlpha
                  && artCapture.image == transition.image && artCapture.bitmapAlpha == transition.bitmapAlpha
                  && pages[0].frames == framesBeforeCapture && Utilities.themeQueue.isEmpty(),
              "glass samples the visible image and fade without creating another frame or decode");
        now += 70;
        for (View page : pages) {
            check(page.invalidates == 1, "shared decode invalidates each waiting viewport once");
            int frames=page.frames;
            Canvas tall=frame(page, 1200, 1);
            check(tall.image.asset().equals("sky.jpg") && tall.imageTop == 0 && tall.imageWidth == 540
                  && tall.imageBottom == 960 && tall.edgeTop == 960 && tall.edgeBottom == 1200
                  && tall.edge == tall.image && tall.edgeAlpha == 255 && tall.edgeCount == 1
                  && tall.image.sample() == 2 && tall.fillCount == 0 && !tall.edgeMirrored,
                  "tall pages extend the sampled artwork without reverting to the preset color");
            check(page.frames == frames, "steady state must not schedule animation redraws");
            Canvas exact = frame(page, 960, 1);
            check(exact.fillCount == 0 && exact.edgeCount == 0 && frame(page, 850, 1).edgeCount == 0,
                  "no footer overdraw on 16:9 or shorter frames");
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

        Theme.current = new Theme.WegramPageBackground("wegram_root_bg_starry_reverie.jpg", 0xff0b1730);
        View phone = new View(581);
        frame(phone, 1280, 1);
        decode();
        now += 140;
        LocaleController.isRTL = true;
        Canvas portrait = frame(phone, 1280, 1);
        check(portrait.edge == portrait.image && portrait.edgeMirrored && portrait.edgeCount == 1
                  && portrait.image.sample() == 1 && portrait.imageBottom == portrait.edgeTop
                  && Math.abs(portrait.imageBottom - 1032.889f) < .001f && portrait.edgeBottom == 1280,
              "581px RTL portrait mirrors the same columns across the fractional boundary");
        Canvas offset = new Canvas();
        WegramDialogsHeader.drawForCapture(offset, phone, -1100, 1280, .5f);
        check(offset.edge == portrait.image && offset.edgeTop == 0 && offset.edgeBottom == 1280
                  && offset.edgeAlpha == 128 && offset.image == null && offset.fillCount == 0,
              "offset glass capture still receives the edge when all artwork has scrolled offscreen");
        check(WegramListPhoto.blurs == 1 && Canvas.lastWorker.dim==0x38000000, "Starry is softened and dimmed once on decode");
        for (int i=0;i<5;i++) {
            View tab=new View(581);
            Canvas visible=frame(tab,1280,1), glass=new Canvas();
            WegramDialogsHeader.drawForCapture(glass,tab,0,1280,1);
            check(visible.image==portrait.image && visible.image==glass.image && visible.edge==glass.edge
                    && visible.fillCount==0 && glass.fillCount==0 && WegramListPhoto.blurs==1,
                  "all tabs and captures reuse the same processed bitmap without overlays");
        }
        int initialBlurs=WegramListPhoto.blurs;
        Theme.current = new Theme.WegramPageBackground("local-list:1", blue);
        Theme.pageColor=0xff345678;
        check(frame(phone,1280,1).color==Theme.pageColor, "photo uses current page instead of stale stored color");
        GlassCaptureSignature loadingKey=captureKey(phone,1);
        Theme.pageColor=0xff121314;
        Canvas waiting=new Canvas();
        WegramDialogsHeader.drawForCapture(waiting,phone,0,1280,1);
        check(waiting.color==Theme.pageColor && !loadingKey.equals(captureKey(phone,1)),
              "accent switch updates loading surface and invalidates the glass capture");
        Utilities.themeQueue.remove().run();
        Theme.current = new Theme.WegramPageBackground("local-list:2", blue);
        frame(phone, 1280, 1);
        ui.remove().run();
        check(WegramDialogsHeader.bitmap() == null, "replaced photo cannot win a late decode");
        decode();
        int scheduled=phone.frames;
        GlassCaptureSignature decodedKey=captureKey(phone,1);
        now+=70;
        check(!decodedKey.equals(captureKey(phone,1)) && !captureKey(phone,1).equals(captureKey(phone,.5f)),
              "both the reveal and page transition are captured");
        check(phone.frames==scheduled && Utilities.themeQueue.isEmpty(), "capturing does not enqueue extra work");
        now+=70;
        Canvas personal = frame(phone, 1280, 1);
        GlassCaptureSignature stable=captureKey(phone,1);
        check(stable.equals(captureKey(phone,1)) && stable.contains((float)personal.image.getGenerationId())
                && !stable.equals(captureKey(new View(640),1)), "stable capture tracks actual bitmap and viewport");
        check(personal.fillCount==0 && WegramDialogsHeader.Palette.forAsset("local-list:2")==null,
              "user-selected photos receive no readability overlay");
        check(personal.image.asset().equals("local-list:2") && !personal.mirrored && !personal.edgeMirrored
                && personal.imageWidth == 581 && personal.imageTop == 0 && Math.abs(personal.imageBottom-1032.889f)<.001f
                && personal.edgeCount==1 && personal.edge==personal.image
                && personal.edgeTop == personal.imageBottom && personal.edgeBottom == 1280,
              "custom photos preserve width and orientation, extending actual last row to bottom");
        Canvas sample = new Canvas();
        WegramDialogsHeader.drawForCapture(sample, phone, 0, 1280, .5f);
        check(sample.image == personal.image && sample.bitmapAlpha == 128 && sample.edgeAlpha == 128
                && sample.imageWidth == personal.imageWidth && sample.edgeTop==personal.edgeTop,
              "glass and visible photo use the same extension");
        Canvas preview = new Canvas();
        WegramDialogsHeader.drawArtwork(preview, personal.image,581,0,1280,1,true);
        check(!preview.mirrored && preview.imageBottom==personal.imageBottom && preview.edgeTop==personal.edgeTop,
              "preview geometry matches the actual page");
        Canvas wide = new Canvas();
        WegramDialogsHeader.drawArtwork(wide,new Bitmap("wide",1),540,0,1200,1,true);
        check(wide.imageTop==0 && wide.imageBottom==360 && wide.edgeTop==360 && wide.edgeBottom==1200,
              "landscape pictures retain both sides and extend the edge");
        Canvas tallPhoto = new Canvas();
        WegramDialogsHeader.drawArtwork(tallPhoto,new Bitmap("tall",1),540,0,1200,1,true);
        check(tallPhoto.imageTop==0 && tallPhoto.imageBottom==1300 && tallPhoto.edgeCount==0,
              "long photos are top-aligned, clipped by the viewport and never stretched");
        int blurs = WegramListPhoto.blurs;
        for (int i=0;i<100;i++) frame(phone,1280,1);
        check(blurs==initialBlurs+2 && WegramListPhoto.blurs==blurs && Utilities.themeQueue.isEmpty(),
              "no extra blurring or decoding while scrolling");
        WegramListPhoto.aspect=581f/1280;
        frame(phone,581,1);
        check(Utilities.themeQueue.size()==1,"window change invalidates photo exactly once");
        decode();
        now+=140;
        check(WegramListPhoto.blurs==blurs+1 && frame(phone,581,1).image!=personal.image,
              "new aspect reprocesses the saved source, not an old blurred bitmap");
        LocaleController.isRTL = false;
        Theme.current = null;
        Canvas nativePage=frame(pages[0], 1200, 1);
        check(nativePage.image == null && nativePage.fillCount == 0, "official and imported themes keep native backgrounds");
        check(!WegramDialogsHeader.drawForCapture(new Canvas(), pages[0], 0, 1200, 1),
              "native theme glass does not sample Wegram artwork");
        PageRows rows=new PageRows();
        rows.updateWallpaperContactCards();
        rows.listView=new RecyclerView();
        rows.themedContacts=true;
        rows.updateWallpaperContactCards();
        check(rows.listView.drawerChanges==0, "plain contacts keep the native decoration");
        Theme.current=new Theme.WegramPageBackground("wegram_root_bg_dragon_rider.jpg",0xff1a1116);
        rows.themedContacts=false;
        rows.updateWallpaperContactCards();
        check(rows.listView.drawerChanges==0, "contact pickers keep native corners");
        rows.themedContacts=true;
        rows.updateWallpaperContactCards();
        rows.themedBackgroundAlpha=1;
        rows.listView.drawer.draw(null,null,2,2,1);
        check(RecyclerListView.fill==WegramDialogsHeader.cardColor(0,1),"contact drawer uses resolved panel tint");
        rows.themedBackgroundAlpha=0;
        rows.updateWallpaperContactCards();
        Theme.current=new Theme.WegramPageBackground("wegram_root_bg_misty_celadon.jpg",0xff34484b);
        rows.updateWallpaperContactCards();
        check(rows.simpleActionBar.title.shadow, "Celadon contact title has a shadow");
        Theme.current=new Theme.WegramPageBackground("photo:sample",0xffcccccc);
        rows.updateWallpaperContactCards();
        check(!rows.simpleActionBar.title.shadow, "personal photos do not inherit the title shadow");
        check(RecyclerListView.roundedDraws==1 && rows.listView.drawerChanges==1,
              "wallpaper contacts draw rounded cards without reinstalling the decoration on resume or picture changes");
        Theme.current=null;
        rows.updateWallpaperContactCards();
        rows.updateWallpaperContactCards();
        check(rows.listView.drawer==null && rows.listView.drawerChanges==2,
              "removing the wallpaper restores the native decoration once");
        System.out.println("PASS contact card corners on artwork, plain themes, pickers and wallpaper changes");
        UserCell contact=new UserCell();
        DialogCell dialog=new DialogCell();
        PageRows.ViewPage page=new PageRows.ViewPage();
        DialogCell hidden=new DialogCell(), otherPage=new DialogCell();
        hidden.visibility=View.GONE;
        View spacer=new View(1);
        page.listView=new RecyclerView(dialog,spacer,hidden);
        PageRows.ViewPage next=new PageRows.ViewPage();
        next.visibility=View.GONE;
        next.listView=new RecyclerView(otherPage);
        rows.viewPages=new PageRows.ViewPage[]{page,next,null};
        rows.listView=new RecyclerView(new View(1),contact);
        Theme.current=new Theme.WegramPageBackground("wegram_root_bg_pistachio_cherry.jpg",green);
        rows.prepareThemedHeader(540);
        rows.refreshWallpaperContactColors();
        rows.prepareThemedHeader(540);
        check(dialog.refreshes==1 && contact.refreshes==1, "tint entry refreshes without per-frame rebuilds");
        for (float alpha : new float[]{1f,1f,.75f,.25f,0f,0f,.5f,1f}) {
            rows.updateThemedBackgroundAlpha(alpha);
        }
        check(dialog.invalidates==6 && dialog.refreshes==1 && rows.themedBackgroundAlpha==1f,
              "search entry and exit repaint changed tint frames only, including zero");
        check(hidden.invalidates==0 && otherPage.invalidates==0 && spacer.invalidates==0,
              "animation leaves hidden rows, inactive pages and other children alone");
        next.visibility=View.VISIBLE;
        for (float alpha : new float[]{.5f,0f,.5f,1f}) rows.updateThemedBackgroundAlpha(alpha);
        check(dialog.invalidates==10 && otherPage.invalidates==4 && dialog.refreshes==1,
              "action mode repaints both visible pages without rebuilding layouts");
        Theme.current=null;
        rows.updateThemedBackgroundAlpha(0f);
        check(dialog.invalidates==11, "removing tinted artwork clears its last nonzero frame");
        rows.prepareThemedHeader(540);
        rows.refreshWallpaperContactColors();
        rows.updateThemedBackgroundAlpha(1f);
        rows.updateThemedBackgroundAlpha(.5f);
        check(dialog.invalidates==11, "ordinary background transitions skip the dialog repaint");
        check(rows.listViewAdapter.refreshes==2, "contact section colors refresh on entry and reset");
        check(dialog.refreshes==2 && contact.refreshes==2 && Utilities.themeQueue.isEmpty(),
              "returning to a plain theme restores both row colors and cancels stale decoding");
        new ContactsSearch().exercise();
        System.out.println("PASS news pager and glass clipping, search exclusion and visible dialog tint transitions");
        System.out.println("PASS photo search, live transition color, glass signatures, following-only news and text reset");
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
        "The news search field must opt in wherever the page artwork is supported"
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
    photo = (ui.parent / "messenger/WegramListPhoto.java").read_text(encoding="utf-8")
    fixture = fixture.replace("/* BLUR_BOUNDS */", "\n".join(re.findall(r"public static final float BLUR_\w+ = .*?;", photo)))
    dialogs = (ui / "DialogsActivity.java").read_text(encoding="utf-8")
    adapter = (ui / "Adapters/DialogsAdapter.java").read_text(encoding="utf-8")
    _, create, bind = adapter.split("case VIEW_TYPE_NEW_CHAT_HINT: {")
    create = create.split("case VIEW_TYPE_FOLDER_UPDATE_HINT:", 1)[0]
    bind = bind.split("case VIEW_TYPE_FOLDER_UPDATE_HINT:", 1)[0]
    assert "new TextInfoPrivacyCell(mContext, newChatHintColors)" in create
    assert "updateNewChatHintBackground(this)" in create and "ThemeBind.updateTree(this, false)" in create
    assert "updateNewChatHintBackground(cell)" in bind
    assert "Theme.key_windowBackgroundWhiteGrayText4, newChatHintColors" in bind
    assert "R.string.TapOnThePencilButton" in bind and "R.drawable.arrow_newchat" in bind
    contacts = (ui / "ContactsActivity.java").read_text(encoding="utf-8")
    cell = (ui / "Cells/DialogCell.java").read_text(encoding="utf-8")
    def method(source, signature, indent=4):
        begin = source.index(signature)
        end = source.index("\n" + " " * indent + "}", begin)
        return source[begin:end + indent + 2]

    menu = method(dialogs, "private void showItemOptions()")
    special, main = menu.split("final boolean isCurrentThemeDark;")
    assert "io.addGap();" in special and "addDialogMenuSpace(io)" not in special
    assert "io.addGap(" not in main and main.count("addDialogMenuSpace(io);") == 3
    for left, right in (("SwitchThemeToNight", "R.string.Contacts"), ("R.string.Calls", "R.string.NewGroup"),
                        ("if (proxyVisible)", "io.add(proxyMenuSubItem)")):
        assert "addDialogMenuSpace(io)" in main[main.index(left):main.index(right)]
    space = method(dialogs, "private void addDialogMenuSpace(")
    assert "new Space(" in space and "LayoutHelper.createLinear(LayoutHelper.MATCH_PARENT, 8)" in space
    # With a non-exact width, a vertical LinearLayout ignores MATCH_PARENT child
    # widths when even one child supplies its own width. Reproduce the PYB110
    # regression, including both ordinary gaps and the optional proxy gap.
    def popup_width(spacer_width, gaps, density):
        widths = [(-1, round(dp * density)) for dp in (158, 136, 174, 165)]
        widths.extend([(spacer_width, 0)] * gaps)
        all_match = all(width == -1 for width, _ in widths)
        content = max(size if all_match or width != -1 else 0 for width, size in widths)
        return content + 2 * round(8 * density)

    assert popup_width(0, 2, 3.5) == 56
    for density in (1, 2, 3, 3.5, 4):
        for gaps in (2, 3):
            assert popup_width(-1, gaps, density) == popup_width(-1, 0, density)
    print("PASS main menu content width with transparent spacers and optional proxy")
    assert "setBackground" not in space and "setOnClickListener" not in space

    shadow = method(adapter, "private void applySectionShadow(")
    assert "R.drawable.greydivider" in shadow and "Theme.key_windowBackgroundGray" in shadow
    fixture = fixture.replace("/* HINT_STYLE */", method(dialogs, "public boolean hasDialogListArtwork()")
                              + "\n" + method(dialogs, "public int getNewChatHintColor(")
                              + "\n" + method(adapter, "private void updateNewChatHintBackground("))
    profile = (ui / "ProfileActivity.java").read_text(encoding="utf-8")
    provider = profile.split("class ContentResourcesProvider implements", 1)[1]
    fixture = fixture.replace("/* PROFILE_PROVIDER */", method(provider, "public int getColor(int key)", 8).replace("DialogsActivity.", "")
                              + "\n" + method(provider, "public int getCardColor()", 8))
    assert "profileCardColor(" in method(profile, "private void drawBackdropCard(")
    assert "out.add(profileCardColor(" in profile
    palette = (ui / "ActionBar/WegramBubblePalette.java").read_text(encoding="utf-8")
    fixture = fixture.replace("/* TEXT_CONTRAST */", method(palette, "public static int readableText("))
    # Approximate limiting card samples in the 590 x 1280 reference viewport, including the first row.
    samples = dict(dragon_rider="753922", misty_isle_whale="c8a897", starry_reverie="404655",
                   silver_dunes="c3cad6", amber_sky="ded5cc", book_pavilion="e0dfd2",
                   pistachio_cherry="ecf3ee", apricot_rose="e7e4ee", obsidian_gold="222024",
                   misty_celadon="485d61")
    dark = {"dragon_rider","starry_reverie","obsidian_gold","misty_celadon"}
    theme_source = (ui / "ActionBar/Theme.java").read_text(encoding="utf-8")
    fixture = fixture.replace("/* EMBEDDED_CHAT_WALLPAPER */", method(theme_source, "private static BitmapDrawable embeddedChatWallpaper("))
    assert theme_source.count("embeddedChatWallpaper(bitmap, currentTheme)") == 3
    embedded = theme_source.split("loadScreenSizedBitmap(new FileInputStream(file), themedWallpaperFileOffset)", 1)[1]
    assert "embeddedChatWallpaper(bitmap, currentTheme)" in embedded.split("settings.wallpaper.setFilterBitmap(true)", 1)[0]
    assert method(theme_source, "public static Drawable getThemedWallpaper(").count("embeddedChatWallpaper(") == 2
    keys = ("chats_message","chats_date","windowBackgroundWhiteGrayText","windowBackgroundWhiteGrayText2",
            "windowBackgroundWhiteBlueText","windowBackgroundWhiteValueText","chats_attachMessage","chats_actionMessage",
            "windowBackgroundWhiteBlueHeader","windowBackgroundWhiteBlueButton","windowBackgroundWhiteBlueText2",
            "windowBackgroundWhiteBlueText3","windowBackgroundWhiteBlueText4","windowBackgroundWhiteGrayText3",
            "windowBackgroundWhiteGrayText4","windowBackgroundWhiteHintText","windowBackgroundWhiteLinkText")
    fixture = fixture.replace("/* CARD_KEYS */", ",".join("Theme.key_" + key for key in keys))
    rows = []
    for name, sample in samples.items():
        asset = repo / "TMessagesProj/src/main/assets" / (name + ".attheme")
        colors = dict(line.split("=",1) for line in asset.read_bytes().partition(b"\nWPS\n")[0].decode().splitlines() if "=" in line)
        def value(key):
            raw = colors[key]
            return "0xff" + (raw[-6:] if raw.startswith("#") else f"{int(raw)&0xffffff:06x}")
        base = re.search(r'WegramPageBackground\("wegram_root_bg_' + name + r'\.jpg", (0x[0-9a-f]+)', theme_source)[1]
        row = ['"'+name+'"',base,str(name in dark).lower(),"0xff"+sample,*(value(key) for key in keys)]
        rows.append("{" + ",".join(row) + "}")
    fixture = fixture.replace("/* PRESET_SURFACES */",",\n".join(rows))
    media = (ui / "Components/SharedMediaLayout.java").read_text(encoding="utf-8")
    fixture = fixture.replace("/* SAVED_ROW_BACKGROUND */", method(media, "private void bindSavedDialogBackground("))
    for name in ("SavedDialogsAdapter", "SavedMessagesSearchAdapter"):
        adapter = media.split("class " + name + " extends", 1)[1].split("\n    }", 1)[0]
        assert "bindSavedDialogBackground(cell);" in adapter
    media_list = media.split("mediaPages[a].listView = new SharedMediaListView(", 1)[1]
    fixture = fixture.replace("/* SAVED_ATTACH */", method(media_list, "public void onChildAttachedToWindow(", 16))
    assert "getCardResourcesProvider()" in media.split("mediaPages[a].emptyView = new StickerEmptyView(", 1)[1].split(" {", 1)[0]
    assert "getCardResourcesProvider()" in media.split("new ProfileGiftsContainer(", 1)[1].split(" {", 1)[0]
    for hook in ("private void applyPagesInsets()", "public void onResume()",
                 "private void updatedPeerColor()", "public void onThemeColorsChanged()"):
        assert "updateProfilePagesBackground();" in method(profile, hook)
    fixture = fixture.replace("/* PROFILE_BACKGROUND */", method(profile, "private boolean usesProfileArtwork()")
                              + "\n" + method(profile, "private boolean usesArtworkCards()")
                              + "\n" + method(profile, "private int profileCardColor(")
                              + "\n" + method(profile, "private int profilePanelColor(")
                              + "\n" + method(profile, "private void updateProfilePagesBackground()"))
    page = method(media, "private void updatePageBackground(MediaPage page)")
    # Only the final poll-specific block needs Android drawables.
    page = page[:page.index("if (page.selectedType == TAB_POLL)")] + "}"
    fixture = fixture.replace("/* MEDIA_BACKGROUND */", method(media, "public void setPagesBackground(")
                              .replace("@Nullable ", "") + "\n" + page)
    for page in (dialogs, contacts, news):
        assert "WegramDialogsHeader.addCaptureSignature(" in page
        capture = page.index("WegramDialogsHeader.drawForCapture(")
        assert "Blur3Utils.captureRelativeParent(" in page[capture:capture+2300]
    assert "1f - artworkAlpha()" in news
    assert "onViewCreated" in contacts[:contacts.index("WegramDialogsHeader.drawForCapture(")]
    assert "refreshWallpaperContactColors();" in method(contacts, "public void onThemeColorsChanged()")
    assert "prepareThemedHeader(" in method(dialogs, "public void onThemeColorsChanged()")
    assert "buildLayout(true);" in method(cell, "public void refreshWallpaperText()")
    assert "!wallpaperChanged && !needUpdate" in cell
    fixture = fixture.replace("/* NEWS_ELIGIBILITY */", method(news, "private boolean hasThemedBackground()")
                              + "\n" + method(news, "private int feedCardColor(")
                              + "\n" + method(news, "private float artworkAlpha()")
                              + "\n" + method(news, "private float feedClipTop("))
    feed_list = news.split("private class FeedList extends", 1)[1]
    fixture = fixture.replace("/* NEWS_FEED_DRAW */", method(feed_list, "public boolean drawChild(", 8))
    news_root = news.split("FrameLayout root = new FrameLayout(context) {", 1)[1].split("root.setWillNotDraw", 1)[0]
    fixture = fixture.replace("/* NEWS_DRAW_CHILD */", method(news_root, "protected boolean drawChild(", 12))
    news_capture = news.split("getBaseSimpleGlass().setCapture((canvas, position) -> {", 1)[1].split("\n        });", 1)[0]
    fixture = fixture.replace("/* NEWS_CAPTURE */", news_capture)
    assert "out.add(feedClipTop(artwork));" in news
    assert re.search(r"listView\.setSections\(\);\s*wallpaperContactCards = false;\s*updateWallpaperContactCards\(\);", contacts)
    for hook in ("public void onResume()", "private void applyThemeColorsHook()"):
        assert "updateWallpaperContactCards();" in method(contacts, hook)
    fixture = fixture.replace("/* CONTACT_CARDS */", method(contacts, "private void updateWallpaperContactCards()")
                              + "\n" + method(contacts, "private void updateWallpaperTitleShadow()")
                              + "\n" + method(contacts, "private int contactCardColor()"))
    settings = (ui / "SettingsActivity.java").read_text(encoding="utf-8")
    timing = r"new BoolAnimator\(ANIMATOR_ID_SEARCH_PAGE_VISIBLE,\s*this,\s*CubicBezierInterpolator\.EASE_OUT_QUINT,\s*350\)"
    for source in (settings, contacts):
        assert re.search(timing, source), "Contacts and Settings must share the search page animation"
    assert "animatorSearchPageVisible.cancel();" in method(contacts, "public void onFragmentDestroy()")
    assert "animatorSearchPageVisible.setValue(false, false);" in method(contacts, "public View createView(")
    for callback, target in (("onSearchExpand", "true"), ("onSearchCollapse", "false")):
        assert f"animatorSearchPageVisible.setValue({target}, true);" in method(settings, "public void " + callback + "()", 12)
    fixture = fixture.replace("/* CONTACT_SEARCH */", "\n".join((
        method(contacts, "public void onSearchExpand()", 12),
        method(contacts, "public void onSearchCollapse()", 12),
        method(contacts, "private void invalidateContactBackground()"),
        method(contacts, "public void onFactorChanged("),
        method(contacts, "protected void dispatchDraw(", 12),
        method(contacts, "private int contactCardColor()"),
        method(settings, "private float themedBackgroundAlpha()"),
    )))
    contact_glass = method(contacts, "protected void onViewCreated(")
    fixture = fixture.replace("/* CONTACT_SIGNATURE */", contact_glass.split(
        "glassEngine.setCaptureSignatureWriter(out -> {", 1)[1].split("\n        });", 1)[0])
    fixture = fixture.replace("/* CONTACT_CAPTURE */", contact_glass.split(
        "getBaseSimpleGlass().setCapture((canvas, position) -> {", 1)[1].split("\n        });", 1)[0])
    contacts_adapter = (ui / "Adapters/ContactsAdapter.java").read_text(encoding="utf-8")
    for name in ("LetterSectionCell", "InviteUserCell", "HeaderCell"):
        assert re.search(r"new " + name + r"\([^;]*contactCardColors\(\)", contacts_adapter), name
    assert "new AccountsHeader(context, cardColors," in settings
    for page in (settings, dialogs, contacts, news, profile):
        assert "WegramDialogsHeader.draw(" in page and "ThemedPageReadability.draw(" not in page
    for page in (settings, contacts, news, profile):
        assert "WegramDialogsHeader.cardColor(" in page
        assert "WegramDialogsHeader.cardTextColor(" in page
    assert "adapter.setApplyBackground(false)" in news and "out.add(feedCardColor())" in news
    assert "key == Theme.key_chats_message" in news and "ThemedPageReadability.PISTACHIO_CHERRY_SECONDARY_TEXT" in news
    assert "out.add(contactCardColor())" in contacts and "builder.add(settingsCardColor())" in settings
    fixture = fixture.replace("/* CONTACT_REFRESH */", method(contacts, "private void refreshWallpaperContactColors()"))
    fixture = fixture.replace("/* DIALOG_REFRESH */", method(dialogs, "private void refreshWallpaperDialogColors("))
    fixture = fixture.replace("/* HEADER_PREPARE */", method(dialogs, "private void prepareThemedHeader(", 8))
    fixture = fixture.replace("/* UPDATE_ARTWORK_ALPHA */", method(dialogs, "private void updateThemedBackgroundAlpha(", 8))
    assert "updateThemedBackgroundAlpha(backgroundDrawn ? modeBackgroundAlpha : 0f);" in dialogs
    readability = dialogs.split("static final class ThemedPageReadability", 1)[1].split("\n    }", 1)[0]
    fixture = fixture.replace("/* READABILITY */", "static final class ThemedPageReadability" + readability + "\n    }")
    field_source = (ui / "Components/FragmentSearchField.java").read_text(encoding="utf-8")
    fixture = fixture.replace("/* SEARCH_ALPHA */", method(field_source, "private static int getArtworkSearchFillAlpha("))
    assert "getArtworkSearchFillAlpha(artwork, isDark)" in field_source
    visibility = field_source.split("public void setBlurredBackgroundVisibility(", 1)[1].split("\n    }", 1)[0]
    fixture = fixture.replace("/* SEARCH_VISIBILITY */", "public void setBlurredBackgroundVisibility(" + visibility + "\n    }")
    with tempfile.TemporaryDirectory(prefix="wegram-page-bg-") as scratch:
        java = Path(scratch) / "PageBackgroundCheck.java"
        java.write_text(fixture, encoding="utf-8")
        subprocess.run([args.javac, "-encoding", "UTF-8", "-d", scratch, str(java)], check=True)
        subprocess.run([args.java, "-cp", scratch, "PageBackgroundCheck"], check=True)


if __name__ == "__main__":
    main()
