package org.telegram.utils.glass;

import android.os.Build;
import android.os.Trace;

import org.telegram.messenger.AndroidUtilities;
import org.telegram.messenger.BuildConfig;

/** Local diagnostics for the UI-thread glass pipeline. This flag is false in normal builds. */
public final class GlassPerformanceTrace {
    public static final int HOST_DRAW = 0;
    public static final int CONTENT_DIRTY = 1;
    public static final int SCROLL_DIRTY = 2;
    public static final int NETWORK_DIRTY = 3;
    public static final int ROW_ANIMATION_DIRTY = 4;
    public static final int UNREAD_DIRTY = 5;
    public static final int CAPTURE_CALLBACK = 6;
    public static final int DOCK_PUBLISH_REQUEST = 7;
    public static final int DOCK_PUBLISH_POST = 8;
    public static final int DOCK_PUBLISH_CALLBACK = 9;
    public static final int PARENT_DRAW = 10;
    public static final int PARENT_DOCK_CALLBACK = 11;
    public static final int PARENT_DOCK_INVALIDATE = 12;
    public static final int DOCK_RENDER = 13;
    public static final int FADE_INVALIDATE = 14;
    public static final int ENGINE_OTHER_DIRTY = 15;
    public static final int ENGINE_POSITIONS_DIRTY = 16;
    public static final int ENGINE_SCROLL_DIRTY = 17;
    public static final int ENGINE_CAPTURE_DISPATCH = 18;
    public static final int CANVAS_CAPTURE = 19;
    public static final int CANVAS_RAW_RECORD = 20;
    public static final int CANVAS_WRAPPER_RECORD = 21;
    public static final int NATIVE_RAW_RECORD = 22;
    public static final int NATIVE_WRAPPER_RECORD = 23;
    public static final int ROW_AVATAR_ANIMATION_DRAW = 24;
    public static final int ROW_EMOJI_DRAW = 25;
    public static final int ROW_TYPING_INVALIDATE = 26;
    public static final int ROW_SPOILER_INVALIDATE = 27;
    public static final int ROW_UNREAD_INVALIDATE = 28;
    public static final int ENGINE_POLICY_DIRTY = 29;
    public static final int ENGINE_REGION_CHANGED = 30;
    public static final int LIST_RELOAD = 31;
    public static final int ROW_OUTSIDE_SAMPLE_SKIPPED = 32;
    public static final int ROW_SAMPLE_UNAVAILABLE = 33;
    public static final int ROW_SAMPLE_UNSAFE_SCOPE = 34;
    public static final int ROW_SAMPLE_CURRENT_OVERLAP = 35;
    public static final int ROW_LIVE_RENDER_NODE_REUSED = 36;
    public static final int ROW_SAMPLE_PRODUCER_SCOPE = 37;
    public static final int ROW_SAMPLE_PRODUCER_GEOMETRY = 38;
    public static final int ROW_SAMPLE_PRODUCER_INCOMPLETE = 39;
    public static final int ROW_SAMPLE_PRODUCER_READY = 40;
    public static final int ROW_SAMPLE_QUERY_OWNER = 41;
    public static final int ROW_SAMPLE_QUERY_MOTION = 42;
    public static final int ROW_SAMPLE_QUERY_LAYOUT = 43;
    public static final int ROW_SAMPLE_QUERY_ROW = 44;
    public static final int ROW_SAMPLE_QUERY_GEOMETRY = 45;

    private static final String[] COUNTERS = BuildConfig.WEGRAM_GLASS_DIAGNOSTICS ? new String[] {
        "hostDraw", "contentDirty", "scrollDirty", "networkDirty", "rowAnimationDirty", "unreadDirty",
        "captureCallback", "dockPublishRequest", "dockPublishPost", "dockPublishCallback", "parentDraw",
        "parentDockCallback", "parentDockInvalidate", "dockRender", "fadeInvalidate", "engineOtherDirty",
        "enginePositionsDirty", "engineScrollDirty", "engineCaptureDispatch", "canvasCapture", "canvasRawRecord",
        "canvasWrapperRecord", "nativeRawRecord", "nativeWrapperRecord", "rowAvatarAnimationDraw", "rowEmojiDraw",
        "rowTypingInvalidate", "rowSpoilerInvalidate", "rowUnreadInvalidate", "enginePolicyDirty", "engineRegionChanged",
        "listReload", "rowOutsideSampleSkipped", "rowSampleUnavailable", "rowSampleUnsafeScope",
        "rowSampleCurrentOverlap", "rowLiveRenderNodeReused", "rowSampleProducerScope", "rowSampleProducerGeometry",
        "rowSampleProducerIncomplete", "rowSampleProducerReady", "rowSampleQueryOwner", "rowSampleQueryMotion",
        "rowSampleQueryLayout", "rowSampleQueryRow", "rowSampleQueryGeometry"
    } : null;
    static {
        if (BuildConfig.WEGRAM_GLASS_DIAGNOSTICS) {
            for (int event = 0; event < COUNTERS.length; ++event) {
                COUNTERS[event] = "WG.Glass.Count." + COUNTERS[event];
            }
        }
    }
    private static final long[] deltas = BuildConfig.WEGRAM_GLASS_DIAGNOSTICS ? new long[COUNTERS.length] : null;
    private static boolean flushPending;
    private static boolean legacyHostCapture;
    private static boolean legacyDockFade;

    private GlassPerformanceTrace() {}

    public static boolean useLegacyHostCapture() {
        return BuildConfig.WEGRAM_GLASS_DIAGNOSTICS && legacyHostCapture;
    }

    public static boolean useLegacyDockFade() {
        return BuildConfig.WEGRAM_GLASS_DIAGNOSTICS && legacyDockFade;
    }

    public static void toggleLegacyHostCapture() {
        if (BuildConfig.WEGRAM_GLASS_DIAGNOSTICS) legacyHostCapture = !legacyHostCapture;
    }

    public static void toggleLegacyDockFade() {
        if (BuildConfig.WEGRAM_GLASS_DIAGNOSTICS) legacyDockFade = !legacyDockFade;
    }

    public static boolean begin(String section) {
        if (!isTracing()) return false;
        Trace.beginSection(section);
        return true;
    }

    public static void end(boolean began) {
        if (BuildConfig.WEGRAM_GLASS_DIAGNOSTICS && began) Trace.endSection();
    }

    public static void count(int event) {
        if (!BuildConfig.WEGRAM_GLASS_DIAGNOSTICS) return;
        if (!flushPending) {
            if (!isTracing()) return;
            flushPending = true;
            AndroidUtilities.runOnUIThread(GlassPerformanceTrace::flush, 200);
        }
        ++deltas[event];
    }

    private static boolean isTracing() {
        return BuildConfig.WEGRAM_GLASS_DIAGNOSTICS && Build.VERSION.SDK_INT >= Build.VERSION_CODES.Q && Trace.isEnabled();
    }

    private static void flush() {
        flushPending = false;
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.Q) return;
        final boolean tracing = isTracing();
        if (tracing) Trace.setCounter("WG.Glass.Mode", (legacyHostCapture ? 1 : 0) | (legacyDockFade ? 2 : 0));
        for (int event = 0; event < deltas.length; ++event) {
            if (tracing && deltas[event] != 0) Trace.setCounter(COUNTERS[event], deltas[event]);
            deltas[event] = 0;
        }
    }
}
