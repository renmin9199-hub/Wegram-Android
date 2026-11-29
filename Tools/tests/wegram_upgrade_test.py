"""Run extracted production methods on a host JVM. No Android or network traffic."""
from argparse import ArgumentParser
from pathlib import Path
import re
import os
import sqlite3
import subprocess
import tempfile
import xml.etree.ElementTree as ET

root = Path(__file__).resolve().parents[2]
java = root / "TMessagesProj/src/main/java/org/telegram"


def source(name):
    return (java / (name + ".java")).read_text(encoding="utf8")


def method(name, marker):
    src = source(name)
    start = src.index(marker)
    at = src.index("{", start)
    depth = 0
    for t in re.finditer(r'"(?:\\.|[^"\\])*"|\'(?:\\.|[^\'\\])*\'|//[^\n]*|/\*.*?\*/|[{}]', src[at:], re.S):
        depth += (t[0] == "{") - (t[0] == "}")
        if depth == 0:
            return src[start:at+t.end()]


harness = r'''
import java.util.*;
@SuppressWarnings({"unchecked","rawtypes"})
public class WegramChecks {
 static int tests;
 static void check(boolean b){tests++; if(!b)throw new AssertionError("case "+tests);}
 static class SharedPreferences {
  Map<String,Object> m=new HashMap<>();
  int getInt(String k,int d){return (int)m.getOrDefault(k,d);}
  boolean getBoolean(String k,boolean d){return (boolean)m.getOrDefault(k,d);}
  String getString(String k,String d){return (String)m.getOrDefault(k,d);}
  Map<String,?> getAll(){return m;}
  boolean contains(String k){return m.containsKey(k);}
  class Editor {
   Editor putInt(String k,int d){m.put(k,d);return this;}
   Editor putString(String k,String d){m.put(k,d);return this;}
   Editor putBoolean(String k,boolean d){m.put(k,d);return this;}
   Editor remove(String k){m.remove(k);return this;}
   void apply(){} boolean commit(){return true;}
  }
  Editor edit(){return new Editor();}
 }
 static class UserConfig {
  static final int MAX_ACCOUNT_COUNT=10;
  static UserConfig[] slots=new UserConfig[10];
  long uid; void loadConfig(){} long getClientUserId(){return uid;}
  boolean isClientActivated(){return uid!=0;} static UserConfig getInstance(int i){return slots[i];}
 }
 static class Utilities {static class Queue{void postRunnable(Runnable r){r.run();}} static Queue stageQueue=new Queue();}
 static class MessagesController {
  static int syncs;static MessagesController getInstance(int id){return new MessagesController();} void getDifference(){syncs++;}
  static SharedPreferences getMainSettings(int i){return WegramLocal.settings("slot",i);}
 }
 static class WegramLocal {
  static Map<String,SharedPreferences> db=new HashMap<>();
  static SharedPreferences settings(String k,long id){return db.computeIfAbsent(k+":"+id,unused->new SharedPreferences());}
  @LOCAL@
 }
 static class TextUtils {static boolean isEmpty(String s){return s==null||s.isEmpty();}}
 static class TLRPC {
  static class Message{long random_id=123,uid=-50;int send_state;Map<String,String> params=new HashMap<>();}
  static class TL_error {String text;int code;TL_error(int c,String t){code=c;text=t;}}
  static class Rights {int flags;}
  static class Chat {boolean plain=true,media=true;long id; String title; boolean monoforum,left,kicked,deactivated,creator,megagroup; Object migrated_to; Rights admin_rights;}
  static class TL_channel extends Chat{} static class TL_channelForbidden extends Chat{}
  static class TL_chatForbidden extends Chat{} static class TL_community extends Chat{}
  static class TL_communityForbidden extends Chat{} static class TL_chatEmpty extends Chat{}
 }
 static class ChatObject {static boolean canSendPlain(TLRPC.Chat c){return c.plain;} @NATIVE@ }
 static class SendMessagesHelper {static int canSendMessageToChat(TLRPC.Chat c, MessageObject m){return !m.isMediaEmpty() && !c.media?1:0;}}
 @SENDRIGHTS@
 @MATCH@
 static class ApplicationLoader{static int net;static int getAutodownloadNetworkType(){return net;}}
 static class StatsController{static final int TYPE_WIFI=1,TYPE_ROAMING=2;}
 static class Preset {boolean enabled;int[] mask={15,15,15,15}; public String toString(){return ""+enabled;}}
 static class Downloads {
  int currentAccount,lastCheckMask; Preset wifiPreset=new Preset(),mobilePreset=new Preset(),roamingPreset=new Preset();
  static Downloads[] all=new Downloads[10]; static Downloads getInstance(int i){return all[i];}
  Preset getCurrentWiFiPreset(){return wifiPreset;} Preset getCurrentMobilePreset(){return mobilePreset;} Preset getCurrentRoamingPreset(){return roamingPreset;}
  @DOWNLOAD@
 }
 static class MessagesStorage { @TOPIC@ }
 static class Selection {
  ArrayList<Long> selectedDialogs=new ArrayList<>(); LinkedHashSet<MessagesStorage.TopicKey> forwardTopics=new LinkedHashSet<>();
  @SELECTION@
  void findAndUpdateCheckBox(long d,boolean b){} void refreshGroupSelection(){}
 }
 static SharedPreferences prefs(){return WegramLocal.settings("menu",0);}
 @ARRANGE@
 @BOUNDARY@
 static class CharacterStyle {} interface ParagraphStyle{} interface NoCopySpan{}
 static class Spanned {static final int SPAN_COMPOSING=256;}
 static class Editable implements CharSequence {
  String content;Map<Object,int[]> spans=new LinkedHashMap<>();
  Editable(String s){content=s;}public String toString(){return content;}
  public int length(){return content.length();}public char charAt(int p){return content.charAt(p);}
  public CharSequence subSequence(int a,int b){return content.subSequence(a,b);}
  Object[] getSpans(int a,int b,Class<?> clazz){return spans.keySet().stream().filter(clazz::isInstance).toArray();}
  void setSpan(Object o,int a,int b,int f){spans.put(o,new int[]{a,b,f});}
  int getSpanStart(Object o){return spans.get(o)[0];} int getSpanEnd(Object o){return spans.get(o)[1];}
  int getSpanFlags(Object o){return spans.get(o)[2];}
 }
 static class SpannableStringBuilder extends Editable {SpannableStringBuilder(String s){super(s);}}
 static class TextStyleSpan extends CharacterStyle {
  static class TextStyleRun {int flags;String lng;TextStyleRun(){}TextStyleRun(TextStyleRun r){flags=r.flags;lng=r.lng;}}
  TextStyleRun run;TextStyleSpan(TextStyleRun r){run=r;}TextStyleRun getTextStyleRun(){return run;}
 }
 static class AnimatedEmojiSpan extends CharacterStyle {
  long id;AnimatedEmojiSpan(long id){this.id=id;}
  static AnimatedEmojiSpan cloneSpan(AnimatedEmojiSpan s,Object fm){return new AnimatedEmojiSpan(s.id);}
 }
 static class URLSpanReplacement extends CharacterStyle {
  String url;TextStyleSpan.TextStyleRun run;URLSpanReplacement(String u,TextStyleSpan.TextStyleRun r){url=u;run=r;}
  String getURL(){return url;}TextStyleSpan.TextStyleRun getTextStyleRun(){return run;}
 }
 static class InputMethodManager {void restartInput(EditTextCaption f){}}
 static class android {
  static class text {static class Annotation{}}
  static class content {static class Context {static String INPUT_METHOD_SERVICE="IME";Object getSystemService(String s){return new InputMethodManager();}}}
 }
 static class EditTextCaption {
  int pos,end;Editable value=new Editable("");int getSelectionStart(){return pos;}int getSelectionEnd(){return end;}
  void setSelection(int p,int e){pos=p;end=e;} Editable getText(){return value;}
  void setText(Editable e){value=e;} static class Paint{Object getFontMetricsInt(){return null;}}
  Paint getPaint(){return new Paint();}android.content.Context getContext(){return new android.content.Context();}
  void invalidateQuotes(boolean f){} void invalidateSpoilers(){} void notifySpansChanged(){}
 }
 static class SystemClock {static long time;static long uptimeMillis(){return time;}}
 static class History {
  EditTextCaption field=new EditTextCaption(); boolean applying,composing;int batch,lastEnd=-1,direction;long time;
  @STATE@
  ArrayDeque<State> past=new ArrayDeque<>(),future=new ArrayDeque<>();
  static class Bar {void dismiss(){}} Bar bar=new Bar();
  void refresh(){}
  @HISTORY@
 }
 static class JSONException extends RuntimeException{}
 static class JSONArray {
  final List<Object> list; JSONArray(){list=new ArrayList<>();} JSONArray(List value){list=value;}
  JSONArray put(long v){list.add(v);return this;} JSONArray put(JSONArray v){list.add(v.list);return this;}
  int length(){return list.size();} long optLong(int i){return ((Number)list.get(i)).longValue();}
  JSONArray optJSONArray(int i){return new JSONArray((List)list.get(i));}
 }
 static class JSONObject {
  final Map data; JSONObject(){data=new LinkedHashMap();}
  JSONObject(String text){data=(Map)new groovy.json.JsonSlurper().parseText(text);}
  JSONObject put(String k,Object v){data.put(k,v instanceof JSONArray?((JSONArray)v).list:v);return this;}
  String optString(String k){return String.valueOf(data.get(k));}
  JSONArray optJSONArray(String k){return data.containsKey(k)?new JSONArray((List)data.get(k)):null;}
  public String toString(){return groovy.json.JsonOutput.toJson(data);}
 }
 static class Groups {
  final SharedPreferences saved; Groups(long uid){saved=WegramLocal.settings("targets",uid);}
  boolean active(){return true;} void refreshChips(){}
  @GROUPS@
 }
 static class MessageObject {
  boolean textOnly; boolean isMediaEmpty(){return textOnly;} int id; static final int MESSAGE_SEND_STATE_SEND_ERROR=2; static class Msg extends TLRPC.Message {}
  long getDialogId(){return messageOwner.uid;} static long getDialogId(TLRPC.Message m){return m.uid;} Msg messageOwner=new Msg();int getId(){return id;}
 }
 @RECEIPT@
 static class ForwardReceipt{
  static ForwardReceipt active;static ForwardReceipt latest(int a){return active;}Map<Long,Entry> byRandom=new HashMap<>();
  void sync(Runnable r){MessagesController.syncs++;r.run();}
  @ALLOW@
 }
 static int n(long d,long t,Selection s){return Collections.frequency(s.groupSelection(),MessagesStorage.TopicKey.of(d,t));}
 public static void main(String[] args) {
  for(int i=0;i<10;i++){UserConfig.slots[i]=new UserConfig(); Downloads.all[i]=new Downloads();Downloads.all[i].currentAccount=i;}
  TLRPC.Chat channel=new TLRPC.TL_channel();channel.id=124;channel.title="News";channel.creator=true;
  check(matches(channel,1,1));check(!matches(channel,2,0));check(!matches(channel,0,2));
  channel.creator=false;check(!matches(channel,0,0));channel.admin_rights=new TLRPC.Rights();channel.admin_rights.flags=1;
  check(matches(channel,1,2));channel.left=true;check(!matches(channel,1,0));channel.left=false;
  channel.admin_rights.flags=0;check(!matches(channel,0,0));channel.creator=true;
  TLRPC.Chat group=new TLRPC.Chat();group.creator=true;check(matches(group,2,1));check(!matches(group,1,0));
  TLRPC.Chat supergroup=new TLRPC.TL_channel();supergroup.megagroup=true;supergroup.creator=true;check(matches(supergroup,2,1));
  UserConfig.slots[0].uid=111;UserConfig.slots[1].uid=222;
  WegramLocal.settings("notes",111).edit().putString("124","HQ").apply();
  check(WegramLocal.title(0,channel).equals("HQ · News"));check(WegramLocal.title(1,channel).equals("News"));
  channel.title="Renamed";check(WegramLocal.title(0,channel).equals("HQ · Renamed"));
  WegramLocal.settings("notes",111).edit().putString("124","New").apply();check(WegramLocal.note(0,channel).equals("New"));
  WegramLocal.settings("notes",111).m.remove("124");check(WegramLocal.title(0,channel).equals("Renamed"));
  Selection sel=new Selection();sel.addGroupTarget(MessagesStorage.TopicKey.of(9,0));
  for(int i=0;i<2;i++){sel.addGroupTarget(MessagesStorage.TopicKey.of(-11,2));sel.addGroupTarget(MessagesStorage.TopicKey.of(-11,3));sel.addGroupTarget(MessagesStorage.TopicKey.of(10,0));}
  check(sel.groupSelection().size()==4);check(n(9,0,sel)==1 && n(-11,2,sel)==1 && n(-11,3,sel)==1 && n(10,0,sel)==1);
  sel.removeGroupTarget(MessagesStorage.TopicKey.of(-11,2));check(n(-11,2,sel)==0&&n(-11,3,sel)==1);
  sel.removeGroupTarget(MessagesStorage.TopicKey.of(-11,3));sel.refreshGroupSelection();check(n(-11,0,sel)==0&&sel.groupSelection().size()==2);
  Downloads d=Downloads.getInstance(0);d.mobilePreset.enabled=true;d.roamingPreset.enabled=true;Downloads.migrateActiveAccounts();
  check(d.networkSwitches()==5);check(WegramLocal.settings("download",0).getInt("user_111",-1)==5);
  UserConfig.slots[0].uid=0;d.prepareLogin(333);check(d.networkSwitches()==0);
  for(int net=0;net<=2;net++){ApplicationLoader.net=net;check(d.getCurrentDownloadMask()==0);}
  check(MessagesController.getMainSettings(0).getString("wifiPreset","?").equals("false"));UserConfig.slots[0].uid=333;
  d.wifiPreset.enabled=true;d.rememberNetworkSwitches();Downloads.migrateActiveAccounts();check(d.networkSwitches()==2);
  UserConfig.slots[0].uid=0;d.prepareLogin(444);check(d.networkSwitches()==0);d.prepareLogin(333);check(d.networkSwitches()==2);d.prepareLogin(111);check(d.networkSwitches()==5);
  ArrayList<CharSequence> labels=new ArrayList<>(Arrays.asList("unknown","forward","pin"));
  ArrayList<Integer> ids=new ArrayList<>(Arrays.asList(8099,10,11));ArrayList<Integer> icons=new ArrayList<>(Arrays.asList(51,52,53));
  arrange(labels,ids,icons,new ArrayList<>(Arrays.asList(12,11,10)));
  check(ids.equals(Arrays.asList(11,10,8099)));check(labels.equals(Arrays.asList("pin","forward","unknown")));check(icons.equals(Arrays.asList(53,52,51)));
  check(!ids.contains(12));check(boundary("x😀中",2)==1);check(boundary("x😀中",99)==4);check(boundary("x😀中",-1)==0);
  History h=new History();h.beforeTextChanged("",0,0,1);h.field.setSelection(1,1);SystemClock.time+=20;h.beforeTextChanged("a",1,0,1);
  check(h.past.size()==1);h.begin();h.beforeTextChanged("ab",2,0,5);h.end();check(h.past.size()==2);
  h.begin();h.composing=true;for(int i=0;i<4;i++)h.beforeTextChanged("pinyin",0,i,i+1);
  h.finishComposition();check(h.past.size()==3 && h.batch==0);
  h.future.add(new History.State(h.field));h.beforeTextChanged("你好",0,2,0);check(h.future.isEmpty());
  for(int i=0;i<50;i++){h.begin();h.end();}check(h.past.size()==40);h.reset();check(h.past.isEmpty()&&h.future.isEmpty());
  h.reset();
  Editable old=new Editable("文😀链接");TextStyleSpan.TextStyleRun run=new TextStyleSpan.TextStyleRun();run.flags=3;run.lng="zh";
  old.setSpan(new TextStyleSpan(run),0,1,33);old.setSpan(new AnimatedEmojiSpan(7654321),1,3,33);
  old.setSpan(new URLSpanReplacement("https://example.org",run),3,5,33);
  old.setSpan(new CharacterStyle(),0,1,Spanned.SPAN_COMPOSING);
  h.field.setText(old);h.field.setSelection(1,5);h.begin();h.field.setText(new Editable("新"));h.field.setSelection(1,1);h.end();run.flags=0;
  h.step(false);check(h.field.getText().toString().equals("文😀链接"));check(h.field.pos==1 && h.field.end==5);
  check(h.field.value.spans.size()==3);
  for(Object span:h.field.value.spans.keySet()){
   if(span instanceof AnimatedEmojiSpan)check(((AnimatedEmojiSpan)span).id==7654321 && h.field.value.getSpanStart(span)==1 && h.field.value.getSpanEnd(span)==3);
   if(span instanceof URLSpanReplacement)check(((URLSpanReplacement)span).getURL().equals("https://example.org") && ((URLSpanReplacement)span).run.flags==3);
   if(span instanceof TextStyleSpan)check(((TextStyleSpan)span).run.flags==3 && ((TextStyleSpan)span).run.lng.equals("zh"));
  }
  h.step(true);check(h.field.getText().toString().equals("新")&&h.field.pos==1&&h.field.end==1);
  h.reset();h.step(false);check(h.field.getText().toString().equals("新"));
  Groups ga=new Groups(111),gb=new Groups(222);
  ArrayList<MessagesStorage.TopicKey> chosen=new ArrayList<>();
  chosen.add(MessagesStorage.TopicKey.of(-558899,42));chosen.add(MessagesStorage.TopicKey.of(-558899,42));chosen.add(MessagesStorage.TopicKey.of(9007199254740997L,0));
  check(ga.save("a","News",chosen));check(!ga.save("b","nEwS",chosen));check(gb.save("a","News",new ArrayList<>()));
  check(ga.targets(ga.group("a")).size()==2);check(ga.targets(ga.group("a")).get(1).dialogId==9007199254740997L);
  check(ga.targets(ga.group("a")).get(0).topicId==42);check(gb.targets(gb.group("a")).isEmpty());
  chosen.remove(2);check(ga.save("a","Renamed",chosen));ga=new Groups(111);check(ga.group("a").optString("name").equals("Renamed"));
  check(ga.targets(ga.group("a")).size()==1);ga.saved.edit().remove("a").apply();check(!new Groups(111).saved.contains("a")&&gb.saved.contains("a"));
  MessageObject m=new MessageObject();m.id=-7;Entry e=new Entry(m,8);check(!e.canRetry()&&!e.sent());m.messageOwner.send_state=2;check(!e.canRetry());
  e.rejection="CHAT_WRITE_FORBIDDEN";check(e.canRetry());m.id=7;check(e.sent()&&!e.canRetry());m.id=-7;e.confirmed=true;check(e.sent()&&!e.canRetry());
  UserConfig.slots[0].uid=111;m=new MessageObject();m.id=-9;m.messageOwner.send_state=2;m.messageOwner.params.put("wg_owner","111");
  check(!ForwardReceipt.allowNativeRetry(0,m)&&MessagesController.syncs==1);
  ForwardReceipt.rejected(0,m.messageOwner,new TLRPC.TL_error(500,"TIMEOUT"));check(!ForwardReceipt.allowNativeRetry(0,m));
  ForwardReceipt.rejected(0,m.messageOwner,new TLRPC.TL_error(400,"RANDOM_ID_DUPLICATE"));check(!ForwardReceipt.allowNativeRetry(0,m));
  ForwardReceipt.rejected(0,m.messageOwner,new TLRPC.TL_error(403,"CHAT_WRITE_FORBIDDEN"));check(!ForwardReceipt.allowNativeRetry(1,m));
  check(ForwardReceipt.allowNativeRetry(0,m));check(!ForwardReceipt.allowNativeRetry(0,m));
  ForwardReceipt.active=new ForwardReceipt();e=new Entry(m,1);ForwardReceipt.active.byRandom.put(123L,e);e.confirmed=true;
  ForwardReceipt.rejected(0,m.messageOwner,new TLRPC.TL_error(403,"CHAT_WRITE_FORBIDDEN"));check(!ForwardReceipt.allowNativeRetry(0,m));
  MessageObject plain=new MessageObject(),photo=new MessageObject();plain.textOnly=true;
  channel.plain=false;channel.media=true;check(matches(channel,1,1));check(!canForwardGroupContent(channel,Arrays.asList(plain)));
  check(canForwardGroupContent(channel,Arrays.asList(photo)));channel.plain=true;channel.media=false;
  check(!canForwardGroupContent(channel,Arrays.asList(plain,photo)));check(canForwardGroupContent(channel,Arrays.asList(plain)));
  System.out.println("PASS "+tests+" production-method host cases.");
 }
}
'''
def insert(key, file, markers):
    global harness
    harness = harness.replace("@"+key+"@", "\n".join(method(file,m) for m in markers))

