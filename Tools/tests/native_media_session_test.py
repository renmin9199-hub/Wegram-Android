"""Run account-owned cache and playback code on a host JVM without Android or network access."""
import argparse
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2] / "TMessagesProj/src/main/java/org/telegram"

HARNESS = r"""
import java.io.File;
import java.util.*;
import java.nio.charset.StandardCharsets;

class NativeMediaCheck {
    static int checks;
    static void check(boolean ok){checks++;if(!ok) throw new AssertionError("check " + checks);}
    static class UserConfig {
        static int selectedAccount;
        void migratePresentationSettings(long owner, long session, SharedPreferences settings) {}
        static final int MAX_ACCOUNT_COUNT=30;
        static UserConfig[] users=new UserConfig[30];
        static UserConfig getInstance(int a){if(users[a]==null)users[a]=new UserConfig();return users[a];}
        long owner, gen;
        void login(long user){owner=user;gen++;}
        long getClientUserId(){return owner;}
        long getLocalDataSession(long id){return id==owner?gen:0;}
        String getNotificationSessionId(){return "session_"+gen;}
        boolean runForLocalDataSession(long uid,long session,java.util.function.BooleanSupplier fn){
            return session!=0 && session==getLocalDataSession(uid) && fn.getAsBoolean();
        }
    }
    static class BaseController {
        final int currentAccount;
        BaseController(int slot){currentAccount=slot;}
        UserConfig getUserConfig(){return UserConfig.getInstance(currentAccount);}
    }
    static class DispatchQueue2 {
        DispatchQueue2(String name){}
        void postRunnable(Runnable r){r.run();}
        void cancelRunnable(Runnable r){}
    }
    @LOGIN@
    static class Utilities {
        static String MD5(String key){return key;}
        static final Queue globalQueue=new Queue();
        static class Queue {
            final ArrayDeque<Runnable> pending=new ArrayDeque<>();
            void postRunnable(Runnable r){pending.add(r);}
            void drain(){while(!pending.isEmpty())pending.remove().run();}
        }
    }
    static class Build {static class VERSION {static final int SDK_INT=36;}}
    static class Context {
        static final int MODE_PRIVATE=0;
        final Map<String,SharedPreferences> stores=new HashMap<>();
        SharedPreferences getSharedPreferences(String k,int mode){return stores.computeIfAbsent(k,name->new SharedPreferences());}
        boolean deleteSharedPreferences(String k){
            check(!Thread.holdsLock(NativeAccountCache.class));
            for(Object lock:NativeAccountCache.slotLocks)check(!Thread.holdsLock(lock));
            stores.remove(k);return true;
        }
    }
    static class WegramLocal {
        static SharedPreferences settings(String key,long user){
            return ApplicationLoader.applicationContext.getSharedPreferences(key+user,0);
        }
    }
    static class ApplicationLoader {static final Context applicationContext=new Context();}
    static class SharedPreferences {
        final HashMap<String,Object> values=new HashMap<>();
        int reads,scans,orderWrites;
        float getFloat(String key,float d){return (Float)values.getOrDefault(key,d);}
        int getInt(String key,int d){return (Integer)values.getOrDefault(key,d);}
        long getLong(String key,long d){return (Long)values.getOrDefault(key,d);}
        String getString(String key,String d){reads++;return (String)values.getOrDefault(key,d);}
        boolean contains(String key){return values.containsKey(key);}
        Map<String,?> getAll(){scans++;return values;}
        Editor edit(){return new Editor();}
        class Editor {
            Editor clear(){values.clear();return this;}
            Editor remove(String k){values.remove(k);return this;}
            Editor putInt(String k,int v){values.put(k,v);return this;}
            Editor putLong(String k,long v){values.put(k,v);return this;}
            Editor putString(String k,String v){if(k.equals("order"))orderWrites++;values.put(k,v);return this;}
            Editor putFloat(String k,float v){values.put(k,v);return this;}
            Editor putBoolean(String k,boolean v){values.put(k,v);return this;}
            void apply(){}
            boolean commit(){
                check(!Thread.holdsLock(NativeAccountCache.class));
                for(Object lock:NativeAccountCache.slotLocks)check(!Thread.holdsLock(lock));
                return true;
            }
        }
    }
    @CACHE@
    @STATS@
    static class MessageObject {
        int currentAccount;
        boolean mediaExists;
        static boolean isVoiceDocument(TLRPC.Document d){return false;}
        static boolean isVideoDocument(TLRPC.Document d){return false;}
        long eventId;
        MessageObject(int a){currentAccount=a;}
        int getId(){return 71;}
        long getDialogId(){return -100009;}
    }
    static class Player {
        MessageObject playingMessageObject;
        int currentPlaylistNum;
        @MATCH@
        @TRAVERSE@
    }
    static class ConnectionsManager {
        static final int ConnectionStateWaitingForNetwork=1;
        static final ConnectionsManager[] accounts=new ConnectionsManager[30];
        static ConnectionsManager getInstance(int slot){return accounts[slot];}
        int state;
        int getConnectionState(){return state;}
    }
    static class TLObject {}
    static class TLRPC {
        static class Document extends TLObject {String localPath; Object key; long id; int dc_id;}
        static class Photo extends TLObject {ArrayList<PhotoSize> sizes;}
        static class FileLocation extends TLObject {Object key; long volume_id; int dc_id, local_id;}
        static class PhotoSize extends TLObject {FileLocation location; int size;}
        static class TL_photoStrippedSize extends PhotoSize {}
        static class TL_photoPathSize extends PhotoSize {}
        static class TL_videoSize extends TLObject {FileLocation location; int size;}
        static class UserProfilePhoto extends TLObject {}
        static class ChatPhoto extends TLObject {}
        static class TL_secureFile extends TLObject {}
    }
    static class WebFile extends TLObject {String mime_type;}
    static class SecureDocument extends TLObject {}
    static class AndroidUtilities {static int getPhotoSize(boolean big){return 1280;}}
    static class TextUtils {static boolean isEmpty(String s){return s==null || s.isEmpty();}}
    static class Loader {
        static final int MEDIA_DIR_CACHE=0,MEDIA_DIR_AUDIO=1,MEDIA_DIR_VIDEO=2,MEDIA_DIR_DOCUMENT=3,MEDIA_DIR_IMAGE=4;
        static final Loader[] accounts=new Loader[30];
        static Loader getInstance(int slot){return accounts[slot];}
        final int slot;
        Loader(int slot){this.slot=slot;}
        Loader getFileDatabase(){return this;}
        String getPath(long id,int dc,int type,boolean queued){return slot+"-"+dc+"-"+id+"-"+type+"-"+queued;}
        File getDirectory(int type){return new File("media-"+type);}
        String getAttachFileName(TLObject attach,String ext){return "default";}
        TLRPC.PhotoSize getClosestPhotoSizeWithSize(ArrayList<TLRPC.PhotoSize> sizes,int max){return sizes.get(0);}
        @PATHS@
    }

    static void switchedPlayback() {
        for(int slot:new int[]{0,29}){
            Loader.accounts[slot]=new Loader(slot);
            ConnectionsManager.accounts[slot]=new ConnectionsManager();
        }
        var d=new TLRPC.Document();d.id=12345678901L;d.dc_id=4;
        for(int slot:new int[]{0,29}){
            var loader=Loader.getInstance(slot);
            var player=new Player();
            var tracks=new ArrayList<>(List.of(new MessageObject(slot),new MessageObject(slot),new MessageObject(slot)));
            tracks.get(2).mediaExists=true;
            player.playingMessageObject=tracks.get(0);
            UserConfig.selectedAccount=29-slot;
            ConnectionsManager.getInstance(slot).state=0;
            ConnectionsManager.getInstance(29-slot).state=ConnectionsManager.ConnectionStateWaitingForNetwork;
            check(!player.traversePlaylist(tracks,1) && player.currentPlaylistNum==1);
            player.currentPlaylistNum=0;
            ConnectionsManager.getInstance(slot).state=ConnectionsManager.ConnectionStateWaitingForNetwork;
            ConnectionsManager.getInstance(29-slot).state=0;
            check(!player.traversePlaylist(tracks,1) && player.currentPlaylistNum==2);
            for(boolean queued:new boolean[]{false,true}){
                check(loader.getPathToAttach(d,null,false,queued).getName().equals(slot+"-4-12345678901-3-"+queued));
            }
        }
        UserConfig.selectedAccount=0;
    }

    public static void main(String[] args) {
        switchedPlayback();
        UserConfig.getInstance(1).login(12345678901L);
        UserConfig.getInstance(10).login(12345678902L);
        var a=NativeAccountCache.get(1);
        var b=NativeAccountCache.get(10);
        check(a.current() && b.current());
        check(!a.positionKey("file").equals(b.positionKey("file")));
        check(a.preferences("uploads")!=b.preferences("uploads"));
        a.preferences("uploads").edit().putString("same_file","A").apply();
        b.preferences("uploads").edit().putString("same_file","B").apply();
        var same=a.positionKey("movie");
        var progress=a.preferences("progress");
        a.savePosition(same,.7f);
        b.savePosition(b.positionKey("movie"),.2f);
        for(int i=0;i<500;i++)a.savePosition(same,.4f);
        check(a.readPosition(same)==.4f && b.readPosition(b.positionKey("movie"))==.2f);
        check(progress.scans==0 && progress.reads==1 && progress.orderWrites==1);
        for(int i=0;i<300;i++)a.savePosition(a.positionKey("play"+i),.8f);
        check(a.readPosition(same)==-1f && a.readPosition(a.positionKey("play299"))==.8f);
        check(progress.values.size()==257 && a.positionOrder.size()==256);
        a.savePosition(a.positionKey("play299"),1f);
        check(!progress.contains(a.positionKey("play299")) && a.positionOrder.size()==255);
        a.updateProgress("quality","HD");a.updateProgress("loop",true);
        check(progress.values.size()==257 && progress.contains("loop") && progress.contains("quality"));
        NativeAccountCache.instances[1]=null;
        a=NativeAccountCache.get(1);
        check(a.readPosition(a.positionKey("play298"))==.8f);
        a.updateProgress("loop",null);
        check(!progress.contains("loop") && a.positionOrder.size()==255);
        var player=new Player();player.playingMessageObject=new MessageObject(1);
        check(!player.isSamePlayingMessage(new MessageObject(10)) && player.isSamePlayingMessage(new MessageObject(1)));
        StatsController left=StatsController.getInstance(1), right=StatsController.getInstance(10);
        left.incrementSentItemsCount(0,0,5);
        check(left.getSentItemsCount(0,0)==5 && right.getSentItemsCount(0,0)==0);
        UserConfig.getInstance(1).login(0);
        NativeAccountCache.retire(1);
        StatsController.retire(1);
        check(!a.current() && !Utilities.globalQueue.pending.isEmpty());
        check(b.preferences("uploads").getString("same_file","").equals("B") && b.current());
        UserConfig.getInstance(1).login(12345678901L);
        var next=NativeAccountCache.get(1);
        next.preferences("uploads").edit().putString("new","replacement").apply();
        Utilities.globalQueue.drain();
        check(progress.values.isEmpty() && a.preferences("uploads").values.isEmpty());
        check(next.preferences("uploads").getString("new","").equals("replacement"));
        a.savePosition(same,.3f);
        check(!a.current() && next.current() && next.readPosition(next.positionKey("movie"))==-1f);
        check(StatsController.getInstance(1).getSentItemsCount(0,0)==0 && StatsController.getInstance(10)==right);
        check(!next.preferences("uploads").contains("same_file"));
        System.out.println("PASS "+checks+" ownership, bounded progress, replay, playback identity and traffic isolation checks.");
    }
}
"""


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--java", default="java")
    parser.add_argument("--javac", help="Accepted for compatibility with the host regression suite")
    args = parser.parse_args()

    def java(name):
        return (ROOT / (name + ".java")).read_text(encoding="utf8")

    fixture = HARNESS
    for tag, file, signature in (
        ("LOGIN", "LocalAccountSession", "public record LocalAccountSession"),
        ("CACHE", "NativeAccountCache", "public final class NativeAccountCache"),
        ("STATS", "StatsController", "public class StatsController"),
    ):
        code = java("messenger/" + file)
        fixture = fixture.replace("@" + tag + "@", "static " + code[code.index(signature):])
    media = java("messenger/MediaController")
    first = media.index("private boolean isSamePlayingMessage(")
    fixture = fixture.replace("@MATCH@", media[first:media.index("\n    }", first)+6])
    first = media.index("private boolean traversePlaylist(")
    fixture = fixture.replace("@TRAVERSE@", media[first:media.index("\n    }", first)+6])
    loader = java("messenger/FileLoader")
    first = loader.index("public File getPathToAttach(TLObject attach, String ext, boolean forceCache, boolean useFileDatabaseQueue)")
    fixture = fixture.replace("@PATHS@", loader[first:loader.index("public FilePathDatabase getFileDatabase()", first)])
    cleanup = media[media.index("public void cleanup(int account)"):media.index("public void cleanup()")]
    assert "getInstanceIfCreated(account)" in cleanup and "MAX_ACCOUNT_COUNT" not in cleanup
    assert "videoConvertQueue.clear()" not in cleanup and "playingMessageObject.currentAccount == account" in cleanup
    upload = java("messenger/FileUploadOperation")
    assert '"uploadinfo"' not in upload and 'uploadSession.preferences("uploads")' in upload
    assert "currentOperationGuid != operationGuid || !continueUpload()" in upload
    for file in ("messenger/MediaController", "ui/PhotoViewer", "ui/Components/VideoPlayer"):
        assert '"media_saved_pos"' not in java(file)
    for file in ("ui/Stars/StarsController", "ui/Stars/BotStarsController", "ui/Business/BusinessLinksController",
                 "ui/Business/BusinessChatbotController", "ui/Business/QuickRepliesController"):
        controller = java(file)
        assert "void retire(int account)" in controller and "accountLogin.isCurrent()" in controller
        assert "accountLogin.equals(login)" in controller
    with tempfile.TemporaryDirectory() as temp:
        f = Path(temp) / "NativeMediaCheck.java"
        f.write_text(fixture, encoding="utf8")
        subprocess.run([args.java, "-Dfile.encoding=UTF-8", str(f)], check=True)


if __name__ == "__main__":
    main()
