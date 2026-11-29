"""Test display-only folder tab projection and default fallback against production methods."""

import argparse
from pathlib import Path
import subprocess
import tempfile

JAVA = "TMessagesProj/src/main/java/org/telegram/ui/DialogsActivity.java"
HARNESS = r"""
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

public class ChatTabsTest {
    private static final int HIDE_ALL_CHAT_TAB = 1;
    private static final int HIDE_CUSTOM_CHAT_TABS = 2;
    private static final int MANAGED = Integer.MAX_VALUE;
    private int appliedChatTabVisibility, currentAccount, preferenceOwner = 101, counterRefreshes;
    private boolean openedHiddenAllFromFolderMenu, canShowFilterTabsView;
    private MessagesController.DialogFilter current;
    private final Tabs filterTabsView = new Tabs();
    private final ViewPage[] viewPages = {new ViewPage(), new ViewPage()};

    private static class MessagesController {
        static class DialogFilter {
            int id, localId;
            int unreadCount = 7;
            String name;
            boolean locked, title_noanimate;
            Object entities;
            DialogFilter(int id, boolean locked) {
                this.id = id;
                this.localId = 1000 + id;
                this.name = "Folder " + id;
                this.locked = locked;
            }
            boolean isDefault() { return id == 0; }
        }
    }

    private static class ManagedFolderPrefs {
        static int position = 2;
        static int getPosition(int account, int fullCount) { return Math.min(position, fullCount); }
    }

    private static class RecyclerView {
        static final int TOUCH_SLOP_DEFAULT = 0, TOUCH_SLOP_PAGING = 1;
        int slop;
        void setScrollingTouchSlop(int slop) { this.slop = slop; }
    }

    private static class ViewPage {
        RecyclerView listView = new RecyclerView();
    }

    private static class R {
        static class string { static int FilterAllChats; }
    }

    private static class Tabs {
        List<Integer> indices = new ArrayList<>();
        int page;
        boolean editing;
        void removeTabs() { indices.clear(); }
        void addTab(int id, int stableId, String title, Object entities, boolean still, boolean isDefault, boolean locked) { indices.add(id); }
        int getTabsCount() { return indices.size(); }
        void setPageTab(int page) { this.page = page; }
        void finishAddingTabs(boolean animated) {}
        boolean isEditing() { return editing; }
        void setIsEditing(boolean editing) { this.editing = editing; }
    }

    private String getString(int id) { return "All chats"; }
    private MessagesController.DialogFilter currentChatFolder() { return current; }
    private void selectChatFolderPage(List<MessagesController.DialogFilter> folders, int position) {
        current = position >= 0 && position < folders.size() ? folders.get(position) : null;
    }
    private void updateFilterTabsVisibility(boolean animated) {}
    private void showDoneItem(boolean show) {}
    private void addManagedFolderTab(int position) { filterTabsView.indices.add(position, MANAGED); }
    private void updateCounters(boolean animated) { counterRefreshes++; }
    private static int checks;

    // SOURCE

    private static MessagesController.DialogFilter folder(int id, boolean locked) {
        return new MessagesController.DialogFilter(id, locked);
    }

    private void expect(ArrayList<MessagesController.DialogFilter> folders, boolean managed, int flags,
            Integer currentFolder, boolean bar, Integer... expected) {
        applyChatTabVisibility(folders, managed, flags, false);
        check(filterTabsView.indices.equals(Arrays.asList(expected)));
        check(currentFolder == null ? current == null : current != null && current.id == currentFolder);
        check(canShowFilterTabsView == bar);
        check(viewPages[0].listView.slop == (bar ? RecyclerView.TOUCH_SLOP_PAGING : RecyclerView.TOUCH_SLOP_DEFAULT));
    }

    private static void check(boolean ok) {
        if (!ok) throw new AssertionError("tab policy check " + (checks + 1));
        checks++;
    }

    public static void main(String[] args) {
        ArrayList<MessagesController.DialogFilter> folders = new ArrayList<>(Arrays.asList(folder(31, false), folder(0, false), folder(22, false), folder(42, true)));
        ChatTabsTest test = new ChatTabsTest();

        test.current = folders.get(1);
        test.expect(folders, false, 0, 0, true, 0, 1, 2, 3);
        test.expect(folders, false, 1, 31, true, 0, 2, 3);
        test.current = folders.get(2);
        test.expect(folders, false, 1, 22, true, 0, 2, 3);
        test.expect(folders, false, 3, 22, false);
        test.expect(folders, true, 3, 22, true, MANAGED);

        test.openedHiddenAllFromFolderMenu = true;
        test.current = folders.get(1);
        test.expect(folders, true, 3, 0, true, MANAGED);
        test.expect(folders, true, 2, 0, true, 1, MANAGED);
        test.expect(folders, true, 1, 31, true, 0, MANAGED, 2, 3);
        test.expect(folders, true, 0, 31, true, 0, 1, MANAGED, 2, 3);
        check(folders.size() == 4 && folders.get(0).id == 31 && folders.get(1).id == 0 && folders.get(2).id == 22);

        test.current = folders.get(3);
        test.expect(folders, false, 1, 31, true, 0, 2, 3);
        test.current = folders.get(2);
        test.expect(new ArrayList<>(Arrays.asList(folders.get(1), folders.get(3))), false, 3, 0, true, 0);
        test.expect(new ArrayList<>(), false, 1, null, true, 0);
        test.expect(new ArrayList<>(), false, 2, null, false, 0);
        test.expect(new ArrayList<>(), false, 0, null, false, 0);
        test.expect(new ArrayList<>(), true, 3, null, true, 0, MANAGED);
        check(folders.get(2).unreadCount == 7 && folders.get(3).locked);
        System.out.println("PASS " + checks + " folder tab visibility/default/position assertions");
    }
}
"""


def snippet(text, start):
    first = text.index(start)
    i = text.index("{", first) + 1
    level = 1
    while level:
        level += (text[i] == "{") - (text[i] == "}")
        i += 1
    return text[first:i]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--jdk", type=Path, required=True)
    args = parser.parse_args()
    code = (args.source / JAVA).read_text(encoding="utf8")
    assert "wegramChatTabsPreferenceChanged" in code
    assert "selectChatFolderPage(filters, requested)" in snippet(code, "public void scrollToFolder(")
    assert "currentAccount == UserConfig.selectedAccount" in snippet(code, "private void showHiddenChatFolders(")
    methods = ["private static int chatFolderIndex(", "private static int firstUsableChatFolder(",
               "private static int chooseChatFolder(", "private void applyChatTabVisibility("]
    harness = HARNESS.replace("// SOURCE", "\n".join(snippet(code, method) for method in methods))
    with tempfile.TemporaryDirectory() as path:
        file = Path(path) / "ChatTabsTest.java"
        file.write_text(harness, encoding="utf-8")
        subprocess.run([str(args.jdk / "bin/javac"), "-d", path, str(file)], check=True)
        subprocess.run([str(args.jdk / "bin/java"), "-cp", path, "ChatTabsTest"], check=True)


if __name__ == "__main__":
    main()

