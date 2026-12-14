"""Run production account-scoping methods against synthetic logins and private temporary data."""
import argparse
from pathlib import Path
import re
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parents[2]
JAVA = ROOT / "TMessagesProj/src/main/java/org/telegram"


def method(path, signature):
    text = (JAVA / (path + ".java")).read_text(encoding="utf-8")
    start = text.index(signature)
    brace = text.index("{", start)
    depth = 0
    for token in re.finditer(r'"(?:\\.|[^"\\])*"|//[^\n]*|/\*.*?\*/|[{}]', text[brace:], re.S):
        depth += (token[0] == "{") - (token[0] == "}")
        if depth == 0:
            return text[start:brace + token.end()]
    raise ValueError(signature)


HARNESS = r'''
import java.io.*;
import java.nio.charset.StandardCharsets;
import java.nio.file.*;
import java.util.*;

class BotAndNews {
    static int checks;
    static void check(boolean ok, String name) {
        if (!ok) throw new AssertionError(name);
        checks++;
    }
    static class UserConfig {
        static final int MAX_ACCOUNT_COUNT = 30;
        static int selectedAccount = 2;
        boolean missingToken;
        String getNotificationSessionId() { return missingToken ? null : "login-" + generation; }
        static final UserConfig[] slots = new UserConfig[MAX_ACCOUNT_COUNT];
        static final Set<Integer> dormant = new HashSet<>();
        static boolean isAccountActivated(int slot) { return dormant.contains(slot) || slots[slot].owner > 0; }
        final long owner, generation;
        UserConfig(long owner, long generation) { this.owner = owner; this.generation = generation; }
        static UserConfig getInstance(int slot) { return slots[slot]; }
        long getClientUserId() { return owner; }
        long getLocalDataSession(long id) { return id == owner ? generation : 0; }
    }
    @LOGIN@
    static class Context {}
    static class R { static class string { static final int WebErrorInfo = 1; } }
    static class LocaleController { static String getString(int id) { return "error"; } }
    static class Toast {
        static final int LENGTH_SHORT = 0;
        static int count;
        static Toast makeText(Context context, String s, int duration) { return new Toast(); }
        void show() { count++; }
    }
    interface ValueCallback<T> { void onReceiveValue(T value); }
    static class WebView {
        String name = "Default";
        int loads;
        WebView() {}
        WebView(Context context) {}
        Context getContext() { return new Context(); }
        public void loadUrl(String url) { loads++; }
        public void loadUrl(String url, Map<String, String> headers) { loads++; }
        public void postUrl(String url, byte[] data) { loads++; }
        public void loadData(String data, String mimeType, String encoding) { loads++; }
        public void loadDataWithBaseURL(String url,String data,String type,String encoding,String history) { loads++; }
        public void evaluateJavascript(String script, ValueCallback<String> callback) { loads++; }
        public void reload() { loads++; }
        public void destroy() {}
    }
    static class WebViewFeature {
        static final String MULTI_PROFILE="profiles", DELETE_BROWSING_DATA="data";
        static boolean enabled = true;
        static boolean unavailable;
        static boolean isFeatureSupported(String key) {
            if (unavailable) throw new IllegalStateException("provider unavailable");
            return enabled;
        }
    }
    static class CookieManager {
        int writes;
        void setAcceptCookie(boolean accept) { writes++; }
        void setAcceptThirdPartyCookies(WebView view, boolean accept) { writes++; }
        int removals;
        static CookieManager shared = new CookieManager();
        static CookieManager getInstance() { return shared; }
        void removeAllCookies(java.util.function.Consumer<Boolean> done) {
            removals++;
            if (done != null) done.accept(true);
        }
        void flush() {}
    }
    static class Storage { int clears; void deleteAllData() { clears++; } }
    static class WebStorageCompat {
        static void deleteBrowsingData(Storage s, Runnable done) { s.clears++; done.run(); }
    }
    static class Profile {
        String name;
        CookieManager cookies = new CookieManager();
        Storage storage = new Storage();
        Profile(String name) {this.name = name;}
        String getName() {return name;}
        CookieManager getCookieManager() {return cookies;}
        Storage getWebStorage() {return storage;}
    }
    static class ProfileStore {
        static ProfileStore instance = new ProfileStore();
        static ProfileStore getInstance() { return instance; }
        Map<String,Profile> profiles = new HashMap<>();
        List<String> getAllProfileNames() { return new ArrayList<>(profiles.keySet()); }
        Profile getProfile(String name) { return profiles.get(name); }
        Set<String> idle = new HashSet<>();
        boolean deleteProfile(String name) {
            if (idle.contains(name)) return profiles.remove(name) != null;
            throw new IllegalStateException("in use");
        }
    }
    static class WebViewCompat {
        static boolean rejectWrite, rejectRead, ignoreWrite;
        static void setProfile(WebView view,String name) {
            if (rejectWrite) throw new IllegalStateException("setProfile failed");
            if (ignoreWrite) return;
            view.name = name;
            ProfileStore.instance.profiles.computeIfAbsent(name,Profile::new);
        }
        static Profile getProfile(WebView view) {
            if (rejectRead) throw new IllegalStateException("getProfile failed");
            return ProfileStore.instance.getProfile(view.name);
        }
    }
    static @PROFILE@
    static @ACCOUNT_VIEW@
    static @RANK@
    static class ArticleViewer {}
    static class BottomSheetTabs {
        static HashMap<Integer, ArrayList<WebTabData>> tabs = new HashMap<>();
        static class WebTabData { ArticleViewer articleViewer; }
        boolean removeTab(int account, WebTabData tab, boolean destroy) {
            tabs.get(account).remove(tab);
            return tabs.get(account).isEmpty();
        }
        @SPARSE@
    }
    static class SharedPreferences {
        final Map<String, Object> data = new HashMap<>();
        boolean getBoolean(String key, boolean fallback) { return (boolean)data.getOrDefault(key, fallback); }
        Editor edit() { return new Editor(); }
        class Editor {
            Editor putBoolean(String key, boolean value) { data.put(key, value); return this; }
            Editor putStringSet(String key, Set<String> values) { data.put(key, values); return this; }
            Editor clear() { data.clear(); return this; }
            void apply() {}
        }
    }
    static class WegramLocal {
        static Map<String, SharedPreferences> all = new HashMap<>();
        static SharedPreferences settings(String section, long id) {
            return all.computeIfAbsent(section+"_"+id, k -> new SharedPreferences());
        }
    }
    static class BotLocation {
        static final String PREF = "bot_location";
        final long botId = 44;
        LocalAccountSession login = LocalAccountSession.capture(2);
        boolean granted, requested;
        List<Runnable> listeners = new ArrayList<>();
        boolean appHasPermission() { return true; }
        @LOCATION@
    }
    static class FileDownload {
        String toJSON() { return "fake"; }
    }
    static class BotDownloads {
        static final String PREF = "bot_downloads";
        LocalAccountSession login = LocalAccountSession.capture(2);
        long botId = 44;
        List<FileDownload> files = List.of(new FileDownload());
        @DOWNLOADS@
    }
    static class TextUtils {
        static boolean equals(String left, String right) { return Objects.equals(left,right); }
    }
    static class BotStorage {
        File getDir() { return new File("."); }
        LocalAccountSession login = LocalAccountSession.capture(2);
        long user_id = login.owner(), bot_id = 44;
        boolean secured;
        String storage_id = "selected";
        static class ApplicationLoader {
            static final ApplicationLoader applicationContext = new ApplicationLoader();
            File getFilesDir(){return new File(".");}
        }
        static class JSONObject extends HashMap<String,JSONObject> {
            long owner;
            JSONObject(long owner) {this.owner=owner;}
            Iterator<String> keys(){return keySet().iterator();}
            JSONObject optJSONObject(String key){return get(key);}
            long optLong(String key){return owner;}
        }
        static JSONObject config = new JSONObject(0);
        static JSONObject readIndex(){return config;}
        static void writeIndex(JSONObject next){config=next;}
        @STORAGE@
    }
    static class NewsTranslator { static void onLogout(int account) {} }
    static class NewsSettings {
        static NewsSettings[] instances = new NewsSettings[30];
        final LocalAccountSession login;
        final SharedPreferences preferences;
        int loads;
        void read() { loads++; }
        @NEWS@
    }
    @BIOMETRY@
    static Profile priorProfile(int slot, boolean idle, boolean dormant) {
        UserConfig.slots[slot] = new UserConfig(177 + slot,1);
        String name = AccountWebViewProfile.name(LocalAccountSession.capture(slot));
        Profile profile = new Profile(name);
        ProfileStore.instance.profiles.put(name,profile);
        if (idle) ProfileStore.instance.idle.add(name);
        if (dormant) UserConfig.dormant.add(slot);
        UserConfig.slots[slot] = new UserConfig(0,0);
        return profile;
    }
    static void exerciseView(AccountWebView view) {
        view.loadUrl("https://example.test");
        view.loadUrl("https://example.test",Map.of());
        view.postUrl("https://example.test",new byte[0]);
        view.loadData("test","text/html","UTF-8");
        view.loadDataWithBaseURL("https://example.test","test","text/html","UTF-8",null);
        view.evaluateJavascript("0",null);
        view.reload();
    }
    public static void main(String[] args) throws Exception {
        Arrays.setAll(UserConfig.slots, i -> new UserConfig(0,0));
        UserConfig.slots[2] = new UserConfig(101,1);
        Profile sleep1 = priorProfile(24,true,true), sleep2 = priorProfile(25,false,true);
        Profile stale1 = priorProfile(27,true,false), stale2 = priorProfile(28,false,false);
        Context context = new Context();
        ProfileStore profiles = ProfileStore.instance;
        profiles.profiles.put("Default", new Profile("Default"));
        AccountWebView a = new AccountWebView(context,2);
        check(profiles.getProfile(sleep1.name)==sleep1 && profiles.getProfile(sleep2.name)==sleep2
                && sleep2.storage.clears==0, "cold start retains idle and loaded dormant profiles");
        check(profiles.getProfile(stale1.name)==null && stale2.storage.clears==1, "only signed-out profiles retired");
        AccountWebViewProfile.onLogout(25);
        check(sleep2.storage.clears==0, "late logout preserves unloaded active slot");
        AccountWebView dormant = new AccountWebView(context,25);
        check(!dormant.canLoad(), "dormant login cannot take the pre-login path");
        UserConfig.slots[25] = new UserConfig(202,1);
        UserConfig.dormant.remove(25);
        AccountWebView b = new AccountWebView(context,25);
        check(b.canLoad() && WebViewCompat.getProfile(b)==sleep2, "waking login reuses its original profile");
        WebView child = new WebView();
        check(AccountWebViewProfile.attachChild(child,a), "bind popup before handoff");
        check(!a.name.equals(b.name) && a.name.equals(child.name), "two profiles, popup inherits its parent");
        exerciseView(a);
        check(a.loads==7, "all bound entry points navigate");
        WebViewCompat.rejectWrite = true;
        AccountWebView blocked = new AccountWebView(context,2);
        check(!AccountWebViewProfile.attachChild(new WebView(),a), "failed popup bind blocks transport");
        WebViewCompat.rejectWrite = false;
        exerciseView(blocked);
        blocked.enableThirdPartyCookies(true);
        check(!blocked.canLoad() && blocked.loads==0 && Toast.count==1 && CookieManager.shared.writes==0
                && profiles.getProfile("Default").cookies.writes==0, "failed view cannot load or modify shared cookies");
        WebViewCompat.rejectRead = true;
        check(!new AccountWebView(context,2).canLoad() && !AccountWebViewProfile.attachChild(new WebView(),a)
                && AccountWebViewProfile.cookies(a)==null, "profile lookup failure does not fall back");
        WebViewCompat.rejectRead = false;
        WebViewCompat.ignoreWrite = true;
        check(!new AccountWebView(context,2).canLoad(), "provider silently left the default profile");
        WebViewCompat.ignoreWrite = false;
        UserConfig.slots[2].missingToken = true;
        check(!new AccountWebView(context,2).canLoad(), "missing token is not a pre-login page");
        UserConfig.slots[2].missingToken = false;
        WebViewFeature.unavailable = true;
        check(!new AccountWebView(context,2).canLoad(), "feature detection error is not legacy mode");
        WebViewFeature.unavailable = false;
        AccountWebView guest = new AccountWebView(context,7);
        check(guest.canLoad() && !AccountWebViewProfile.attachChild(new WebView(),guest), "pre-login page");
        UserConfig.slots[7] = new UserConfig(707,1);
        check(!guest.canLoad() && new AccountWebView(context,7).canLoad(), "guest page retired on login");
        LocalAccountSession login = LocalAccountSession.capture(2);
        check(AccountWebViewProfile.clear(login, AccountWebViewProfile.Clear.COOKIES), "clear active cookies");
        check(WebViewCompat.getProfile(a).cookies.removals == 1 && WebViewCompat.getProfile(b).cookies.removals == 0,
                "no other cookie jar cleared");
        check(!AccountWebViewProfile.clear(LocalAccountSession.capture(25),AccountWebViewProfile.Clear.SITE_DATA),
                "cannot clear non-selected account");
        WebViewFeature.enabled = false;
        AccountWebView legacy = new AccountWebView(context,2);
        check(legacy.canLoad() && AccountWebViewProfile.attachChild(new WebView(),legacy), "legacy provider compatible");
        legacy.destroy();
        check(!legacy.canLoad(), "destroyed view cannot navigate");
        check(!AccountWebViewProfile.clear(login,AccountWebViewProfile.Clear.COOKIES)
                && CookieManager.shared.removals == 0, "no global fallback clear");
        WebViewFeature.enabled = true;
        BottomSheetTabs tabs = new BottomSheetTabs();
        BottomSheetTabs.WebTabData chosen = new BottomSheetTabs.WebTabData();
        chosen.articleViewer = new ArticleViewer();
        tabs.tabs.put(25,new ArrayList<>(List.of(chosen,new BottomSheetTabs.WebTabData())));
        check(tabs.tryRemoveTabWith(chosen.articleViewer) && tabs.tabs.get(25).size()==1,
                "sparse slot removal succeeds with remaining tabs");
        QueryEntry q1 = new QueryEntry("first", 2), q2 = new QueryEntry("second", 1);
        q1.rank=1.10; q2.rank=1.15;
        ArrayList<QueryEntry> ordered = new ArrayList<>(List.of(q1,q2));
        QueryEntry.sort(ordered, 3);
        check(ordered.get(0) == q2 && Double.isFinite(q2.score(Long.MAX_VALUE)), "fractional score and extreme age");
        BotLocation first = new BotLocation();
        first.granted = first.requested = true;
        first.save();
        BotLocation copy = new BotLocation();
        copy.load();
        check(copy.granted(), "permission persists for original user");
        BotDownloads downloads = new BotDownloads();
        downloads.save();
        downloads.botId = 55;
        downloads.save();
        check(WegramLocal.settings("bot_downloads",101).data.keySet().equals(Set.of("44","55")),
                "one bot must not clear the other bot's download index");
        check(!keyAlias(101,44).equals(keyAlias(202,44)), "biometric key aliases differ by user");
        NewsSettings initial = NewsSettings.get(2);
        check(initial.loads == 1 && initial == NewsSettings.get(2), "same login reuses news instance");
        initial.preferences.data.put("language","zh");
        BotStorage storage = new BotStorage();
        Path ambiguous = Files.writeString(Path.of("44"),"unattributed");
        check(!storage.getFile(null).exists() && Files.readString(ambiguous).equals("unattributed"),
                "unattributed file remains untouched");
        storage.secured = true;
        BotStorage.StorageConfig previous = new BotStorage.StorageConfig();
        previous.user_id = 202;
        previous.storage_id = "another";
        check(!storage.canRestore(previous), "different owner is never offered");
        previous.user_id = 101;
        check(storage.canRestore(previous), "verified same owner can recover another file");
        UserConfig.slots[2] = new UserConfig(202,2);
        WebView c = new AccountWebView(context,2);
        exerciseView(a);
        check(a.loads==7, "old view stays blocked after slot reuse");
        check(!a.name.equals(c.name) && WebViewCompat.getProfile(a).storage.clears == 1
                && WebViewCompat.getProfile(b).storage.clears == 0, "loaded profile retired without touching neighbor");
        check(!AccountWebViewProfile.clear(login, AccountWebViewProfile.Clear.SITE_DATA), "obsolete clear cancelled");
        NewsSettings.onLogout(2);
        NewsSettings replacement = NewsSettings.get(2);
        check(replacement != initial && replacement.preferences.data.isEmpty(), "new owner empty news cache");
        NewsSettings.onLogout(2);
        check(NewsSettings.get(2) == replacement, "late logout must not evict new login");
        check(!first.granted() && !storage.canRestore(previous), "retired session is inactive");
        BotLocation second = new BotLocation();
        second.load();
        check(!second.granted() && !second.requested, "new user must authorize the same bot");
        first.granted = false;
        first.save();
        downloads.botId = 66;
        downloads.save();
        check(WegramLocal.settings("bot_downloads",101).data.size() == 2
                && WegramLocal.settings("bot_downloads",202).data.isEmpty(), "late download ignored");
        UserConfig.slots[2] = new UserConfig(101,3);
        WebView d = new AccountWebView(context,2);
        check(!d.name.equals(a.name), "same UID new login receives a new profile");
        BotLocation returning = new BotLocation();
        returning.load();
        check(returning.granted() && !copy.granted(), "old callback cannot overwrite returning user's grant");
        check(NewsSettings.get(2) != initial && "zh".equals(NewsSettings.get(2).preferences.data.get("language")),
                "returning owner retains only own cache");
        check(!LocalAccountSession.capture(-1).isCurrent(), "invalid slot");
        Path dir = Files.createDirectory(Path.of("apps_storage"));
        String id1=UUID.randomUUID().toString(), id2=UUID.randomUUID().toString();
        BotStorage.config.put(id1,new BotStorage.JSONObject(101));
        BotStorage.config.put(id2,new BotStorage.JSONObject(202));
        for(String name : List.of("101_44","101_44_s","101_44_notes","1010_44","202_44","44",
                id1+"_44_s",id2+"_44_s","other.txt")) Files.writeString(dir.resolve(name),"fixture");
        check(BotStorage.clearDeletedOwner(101), "confirmed deletion");
        check(!Files.exists(dir.resolve("101_44")) && !Files.exists(dir.resolve("101_44_s"))
                && !Files.exists(dir.resolve(id1+"_44_s")), "only owned files removed");
        for(String name : List.of("101_44_notes","1010_44","202_44","44",id2+"_44_s","other.txt"))
            check(Files.exists(dir.resolve(name)), "preserve "+name);
        check(BotStorage.config.keySet().equals(Set.of(id2)), "other secure metadata preserved");
        System.out.println("PASS " + checks + " bot and news account checks");
    }
}
'''


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--jdk", type=Path, required=True)
    args = parser.parse_args()
    sources = {
        "LOGIN": ("messenger/LocalAccountSession", ["public record LocalAccountSession"]),
        "PROFILE": ("ui/web/AccountWebViewProfile", ["public final class AccountWebViewProfile"]),
        "ACCOUNT_VIEW": ("ui/web/AccountWebView", ["public class AccountWebView extends WebView"]),
        "RANK": ("ui/web/AddressBarList", ["class QueryEntry"]),
        "SPARSE": ("ui/ActionBar/BottomSheetTabs", ["public boolean tryRemoveTabWith("]),
        "LOCATION": ("ui/bots/BotLocation", ["public boolean granted()", "public void load()", "public void save()"]),
        "DOWNLOADS": ("ui/bots/BotDownloads", ["public void save()"]),
        "BIOMETRY": ("ui/bots/BotBiometry", ["static String keyAlias("]),
        "STORAGE": ("ui/bots/BotStorage", ["public static class StorageConfig", "private File getFile(String",
                                         "private boolean canRestore(", "private static boolean belongsToOwner(",
                                         "static synchronized boolean clearDeletedOwner("]),
        "NEWS": ("ui/NewsSettings", ["private NewsSettings(", "private static synchronized NewsSettings get(",
                                     "public static synchronized void onLogout("]),
    }
    source = HARNESS
    for tag, (path, signatures) in sources.items():
        source = source.replace("@" + tag + "@", "\n".join(method(path, item) for item in signatures))
    jdk = args.jdk.resolve()
    with tempfile.TemporaryDirectory(prefix="wg-bot-news-", dir=ROOT) as folder:
        fixture = Path(folder) / "BotAndNews.java"
        fixture.write_text(source, encoding="utf-8")
        subprocess.run([jdk / "bin/javac", "-encoding", "UTF-8", "-d", folder, fixture], check=True, cwd=folder)
        subprocess.run([jdk / "bin/java", "-cp", folder, "BotAndNews"], check=True, cwd=folder)


if __name__ == "__main__":
    main()
