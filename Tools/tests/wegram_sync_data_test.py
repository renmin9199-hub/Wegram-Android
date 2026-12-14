"""Offline round trip of the four portable categories with isolated synthetic accounts."""

import argparse
import os
from pathlib import Path
import re
import subprocess
import sys
import tempfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
from forward_group_store_test import STUBS as FORWARD
from wegram_quick_reply_test import STUBS as REPLIES
from wegram_contact_folder_membership_test import block

JAVA = Path(__file__).resolve().parents[2] / "TMessagesProj/src/main/java/org/telegram"


def read(file):
    return (JAVA / file).read_text(encoding="utf-8")


def fixtures():
    result = {**REPLIES, **FORWARD}
    p = "android/text/TextUtils.java"
    result[p] = REPLIES[p].replace("class TextUtils {", "class TextUtils { public static boolean isEmpty(CharSequence v){return v==null||v.length()==0;}")
    p = "android/content/SharedPreferences.java"
    result[p] = result[p].replace("public Editor edit()", """
    public String getString(String key, String fallback) { return (String) memory.getOrDefault(key, fallback); }
    public Editor edit()""").replace("public boolean commit()", """
        public void apply(){commit();}
        public boolean commit()""")
    p = "org/telegram/messenger/UserConfig.java"
    result[p] = result[p].replace("public static int selectedAccount;", """
    public static int selectedAccount;
    public static final int MAX_ACCOUNT_COUNT = 2;
    public long getClientUserId(){return owner;}
    public long getLocalDataSession(long id){return id==owner && session.equals("original")?1:0;}""")
    p = "org/telegram/messenger/WegramLocal.java"
    result[p] = result[p].replace("Map<Long,", "Map<String,").replace(
        'if (!section.equals("targets")) throw new AssertionError(section);', "").replace(
        "computeIfAbsent(owner,", 'computeIfAbsent(section+owner,').replace(
        "public static String title", """
    static boolean deleteOwnerSettings(String section,long id){data.remove(section+id);return true;}
    public static String title""")
    p = "org/telegram/messenger/DialogObject.java"
    dialog = read("messenger/DialogObject.java")
    result[p] = "package org.telegram.messenger; public class DialogObject {\n" + "\n".join(
        block(dialog, f"public static boolean {name}(") for name in
        ("isUserDialog", "isChatDialog", "isEncryptedDialog", "isFolderDialogId")
    ) + "public static int getEncryptedChatId(long id){return (int)id;}}"
    p = "org/telegram/tgnet/TLRPC.java"
    result[p] = REPLIES[p].replace("public class TLRPC {", FORWARD[p].split("package org.telegram.tgnet;")[1].rsplit("}", 1)[0])
    result["org/telegram/messenger/NotificationCenter.java"] = """
package org.telegram.messenger;
public class NotificationCenter {
 public static int updates, reloads;
 public static final int updateInterfaces=1, dialogsNeedReload=2;
 public static NotificationCenter getInstance(int account){if(account!=0)throw new AssertionError();return new NotificationCenter();}
 public void postNotificationName(int id,Object... args){if(id==1)updates++;else if(id==2)reloads++;}
}"""
    p = "org/telegram/messenger/MessagesController.java"
    result[p] = result[p].replace("class MessagesController {", "class MessagesController { public static final int UPDATE_MASK_ALL=0xffff;")
    result["org/telegram/messenger/AndroidUtilities.java"] = """
    package org.telegram.messenger;
    public class AndroidUtilities { public static void runOnUIThread(Runnable task){task.run();} }"""
    # Gson supplies the host JSON implementation. Expose Android's Integer/Long distinction.
    result["org/json/JSONException.java"] = REPLIES["org/json/JSONException.java"].replace(
        "public JSONException(Throwable", "public JSONException(String s){super(s);} public JSONException(Throwable")
    result["org/json/JSONTokener.java"] = REPLIES["org/json/JSONTokener.java"].replace(
        "return new JSONArray(raw);", 'return raw.stripLeading().startsWith("{")?new JSONObject(raw):new JSONArray(raw);')
    result["org/json/JSONArray.java"] = REPLIES["org/json/JSONArray.java"].replace("public int length()", """
        public JSONArray put(String s){value.add(s);return this;}
        public JSONArray put(long n){value.add(n);return this;}
        public JSONArray put(JSONArray a){value.add(a.value);return this;}
        public JSONObject getJSONObject(int i){return optJSONObject(i);}
        public JSONArray getJSONArray(int i){return new JSONArray(value.get(i).getAsJsonArray());}
        public Object opt(int i){return get(i);}
        public JSONArray optJSONArray(int i){return getJSONArray(i);}
        public String optString(int i,String ignored){return value.get(i).getAsString();}
        public int length()""")
    result["org/json/JSONObject.java"] = REPLIES["org/json/JSONObject.java"].replace(
        "return Long.valueOf(primitive.getAsString());", """
        long n=Long.parseLong(primitive.getAsString()); if(n==(int)n)return (int)n;return n;""").replace(
        "public int length()", """
        public JSONObject(String src)throws JSONException{value=JsonParser.parseString(src).getAsJsonObject();}
        public java.util.Iterator<String> keys(){return value.keySet().iterator();}
        public JSONObject getJSONObject(String k){return new JSONObject(value.getAsJsonObject(k));}
        public Object get(String k){return opt(k);}
        public JSONArray optJSONArray(String k){return new JSONArray(value.getAsJsonArray(k));}
        public JSONObject put(String k,Object v)throws JSONException{
            if(v instanceof JSONObject o)value.add(k,o.value);else value.addProperty(k,(String)v);return this;
        }
        public String toString(){return value.toString();}
        public int length()""")
    # Use the production contact parser, serializer, transaction plan and same-owner checks.
    # Replace only the SQLite API, whose schema is exercised in the membership test.
    store = read("messenger/WegramContactFolders.java")
    methods = "\n".join(block(store, sig) for sig in (
        "public static final class Folder", "public boolean isMemberId(", "public String exportBackup(", "public String emptyBackup(",
        "private String encodeBackup(", "private List<Folder> parseBackup(", "public boolean restoreBackup(",
        "private static String normalizeName(", "private static String decimal(",
    ))
    constants = "\n".join(re.findall(r"(?:private|public) static final int (?:MAX_\w+|BACKUP_VERSION) = .*?;", store))
    result["org/telegram/messenger/WegramContactFolders.java"] = CONTACTS.replace("/* BODY */", constants+"\n"+methods)
    for src in ("ui/WegramSyncData.java", "ui/ForwardGroupStore.java", "messenger/QuickReplyStore.java"):
        result["org/telegram/"+src] = read(src)
    result["org/telegram/ui/SyncHarness.java"] = HARNESS
    return result


