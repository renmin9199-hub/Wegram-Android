"""Check folder visibility, native filter coverage, and live selector colors."""

import argparse
from pathlib import Path
import subprocess
import tempfile


HARNESS = """
import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;

public class ChatTabsTest {
    static final int GROUPS_TAB_ID = 100, CHANNELS_TAB_ID = 101;
    static final int GROUPS = 1, CHANNELS = 2, PRIVATE = 4;
    static final int MUTED = 8, READ = 16, ARCHIVED = 32;
    static final HashSet<String> removed = new HashSet<>();
    record Session(int account) {}

    static Session sessionFor(int account) { return account == 0 ? new Session(account) : null; }
    static HashSet<String> preferences(Session session) { return removed; }
    static String key(int id, String property) { return id + "_" + property; }
    static boolean isLocalId(int id) { return id == GROUPS_TAB_ID || id == CHANNELS_TAB_ID; }
    static boolean isGroups(int id) { return id == GROUPS_TAB_ID; }
    static boolean matchesChat(Integer type, int tabId) {
        return type != null && type == (isGroups(tabId) ? GROUPS : CHANNELS);
    }

    static final class DialogObject {
        static boolean isChatDialog(long id) { return id < 0; }
    }

    static final class MessagesController {
        static final int DIALOG_FILTER_FLAG_ALL_CHATS = GROUPS | CHANNELS | PRIVATE;
        static final int DIALOG_FILTER_FLAG_GROUPS = GROUPS, DIALOG_FILTER_FLAG_CHANNELS = CHANNELS;
        static final int DIALOG_FILTER_FLAG_EXCLUDE_MUTED = MUTED, DIALOG_FILTER_FLAG_EXCLUDE_READ = READ;
        static final int DIALOG_FILTER_FLAG_EXCLUDE_ARCHIVED = ARCHIVED;
        int getChat(long id) { return id == 1 ? GROUPS : CHANNELS; }
        static final class DialogFilter {
            int id, flags;
            final ArrayList<Long> alwaysShow = new ArrayList<>(), neverShow = new ArrayList<>();
            DialogFilter(int flags) { this.flags = flags; }
        }
    }

    // PRODUCTION METHODS

    static final class Theme {
        static final int key_actionBarTabLine = 1, key_wegram_folderSelectedBackground = 2;
        static final int profileLine = 3;
        static final int key_wegram_dialogListBackground = 4, key_wegram_settingsSecondaryText = 5;
        static final int key_windowBackgroundWhite = 6;
        static final int NATIVE_COLOR = 0xff13171e, CELADON_FILL = 0xffb6dfd0;
        static final int PREVIEW_FILL = 0xfffcebd9;
        static boolean celadon;

        interface ResourcesProvider {
            int getColor(int key);
            // PRODUCTION PROVIDER KEY PRESENCE
        }

        static boolean hasThemeKey(int key) {
            return celadon && key == key_wegram_folderSelectedBackground;
        }

        // PRODUCTION THEME KEY PRESENCE

        static final class Fallbacks {
            int get(int key, int otherwise) {
                return key == key_wegram_dialogListBackground ? key_windowBackgroundWhite : otherwise;
            }
        }
        static final Fallbacks fallbackKeys = new Fallbacks();
        // PRODUCTION OPTIONAL KEY FALLBACK

        static int getColor(int key, ResourcesProvider provider) {
            if (provider != null) return provider.getColor(resolveWegramFallbackKey(key, provider));
            return switch (key) {
                case key_actionBarTabLine -> NATIVE_COLOR;
                case key_wegram_folderSelectedBackground -> CELADON_FILL;
                case profileLine -> 0xff60777d;
                default -> throw new IllegalArgumentException("Unexpected color key " + key);
            };
        }

        static int multAlpha(int color, float alpha) {
            return (Math.round((color >>> 24) * alpha) << 24) | (color & 0x00ffffff);
        }
    }

    static final class ColorUtils {
        static int blendARGB(int from, int to, float fraction) {
            int result = 0;
            for (int shift = 0; shift < 32; shift += 8) {
                result |= ((int) (((from >>> shift) & 255) * (1 - fraction)
                        + ((to >>> shift) & 255) * fraction)) << shift;
            }
            return result;
        }
    }

    static final class FolderTabs {
        static final int NATIVE_SELECTOR_ALPHA = 38;
        int tabLineColorKey = Theme.key_actionBarTabLine, aTabLineColorKey = -1;
        float animationValue;
        boolean drawSelectorUnderTitles;
        int redraws;
        Theme.ResourcesProvider resourcesProvider;
        Colorable blurredBackgroundDrawable;
        Colorable unreadOnlyBanner;
        final Selector selectorDrawable = new Selector();
        final TabList listView = new TabList();

        interface Colorable {
            void updateColors();
        }

        static final class Selector {
            int color;
            void setColor(int color) { this.color = color; }
        }

        static final class TabList {
            int childRedraws;
            void invalidateViews() { childRedraws++; }
            void invalidate() {}
        }

        void updateLocalActionSelector() {}
        void invalidate() { redraws++; }

        // PRODUCTION TAB COLORS
    }

    static void check(boolean ok) {
        if (!ok) throw new AssertionError("Folder coverage test " + (checks + 1));
        checks++;
    }

    static int checks;

    public static void main(String[] args) {
        var controller = new MessagesController();
        var groupFilter = new MessagesController.DialogFilter(GROUPS);
        check(matchesNativeCategory(controller, groupFilter, GROUPS_TAB_ID));
        check(!matchesNativeCategory(controller, groupFilter, CHANNELS_TAB_ID));
        check(matchesNativeCategory(controller, new MessagesController.DialogFilter(CHANNELS), CHANNELS_TAB_ID));
        for (int restriction : new int[]{MUTED, READ, ARCHIVED, CHANNELS}) {
            var filtered = new MessagesController.DialogFilter(GROUPS | restriction);
            check(!matchesNativeCategory(controller, filtered, GROUPS_TAB_ID));
            check(containsGroups(controller, filtered));
        }
        groupFilter.alwaysShow.add(-1L);
        check(matchesNativeCategory(controller, groupFilter, GROUPS_TAB_ID));
        groupFilter.neverShow.add(-3L);
        check(!matchesNativeCategory(controller, groupFilter, GROUPS_TAB_ID));
        groupFilter.neverShow.clear();
        groupFilter.alwaysShow.add(-2L);
        check(!matchesNativeCategory(controller, groupFilter, GROUPS_TAB_ID));
        var explicit = new MessagesController.DialogFilter(0);
        explicit.alwaysShow.add(-1L);
        check(!matchesNativeCategory(controller, explicit, GROUPS_TAB_ID));
        check(containsGroups(controller, explicit));
        check(!isVisible(1, GROUPS_TAB_ID, false));
        check(!isVisible(0, GROUPS_TAB_ID, true));
        check(isVisible(0, GROUPS_TAB_ID, false));
        removed.add(key(GROUPS_TAB_ID, "covered_by_native"));
        check(isVisible(0, GROUPS_TAB_ID, false));
        removed.add(key(GROUPS_TAB_ID, "removed"));
        check(!isVisible(0, GROUPS_TAB_ID, false));
        check(isVisible(0, CHANNELS_TAB_ID, false));
        var filters = new ArrayList<MessagesController.DialogFilter>();
        groupFilter.id = 30;
        filters.add(groupFilter);
        filters.add(new MessagesController.DialogFilter(0));
        check(chatFolderIndex(filters, 0) == 1);
        check(chatFolderIndex(filters, 30) == 0);
        check(chatFolderIndex(filters, 31) == -1);
        FolderTabs tabs = new FolderTabs();
        tabs.updateColors();
        check(tabs.selectorDrawable.color == 0x2613171e && !tabs.drawSelectorUnderTitles);
        Theme.celadon = true;
        tabs.updateColors();
        check(tabs.selectorDrawable.color == Theme.CELADON_FILL && tabs.drawSelectorUnderTitles);
        tabs.aTabLineColorKey = Theme.profileLine;
        tabs.animationValue = .5f;
        tabs.updateColors();
        check(tabs.selectorDrawable.color == 0x928baba6);
        tabs.resourcesProvider = key -> Theme.getColor(key, null);
        tabs.aTabLineColorKey = -1;
        tabs.updateColors();
        check(tabs.selectorDrawable.color == 0x2613171e && !tabs.drawSelectorUnderTitles);
        tabs.resourcesProvider = null;
        Theme.celadon = false;
        tabs.updateColors();
        check(tabs.selectorDrawable.color == 0x2613171e && !tabs.drawSelectorUnderTitles);
        tabs.resourcesProvider = new Theme.ResourcesProvider() {
            @Override public int getColor(int key) {
                return key == Theme.key_wegram_folderSelectedBackground ? Theme.PREVIEW_FILL : Theme.getColor(key, null);
            }
            @Override public boolean hasThemeKey(int key) {
                return key == Theme.key_wegram_folderSelectedBackground;
            }
        };
        tabs.updateColors();
        check(tabs.selectorDrawable.color == Theme.PREVIEW_FILL && tabs.drawSelectorUnderTitles);
        Theme.celadon = true;
        tabs.updateColors();
        check(tabs.selectorDrawable.color == Theme.PREVIEW_FILL && tabs.drawSelectorUnderTitles);
        check(tabs.listView.childRedraws == 7 && tabs.redraws == 7);
        Theme.ResourcesProvider officialPanel = key -> key == Theme.key_windowBackgroundWhite
                ? Theme.NATIVE_COLOR : Theme.CELADON_FILL;
        check(Theme.getColor(Theme.key_wegram_dialogListBackground, officialPanel) == Theme.NATIVE_COLOR);
        Theme.ResourcesProvider explicitPalette = new Theme.ResourcesProvider() {
            @Override public int getColor(int key) {
                return key == Theme.key_wegram_dialogListBackground ? Theme.PREVIEW_FILL : Theme.NATIVE_COLOR;
            }
            @Override public boolean hasThemeKey(int key) { return key == Theme.key_wegram_dialogListBackground; }
        };
        check(Theme.getColor(Theme.key_wegram_dialogListBackground, explicitPalette) == Theme.PREVIEW_FILL);
        System.out.println("PASS " + checks + " production folder visibility, coverage, and live theme assertions.");
    }
}
"""


