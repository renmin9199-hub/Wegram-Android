"""Run extracted production methods on a host JVM. No Android or network traffic.

The complete forward target group store is covered by forward_group_store_test.py.
"""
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
import java.lang.ref.ReferenceQueue;
import java.lang.ref.WeakReference;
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
  static int selectedAccount;
  static UserConfig[] slots=new UserConfig[10];
  String session="fixture";String getNotificationSessionId(){return session;}
  long uid, autoDownloadConfigLoadTime, sessionGeneration=1;
  long getLocalDataSession(long owner){return uid==owner && uid!=0?sessionGeneration:0;}
  void saveConfig(boolean withFile){} void loadConfig(){} long getClientUserId(){return uid;}
  boolean isClientActivated(){return uid!=0;} static UserConfig getInstance(int i){return slots[i];}
 }
 static class Utilities {static int parseInt(String x){return Integer.parseInt(x);} static long parseLong(String x){return Long.parseLong(x);} static class Queue{void postRunnable(Runnable r){r.run();}} static Queue stageQueue=new Queue();}
 static class MessagesController {
  static int syncs;static MessagesController getInstance(int id){return new MessagesController();} void getDifference(){syncs++;}
  boolean richEditorAvailable(){return true;}
  static SharedPreferences getMainSettings(int i){return WegramLocal.settings("slot",i);}
 }
 static class WegramLocal {
  static Map<String,SharedPreferences> db=new HashMap<>();
  static SharedPreferences settings(String k,long id){return db.computeIfAbsent(k+":"+id,unused->new SharedPreferences());}
  @LOCAL@
 }
 static class TextUtils {static boolean isEmpty(String s){return s==null||s.isEmpty();}}
 static class TLRPC {
  static class TL_autoDownloadSettings {
    boolean disabled,video_preload_large,audio_preload_next,phonecalls_less_data;
    int photo_size_max, video_upload_maxbitrate, small_queue_active_operations_max, large_queue_active_operations_max;
    long video_size_max,file_size_max;
  }
  static class Document {final long id;Document(long id){this.id=id;}}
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
 static class TL_account {
  static class getAutoDownloadSettings {}
  static class autoDownloadSettings {
   TLRPC.TL_autoDownloadSettings low=new TLRPC.TL_autoDownloadSettings(),medium=new TLRPC.TL_autoDownloadSettings(),high=new TLRPC.TL_autoDownloadSettings();
  }
  static class saveAutoDownloadSettings {boolean low,high;TLRPC.TL_autoDownloadSettings settings;}
 }
 static class Downloads {
  interface Callback {void run(Object response,Object error);}
  Callback callback; Object sent;
  void sendRequest(Object request,Callback next){callback=next;sent=request;}
  void checkAutodownloadSettings(){}
  Downloads getConnectionsManager(){return this;}
  UserConfig getUserConfig(){return UserConfig.slots[currentAccount];}
  @DOWNLOAD_CONSTANTS@
  int currentAccount,lastCheckMask,currentMobilePreset,currentWifiPreset,currentRoamingPreset;
  boolean loadingAutoDownloadConfig;
  long presetOwner,presetRevision;
  ArrayList<Object> downloadingFiles=new ArrayList<>(),recentDownloadingFiles=new ArrayList<>(),unviewedDownloads=new ArrayList<>();
  Preset wifiPreset,mobilePreset,roamingPreset,lowPreset,mediumPreset,highPreset;
  Downloads(){restorePresets(null);}
  static Downloads[] all=new Downloads[10]; static Downloads getInstance(int i){return all[i];}
  Preset getCurrentWiFiPreset(){return wifiPreset;} Preset getCurrentMobilePreset(){return mobilePreset;} Preset getCurrentRoamingPreset(){return roamingPreset;}
  final HashMap<String, ArrayList<LoadingMessage>> loadingFileMessagesObservers=new HashMap<>();
  final ReferenceQueue<MessageObject> collectedMessages=new ReferenceQueue<>();
  @DOWNLOAD@
 }
 static class MessagesStorage { @TOPIC@ }
 static class Selection {
  ArrayList<Long> selectedDialogs=new ArrayList<>(); LinkedHashSet<MessagesStorage.TopicKey> forwardTopics=new LinkedHashSet<>();
  @SELECTION@
  void findAndUpdateCheckBox(long d,boolean b){} void refreshGroupSelection(){}
 }
 static SharedPreferences prefs(){return WegramLocal.settings("menu",0);}
 @MENU_IDS@
 @ARRANGE@
 @BOUNDARY@
 static class CharacterStyle {} interface ParagraphStyle{} interface NoCopySpan{}
 static class Spanned {static final int SPAN_COMPOSING=256,SPAN_EXCLUSIVE_EXCLUSIVE=33;}
 static class Editable implements CharSequence {
  String content;Map<Object,int[]> spans=new LinkedHashMap<>();EditTextCaption owner;
  Editable(String s){content=s;}public String toString(){return content;}
  Editable(CharSequence s){this(s.toString());if(s instanceof Editable t)spans.putAll(t.spans);}
  public int length(){return content.length();}public char charAt(int p){return content.charAt(p);}
  public CharSequence subSequence(int a,int b){return content.subSequence(a,b);}
  <T> T[] getSpans(int a,int b,Class<T> clazz){return spans.keySet().stream().filter(clazz::isInstance)
    .filter(s -> getSpanStart(s)<b && getSpanEnd(s)>a).map(clazz::cast)
    .toArray(size -> (T[])java.lang.reflect.Array.newInstance(clazz,size));}
  void setSpan(Object o,int a,int b,int f){spans.put(o,new int[]{a,b,f});}
  void removeSpan(Object span){spans.remove(span);}
  Editable insert(int position,CharSequence text){return replace(position,position,text);}
  Editable replace(int start,int end,CharSequence replacement){
   if(owner!=null)owner.composerHistory.beforeTextChanged(this,start,end-start,replacement.length());
   var changed=new LinkedHashMap<Object,int[]>(); int delta=replacement.length()-(end-start);
   spans.forEach((span,r) -> {if(r[1]<=start)changed.put(span,r);else if(r[0]>=end)changed.put(span,new int[]{r[0]+delta,r[1]+delta,r[2]});});
   if(replacement instanceof Editable added)added.spans.forEach((span,r) -> changed.put(span,new int[]{start+r[0],start+r[1],r[2]}));
   content=content.substring(0,start)+replacement+content.substring(end);spans=changed;
   if(owner!=null)owner.composerHistory.afterTextChanged(this);
   return this;
  }
  int getSpanStart(Object o){return spans.get(o)[0];} int getSpanEnd(Object o){return spans.get(o)[1];}
  int getSpanFlags(Object o){return spans.get(o)[2];}
 }
 static class SpannableStringBuilder extends Editable {SpannableStringBuilder(CharSequence s){super(s);}}
 static class SpannableString extends Editable {SpannableString(CharSequence s){super(s);}}
 static class TextStyleSpan extends CharacterStyle {
  static class TextStyleRun {int flags;String lng;TextStyleRun(){}TextStyleRun(TextStyleRun r){flags=r.flags;lng=r.lng;}}
  TextStyleRun run;TextStyleSpan(TextStyleRun r){run=r;}TextStyleRun getTextStyleRun(){return run;}
 }
 static class AnimatedEmojiSpan extends CharacterStyle {
  long id;boolean fromEmojiKeyboard;int cacheType;
  AnimatedEmojiSpan(long id){this.id=id;} AnimatedEmojiSpan(long id,Object metrics){this(id);}
  AnimatedEmojiSpan(TLRPC.Document document,Object metrics){this(document.id);}
  void applyFontMetrics(Object metrics,int cache){}
  static AnimatedEmojiSpan cloneSpan(AnimatedEmojiSpan s,Object fm){return new AnimatedEmojiSpan(s.id);}
 }
 static class URLSpanReplacement extends CharacterStyle {
  String url;TextStyleSpan.TextStyleRun run;URLSpanReplacement(String u,TextStyleSpan.TextStyleRun r){url=u;run=r;}
  String getURL(){return url;}TextStyleSpan.TextStyleRun getTextStyleRun(){return run;}
 }
 static class URLSpanUserMention extends CharacterStyle {
  final long id;URLSpanUserMention(long id){this.id=id;}
 }
 static class InputMethodManager {void restartInput(EditTextCaption f){}}
 static class android {
  static class text {static class Annotation{}}
  static class view {static class inputmethod {static class BaseInputConnection {static int getComposingSpanStart(Editable e){return -1;}}}}
  static class content {static class Context {static String INPUT_METHOD_SERVICE="IME";Object getSystemService(String s){return new InputMethodManager();}}}
 }
 enum BufferType {EDITABLE}
 static class EditTextBoldCursor {
  int pos,end;Editable value=new Editable("");int getSelectionStart(){return pos;}int getSelectionEnd(){return end;}
  int length(){return value.length();}void setSelection(int p){setSelection(p,p);}
  void setSelection(int p,int e){pos=p;end=e;} Editable getText(){return value;}
  void setText(CharSequence e){setText(e,BufferType.EDITABLE);}
  void setText(CharSequence e,BufferType type){value=new Editable(e==null?"":e);if(this instanceof EditTextCaption f)value.owner=f;}
  static class Paint{Object getFontMetricsInt(){return null;}}
  Paint getPaint(){return new Paint();}android.content.Context getContext(){return new android.content.Context();}
 }
 static class EditTextCaption extends EditTextBoldCursor {
  final History composerHistory=new History(this);boolean replacingComposerText,openEmptyUndoMenuOnRelease;int closedMenus;
  Mode floatingActionMode;
  class Mode {void finish(){closedMenus++;setSelection(0,0);floatingActionMode=null;}}
  EditTextCaption(){value.owner=this;}
  void invalidateQuotes(boolean f){} void invalidateSpoilers(){} void notifySpansChanged(){}
  void onComposerCompositionChanged(){} void onComposerUndoAvailabilityChanged(){}
  @EDITOR@
 }
 static class SystemClock {static long time;static long uptimeMillis(){return time;}}
 static class History {
  final EditTextCaption field; boolean applying,composing,undoAvailable;int batch,lastEnd=-1,direction;long time;
  History(EditTextCaption field){this.field=field;}
  @STATE@
  ArrayDeque<State> past=new ArrayDeque<>();
  @HISTORY@
 }
 static class FileLog {static void e(Exception e){throw new AssertionError(e);}static void w(String s){throw new AssertionError(s);}}
 static class Emoji {static CharSequence replaceEmoji(CharSequence value,Object metrics,boolean createNew,Object ignored){return value;}}
 static class AnimatedEmojiDrawable {static int getCacheTypeForEnterView(){return 1;}}
 static class AndroidUtilities {
  static Runnable pending;
  static void runOnUIThread(Runnable r){pending=r;}
  static void dispatch(){Runnable r=pending;pending=null;r.run();}
 }
 static class Context {
  static final String CLIPBOARD_SERVICE="clip",INPUT_METHOD_SERVICE="IME";
  Object getSystemService(String service){return new ClipboardManager();}
 }
 static class ClipboardManager {ClipData getPrimaryClip(){return new ClipData();}}
 static class ClipData {
  int getItemCount(){return 1;}ClipData getDescription(){return this;}ClipData getItemAt(int i){return this;}
  boolean hasMimeType(String type){return type.equals("text/html");}String getHtmlText(){return "<b>贴</b>";}
 }
 static class TL_iv {static class RichText{}}
 static class BlockRow{}
 static class RichHtml {static List<BlockRow> parse(String html,Map<Long,TL_iv.RichText> in){return List.of(new BlockRow());}}
 static class RichMessageConvert {
  static boolean isLossy(List<BlockRow> rows,Map<Long,TL_iv.RichText> authors){return false;}
  static CharSequence rowsToCharSequence(List<BlockRow> rows){
   var rich=new SpannableString("贴");rich.setSpan(new TextStyleSpan(new TextStyleSpan.TextStyleRun()),0,1,33);return rich;
  }
 }
 static class QuoteSpan {static class QuoteStyleSpan {Object span;}static void normalizeQuotes(Editable e){}}
 static class ComposerUi {
  EditTextCaption messageEditText=new EditTextCaption();EditTextBoldCursor mOverrideEditTextView;
  MessageObject editingMessageObject;int currentAccount,innerTextChange;long dialog_id;boolean destroyed;
  Context getContext(){return new Context();}
  void openRichEditorWithHtml(CharSequence before,String html,CharSequence after){throw new AssertionError("lossy fixture");}
  @COMPOSER_UI@
 }
 static class JSONException extends RuntimeException{}
 static class JSONArray {
  final List<Object> list; JSONArray(){list=new ArrayList<>();} JSONArray(List value){list=value;}
  JSONArray(String raw){this((List)new groovy.json.JsonSlurper().parseText(raw));}
  JSONArray put(long v){list.add(v);return this;} JSONArray put(JSONArray v){list.add(v.list);return this;}
  JSONArray put(String v){list.add(v);return this;}
  int length(){return list.size();} long optLong(int i){return ((Number)list.get(i)).longValue();}
  Object opt(int i){return i>=0&&i<length()?list.get(i):null;}
  String optString(int i,String fallback){return opt(i) instanceof String s?s:fallback;}
  JSONArray optJSONArray(int i){return opt(i) instanceof List<?> l?new JSONArray(l):null;}
  public String toString(){return groovy.json.JsonOutput.toJson(list);}
 }
 static class JSONObject {
  final Map data; JSONObject(){data=new LinkedHashMap();}
  JSONObject(String text){data=(Map)new groovy.json.JsonSlurper().parseText(text);}
  JSONObject put(String k,Object v){data.put(k,v instanceof JSONArray?((JSONArray)v).list:v);return this;}
  Object opt(String k){return data.get(k);}
  String optString(String k){return String.valueOf(data.get(k));}
  JSONArray optJSONArray(String k){return data.containsKey(k)?new JSONArray((List)data.get(k)):null;}
  public String toString(){return groovy.json.JsonOutput.toJson(data);}
 }
 static class MessageObject {
  boolean textOnly; boolean isMediaEmpty(){return textOnly;} int id; static final int MESSAGE_SEND_STATE_SEND_ERROR=2; static class Msg extends TLRPC.Message {}
  long getDialogId(){return messageOwner.uid;} static long getDialogId(TLRPC.Message m){return m.uid;} Msg messageOwner=new Msg();int getId(){return id;}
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
  Downloads d=Downloads.getInstance(0);d.mobilePreset.enabled=true;d.roamingPreset.enabled=true;Downloads.migrateAccount(0);
  check(d.networkSwitches()==5);check(WegramLocal.settings("download",0).getInt("user_111",-1)==5);
  d.loadingFileMessagesObservers.put("previous-owner",new ArrayList<>());
  UserConfig.slots[0].uid=0;d.prepareLogin(333);check(d.networkSwitches()==0);
  check(d.loadingFileMessagesObservers.isEmpty());
  for(int net=0;net<=2;net++){ApplicationLoader.net=net;check(d.getCurrentDownloadMask()==0);}
  check(WegramLocal.settings("download_presets",333).getString("wifiPreset","?").equals(d.wifiPreset.toString()));
  check(!MessagesController.getMainSettings(0).contains("wifiPreset"));UserConfig.slots[0].uid=333;
  d.wifiPreset.enabled=true; d.currentMobilePreset=1; d.wifiPreset.sizes[2]=3500000000L;
  d.wifiPreset.mask[2]=1; d.rememberNetworkSwitches();Downloads.migrateAccount(0);check(d.networkSwitches()==2);
  UserConfig.slots[0].uid=0;d.prepareLogin(444);check(d.networkSwitches()==0);
  check(d.currentMobilePreset==3 && d.wifiPreset.sizes[2]!=3500000000L && d.wifiPreset.mask[2]!=1);
  Downloads moved=Downloads.getInstance(5); moved.prepareLogin(333);check(moved.networkSwitches()==2);
  check(moved.currentMobilePreset==1 && moved.wifiPreset.sizes[2]==3500000000L && moved.wifiPreset.mask[2]==1);
  d.prepareLogin(333);check(d.networkSwitches()==2);d.prepareLogin(111);check(d.networkSwitches()==5);
  UserConfig.slots[0].uid=111;
  TL_account.autoDownloadSettings remote=new TL_account.autoDownloadSettings();
  remote.high.file_size_max=3_550_000_000L;remote.high.small_queue_active_operations_max=42;
  remote.medium.file_size_max=1_999_999L;remote.low.file_size_max=750_000L;
  d.loadAutoDownloadConfig(true); Downloads.Callback stale=d.callback;
  UserConfig.slots[0].uid=444;d.prepareLogin(444);
  stale.run(remote,null); AndroidUtilities.pending.run(); AndroidUtilities.pending=null;check(d.wifiPreset.sizes[2]!=3_550_000_000L);
  UserConfig.slots[0].uid=111;d.prepareLogin(111);
  d.loadAutoDownloadConfig(true);d.callback.run(remote,null); AndroidUtilities.pending.run(); AndroidUtilities.pending=null;
  check(d.wifiPreset.sizes[2]==3_550_000_000L && d.mobilePreset.sizes[2]==1_999_999L && d.roamingPreset.sizes[2]==750_000L);
  check(d.networkSwitches()==5);
  d.loadAutoDownloadConfig(true); d.wifiPreset.mask[2]=8; d.wifiPreset.sizes[2]=4_000_000_000L; d.rememberNetworkSwitches();
  d.callback.run(remote,null); AndroidUtilities.pending.run(); AndroidUtilities.pending=null; check(d.wifiPreset.sizes[2]==4_000_000_000L);
  for(int type=0;type<=2;type++){
   d.savePresetToServer(type); var payload=(TL_account.saveAutoDownloadSettings)d.sent;
   check(payload.low==(type==2) && payload.high==(type==1));
   check(payload.settings.disabled==(type==1));
   if(type==1)check(payload.settings.file_size_max==4_000_000_000L && payload.settings.small_queue_active_operations_max==42);
  }
  ArrayList<CharSequence> labels=new ArrayList<>(Arrays.asList("unknown","forward","pin"));
  ArrayList<Integer> ids=new ArrayList<>(Arrays.asList(8099,10,11));ArrayList<Integer> icons=new ArrayList<>(Arrays.asList(51,52,53));
  arrange(labels,ids,icons,new ArrayList<>(Arrays.asList(12,11,10)));
  check(ids.equals(Arrays.asList(11,10,8099)));check(labels.equals(Arrays.asList("pin","forward","unknown")));check(icons.equals(Arrays.asList(53,52,51)));
  check(!ids.contains(12));check(boundary("x😀中",2)==1);check(boundary("x😀中",99)==4);check(boundary("x😀中",-1)==0);
  History h=new EditTextCaption().composerHistory;h.beforeTextChanged("",0,0,1);h.field.setSelection(1,1);SystemClock.time+=20;h.beforeTextChanged("a",1,0,1);
  check(h.past.size()==1);h.begin();h.beforeTextChanged("ab",2,0,5);h.end();check(h.past.size()==2);
  h.begin();h.composing=true;for(int i=0;i<4;i++)h.beforeTextChanged("pinyin",0,i,i+1);
  h.finishComposition();check(h.past.size()==3 && h.batch==0);
  for(int i=0;i<50;i++){h.begin();h.end();}check(h.past.size()==40);h.reset();check(!h.canUndo());
  h.reset();
  Editable old=new Editable("文😀链接");TextStyleSpan.TextStyleRun run=new TextStyleSpan.TextStyleRun();run.flags=3;run.lng="zh";
  old.setSpan(new TextStyleSpan(run),0,1,33);old.setSpan(new AnimatedEmojiSpan(7654321),1,3,33);
  old.setSpan(new URLSpanReplacement("https://example.org",run),3,5,33);
  old.setSpan(new CharacterStyle(),0,1,Spanned.SPAN_COMPOSING);
  h.field.setText(old);h.field.setSelection(1,5);h.begin();h.field.setText(new Editable("新"));h.field.setSelection(1,1);h.end();run.flags=0;
  h.undo();check(h.field.getText().toString().equals("文😀链接"));check(h.field.pos==1 && h.field.end==5);
  check(h.field.value.spans.size()==3);
  for(Object span:h.field.value.spans.keySet()){
   if(span instanceof AnimatedEmojiSpan)check(((AnimatedEmojiSpan)span).id==7654321 && h.field.value.getSpanStart(span)==1 && h.field.value.getSpanEnd(span)==3);
   if(span instanceof URLSpanReplacement)check(((URLSpanReplacement)span).getURL().equals("https://example.org") && ((URLSpanReplacement)span).run.flags==3);
   if(span instanceof TextStyleSpan)check(((TextStyleSpan)span).run.flags==3 && ((TextStyleSpan)span).run.lng.equals("zh"));
  }
  h.reset();h.undo();check(h.field.getText().toString().equals("文😀链接"));
  ComposerUi composer=new ComposerUi();EditTextCaption field=composer.messageEditText;History history=field.composerHistory;
  field.getText().insert(0,"字");field.setSelection(1);
  field.setText(field.getText().insert(1,"😀"));check(!history.canUndo()); // 73759 emoji and panel path
  field.setText("");field.getText().insert(0,"字");field.setSelection(1);
  composer.onEmojiSelected("😀");check(field.getText().toString().equals("字😀") && history.past.size()==2);
  field.setSelection(0,1);field.floatingActionMode=field.new Mode();composer.closeComposerMenuForPanel();
  check(field.closedMenus==1 && field.pos==0 && field.end==1 && history.past.size()==2);
  history.undo();check(field.getText().toString().equals("字"));history.undo();check(field.length()==0 && !history.canUndo());
  field.getText().insert(0,"@张");field.setSelection(2);
  var mention=new SpannableString("张三 ");var mentionEntity=new URLSpanUserMention(4242);
  mention.setSpan(mentionEntity,0,3,33);composer.replaceWithText(0,2,mention,false);
  check(field.getText().toString().equals("张三 ") && field.value.getSpanEnd(mentionEntity)==3);
  composer.replaceWithText(3,0,"😀",true);history.undo();check(field.value.getSpanEnd(mentionEntity)==3);
  composer.onCustomEmojiSelected(8765,null,"😀",false);AndroidUtilities.dispatch();
  check(field.value.getSpans(0,field.length(),AnimatedEmojiSpan.class)[0].id==8765);
  check(composer.handleRichHtmlPaste() && field.value.getSpans(0,field.length(),TextStyleSpan.class).length==1);
  history.undo();check(field.getText().toString().equals("张三 😀") && field.value.getSpans(0,field.length(),AnimatedEmojiSpan.class)[0].id==8765);
  history.undo();check(field.getText().toString().equals("张三 "));history.undo();check(field.getText().toString().equals("@张"));
  history.begin();history.composing=true;composer.onEmojiSelected("😀");composer.replaceWithText(0,2,"替换",false);
  check(!composer.handleRichHtmlPaste() && field.getText().toString().equals("@张"));history.finishComposition();
  composer.onCustomEmojiSelected(8765,null,"😀",false);composer.currentAccount=1;field.resetComposerHistory();field.setText("另一会话");
  AndroidUtilities.dispatch();history.undo();check(field.getText().toString().equals("另一会话") && !history.canUndo());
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

insert("LOCAL","messenger/WegramLocal",["public static long owner","public static String note","public static String title"])
insert("NATIVE","messenger/ChatObject",["private static boolean isForbidden","public static boolean isNotInChat","public static boolean isCommunity(TLRPC.Chat","public static boolean isChannel(TLRPC.Chat","public static boolean isMegagroup(TLRPC.Chat","public static boolean isChannelAndNotMegaGroup(TLRPC.Chat","public static boolean hasAdminRights(TLRPC.Chat"])
insert("SENDRIGHTS","ui/DialogsActivity",["public static boolean canForwardGroupContent"])
insert("MATCH","ui/ManagedChatsActivity",["static boolean matches("])
constants = re.findall(r"(?:public|private) static final (?:int|String) (?:DEFAULT_|PRESET_|AUTODOWNLOAD_)\w+ = [^;]+;", source("messenger/DownloadController"))
harness = harness.replace("@DOWNLOAD_CONSTANTS@", "\n".join(constants))
insert("DOWNLOAD","messenger/DownloadController",["private static final class LoadingMessage", "private void pruneMessageObservers", "private void clearMessageObservers", "public static class Preset", "private static void refreshProfile", "public void loadAutoDownloadConfig", "public void savePresetToServer", "private void restorePresets", "private void writePresets","private int networkSwitches","static void migrateAccount","public void prepareLogin","public void rememberNetworkSwitches","public int getCurrentDownloadMask"])
harness=harness.replace("DownloadController controller =", "Downloads controller =")
insert("TOPIC","messenger/MessagesStorage",["public static class TopicKey"])
insert("SELECTION","ui/DialogsActivity",["ArrayList<MessagesStorage.TopicKey> groupSelection","void addGroupTarget","void removeGroupTarget"])
menu_ids = set(re.findall(r"OPTION_\w+", method("ui/WegramMenu", "static int preferenceId(")))
declarations = re.findall(r"public final static int (OPTION_\w+) = (\d+);", source("ui/ChatActivity"))
harness = harness.replace("@MENU_IDS@", "\n".join(
    f"static final int {name} = {value};" for name, value in declarations if name in menu_ids))
insert("ARRANGE","ui/WegramMenu",["static int preferenceId(", "static void arrange"])
insert("BOUNDARY","ui/Components/ComposerHistory",["static int boundary"])
insert("STATE","ui/Components/ComposerHistory",["private static final class State"])
insert("HISTORY","ui/Components/ComposerHistory",[
    "void reset()", "private void capture()", "void boundary()", "void begin()", "void end()",
    "private void finishComposition()", "public void beforeTextChanged(", "public void afterTextChanged(",
    "boolean inComposition()", "boolean applying()", "boolean canUndo()", "private void notifyUndoAvailability()", "void undo()",
])
insert("EDITOR", "ui/Components/EditTextCaption", [
    "public void resetComposerHistory()", "public void closeComposerEditMenu()",
    "public void setText(CharSequence text, BufferType type)", "private void beginHistoryEdit()", "private void endHistoryEdit()",
    "boolean hasComposerComposition()", "boolean isProgrammaticComposerEdit()", "boolean replaceComposerText(",
])
insert("COMPOSER_UI", "ui/Components/ChatActivityEnterView", [
    "private EditTextBoldCursor getEmojiInputField()", "private void insertComposerEmoji(", "public void onEmojiSelected(",
    "public void onCustomEmojiSelected(", "public void replaceWithText(", "private boolean handleRichHtmlPaste()",
    "private void closeComposerMenuForPanel()",
])
harness=harness.replace("ComposerHistory h =", "History h =")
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
enter=source("ui/Components/ChatActivityEnterView")
assert "messageEditText.setText(messageEditText.getText());" not in enter
assert "resetComposerHistory()" in method("ui/Components/ChatActivityEnterView", "public void setDialogId(")
assert "resetComposerHistory()" in method("ui/Components/ChatActivityEnterView", "public void setEditingMessageObject(")
assert "messageEditText.setText(text);" in method("ui/Components/ChatActivityEnterView", "public void setFieldText(CharSequence text, boolean ignoreChange, boolean fromDraft)")
assert "!messageEditText.isProgrammaticComposerEdit() && sendByEnter" in enter
assert "chatActivityEnterView.replaceWithText(start, len, spannable, false)" in chat
print("PASS composer history wiring for panel close, context reset, draft load, mentions and send-by-Enter protection.")
