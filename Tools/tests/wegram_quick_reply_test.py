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
        public class SharedPreferences {
            private final java.util.Map<String,String> data = new java.util.HashMap<>();
            public String getString(String key, String fallback) { return data.getOrDefault(key, fallback); }
            public Editor edit() { return new Editor(); }
            public class Editor {
                String key, value;
                public Editor putString(String key, String value) { this.key=key; this.value=value; return this; }
                public void apply() { data.put(key,value); }
            }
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
            public SpannableStringBuilder(CharSequence text) { this.text=text.toString(); }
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
            public long getLong(String k){ return value.get(k).getAsLong(); }
            public String getString(String k){ return value.get(k).getAsString(); }
            public JSONArray getJSONArray(String k){ return new JSONArray(value.getAsJsonArray(k)); }
        }""",
    "org/telegram/messenger/UserConfig.java": """package org.telegram.messenger;
        public class UserConfig {
            public static final int MAX_ACCOUNT_COUNT=10;
            public static final long[] owners=new long[MAX_ACCOUNT_COUNT];
            private final int slot;
            UserConfig(int slot){ this.slot=slot; }
            public static UserConfig getInstance(int slot){ return new UserConfig(slot); }
            public long getClientUserId(){ return owners[slot]; }
        }""",
    "org/telegram/messenger/WegramLocal.java": """package org.telegram.messenger;
        import android.content.SharedPreferences;
        public class WegramLocal {
            static java.util.Map<Long,SharedPreferences> data=new java.util.HashMap<>();
            public static SharedPreferences settings(String section,long id){
                if (!section.equals("quick_replies")) throw new AssertionError(section);
                return data.computeIfAbsent(id,ignored->new SharedPreferences());
            }
        }""",
    "org/telegram/messenger/FileLog.java": "package org.telegram.messenger; public class FileLog { public static void e(Throwable e){} }",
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
            public String readString(){try{return in.readUTF();}catch(java.io.IOException x){throw new IllegalArgumentException(x);}}
            public byte[] toByteArray(){return out.toByteArray();}
            public void cleanup(){}
        }""",
    "org/telegram/tgnet/TLRPC.java": """package org.telegram.tgnet;
        public class TLRPC {
            public static class MessageEntity {public int offset,length;public String language;}
            public static class TL_messageEntityPre extends MessageEntity {}
            public static class TL_textWithEntities {
                public String text="";
                public java.util.ArrayList<MessageEntity> entities=new java.util.ArrayList<>();
                public void serializeToStream(SerializedData d){
                    d.writeInt32(71);d.writeString(text);d.writeInt32(entities.size());
                    for(MessageEntity e:entities){d.writeInt32(e.offset);d.writeInt32(e.length);d.writeString(e.language);}
                }
                public static TL_textWithEntities TLdeserialize(SerializedData d,int id,boolean exception){
                    if(id!=71) return null;
                    TL_textWithEntities t=new TL_textWithEntities();t.text=d.readString();int n=d.readInt32(true);
                    while(n-->0){MessageEntity e=new TL_messageEntityPre();e.offset=d.readInt32(true);e.length=d.readInt32(true);e.language=d.readString();t.entities.add(e);}
                    return t;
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
import android.text.*;
import org.telegram.utils.code.highlight.CodeHighlighting;
public class QuickReplyTest {
    static int passes;
    static void check(boolean ok,String what){if(!ok) throw new AssertionError(what);passes++;}
    static QuickReplyStore.Match find(long owner,CharSequence s,int cursor){return QuickReplyStore.find(0,owner,s,cursor);}
    public static void main(String[] arg)throws Exception{
        long first=4_294_967_297L, second=8_589_934_591L;
        UserConfig.owners[0]=first;
        UserConfig.owners[1]=second;
        SpannableStringBuilder rich=new SpannableStringBuilder("你好\\n**price** 😀");
        rich.setSpan(new CodeHighlighting.Span(false,0,null,"java","**price**"),3,12,Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
        check(QuickReplyStore.save(0,first,0,"客服方案"," //客服 ", "价格，Price\\n 合作 ",rich),"create first");
        check(QuickReplyStore.save(0,first,0,"报价","价格","价格", "USD 20"),"create second");
        check(QuickReplyStore.save(1,second,0,"private","secret","价格","separate"),"create other account");
        check(!QuickReplyStore.save(0,first,0,"Invalid","two words","","reply"),"command matches a single token");
        List<QuickReplyStore.Reply> saved=QuickReplyStore.list(0,first);
        long support=saved.get(0).id, quote=saved.get(1).id;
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
        check(!QuickReplyStore.save(0,second,0,"wrong","scope","","wrong"),"other owner cannot write this slot");
        check(QuickReplyStore.reorder(0,first,Arrays.asList(quote,support)),"commit reorder");
        check(!QuickReplyStore.reorder(0,first,Arrays.asList(quote,quote)),"reject stale order");
        java.lang.reflect.Field cache=QuickReplyStore.class.getDeclaredField("cache");
        cache.setAccessible(true);
        ((Map<?,?>)cache.get(null)).clear();
        List<QuickReplyStore.Reply> loaded=QuickReplyStore.list(0,first);
        check(loaded.size()==2 && loaded.get(0).id==quote&&loaded.get(1).id==support,"JSON reload keeps 64 bit ids and order");
        SpannableStringBuilder restored=(SpannableStringBuilder)loaded.get(1).formattedText(null);
        check(restored.toString().equals(rich.toString()),"literal, Unicode and newlines retained");
        CodeHighlighting.Span[] spans=restored.getSpans(0,restored.length(),CodeHighlighting.Span.class);
        check(spans.length==1 && restored.start(spans[0])==3 && restored.end(spans[0])==12 && spans[0].language.equals("java"),"PRE keeps range without inserting markdown");
        UserConfig.owners[0]=second;
        check(QuickReplyStore.list(0,first).isEmpty()&&!QuickReplyStore.delete(0,first,quote),"slot reuse invalidates old owner");
        check(QuickReplyStore.list(0,second).get(0).text.equals("separate"),"new slot holder sees only own templates");
        UserConfig.owners[0]=first;
        check(QuickReplyStore.save(0,first,quote,"更新","价格","","edit"),"edit stable id");
        check(QuickReplyStore.list(0,first).get(0).id==quote&&QuickReplyStore.list(0,first).get(0).text.equals("edit"),"editing keeps order");
        check(QuickReplyStore.delete(0,first,support)&&QuickReplyStore.list(0,first).size()==1,"delete only requested row");
        check(!QuickReplyStore.save(0,first,0,"空","x","","　 "), "reject blank reply");
        System.out.println("PASS "+passes+" local quick reply storage, owner isolation, formatting and trigger assertions.");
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