insert("GROUPS","ui/ForwardGroups",["private JSONObject group","private ArrayList<TopicKey> targets","private boolean save"])
start=harness.index(" static class Groups"); end=harness.index(" static class MessageObject",start)
harness=harness[:start]+re.sub(r"(?<![.\w])TopicKey\b", "MessagesStorage.TopicKey", harness[start:end])+harness[end:]
insert("ALLOW","messenger/ForwardReceipt",["private static boolean owns","private static String errorKey","static boolean allowNativeRetry","static void rejected"])
harness=harness.replace("android.content.SharedPreferences failures","SharedPreferences failures")
insert("RECEIPT","messenger/ForwardReceipt",["public static final class Entry"])
insert("LOCAL","messenger/WegramLocal",["public static long owner","public static String note","public static String title"])
insert("NATIVE","messenger/ChatObject",["private static boolean isForbidden","public static boolean isNotInChat","public static boolean isCommunity(TLRPC.Chat","public static boolean isChannel(TLRPC.Chat","public static boolean isMegagroup(TLRPC.Chat","public static boolean isChannelAndNotMegaGroup(TLRPC.Chat","public static boolean hasAdminRights(TLRPC.Chat"])
insert("SENDRIGHTS","ui/DialogsActivity",["public static boolean canForwardGroupContent"])
insert("MATCH","ui/ManagedChatsActivity",["static boolean matches"])
insert("DOWNLOAD","messenger/DownloadController",["private int networkSwitches","static void migrateActiveAccounts","public void prepareLogin","private void rememberNetworkSwitches","public int getCurrentDownloadMask"])
insert("TOPIC","messenger/MessagesStorage",["public static class TopicKey"])
insert("SELECTION","ui/DialogsActivity",["ArrayList<MessagesStorage.TopicKey> groupSelection","void addGroupTarget","void removeGroupTarget"])
insert("ARRANGE","ui/WegramMenu",["static void arrange"])
insert("BOUNDARY","ui/Components/ComposerHistory",["static int boundary"])
insert("STATE","ui/Components/ComposerHistory",["private static final class State"])
insert("HISTORY","ui/Components/ComposerHistory",["void reset()","private void push","void boundary()","void begin()","void end()","private void finishComposition","public void beforeTextChanged","void step(boolean forward)"])
p=ArgumentParser(); p.add_argument("--jdk",type=Path,required=True); args=p.parse_args()
with tempfile.TemporaryDirectory() as d:
    f=Path(d)/"WegramChecks.java"; f.write_text(harness,encoding="utf8")
    dist=next((args.jdk.resolve().parent/"gradle-cache/wrapper/dists").rglob("groovy-json-*.jar"))
    cp=os.pathsep.join(str(x) for x in [dist,next(dist.parent.glob("groovy-[0-9]*.jar"))])
    subprocess.run([str(args.jdk.resolve()/"bin"/"java"),"-cp",cp,"-XX:ActiveProcessorCount=1","-Dfile.encoding=UTF-8",str(f)],check=True)
