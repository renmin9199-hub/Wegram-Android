#!/usr/bin/env python3
"""Run the production unread-first gate, refresh scheduler, and preference against host stubs."""

import argparse
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2] / "TMessagesProj/src/main/java/org/telegram"


def between(source, start, end):
    return source[source.index(start):source.index(end, source.index(start) + len(start))]


def write_files(output, files):
    for name, content in files.items():
        destination = output / name
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_text(content, encoding="utf-8")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jdk", required=True, type=Path)
    jdk = parser.parse_args().jdk
    dialogs = (ROOT / "ui/DialogsActivity.java").read_text(encoding="utf-8")
    adapter = (ROOT / "ui/Adapters/DialogsAdapter.java").read_text(encoding="utf-8")
    we = (ROOT / "ui/WegramSettingsActivity.java").read_text(encoding="utf-8")
    toggle = between(we, "case UNREAD_FIRST:", "case DISABLE_NEXT_CHANNEL:")
    assert "boolean enabled = !UnreadFirstSettings.isEnabled();" in toggle
    assert "UnreadFirstSettings.setEnabled(enabled);" in toggle
    assert "observersGroup.addGlobal(NotificationCenter.wegramUnreadFirstChanged);" in dialogs
    assert "getDialogsArray(currentAccount, dialogsType, folderId, dialogsListFrozen)" in adapter
    assert "if (!dialogsListFrozen) {" in adapter
    assert "ArrayList<TLRPC.Dialog> unreadOrder = projectUnreadFirst(array, false);" in adapter
    assert "filter.pinnedDialogs.indexOfKey(dialog.id) >= 0" in adapter
    assert "int fromIndex = indexOfDialog(dialogs, ((TLRPC.Dialog) from).id);" in adapter
    assert "int toIndex = indexOfDialog(dialogs, ((TLRPC.Dialog) to).id);" in adapter
    assert "layout.scrollToPositionWithOffset(i, anchor.offset)" in adapter
    assert "((DialogCell) view).getDialogId() == row.dialog.id" in adapter
    assert "if (!frozen) queueUnreadFirstRefresh();" in dialogs
    assert "if (newState == RecyclerView.SCROLL_STATE_IDLE) {\n                        queueUnreadFirstRefresh();" in dialogs
    assert "if (action == MotionEvent.ACTION_UP || action == MotionEvent.ACTION_CANCEL) {" in dialogs
    mentions = between(dialogs, "} else if (id == NotificationCenter.updateMentionsCount) {",
                       "} else if (id == NotificationCenter.dialogsNeedReload) {")
    mentions_body = mentions[mentions.index("{") + 1:]

    helpers = (
        "    private ViewPage[] viewPages;\n"
        + between(dialogs, "    private boolean unreadFirstRefreshPending;", "    public WegramGroupPositionFreeze.DisplayState")
        + between(dialogs, "    public boolean shouldDeferUnreadFirst(", "    public boolean isUnreadFirstListAtStart(")
        + between(dialogs, "    public void requestUnreadFirstRefresh()", "    private ActionBarMenuItem passcodeItem;")
    )
    harness = """
import java.util.*;
import android.content.SharedPreferences;
import org.telegram.messenger.*;
public class Harness {
    static final int DIALOGS_TYPE_DEFAULT = 0, DIALOGS_TYPE_FOLDER1 = 7, DIALOGS_TYPE_FOLDER2 = 8,
        DIALOGS_TYPE_USERS_ONLY = 4, DIALOGS_TYPE_GROUPS_ONLY = 6, DIALOGS_TYPE_CHANNELS_ONLY = 5;
    int initialDialogsType, communityId, folderId;
    boolean onlySelect, isPaused, isFinished, dialogsListFrozen, searching, searchIsShowed, startedTracking,
        tabsAnimationInProgress, inPreviewMode;
    String searchString;
    Parent parentLayout;
    Parent rightSlidingDialogContainer;
    boolean rightFragmentTransitionInProgress;
    Bar actionBar;
    static class Parent { boolean preview; boolean isInPreviewMode(){ return preview; } boolean hasFragment(){return preview;}
        boolean isPreviewOpenAnimationInProgress(){ return false; } }
    static class Bar { boolean active; boolean isActionModeShowed(){ return active; } }
    static class RecyclerView { static final int SCROLL_STATE_IDLE = 0; }
    static class RecyclerListView { int scroll; boolean computing; int getScrollState(){ return scroll; }
        boolean isComputingLayout(){ return computing; } }
    static class DialogsRecyclerView extends RecyclerListView { boolean unreadFirstTouch; }
    static class View { static final int VISIBLE = 0; }
    static class ViewPage {
        int visibility, updates, dialogsType;
        DialogsRecyclerView listView = new DialogsRecyclerView();
        int getVisibility(){return visibility;}
        void updateList(boolean animated){updates++;}
    }
    static class AndroidUtilities {
        static List<Runnable> queue = new ArrayList<>();
        static void runOnUIThread(Runnable work, int delay) { queue.add(work); }
        static void tick(){
            ArrayList<Runnable> run = new ArrayList<>(queue);
            queue.clear();
            for (Runnable work : run) work.run();
        }
    }
    static int assertions;
    static void check(boolean valid) {
        assertions++;
        if (!valid) throw new AssertionError("assertion " + assertions);
    }
""" + helpers + """
    int directRowUpdates;
    void updateVisibleRows(int mask) { directRowUpdates++; }
    void onMentionCount() {
""" + mentions_body + """
    }
    void verifyPreference() {
        check(UnreadFirstSettings.isEnabled());
        check(UnreadFirstSettings.isEnabled() && !WegramLocal.hasOverride());
        check(SharedPreferences.edits == 0 && SharedPreferences.applies == 0 && NotificationCenter.events == 0);
        UnreadFirstSettings.setEnabled(true);
        check(!WegramLocal.hasOverride() && SharedPreferences.edits == 0 && NotificationCenter.events == 0);

        // Open preferences as r11 would after upgrading a prior signed install.
        WegramLocal.openStoredValue(false);
        check(!UnreadFirstSettings.isEnabled() && WegramLocal.hasOverride());
        WegramLocal.reopen();
        check(!UnreadFirstSettings.isEnabled() && WegramLocal.hasOverride());
        WegramLocal.openStoredValue(true);
        check(UnreadFirstSettings.isEnabled() && WegramLocal.hasOverride());
        WegramLocal.reopen();
        check(UnreadFirstSettings.isEnabled() && WegramLocal.hasOverride());
        check(SharedPreferences.edits == 0 && SharedPreferences.applies == 0 && NotificationCenter.events == 0);

        WegramLocal.openStoredValue(null);
        UnreadFirstSettings.setEnabled(false);
        check(!UnreadFirstSettings.isEnabled() && WegramLocal.hasOverride() && NotificationCenter.events == 1);
        WegramLocal.reopen();
        check(!UnreadFirstSettings.isEnabled());
        UnreadFirstSettings.setEnabled(true);
        WegramLocal.reopen();
        check(UnreadFirstSettings.isEnabled() && WegramLocal.hasOverride() && NotificationCenter.events == 2);
        check(SharedPreferences.edits == 2 && SharedPreferences.applies == 2);
    }
    void verify() {
        verifyPreference();
        WegramLocal.openStoredValue(false);
        NotificationCenter.events = 0;
        ViewPage page = new ViewPage();
        viewPages = new ViewPage[]{page};
        check(!UnreadFirstSettings.isEnabled());
        onMentionCount();
        check(directRowUpdates == 0);
        check(AndroidUtilities.queue.isEmpty());
        UnreadFirstSettings.setEnabled(true);
        check(UnreadFirstSettings.isEnabled() && NotificationCenter.events == 1);
        UnreadFirstSettings.setEnabled(true);
        check(NotificationCenter.events == 1);
        onMentionCount();
        check(directRowUpdates == 0);
        // The native read/interface event may follow in the same batch.
        unreadStateChanged();
        requestUnreadFirstRefresh();
        check(AndroidUtilities.queue.size() == 1);
        page.listView.unreadFirstTouch = true;
        AndroidUtilities.tick();
        check(page.updates == 0 && unreadFirstRefreshPending);
        page.listView.unreadFirstTouch = false;
        page.listView.scroll = 2;
        queueUnreadFirstRefresh();
        AndroidUtilities.tick();
        check(page.updates == 0);
        page.listView.scroll = 0;
        actionBar = new Bar();
        actionBar.active = true;
        queueUnreadFirstRefresh();
        AndroidUtilities.tick();
        check(page.updates == 0);
        actionBar.active = false;
        dialogsListFrozen = true;
        queueUnreadFirstRefresh();
        AndroidUtilities.tick();
        check(page.updates == 0);
        dialogsListFrozen = false;
        queueUnreadFirstRefresh();
        AndroidUtilities.tick();
        check(page.updates == 1 && !unreadFirstRefreshPending);
        UnreadFirstSettings.setEnabled(false);
        check(!UnreadFirstSettings.isEnabled() && NotificationCenter.events == 2);
        requestUnreadFirstRefresh();
        AndroidUtilities.tick();
        check(page.updates == 2);
        folderId = 1;
        for(int type : new int[]{0,4,5,6,7,8}) check(supportsUnreadFirst(type));
        for(int type : new int[]{1,2,3,9,10,11,12,13,14,15,16}) check(!supportsUnreadFirst(type));
        onlySelect = true;
        check(!supportsUnreadFirst(0));
        onlySelect = false;
        searchString = "active search";
        check(!supportsUnreadFirst(0));
        searchString = null;
        communityId = 7;
        check(!supportsUnreadFirst(0));
        System.out.println("PASS " + assertions + " preferences, list scope, coalescing and interaction release assertions");
    }
    public static void main(String[] args) { new Harness().verify(); }
}
"""
    with tempfile.TemporaryDirectory() as temporary:
        out = Path(temporary)
        write_files(out, {
            "Harness.java": harness,
            "org/telegram/messenger/UnreadFirstSettings.java": (ROOT / "messenger/UnreadFirstSettings.java").read_text(encoding="utf-8"),
            "org/telegram/messenger/WegramLocal.java": """package org.telegram.messenger;
            public class WegramLocal {
                static android.content.SharedPreferences saved = new android.content.SharedPreferences(null);
                public static void openStoredValue(Boolean stored){saved = new android.content.SharedPreferences(stored);}
                public static void reopen(){openStoredValue(saved.persisted());}
                public static boolean hasOverride(){return saved.persisted() != null;}
                static android.content.SharedPreferences settings(String area, long owner){
                    if (!area.equals("unread_first") || owner != 0) throw new AssertionError();
                    return saved;
                }
            }""",
            "org/telegram/messenger/NotificationCenter.java": """package org.telegram.messenger;
            public class NotificationCenter {
                public static int events;
                public static final int wegramUnreadFirstChanged = 42;
                public static NotificationCenter getGlobalInstance(){ return new NotificationCenter(); }
                public void postNotificationName(int event){
                    if (event != 42) throw new AssertionError();
                    events++;
                }
            }""",
            "android/content/SharedPreferences.java": """package android.content;
            public class SharedPreferences {
                public static int edits, applies;
                private Boolean saved;
                public SharedPreferences(Boolean stored){saved = stored;}
                public Boolean persisted(){return saved;}
                private static void checkKey(String key){if (!key.equals("enabled")) throw new AssertionError(key);}
                public boolean getBoolean(String key, boolean otherwise){
                    checkKey(key);
                    return saved == null ? otherwise : saved;
                }
                public Editor edit(){edits++; return new Editor();}
                public class Editor {
                    boolean proposed;
                    public Editor putBoolean(String key, boolean enabled){
                        checkKey(key);
                        proposed = enabled;
                        return this;
                    }
                    public void apply(){applies++; saved = proposed;}
                }
            }""",
        })
        subprocess.run([str(jdk / "bin/javac"), "-encoding", "UTF-8", "-d", str(out), *map(str, out.rglob("*.java"))], check=True)
        subprocess.run([str(jdk / "bin/java"), "-cp", str(out), "Harness"], check=True)
    print("PASS source wiring for stable anchors, native pin lookup and frozen interaction release.")


if __name__ == "__main__":
    main()
