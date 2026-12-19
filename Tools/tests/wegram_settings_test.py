#!/usr/bin/env python3
"""Exercise WE settings preferences and notification scope on the host JVM."""

import argparse
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
JAVA = ROOT / "TMessagesProj/src/main/java/org/telegram"

PREFS = """
package android.content;
import java.util.*;
public class SharedPreferences {
    final Map<String,Object> values = new HashMap<>();
    public int getInt(String key,int defaultValue) { return (Integer)values.getOrDefault(key, defaultValue); }
    public String getString(String key,String defaultValue) { return (String)values.getOrDefault(key, defaultValue); }
    public boolean getBoolean(String key,boolean def) { return (Boolean)values.getOrDefault(key, def); }
    public boolean contains(String key) { return values.containsKey(key); }
    public Map<String,Object> getAll() { return new HashMap<>(values); }
    private boolean failNextCommit;
    public void failNextCommit() { failNextCommit = true; }
    public Editor edit() { return new Editor(); }
    public class Editor {
        public Editor putInt(String key,int v) { values.put(key,v); return this; }
        public Editor putString(String key,String v) { values.put(key,v); return this; }
        public Editor putBoolean(String key,boolean v) { values.put(key,v); return this; }
        public Editor remove(String key) { values.remove(key); return this; }
        public Editor clear() { values.clear(); return this; }
        public boolean commit() {
            boolean committed = !failNextCommit;
            failNextCommit = false;
            return committed;
        }
        public void apply() {}
    }
}
"""
HARNESS = """
package org.telegram.ui;
import java.util.*;
import org.telegram.messenger.*;
public class Harness {
    static class View {
        static final int VISIBLE = 0;
        Object parent;
        int visibility;
        Object getParent() { return parent; }
        int getVisibility() { return visibility; }
        Object getLayoutParams() { return new LinearLayout.LayoutParams(); }
    }
    static class ActionBarMenuSubItem extends View {}
    static class LinearLayout {
        static class LayoutParams {}
        final ArrayList<View> rows = new ArrayList<>();
        int getChildCount() { return rows.size(); }
        View getChildAt(int index) { return rows.get(index); }
        void removeViewAt(int index) { rows.remove(index).parent = null; }
        void addView(View row, LayoutParams ignored) { rows.add(row); row.parent = this; }
    }
    static void testMenu(boolean useLocalMenu, boolean favorite) {
        LinearLayout popupLayout = new LinearLayout(), moreActions = new LinearLayout();
        ActionBarMenuSubItem main = new ActionBarMenuSubItem(), other = new ActionBarMenuSubItem();
        ActionBarMenuSubItem[] scrimPopupWindowItems = {main, other, null};
        main.visibility = favorite ? View.VISIBLE : 8;
        popupLayout.addView(main, null);
        View divider = new View();
        moreActions.addView(divider, null);
        moreActions.addView(other, null);
        /* FLATTEN */
        if (useLocalMenu && !favorite) {
            check(moreActions.rows.isEmpty() && popupLayout.rows.equals(Arrays.asList(main, divider, other)));
        } else {
            check(popupLayout.rows.size()==1 && moreActions.rows.equals(Arrays.asList(divider, other)));
        }
    }
    static int total;
    static void check(boolean value) {
        total++;
        if (!value) throw new AssertionError("Failed assertion " + total);
    }
    public static void main(String[] args) {
        testMenu(true, false);
        testMenu(true, true);
        testMenu(false, false);
        android.content.SharedPreferences menu = WegramLocal.settings("message_menu", 0);
        check(WegramMenu.mode() == WegramMenu.DEFAULT);
        check(WegramMenu.order().contains(ChatActivity.OPTION_FORWARD_NO_SOURCE));
        check(WegramMenu.order().containsAll(Arrays.asList(ChatActivity.OPTION_SAVE_TO_GALLERY, ChatActivity.OPTION_SAVE_TO_DOWNLOADS_OR_MUSIC,
                ChatActivity.OPTION_ADD_STICKER_TO_FAVORITES, ChatActivity.OPTION_ADD_TO_GIFS)));
        menu.edit().putInt("mode", 2).putString("order", "1,3,1,6,invalid").putString("label_3","Legacy Copy").apply();
        WegramMenu.scrubLegacyLabels();
        check("".equals(menu.getString("label_3", null)) && WegramMenu.catalog().contains(3));
        check(WegramMenu.order().equals(Arrays.asList(1,3,6)));
        WegramMenu.setMode(WegramMenu.PRESET);
        check(WegramMenu.mode() == WegramMenu.PRESET);
        WegramMenu.setMode(WegramMenu.CUSTOM);
        check(WegramMenu.order().equals(Arrays.asList(1,3,6)));
        WegramMenu.saveOrder(new ArrayList<>(Arrays.asList(6,3,1)));
        check(menu.getString("order", "").equals("6,3,1"));
        WegramMenu.saveOrder(new ArrayList<Integer>());
        check(WegramMenu.order().isEmpty());
        WegramMenu.restoreDefaults();
        check(WegramMenu.mode() == WegramMenu.DEFAULT && !menu.contains("order") && menu.contains("label_3"));
        ArrayList<Integer> actual = new ArrayList<>(Arrays.asList(1,9876,3));
        WegramMenu.arrange(new ArrayList<CharSequence>(Arrays.asList("one","future","three")), actual,
            new ArrayList<>(Arrays.asList(111,222,333)), new ArrayList<>(Arrays.asList(3)));
        check(actual.equals(Arrays.asList(3,1,9876)) && WegramMenu.catalog().contains(9876));
        check("".equals(menu.getString("label_9876", null)) && !"three".equals(menu.getString("label_3", null)));
        check(!WegramMenu.actionLabel(new android.content.Context(), 9876).contains("future"));
        WegramMenu.saveOrder(new ArrayList<>(Arrays.asList(ChatActivity.OPTION_COPY_PHONE_NUMBER,ChatActivity.OPTION_COPY,
                ChatActivity.OPTION_SAVE_TO_GALLERY2,ChatActivity.OPTION_SAVE_TO_GALLERY,ChatActivity.OPTION_SUGGESTION_EDIT_PRICE,ChatActivity.OPTION_EDIT_PRICE)));
        check(WegramMenu.order().equals(Arrays.asList(ChatActivity.OPTION_COPY,ChatActivity.OPTION_SAVE_TO_GALLERY,ChatActivity.OPTION_EDIT_PRICE)));
        actual = new ArrayList<>(Arrays.asList(ChatActivity.OPTION_SAVE_TO_GALLERY2,ChatActivity.OPTION_COPY_PHONE_NUMBER));
        WegramMenu.arrange(new ArrayList<CharSequence>(Arrays.asList("save","phone")), actual,
            new ArrayList<>(Arrays.asList(111,222)), WegramMenu.order());
        check(actual.equals(Arrays.asList(ChatActivity.OPTION_COPY_PHONE_NUMBER,ChatActivity.OPTION_SAVE_TO_GALLERY2)));
        check(!WegramMenu.catalog().contains(ChatActivity.OPTION_COPY_PHONE_NUMBER));
        android.content.SharedPreferences legacy = legacyNotifications();
        android.content.SharedPreferences scope = scopePreferences();
        legacy.edit().putBoolean("AllAccounts", false).apply();
        ApplicationLoader.applicationContext.getSharedPreferences("Notifications3", 0)
                .edit().putBoolean("AllAccounts", true).apply();
        ApplicationLoader.loadNotificationScope();
        check(!AccountNotificationScope.isAllAccounts());
        check(scope.contains("all_accounts") && !scope.getBoolean("all_accounts", true));
        check(scope.getBoolean("legacy_migrated", false));

        UserConfig.selectedAccount = 7;
        NotificationsController.refreshAccountNotificationScope();
        for (int i = 0; i < UserConfig.MAX_ACCOUNT_COUNT; i++) {
            check(AccountNotificationScope.allowsAccount(i) == (i == 7));
            check(NotificationsController.getInstance(i).visible == (i == 7));
        }

        // Slot zero logout/reset used to clear the device-wide mode with this file.
        legacy.edit().clear().commit();
        check(!legacy.contains("AllAccounts") && !AccountNotificationScope.isAllAccounts());
        legacy.edit().putBoolean("AllAccounts", true).apply();
        check(!AccountNotificationScope.isAllAccounts());

        UserConfig.selectedAccount = 0;
        NotificationsController.refreshAccountNotificationScope();
        check(!NotificationsController.getInstance(7).visible && NotificationsController.getInstance(0).visible);
        check(AccountNotificationScope.allowsAccount(0) && !AccountNotificationScope.allowsAccount(7));
        NotificationsController.setAccountNotificationScope(true);
        check(scope.getBoolean("all_accounts", false));
        for (int i = 0; i < UserConfig.MAX_ACCOUNT_COUNT; i++) {
            check(AccountNotificationScope.allowsAccount(i) && NotificationsController.getInstance(i).visible);
        }
        NotificationsController.setAccountNotificationScope(false);
        check(!scope.getBoolean("all_accounts", true));
        check(legacy.getBoolean("AllAccounts", false));
        check(NotificationsController.getInstance(0).visible && !NotificationsController.getInstance(7).visible);
        for (int selected = 0; selected < UserConfig.MAX_ACCOUNT_COUNT; selected++) {
            UserConfig.selectedAccount = selected;
            NotificationsController.refreshAccountNotificationScope();
            for (int i = 0; i < UserConfig.MAX_ACCOUNT_COUNT; i++) {
                check(AccountNotificationScope.allowsAccount(i) == (i == selected));
                check(NotificationsController.getInstance(i).visible == (i == selected));
            }
        }
        NotificationsController.setAccountNotificationScope(true);
        UserConfig.selectedAccount = 0;
        NotificationsController.refreshAccountNotificationScope();
        for (int i = 0; i < UserConfig.MAX_ACCOUNT_COUNT; i++) {
            check(AccountNotificationScope.allowsAccount(i) && NotificationsController.getInstance(i).visible);
        }

        // An explicit legacy true is a choice as well, regardless of matching the default.
        ApplicationLoader.applicationContext = new android.content.Context();
        legacyNotifications().edit().putBoolean("AllAccounts", true).apply();
        ApplicationLoader.loadNotificationScope();
        check(AccountNotificationScope.isAllAccounts());
        check(scopePreferences().contains("all_accounts") && scopePreferences().getBoolean("all_accounts", false));

        // A new store uses the native default until the user actually selects a value.
        ApplicationLoader.applicationContext = new android.content.Context();
        ApplicationLoader.applicationContext.getSharedPreferences("Notifications3", 0)
                .edit().putBoolean("AllAccounts", false).apply();
        ApplicationLoader.loadNotificationScope();
        check(AccountNotificationScope.isAllAccounts());
        check(!scopePreferences().contains("all_accounts"));
        NotificationsController.setAccountNotificationScope(true);
        check(scopePreferences().contains("all_accounts") && scopePreferences().getBoolean("all_accounts", false));

        // A present canonical selection takes precedence over any legacy value.
        ApplicationLoader.applicationContext = new android.content.Context();
        scopePreferences().edit().putBoolean("all_accounts", false).apply();
        legacyNotifications().edit().putBoolean("AllAccounts", true).apply();
        ApplicationLoader.loadNotificationScope();
        check(!AccountNotificationScope.isAllAccounts());

        // Simulate Android's commit-to-memory followed by disk-write failure.
        ApplicationLoader.applicationContext = new android.content.Context();
        legacyNotifications().edit().putBoolean("AllAccounts", false).apply();
        scope = scopePreferences();
        scope.failNextCommit();
        ApplicationLoader.loadNotificationScope();
        check(!scope.contains("all_accounts") && !scope.contains("legacy_migrated"));
        check(!AccountNotificationScope.isAllAccounts());
        legacyNotifications().edit().clear().commit();
        check(!AccountNotificationScope.isAllAccounts());
        ApplicationLoader.loadNotificationScope();
        check(scope.contains("all_accounts") && !scope.getBoolean("all_accounts", true));
        check(scope.getBoolean("legacy_migrated", false));

        scope.failNextCommit();
        NotificationsController.setAccountNotificationScope(true);
        check(!AccountNotificationScope.isAllAccounts() && !scope.getBoolean("all_accounts", true));
        check(scope.getBoolean("legacy_migrated", false));
        NotificationsController.setAccountNotificationScope(true);
        check(AccountNotificationScope.isAllAccounts() && scope.getBoolean("all_accounts", false));
        System.out.println("PASS " + total + " WE preference, legacy migration and notification scope assertions (Android APIs stubbed).");
    }

    static android.content.SharedPreferences scopePreferences() {
        return WegramLocal.settings("notification_scope", 0);
    }

    static android.content.SharedPreferences legacyNotifications() {
        return ApplicationLoader.applicationContext.getSharedPreferences("Notifications", 0);
    }
}
"""


