"""Exercise managed-folder preferences and native sort projections on a host JVM."""

import argparse
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
JAVA = ROOT / "TMessagesProj/src/main/java/org/telegram"

PREFERENCE_TEST = r"""
package org.telegram.messenger;

import android.content.SharedPreferences;
import java.util.HashMap;
import java.util.Map;

class WegramLocal {
    static long[] owners = {101, 202, 0};
    private static final Map<String, SharedPreferences> storage = new HashMap<>();
    static long owner(int account) { return owners[account]; }
    static SharedPreferences settings(String name, long user) {
        return storage.computeIfAbsent(name + user, id -> new SharedPreferences());
    }
}

class UserConfig {
    private static UserConfig[] instances = {new UserConfig(), new UserConfig(), new UserConfig()};
    boolean premium;
    static UserConfig getInstance(int account) { return instances[account]; }
    boolean isPremium() { return premium; }
}

class NotificationCenter {
    static final int wegramManagedFolderVisibilityChanged = 1;
    static int lastAccount = -1, calls;
    static NotificationCenter getInstance(int account) {
        lastAccount = account;
        return new NotificationCenter();
    }
    void postNotificationName(int id) {
        if (id != wegramManagedFolderVisibilityChanged) throw new AssertionError("wrong event");
        calls++;
    }
}

class FileLog {
    static int errors;
    static void e(String message) { errors++; }
}

public class PrefTest {
    private static int checks;
    private static void check(boolean ok) {
        if (!ok) throw new AssertionError("preference check " + (checks + 1));
        checks++;
    }
    public static void main(String[] args) {
        SharedPreferences accountA = WegramLocal.settings("managed_folder", 101);
        SharedPreferences accountB = WegramLocal.settings("managed_folder", 202);
        SharedPreferences noAccount = WegramLocal.settings("managed_folder", 0);
        check(!ManagedFolderPrefs.isVisible(0) && !ManagedFolderPrefs.isVisible(1) && !ManagedFolderPrefs.isVisible(2));
        check(!accountA.contains("visible") && !accountB.contains("visible") && !noAccount.contains("visible"));
        check(ManagedFolderPrefs.getPosition(0, 4) == 4);
        ManagedFolderPrefs.setVisible(0, false);
        check(accountA.contains("visible") && !accountA.getBoolean("visible", true));
        check(accountA.successfulCommits == 1 && NotificationCenter.calls == 0);
        ManagedFolderPrefs.setVisible(0, true);
        check(ManagedFolderPrefs.isVisible(0) && !ManagedFolderPrefs.isVisible(1));
        check(NotificationCenter.lastAccount == 0 && NotificationCenter.calls == 1);
        ManagedFolderPrefs.setVisible(0, true);
        check(NotificationCenter.calls == 1);
        ManagedFolderPrefs.setPosition(0, 2);
        check(ManagedFolderPrefs.getPosition(0, 4) == 2 && ManagedFolderPrefs.getPosition(1, 4) == 4);
        check(ManagedFolderPrefs.getPosition(0, 1) == 1 && ManagedFolderPrefs.getPosition(0, 4) == 2);
        ManagedFolderPrefs.setVisible(0, false);
        check(!ManagedFolderPrefs.isVisible(0) && NotificationCenter.calls == 2);
        check(accountA.contains("visible") && !accountA.getBoolean("visible", true));
        WegramLocal.owners[0] = 303;
        check(!ManagedFolderPrefs.isVisible(0));
        WegramLocal.owners[0] = 101;
        check(!ManagedFolderPrefs.isVisible(0) && accountA.contains("visible"));
        ManagedFolderPrefs.setVisible(1, true);
        check(!ManagedFolderPrefs.isVisible(0) && ManagedFolderPrefs.isVisible(1));
        check(NotificationCenter.lastAccount == 1 && NotificationCenter.calls == 3);
        ManagedFolderPrefs.setVisible(0, true);
        check(ManagedFolderPrefs.getPosition(0, 4) == 2);
        WegramLocal.owners[0] = 303;
        check(!ManagedFolderPrefs.isVisible(0) && ManagedFolderPrefs.getPosition(0, 4) == 4);
        WegramLocal.owners[0] = 101;
        check(ManagedFolderPrefs.isVisible(0) && ManagedFolderPrefs.getPosition(0, 4) == 2);
        ManagedFolderPrefs.setVisible(2, true);
        ManagedFolderPrefs.setPosition(2, 0);
        check(!ManagedFolderPrefs.isVisible(2) && NotificationCenter.calls == 4);
        check(!noAccount.contains("visible") && !noAccount.contains("position"));
        accountA.failNextCommit = true;
        ManagedFolderPrefs.setVisible(0, false);
        check(ManagedFolderPrefs.isVisible(0) && NotificationCenter.calls == 4 && FileLog.errors == 1);
        WegramLocal.owners[0] = 303;
        SharedPreferences freshAccount = WegramLocal.settings("managed_folder", 303);
        freshAccount.failNextCommit = true;
        ManagedFolderPrefs.setVisible(0, false);
        check(!freshAccount.contains("visible") && !ManagedFolderPrefs.isVisible(0) && FileLog.errors == 2);
        WegramLocal.owners[0] = 101;
        accountA.edit().putBoolean("visible", false).apply(); // r6-r8 on-disk boolean
        check(!ManagedFolderPrefs.isVisible(0) && ManagedFolderPrefs.isVisible(1));
        accountA.edit().putBoolean("visible", true).apply();
        check(ManagedFolderPrefs.isVisible(0));
        ManagedFolderPrefs.setPosition(0, 0);
        check(ManagedFolderPrefs.getPosition(0, 3) == 1);
        UserConfig.getInstance(0).premium = true;
        check(ManagedFolderPrefs.getPosition(0, 3) == 0);
        check(ManagedFolderPrefs.getPosition(0, 0) == 0);
        System.out.println("PASS " + checks + " preference assertions");
    }
}
"""

