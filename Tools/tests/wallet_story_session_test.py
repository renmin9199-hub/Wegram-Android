"""Exercise delayed account changes in production wallet and story-draft methods on a host JVM."""
import argparse
from pathlib import Path
import subprocess
import tempfile

JAVA = Path(__file__).resolve().parents[2] / "TMessagesProj/src/main/java/org/telegram"


def source(path):
    return (JAVA / (path + ".java")).read_text(encoding="utf8")


def block(text, start, end="\n    }"):
    pos = text.index(start)
    stop = text.index(end, pos)
    return text[pos:stop] + (end if end == "\n    }" else "")


HARNESS = r"""
import java.util.*;
public class LoginCheck {
    static int checks, persisted, closes, callbackCount, cancelCount;
    static void check(boolean b){ if(!b) throw new AssertionError("check " + (checks+1)); checks++; }
    static class Queue {
        ArrayDeque<Runnable> jobs=new ArrayDeque<>();
        void execute(Runnable r){ jobs.add(r); }
        void postRunnable(Runnable r){ execute(r); }
        void run(){ while(!jobs.isEmpty()) jobs.remove().run(); }
    }
    static final Queue WORKER=new Queue(), UI=new Queue(), SQL=new Queue();
    static class AndroidUtilities {static void runOnUIThread(Runnable r){ UI.execute(r); }}
    static class Utilities {interface Callback<T> {void run(T obj);}}
    static class UserConfig {
        static final int MAX_ACCOUNT_COUNT=30;
        static final UserConfig current=new UserConfig();
        static UserConfig getInstance(int n){check(n==25);return current;}
        long owner=102, generation=2;
        long getClientUserId(){return owner;}
        long getLocalDataSession(long uid){return uid==owner?generation:0;}
        void replace(long id){owner=id;generation++;}
    }
    @SESSION@
    static class TwoStepVerificationActivity {public void onFragmentDestroy(){}}
    @REQUEST@
    static class StorageException extends Exception {
        StorageException(String s){super(s);}
    }
    static class SecretPhrase {
        boolean isEmpty(){return false;}
        SecretPhrase copy(){return new SecretPhrase();}
        void close(){closes++;}
    }
    static class Wallet {
        long userId;
        int lastUsage;
        Map<String,String> records=new HashMap<>();
    }
    static class Store {
        final LocalAccountSession login=LocalAccountSession.capture(25);
        static final Object LOCK=new Object();
        static final String STORAGE_BROKEN="broken";
        Exception lastError;
        boolean switchDuringWork;
        long savedOwner;
        String hex(byte[] b){return "test";}
        long epoch(){return 1;}
        int now(){return 0;}
        Wallet load(){return new Wallet();}
        void migrate(Wallet w,String k,Map<String,SecretPhrase> m,List<String> l,long e){}
        String encrypt(Wallet w,String k,SecretPhrase s,List<String> n,long e){
            if(switchDuringWork) UserConfig.current.replace(321);
            return "test";
        }
        void persist(Wallet w,Map<String,SecretPhrase> m){savedOwner=w.userId;persisted++;}
        void cleanup(Wallet w){}
        void cleanupUncommitted(List<String> l){}
        void failed(Exception e){lastError=e;}
        @INIT@
        @GUARD@
    }
    static class FileLog {static void e(Throwable t){throw new AssertionError(t);}}
    static class NativeByteBuffer {void reuse(){}}
    static class SQLiteCursor {
        boolean first=true;
        boolean next(){boolean r=first;first=false;return r;}
        long longValue(int n){return 45;}
        NativeByteBuffer byteBufferValue(int n){return new NativeByteBuffer();}
        void dispose(){}
    }
    static int queries;
    static class SQLiteDatabase {
        SQLiteCursor queryFinalized(String sql){queries++;return new SQLiteCursor();}
        SQLiteDatabase executeFast(String sql){return this;}
        SQLiteDatabase stepThis(){return this;}
        void dispose(){}
    }
    static class MessagesStorage {
        static MessagesStorage getInstance(int n){check(n==25);return new MessagesStorage();}
        Queue getStorageQueue(){return SQL;}
        SQLiteDatabase getDatabase(){return new SQLiteDatabase();}
    }
    static class StoryEntry {
        long draftId, draftDate=System.currentTimeMillis(), editExpireDate;
        boolean isEdit;
        java.io.File file;
        boolean isCollage(){return true;}
    }
    static class StoryDraft {
        long id;
        StoryDraft(NativeByteBuffer b,boolean v){}
        StoryEntry toEntry(int account){check(account==25);return new StoryEntry();}
    }
    static class NotificationCenter {
        static int storiesDraftsUpdated;
        static NotificationCenter getInstance(int slot){return new NotificationCenter();}
        void postNotificationName(int n){}
    }
    static class StoriesController {
        boolean retired;
        int delivered;
        final LocalAccountSession login=LocalAccountSession.capture(25);
        boolean belongsTo(LocalAccountSession l){return !retired && login.equals(l);}
        void putUploadingDrafts(ArrayList<StoryEntry> entries){delivered+=entries.size();}
    }
    static class DraftsController {
        @DRAFT@
        void delete(ArrayList<StoryEntry> entries){check(entries.isEmpty());}
    }
    static String result;
    static void expect(Store s,String expected){
        result=null;
        s.init(s.login,new byte[]{1},new SecretPhrase(),value->result=value);
        WORKER.run();UI.run();
        check(Objects.equals(expected,result));
    }
    public static void main(String[] args) {
        UserConfig user=UserConfig.current;
        Store original=new Store();
        expect(original,null);
        check(original.savedOwner==102 && persisted==1);
        original.init(original.login,new byte[]{1},new SecretPhrase(),e->result=e);
        user.replace(201);WORKER.run();UI.run();
        check(persisted==1 && "STORAGE_CANCELED".equals(result));
        Store second=new Store();
        second.init(original.login,new byte[]{1},new SecretPhrase(),e->callbackCount++);
        check(WORKER.jobs.isEmpty() && callbackCount==1);
        second.switchDuringWork=true;
        expect(second,"STORAGE_CANCELED");
        check(persisted==1 && second.savedOwner==0);
        Store third=new Store();
        third.init(third.login,new byte[]{1},new SecretPhrase(),e->result=e);
        WORKER.run();user.replace(321);UI.run();
        check(persisted==2 && "STORAGE_CANCELED".equals(result));
        expect(third,"STORAGE_CANCELED");
        check(persisted==2 && closes>=4);

        RequestScope pending=new RequestScope(25,()->callbackCount++,()->cancelCount++);
        check(pending.active());
        user.replace(321);
        check(!pending.active() && !pending.active() && callbackCount==2 && cancelCount==0);
        RequestScope live=new RequestScope(25,null,()->cancelCount++);
        live.close();live.close();
        check(cancelCount==1);

        StoriesController a=new StoriesController();
        DraftsController da=new DraftsController(25,a);
        user.replace(555);SQL.run();UI.run();
        check(queries==0 && a.delivered==0);
        StoriesController b=new StoriesController();
        DraftsController db=new DraftsController(25,b);
        db.load();SQL.run();user.replace(555);UI.run();
        check(queries==2 && b.delivered==0 && db.drafts.isEmpty());
        StoriesController c=new StoriesController();
        new DraftsController(25,c);
        SQL.run();c.retired=true;UI.run();
        check(c.delivered==0);
        StoriesController d=new StoriesController();
        DraftsController dd=new DraftsController(25,d);
        dd.load();SQL.run();UI.run();
        check(d.delivered==1 && dd.drafts.size()==1);
        System.out.println("PASS "+checks+" wallet storage, password scope and delayed story draft checks");
    }
}
"""


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--java", default="java")
    parser.add_argument("--javac", default="javac")
    args = parser.parse_args()
    wallet = source("ui/Wallet/GramWallet")
    store = source("ui/Wallet/GramWalletStorage")
    draft = source("ui/Stories/recorder/DraftsController")
    parts = {
        "SESSION": block(source("messenger/LocalAccountSession"), "public record LocalAccountSession", "\n}")+"\n}",
        "REQUEST": block(source("ui/Wallet/PasswordRequest"), "private static final class RequestScope"),
        "INIT": block(store, "public void init(LocalAccountSession"),
        "GUARD": block(store, "private void checkLoginEpoch", "private static class StorageException"),
        "DRAFT": block(draft, "public static final int EXPIRATION_PERIOD", "public void edit(StoryEntry"),
    }
    check = HARNESS
    for key, value in parts.items():
        check = check.replace("@"+key+"@",value)
    recovery = block(wallet, "private void completeFetchingSecretPhrase(")
    assert "getClientUserId()" not in recovery
    assert "target.init(walletLogin" in recovery and "SecretPhrase.deliver(" in recovery
    assert recovery.index("if (!activeLogin())") < recovery.index("target.init(")
    assert "getStoriesController().putUploadingDrafts" not in draft
    for part in draft.split("storage.getStorageQueue().postRunnable(() -> {")[1:]:
        assert part.index("if (!current())") < part.index("storage.getDatabase()")
    with tempfile.TemporaryDirectory(prefix="wg-session-") as folder:
        path = Path(folder) / "LoginCheck.java"
        path.write_text(check, encoding="utf8")
        subprocess.run([args.javac,"-encoding","UTF-8","-d",folder,str(path)],check=True)
        subprocess.run([args.java,"-cp",folder,"LoginCheck"],check=True)


if __name__ == "__main__":
    main()
