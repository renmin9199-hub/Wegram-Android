#!/usr/bin/env python3
"""Exercise native folder selection, pending-reply actions and swipe guards with production methods."""

import argparse
from pathlib import Path
import subprocess
import tempfile


MAIN = Path(__file__).resolve().parents[2] / "TMessagesProj/src/main"
JAVA = MAIN / "java/org/telegram"


def between(source, begin, end):
    start = source.index(begin)
    return source[start:source.index(end, start)]


def production():
    activity = (JAVA / "ui/DialogsActivity.java").read_text("utf-8")
    adapter = (JAVA / "ui/Adapters/DialogsAdapter.java").read_text("utf-8")
    cell = (JAVA / "ui/Cells/DialogCell.java").read_text("utf-8")
    settings = (JAVA / "ui/WegramSettingsActivity.java").read_text("utf-8")
    freeze = (JAVA / "messenger/WegramGroupPositionFreeze.java").read_text("utf-8")
    controller = (JAVA / "messenger/MessagesController.java").read_text("utf-8")
    archive = between(controller, "public int addDialogToFolder(ArrayList<Long> dialogIds", "TLRPC.TL_folders_editPeerFolders req")
    folder_action = between(controller[controller.index("private int addDialogToFolder(ArrayList<Long> dialogIds"):],
                            "TLRPC.Dialog dialog = dialogs_dict.get(dialogId);", "if (folderCreated == null)")
    move_filter = between(activity[activity.index("final boolean fromUnreplied = isUnrepliedPage();"):],
                          "copy.removeIf(", "if (copy.isEmpty()")
    assert "moveUnrepliedToFolder(copy, destination, owner, session)" in activity
    assert "moveUnrepliedToFolder(copy, 0, owner, session)" in activity
    ui = (between(activity, "private boolean isUnrepliedPage()", "private void updateUnrepliedAfterRead(")
          + between(activity, "private boolean canSwipeArchive()", "@Override")
          + between(adapter, "public int dialogsEmptyType()", "@Override")
          + between(adapter, "public void setDialogsType(int type)", "public void setAllowForwardAsStories(")
          + between(adapter, "private boolean freezeEligible(", "private ArrayList<TLRPC.Dialog> projectGroupPosition("))
    bind = between(adapter, "int fromDialogsEmptyType = lastDialogsEmptyType;", "case VIEW_TYPE_REQUIRED_EMPTY:")
    assert "if (lastDialogsEmptyType == DialogsEmptyCell.TYPE_WELCOME_WITH_CONTACTS || lastDialogsEmptyType == DialogsEmptyCell.TYPE_WELCOME_NO_CONTACTS)" in bind
    assert "setOnUtyanAnimationEndListener(null)" in bind and "setOnUtyanAnimationUpdateListener(null)" in bind
    rows = between(adapter, "boolean stopUpdate = false;", "if (!messagesController.hiddenUndoChats")
    for branch in ("if (dialogsCount == 0 && forceUpdatingContacts", "if (onlineContacts != null && !onlineContacts.isEmpty()", "if (communityId == 0 && !forceShowEmptyCell"):
        assert "!unreplied" in between(rows, branch, "{")
    load = between(activity, "private void checkListLoad(ViewPage viewPage, int", "boolean loadArchived = false;")
    assert "if (viewPage.dialogsType == DIALOGS_TYPE_WEGRAM_UNREPLIED) return;" in load
    assert "((DialogsAdapter) adapter).getDialogsType() != DIALOGS_TYPE_WEGRAM_UNREPLIED" in activity.split("getGreetingsSticker()")[0][-420:]
    assert "viewPages[a].layoutManager.setScrollDisabled(false)" in activity
    assert "if (unreplied || !allowMoving" in activity and "unreplied && swipeSwitchesTabs(parentPage.dialogsType, swipeAction)" in activity
    batch = between(activity, "boolean muteChanged = false;", "TLRPC.Chat chat;")
    assert "dialogForAction(selectedDialogs.get(a))" in activity
    assert "if (muteChanged)" in activity and "if (isUnrepliedPage() || (canPinCount" in activity
    assert "hasPinAction[0] = !isUnrepliedPage()" in activity
    for retired in ("setLocalPinned(", "projectLocalPins(", "localPinOverride", "WegramDefaultFolders."):
        assert retired not in activity + adapter + cell
    assert "pinned = filter != null && filter.pinnedDialogs.indexOfKey(dialog.id) >= 0;" in adapter
    assert "pinned = dialogsType != DialogsActivity.DIALOGS_TYPE_WEGRAM_UNREPLIED && dialog.pinned;" in adapter
    assert "if (dialogsType == DialogsActivity.DIALOGS_TYPE_WEGRAM_UNREPLIED) { drawPin = false;" in " ".join(cell.split())
    deletion = between(activity, "public void onDeletePressed(int id)", "hideManagedFolder();")
    assert "persistLocalFolderTabOrder();" in deletion
    assert "persistLocalFolderTabOrder();" in between(activity, "private void updateFilterTabs(", "filterTabsView.removeTabs();")
    swipe = between(activity, "public void onSwiped(", "slidingView = dialogCell;")
    assert "restoreSwipe(viewHolder)" in swipe[swipe.index("if (dialog == null)"):]
    assert "if (!canSwipeArchive())" in swipe and "|| !canSwipeArchive()" in activity
    assert "dialogs.get(0) instanceof TLRPC.TL_dialogFolder" in activity
    for retired in ("SHOW_GROUPS", "SHOW_CHANNELS", "WgShowGroupsFolder", "WgShowChannelsFolder", "WegramDefaultFolders."):
        assert retired not in settings
    for retained in ("MANAGED", "UNREPLIED"):
        assert "WegramSettingsRows.toggle(" + retained + "," in settings and "case " + retained + ":" in settings
    assert "WegramUnrepliedStore.setVisible(currentAccount, owner, session, !item.checked)" in settings
    assert "postNotificationName(NotificationCenter.wegramChatTabsPreferenceChanged)" in settings
    return (HARNESS.replace("// ARCHIVE", archive).replace("// MOVE", folder_action).replace("// TARGETS", move_filter)
            .replace("// FREEZE", freeze[freeze.index("public static final class DisplayState"):freeze.rindex("}")])
            .replace("// UI", ui).replace("// BATCH", batch))