SHARED_PREFERENCES = r"""
package android.content;
import java.util.HashMap;
import java.util.Map;
import java.util.Set;
import java.util.HashSet;

public class SharedPreferences {
    private final Map<String, Object> values = new HashMap<>();
    public int successfulCommits;
    public boolean failNextCommit;
    public boolean contains(String key) { return values.containsKey(key); }
    public boolean getBoolean(String key, boolean fallback) { return (Boolean) values.getOrDefault(key, fallback); }
    public int getInt(String key, int fallback) { return (Integer) values.getOrDefault(key, fallback); }
    public Editor edit() { return new Editor(); }
    public class Editor {
        private final Map<String, Object> updated = new HashMap<>();
        private final Set<String> removed = new HashSet<>();
        public Editor putBoolean(String key, boolean value) { updated.put(key, value); return this; }
        public Editor putInt(String key, int value) { updated.put(key, value); return this; }
        public Editor remove(String key) { removed.add(key); return this; }
        public void apply() {
            removed.forEach(values::remove);
            values.putAll(updated);
        }
        public boolean commit() {
            apply(); // Android reflects a commit in memory even if the disk write fails.
            if (failNextCommit) {
                failNextCommit = false;
                return false;
            }
            successfulCommits++;
            return true;
        }
    }
}
"""

