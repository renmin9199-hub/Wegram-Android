#!/usr/bin/env python3
"""Exercise the live folder actions against memory preferences, dialog maps and RecyclerView doubles."""

import argparse
from pathlib import Path
import subprocess
import tempfile
import xml.etree.ElementTree as ET


MAIN = Path(__file__).resolve().parents[2] / "TMessagesProj/src/main"
JAVA = MAIN / "java/org/telegram"


def between(source, begin, end):
    start = source.index(begin)
    return source[start:source.index(end, start)]


def production():
    folders = (JAVA / "ui/WegramDefaultFolders.java").read_text("utf-8")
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
    local = (between(folders, "final class WegramDefaultFolders", "static String getTitle(")
             + between(folders, "static int getPosition(", "static void showRename(")
             + folders[folders.index("private static Session sessionFor("):])
    ui = (between(activity, "private boolean isUnrepliedPage()", "private void setLocalPinned(")
          + between(activity, "private boolean canSwipeArchive()", "@Override")
          + between(adapter, "private boolean freezeEligible(", "private ArrayList<TLRPC.Dialog> projectGroupPosition("))
    batch = between(activity, "boolean muteChanged = false;", "TLRPC.Chat chat;")
    assert "dialogForAction(selectedDialogs.get(a))" in activity
    assert "if (muteChanged)" in activity and "if (isUnrepliedPage() || (canPinCount" in activity
    assert "hasPinAction[0] = !isUnrepliedPage()" in activity
    assert activity.index("setLocalPinned(pins, selectedDialogs") < activity.index("int pinnedActionCount = 0;")
    assert "if (previewPins != null)" in activity and "setLocalPinned(previewPins," in activity
    assert "parentFragment.projectLocalPins(dialogsType, nativeRows)" in adapter
    assert "parentFragment.localPinOverride(dialogsType, dialog.id)" in adapter
    assert "drawPin = localPinOverride" in cell
    deletion = between(activity, "public void onDeletePressed(int id)", "hideManagedFolder();")
    assert "persistLocalFolderTabOrder();" in deletion
    assert "persistLocalFolderTabOrder();" in between(activity, "private void updateFilterTabs(", "filterTabsView.removeTabs();")
    swipe = between(activity, "public void onSwiped(", "slidingView = dialogCell;")
    assert "restoreSwipe(viewHolder)" in swipe[swipe.index("if (dialog == null)"):]
    assert "if (!canSwipeArchive())" in swipe and "|| !canSwipeArchive()" in activity
    assert "dialogs.get(0) instanceof TLRPC.TL_dialogFolder" in activity
    for key in ("WgShowGroupsFolder", "WgShowChannelsFolder"):
        assert "text(R.string." + key + ")" in settings
        for locale in ("values", "values-zh", "values-zh-rCN", "values-zh-rTW"):
            tree = ET.parse(MAIN / "res" / locale / "wegram_local_folder_actions.xml")
            assert tree.find(f"./string[@name='{key}']").text.strip()
    assert settings.count("NotificationCenter.wegramChatTabsPreferenceChanged") >= 4
    assert activity.count("::notifyLocalFolderVisibility") == 2
    return (HARNESS.replace("// LOCAL", "static " + local)
            .replace("// ARCHIVE", archive).replace("// MOVE", folder_action).replace("// TARGETS", move_filter)
            .replace("// FREEZE", freeze[freeze.index("public static final class DisplayState"):freeze.rindex("}")])
            .replace("// UI", ui).replace("// BATCH", batch))


