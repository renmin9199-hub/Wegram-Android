"""Exercise the production quick-reply store and matcher with Android/TL test doubles."""
import argparse
import os
from pathlib import Path
import subprocess
import tempfile
import shutil

ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "TMessagesProj/src/main/java/org/telegram/messenger/QuickReplyStore.java"

STUBS = {
    "android/content/SharedPreferences.java": """package android.content;
        import java.util.*;
        import java.util.concurrent.*;
        public class SharedPreferences {
            public static class WritePlan {
                public final CountDownLatch entered=new CountDownLatch(1), release;
                final boolean fail, throwsBeforeMemory;
                WritePlan(boolean fail, boolean throwsBeforeMemory, boolean paused) {
                    this.fail=fail;this.throwsBeforeMemory=throwsBeforeMemory;release=new CountDownLatch(paused?1:0);
                }
            }
            private final Queue<WritePlan> plans=new ConcurrentLinkedQueue<>();
            private final Map<String,String> data=new HashMap<>(), disk=new HashMap<>();
            public WritePlan plan(boolean fail, boolean throwsBeforeMemory, boolean paused) {
                WritePlan result=new WritePlan(fail,throwsBeforeMemory,paused);plans.add(result);return result;
            }
            public synchronized String getString(String key, String fallback) { return data.getOrDefault(key, fallback); }
            public synchronized String onDisk(String key) { return disk.get(key); }
            public Editor edit() { return new Editor(); }
            public class Editor {
                private final Map<String,String> pending=new HashMap<>();
                private boolean clear;
                public Editor putString(String key, String value) { pending.put(key,value);return this; }
                public Editor clear() { clear=true;return this; }
                public void apply() { commit(); }
                public boolean commit() {
                    WritePlan plan=plans.poll();
                    if(plan!=null && plan.throwsBeforeMemory) throw new IllegalStateException("fake write failure");
                    synchronized(SharedPreferences.this){
                        if(clear) data.clear();
                        pending.forEach((k,v)->{if(v==null)data.remove(k);else data.put(k,v);});
                    }
                    if(plan!=null) {
                        plan.entered.countDown();
                        try{if(!plan.release.await(5,TimeUnit.SECONDS))throw new AssertionError("test did not release write");}
                        catch(InterruptedException e){throw new AssertionError(e);}
                        if(plan.fail)return false;
                    }
                    synchronized(SharedPreferences.this){disk.clear();disk.putAll(data);}
                    return true;
                }
            }
        }""",
    "org/telegram/messenger/AndroidUtilities.java": """package org.telegram.messenger;
        public class AndroidUtilities {
            public static final java.util.concurrent.BlockingQueue<Runnable> callbacks=new java.util.concurrent.LinkedBlockingQueue<>();
            public static void runOnUIThread(Runnable command){callbacks.add(command);}
        }""",
    "android/graphics/Paint.java": "package android.graphics; public class Paint { public static class FontMetricsInt {} }",
    "android/util/Base64.java": """package android.util;
        public class Base64 {
            public static final int NO_WRAP=2;
            public static byte[] decode(String s, int f) { return java.util.Base64.getDecoder().decode(s); }
            public static String encodeToString(byte[] b, int f) { return java.util.Base64.getEncoder().encodeToString(b); }
        }""",
    "android/util/LruCache.java": """package android.util;
        public class LruCache<K,V> extends java.util.LinkedHashMap<K,V> { public LruCache(int size) {} }""",
    "android/text/Spanned.java": """package android.text;
        public interface Spanned extends CharSequence {
            int SPAN_COMPOSING=0x100, SPAN_EXCLUSIVE_EXCLUSIVE=33;
            <T> T[] getSpans(int a,int b,Class<T> type);
            int getSpanFlags(Object span);
        }""",
    "android/text/SpannableStringBuilder.java": """package android.text;
        import java.util.*;
        public class SpannableStringBuilder implements Spanned {
            private final String text;
            private final Map<Object,int[]> spans = new IdentityHashMap<>();
            public SpannableStringBuilder(CharSequence text) {
                this.text=text.toString();
                if (text instanceof SpannableStringBuilder){
                    ((SpannableStringBuilder)text).spans.forEach((span,range)->spans.put(span,range.clone()));
                }
            }
            public int length(){ return text.length(); }
            public char charAt(int i){ return text.charAt(i); }
            public CharSequence subSequence(int a,int b){ return text.substring(a,b); }
            public String toString(){ return text; }
            public void setSpan(Object s,int a,int b,int flags){ spans.put(s,new int[]{a,b,flags}); }
            public int getSpanFlags(Object s){ return spans.get(s)[2]; }
            public int start(Object s){ return spans.get(s)[0]; }
            public int end(Object s){ return spans.get(s)[1]; }
            @SuppressWarnings("unchecked")
            public <T> T[] getSpans(int a,int b,Class<T> type){
                return spans.keySet().stream().filter(type::isInstance).map(type::cast)
                    .toArray(n -> (T[]) java.lang.reflect.Array.newInstance(type,n));
            }
        }""",
    "android/text/TextUtils.java": """package android.text; public class TextUtils {
        public static int indexOf(CharSequence s,char ch,int a,int b) {
            for(int i=a;i<b;i++) if(s.charAt(i)==ch) return i;
            return -1;
        }
    }""",
    "org/json/JSONException.java": "package org.json; public class JSONException extends Exception { public JSONException(Throwable e){super(e);} }",
    "org/json/JSONTokener.java": """package org.json;
        public class JSONTokener {
            private final String raw;
            public JSONTokener(String value){raw=value;}
            public Object nextValue() throws JSONException { return new JSONArray(raw); }
            public char nextClean(){return 0;}
        }""",
    "org/json/JSONArray.java": """package org.json;
        import com.google.gson.*;
        public class JSONArray {
            final JsonArray value;
            public JSONArray() { value=new JsonArray(); }
            public JSONArray(java.util.Collection<?> entries){ this(); for(Object e:entries)value.add(e.toString()); }
            public JSONArray(String input)throws JSONException {
                try { value=JsonParser.parseString(input).getAsJsonArray(); }
                catch(RuntimeException e){ throw new JSONException(e); }
            }
            JSONArray(JsonArray a){ value=a; }
            public int length(){ return value.size(); }
            public JSONArray put(JSONObject o){ value.add(o.value); return this; }
            public JSONObject optJSONObject(int i){ JsonElement e=value.get(i); return e.isJsonObject()?new JSONObject(e.getAsJsonObject()):null; }
            public Object get(int i){return JSONObject.unwrap(value.get(i));}
            public String getString(int i)throws JSONException {
                try { return value.get(i).getAsString(); }
                catch(RuntimeException e){ throw new JSONException(e); }
            }
            public String toString(){ return value.toString(); }
        }""",
    "org/json/JSONObject.java": """package org.json;
        import com.google.gson.*;
        public class JSONObject {
            final JsonObject value;
            public JSONObject(){ value=new JsonObject(); }
            JSONObject(JsonObject o){ value=o; }
            public JSONObject put(String k,String v)throws JSONException{ value.addProperty(k,v); return this; }
            public JSONObject put(String k,long v)throws JSONException{ value.addProperty(k,v); return this; }
            public JSONObject put(String k,JSONArray v)throws JSONException{ value.add(k,v.value); return this; }
            public int length(){ return value.size(); }
            public Object opt(String k){return unwrap(value.get(k));}
            static Object unwrap(JsonElement entry){
                if(entry==null||entry.isJsonNull())return null;
                if(!entry.isJsonPrimitive())return entry;
                JsonPrimitive primitive=entry.getAsJsonPrimitive();
                if(primitive.isString())return primitive.getAsString();
                if(primitive.isBoolean())return primitive.getAsBoolean();
                try{return Long.valueOf(primitive.getAsString());}catch(NumberFormatException ignored){return primitive.getAsDouble();}
            }
            public long getLong(String k)throws JSONException{ return value.get(k).getAsLong(); }
            public String getString(String k)throws JSONException{ return value.get(k).getAsString(); }
            public JSONArray getJSONArray(String k)throws JSONException{ return new JSONArray(value.getAsJsonArray(k)); }
        }""",
    "org/telegram/messenger/UserConfig.java": """package org.telegram.messenger;
        public class UserConfig {
            public static final int MAX_ACCOUNT_COUNT=10;
            public static final long[] owners=new long[MAX_ACCOUNT_COUNT];
            public static final long[] generations=new long[MAX_ACCOUNT_COUNT];
            private final int slot;
            UserConfig(int slot){ this.slot=slot; }
            public static UserConfig getInstance(int slot){ return new UserConfig(slot); }
            public long getClientUserId(){ return owners[slot]; }
            public long getLocalDataSession(long owner){return owners[slot]==owner?generations[slot]+1:0;}
        }""",
    "org/telegram/messenger/WegramLocal.java": """package org.telegram.messenger;
        import android.content.SharedPreferences;
        public class WegramLocal {
            static java.util.Map<Long,SharedPreferences> data=new java.util.concurrent.ConcurrentHashMap<>();
            static boolean deleteOwnerSettings(String section,long id){return settings(section,id).edit().clear().commit();}
            public static SharedPreferences settings(String section,long id){
                if (!section.equals("quick_replies")) throw new AssertionError(section);
                return data.computeIfAbsent(id,ignored->new SharedPreferences());
            }
        }""",
    "org/telegram/messenger/Utilities.java": "package org.telegram.messenger; public class Utilities { public interface Callback<T> { void run(T result); } }",
    "org/telegram/messenger/FileLog.java": "package org.telegram.messenger; public class FileLog { public static void e(String e){} }",
    "org/telegram/messenger/MediaDataController.java": """package org.telegram.messenger;
        import android.text.SpannableStringBuilder;
        import org.telegram.tgnet.TLRPC;
        import org.telegram.utils.code.highlight.CodeHighlighting;
        public class MediaDataController {
            public static MediaDataController getInstance(int a){ return new MediaDataController(); }
            public java.util.ArrayList<TLRPC.MessageEntity> getEntities(CharSequence[] t,boolean allowStrike,boolean markdown){
                if (markdown) throw new AssertionError("template source text must not be parsed as markdown");
                java.util.ArrayList<TLRPC.MessageEntity> data=new java.util.ArrayList<>();
                if(t[0] instanceof SpannableStringBuilder){
                    SpannableStringBuilder b=(SpannableStringBuilder)t[0];
                    for(CodeHighlighting.Span s:b.getSpans(0,b.length(),CodeHighlighting.Span.class)){
                        TLRPC.TL_messageEntityPre e=new TLRPC.TL_messageEntityPre();
                        e.offset=b.start(s);e.length=b.end(s)-e.offset;e.language=s.language;data.add(e);
                    }
                }
                return data;
            }
        }""",
    "org/telegram/utils/code/highlight/CodeHighlighting.java": """package org.telegram.utils.code.highlight;
        public class CodeHighlighting { public static class Span {
            public final String language;
            public Span(boolean s,int i,Object o,String language,String code){this.language=language;}
        }}""",
    "org/telegram/tgnet/SerializedData.java": """package org.telegram.tgnet;
        public class SerializedData {
            final java.io.ByteArrayOutputStream out;
            final java.io.DataInputStream in;
            public SerializedData(){out=new java.io.ByteArrayOutputStream();in=null;}
            public SerializedData(byte[] b){out=null;in=new java.io.DataInputStream(new java.io.ByteArrayInputStream(b));}
            public void writeInt32(int v){ try{new java.io.DataOutputStream(out).writeInt(v);}catch(java.io.IOException e){throw new IllegalStateException(e);} }
            public void writeString(String s){try{new java.io.DataOutputStream(out).writeUTF(s);}catch(java.io.IOException e){throw new IllegalStateException(e);}}
            public int readInt32(boolean e){try{return in.readInt();}catch(java.io.IOException x){throw new IllegalArgumentException(x);}}
            public String readString(boolean e){try{return in.readUTF();}catch(java.io.IOException x){throw new IllegalArgumentException(x);}}
            public int remaining(){try{return in.available();}catch(java.io.IOException x){throw new IllegalArgumentException(x);}}
            public byte[] toByteArray(){return out.toByteArray();}
            public void cleanup(){}
        }""",
    "org/telegram/tgnet/Vector.java": """package org.telegram.tgnet;
        import java.util.*;
        public class Vector {
            public interface Decode<T>{T read(SerializedData data,int constructor,boolean fail);}
            public static <T> ArrayList<T> deserialize(SerializedData input,Decode<T> decoder,boolean fail){
                if(input.readInt32(fail)!=0x1cb5c415)throw new IllegalArgumentException("vector constructor");
                int size=input.readInt32(fail);
                if(size<0||size>input.remaining()/4)throw new IllegalArgumentException("vector size");
                ArrayList<T> result=new ArrayList<>();
                while(size-->0)result.add(decoder.read(input,input.readInt32(fail),fail));
                return result;
            }
        }""",
    "org/telegram/tgnet/TLRPC.java": """package org.telegram.tgnet;
        public class TLRPC {
            public static class MessageEntity {
                public int offset,length;
                public String language, url;
                public static MessageEntity TLdeserialize(SerializedData data,int constructor,boolean fail){
                    if(constructor!=72)throw new IllegalArgumentException("entity constructor");
                    MessageEntity entity=new TL_messageEntityPre();entity.offset=data.readInt32(fail);
                    entity.length=data.readInt32(fail);entity.language=data.readString(fail);return entity;
                }
            }
            public static class TL_messageEntityPre extends MessageEntity {}
            public static class TL_inputMessageEntityMentionName extends MessageEntity {}
            public static class TL_messageEntityTextUrl extends MessageEntity {}
            public static class TL_textWithEntities {
                public static final int constructor=0x751f3146;
                public String text="";
                public java.util.ArrayList<MessageEntity> entities=new java.util.ArrayList<>();
                public void serializeToStream(SerializedData d){
                    d.writeInt32(constructor);d.writeString(text);d.writeInt32(0x1cb5c415);d.writeInt32(entities.size());
                    for(MessageEntity e:entities){d.writeInt32(72);d.writeInt32(e.offset);d.writeInt32(e.length);d.writeString(e.language);}
                }
            }
        }""",
    "org/telegram/ui/Components/ChatActivityEnterView.java": """package org.telegram.ui.Components;
        public class ChatActivityEnterView {
          public static CharSequence applyMessageEntities(java.util.ArrayList<org.telegram.tgnet.TLRPC.MessageEntity> entities,CharSequence s,android.graphics.Paint.FontMetricsInt m) {
             if (!entities.isEmpty()) throw new AssertionError("PRE must use an editable native span");
             return new android.text.SpannableStringBuilder(s);
          }
        }""",
}

