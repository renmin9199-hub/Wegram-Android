package org.telegram.ui.ActionBar;

import org.telegram.messenger.LiteMode;
import org.telegram.ui.Components.blur3.drawable.color.impl.BlurredBackgroundProviderImpl;

/** Menu surfaces only. The anchor, separator, press feedback and opening animation keep their own alpha. */
public final class WegramPopupMenu {
    private WegramPopupMenu() {}

    public static boolean usesPreset(Theme.ResourcesProvider provider) {
        Theme.ThemeInfo theme = Theme.getEffectiveTheme(Theme.getWindowsProvider(provider));
        return theme != null && theme.isWegramBuiltIn();
    }

    public static int solid(int color, Theme.ResourcesProvider provider) {
        if ((color >>> 24) == 0 || !usesPreset(provider)) return color;
        return tintedSurface(color, Theme.getWindowsProvider(provider));
    }

    private static int tintedSurface(int color, Theme.ResourcesProvider window) {
        int opaque = color | 0xff000000;
        // Older palettes used neutral white. Use their own page tint, including on flat popups.
        if (opaque == 0xffffffff || opaque == 0xff000000) {
            return Theme.getColor(Theme.key_windowBackgroundGray, window) | 0xff000000;
        }
        return opaque;
    }

    public static boolean canBlur(Theme.ResourcesProvider provider) {
        return usesPreset(provider) && LiteMode.isEnabled(LiteMode.FLAG_CHAT_BLUR);
    }

    public static float opacity() {
        // Keep the profile menu's stronger tint on both glass renderers.
        return LiteMode.isEnabled(LiteMode.FLAG_CHAT_BLUR) ? 0.85f : 1f;
    }

    public static int glass(int original, Theme.ResourcesProvider provider) {
        if (!usesPreset(provider)) return original;
        Theme.ResourcesProvider window = Theme.getWindowsProvider(provider);
        int target = tintedSurface(Theme.getColor(Theme.key_actionBarDefaultSubmenuBackground, window), window);
        return BlurredBackgroundProviderImpl.solveSrcColor(
                Theme.getColor(Theme.key_windowBackgroundGray, window), target, opacity());
    }
}