HARNESS = r"""
import java.util.*;
import java.util.function.*;

public class LocalFolderActionsTest {
    static int checks;
    static void check(boolean ok) { if (!ok) throw new AssertionError("check " + checks); checks++; }
    static class UserConfig {
        static int selectedAccount;
        static UserConfig[] accounts = new UserConfig[30];
        long owner, generation = 1;
        static UserConfig getInstance(int account) { return accounts[account]; }
        static boolean isAccountActivated(int account) { return getInstance(account).owner > 0; }
        long getClientUserId() { return owner; }
        long getLocalDataSession(long id) { return id == owner ? generation : 0; }
    }
    static class TLRPC {
        static class Dialog {
            long id; int unread_mentions_count, unread_reactions_count, unread_poll_votes_count, folder_id, pinnedNum; boolean pinned;
            Dialog(long id) { this.id=id; }
        }
        static class TL_dialogFolder extends Dialog { TL_dialogFolder(){super(0);} }
        static class TL_dialogCommunity extends Dialog { TL_dialogCommunity(){super(0);} }
        static class Chat { boolean forum; long id=1; }
        static class TL_inputFolderPeer {}
    }
    static class DialogObject { static boolean isChatDialog(long id) { return id < 0; } }
    static class ChatObject {
        static boolean isCommunity(TLRPC.Chat chat) { return false; }
        static boolean isChannelAndNotMegaGroup(TLRPC.Chat chat) { return false; }
    }
    static class MessageObject { boolean isOut() { return true; } }
    static class MediaDataController {
        static MediaDataController instance = new MediaDataController(); Object draft;
        static MediaDataController getInstance(int account) { return instance; }
        Object getDraft(long id, int topic) { return draft; }
    }
    static class MessagesController {
        static MessagesController instance;
        static MessagesController getInstance(int account) { return instance; }
        boolean end;
        boolean isDialogsEndReached(int folder) { return end; }
        TLRPC.Chat group = new TLRPC.Chat();
        int[] counts = new int[5];
        MessagesController getTopicsController() { return this; }
        int[] getForumUnreadCount(long id) { check(group.forum && id == group.id); return counts; }
        int currentAccount = 29;
        UserConfig getUserConfig() { return UserConfig.getInstance(currentAccount); }
        // ARCHIVE
            boolean added = false;
            for (long dialogId : dialogIds) {
                // MOVE
            }
            return added ? 1 : 0;
        }
        Map<Long, TLRPC.Dialog> dialogs_dict = new HashMap<>();
        Map<Long, ArrayList<MessageObject>> dialogMessage = new HashMap<>();
        Set<Long> muted = new HashSet<>();
        TLRPC.Chat getChat(long id) { return group; }
        boolean isDialogMuted(long id, int topic, TLRPC.Chat... chat) { return muted.contains(id); }
    }
    static class WegramUnreplied {
        static TLRPC.Dialog[] bySlot = new TLRPC.Dialog[30];
        static TLRPC.Dialog pending;
        static TLRPC.Dialog localDialog(int account, long id) { return id == 33 ? bySlot[account] : null; }
    }
    static class RecyclerView {
        static class ViewHolder { int index; int getAdapterPosition() { return index; } }
    }
    static class Page {
        int dialogsType, adapterType, rebound=-1;
        Page dialogsAdapter = this;
        int getDialogsType() { return adapterType; }
        int getItemCount() { return 4; }
        void notifyItemChanged(int pos) { rebound = pos; }
    }
    static final int DIALOGS_TYPE_DEFAULT=0, DIALOGS_TYPE_CHANNELS_ONLY=5, DIALOGS_TYPE_GROUPS_ONLY=6,
            DIALOGS_TYPE_FOLDER1=7, DIALOGS_TYPE_FOLDER2=8, DIALOGS_TYPE_WEGRAM_UNREPLIED=17, mute=104;
    static class DialogsActivity { static final int DIALOGS_TYPE_WEGRAM_UNREPLIED=17; }
    static class DialogsEmptyCell {
        static final int TYPE_WELCOME_WITH_CONTACTS=0, TYPE_WELCOME_NO_CONTACTS=1, TYPE_FILTER_NO_CHATS_TO_DISPLAY=2,
                TYPE_FILTER_ADDING_CHATS=3, TYPE_FILTER_NO_UNREAD_CHATS=4;
    }
    static class SwipeGestureSettingsView {
        static final int SWIPE_GESTURE_PIN=0, SWIPE_GESTURE_READ=1, SWIPE_GESTURE_ARCHIVE=2, SWIPE_GESTURE_MUTE=3,
                SWIPE_GESTURE_DELETE=4, SWIPE_GESTURE_FOLDERS=5;
    }
    int dialogsType, folderId;
    Object onlineContacts;
    boolean isUnreadOnlyList() { return false; }
    void notifyDataSetChanged() {}
    int currentAccount = 29;
    Page parentPage = new Page(); Page[] viewPages = {parentPage};
    Object slidingView;
    boolean searching, searchIsShowed;
    MessagesController mc = new MessagesController();
    MessagesController getMessagesController() { return mc; }
    static class NotificationsController { static final int SETTING_MUTE_UNMUTE=0, SETTING_MUTE_FOREVER=3; }
    LocalFolderActionsTest getNotificationsController() { return this; }
    void setDialogNotificationsSettings(long id, int topic, int mode) {
        if (mode == 3) mc.muted.add(id); else mc.muted.remove(id);
    }
    // FREEZE
    // UI
    ArrayList<Long> moveTargets(int destination, Long... selected) {
        ArrayList<Long> copy = new ArrayList<>(Arrays.asList(selected));
        // TARGETS
        return copy;
    }
    boolean applyColdMute(int canUnmuteCount, List<Long> selectedDialogs) {
        int action=mute, count=selectedDialogs.size();
        // BATCH
            throw new AssertionError("unexpected native row");
        }
        return muteChanged;
    }

    void run() {
        MessagesController.instance=mc;
        onlineContacts=new Object();
        check(dialogsEmptyType()==DialogsEmptyCell.TYPE_WELCOME_WITH_CONTACTS);
        setDialogsType(17);
        check(onlineContacts==null && dialogsEmptyType()==DialogsEmptyCell.TYPE_FILTER_NO_CHATS_TO_DISPLAY);
        setDialogsType(7);
        check(dialogsEmptyType()==DialogsEmptyCell.TYPE_FILTER_ADDING_CHATS);
        mc.end=true;
        check(dialogsEmptyType()==DialogsEmptyCell.TYPE_FILTER_NO_CHATS_TO_DISPLAY);
        setDialogsType(17);
        check(dialogsEmptyType()==DialogsEmptyCell.TYPE_FILTER_NO_CHATS_TO_DISPLAY);
        for (int action=0; action<=5; action++) {
            check(swipeSwitchesTabs(17,action)==(action!=1 && action!=3));
            check(swipeSwitchesTabs(7,action)==(action==2 || action==5));
            check(swipeSwitchesTabs(0,action)==(action==5));
        }
        for (int slot = 0; slot < UserConfig.accounts.length; slot++) {
            UserConfig login = UserConfig.accounts[slot] = new UserConfig();
            login.owner = (1L << 35) + slot;
            WegramUnreplied.bySlot[slot] = new TLRPC.Dialog(33);
        }
        ArrayList<Long> target = new ArrayList<>(List.of(33L));
        for (int slot = 0; slot < UserConfig.accounts.length; slot++) {
            UserConfig login = UserConfig.accounts[slot];
            int other = (slot + 1) % UserConfig.accounts.length;
            UserConfig.selectedAccount = currentAccount = mc.currentAccount = slot;
            parentPage.dialogsType = DIALOGS_TYPE_WEGRAM_UNREPLIED;
            TLRPC.Dialog pending = WegramUnreplied.bySlot[slot];
            check(dialogForAction(33) == pending);
            check(mc.moveUnrepliedToFolder(target, 1, login.owner, login.generation) == 1);
            check(pending.folder_id == 1 && WegramUnreplied.bySlot[other].folder_id == 0);
            UserConfig.selectedAccount = other;
            check(mc.moveUnrepliedToFolder(target, 0, login.owner, login.generation) == 0);
            UserConfig.selectedAccount = slot;
            long stale = login.generation++;
            check(mc.moveUnrepliedToFolder(target, 0, login.owner, stale) == 0);
            check(mc.moveUnrepliedToFolder(target, 0, UserConfig.accounts[other].owner, login.generation) == 0);
            check(pending.folder_id == 1);
            check(mc.moveUnrepliedToFolder(target, 0, login.owner, login.generation) == 1);
            check(pending.folder_id == 0);
        }
        UserConfig config = UserConfig.accounts[29];
        WegramUnreplied.pending = WegramUnreplied.bySlot[29];
        TLRPC.Dialog a=new TLRPC.Dialog(-1), b=new TLRPC.Dialog(-2);

        for (int type : new int[]{0,5,6,7,8,17}) {
            parentPage.dialogsType = parentPage.adapterType = type;
            check(canSwipeArchive() == (type == 0));
        }
        parentPage.dialogsType = 0;
        check(!canSwipeArchive());
        parentPage.adapterType=0; viewPages[0]=new Page(); check(!canSwipeArchive());
        viewPages[0]=parentPage;
        RecyclerView.ViewHolder holder = new RecyclerView.ViewHolder();
        holder.index=3; restoreSwipe(holder); check(parentPage.rebound==3);
        holder.index=-1; restoreSwipe(holder); check(parentPage.rebound==3);
        check(dialogForAction(33)==null);
        parentPage.dialogsType=17;
        check(dialogForAction(33)==WegramUnreplied.pending);
        check(applyColdMute(0,List.of(33L,77L)) && mc.muted.contains(33L) && !mc.muted.contains(77L));
        check(!applyColdMute(0,List.of(33L,77L)));
        check(applyColdMute(1,List.of(33L)) && !mc.muted.contains(33L));
        ArrayList<Long> copy=new ArrayList<>(List.of(33L));
        check(mc.addDialogToFolder(copy,1,-1,null,0)==0 && WegramUnreplied.pending.folder_id==0);
        check(mc.moveUnrepliedToFolder(copy,1,config.owner,config.generation)==1 && WegramUnreplied.pending.folder_id==1);
        check(mc.dialogs_dict.isEmpty());
        check(mc.moveUnrepliedToFolder(copy,0,config.owner-1,config.generation)==0);
        check(mc.moveUnrepliedToFolder(copy,0,config.owner,config.generation-1)==0);
        UserConfig.selectedAccount=0;
        check(mc.moveUnrepliedToFolder(copy,0,config.owner,config.generation)==0 && WegramUnreplied.pending.folder_id==1);
        UserConfig.selectedAccount=29;
        TLRPC.Dialog home = new TLRPC.Dialog(44);
        home.pinned = true;
        home.pinnedNum = 7;
        mc.dialogs_dict.put(home.id, home);
        ArrayList<Long> mixed = moveTargets(0, 44L, 33L, 77L);
        check(mixed.equals(List.of(33L)));
        check(mc.moveUnrepliedToFolder(mixed,0,config.owner,config.generation)==1 && WegramUnreplied.pending.folder_id==0);
        check(home.folder_id==0 && home.pinned && home.pinnedNum==7);
        check(moveTargets(0, 44L, 33L).isEmpty());
        check(moveTargets(1, 33L, 44L).equals(List.of(33L,44L)));
        mc.dialogs_dict.put(33L,a);
        check(dialogForAction(33)==a);
        searching=true; mc.dialogs_dict.clear(); check(dialogForAction(33)==null);

        mc.dialogs_dict.put(a.id,a);
        check(!freezeEligible(mc,a.id)); mc.muted.add(a.id); check(freezeEligible(mc,a.id));
        for (int mode=0; mode<9; mode++) {
            DisplayState state=new DisplayState();
            ArrayList<TLRPC.Dialog> old=new ArrayList<>(List.of(b,a)), fresh=new ArrayList<>(List.of(a,b));
            LongPredicate eligible=id->freezeEligible(mc,id);
            project(old,state,eligible,row->false);
            check(project(fresh,state,eligible,row->false).equals(old));
            if (mode==0) a.unread_mentions_count=1;
            if (mode==1) a.unread_reactions_count=1;
            if (mode==2) MediaDataController.instance.draft=new Object();
            if (mode==3) mc.dialogMessage.put(a.id,new ArrayList<>(List.of(new MessageObject())));
            if (mode==4) a.unread_poll_votes_count=1;
            if (mode>=5) {
                mc.group.forum=true;
                mc.counts[0]=1;
                check(freezeEligible(mc,a.id));
                mc.counts[mode-4]=1;
            }
            check(!freezeEligible(mc,a.id));
            check(project(fresh,state,eligible,row->false).equals(fresh));
            a.unread_mentions_count=a.unread_reactions_count=a.unread_poll_votes_count=0;
            mc.group.forum=false; Arrays.fill(mc.counts,0);
            MediaDataController.instance.draft=null; mc.dialogMessage.clear();
            check(project(fresh,state,eligible,row->false).equals(fresh));
        }
        System.out.println("PASS " + checks + " folder, account, swipe, hydrated mute and freeze assertions");
    }
    public static void main(String[] args) { new LocalFolderActionsTest().run(); }
}
"""


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--jdk", type=Path, required=True)
    jdk = parser.parse_args().jdk / "bin"
    with tempfile.TemporaryDirectory() as tmp:
        source = Path(tmp) / "LocalFolderActionsTest.java"
        source.write_text(production(), encoding="utf-8")
        subprocess.run([jdk / "javac", "-encoding", "UTF-8", source], check=True)
        subprocess.run([jdk / "java", "-cp", tmp, source.stem], check=True)
