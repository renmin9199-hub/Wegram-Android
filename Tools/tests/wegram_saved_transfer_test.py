#!/usr/bin/env python3
"""Run the real Saved Messages transfer and snapshot classes against deterministic offline queues."""

import argparse
from pathlib import Path
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parents[2] / "TMessagesProj/src/main/java/org/telegram"
STUBS = {
    "messenger/ApplicationLoader": """
public final class ApplicationLoader {
    public static final ApplicationLoader applicationContext = new ApplicationLoader();
    public java.io.File getCacheDir() { return new java.io.File(System.getProperty("test.cache")); }
}""",
    "messenger/UserConfig": """
public final class UserConfig {
    public static final int SLOT = 2;
    public static final long OWNER = 4_294_967_303L;
    public static int selectedAccount = SLOT;
    public static long session = 17;
    static final UserConfig self = new UserConfig();
    public static UserConfig getInstance(int slot) {
        if (slot != SLOT) throw new AssertionError("cross-account lookup");
        return self;
    }
    public long getLocalDataSession(long owner) { return owner == OWNER ? session : 0; }
}""",
    "messenger/Utilities": """
public final class Utilities {
    public interface Callback<T> { void run(T value); }
    public static final java.util.Random random = new java.util.Random(734);
    public static final Queue globalQueue = new Queue();
    public static final class Queue {
        public final java.util.ArrayDeque<Runnable> tasks = new java.util.ArrayDeque<>();
        public void postRunnable(Runnable task) { tasks.addLast(task); }
        public void drain() { while (!tasks.isEmpty()) tasks.removeFirst().run(); }
    }
}""",
    "messenger/AndroidUtilities": """
public final class AndroidUtilities {
    public static final Utilities.Queue ui = new Utilities.Queue();
    public static final java.util.Map<Runnable,Long> timers = new java.util.LinkedHashMap<>();
    public static void runOnUIThread(Runnable task) { ui.postRunnable(task); }
    public static void runOnUIThread(Runnable task,long ms) { timers.put(task,ms); }
    public static void cancelRunOnUIThread(Runnable task) { timers.remove(task); ui.tasks.remove(task); }
    public static void expire() {
        if (timers.size()!=1) throw new AssertionError("expected one pending timeout");
        Runnable timer=timers.keySet().iterator().next();
        if (timers.remove(timer)!=300_000L) throw new AssertionError("unexpected transfer deadline");
        timer.run();
    }
}""",
    "messenger/NotificationCenter": """
import java.util.*;
public final class NotificationCenter {
    public interface NotificationCenterDelegate { void didReceivedNotification(int event,int slot,Object... args); }
    public static final int fileUploaded=1,fileUploadFailed=2,fileLoaded=3,fileLoadFailed=4;
    private static final NotificationCenter self = new NotificationCenter();
    public static NotificationCenter getInstance(int slot) { UserConfig.getInstance(slot); return self; }
    final Map<Integer,Set<NotificationCenterDelegate>> observers = new HashMap<>();
    public void addObserver(NotificationCenterDelegate d,int event) {
        if (!observers.computeIfAbsent(event,k->new HashSet<>()).add(d)) throw new AssertionError("duplicate observer");
    }
    public void removeObserver(NotificationCenterDelegate d,int event) {
        Set<NotificationCenterDelegate> entries=observers.get(event);
        if (entries!=null && entries.remove(d) && entries.isEmpty()) observers.remove(event);
    }
    public boolean clear() { return observers.isEmpty(); }
    public void post(int event,Object... args) {
        for (var d:List.copyOf(observers.getOrDefault(event,Set.of())))
            d.didReceivedNotification(event,UserConfig.SLOT,args);
    }
}""",
    "tgnet/TLRPC": """
public final class TLRPC {
    public static class InputFile {}
    public static class TL_inputPeerSelf {}
    public static class TL_inputMessagesFilterDocument {}
    public static class TL_documentAttributeFilename { public String file_name; }
    public static class TL_inputMediaUploadedDocument {
        public InputFile file;
        public boolean force_file;
        public String mime_type;
        public java.util.List<TL_documentAttributeFilename> attributes=new java.util.ArrayList<>();
    }
    public static class TL_messages_sendMedia {
        public Object peer; public boolean silent; public long random_id; public String message;
        public TL_inputMediaUploadedDocument media;
    }
    public static class TL_messages_search { public Object peer,filter; public String q; public int limit; }
    public static class Updates {}
    public static class Peer { public long user_id; public Peer(long id){user_id=id;} }
    public static class Document { public String name; public long size; public int id; }
    public static class MessageMedia { public Document document; }
    public static class TL_messageMediaDocument extends MessageMedia {}
    public static class Message {
        public Peer peer_id,from_id; public Object fwd_from; public String message; public MessageMedia media;
    }
    public static class messages_Messages { public java.util.List<Message> messages=new java.util.ArrayList<>(); }
}""",
    "tgnet/ConnectionsManager": """
import org.telegram.messenger.UserConfig;
public final class ConnectionsManager {
    public static final int FileTypeFile=42;
    static final ConnectionsManager self=new ConnectionsManager();
    public static ConnectionsManager getInstance(int slot){UserConfig.getInstance(slot);return self;}
    public interface Reply { void deliver(Object result,Object error); }
    public int sent,cancelled;
    public Reply reply;
    public Object request;
    public int sendRequest(Object req,Reply cb){request=req;reply=cb;return ++sent;}
    public void cancelRequest(int id,boolean server){cancelled=id;}
}""",
    "messenger/MessagesController": """
import org.telegram.tgnet.TLRPC;
public final class MessagesController {
    private static final MessagesController self=new MessagesController();
    public static MessagesController getInstance(int slot){UserConfig.getInstance(slot);return self;}
    public int updates;
    public void processUpdates(TLRPC.Updates update,boolean fromQueue){updates++;}
}""",
    "messenger/FileLoader": """
import java.io.*;
import org.telegram.tgnet.*;
public final class FileLoader {
    public static final int PRIORITY_HIGH=10;
    static final FileLoader self=new FileLoader();
    public static FileLoader getInstance(int slot){UserConfig.getInstance(slot);return self;}
    public String upload,cancelled;
    public int loads;
    public int cancellations;
    public boolean alreadyLoading;
    public boolean isLoadingFile(String key){return alreadyLoading;}
    final int currentAccount=UserConfig.SLOT;
    public static final Utilities.Queue fileLoaderQueue=new Utilities.Queue();
    static File getInternalCacheDir(){return ApplicationLoader.applicationContext.getCacheDir();}
    record LocalAccountSession(long id) {
        static LocalAccountSession capture(int slot){UserConfig.getInstance(slot);return new LocalAccountSession(UserConfig.session);}
        boolean isCurrent(){return id==UserConfig.session;}
    }
    class FileLoaderPriorityQueue {
        void remove(FileLoadOperation op){}
        void checkLoadingOperations(){}
    }
    class FileLoadOperation {
        static final Utilities.Queue filesQueue=new Utilities.Queue();
        FileLoaderPriorityQueue getQueue(){return new FileLoaderPriorityQueue();}
        SnapshotDownload restore;
        void cancelPrivateDownload(){cancellations++;restore.complete(null);}
    }
    @SNAPSHOT_LOADER@
    public static String getDocumentFileName(TLRPC.Document file){return file.name;}
    public static String getAttachFileName(TLRPC.Document file){return "cache-"+file.id+".wgsnap";}
    public File getPathToAttach(TLRPC.Document file,boolean cache){
        if (!cache) throw new AssertionError("snapshot must not use public downloads");
        return new File(ApplicationLoader.applicationContext.getCacheDir(),getAttachFileName(file));
    }
    public void uploadFile(String file,boolean encrypted,boolean small,int type){
        if (!new File(file).isFile() || type!=ConnectionsManager.FileTypeFile) throw new AssertionError("missing staged file");
        upload=file;
    }
    public void cancelFileUpload(String file,boolean encrypted){cancelled=file;}
    SnapshotDownload last;
    public File folder(){return last.directory;}
    public void finish(File file){last.complete(file);}
    public static void writes(){FileLoadOperation.filesQueue.drain();}
    private FileLoadOperation loadFileInternal(TLRPC.Document file,Object a,Object b,Object c,Object d,
            Object parent,Object e,int f,int priority,Object g,int h,boolean i,int cacheType,SnapshotDownload task){
        if (!(parent instanceof TLRPC.Message m) || m.media.document!=file || cacheType!=1 || priority!=PRIORITY_HIGH)
            throw new AssertionError("invalid cache-only fetch");
        last=task;loads++;
        FileLoadOperation op=new FileLoadOperation();
        op.restore=task;
        return op;
    }
}""",
    "ui/TransferFixture": """
import java.io.*;
import java.util.*;
import org.telegram.messenger.*;
import org.telegram.tgnet.*;
import static org.telegram.messenger.NotificationCenter.*;
import static org.telegram.messenger.UserConfig.*;

public final class TransferFixture {
    static final String BODY="test data 测试", NAME="WegramSettings.wgsnap";
    static final NotificationCenter bus=NotificationCenter.getInstance(SLOT);
    static final FileLoader loader=FileLoader.getInstance(SLOT);
    static final ConnectionsManager rpc=ConnectionsManager.getInstance(SLOT);
    static final MessagesController messages=MessagesController.getInstance(SLOT);
    static int checks;
    static void check(boolean ok,String name){checks++; if(!ok)throw new AssertionError(name);}
    static void drain(){
        for(int i=0;i<4;i++) {
            FileLoader.fileLoaderQueue.drain();FileLoader.writes();
            Utilities.globalQueue.drain();AndroidUtilities.ui.drain();
        }
    }
    static final class Attempt {
        int success,failed;
        String body;
        List<TLRPC.Message> found;
        final WegramSavedSnapshots transfer=new WegramSavedSnapshots(SLOT,OWNER,session,()->failed++);
        void list(){transfer.list(rows->{found=rows;success++;});}
        void fetch(TLRPC.Message m){transfer.fetch(m,s->{body=s;success++;});}
        String upload(){transfer.save(BODY,9,()->success++);drain();return loader.upload;}
        void settled(int pass,int fail){
            drain();
            check(success==pass && failed==fail,"completion count "+success+"/"+failed);
            check(bus.clear() && AndroidUtilities.timers.isEmpty(),"leaked observer or timer");
        }
    }
    static TLRPC.Message snapshot(int id,long bytes) {
        TLRPC.Message m=new TLRPC.Message();
        m.peer_id=new TLRPC.Peer(OWNER);m.from_id=new TLRPC.Peer(OWNER);m.message=WegramSavedSnapshots.MARKER;
        m.media=new TLRPC.TL_messageMediaDocument();m.media.document=new TLRPC.Document();
        m.media.document.id=id;m.media.document.name=NAME;m.media.document.size=bytes;
        return m;
    }
    static void outgoing() throws Exception {
        Attempt a=new Attempt();String path=a.upload();
        check(WegramSnapshotFile.read(new File(path),OWNER).equals(BODY),"upload contents");
        var input=new TLRPC.InputFile();
        bus.post(fileUploadFailed,"other");
        a.transfer.didReceivedNotification(fileUploaded,0,path,input);
        check(rpc.sent==0 && a.failed==0,"unrelated notifications ignored");
        bus.post(fileUploaded,path,input);
        bus.post(fileUploaded,path,input);
        var send=(TLRPC.TL_messages_sendMedia)rpc.request;
        check(rpc.sent==1 && send.peer instanceof TLRPC.TL_inputPeerSelf && send.silent,"only send to self");
        check(send.media.file==input && send.media.force_file && send.media.attributes.size()==1
            && "WegramSettings-9.wgsnap".equals(send.media.attributes.get(0).file_name) && WegramSavedSnapshots.MARKER.equals(send.message),"snapshot metadata");
        rpc.reply.deliver(new TLRPC.Updates(),null);drain();
        bus.post(fileUploadFailed,path);
        a.settled(1,0);
        check(!new File(path).exists() && messages.updates==1,"ack processed and staged file removed");

        Attempt failed=new Attempt();path=failed.upload();
        bus.post(fileUploadFailed,path);bus.post(fileUploaded,path,input);
        failed.settled(0,1);
        check(rpc.sent==1 && !new File(path).exists(),"failed uploads do not send");
        Attempt rejected=new Attempt();path=rejected.upload();
        bus.post(fileUploaded,path,input);rpc.reply.deliver(null,new Object());drain();
        rpc.reply.deliver(null,new Object());rejected.settled(0,1);
        check(!new File(path).exists(),"rejected send cleanup");

        Attempt changed=new Attempt();path=changed.upload();
        int before=rpc.sent;selectedAccount=1;
        bus.post(fileUploaded,path,input);changed.settled(0,1);
        check(rpc.sent==before && !new File(path).exists(),"account switch before upload acknowledgement");
        selectedAccount=SLOT;
        Attempt timeout=new Attempt();path=timeout.upload();
        AndroidUtilities.expire();bus.post(fileUploaded,path,input);timeout.settled(0,1);
        check(path.equals(loader.cancelled) && !new File(path).exists() && rpc.sent==before,"upload timeout cancellation");
    }
    static void incoming() throws Exception {
        File source=new File(ApplicationLoader.applicationContext.getCacheDir(),"source");
        WegramSnapshotFile.write(source,OWNER,BODY);
        long size=source.length();
        var self=snapshot(1,size);var foreign=snapshot(2,size);foreign.peer_id.user_id++;
        var labeled=snapshot(99,size);labeled.media.document.name="WegramSettings-33.wgsnap";
        check(WegramSavedSnapshots.sectionHint(labeled)==33 && WegramSavedSnapshots.sectionHint(self)==0,"optional section metadata");
        labeled.media.document.name="WegramSettings-64.wgsnap";
        check(WegramSavedSnapshots.sectionHint(labeled)==0,"unknown categories rejected");
        var author=snapshot(3,size);author.from_id.user_id++;
        var fwd=snapshot(4,size);fwd.fwd_from=new Object();
        var wrongName=snapshot(5,size);wrongName.media.document.name="other";
        var wrongTag=snapshot(6,size);wrongTag.message="unrelated";
        var response=new TLRPC.messages_Messages();
        response.messages.addAll(Arrays.asList(null,foreign,author,fwd,wrongName,self,wrongTag,
                snapshot(7,0),snapshot(8,WegramSnapshotFile.MAX_BYTES+1L)));
        Attempt list=new Attempt();list.list();
        var search=(TLRPC.TL_messages_search)rpc.request;
        check(search.peer instanceof TLRPC.TL_inputPeerSelf && search.filter instanceof TLRPC.TL_inputMessagesFilterDocument
                && search.limit==30 && WegramSavedSnapshots.MARKER.equals(search.q),"bounded self-only search");
        rpc.reply.deliver(response,null);list.settled(1,0);
        check(list.found.equals(List.of(self)),"ignore foreign, forwarded, unrelated and invalid snapshots");
        Attempt invalid=new Attempt();invalid.fetch(fwd);invalid.settled(0,1);
        check(loader.loads==0,"fetch independently revalidates a selection");
        File cached=loader.getPathToAttach(self.media.document,true);
        String key=FileLoader.getAttachFileName(self.media.document);
        try(var stream=new FileOutputStream(cached)){stream.write(1);}
        Attempt download=new Attempt();download.fetch(self);drain();
        check(loader.loads==1,"truncated cache triggers fetch");
        bus.post(fileLoaded,"different",source);
        download.transfer.didReceivedNotification(fileLoaded,0,key,source);
        check(Utilities.globalQueue.tasks.isEmpty(),"ignore wrong file and wrong login slot");
        File privateFile=new File(loader.folder(),"received.wgsnap");
        WegramSnapshotFile.write(privateFile,OWNER,BODY);
        bus.post(fileLoaded,key,cached);bus.post(fileLoadFailed,key,2);
        loader.finish(privateFile);
        download.settled(1,0);check(BODY.equals(download.body),"download result");
        check(!privateFile.getParentFile().exists() && cached.length()==1,"private restore preserves truncated existing file");
        WegramSnapshotFile.write(cached,OWNER,BODY);
        Attempt hit=new Attempt();hit.fetch(self);hit.settled(1,0);
        check(loader.loads==1 && BODY.equals(hit.body),"cache hit without a second fetch");
        Attempt replaced=new Attempt();replaced.fetch(self);Utilities.globalQueue.drain();session++;
        replaced.settled(0,1);check(replaced.body==null,"ignore previous session after background read");
        WegramSnapshotFile.write(cached,OWNER+1,BODY);
        Attempt otherOwner=new Attempt();otherOwner.fetch(self);otherOwner.settled(0,1);
        check(otherOwner.body==null,"never return another owner's cached payload");
        var missing=snapshot(9,size);String missingKey=FileLoader.getAttachFileName(missing.media.document);
        Attempt failed=new Attempt();failed.fetch(missing);drain();loader.finish(null);
        bus.post(fileLoadFailed,missingKey,2);bus.post(fileLoaded,missingKey,source);failed.settled(0,1);
        check(!loader.folder().exists(),"failed restore removes staging directory");
        Attempt early=new Attempt();early.fetch(missing);early.transfer.close();early.settled(0,0);
        check(loader.cancellations==0,"cancel before dispatch never starts a request");
        int beforeReuse=loader.loads;
        Attempt reset=new Attempt();reset.fetch(missing);session++;reset.settled(0,1);
        check(loader.loads==beforeReuse,"queued restore cannot start after login replacement");
        Attempt beforeDelivery=new Attempt();beforeDelivery.fetch(missing);drain();
        File completing=new File(loader.folder(),"completed.wgsnap");
        WegramSnapshotFile.write(completing,OWNER,BODY);
        loader.finish(completing);
        AndroidUtilities.ui.drain();
        beforeDelivery.transfer.close();beforeDelivery.settled(0,0);
        check(!completing.getParentFile().exists(),"close during read still releases a delivered file");
        Attempt late=new Attempt();late.fetch(missing);drain();
        File interrupted=loader.folder();
        check(new File(interrupted,"1_77.temp").createNewFile() && new File(interrupted,"1_77_64.pt").createNewFile(),
                "simulated partial writes");
        AndroidUtilities.expire();drain();
        check(loader.cancellations==1,"timeout must stop the owned download");
        check(!interrupted.exists(),"cancelled download removes body and resume data");
        Attempt repeated=new Attempt();repeated.fetch(missing);drain();
        File retried=new File(loader.folder(),"completed.wgsnap");
        check(!retried.getParentFile().equals(interrupted),"retry has a fresh private directory");
        WegramSnapshotFile.write(retried,OWNER,BODY);
        bus.post(fileLoadFailed,missingKey,1);
        loader.finish(retried);repeated.settled(1,0);
        check(!retried.exists(),"unrelated late cancellation does not fail retry");
        loader.alreadyLoading=true;
        Attempt shared=new Attempt();shared.fetch(missing);shared.transfer.close();shared.settled(0,0);
        check(loader.cancellations==1,"do not interrupt an unrelated download");
        Attempt join=new Attempt();join.fetch(missing);bus.post(fileLoaded,missingKey,source);join.settled(1,0);
        check(source.exists(),"read but never delete a shared download");
        loader.alreadyLoading=false;
        Attempt later=new Attempt();later.fetch(missing);drain();
        File temp=loader.getPathToAttach(missing.media.document,true);
        WegramSnapshotFile.write(temp,OWNER,BODY);
        loader.alreadyLoading=true;later.transfer.close();later.settled(0,0);
        check(loader.cancellations==2 && temp.exists() && !loader.folder().exists(),
                "a later consumer keeps its independent download while private work is cancelled");
        loader.alreadyLoading=false;
        check(temp.delete(),"prepare private download");
        Attempt owned=new Attempt();owned.fetch(missing);drain();
        File received=new File(loader.folder(),"received.wgsnap");
        WegramSnapshotFile.write(received,OWNER,BODY);
        loader.finish(received);owned.settled(1,0);
        check(!received.exists(),"dispose temporary downloaded snapshot after reading");
        WegramSnapshotFile.write(temp,OWNER,BODY);
        try(var f=new java.io.RandomAccessFile(temp,"rw")){f.seek(f.length()-1);f.write(0);}
        int oldLoads=loader.loads;
        Attempt repair=new Attempt();repair.fetch(missing);drain();
        check(loader.loads==oldLoads+1,"damaged cache is fetched once");
        received=new File(loader.folder(),"received.wgsnap");
        WegramSnapshotFile.write(received,OWNER,BODY);
        loader.finish(received);repair.settled(1,0);
        check(temp.exists() && !received.exists(),"repair preserves old unrelated cache");
        File stale=new File(loader.folder().getParentFile(),"receive-"+UUID.randomUUID());
        File untouched=new File(stale.getParentFile(),"receive-manual");
        check(stale.mkdir() && untouched.mkdir() && new File(stale,"resume.temp").createNewFile()
              && stale.setLastModified(1000) && untouched.setLastModified(1000),"simulate process death");
        WegramSnapshotFile.cleanup(ApplicationLoader.applicationContext.getCacheDir());
        check(!stale.exists() && untouched.exists(),"startup cleans only abandoned private restores");
        bus.post(fileLoaded,missingKey,source);late.settled(0,1);
        Attempt cancelled=new Attempt();cancelled.list();int request=rpc.sent;
        AndroidUtilities.expire();rpc.reply.deliver(response,null);cancelled.settled(0,1);
        check(rpc.cancelled==request && cancelled.found==null,"timeout cancels search and ignores late results");
        Attempt closed=new Attempt();closed.list();closed.transfer.close();
        rpc.reply.deliver(response,null);closed.settled(0,0);
    }
    public static void main(String[] args)throws Exception{
        outgoing();incoming();
        System.out.println("PASS "+checks+" Saved Messages transfer checks with offline RPC and file notification doubles");
    }
}""",
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--javac", default="javac")
    parser.add_argument("--java", default="java")
    args = parser.parse_args()
    loader = (ROOT / "messenger/FileLoader.java").read_text(encoding="utf-8")
    begin = loader.index("    public Runnable loadSnapshot(")
    restore = loader[begin:loader.index("    public boolean isLoadingFile(", begin)]
    assert "restore.operation = loadFileInternal(" in restore and "operation.cancelPrivateDownload();" in restore
    assert "restore != null ? restore.directory : getDirectory(MEDIA_DIR_CACHE)" in loader
    assert "restore.complete(finalFile);" in loader and "restore.complete(null);" in loader
    operation = (ROOT / "messenger/FileLoadOperation.java").read_text(encoding="utf-8")
    cancel = operation[operation.index("void cancelPrivateDownload()"):operation.index("private void cancel(boolean")]
    assert "cancelRequests(null);" in cancel and "onFail(false, 1);" in cancel
    with tempfile.TemporaryDirectory(prefix="wg-saved-transfer-") as folder:
        tmp = Path(folder)
        for name, source in STUBS.items():
            source = source.replace("@SNAPSHOT_LOADER@", restore)
            path = tmp / (name + ".java")
            path.parent.mkdir(exist_ok=True)
            path.write_text(f"package org.telegram.{path.parent.name};\n{source}", encoding="utf-8")
        classes = [ROOT / "ui/WegramSavedSnapshots.java", ROOT / "messenger/WegramSnapshotFile.java"]
        subprocess.run([args.javac, "-encoding", "UTF-8", "-proc:none", "-d", tmp,
                        *classes, *tmp.rglob("*.java")], check=True, timeout=40)
        subprocess.run([args.java, "-cp", tmp, f"-Dtest.cache={tmp}", "org.telegram.ui.TransferFixture"],
                       check=True, timeout=25)


if __name__ == "__main__":
    main()
