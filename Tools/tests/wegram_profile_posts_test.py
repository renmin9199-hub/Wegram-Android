#!/usr/bin/env python3
"""Exercise profile posts and archive display using production Java methods with host views."""
import argparse
import subprocess
import tempfile
from pathlib import Path

JAVA = Path(__file__).resolve().parents[2] / "TMessagesProj/src/main/java/org/telegram"


def method(source, signature):
    start = source.index(signature)
    indent = source[source.rfind("\n", 0, start)+1:start]
    end = source.index("\n" + indent + "}", start) + len(indent) + 2
    return source[start:end]


def production():
    layout = (JAVA / "ui/Components/SharedMediaLayout.java").read_text("utf-8")
    stories = (JAVA / "ui/Stories/StoriesController.java").read_text("utf-8").split("public static class StoriesList {", 1)[1]
    login = (JAVA / "messenger/LocalAccountSession.java").read_text("utf-8")
    adapter = layout.split("public class StoriesAdapter extends", 1)[1]
    assert "viewType == VIEW_TYPE_PROFILE_ACTIVITY && isSelf()" in layout
    switch = method(layout, "private void switchToCurrentSelectedMode(boolean animated)")
    story_switch = switch.split("StoriesAdapter adapter = storyAlbums_getStoriesAdapterByTabType(", 1)[1]
    before_attach = story_switch[:story_switch.index("listView.setAdapter(adapter)")]
    assert "isProfilePosts(adapter.storiesList)" in before_attach
    assert "hideProfilePostsGrid(mediaPages[a])" in before_attach
    for name in ("storiesAdapter", "archivedStoriesAdapter"):
        notification = layout.split(name + " = new StoriesAdapter(context,", 1)[1]
        assert "!updateProfilePostsEmpty(mediaPage, storiesList)" in method(notification, "public void notifyDataSetChanged()")
        assert f"!updateProfilePostsEmpty(mediaPages[a], {name}.storiesList)" in switch
    assert "adapter.load(false);" in switch and "storiesList.load(force, count);" in adapter
    assert "if (!isProfilePosts(storiesList))" in switch
    sources = {
        "LOGIN": login[login.index("public record LocalAccountSession"):],
        "STORY": "\n".join(method(stories, signature) for signature in
                           ("public boolean isOnlyCache(", "public boolean isFull(", "public boolean isLoading(",
                            "public boolean isError(", "public int getCount(")),
        "COUNT": method(adapter, "public int getItemCount("),
        "DISPLAY": "\n".join(method(layout, signature) for signature in
                             ("public void setUserInfo(", "private boolean isProfilePosts(",
                              "private void hideProfilePostsGrid(", "private boolean updateProfilePostsEmpty(")),
    }
    source = HARNESS
    for tag, text in sources.items():
        source = source.replace("// " + tag, text)
    return source