SORT_TEST = r"""
import java.util.*;

public class SortTest {
    private static final int ACTION = Integer.MAX_VALUE;
    private static final int UNREPLIED = ACTION - 3;
    private static final int TAB_PADDING_WIDTH = 0;
    private final int currentAccount = 2;
    private final ArrayList<Tab> tabs = new ArrayList<>();
    private Tab actionTab;
    private boolean hasLocalFolderTabs;
    private final SparseIntArray positionToId = new SparseIntArray(), positionToStableId = new SparseIntArray(),
        idToPosition = new SparseIntArray();
    private int currentPosition, previousPosition, selectedTabId, previousId, allTabsWidth;
    private int lastActionPosition = -1, movesStarted;
    private int localMoves, lastUnrepliedPosition;
    private boolean isEditing, editingForwardAnimation, orderChanged;
    private final ListView listView = new ListView();
    private final Object itemAnimator = new Object();
    private final Adapter adapter = new Adapter();
    private final Delegate delegate = new Delegate();

    private static class SparseIntArray {
        private final Map<Integer, Integer> values = new HashMap<>();
        int get(int key) { return get(key, 0); }
        int get(int key, int fallback) { return values.getOrDefault(key, fallback); }
        void put(int key, int value) { values.put(key, value); }
        void clear() { values.clear(); }
    }

    private static class Tab {
        int id, counter;
        Runnable action;
        boolean localFolder;
        final CharSequence title;
        Tab(int id, CharSequence title, boolean noanimate) { this.id = id; this.title = title; }
        int getWidth(boolean count) { return 1; }
        // TAB_FUNCTIONS
    }

    private static class MessagesController {
        private static final MessagesController instance = new MessagesController();
        private final ArrayList<DialogFilter> filters = new ArrayList<>();
        static MessagesController getInstance(int account) {
            if (account != 2) throw new AssertionError("wrong filter account");
            return instance;
        }
        ArrayList<DialogFilter> getDialogFilters() { return filters; }
        void lockFiltersInternal() {}
        static class DialogFilter {
            int id, order;
            DialogFilter(int id, int order) { this.id = id; this.order = order; }
            boolean isDefault() { return id == 0; }
        }
    }

    private static class TLRPC {
        static class TL_messages_updateDialogFiltersOrder { final List<Integer> order = new ArrayList<>(); }
    }

    private static class ConnectionsManager {
        static ConnectionsManager getInstance(int account) {
            if (account != 2) throw new AssertionError("wrong request account");
            return new ConnectionsManager();
        }
        static List<Integer> transmittedOrder;
        void sendRequest(TLRPC.TL_messages_updateDialogFiltersOrder request, java.util.function.BiConsumer<Object,Object> callback) {
            transmittedOrder = request.order;
        }
    }

    private static class MessagesStorage {
        static MessagesStorage getInstance(int account) {
            if (account != 2) throw new AssertionError("wrong storage account");
            return new MessagesStorage();
        }
        static int writes;
        void saveDialogFiltersOrder() { writes++; }
    }

    private class Delegate {
        int selectedPage = 1;
        void onPageReorder(int from, int to) {
            if (selectedPage == from) selectedPage = to;
            else if (selectedPage == to) selectedPage = from;
        }
        void onActionTabMoved(int position) { lastActionPosition = position; }
        void onLocalFolderTabsMoved() {
            localMoves++;
            lastUnrepliedPosition = getTabPosition(UNREPLIED);
        }
    }

    private static class ListView {
        void setItemAnimator(Object o) {}
        void invalidateViews() {}
        void invalidate() {}
    }

    private Tab findDefaultTab() {
        for (int i = 0; i < tabs.size(); i++) {
            if (positionToStableId.get(i) == 0) return tabs.get(i);
        }
        return null;
    }
    private void updateTabsWidths() {}
    private void invalidate() {}
    private static int dp(int value) { return value; }
    private CharSequence text(String title, Object entities) { return title; }

    // VIEW_FUNCTIONS

    private class Adapter {
        void notifyItemMoved(int from, int to) { movesStarted++; }
        void notifyDataSetChanged() {}

        // ADAPTER_FUNCTIONS
    }

    private static int checks;
    private static void check(boolean ok) {
        if (!ok) throw new AssertionError("sorting check " + (checks + 1));
        checks++;
    }

    private SortTest(int... ids) {
        ArrayList<MessagesController.DialogFilter> folders = MessagesController.getInstance(currentAccount).getDialogFilters();
        folders.clear();
        for (int i = 0; i < ids.length; i++) {
            tabs.add(new Tab(i, "tab", false));
            folders.add(new MessagesController.DialogFilter(ids[i], i));
            positionToStableId.put(i, ids[i] == 0 ? 0 : ids[i] + 1000);
        }
        selectedTabId = currentPosition = 1;
        previousId = previousPosition = 0;
        indexTabs();
    }

    private List<Integer> visualIds() {
        List<Integer> ids = new ArrayList<>();
        for (int i = 0; i < tabs.size(); i++) ids.add(positionToStableId.get(i));
        return ids;
    }

    public static void main(String[] args) {
        SortTest view = new SortTest(0, 31, 32, 33);
        view.addActionTab(1, ACTION, "managed", () -> {});
        check(view.visualIds().equals(Arrays.asList(0, ACTION, 1031, 1032, 1033)));
        check(view.currentPosition == 2 && view.selectedTabId == 1 && view.getStableId(1) == 1031);
        check(view.getNextPageId(false) == 0 && view.getNextPageId(true) == 2);
        view.adapter.swapElements(1, 4);
        check(view.visualIds().equals(Arrays.asList(0, 1031, 1032, 1033, ACTION)));
        check(view.lastActionPosition == 4 && view.movesStarted == 1 && !view.orderChanged);
        check(view.currentPosition == 1 && view.selectedTabId == 1 && view.getTabPosition(ACTION) == 4);
        view.setIsEditing(false);
        check(ConnectionsManager.transmittedOrder == null && MessagesStorage.writes == 0);
        view.adapter.swapElements(4, 2);
        check(view.visualIds().equals(Arrays.asList(0, 1031, ACTION, 1032, 1033)));
        check(view.lastActionPosition == 2 && !view.orderChanged);
        view.adapter.swapElements(1, 4);
        check(view.visualIds().equals(Arrays.asList(0, ACTION, 1032, 1033, 1031)));
        check(view.lastActionPosition == 1 && view.orderChanged);
        check(view.currentPosition == 4 && view.selectedTabId == 3 && view.delegate.selectedPage == 3);
        check(view.getTabPosition(3) == 4 && view.getStableId(3) == 1031 && view.getFirstTabId() == 0);
        check(view.getNextPageId(true) == -1);
        view.setIsEditing(false);
        check(ConnectionsManager.transmittedOrder.equals(Arrays.asList(0, 32, 33, 31)) && MessagesStorage.writes == 1);
        view.adapter.swapElements(1, 0);
        check(view.getFirstTabId() == 0 && view.getTabPosition(0) == 1);
        view.adapter.moveElementToStart(1);
        check(view.getTabPosition(0) == 0 && view.getTabPosition(ACTION) == 1 && view.lastActionPosition == 1);
        check(!view.orderChanged);
        view.adapter.swapElements(4, 2);
        view.setIsEditing(false);
        check(ConnectionsManager.transmittedOrder.equals(Arrays.asList(0, 31, 32, 33)) && MessagesStorage.writes == 2);
        view = new SortTest(0, 31, 32);
        view.adapter.swapElements(1, 2);
        view.setIsEditing(false);
        check(ConnectionsManager.transmittedOrder.equals(Arrays.asList(0, 32, 31)) && MessagesStorage.writes == 3);
        check(view.getTabPosition(2) == 2 && view.delegate.selectedPage == 2 && view.getStableId(2) == 1031);
        view = new SortTest(31, 0, 32, 33);
        view.tabs.remove(1);
        view.positionToStableId.put(1, 1032);
        view.positionToStableId.put(2, 1033);
        view.currentPosition = -1;
        view.indexTabs();
        check(view.getNextPageId(true) == -1 && view.getTabPosition(1) == -1);
        view.adapter.swapElements(0, 2);
        check(view.visualIds().equals(Arrays.asList(1032, 1033, 1031)));
        view.setIsEditing(false);
        check(ConnectionsManager.transmittedOrder.equals(Arrays.asList(32, 0, 33, 31)));

        view = new SortTest(0, 31, 32);
        view.addLocalFolderTab(1, UNREPLIED, "Pending Replies", 7);
        view.addActionTab(2, ACTION, "managed", () -> {});
        check(view.visualIds().equals(Arrays.asList(0, UNREPLIED, ACTION, 1031, 1032)));
        check(view.getNextPageId(false) == UNREPLIED && view.getNextPageId(true) == 2);
        Tab pending = view.tabs.get(view.getTabPosition(UNREPLIED));
        check(pending.isLocalFolder() && !pending.isActionTab() && pending.counter == 7 && pending.title.equals("Pending Replies"));
        view.currentPosition = view.getTabPosition(UNREPLIED);
        view.selectedTabId = UNREPLIED;
        List<Integer> previousRequest = ConnectionsManager.transmittedOrder;
        int previousWrites = MessagesStorage.writes;
        view.adapter.swapElements(view.currentPosition, 4);
        check(view.visualIds().equals(Arrays.asList(0, ACTION, 1031, 1032, UNREPLIED)));
        check(view.currentPosition == 4 && view.selectedTabId == UNREPLIED && view.getStableId(UNREPLIED) == UNREPLIED);
        check(view.localMoves == 1 && view.lastUnrepliedPosition == 4);
        check(view.lastActionPosition == 1 && !view.orderChanged);
        view.setIsEditing(false);
        check(ConnectionsManager.transmittedOrder == previousRequest && MessagesStorage.writes == previousWrites);
        view.adapter.swapElements(4, 3);
        check(view.visualIds().equals(Arrays.asList(0, ACTION, 1031, UNREPLIED, 1032)));
        view.adapter.swapElements(2, 4);
        check(view.visualIds().equals(Arrays.asList(0, ACTION, UNREPLIED, 1032, 1031)));
        check(view.localMoves == 3 && view.lastUnrepliedPosition == 2 && view.orderChanged);
        view.setIsEditing(false);
        check(ConnectionsManager.transmittedOrder.equals(Arrays.asList(0, 32, 31)));
        check(MessagesStorage.writes == previousWrites + 1);
        view.adapter.swapElements(view.getTabPosition(UNREPLIED), 0);
        view.adapter.moveElementToStart(view.getTabPosition(0));
        check(view.getTabPosition(0) == 0 && view.getTabPosition(UNREPLIED) == 1 && !view.orderChanged);
        System.out.println("PASS " + checks + " sortable native folder strip assertions");
    }
}
"""


