"""Host simulations for offline News edits, feed retries, Following and the managed chat list."""

import argparse
from pathlib import Path
import subprocess
import tempfile
import xml.etree.ElementTree as ET

MAIN = Path(__file__).resolve().parents[2] / "TMessagesProj/src/main"


def source(path):
    return (MAIN / "java/org/telegram" / (path + ".java")).read_text(encoding="utf-8")


def section(text, start, end):
    begin = text.index(start)
    return text[begin:text.index(end, begin)]


def fixture():
    activity = source("ui/NewsActivity")
    ns = source("ui/NewsSettings")
    mg = source("ui/ManagedChatsActivity")
    nf = source("messenger/WegramNewsFollowing")
    mc = source("messenger/MessagesController")
    login = source("messenger/LocalAccountSession")
    too_long = section(mc, "else if (res instanceof TLRPC.TL_updates_channelDifferenceTooLong)", "getMessagesStorage().overwriteChannel(")
    assert "newDialogType != 1" in too_long and "res.messages.get(a)" in too_long
    assert "collectFollowingPost(" in too_long and "WegramNewsFollowing.acceptSubscribedPosts(" in too_long
    assert "if (!login.isCurrent()) return;" in too_long
    assert "ChatObject.isForum(" in mg and "? new TopicsFragment(args) : new ChatActivity(args)" in mg
    assert ".add(NotificationCenter.didUpdateConnectionState)" in mg
    assert "&& matchesQuery(chat, query)" in mg and "scanPending = pending;" in mg
    assert "page != FOLLOWING && feeds[page].error" in activity
    assert "item.id == RETRY) retryFeed(page)" in activity
    rows = section(activity, "private UniversalRecyclerView createFeedList(", "else if (item.id == RETRY)")
    assert rows.index("LoadState.LOADING") < rows.index("WgNewsFollowingEmpty")
    assert "UItem.asFlicker" in section(rows, "LoadState.LOADING", "WgNewsFollowingEmpty")
    assert "UItem.asButton(RETRY," in section(rows, "WgNewsNetworkError", "else if (isFullPageLoading(page))")
    assert rows.index("items.add(FeedItemCell.Factory.of(message") < rows.index("WgNewsNetworkError")
    assert "new Snapshot(rules, Collections.emptyList(), true)" in nf
    assert activity.count("NewsSettings.applySnapshot(") == 2
    assert "this::onInterestsSuperseded" in section(activity, "private void saveCategories()", "private void openMessage(")
    for folder in ("values", "values-zh", "values-zh-rCN", "values-zh-rTW"):
        res = ET.parse(MAIN / "res" / folder / "wegram_news_recovery.xml")
        assert res.findtext("./string[@name='WgNewsNetworkError']")
    return (HARNESS.replace("@SESSION@", login[login.index("public record LocalAccountSession"):])
            .replace("@NEWS@", section(ns, "public class NewsSettings", "/** Read all missing entities")
                     .replace("public class NewsSettings", "static class NewsSettings"))
            .replace("@INTERESTS@", section(ns, "private TL_feed.TL_interestCategories interests;", "/** AI first"))
            .replace("@RETRY@", section(activity, "private void retryFeed(", "private UniversalRecyclerView createFeedList("))
            .replace("@SUPERSEDED@", section(activity, "private void onInterestsSuperseded()", "private void saveCategories()"))
            .replace("@SEARCH@", section(activity, "private void search(String query)", "@Override public boolean onBackPressed"))
            .replace("@MANAGED@", section(mg, "public void didReceivedNotification(", "@Override\n    public void onResume()"))
            .replace("@POSTS@", section(mc, "private static final class FollowingPostUpdates", "public static boolean isSupportUser"))
            .replace("@SNAPSHOT@", section(nf, "public enum LoadState", "private static boolean dataExists()")))


