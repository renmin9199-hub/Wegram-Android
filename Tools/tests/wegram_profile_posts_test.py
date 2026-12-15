#!/usr/bin/env python3
"""Exercise profile post display and cache counts using production Java methods with host views."""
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
    assert "updateProfilePostsEmpty(mediaPage, storiesList)" in layout
    assert "updateProfilePostsEmpty(mediaPages[a], storiesAdapter.storiesList)" in layout
    assert "adapter.load(false);" in layout and "storiesList.load(force, count);" in adapter
    sources = {
        "LOGIN": login[login.index("public record LocalAccountSession"):],
        "STORY": "\n".join(method(stories, signature) for signature in
                           ("public boolean isOnlyCache(", "public boolean isFull(", "public boolean isLoading(",
                            "public boolean isError(", "public int getCount(")),
        "COUNT": method(adapter, "public int getItemCount("),
        "DISPLAY": "\n".join(method(layout, signature) for signature in
                             ("public void setUserInfo(", "private boolean isProfilePosts(",
                              "private boolean updateProfilePostsEmpty(")),
    }
    source = HARNESS
    for tag, text in sources.items():
        source = source.replace("// " + tag, text)
    return source


HARNESS = r"""
import java.util.*;

class ProfilePostsTest {
    static final int TAB_STORIES=8, TAB_ARCHIVE=9;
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
            static final int TYPE_PINNED=0;
            int albumId, type, currentAccount, totalCount=-1;
            long dialogId;
            boolean done, preloading, loading, error, showPhotos=true, showVideos=true;
            List<Integer> loadedObjects=new ArrayList<>(), messageObjects=new ArrayList<>();
            boolean canLoad(){return true;}
            // STORY
        }
    }
    static class R {static class string {
        static final int NoPublicStoriesTitle2=1,NoStoriesSubtitle2=2,Loading=3,ErrorOccurred=4;
    }}
    static String getString(int id){return String.valueOf(id);}
    static class Label {String text; void setText(String value){text=value;}}
    static class StickerEmptyView {
        Label title=new Label(), subtitle=new Label();
        boolean progress=true;
        void showProgress(boolean show,boolean animated){progress=show;}
    }
    static class MediaPage {int selectedType=TAB_STORIES; StickerEmptyView emptyView=new StickerEmptyView();}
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
        list.type=1;
        check(!updateProfilePostsEmpty(page,list)&&storiesAdapter.getItemCount()==0);
        list.type=0; list.albumId=5;
        check(!updateProfilePostsEmpty(page,list)&&storiesAdapter.getItemCount()==0);
        list.albumId=0; page.selectedType=TAB_ARCHIVE;
        check(!updateProfilePostsEmpty(page,list));
        page.selectedType=TAB_STORIES; list.dialogId++;
        check(!updateProfilePostsEmpty(page,list));
        list.dialogId--; list.currentAccount=(i+1)%30;
        check(!updateProfilePostsEmpty(page,list));
        list.currentAccount=i;
        check(storiesAdapter.getItemCount()==1);
        u.generation++;
        check(storiesAdapter.getItemCount()==0);
        empty.title.text="untouched";list.messageObjects.clear();
        updateProfilePostsEmpty(page,list);
        check("untouched".equals(empty.title.text));
        u.owner++;
        check(!profilePostLogin.isCurrent());
    }
    public static void main(String[] args){
        for(int i=0;i<30;i++)new ProfilePostsTest().run(i);
        System.out.println("PASS "+checks+" profile post checks across 30 slots, cached rows, unknown/empty, archive, album and login changes (host doubles)");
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