def method(source, marker):
    start = source.index(marker)
    end = source.index("{", start) + 1
    depth = 1
    while depth:
        depth += (source[end] == "{") - (source[end] == "}")
        end += 1
    return source[start:end]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--jdk", type=Path, required=True)
    args = parser.parse_args()
    ui = args.source / "TMessagesProj/src/main/java/org/telegram/ui"
    dialogs = (ui / "DialogsActivity.java").read_text(encoding="utf-8")
    contacts = (ui / "ContactsActivity.java").read_text(encoding="utf-8")
    folder_tabs = (ui / "Components/FilterTabsView.java").read_text(encoding="utf-8")
    theme = (ui / "ActionBar/Theme.java").read_text(encoding="utf-8")
    settings = (ui / "WegramSettingsActivity.java").read_text(encoding="utf-8")
    defaults = (ui / "WegramDefaultFolders.java").read_text(encoding="utf-8")
    for retired in ("HIDE_ALL_TAB", "HIDE_ALL_CHAT_TAB", "HIDE_CUSTOM_CHAT_TABS", "HIDE_FOLDER_TABS",
                    "showHiddenChatFolders", "applyChatTabVisibility", "WgHideAllTab", "WgHideFolderTabs"):
        assert retired not in dialogs and retired not in settings
    refresh = method(dialogs, "private void updateFilterTabs(")
    assert "if (isMainAccountChatList() || filters.size() > 1" in refresh
    assert "if (filters.isEmpty()) filterTabsView.addTab(0, 0, getString(R.string.FilterAllChats)" in refresh
    assert "addLocalDefaultFolderTabs(localFolders)" in refresh
    assert ".addIf(allChatsTab, R.drawable.msg_delete, WegramUi.text(context, R.string.WgClearDeletedAccounts)" in dialogs
    assert "WegramDefaultFolders.containsGroups" in dialogs
    assert "contactFolderTabs.updateColors();" in method(contacts, "private void applyThemeColorsHook()")
    checks = [method(dialogs, "private static int chatFolderIndex(")]
    checks.extend(method(defaults, marker) for marker in (
        "static boolean matchesNativeCategory(", "static boolean containsGroups(", "static boolean isVisible("))
    color_checks = (method(folder_tabs, marker) for marker in (
        "private int selectorColor(", "private void setSelectorTint(",
        "public void updateColors(", "private void refreshTabColors("))
    with tempfile.TemporaryDirectory() as path:
        source = Path(path) / "ChatTabsTest.java"
        harness = HARNESS.replace("// PRODUCTION METHODS", "\n".join(checks))
        harness = harness.replace("// PRODUCTION PROVIDER KEY PRESENCE", method(theme, "default boolean hasThemeKey("))
        harness = harness.replace("// PRODUCTION THEME KEY PRESENCE",
                                  method(theme, "public static boolean hasThemeKey(int key,").replace("@Nullable ", ""))
        harness = harness.replace("// PRODUCTION OPTIONAL KEY FALLBACK",
                                  method(theme, "private static int resolveWegramFallbackKey("))
        source.write_text(harness.replace("// PRODUCTION TAB COLORS", "\n".join(color_checks)), encoding="utf-8")
        subprocess.run([str(args.jdk / "bin/javac"), "-encoding", "UTF-8", "-d", path, str(source)], check=True)
        subprocess.run([str(args.jdk / "bin/java"), "-cp", path, "ChatTabsTest"], check=True)


if __name__ == "__main__":
    main()
