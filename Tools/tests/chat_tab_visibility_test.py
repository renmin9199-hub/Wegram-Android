"""Check that folder controls remain reachable and native filters only replace exact local categories."""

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
        System.out.println("PASS " + checks + " production folder category, coverage, and lookup assertions.");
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
    checks = [method(dialogs, "private static int chatFolderIndex(")]
    checks.extend(method(defaults, marker) for marker in (
        "static boolean matchesNativeCategory(", "static boolean containsGroups(", "static boolean isVisible("))
    with tempfile.TemporaryDirectory() as path:
        source = Path(path) / "ChatTabsTest.java"
        source.write_text(HARNESS.replace("// PRODUCTION METHODS", "\n".join(checks)), encoding="utf-8")
        subprocess.run([str(args.jdk / "bin/javac"), "-encoding", "UTF-8", "-d", path, str(source)], check=True)
        subprocess.run([str(args.jdk / "bin/java"), "-cp", path, "ChatTabsTest"], check=True)


if __name__ == "__main__":
    main()