HARNESS = r"""
import java.util.*;

class ProfilePostsTest {
    static final int TAB_STORIES=8, TAB_ARCHIVED_STORIES=9;
    static class UserConfig {
        static final int MAX_ACCOUNT_COUNT=30;
        static final UserConfig[] slots=new UserConfig[MAX_ACCOUNT_COUNT];
        long owner, generation=1;
        static UserConfig getInstance(int i) {return slots[i];}
        long getClientUserId() {return owner;}
        long getLocalDataSession(long id) {return id==owner ? generation : 0;}
    }
    // LOGIN
    static class StoriesController {
        static class StoriesList {
            static final int TYPE_PINNED=0, TYPE_ARCHIVE=1, TYPE_BOTS=4;
            int albumId, type, currentAccount, totalCount=-1;
            long dialogId;
            boolean done, preloading, loading, error, showPhotos=true, showVideos=true;
            List<Integer> loadedObjects=new ArrayList<>(), messageObjects=new ArrayList<>();
            boolean canLoad=true;
            boolean canLoad(){return canLoad;}
            // STORY
        }
    }
    static class R {static class string {
        static final int NoPublicStoriesTitle2=1,NoStoriesSubtitle2=2,Loading=3,ErrorOccurred=4;
        static final int NoArchivedStoriesTitle=5,NoArchivedStoriesSubtitle=6;
    }}
    static String getString(int id){return String.valueOf(id);}
    static class Label {String text; void setText(String value){text=value;}}
    static class StickerEmptyView {
        Label title=new Label(), subtitle=new Label();
        boolean progress=true;
        void showProgress(boolean show,boolean animated){check(!animated);progress=show;}
    }
    // A previous page's grid may still be fading after its logical progress flag changed.
    static class View {
        static final int VISIBLE=0, GONE=8;
        int visibility=VISIBLE, cancellations;
        Object listener=new Object();
        int getVisibility(){return visibility;}
        void setVisibility(int value){visibility=value;}
        View animate(){return this;}
        View setListener(Object value){listener=value;return this;}
        void cancel(){check(listener==null);cancellations++;}
    }
    static class MediaPage {
        int selectedType=TAB_STORIES;
        StickerEmptyView emptyView=new StickerEmptyView();
        View progressView=new View();
    }
    static class TLRPC {static class UserFull {long id; boolean stories_pinned_available;}}
    class StoriesAdapter {
        List<Integer> uploadingStories=new ArrayList<>();
        StoriesController.StoriesList storiesList=new StoriesController.StoriesList();
        // COUNT
    }
    StoriesAdapter storiesAdapter=new StoriesAdapter();
    MediaPage page=new MediaPage();
    MediaPage getMediaPage(int tab){return page.selectedType==tab?page:null;}
    boolean connected=true;
    boolean hasInternet(){return connected;}
    void updateTabs(boolean animated){}
    void scrollToPage(int tab){}
    LocalAccountSession profilePostLogin;
    TLRPC.UserFull userInfo;
    long dialog_id;
    // DISPLAY
    static int checks;
    static void check(boolean ok){if(!ok)throw new AssertionError("case "+checks);checks++;}
    void checkArchive(StoriesController.StoriesList archive, int title, String subtitle) {
        check(updateProfilePostsEmpty(page,archive));
        check(!page.emptyView.progress && page.progressView.getVisibility()==View.GONE);
        check(getString(title).equals(page.emptyView.title.text) && subtitle.equals(page.emptyView.subtitle.text));
    }
    void runArchive(int i) {
        var adapter=new StoriesAdapter();
        var archive=adapter.storiesList;
        archive.type=StoriesController.StoriesList.TYPE_ARCHIVE;
        archive.dialogId=dialog_id; archive.currentAccount=i;
        page=new MediaPage();
        check(!updateProfilePostsEmpty(page,archive));
        page.selectedType=TAB_ARCHIVED_STORIES;
        check(!updateProfilePostsEmpty(page,storiesAdapter.storiesList));
        check(page.emptyView.progress && page.progressView.getVisibility()==View.VISIBLE);

        // Switch while the recycled grid is fading, before the new adapter is attached.
        page.emptyView.progress=false;
        hideProfilePostsGrid(page);
        check(page.progressView.getVisibility()==View.GONE && page.progressView.cancellations==1);
        userInfo.stories_pinned_available=false;
        archive.preloading=true;
        checkArchive(archive,R.string.Loading,"");
        check(page.progressView.cancellations==1);
        archive.preloading=false;
        checkArchive(archive,R.string.Loading,"");
        archive.loading=true;
        checkArchive(archive,R.string.Loading,"");
        archive.messageObjects.add(31);
        check(adapter.getItemCount()==1);
        connected=false;
        check(adapter.getItemCount()==1);
        connected=true;
        archive.loadedObjects.add(31); archive.totalCount=4;
        check(adapter.getItemCount()==4);
        archive.loading=false; archive.totalCount=1; archive.done=true;
        check(updateProfilePostsEmpty(page,archive) && adapter.getItemCount()==1 && !page.emptyView.progress);

        archive.messageObjects.clear(); archive.loadedObjects.clear();
        archive.done=false; archive.totalCount=-1; archive.canLoad=false;
        archive.preloading=true;
        checkArchive(archive,R.string.Loading,"");
        archive.preloading=false; archive.error=true;
        checkArchive(archive,R.string.ErrorOccurred,"");
        archive.error=false;
        checkArchive(archive,R.string.NoArchivedStoriesTitle,getString(R.string.NoArchivedStoriesSubtitle));
        archive.canLoad=true; archive.totalCount=0; archive.done=true;
        checkArchive(archive,R.string.NoArchivedStoriesTitle,getString(R.string.NoArchivedStoriesSubtitle));

        // A stale update cannot clear progress or rewrite labels on a reused page.
        page=new MediaPage(); page.selectedType=TAB_ARCHIVED_STORIES;
        archive.currentAccount=(i+1)%UserConfig.MAX_ACCOUNT_COUNT;
        check(!updateProfilePostsEmpty(page,archive));
        archive.currentAccount=i; archive.dialogId++;
        check(!updateProfilePostsEmpty(page,archive));
        archive.dialogId--; archive.messageObjects.add(32);
        var login=profilePostLogin; profilePostLogin=null;
        check(!updateProfilePostsEmpty(page,archive) && adapter.getItemCount()==0);
        profilePostLogin=login;
        check(adapter.getItemCount()==1);
        UserConfig.slots[i].generation++;
        check(adapter.getItemCount()==0);
        archive.messageObjects.clear();
        check(updateProfilePostsEmpty(page,archive));
        check(page.emptyView.title.text==null && page.emptyView.progress && page.progressView.cancellations==0);
    }
    void run(int i){
        UserConfig u=UserConfig.slots[i]=new UserConfig();
        dialog_id=u.owner=(1L<<34)+i;
        profilePostLogin=LocalAccountSession.capture(i);
        var list=storiesAdapter.storiesList;
        list.currentAccount=i; list.dialogId=dialog_id; list.preloading=true;
        var empty=page.emptyView;
        check(updateProfilePostsEmpty(page,list)&&!empty.progress&&"3".equals(empty.title.text));
        var info=new TLRPC.UserFull();
        info.id=dialog_id+1;
        setUserInfo(info);
        check("3".equals(empty.title.text));
        info.id=dialog_id;
        setUserInfo(info);
        check("1".equals(empty.title.text)&&"2".equals(empty.subtitle.text)&&!empty.progress);
        list.preloading=false; list.loading=true;
        list.messageObjects.add(11);
        check(storiesAdapter.getItemCount()==1);
        connected=false;
        check(storiesAdapter.getItemCount()==1);
        connected=true;
        list.loadedObjects.add(11); list.totalCount=6;
        check(storiesAdapter.getItemCount()==6);
        list.messageObjects.clear(); list.loadedObjects.clear(); list.totalCount=-1;
        info.stories_pinned_available=true;
        setUserInfo(info);
        check("3".equals(empty.title.text)&&empty.subtitle.text.isEmpty());
        list.loading=false; list.error=true;
        check(updateProfilePostsEmpty(page,list)&&"4".equals(empty.title.text));
        list.error=false; list.totalCount=0; list.done=true;
        check(updateProfilePostsEmpty(page,list)&&"1".equals(empty.title.text));
        list.messageObjects.add(12);
        list.type=StoriesController.StoriesList.TYPE_BOTS;
        check(!updateProfilePostsEmpty(page,list)&&storiesAdapter.getItemCount()==0);
        list.type=StoriesController.StoriesList.TYPE_PINNED; list.albumId=5;
        check(!updateProfilePostsEmpty(page,list)&&storiesAdapter.getItemCount()==0);
        list.albumId=0; list.dialogId++;
        check(!updateProfilePostsEmpty(page,list));
        list.dialogId--; list.currentAccount=(i+1)%30;
        check(!updateProfilePostsEmpty(page,list));
        list.currentAccount=i;
        check(storiesAdapter.getItemCount()==1);
        MediaPage pinnedPage=page;
        runArchive(i);
        page=pinnedPage;
        check(storiesAdapter.getItemCount()==0);
        empty.title.text="untouched";list.messageObjects.clear();
        updateProfilePostsEmpty(page,list);
        check("untouched".equals(empty.title.text));
        u.owner++;
        check(!profilePostLogin.isCurrent());
    }
    public static void main(String[] args){
        for(int i=0;i<30;i++)new ProfilePostsTest().run(i);
        System.out.println("PASS "+checks+" profile post checks across 30 slots, grid reuse, cached rows, loading/error/empty, archive, album and login changes (host doubles)");
    }
}
"""


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jdk", required=True, type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="wg-profile-posts-") as tmp:
        source = Path(tmp) / "ProfilePostsTest.java"
        source.write_text(production(), encoding="utf-8")
        subprocess.run([str(args.jdk / "bin/java"), "-Dfile.encoding=UTF-8", str(source)], check=True, timeout=45)
