"""Host checks for out-of-order detection, caption translation and login reuse.

Compile the production callback and storage methods with controllable detector, RPC
and queue fakes. No Android services, accounts or network connections are used.
"""
import argparse
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
JAVA = ROOT / "TMessagesProj/src/main/java/org/telegram"


def part(source, start, end):
    first = source.index(start)
    return source[first:source.index(end, first)]


def fixture():
    controller = (JAVA / "messenger/TranslateController.java").read_text(encoding="utf-8")
    storage = (JAVA / "messenger/MessagesStorage.java").read_text(encoding="utf-8")
    stories = (JAVA / "ui/Stories/StoriesStorage.java").read_text(encoding="utf-8")
    session = (JAVA / "messenger/LocalAccountSession.java").read_text(encoding="utf-8")
    cleanup = part(controller, "public void cleanup()", "public void reset()")
    for state in ("pendingLanguageChecks", "detectingStories", "translatingStories",
                  "detectingPhotos", "translatingPhotos", "pendingTranslations"):
        assert state + ".clear();" in cleanup, state
    assert "putStoryInternal(" not in controller
    return (HARNESS
            .replace("@SESSION@", session[session.index("public record LocalAccountSession"):])
            .replace("@LANG@", part(controller, "private static String getDetectLanguageText(", "private void checkDialogTranslatable("))
            .replace("@CAPTIONS@", part(controller, "private static final class CaptionRequests", "public boolean canTranslateStory(")
                     + part(controller, "public void translateStory(", "public boolean canTranslatePhoto(")
                     + part(controller, "public void translatePhoto(", "public static class PollText"))
            .replace("@STORY@", part(stories, "public void updateStoryTranslation(", "\n    }\n") + "\n    }\n"
                     + part(stories, "private TL_stories.StoryItem getStoryInternal(", "public void getStories("))
            .replace("@MESSAGE@", part(storage, "void updateMessageLanguage(", "public void updateMessageCustomParams(")))