CONTACTS = """
package org.telegram.messenger;
import java.util.*;
import org.json.*;
public class WegramContactFolders {
    long ownerId;
    static final Map<Long,List<Folder>> data = new HashMap<>();
    public static WegramContactFolders forAccount(int a){
        if(a!=UserConfig.selectedAccount)return null;
        WegramContactFolders c=new WegramContactFolders(); c.ownerId=WegramLocal.owner(a); return c;
    }
    public boolean isActive(){return WegramLocal.owner(UserConfig.selectedAccount)==ownerId;}
    public <T> void runAsync(java.util.function.Supplier<T> job,Utilities.Callback<T> cb){cb.run(job.get());}
    List<Folder> readFolders(long id){return new ArrayList<>(data.getOrDefault(ownerId,List.of()));}
    List<Folder> queryFolders(List<Folder> db,long id){return new ArrayList<>(db);}
    long ownedMemberCount(List<Folder> db){return db.stream().mapToLong(f->f.userIds.size()).sum();}
    long nextFolderOrder(List<Folder> db){return db.size();}
    void insertFolder(List<Folder> db,String name,List<Long> users,long order){db.add(new Folder(order+1,name,users));}
    boolean write(java.util.function.Predicate<List<Folder>> update){
        List<Folder> db=readFolders(0); if(!update.test(db))return false;data.put(ownerId,db);return true;
    }
    /* BODY */
}
"""