def java_file(path):
    return (JAVA / path).read_text(encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jdk", required=True, type=Path)
    args = parser.parse_args()
    menu = java_file("ui/WegramMenu.java")
    chat = java_file("ui/ChatActivity.java")
    flatten_start = chat.index("if (useLocalMenu && moreActions.getChildCount() > 0)")
    flatten_stop = chat.index("if (useLocalMenu && moreActions.getChildCount() > 0)", flatten_start+1)
    notifications = java_file("messenger/NotificationsController.java")
    methods = notifications[notifications.index("    public static void setAccountNotificationScope("):
                            notifications.index("    private String getPopupSession()")]
    labels = sorted(set(re.findall(r"R\.string\.(\w+)", menu)))
    codes = re.findall(r"public (?:final static|static final) int (OPTION_\w+) = (\d+);", chat)
    stubs = {
        "android/content/SharedPreferences.java": PREFS,
        "android/content/Context.java": """package android.content;
            import java.util.HashMap;
            public class Context {
                public static final int MODE_PRIVATE = 0;
                private final HashMap<String, SharedPreferences> storage = new HashMap<>();
                public SharedPreferences getSharedPreferences(String name, int mode) {
                    return storage.computeIfAbsent(name, ignored -> new SharedPreferences());
                }
            }""",
        "android/text/TextUtils.java": "package android.text; public class TextUtils { public static String join(String a, Iterable<?> values) {"
                                       " java.util.StringJoiner joined = new java.util.StringJoiner(a); for(Object v:values) joined.add(v.toString()); return joined.toString(); }}",
        "org/telegram/ui/ChatActivity.java": "package org.telegram.ui; class ChatActivity {" +
        "".join(f"static final int {key}={value};" for key, value in codes) + "}",
        "org/telegram/ui/WegramUi.java": "package org.telegram.ui; class WegramUi { static String text(android.content.Context c,int id) { return \"Action %1$d\"; }}",
        "org/telegram/ui/WegramMenu.java": menu,
        "org/telegram/ui/Harness.java": HARNESS.replace("/* FLATTEN */", chat[flatten_start:flatten_stop]),
        "org/telegram/messenger/R.java": "package org.telegram.messenger; public class R { public static class string {" +
        "".join(f"public static final int {key}={index};" for index, key in enumerate(labels, 1)) + "}}",
        "org/telegram/messenger/LocaleController.java": "package org.telegram.messenger; public class LocaleController { public static String getString(int r){return Integer.toString(r);} }",
        "org/telegram/messenger/WegramLocal.java": """package org.telegram.messenger;
            public class WegramLocal {
                public static android.content.SharedPreferences settings(String name,long owner) {
                    if (owner != 0) throw new AssertionError("wrong preference owner");
                    return ApplicationLoader.applicationContext.getSharedPreferences("wegram_" + name + "_" + owner, 0);
                }
            }""",
        "org/telegram/messenger/ApplicationLoader.java": """package org.telegram.messenger;
            public class ApplicationLoader {
                public static android.content.Context applicationContext = new android.content.Context();
                public static void loadNotificationScope() { AccountNotificationScope.migrateLegacy(); }
            }""",
        "org/telegram/messenger/AccountNotificationScope.java": java_file("messenger/AccountNotificationScope.java"),
        "org/telegram/messenger/AndroidUtilities.java": """package org.telegram.messenger;
            public class AndroidUtilities {
                public static void executeOnUIThread(Runnable task) { task.run(); }
            }""",
        "org/telegram/messenger/NotificationCenter.java": """package org.telegram.messenger;
            public class NotificationCenter {
                static final int pushMessagesUpdated = 1;
                public static NotificationCenter getGlobalInstance() { return new NotificationCenter(); }
                public void postNotificationName(int event) {}
            }""",
        "org/telegram/messenger/UserConfig.java": "package org.telegram.messenger; public class UserConfig { public static final int MAX_ACCOUNT_COUNT = 30; public static int selectedAccount; }",
        "org/telegram/messenger/NotificationsController.java": """package org.telegram.messenger;
            public class NotificationsController {
                static final NotificationsController[] accounts = new NotificationsController[UserConfig.MAX_ACCOUNT_COUNT];
                static { for (int i = 0; i < accounts.length; i++) accounts[i] = new NotificationsController(); }
                public static NotificationsController getInstance(int i) { return accounts[i]; }
                public static NotificationsController getInstanceIfCreated(int i) { return accounts[i]; }
                final java.util.ArrayList<Object> popupMessages = new java.util.ArrayList<>();
                static final class Queue { void postRunnable(Runnable task) { task.run(); } }
                static final Queue notificationsQueue = new Queue();
                static void cancelPostedNotifications(int account) {}
                static int badgeSlot = -1;
                void updateBadge() { badgeSlot = java.util.Arrays.asList(accounts).indexOf(this); }
                static void setBadge(int count) { if (count == 0) badgeSlot = -1; }
                public boolean visible;
                public void showNotifications() { visible = true; }
                public void hideNotifications() { visible = false; }
            """ + methods + "}",
    }
    settings = java_file("ui/WegramSettingsActivity.java")
    assert not any(f"BotTarget.{bot}" in settings for bot in ("CHELP", "HUWEI", "CLONE_SUPPORT"))
    assert all(text in settings for text in ("ManagedFolderPrefs.setVisible(currentAccount", "wegramManagedFolderVisibilityChanged",
                                              "new WegramMessageMenuActivity(currentAccount)", "NotificationCenter.reloadInterface"))
    assert "AccountNotificationScope" not in settings
    # Both navigation and toggle rows should retain Telegram's own dimensions,
    # including on devices using a non-default system font scale.
    native_row = java_file("ui/SettingsActivity.java").split("class SettingCell extends", 1)[1]
    toggle = java_file("ui/Cells/TextCheckCell.java")
    rows = java_file("ui/WegramSettingsRows.java")
    assert "titleView.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 16)" in native_row
    assert "textView.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 16)" in toggle
    wrap = toggle.split("void enableWrappingSettingTitle()", 1)[1].split("private void", 1)[0]
    assert "setTextSize" not in wrap and "setSingleLine(false)" in wrap
    assert "setTextSize" not in rows and "enableWrappingSettingTitle()" in rows
    for page in ("WegramSettingsCell", "WegramInputEditMenuActivity", "WegramMessageMenuActivity",
                 "WegramQuickRepliesActivity", "WegramKeywordSettingsActivity", "WegramSyncActivity",
                 "WegramPrivateChatProtectionActivity", "WegramTestingUpdatesActivity"):
        source = java_file("ui/" + page + ".java")
        assert not re.search(r"\.setTextSize\(\s*\d|COMPLEX_UNIT_SP|scaledHint\(", source), page
    assert "label.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 16)" in java_file("ui/WegramSettingsCell.java")
    assert "value.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 13)" in java_file("ui/WegramSettingsCell.java")
    native = java_file("ui/NotificationsSettingsActivity.java")
    assert "NotificationsController.setAccountNotificationScope(!enabled)" in native
    assert "AccountNotificationScope.isAllAccounts()" in native
    assert "position == accountsAllRow ? AccountNotificationScope.isAllAccounts() : !enabled" in native
    assert re.search(r"MAX_ACCOUNT_COUNT\s*=\s*30\s*;", java_file("messenger/UserConfig.java"))
    assert re.search(r"MAX_BACKGROUND_CONNECTIONS\s*=\s*10\s*;", java_file("messenger/BackgroundConnectionPolicy.java"))
    assert "NotificationsController.refreshAccountNotificationScope();" in java_file("messenger/UserConfig.java")
    assert "AccountNotificationScope.migrateLegacy();" in java_file("messenger/SharedConfig.java")
    assert "AccountNotificationScope.allowsAccount(currentAccount)" in notifications
    assert "getInstanceIfCreated(account)" in methods
    assert "AccountNotificationScope.allowsAccount(account)" in methods
    assert "showNotificationsForAllAccounts" not in notifications
    popup_start = chat.index("final Runnable finishLangDetection")
    popup = chat[popup_start:chat.index("chatListView.stopScroll();", popup_start)]
    assert "onLangDetectionDone.getAndSet(null)" in popup, "Language timeout and completion should show the pending menu at most once"
    assert "AndroidUtilities.runOnUIThread(finishLangDetection, 250)" in popup, "An unattached menu item cannot time out its popup"
    assert "AndroidUtilities.cancelRunOnUIThread(finishLangDetection)" in popup, "Dismissing the popup should cancel its pending show"
    assert "scrimPopupWindow != menuWindow || selectedObject != menuMessage" in popup, "A stale language callback must not show a newer message menu"
    assert "menuAccount.getLocalDataSession(menuOwner) != menuSession" in popup, "Pending menu must stay within the original account session"
    with tempfile.TemporaryDirectory(prefix="wg-settings-") as tmp:
        root = Path(tmp)
        for relative, content in stubs.items():
            path = root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        subprocess.run([str(args.jdk / "bin/javac"), "-encoding", "UTF-8", "-d", str(root), *map(str, root.rglob("*.java"))], check=True)
        subprocess.run([str(args.jdk / "bin/java"), "-cp", str(root), "org.telegram.ui.Harness"], check=True)
    print("PASS WE page navigation, native settings sharing, and account-switch wiring in source.")


if __name__ == "__main__":
    main()