HARNESS = r"""
import java.util.*;
import java.util.function.*;

public class LocalFolderActionsTest {
    static int checks;
    static void check(boolean ok) { if (!ok) throw new AssertionError("check " + checks); checks++; }
    static class SharedPreferences extends HashMap<String, String> {
        boolean contains(String key) { return containsKey(key); }
        String getString(String key, String fallback) { return getOrDefault(key, fallback); }
        Editor edit() { return new Editor(); }
        class Editor {
            Editor remove(String key) { SharedPreferences.this.remove(key); return this; }
            Editor putString(String key, String value) { put(key, value); return this; }
            void apply() {}
        }
    }
    static class UserConfig {
        static int selectedAccount;
        static UserConfig[] accounts = new UserConfig[30];
        long owner, generation = 1;
        static UserConfig getInstance(int account) { return accounts[account]; }
        static boolean isAccountActivated(int account) { return getInstance(account).owner > 0; }
        long getClientUserId() { return owner; }
        long getLocalDataSession(long id) { return id == owner ? generation : 0; }
    }
    static class WegramLocal {
        static Map<Long, SharedPreferences> prefs = new HashMap<>();
        static SharedPreferences settings(String section, long owner) {
            if (!"chat_behavior".equals(section)) throw new AssertionError();
            return prefs.computeIfAbsent(owner, k -> new SharedPreferences());
        }
    }
    static class TLRPC {
        static class Dialog {
            long id; int unread_mentions_count, unread_reactions_count, folder_id, pinnedNum; boolean pinned;
            Dialog(long id) { this.id=id; }
        }
        static class TL_dialogFolder extends Dialog { TL_dialogFolder(){super(0);} }
        static class TL_dialogCommunity extends Dialog { TL_dialogCommunity(){super(0);} }
        static class Chat {}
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
        TLRPC.Chat getChat(long id) { return new TLRPC.Chat(); }
        boolean isDialogMuted(long id, int topic, TLRPC.Chat... chat) { return muted.contains(id); }
    }
    static class WegramUnreplied {
        static TLRPC.Dialog pending = new TLRPC.Dialog(33);
        static TLRPC.Dialog localDialog(int account, long id) { return account == 29 && id == 33 ? pending : null; }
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
            DIALOGS_TYPE_WEGRAM_UNREPLIED=17, mute=104;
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
    WegramDefaultFolders.Pins groupPins, channelPins;
    // LOCAL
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
        int groups = WegramDefaultFolders.GROUPS_TAB_ID, channels = WegramDefaultFolders.CHANNELS_TAB_ID;
        for (int slot=0; slot<30; slot++) {
            UserConfig config = UserConfig.accounts[slot]=new UserConfig();
            config.owner=(1L<<35)+slot;
            UserConfig.selectedAccount=slot;
            check(WegramDefaultFolders.isVisible(slot,groups,false));
            check(!WegramDefaultFolders.isVisible(slot,groups,true));
            check(WegramDefaultFolders.setPosition(slot,groups,2));
            check(WegramDefaultFolders.setVisible(slot,groups,false));
            check(!WegramDefaultFolders.isVisible(slot,groups,false));
            check(WegramDefaultFolders.isVisible(slot,channels,false));
            check(WegramDefaultFolders.setVisible(slot,groups,true));
            check(!WegramLocal.prefs.get(config.owner).containsKey("local_default_groups_removed"));
            check(WegramDefaultFolders.getPosition(slot,groups,8)==2);
            check(WegramDefaultFolders.setVisible(slot,channels,false));
            check(WegramLocal.prefs.get(config.owner).containsKey("local_default_channels_removed"));
            check(WegramDefaultFolders.setVisible(slot,channels,true));
            groupPins = new WegramDefaultFolders.Pins(slot,groups);
            check(!groupPins.contains(-1L));
            check(groupPins.setPinned(List.of(-1L,-2L,-3L,-4L,-5L,-6L,5L),true));
            check(groupPins.contains(-6L) && !groupPins.contains(5L));
            check(!new WegramDefaultFolders.Pins(slot,channels).contains(-1L));
        }
        groupPins = new WegramDefaultFolders.Pins(29,groups);
        channelPins = new WegramDefaultFolders.Pins(29,channels);
        TLRPC.Dialog a=new TLRPC.Dialog(-1), b=new TLRPC.Dialog(-2), c=new TLRPC.Dialog(-7);
        c.pinned=true;
        ArrayList<TLRPC.Dialog> rows=new ArrayList<>(List.of(c,b,a));
        check(projectLocalPins(6,rows).equals(List.of(a,b,c)));
        check(rows.equals(List.of(c,b,a)) && !a.pinned && c.pinned);
        check(projectLocalPins(5,rows)==rows && projectLocalPins(0,rows)==rows && localPinOverride(0,-1)==null);
        check(localPinOverride(6,-1) && !localPinOverride(6,-7) && !localPinOverride(17,-7));
        check(channelPins.setPinned(List.of(-7L),true));
        check(localPinOverride(5,-7) && !localPinOverride(6,-7));
        check(channelPins.setPinned(List.of(-7L),false));
        check(groupPins.setPinned(List.of(-1L),false));
        check(projectLocalPins(6,rows).equals(List.of(b,c,a)));
        UserConfig.selectedAccount=0;
        check(!groupPins.setPinned(List.of(-7L),true) && !groupPins.contains(-2));
        UserConfig.selectedAccount=29;
        UserConfig config=UserConfig.accounts[29];
        config.generation++;
        check(!groupPins.setPinned(List.of(-7L),true));
        config.owner++;
        check(groupPins.project(rows)==rows && !new WegramDefaultFolders.Pins(29,groups).contains(-2));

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
        for (int mode=0; mode<4; mode++) {
            DisplayState state=new DisplayState();
            ArrayList<TLRPC.Dialog> old=new ArrayList<>(List.of(b,a)), fresh=new ArrayList<>(List.of(a,b));
            LongPredicate eligible=id->freezeEligible(mc,id);
            project(old,state,eligible,row->false);
            check(project(fresh,state,eligible,row->false).equals(old));
            if (mode==0) a.unread_mentions_count=1;
            if (mode==1) a.unread_reactions_count=1;
            if (mode==2) MediaDataController.instance.draft=new Object();
            if (mode==3) mc.dialogMessage.put(a.id,new ArrayList<>(List.of(new MessageObject())));
            check(!freezeEligible(mc,a.id));
            check(project(fresh,state,eligible,row->false).equals(fresh));
            a.unread_mentions_count=a.unread_reactions_count=0;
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