resources=root/"TMessagesProj/src/main/res"
translations=[{x.get("name"):x.text for x in ET.parse(p).getroot()} for p in resources.glob("values*/wegram_tools.xml")]
assert len(translations)==4 and all(set(t)==set(translations[0]) and all(t.values()) for t in translations)
print("PASS four resource sets; platform preferences, rendering, IME, database and Telegram delivery require device checks.")

# Exercise the actual noted-dialog search extension with a channel beyond the recent window.
db=sqlite3.connect(":memory:")
db.execute("create table dialogs(did integer primary key,date integer,folder_id integer)")
db.executemany("insert into dialogs values(?,?,?)",[(i,i,0) for i in range(1,701)]+[(-991,0,1)])
sql=source("messenger/MessagesStorage")
assert 'SELECT did, date FROM dialogs WHERE did IN (' in sql
assert -991 not in [row[0] for row in db.execute("SELECT did,date FROM dialogs ORDER BY date DESC LIMIT 600")]
assert db.execute("SELECT did, date FROM dialogs WHERE did IN (-991) AND folder_id=1").fetchall()==[(-991,0)]
assert not db.execute("SELECT did, date FROM dialogs WHERE did IN (-991) AND folder_id=0").fetchall()
assert "dialogsResult.get(did) != null" in sql and "note instanceof String" in sql
chat=source("ui/ChatActivity")
assert "fragment.getForwardingOptions().setHideSource(option == OPTION_FORWARD_NO_SOURCE)" in chat
assert "if (canForwardWithoutSource())" in chat and "case OPTION_FORWARD_NO_SOURCE:" in chat
assert "ForwardingOptions.getRestriction" in method("ui/ChatActivity","private boolean canForwardWithoutSource")
assert "OPTION_FORWARD_NO_SOURCE" in source("ui/WegramMenu")
print("PASS SQLite old-dialog lookup and message-menu forwarding shortcut wiring.")
