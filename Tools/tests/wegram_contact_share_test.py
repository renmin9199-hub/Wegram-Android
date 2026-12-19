#!/usr/bin/env python3
"""Run contact, channel-note display and share guards with a host-side UI and account model."""
import argparse
from pathlib import Path
import subprocess
import tempfile
import xml.etree.ElementTree as ET

MAIN = Path(__file__).resolve().parents[2] / "TMessagesProj/src/main"
JAVA = MAIN / "java/org/telegram"


def read(name):
    return (JAVA / (name + ".java")).read_text(encoding="utf-8")


def method(src, signature):
    start = src.index(signature)
    return src[start:src.index("\n    }", start) + 6]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jdk", type=Path, required=True)
    jdk = parser.parse_args().jdk.resolve()
    contacts = read("ui/ContactsActivity")
    long_press = contacts.split("public boolean didSelectTab(", 1)[1].split("public boolean isTabMenuVisible()", 1)[0]
    assert long_press.index("cancelClickRunnables(true)") < long_press.index("openContactFolderManager()")
    assert "hideSelector(false)" not in long_press  # FilterTabsView has selector type 9 (null).
    manager = read("ui/WegramContactFoldersActivity")
    assert "store.isActive()" in method(manager, "protected boolean canShowResult(")
    assert "else reloadFolders();" in method(manager, "public void onResume()")
    assert "loadUnavailableMembers(members, () -> refreshRows(false))" in manager
    refresh = method(contacts, "private void showContactFolders(")
    assert refresh.index("canReuseContactFolderTabs(folders)") < refresh.index("contactFolders = folders")
    assert "if (!reuseTabs) rebuildContactFolderTabs();" in refresh and "updateFolderContacts();" in refresh
    profile = read("ui/ProfileActivity")
    share = read("ui/Components/ShareAlert")
    local = read("messenger/WegramLocal")
    storage = read("messenger/MessagesStorage")
    picker = method(share, "private void showTargetGroups()")
    assert "folder.userIds.contains(id)" in contacts and "showContactFolderAssignment(member)" in contacts
    assert "contactHistorySearchAdapter.canOpenUser(id)" in contacts and "searchContactResults(searchQuery)" in contacts
    assert "WegramContactFoldersActivity.showAssignment(ProfileActivity.this, userId" in profile
    assert "WgContactProfileAssign" in profile and "canAssignProfileContact(user)" in profile
    for locale in ("values", "values-zh", "values-zh-rCN", "values-zh-rTW"):
        strings = ET.parse(MAIN / "res" / locale / "wegram_contact_actions.xml")
        for key in ("WgSearchInContactFolder", "WgContactProfileAssign"):
            assert strings.findtext(f"string[@name='{key}']").strip(), (locale, key)
    for name in ("ui/ChatActivity", "ui/ProfileActivity", "ui/Cells/FeedItemCell"):
        assert "WegramLocal.title(currentAccount," in read(name)
    assert "new ChannelNoteTitle(selfUserId, chat" in storage
    assert "new MessagesStorage.ChannelNoteTitle(owner, chat" in share
    assert "hit.matches(currentAccount, chat)" in read("ui/Cells/ProfileSearchCell")
    assert "hit.matches(currentAccount, chat)" in read("ui/Cells/ShareDialogCell")
    assert "object = result.object;" in share and "messageForwarding && !canUseTargetGroups()" in share
    assert "!(name instanceof MessagesStorage.ChannelNoteTitle)" in read("ui/Adapters/DialogsSearchAdapter")
    assert "messageForwarding = hasForwardingMessages(currentAccount, messages);" in share
    assert "new ShareAlert(host, this, messages," in read("ui/NewsActivity")
    assert "new ShareAlert(parentActivity, shareHost, messages," in read("ui/PhotoViewer")
    assert "ForwardReceipt.latest(currentAccount)" in picker and "ForwardGroups.showReceipt(" in picker
    assert "index == receiptIndex" in picker and "this::canUseTargetGroups" in picker
    assert "ForwardReceipt.latest(account) != receipt" in read("ui/ForwardGroups")
    src = HARNESS.replace("/*methods*/", "\n".join([
        method(contacts, "private boolean openContactFolderManager()"),
        method(contacts, "private boolean canReuseContactFolderTabs("),
        method(contacts, "private void applyContactsAdapter()"),
        method(contacts, "private void checkUi_searchFieldHint()"),
        method(profile, "private boolean sameWegramProfileLogin()"),
        method(profile, "private boolean canAssignProfileContact("),
        method(share, "private static boolean hasForwardingMessages("),
        method(share, "private boolean canUseTargetGroups()"),
        method(storage, "public static final class ChannelNoteTitle").replace(
            "org.telegram.ui.Components.ForegroundColorSpanThemable", "ForegroundColorSpanThemable"),
        method(local, "public static String noteSearchPrefix("),
    ]))
    src = src.replace("/*manager*/", "\n".join([
        method(manager, "WegramContactFoldersActivity(int account, List<"),
        method(manager, "protected void reloadFolders()"),
        method(manager, "protected void refreshRows()"),
        method(manager, "protected void refreshRows(boolean animated)"),
    ]))
    with tempfile.TemporaryDirectory(prefix="wegram-contact-share-") as directory:
        path = Path(directory) / "Checks.java"
        path.write_text(src, encoding="utf-8")
        subprocess.run([str(jdk / "bin/java"), "-Dfile.encoding=UTF-8", str(path)], check=True)