def snippet(text, name):
    start = text.index(name)
    i = text.index("{", start) + 1
    level = 1
    while level:
        level += (text[i] == "{") - (text[i] == "}")
        i += 1
    return text[start:i]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jdk", required=True, type=Path)
    args = parser.parse_args()
    tab_code = (JAVA / "ui/Components/FilterTabsView.java").read_text(encoding="utf-8")
    dialogs = (JAVA / "ui/DialogsActivity.java").read_text(encoding="utf-8")
    assert "ManagedFolderPrefs.setVisible(currentAccount, false)" in snippet(dialogs, "private void hideManagedFolder(")
    assert "ManagedFolderPrefs.isVisible(currentAccount)" in snippet(dialogs, "private boolean isManagedFolderVisible(")
    assert "NotificationCenter.wegramManagedFolderVisibilityChanged" in dialogs
    delete_action = snippet(dialogs, "public void onDeletePressed(")
    assert "WegramUnreplied.TAB_ID" in delete_action and "WegramUnrepliedStore.setVisible(" in delete_action
    assert "hideManagedFolder();" in delete_action and "WegramDefaultFolders" not in delete_action
    assert "id >= 0 && id < folders.size()" in delete_action
    assert "showDeleteAlert(folders.get(id))" in delete_action
    view_names = (
        "public int getStableId", "public int getTabPosition", "private int nextPagePosition",
        "public int getNextPageId", "public void addActionTab", "public void addLocalFolderTab",
        "private void insertSyntheticTab", "private void indexTabs",
        "public int getFirstTabId", "public void setIsEditing",
    )
    adapter_names = ("public void swapElements", "private void swapTabs", "public void moveElementToStart")
    sort_test = SORT_TEST.replace("// VIEW_FUNCTIONS", "\n".join(snippet(tab_code, name) for name in view_names))
    sort_test = sort_test.replace("// ADAPTER_FUNCTIONS", "\n".join(snippet(tab_code, name) for name in adapter_names))
    sort_test = sort_test.replace("// TAB_FUNCTIONS", "\n".join(snippet(tab_code, name) for name in
                                  ("public boolean isLocalFolder", "public boolean isActionTab")))
    test_files = {
        "ManagedFolderPrefs.java": (JAVA / "messenger/ManagedFolderPrefs.java").read_text(encoding="utf-8"),
        "SharedPreferences.java": SHARED_PREFERENCES,
        "PrefTest.java": PREFERENCE_TEST,
        "SortTest.java": sort_test,
    }
    with tempfile.TemporaryDirectory() as name:
        directory = Path(name)
        for file, content in test_files.items():
            (directory / file).write_text(content, encoding="utf-8")
        subprocess.run([str(args.jdk / "bin/javac"), "-d", name, *map(str, directory.glob("*.java"))], check=True)
        for harness in ("org.telegram.messenger.PrefTest", "SortTest"):
            subprocess.run([str(args.jdk / "bin/java"), "-cp", name, harness], check=True)


if __name__ == "__main__":
    main()