HARNESS = """
package org.telegram.messenger;
import java.util.*;
import java.util.concurrent.*;
import java.util.function.Consumer;
import android.content.SharedPreferences;
import android.text.*;
import org.telegram.messenger.QuickReplyStore.ReadState;
import org.telegram.messenger.QuickReplyStore.WriteResult;
import org.telegram.utils.code.highlight.CodeHighlighting;
public class QuickReplyTest {
    static int passes;
    static void check(boolean ok,String what){if(!ok) throw new AssertionError(what);passes++;}
    static QuickReplyStore.Match find(long owner,CharSequence s,int cursor){return QuickReplyStore.find(0,owner,s,cursor);}
    static BlockingQueue<WriteResult> enqueue(Consumer<QuickReplyStore.WriteCallback> action){
        BlockingQueue<WriteResult> results=new LinkedBlockingQueue<>();
        action.accept(results::add);
        return results;
    }
    static WriteResult receive(BlockingQueue<WriteResult> results) throws Exception {
        while(results.isEmpty()){
            Runnable callback=AndroidUtilities.callbacks.poll(5,TimeUnit.SECONDS);
            if(callback==null)throw new AssertionError("missing write callback");
            callback.run();
        }
        return results.remove();
    }
    static WriteResult result(Consumer<QuickReplyStore.WriteCallback> action)throws Exception{return receive(enqueue(action));}
    static boolean save(int account,long owner,long id,String name,String command,String keywords,CharSequence content)throws Exception {
        return result(cb->QuickReplyStore.save(account,owner,id,name,command,keywords,content,cb))==WriteResult.SAVED;
    }
    static boolean delete(int account,long owner,long id)throws Exception{
        return result(cb->QuickReplyStore.delete(account,owner,id,cb))==WriteResult.SAVED;
    }
    static boolean reorder(int account,long owner,List<Long> ids)throws Exception{
        return result(cb->QuickReplyStore.reorder(account,owner,ids,cb))==WriteResult.SAVED;
    }
    static void clearCache() throws Exception {
        java.lang.reflect.Field cache=QuickReplyStore.class.getDeclaredField("cache");
        cache.setAccessible(true);
        ((Map<?,?>)cache.get(null)).clear();
    }
    public static void main(String[] arg)throws Exception{
        try {
            originalTests();
            faultTests();
            capacityTests();
            syncTests();
        } finally {
            java.lang.reflect.Field writer=QuickReplyStore.class.getDeclaredField("writer");
            writer.setAccessible(true);
            ((ExecutorService)writer.get(null)).shutdownNow();
        }
        System.out.println("PASS "+passes+" local quick reply storage, owner isolation, fault, formatting and trigger assertions (host with Android/TL doubles).");
    }
    static void syncTests() throws Exception {
        long owner=905;
        UserConfig.owners[5]=owner;
        long session=QuickReplyStore.session(5,owner);
        check(save(5,owner,0,"first","first","one","old"),"seed sync");
        check(save(5,owner,0,"second","second","two","also"),"second sync");
        var rows=QuickReplyStore.exportForSync(5,owner,session);
        check(rows.length()==2 && QuickReplyStore.exportForSync(5,owner+1,session)==null,"sync owner");
        for (var row:QuickReplyStore.list(5,owner)) check(delete(5,owner,row.id),"delete original");
        check(save(5,owner,0,"local","FIRST","","local copy"),"conflict");
        check(QuickReplyStore.canMergeForSync(5,owner,session,rows),"merge fits");
        for(int i=0;i<2;i++) check(result(cb->QuickReplyStore.mergeForSync(5,owner,session,rows,cb))
                ==WriteResult.SAVED,"merge snapshot");
        var merged=QuickReplyStore.list(5,owner);
        check(merged.size()==2 && merged.get(0).text.equals("local copy") && merged.get(1).text.equals("also"),"local wins");
        UserConfig.generations[5]++;
        check(result(cb->QuickReplyStore.mergeForSync(5,owner,session,rows,cb))==WriteResult.STALE,"stale merge");
        check(!QuickReplyStore.canMergeForSync(5,owner,session+1,new org.json.JSONArray("[{}]")),"reject invalid library");
    }
    static void originalTests() throws Exception {
        long first=4_294_967_297L, second=8_589_934_591L;
        UserConfig.owners[0]=first;
        UserConfig.owners[1]=second;
        SpannableStringBuilder rich=new SpannableStringBuilder("你好\\n**price** 😀");
        rich.setSpan(new CodeHighlighting.Span(false,0,null,"java","**price**"),3,12,Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
        check(save(0,first,0,"客服方案"," //客服 ", "价格，Price\\n 合作 ",rich),"create first");
        check(save(0,first,0,"报价","/价格","价格", "USD 20"),"create second");
        check(save(1,second,0,"private","////secret","价格","separate"),"create other account");
        clearCache();
        int[] ready = {0};
        QuickReplyStore.prepareForTyping(0, first, () -> ready[0]++);
        Runnable delayed = AndroidUtilities.callbacks.poll(5, TimeUnit.SECONDS);
        check(delayed != null && ready[0] == 0, "cold composer waits for its queued snapshot");
        UserConfig.generations[0]++;
        delayed.run();
        check(ready[0] == 0, "previous login cannot refresh a new composer");
        QuickReplyStore.prepareForTyping(0, first, () -> ready[0]++);
        check(ready[0] == 1, "confirmed owner cache is immediately ready");
        check(!save(0,first,0,"Invalid","two words","","reply"),"command matches a single token");
        List<QuickReplyStore.Reply> saved=QuickReplyStore.list(0,first);
        long support=saved.get(0).id, quote=saved.get(1).id;
        check("价格".equals(saved.get(1).command) && "secret".equals(QuickReplyStore.list(1,second).get(0).command),"normalize all leading slashes at save");
        QuickReplyStore.Match afterMention = find(first,"@某人 价格",6);
        check(afterMention!=null && afterMention.start==4 && afterMention.end==6 && afterMention.replies.size()==2,"current keyword after mention");
        QuickReplyStore.Match within = find(first,"回复 Price 结尾",8);
        check(within!=null && within.start==3 && within.end==8 && within.replies.get(0).id==support,"current keyword inside sentence");
        check(saved.get(0).command.equals("客服")&&saved.get(0).keywords.equals(Arrays.asList("价格","Price","合作")),"normalize command and multiple keywords");
        check(find(first,"//",2).replies.size()==2,"empty // lists all owner templates");
        check(find(first,"//客服",4).replies.get(0).id==support,"command matches");
        check(find(first,"//方案",4).replies.get(0).id==support,"label matches");
        check(find(first,"//合作",4).replies.get(0).id==support,"keyword matches // filter");
        QuickReplyStore.Match embedded=find(first,"保留 //客服 表情 😀",6);
        check(embedded.start==3 && embedded.end==7,"replace entire command at caret only");
        check(find(first,"https://",8)==null&&find(first,"网址 https://客服.com",17)==null,"URLs do not trigger");
        check(find(first,"///",3)==null&&find(first,"/客服",3)==null,"native single slash preserved");
        QuickReplyStore.Match exact=find(first,"　 价格  ",4);
        check(exact.start==2&&exact.end==4&&exact.replies.size()==2,"whole keyword multiple matches and preserve whitespace");
        check(find(first," PRICE ",4).replies.get(0).id==support,"case independent");
        check(find(first,"这个价格我再考虑一下",6)==null,"no substring keyword");
        check(find(first,"客服方案",4)==null,"plain name is not a keyword");
        Object composing=new Object();
        SpannableStringBuilder pending=new SpannableStringBuilder("//客服");
        pending.setSpan(composing,2,4,Spanned.SPAN_COMPOSING);
        check(find(first,pending,4)==null,"defer while composing");
        check(find(second,"价格",2)==null,"other owner cannot read this slot");
        check(!save(0,second,0,"wrong","scope","","wrong"),"other owner cannot write this slot");
        check(reorder(0,first,Arrays.asList(quote,support)),"commit reorder");
        check(!reorder(0,first,Arrays.asList(quote,quote)),"reject stale order");
        clearCache();
        List<QuickReplyStore.Reply> loaded=QuickReplyStore.list(0,first);
        check(loaded.size()==2 && loaded.get(0).id==quote&&loaded.get(1).id==support,"JSON reload keeps 64 bit ids and order");
        SpannableStringBuilder restored=(SpannableStringBuilder)loaded.get(1).formattedText(null);
        check(restored.toString().equals(rich.toString()),"literal, Unicode and newlines retained");
        CodeHighlighting.Span[] spans=restored.getSpans(0,restored.length(),CodeHighlighting.Span.class);
        check(spans.length==1 && restored.start(spans[0])==3 && restored.end(spans[0])==12 && spans[0].language.equals("java"),"PRE keeps range without inserting markdown");
        UserConfig.owners[0]=second;
        check(QuickReplyStore.list(0,first).isEmpty()&&!delete(0,first,quote),"slot reuse invalidates old owner");
        check(QuickReplyStore.list(0,second).get(0).text.equals("separate"),"new slot holder sees only own templates");
        UserConfig.owners[0]=first;
        check(save(0,first,quote,"更新","价格","","edit"),"edit stable id");
        check(QuickReplyStore.list(0,first).get(0).id==quote&&QuickReplyStore.list(0,first).get(0).text.equals("edit"),"editing keeps order");
        check(delete(0,first,support)&&QuickReplyStore.list(0,first).size()==1,"delete only requested row");
        check(!save(0,first,0,"空","x","","　 "), "reject blank reply");
    }
    static void capacityTests() throws Exception {
        long owner=9_123_456_789L;
        UserConfig.owners[2]=owner;
        var prefs=WegramLocal.settings("quick_replies",owner);
        check(save(2,owner,0,"sample","sample","","body"),"seed capacity test");
        String baseline=prefs.onDisk("replies");
        check(result(cb->QuickReplyStore.save(2,owner,0,"宽".repeat(700_000),"big","","body",cb))
            ==WriteResult.CAPACITY_LIMIT,"limit measures UTF-8 bytes");
        check(baseline.equals(prefs.onDisk("replies")),"oversize write keeps confirmed snapshot");
        String row=baseline.substring(1,baseline.length()-1);
        long seedId=QuickReplyStore.list(2,owner).get(0).id;
        String idField=Character.toString(34)+"id"+Character.toString(34)+":";
        ArrayList<String> rows=new ArrayList<>();
        for(int i=1;i<=1_001;i++) rows.add(row.replace(idField+seedId,idField+i));
        prefs.edit().putString("replies","["+String.join(",",rows)+"]").commit();
        clearCache();
        check(QuickReplyStore.list(2,owner).size()==1_001,"retain pre-existing over-limit library");
        check(result(cb->QuickReplyStore.save(2,owner,0,"extra","extra","","body",cb))
            ==WriteResult.CAPACITY_LIMIT,"refuse growth beyond legacy count");
        check(delete(2,owner,1)&&QuickReplyStore.list(2,owner).size()==1_000,"allow deletion from over-limit library");
    }
    static void faultTests() throws Exception {
        long owner=4_294_967_297L, other=8_589_934_591L;
        SharedPreferences prefs=WegramLocal.settings("quick_replies",owner);
        String baseline=prefs.onDisk("replies");
        String row=baseline.substring(1,baseline.length()-1);
        long id=QuickReplyStore.list(0,owner).get(0).id;

        String truncated=baseline.substring(0,baseline.length()-1);
        prefs.edit().putString("replies",truncated).commit();
        clearCache();
        check(QuickReplyStore.library(0,owner).state==ReadState.UNREADABLE,"truncated JSON is not a normal empty library");
        check(QuickReplyStore.list(0,owner).get(0).id==id,"latest confirmed readable copy after cache reset");
        check(result(cb->QuickReplyStore.save(0,owner,0,"new","add","","message",cb))==WriteResult.READ_ONLY,"cannot overwrite malformed JSON");
        check(truncated.equals(prefs.onDisk("replies"))&&baseline.equals(prefs.onDisk("replies_last_good")),"original raw and verified snapshot preserved");

        String partial="["+row+",{\\"id\\":43,\\"name\\":\\"bad\\",\\"command\\":\\"bad\\",\\"keywords\\":[],\\"content\\":\\"#broken\\"}]";
        prefs.edit().putString("replies",partial).commit();
        check(QuickReplyStore.library(0,owner).state==ReadState.PARTIAL&&QuickReplyStore.list(0,owner).size()==1,"partial corrupt row stays readable");
        check(result(cb->QuickReplyStore.save(0,owner,id,"edit","edit","","change",cb))==WriteResult.READ_ONLY,"cannot edit partial library");
        check(result(cb->QuickReplyStore.delete(0,owner,id,cb))==WriteResult.READ_ONLY,"cannot delete from partial library");
        check(result(cb->QuickReplyStore.reorder(0,owner,List.of(id),cb))==WriteResult.READ_ONLY,"cannot reorder partial library");
        check(partial.equals(prefs.onDisk("replies")),"bad row exact raw preserved");

        String unknown="["+row.substring(0,row.length()-1)+",\\"reserved\\":{} }]";
        prefs.edit().putString("replies",unknown).commit();
        check(QuickReplyStore.library(0,owner).state==ReadState.PARTIAL&&QuickReplyStore.list(0,owner).size()==1,"unknown fields are readable and protected");
        check(!delete(0,owner,id)&&unknown.equals(prefs.onDisk("replies")),"future fields preserved");

        org.telegram.tgnet.TLRPC.TL_textWithEntities template=new org.telegram.tgnet.TLRPC.TL_textWithEntities();
        template.text="a";
        org.telegram.tgnet.TLRPC.TL_messageEntityPre entity=new org.telegram.tgnet.TLRPC.TL_messageEntityPre();
        entity.offset=0;entity.length=2;entity.language="java";template.entities.add(entity);
        org.telegram.tgnet.SerializedData payload=new org.telegram.tgnet.SerializedData();
        template.serializeToStream(payload);
        String degraded="[{\\"id\\":43,\\"name\\":\\"bad\\",\\"command\\":\\"bad\\",\\"keywords\\":[],\\"content\\":\\""
            +java.util.Base64.getEncoder().encodeToString(payload.toByteArray())+"\\"}]";
        prefs.edit().putString("replies",degraded).commit();
        check(QuickReplyStore.library(0,owner).state==ReadState.PARTIAL&&QuickReplyStore.list(0,owner).isEmpty(),"invalid TL entity marks stored template degraded");
        check(!save(0,owner,0,"new","add","","text")&&degraded.equals(prefs.onDisk("replies")),"invalid entities and old payload never replaced with plaintext");

        prefs.edit().putString("replies",baseline).commit();
        SharedPreferences.WritePlan failing=prefs.plan(true,false,true);
        prefs.plan(false,true,false);
        BlockingQueue<WriteResult> failed=enqueue(cb->QuickReplyStore.save(0,owner,id,"changed","edit","","failed write",cb));
        if(!failing.entered.await(5,TimeUnit.SECONDS))throw new AssertionError("no worker write arrived");
        try {
            check(!baseline.equals(prefs.getString("replies",null))&&baseline.equals(prefs.onDisk("replies")),"test models tentative memory with old disk");
            check(failed.isEmpty()&&AndroidUtilities.callbacks.isEmpty(),"no success callback before disk acknowledgement");
            check(QuickReplyStore.list(0,owner).get(0).text.equals("edit"),"concurrent reads stay on confirmed version without waiting");
        } finally {
            failing.release.countDown();
        }
        check(receive(failed)==WriteResult.STORAGE_ERROR,"commit(false) reports persistent failure");
        check(!baseline.equals(prefs.getString("replies",null))&&QuickReplyStore.list(0,owner).get(0).text.equals("edit"),"compensating failure never exposes unconfirmed memory");
        check(save(0,owner,id,"changed","edit","","retry"),"retry from previously confirmed snapshot");
        check(QuickReplyStore.list(0,owner).size()==1&&QuickReplyStore.list(0,owner).get(0).text.equals("retry")
            &&!baseline.equals(prefs.onDisk("replies")),"retry commits exactly one confirmed edit");

        BlockingQueue<WriteResult> first=enqueue(cb->QuickReplyStore.save(0,owner,0,"one","one","","one",cb));
        BlockingQueue<WriteResult> second=enqueue(cb->QuickReplyStore.save(0,owner,0,"two","two","","two",cb));
        check(receive(first)==WriteResult.SAVED&&receive(second)==WriteResult.SAVED,"two queued saves get confirmed");
        List<QuickReplyStore.Reply> rows=QuickReplyStore.list(0,owner);
        check(rows.size()==3&&rows.get(1).name.equals("one")&&rows.get(2).name.equals("two"),"serial updates use latest confirmed base and keep order");

        BlockingQueue<WriteResult> stale=enqueue(cb->QuickReplyStore.save(0,owner,0,"prior","prior","","same owner",cb));
        Runnable priorCallback=AndroidUtilities.callbacks.poll(5,TimeUnit.SECONDS);
        if(priorCallback==null)throw new AssertionError("expected queued callback");
        UserConfig.generations[0]++;
        priorCallback.run();
        check(receive(stale)==WriteResult.STALE,"same owner in new slot session cannot receive old completion");

        BlockingQueue<Boolean> cleared=new LinkedBlockingQueue<>();
        QuickReplyStore.clearDeletedOwner(owner,cleared::add);
        check(save(1,other,0,"other","other","","kept"),"wait for ordered confirmed-account delete");
        check(Boolean.TRUE.equals(cleared.poll(3,TimeUnit.SECONDS)),"deletion reports confirmed persistence");
        check(prefs.onDisk("replies")==null&&prefs.onDisk("replies_last_good")==null,"confirmed account deletion clears only its data and backup");
        check(QuickReplyStore.list(1,other).size()==2,"unrelated owner's library intact");
    }
}
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jdk", type=Path, required=True)
    parser.add_argument("--gson", type=Path, required=True, help="Gson jar available in the Gradle distribution")
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="wg-quick-reply-", dir=Path.cwd()) as directory:
        temp = Path(directory).resolve()
        gson = temp / "gson.jar"
        shutil.copyfile(args.gson, gson)
        for path, source in {**STUBS, "org/telegram/messenger/QuickReplyStore.java": SOURCE.read_text(encoding="utf-8"),
                             "org/telegram/messenger/QuickReplyTest.java": HARNESS}.items():
            file = temp / path
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(source, encoding="utf-8")
        compiled = subprocess.run([args.jdk / "bin/javac", "-encoding", "UTF-8", "-cp", gson,
                                   "-d", temp, *temp.rglob("*.java")], capture_output=True)
        if compiled.returncode:
            raise SystemExit(compiled.stderr.decode(errors="replace"))
        subprocess.run([args.jdk / "bin/java", "-cp", os.pathsep.join(map(str, (temp, gson))),
                        "org.telegram.messenger.QuickReplyTest"], check=True)


if __name__ == "__main__":
    main()