HARNESS = r"""
import java.util.*;
class Checks {
    static class UserConfig { static int selectedAccount; }
    static class TLRPC {
        static class User { long id; boolean bot, deleted, self; }
        static class Chat { long id; String title; }
    }
    static class UserObject {
        static boolean isUserSelf(TLRPC.User u){return u.self;}
        static boolean isDeleted(TLRPC.User u){return u.deleted;}
    }
    static class RecyclerView { static class Adapter<T> { boolean isEmpty(){return false;} } }
    static class RecyclerListView {
        static int SECTIONS_TYPE_SIMPLE=1, SECTIONS_TYPE_STICKY_HEADERS=2;
        RecyclerView.Adapter<?> adapter;
        RecyclerView.Adapter<?> getAdapter(){return adapter;}
        void setAdapter(RecyclerView.Adapter<?> a){adapter=a;}
        void setSectionsType(int type){}
        void setFastScrollVisible(boolean b){}
        void setVerticalScrollBarEnabled(boolean b){}
    }
    static class R { static class string { static int SearchPeopleByUsername=1,SearchContacts=2,WgSearchInContactFolder=3; } }
    static class WegramStrings {static int getString(Object c,int r){return r;}}
    static class Theme {static int key_windowBackgroundWhiteBlueText4=7;}
    static class ForegroundColorSpanThemable {int color;ForegroundColorSpanThemable(int c){color=c;}}
    static class Spanned {static int SPAN_EXCLUSIVE_EXCLUSIVE=1;}
    static class SpannableStringBuilder {
        String text="";int begin,end,color;
        SpannableStringBuilder append(String s){text+=s;return this;}
        void setSpan(ForegroundColorSpanThemable c,int a,int b,int f){color=c.color;begin=a;end=b;}
        public String toString(){return text;}
    }
    static class WegramLocal {
        static String saved;
        static long owner(int slot){return 1000L+slot;}
        static String note(int slot,TLRPC.Chat c){return saved;}
        static String noteSearchPrefix(String note,int index,int len){return Checks.noteSearchPrefix(note,index,len);}
    }
    static class MessageObject {int currentAccount; MessageObject(int a){currentAccount=a;}}
    int currentAccount,wegramProfileAccount,hint;long wegramProfileOwner,userId=100,wegramProfileSession,session;
    long selectedContactFolderId=4;
    static class WegramContactFolders {
        record Folder(long id, String name, int members) {}
    }
    class WegramContactFoldersActivity {
        final WegramContactFoldersActivity store=this,listView=this,adapter=this;
        final List<Boolean> animations=new ArrayList<>();
        List<WegramContactFolders.Folder> folders=List.of();
        boolean foldersLoaded,isFinished,animateFolderRows=true;
        java.util.function.Consumer<List<WegramContactFolders.Folder>> pending;
        WegramContactFoldersActivity(int account) { check(account==currentAccount); }
        boolean isActive(){return isContactFolderAccountActive();}
        boolean canShowResult(){return !isFinished && isActive();}
        void loadFolders(java.util.function.Consumer<List<WegramContactFolders.Folder>> result){pending=result;}
        void update(boolean animated){animations.add(animated);}
        void onFoldersLoaded(){}
        void showError(){throw new AssertionError();}
        /*manager*/
    }
    WegramContactFoldersActivity manager;
    boolean presentFragment(WegramContactFoldersActivity page){manager=page;return true;}
    void checkManager() {
        check(openContactFolderManager() && manager.folders.equals(contactFolders) && !manager.foldersLoaded);
        manager.reloadFolders();
        manager.refreshRows(); // cached member counts resolved during navigation
        manager.pending.accept(contactFolders);
        check(manager.foldersLoaded && manager.animations.equals(List.of(false,false)));
        manager.refreshRows(false); // delayed count after the first folder read
        manager.reloadFolders();
        manager.pending.accept(List.of());
        check(manager.folders.isEmpty() && manager.animations.equals(List.of(false,false,false,true)));
        manager.reloadFolders();
    }
    static class Tabs {
        int count = 0, current = 0;
        int getTabsCount(){return count;}
        int getCurrentTabId(){return current;}
    }
    final Tabs contactFolderTabs = new Tabs();
    List<WegramContactFolders.Folder> contactFolders=List.of();
    void checkFolderTabs() {
        selectedContactFolderId=0;
        check(!canReuseContactFolderTabs(List.of()));
        contactFolderTabs.count=1;
        check(canReuseContactFolderTabs(List.of()));
        var first = new WegramContactFolders.Folder(4,"Clients",2);
        var second = new WegramContactFolders.Folder(5,"Team",1);
        contactFolders=List.of(first,second);
        selectedContactFolderId=4;
        contactFolderTabs.count=3;contactFolderTabs.current=1;
        check(canReuseContactFolderTabs(List.of(new WegramContactFolders.Folder(4,"Clients",9),second)));
        check(!canReuseContactFolderTabs(List.of(second,first)));
        check(!canReuseContactFolderTabs(List.of(first)));
        check(!canReuseContactFolderTabs(List.of(new WegramContactFolders.Folder(4,"Renamed",2),second)));
        check(!canReuseContactFolderTabs(List.of(new WegramContactFolders.Folder(9,"Clients",2),second)));
        contactFolderTabs.current=0;
        check(!canReuseContactFolderTabs(contactFolders));
    }
    boolean searchWas,lastIsEmpty,hintSet,lastHintInFolder,isFinished,dismissed;
    RecyclerListView listView=new RecyclerListView();
    RecyclerView.Adapter<?> folderContactsAdapter=new RecyclerView.Adapter<>(),listViewAdapter=new RecyclerView.Adapter<>();
    Object contactFolderEmptyView,emptyView;
    Checks searchItem=this,targetGroupHost;
    Checks getUserConfig(){return this;}
    int getCurrentAccount(){return currentAccount;}
    long getLocalDataSession(long id){return id==WegramLocal.owner(currentAccount)?session:0;}
    boolean isContactFolderAccountActive(){return sameWegramProfileLogin();}
    boolean hasTargetGroupEntry(){return sameWegramProfileLogin();}
    boolean isShowing(){return true;} boolean isDismissed(){return dismissed;}
    void setSearchFieldHint(int r){hint=r;}
    void setContactsEmptyView(Object v){} void checkUi_sortItem(){}
    Object getContext(){return null;}int getString(int r){return r;}
    /*methods*/
    static int checks;
    static void check(boolean b){if(!b)throw new AssertionError(++checks);checks++;}
    void test(int slot){
        checkFolderTabs();
        currentAccount=wegramProfileAccount=UserConfig.selectedAccount=slot;
        wegramProfileOwner=WegramLocal.owner(slot);wegramProfileSession=session=8;
        checkManager();
        TLRPC.User member=new TLRPC.User();member.id=userId;
        applyContactsAdapter();check(listView.adapter==folderContactsAdapter && hint==3);
        selectedContactFolderId=0;applyContactsAdapter();check(listView.adapter==listViewAdapter && hint==2);
        check(canAssignProfileContact(member));member.bot=true;check(!canAssignProfileContact(member));
        member.bot=false;member.self=true;check(!canAssignProfileContact(member));member.self=false;
        check(!hasForwardingMessages(slot,null));check(!hasForwardingMessages(slot,List.of()));
        var msg=new MessageObject(slot);
        check(hasForwardingMessages(slot,List.of(msg)));
        check(!hasForwardingMessages(slot,List.of(msg,new MessageObject((slot+1)%30))));
        check(canUseTargetGroups());targetGroupHost=this;check(canUseTargetGroups());
        UserConfig.selectedAccount=(slot+1)%30;check(!canUseTargetGroups()&&!canAssignProfileContact(member));
        manager.pending.accept(contactFolders);
        check(manager.folders.isEmpty() && manager.animations.size()==4 && !openContactFolderManager());
        UserConfig.selectedAccount=slot;session++;check(!canUseTargetGroups()&&!canAssignProfileContact(member));
        var chat=new TLRPC.Chat();chat.id=99;chat.title="Reports";
        for(String note:List.of("abcNews","😀😀😀😀😀😀😀😀😀Newsfeed","一个非常非常长的频道备注News","News channel repeated","0123456789News")){
            WegramLocal.saved=note;
            var hit=new ChannelNoteTitle(wegramProfileOwner,chat,note,note.indexOf("News"),4);
            check(hit.text.substring(hit.begin,hit.end).equals("News")&&hit.color==7);
            check(hit.matches(slot,chat)&&!hit.matches((slot+1)%30,chat));
            check(hit.text.endsWith(" · Reports")&&hit.text.codePoints().noneMatch(c->c>=0xd800&&c<=0xdfff));
            WegramLocal.saved="new";check(!hit.matches(slot,chat));
        }
        String query="long search term";
        var hit=new ChannelNoteTitle(wegramProfileOwner,chat,"0123456789"+query+"🙂",10,query.length());
        check(hit.text.substring(hit.begin,hit.end).equals(query));
    }
    public static void main(String[] args){
        for(int i=0;i<30;i++)new Checks().test(i);
        System.out.println("PASS "+checks+" contact, note highlight and forwarding checks across 30 slots (host doubles)");
    }
}
"""
if __name__ == "__main__":
    main()
