"""Exercise the production browser history store on a host JVM with controlled callbacks."""
import argparse
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2] / "TMessagesProj/src/main/java/org/telegram"
JAVA = r"""
import java.io.*;
import java.nio.file.*;
import java.util.*;

class BrowserHistoryCheck {
    static int tests;
    static void check(boolean ok) { if (!ok) throw new AssertionError("failed #"+(tests+1));tests++; }
    static class UserConfig {
        static final int MAX_ACCOUNT_COUNT=30;
        static final UserConfig[] users=new UserConfig[30];
        static UserConfig getInstance(int account){
            if(users[account]==null) users[account]=new UserConfig();return users[account];
        }
        long owner, generation;
        String token;
        void login(long uid){owner=uid;generation++;token="fixture"+generation;}
        long getClientUserId(){return owner;}
        long getLocalDataSession(long uid){return uid==owner?generation:0;}
        String getNotificationSessionId(){return token;}
    }
    @LOGIN@
    static class Context {
        static final int MODE_PRIVATE=0;
        File cache;
        Map<String,SharedPreferences> prefs=new HashMap<>();
        SharedPreferences getSharedPreferences(String name,int mode){return prefs.computeIfAbsent(name,k->new SharedPreferences());}
        File getCacheDir(){return cache;}
    }
    static class ApplicationLoader {static final Context applicationContext=new Context();}
    static class SharedPreferences {
        Map<String,String> values=new HashMap<>();
        String getString(String name,String fallback){return values.getOrDefault(name,fallback);}
        Editor edit(){return new Editor();}
        class Editor {
            Editor clear(){values.clear();return this;}
            Editor putString(String name,String value){values.put(name,value);return this;}
            void apply(){}
        }
    }
    static class AtomicFile {
        final File path;
        AtomicFile(File path){this.path=path;}
        FileInputStream openRead() throws IOException{return new FileInputStream(path);}
        FileOutputStream startWrite() throws IOException{return new FileOutputStream(path);}
        void finishWrite(FileOutputStream f) throws IOException{f.close();}
        void failWrite(FileOutputStream f) throws IOException{f.close();path.delete();}
        void delete(){path.delete();}
    }
    static class LongSparseArray<T> extends HashMap<Long,T>{}
    static class Queue {
        final List<Runnable> work=new ArrayList<>();
        void postRunnable(Runnable task){work.add(task);}
        void drain(){while(!work.isEmpty()) work.remove(0).run();}
    }
    static class Utilities {
        interface Callback<T>{void run(T data);}
        static final Queue globalQueue=new Queue();
    }
    static class AndroidUtilities {
        static final Queue pending=new Queue();
        static void runOnUIThread(Runnable r){pending.postRunnable(r);}
        static void runOnUIThread(Runnable r,int delay){pending.postRunnable(r);}
        static void cancelRunOnUIThread(Runnable r){pending.work.remove(r);}
    }
    static class FileLog {static void e(Exception e){throw new AssertionError(e);}}
    interface InputSerializedData {long readInt64(boolean strict);String readString(boolean strict);}
    interface OutputSerializedData {void writeInt64(long id);void writeString(String value);}
    static abstract class TLObject {
        public abstract void serializeToStream(OutputSerializedData stream);
        public abstract void readParams(InputSerializedData stream,boolean exception);
    }
    static class SerializedData implements InputSerializedData,OutputSerializedData {
        DataInputStream input;
        ByteArrayOutputStream bytes=new ByteArrayOutputStream();
        DataOutputStream output=new DataOutputStream(bytes);
        SerializedData(byte[] data){input=new DataInputStream(new ByteArrayInputStream(data));}
        SerializedData(boolean size){}
        SerializedData(int size){}
        int length(){return bytes.size();}
        void cleanup(){}
        byte[] toByteArray(){return bytes.toByteArray();}
        public long readInt64(boolean strict){try{return input.readLong();}catch(IOException e){throw new RuntimeException(e);}}
        public int readInt32(boolean strict){try{return input.readInt();}catch(IOException e){throw new RuntimeException(e);}}
        public String readString(boolean strict){try{return input.readUTF();}catch(IOException e){throw new RuntimeException(e);}}
        public void writeInt64(long value){try{output.writeLong(value);}catch(IOException e){throw new RuntimeException(e);}}
        public void writeInt32(int value){try{output.writeInt(value);}catch(IOException e){throw new RuntimeException(e);}}
        public void writeString(String value){try{output.writeUTF(value);}catch(IOException e){throw new RuntimeException(e);}}
    }
    static class WebMetadataCache {
        static final int EXPIRATION=7*24*60*60*1000;
        static class WebMetadata {
            long time=System.currentTimeMillis();
            String domain="same.example";
            String title="sample";
            void serializeToStream(OutputSerializedData stream){stream.writeString(title);}
            void readParams(InputSerializedData stream,boolean strict){title=stream.readString(strict);}
        }
    }
    @HISTORY@
    static BrowserHistory.Entry page(long id,String url){
        var page=new BrowserHistory.Entry();page.id=id;page.url=url;page.meta=new WebMetadataCache.WebMetadata();return page;
    }
    static void settle(){
        for(int i=0;i<5;i++){Utilities.globalQueue.drain(); AndroidUtilities.pending.drain();}
        check(Utilities.globalQueue.work.isEmpty() && AndroidUtilities.pending.work.isEmpty());
    }
    public static void main(String[] args)throws Exception {
        File dir=ApplicationLoader.applicationContext.cache=new File(args[0]);
        Path legacy=dir.toPath().resolve("webhistory.dat");Files.writeString(legacy,"legacy");
        UserConfig.getInstance(1).login(112233445566L);UserConfig.getInstance(10).login(223344556677L);
        BrowserHistory one=BrowserHistory.forAccount(1), ten=BrowserHistory.forAccount(10);
        one.writeSearches(false,"one");one.writeSearches(true,"image");
        check(ten.readSearches(false)==null && ten.readSearches(true)==null);
        ten.writeSearches(false,"ten");
        var first=page(1L,"one");
        first.meta.title="one only";
        one.pushHistory(first);ten.pushHistory(page(1L,"ten"));
        check(one.metadataFor("same.example").title.equals("one only"));
        check(ten.metadataFor("same.example").title.equals("sample"));
        check(Utilities.globalQueue.work.size()==2);
        settle();
        check(one.getHistory().get(0).url.equals("one") && ten.getHistory().get(0).url.equals("ten"));
        for(int i=0;i<1500;i++)one.pushHistory(page(10L+i,"a".repeat(12000)));
        check(one.getHistory().size()==250 && one.byId.size()==250);
        check(AndroidUtilities.pending.work.size()==1);
        AndroidUtilities.pending.drain();
        for(int i=0;i<400;i++)one.pushHistory(page(2000L+i,"b".repeat(12000)));
        check(Utilities.globalQueue.work.size()==1 && AndroidUtilities.pending.work.isEmpty());
        settle();
        File path=BrowserHistory.file(1).path;
        check(path.length()>0 && path.length()<=2*1024*1024);
        BrowserHistory.stores[1]=null;
        one=BrowserHistory.forAccount(1);
        one.getHistory();settle();
        check(one.getHistory().size()>0 && one.getHistory().size()<250);
        check(one.getHistory().get(one.getHistory().size()-1).id==2399L);
        var late=page(9999,"delayed");
        one.pushHistory(late);AndroidUtilities.pending.drain();
        one.clearHistory();one.pushHistory(late);settle();
        check(one.getHistory().isEmpty() && !path.exists() && one.metadataFor("same.example")==null);
        one.pushHistory(page(10,"before logout"));settle();
        BrowserHistory.stores[1]=null;
        one=BrowserHistory.forAccount(1);
        one.getHistory(h->{throw new AssertionError("retired callback");});
        Utilities.globalQueue.drain();
        UserConfig.getInstance(1).login(0);
        BrowserHistory.retire(1);
        UserConfig.getInstance(1).login(112233445566L);
        BrowserHistory relogged=BrowserHistory.forAccount(1);
        one.writeSearches(false,"late");one.pushHistory(page(777,"old page"));
        check(relogged.readSearches(false)==null && relogged.readSearches(true)==null);
        relogged.pushHistory(page(100,"new page"));settle();
        check(relogged.getHistory().size()==1 && relogged.getHistory().get(0).url.equals("new page"));
        check(ten.getHistory().size()==1 && ten.readSearches(false).equals("ten"));
        UserConfig.getInstance(1).login(999);
        BrowserHistory.stores[1]=null;
        BrowserHistory reused=BrowserHistory.forAccount(1);
        reused.getHistory();settle();
        check(reused.getHistory().isEmpty());
        check(Files.readString(legacy).equals("legacy"));
        System.out.println("PASS "+tests+" browser isolation, disk bound, coalescing and logout checks.");
    }
}
"""


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--java", default="java")
    parser.add_argument("--javac", help="Accepted for compatibility with the host suite")
    args = parser.parse_args()
    source = (ROOT / "ui/web/BrowserHistory.java").read_text(encoding="utf8")
    session = (ROOT / "messenger/LocalAccountSession.java").read_text(encoding="utf8")
    harness = JAVA.replace("@LOGIN@", session[session.index("public record "):])
    harness = harness.replace("@HISTORY@", "static " + source[source.index("public class BrowserHistory"):])
    for filename, legacy in [("ui/web/AddressBarList.java", '"webhistory"'), ("ui/PhotoPickerActivity.java", '"web_recent_search"')]:
        ui = (ROOT / filename).read_text(encoding="utf8")
        assert legacy not in ui and "readSearches(" in ui and "writeSearches(" in ui
    for component in ("AddressBarList", "BotWebViewContainer", "BookmarksFragment"):
        ui = (ROOT / "ui/web" / (component + ".java")).read_text(encoding="utf8")
        assert "WebMetadataCache.getInstance().get(" not in ui and "WebMetadataCache.getInstance().save(" not in ui
    assert "BrowserHistory.retire(currentAccount)" in (ROOT / "messenger/MessagesController.java").read_text(encoding="utf8")
    with tempfile.TemporaryDirectory() as temp:
        java = Path(temp) / "BrowserHistoryCheck.java"
        java.write_text(harness, encoding="utf8")
        subprocess.run([args.java, "-Dfile.encoding=UTF-8", str(java), temp], check=True)


if __name__ == "__main__":
    main()