HARNESS = """
package org.telegram.ui;
import java.util.*;
import java.util.concurrent.*;
import org.telegram.messenger.*;
import org.telegram.messenger.MessagesStorage.TopicKey;
import org.json.*;
public class SyncHarness {
    static int checks;
    static void check(boolean value){if(!value) throw new AssertionError("case "+(checks+1));checks++;}
    static String export(WegramSyncData data) {
        String[] out={null};data.exportAsync(s->out[0]=s);return out[0];
    }
    static boolean restore(WegramSyncData data,String raw)throws Exception{
        var result=new CompletableFuture<Boolean>(); data.restoreAsync(raw,result::complete);
        Utilities.globalQueue.drain();return result.get(3,TimeUnit.SECONDS);
    }
    static void run() throws Exception {
        var data=WegramSyncData.capture(0);
        check(data.isActive() && data.owner()==111 && WegramSyncData.capture(1)==null);
        String empty=export(data);
        check(empty!=null && !WegramSyncData.hasData(empty) && restore(data,empty));
        var notes=WegramLocal.settings("notes",111);
        notes.edit().putString("123","Original").putString("124","Other").apply();
        notes.edit().putString("wegram_deletion_disk_write","old").apply();
        var groups=new ForwardGroupStore(0);
        String mixed=new UUID(0,12).toString(), safe=new UUID(0,13).toString();
        groups.save(mixed,"Unsafe",List.of(TopicKey.of(-900,0),TopicKey.of(0x4000000000000001L,0)),r->{});
        groups.save(safe,"Safe",List.of(TopicKey.of(-100,99)),r->{});
        Utilities.globalQueue.drain();
        var saved=new CompletableFuture<QuickReplyStore.WriteResult>();
        QuickReplyStore.save(0,111,0,"Reply","go","key","formatted",saved::complete);
        check(saved.get(3,TimeUnit.SECONDS)==QuickReplyStore.WriteResult.SAVED);
        var backup=new JSONObject(export(data));
        check(!backup.toString().contains("wegram_deletion_disk_write"));
        check(backup.getJSONArray("groups").length()==1 && !backup.toString().contains("Unsafe"));
        var folder=new JSONObject().put("name","Friends").put("userIds",new JSONArray().put("8001"));
        backup.getJSONObject("contacts").getJSONArray("folders").put(folder);
        String raw=backup.toString();
        check(WegramSyncData.hasData(raw));
        check(!restore(data,raw.replace("[-100,99]","[100,-99]")));
        notes.edit().putString("123","Local").remove("124").apply();
        UserConfig.selectedAccount=1;
        check(export(data)==null && !restore(data,raw));
        check(!restore(WegramSyncData.capture(1),raw) && WegramLocal.settings("notes",222).getAll().isEmpty());
        UserConfig.selectedAccount=0;
        check(!restore(data,raw.replace("Friends","x".repeat(101))) && !notes.contains("124"));
        check(!restore(data,raw.replace("8001","4611686018427387905")));
        check(!restore(data,raw.replace("-100","4611686018427387905")));
        check(!restore(data,raw.replace("Friends","x".repeat(12*1024*1024))));
        check(!restore(data,raw.replace("Original","x".repeat(65))) && !notes.contains("124"));
        check(restore(data,raw) && restore(data,raw) && restore(data,empty));
        check(notes.getString("123","").equals("Local") && notes.getString("124","").equals("Other"));
        check(org.telegram.messenger.NotificationCenter.updates==1 && org.telegram.messenger.NotificationCenter.reloads==1);
        check(new JSONObject(export(data)).getJSONObject("contacts").getJSONArray("folders").length()==1);
        check(QuickReplyStore.list(0,111).size()==1 && groups.list().size()==2);
        String[] selected={null};
        notes.edit().putString("125","x".repeat(65)).apply();
        data.exportAsync(WegramSyncData.GROUPS,s->selected[0]=s);
        check(selected[0]!=null && selected[0].contains("Safe") && !selected[0].contains("Friends")
                && !selected[0].contains("Local") && !selected[0].contains("Reply"));
        check(export(data)==null && restore(data,selected[0]));
        UserConfig.getInstance(0).session="replaced";
        check(!data.isActive() && !restore(data,raw) && export(data)==null);
        System.out.println("PASS "+checks+" offline portable settings checks with synthetic stores");
    }
    public static void main(String[] args)throws Exception{
        try { run(); } finally {
            var f=QuickReplyStore.class.getDeclaredField("writer"); f.setAccessible(true);
            ((ExecutorService)f.get(null)).shutdownNow();
        }
    }
}
"""


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--jdk", required=True, type=Path)
    parser.add_argument("--gson", required=True, type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="wg-sync-") as folder:
        tmp = Path(folder)
        for name, source in fixtures().items():
            path = tmp/name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(source, encoding="utf-8")
        subprocess.run([args.jdk/"bin/javac", "-encoding", "UTF-8", "-cp", args.gson, "-d", tmp,
                        *tmp.rglob("*.java")], check=True, timeout=40)
        subprocess.run([args.jdk/"bin/java", "-cp", str(tmp)+os.pathsep+str(args.gson),
                        "org.telegram.ui.SyncHarness"], check=True, timeout=40)


if __name__ == "__main__":
    main()