HARNESS = r'''
import java.util.*;

class TranslationSession {
    static class UserConfig {
        static final int MAX_ACCOUNT_COUNT=30;
        static long owner=101, generation=1;
        static UserConfig getInstance(int n){return new UserConfig();}
        long getClientUserId(){return owner;}
        long getLocalDataSession(long id){return id==owner ? generation : 0;}
    }
    @SESSION@
    static class Queue {
        ArrayDeque<Runnable> jobs=new ArrayDeque<>();
        void postRunnable(Runnable job){jobs.add(job);}
        void drain(){while (!jobs.isEmpty()) jobs.remove().run();}
    }
    static class Utilities {
        interface Callback<T>{void run(T value);}
        interface Callback2<K,T>{void run(K key,T value);}
        static Queue stageQueue=new Queue();
    }
    static class AndroidUtilities {
        static Queue delayed=new Queue();
        static void runOnUIThread(Runnable r){r.run();}
        static void runOnUIThread(Runnable r,long delay){delayed.postRunnable(r);}
    }
    static class TextUtils {
        static boolean isEmpty(CharSequence s){return s==null||s.length()==0;}
        static boolean equals(String a,String b){return Objects.equals(a,b);}
    }
    static class LanguageDetector {
        static ArrayList<Utilities.Callback<String>> results=new ArrayList<>();
        static boolean hasSupport(){return true;}
        static void detectLanguage(String text,Utilities.Callback<String> ok,Utilities.Callback<Exception> error){
            results.add(s->{if(s==null)error.run(new Exception());else ok.run(s);});
        }
        static void finish(String s){results.remove(0).run(s);}
    }
    static class TLRPC {
        static class MessageEntity {}
        static class TL_textWithEntities { String text; ArrayList<MessageEntity> entities; }
        static class TL_messages_translateText {int flags; String to_lang; ArrayList<TL_textWithEntities> text=new ArrayList<>();}
        static class TL_messages_translateResult {ArrayList<TL_textWithEntities> result=new ArrayList<>();}
        static class Message {
            int id=9,edit_date=23;
            String message="message",originalLanguage,translatedToLanguage;
            TL_textWithEntities translatedText;
            ArrayList<MessageEntity> entities=new ArrayList<>();
            static Message TLdeserialize(NativeByteBuffer data,int magic,boolean check){return (Message)data.obj;}
        }
    }
    static class TL_stories {
        static class StoryItem {
            int id=7;
            long dialogId=-5;
            String caption="caption",detectedLng,translatedLng;
            boolean translated;
            TLRPC.TL_textWithEntities translatedText;
            ArrayList<TLRPC.MessageEntity> entities=new ArrayList<>();
            static StoryItem TLdeserialize(NativeByteBuffer data,int magic,boolean check){return (StoryItem)data.obj;}
        }
        static class TL_storyItemDeleted extends StoryItem {}
    }
    static class MessageObject {
        static final int TYPE_ARTICLE=11;
        int type,currentAccount=25;
        String messageText;
        TLRPC.Message messageOwner=new TLRPC.Message();
        int getId(){return messageOwner.id;}
        long getDialogId(){return -5;}
    }
    static class TranslateAlert2 {
        static String language="en";
        static String getToLanguage(){return language;}
        static TLRPC.TL_textWithEntities preprocess(TLRPC.TL_textWithEntities src,TLRPC.TL_textWithEntities translated){return translated;}
    }
    static class RPC {
        ArrayList<Utilities.Callback2<Object,Object>> jobs=new ArrayList<>();
        void sendRequest(Object req,Utilities.Callback2<Object,Object> cb){jobs.add(cb);}
        void finish(){
            TLRPC.TL_messages_translateResult r=new TLRPC.TL_messages_translateResult();
            r.result.add(new TLRPC.TL_textWithEntities());
            jobs.remove(0).run(r,null);
        }
    }
    static class NativeByteBuffer {
        Object obj;
        NativeByteBuffer(Object obj){this.obj=obj;}
        int readInt32(boolean check){return 0;}
        void reuse(){}
    }
    static class FileLog {static void e(Exception e){throw new AssertionError(e);}}
    static class StoryCustomParamsHelper {
        static void readLocalParams(TL_stories.StoryItem item,NativeByteBuffer params){}
        static NativeByteBuffer writeLocalParams(TL_stories.StoryItem item){return new NativeByteBuffer(item);}
    }
    static class MessageCustomParamsHelper {
        static void readLocalParams(TLRPC.Message item,NativeByteBuffer params){}
        static NativeByteBuffer writeLocalParams(TLRPC.Message item){return new NativeByteBuffer(item);}
    }
    static class SQLiteCursor {
        final Object row;
        SQLiteCursor(Object row){this.row=row;}
        boolean next(){return row!=null;}
        NativeByteBuffer byteBufferValue(int n){return n==0 ? new NativeByteBuffer(row) : null;}
        void dispose(){}
    }
    static int writes, scans;
    static class SQLitePreparedStatement {
        void bindLong(int i,long x){}
        void bindInteger(int i,int x){}
        void bindByteBuffer(int i,NativeByteBuffer b){}
        void step(){writes++;}
        void dispose(){}
    }
    static class SQLiteDatabase {
        TL_stories.StoryItem story;
        TLRPC.Message message;
        SQLiteCursor queryFinalized(String sql,Object... args){
            scans++;
            return new SQLiteCursor(sql.contains("FROM stories") ? story : sql.contains("messages_v2") ? message : null);
        }
        SQLitePreparedStatement executeFast(String sql){
            if(!sql.startsWith("UPDATE ")||!sql.contains(" SET custom_params = ? WHERE "))throw new AssertionError(sql);
            return new SQLitePreparedStatement();
        }
    }
    static class MessagesStorage {
        int currentAccount=25;
        SQLiteDatabase database=new SQLiteDatabase();
        Queue storageQueue=new Queue();
        Queue getStorageQueue(){return storageQueue;}
        SQLiteDatabase getDatabase(){return database;}
        void checkSQLException(Exception e){throw new AssertionError(e);}
        @MESSAGE@
    }
    static class StoriesStorage {
        int currentAccount=25;
        MessagesStorage storage=new MessagesStorage();
        @STORY@
    }
    static class TranslateController {
        int currentAccount=25,known;
        static final String UNKNOWN_LANGUAGE="und";
        RPC rpc=new RPC();
        StoriesStorage stories=new StoriesStorage();
        TranslateController getMessagesController(){return this;}
        TranslateController getStoriesController(){return this;}
        StoriesStorage getStoriesStorage(){return stories;}
        MessagesStorage getMessagesStorage(){return stories.storage;}
        RPC getConnectionsManager(){return rpc;}
        boolean isTranslatable(MessageObject item){return true;}
        boolean isDialogTranslatable(long dialog){return false;}
        void checkDialogTranslatable(MessageObject item){known++;}
        @LANG@
        @CAPTIONS@
    }
    static int callbacks,checks;
    static void check(boolean good,String label){if(!good) throw new AssertionError(label);checks++;}
    public static void main(String[] args){
        TranslateController c=new TranslateController();
        MessagesStorage storage=c.getMessagesStorage();
        Queue queue=storage.storageQueue;
        SQLiteDatabase db=storage.database;

        MessageObject original=new MessageObject(), next=new MessageObject();
        db.message=new TLRPC.Message();
        c.checkLanguage(original);
        c.checkLanguage(original);
        Utilities.stageQueue.drain();
        check(LanguageDetector.results.size()==1,"duplicate message");
        UserConfig.owner=202;UserConfig.generation++;
        c.checkLanguage(next);
        Utilities.stageQueue.drain();
        LanguageDetector.finish("en");
        check(c.pendingLanguageChecks.size()==1 && c.known==0 && original.messageOwner.originalLanguage==null,"stale result");
        LanguageDetector.finish("fr");
        check(c.known==1 && "fr".equals(next.messageOwner.originalLanguage),"new login callback");
        UserConfig.generation++;
        queue.drain();
        check(writes==0 && scans==0,"re-login before storage");

        MessageObject beforeStart=new MessageObject();
        c.checkLanguage(beforeStart);
        UserConfig.generation++;
        Utilities.stageQueue.drain();
        check(LanguageDetector.results.isEmpty(),"logout before ML submission");
        c.pendingLanguageChecks.clear();
        c.detectPhotoLanguage(original,x->callbacks++);
        c.translatePhoto(original,()->callbacks++);
        UserConfig.generation++;
        LanguageDetector.finish(null);
        c.rpc.finish();
        queue.drain();
        check(writes==0 && callbacks==0 && original.messageOwner.originalLanguage==null,"late photo error or translation");
        next=new MessageObject();
        c.detectPhotoLanguage(next,x->callbacks++);
        LanguageDetector.finish("de");
        db.message.edit_date++;
        queue.drain();
        check(callbacks==1 && writes==0,"edit before storage");
        db.message=new TLRPC.Message();
        c.translatePhoto(next,()->callbacks++);
        c.rpc.finish();
        queue.drain();
        check(writes==1 && db.message.translatedText!=null,"active photo translation");
        UserConfig.generation++;
        AndroidUtilities.delayed.drain();
        check(callbacks==1,"delayed UI after logout");

        TL_stories.StoryItem a=new TL_stories.StoryItem(), b=new TL_stories.StoryItem();
        db.story=new TL_stories.StoryItem();
        db.story.translated=true;
        c.detectStoryLanguage(a);
        c.detectStoryLanguage(b);
        check(LanguageDetector.results.size()==1,"story detection coalesced");
        LanguageDetector.finish("it");
        check(writes==1 && "it".equals(a.detectedLng) && "it".equals(b.detectedLng),"two views, no UI writes");
        queue.drain();
        check(writes==2 && db.story.translated && "it".equals(db.story.detectedLng),"one merge, display flags preserved");
        c.translateStory(a,()->callbacks++);
        c.translateStory(b,()->callbacks++);
        check(c.isTranslatingStory(b) && c.rpc.jobs.size()==1,"one story request");
        c.rpc.finish();
        check(!c.isTranslatingStory(a) && a.translatedText!=null && b.translatedText!=null && callbacks==3,"two completions");
        db.story.caption="edited";
        queue.drain();
        check(writes==2 && db.story.translatedText==null,"edited story protected");
        a=new TL_stories.StoryItem();
        c.translateStory(a,null);
        c.rpc.finish();
        db.story=null;
        queue.drain();
        check(writes==2 && db.story==null,"deleted story stays deleted");
        db.story=new TL_stories.StoryItem();
        a=new TL_stories.StoryItem();
        b=new TL_stories.StoryItem();
        c.translateStory(a,()->callbacks++);
        UserConfig.owner=101;UserConfig.generation++;
        c.translateStory(b,()->callbacks++);
        c.rpc.finish();
        check(c.isTranslatingStory(b) && callbacks==3 && a.translatedText==null,"old login cannot clear current translation");
        c.rpc.finish();
        check(callbacks==4 && !c.isTranslatingStory(b),"new translation returned");
        UserConfig.generation++;
        queue.drain();
        check(writes==2 && db.story.translatedText==null,"login changed while story queued");
        c.translateStory(new TL_stories.StoryItem(),null);
        c.rpc.finish();
        queue.drain();
        check(writes==3 && db.story.translatedText!=null && "en".equals(db.story.translatedLng),"active story saved");
        System.out.println("PASS "+checks+" login, edit, queue and caption checks");
    }
}
'''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--java", default="java")
    parser.add_argument("--javac", default="javac")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="translation-session-", dir=Path(__file__).parent) as folder:
        path = Path(folder) / "TranslationSession.java"
        path.write_text(fixture(), encoding="utf-8")
        subprocess.run([args.javac, "-encoding", "UTF-8", "-d", folder, str(path)], check=True)
        subprocess.run([args.java, "-cp", folder, "TranslationSession"], check=True)


if __name__ == "__main__":
    main()
