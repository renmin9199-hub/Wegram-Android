package org.telegram.ui.Components;

import org.telegram.ui.ActionBar.Theme;

/** Shared unread badge keys for built-in themes and complete file-backed palettes. */
public final class WegramUnreadBadgeColors {
    private WegramUnreadBadgeColors() {}

    public static boolean usesPreset() {
        return usesPreset(null);
    }

    public static boolean usesPreset(Theme.ResourcesProvider resourcesProvider) {
        final Theme.ThemeInfo theme = Theme.getEffectiveTheme(resourcesProvider);
        return theme != null && (theme.isWegramBuiltIn()
                || (theme.pathToFile != null
                    && Theme.hasThemeKey(Theme.key_chats_unreadCounter, resourcesProvider)
                    && Theme.hasThemeKey(Theme.key_chats_unreadCounterText, resourcesProvider)
                    && Theme.hasThemeKey(Theme.key_chats_unreadCounterMuted, resourcesProvider)
                    && Theme.hasThemeKey(Theme.key_chats_unreadCounterMutedText, resourcesProvider)));
    }

    public static int backgroundKey(boolean muted) {
        return muted ? Theme.key_chats_unreadCounterMuted : Theme.key_chats_unreadCounter;
    }

    public static int textKey(boolean muted) {
        return muted ? Theme.key_chats_unreadCounterMutedText : Theme.key_chats_unreadCounterText;
    }
}