HARNESS = r"""
import java.util.*;
import java.util.concurrent.atomic.AtomicReference;
class NewsRecoveryTest {
    static class UserConfig {
        static int MAX_ACCOUNT_COUNT = 30, selectedAccount = 29;
        static UserConfig[] configs = new UserConfig[30];
        long owner = 8000000001L, generation = 51;
        static UserConfig getInstance(int i) {
            if (configs[i] == null) configs[i] = new UserConfig();
            return configs[i];
        }
        long getClientUserId() { return owner; }
        long getLocalDataSession(long id) { return owner == id ? generation : 0; }
    }
    @SESSION@
    static class NotificationCenter {
        interface NotificationCenterDelegate { void didReceivedNotification(int id, int account, Object... args); }
        static int didUpdateConnectionState = 5, newsSettingsUpdated = 6;
        static NotificationCenter center = new NotificationCenter();
        static NotificationCenter getInstance(int a) { return center; }
        void postNotificationName(int id) {}
        void addWeakObserver(NotificationCenterDelegate d, int id) {}
    }
    static class AndroidUtilities {
        static void runOnUIThread(Runnable r) { r.run(); }
        static void runOnUIThread(Runnable r, long delay) { r.run(); }
        static void cancelRunOnUIThread(Runnable r) {}
    }
    static class NewsHints {
        static void setArchiveAnswered(int a) {} static void setFoldersAnswered(int a) {} static void setTranslateAnswered(int a) {}
    }
    static class Looper { static int myLooper() { return 1; } static int getMainLooper() { return 1; } }
    static class TextUtils {
        static boolean isEmpty(String s) { return s == null || s.isEmpty(); }
        static boolean equals(String a, String b) { return Objects.equals(a,b); }
    }
    static class FileLog { static void e(Exception e) { throw new AssertionError(e); } }
    static class NewsTranslator { static String target(int a) { return "fr"; } static void onLogout(int i) {} }
    static class Utilities { interface Callback<T> { void run(T t); } }
    static class SharedPreferences {
        int mask; Map<String, String> values = new HashMap<>();
        String getString(String k, String fallback) { return values.getOrDefault(k, fallback); }
        int getInt(String k,int fallback) { return mask; }
        SharedPreferences edit() { return this; }
        SharedPreferences putInt(String k,int value) { mask = value; return this; }
        SharedPreferences putString(String k,String value) { values.put(k,value); return this; }
        void apply() {}
    }
    static class WegramLocal {
        static Map<Long, SharedPreferences> prefs = new HashMap<>();
        static SharedPreferences settings(String name, long owner) { return prefs.computeIfAbsent(owner, id -> new SharedPreferences()); }
    }
    static class SerializedData {
        static Map<Integer, List<Object>> all = new HashMap<>();
        List<Object> fields = new ArrayList<>(); int index;
        SerializedData() {} SerializedData(byte[] bytes) { fields = all.get((int)bytes[0]); }
        void writeBool(boolean b) { fields.add(b); } void writeString(String s) { fields.add(s); }
        void writeInt32(int i) { fields.add(i); }
        boolean readBool(boolean strict) { return (boolean)fields.get(index++); }
        String readString(boolean strict) { return (String)fields.get(index++); }
        int readInt32(boolean strict) { return (int)fields.get(index++); }
        byte[] toByteArray() { int id=all.size()+1; all.put(id,fields); return new byte[]{(byte)id}; }
        void cleanup() {}
    }
    static class Base64 {
        static int DEFAULT,NO_WRAP;
        static String encodeToString(byte[] b, int t) { return Byte.toString(b[0]); }
        static byte[] decode(String s,int t) { return new byte[]{Byte.parseByte(s)}; }
    }
    static class TLObject {}
    static class TLRPC {
        static class TL_boolTrue extends TLObject {}
        static class Chat { long id; String username, title; boolean min,broadcast,megagroup,left,kicked; }
        static class Message { boolean post,out; int date,id; TL_peerChannel peer_id; }
        static class TL_message extends Message {}
        static class TL_peerChannel { long channel_id; }
    }
    static class ChatObject {
        static String getPublicUsername(TLRPC.Chat c) { return c.username; }
        static boolean isChannel(TLRPC.Chat c) { return c.broadcast; }
        static boolean isNotInChat(TLRPC.Chat c) { return c.left; }
        static boolean isKickedFromChat(TLRPC.Chat c) { return c.kicked; }
    }
    static class MessageObject { static boolean isEphemeralMessageId(int id) { return id == 999; } }
    @POSTS@
    static class TL_feed {
        static class FeedSettings extends TLObject {
            boolean exclude_archive,open_added; ArrayList<Integer> filter_ids = new ArrayList<>();
            String for_you_translate_to_lang; ArrayList<String> for_you_do_not_translate_langs;
        }
        static class FeedMessages extends TLObject { FeedSettings settings; }
        static class TL_feedMessages extends FeedMessages {}
        static class TL_feedMessagesNotModified extends FeedMessages {}
        static class TL_feed_getSettings extends TLObject {}
        static class FeedSourcesSettings extends FeedSettings {}
        static class TL_feed_getFeed extends TLObject { int limit; FeedSourcesSettings settings; }
        static class TL_feed_setForYouSettings extends TLObject { String translate_to_lang; ArrayList<String> do_not_translate_langs; }
        static class TL_feed_setSelectedTab extends TLObject { boolean open_added; }
        static class TL_feed_setInterestCategories extends TLObject { ArrayList<Integer> category_ids = new ArrayList<>(); }
        static class InterestCategories {
            static TL_interestCategories TLdeserialize(SerializedData d, int id, boolean strict) {
                TL_interestCategories out = new TL_interestCategories(); out.selected.add(d.readInt32(false)); return out;
            }
        }
        static class TL_interestCategories extends InterestCategories {
            ArrayList<Integer> selected = new ArrayList<>();
            void serializeToStream(SerializedData data) { data.writeInt32(0); data.writeInt32(selected.get(0)); }
        }
    }
    static class ConnectionsManager {
        static int ConnectionStateConnected = 3;
        int state;
        interface Callback { void answer(TLObject result, Object error); }
        static ConnectionsManager cm = new ConnectionsManager();
        List<Callback> replies = new ArrayList<>(); List<TLObject> requests = new ArrayList<>();
        static ConnectionsManager getInstance(int a) { return cm; }
        int getConnectionState() { return state; }
        void sendRequest(TLObject req, Callback cb) { requests.add(req); replies.add(cb); }
        void fail(int n) { replies.get(n).answer(null, "offline"); }
    }
    @NEWS@
    @INTERESTS@
    }

    static class WegramNewsFollowing {
        static boolean canUseOfficialNews(int a) {return true;}
        static class Session {
            int account; long owner,generation;
            Session(int a) { account=a; owner=UserConfig.getInstance(a).owner; generation=UserConfig.getInstance(a).generation; }
            boolean active() { return UserConfig.getInstance(account).getLocalDataSession(owner)==generation; }
            boolean same(Session s) { return s!=null && account==s.account && owner==s.owner && generation==s.generation; }
        }
        static class Rules { List<String> words = List.of("match"); Session session; }
        static class Snapshot {
            Session session; boolean failed;
            Snapshot(Rules r, List<?> posts) { session=r.session; }
        }
        static AtomicReference<Session> requested = new AtomicReference<>();
        static AtomicReference<Snapshot> snapshot = new AtomicReference<>();
        static Session current(int a) { return new Session(a); }
        static Rules rules(Session s) { Rules r = new Rules(); r.session=s; return r; }
        static void publish(Session s) { snapshot.set(new Snapshot(rules(s),List.of())); }
        static class Storage { static ArrayDeque<Runnable> QUEUE=new ArrayDeque<>(); }
        @SNAPSHOT@
    }
    static class FeedState {
        boolean error,loading,loaded,endReached,refreshPending,retryRefresh;
        ArrayList<Object> items=new ArrayList<>(),messageKeys=new ArrayList<>(),albums=new ArrayList<>(),recs=new ArrayList<>(),postIds=new ArrayList<>();
        Object emptyView;
    }
    static class News {
        int currentAccount=29, SEARCH=3, FOLLOWING=2, calls;
        boolean followingLoaded=true, destroyed, valid=true, refresh;
        boolean savingCategories;
        Set<Integer> selectedCategories = new HashSet<>(), savedCategories = new HashSet<>();
        int buttonUpdates;
        void updateInterestsButton(boolean animate) { buttonUpdates++; }
        @SUPERSEDED@
        String searchQuery="alpha"; Runnable searchRunnable;
        FeedState[] feeds={new FeedState(),new FeedState(),new FeedState(),new FeedState()};
        boolean sameNewsLogin(){return valid;}
        void updateFollowing() {} void cancelStalePrefetches(int page) {} void update(FeedState s) {} void updateSearchResultsVisible(){}
        void loadFeed(int page, boolean refresh){calls++;this.refresh=refresh;feeds[page].error=false;}
        @RETRY@
        @SEARCH@
    }
    static class Managed {
        int currentAccount=29, refreshes; boolean valid=true,scanPending; String query="";
        long[] requestedOffset={12,43};
        void readCacheCounts() {} void requestRefresh(){refreshes++;}
        boolean isCurrentOwner(){return valid;}
        ConnectionsManager getConnectionsManager(){return ConnectionsManager.cm;}
        @MANAGED@
    }

    static void saves() {
        int a=29;
        ConnectionsManager cm=ConnectionsManager.cm;
        NewsSettings s=NewsSettings.get(a);
        long stale=s.revision;
        s.includeArchive=false; s.edited(NewsSettings.SOURCES);
        NewsSettings.saveSources(a,null);
        s.translateEnabled=true; s.translateTarget="fr"; s.edited(NewsSettings.TRANSLATION);
        NewsSettings.saveForYou(a,null);
        NewsSettings.setSelectedTab(a,true);
        s.interests = new TL_feed.TL_interestCategories(); s.interestsRead=true;
        NewsSettings.saveInterests(a,Set.of(10),null);
        for(int i=0;i<4;i++) cm.fail(i);
        NewsSettings.apply(a,new TL_feed.FeedSettings());
        assert s.pending==15 && !s.includeArchive && s.translateEnabled && s.openAdded;
        NewsSettings.instances[a]=null;
        s=NewsSettings.get(a);
        assert s.pending==15 && !s.includeArchive && s.translateEnabled && s.openAdded;
        assert NewsSettings.getInterests(a).selected.equals(List.of(10));
        cm.state=3;
        s.didReceivedNotification(5,0);
        assert cm.requests.size()==4;
        s.didReceivedNotification(5,a);s.didReceivedNotification(5,a);
        assert cm.requests.size()==8;
        assert ((TL_feed.TL_feed_getFeed)cm.requests.get(4)).settings.exclude_archive;
        assert ((TL_feed.TL_feed_setForYouSettings)cm.requests.get(5)).translate_to_lang.equals("fr");
        assert ((TL_feed.TL_feed_setSelectedTab)cm.requests.get(6)).open_added;
        assert ((TL_feed.TL_feed_setInterestCategories)cm.requests.get(7)).category_ids.equals(List.of(10));
        TL_feed.TL_feedMessages ack=new TL_feed.TL_feedMessages();ack.settings=new TL_feed.FeedSettings();
        cm.replies.get(4).answer(ack,null);
        cm.replies.get(6).answer(new TL_feed.FeedSettings(),null);
        cm.replies.get(7).answer(new TLRPC.TL_boolTrue(),null);
        assert s.pending==2;
        NewsSettings.applySnapshot(a,s.login.owner(),s.login.generation(),stale,new TL_feed.FeedSettings());
        assert !s.includeArchive && s.openAdded;
        s.translateTarget="de";s.edited(NewsSettings.TRANSLATION);
        NewsSettings.saveForYou(a,null);
        cm.replies.get(5).answer(new TL_feed.FeedSettings(),null);
        assert s.pending==2 && s.translateTarget.equals("de");
        cm.fail(8);
        UserConfig.getInstance(a).generation++;
        s.didReceivedNotification(5,a);
        assert cm.requests.size()==9;
        UserConfig.getInstance(a).owner++;
        NewsSettings replacement=NewsSettings.get(a);
        assert replacement.pending==0 && replacement.includeArchive;
    }
    static void overlappingInterests() {
        int a = 29;
        News feed = new News();
        NewsSettings s = NewsSettings.get(a);
        s.interests = new TL_feed.TL_interestCategories();
        s.interestsRead = true;
        ConnectionsManager cm = ConnectionsManager.cm;
        int first = cm.requests.size();
        ArrayList<Boolean> results = new ArrayList<>();
        feed.savingCategories = true;
        feed.selectedCategories.add(1);
        NewsSettings.saveInterests(a, feed.selectedCategories, results::add, feed::onInterestsSuperseded);
        // The gear opens settings while the feed's save is still in the network queue.
        NewsSettings.saveInterests(a, Set.of(2), results::add);
        assert !feed.savingCategories && feed.buttonUpdates == 1 && results.isEmpty();
        assert feed.selectedCategories.equals(Set.of(2)) && feed.savedCategories.equals(Set.of(2));
        cm.replies.get(first + 1).answer(new TLRPC.TL_boolTrue(), null);
        cm.fail(first);
        assert results.equals(List.of(true)) && s.pending == 0 && feed.buttonUpdates == 1;
        assert NewsSettings.getInterests(a).selected.equals(List.of(2));
        NewsSettings.saveInterests(a, Set.of(3), results::add, feed::onInterestsSuperseded);
        cm.fail(first + 2);
        assert results.equals(List.of(true, false)) && s.pending == NewsSettings.INTERESTS;
        NewsSettings.saveInterests(a, Set.of(4), results::add, feed::onInterestsSuperseded);
        assert feed.buttonUpdates == 1; // a completed failure must release its old replacement callback
        UserConfig.getInstance(a).generation++;
        UserConfig.getInstance(a).owner++;
        NewsSettings next = NewsSettings.get(a);
        next.interests = new TL_feed.TL_interestCategories();
        next.interestsRead = true;
        NewsSettings.saveInterests(a, Set.of(5), results::add);
        cm.replies.get(first + 3).answer(new TLRPC.TL_boolTrue(), null);
        assert feed.buttonUpdates == 1 && results.equals(List.of(true, false));
        assert next.pending == NewsSettings.INTERESTS && next.interests.selected.equals(List.of(5));
    }
    public static void main(String[] args) {
        saves();
        overlappingInterests();
        News n=new News(); n.search("alpha"); assert n.calls==0;
        n.feeds[3].error=true; n.search("alpha"); assert n.calls==1 && n.refresh;
        n.feeds[1].items.add("keep");n.feeds[1].error=true;n.retryFeed(1);n.retryFeed(1);
        assert n.calls==2 && !n.refresh && n.feeds[1].items.size()==1;
        n.valid=false;n.feeds[1].error=true;n.retryFeed(1);assert n.calls==2;
        WegramNewsFollowing.load(29);WegramNewsFollowing.load(29);
        assert WegramNewsFollowing.loadState(29)==WegramNewsFollowing.LoadState.LOADING;
        assert WegramNewsFollowing.Storage.QUEUE.size()==1;
        WegramNewsFollowing.Storage.QUEUE.remove().run();
        assert WegramNewsFollowing.loadState(29)==WegramNewsFollowing.LoadState.READY;
        WegramNewsFollowing.snapshot.get().failed=true;
        n.valid=true;n.retryFeed(2);n.retryFeed(2);
        assert WegramNewsFollowing.Storage.QUEUE.size()==1;
        Managed m=new Managed();m.didReceivedNotification(5,29);assert m.refreshes==0;
        m.scanPending=true;m.didReceivedNotification(5,28);assert m.refreshes==0;
        m.didReceivedNotification(5,29);assert m.refreshes==1 && m.requestedOffset[1]==Long.MIN_VALUE;
        m.valid=false;m.didReceivedNotification(5,29);assert m.refreshes==1;
        TLRPC.Chat chat=new TLRPC.Chat(); chat.username="Wegram";chat.title="Example";
        assert Managed.matchesQuery(chat,"examp") && Managed.matchesQuery(chat,"@wegram") && !Managed.matchesQuery(chat,"never");
        chat.id=88;chat.broadcast=true;
        TLRPC.TL_message msg=new TLRPC.TL_message();msg.peer_id=new TLRPC.TL_peerChannel(); msg.peer_id.channel_id=88;
        msg.post=true;msg.id=4;msg.date=5;
        assert collectFollowingPost(null,msg,chat).posts.size()==1;
        chat.megagroup=true;assert collectFollowingPost(null,msg,chat)==null;
        chat.megagroup=false;chat.left=true;assert collectFollowingPost(null,msg,chat)==null;
        chat.left=false;msg.out=true;assert collectFollowingPost(null,msg,chat)==null;
        System.out.println("PASS News dirty saves, superseded interest UI, account isolation, stale snapshots, feed/search retries, Following and managed scan recovery");
    }
}
"""


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--jdk", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="wegram-news-recovery-") as tmp:
        file = Path(tmp, "NewsRecoveryTest.java")
        file.write_text(fixture().replace("Storage.QUEUE.execute(", "Storage.QUEUE.add("), encoding="utf-8")
        subprocess.run([args.jdk / "bin/javac", "-encoding", "UTF-8", "-d", tmp, file], check=True, timeout=45)
        subprocess.run([args.jdk / "bin/java", "-ea", "-cp", tmp, "NewsRecoveryTest"], check=True, timeout=35)
