#!/usr/bin/env python3
"""Lightweight host regression for native forwarding (no Android/Telegram network).

Compiles the actual ForwardingOptions class, MessageObject forwarding eligibility,
extracted UI send arguments and native TL binary methods. Android text and entity
extraction, peers, paid confirmation and output transport use small test doubles.
This does not exercise Android UI rendering or deliver messages.

Usage: python forwarding_options_test.py --jdk PATH [--base-root FULL_CHECKOUT]
On Windows the process and its Java children use idle priority and one
CPU; Java uses SerialGC, one active processor and a bounded heap.
"""
import argparse
import ctypes
from pathlib import Path
import re
import subprocess
import tempfile
import xml.etree.ElementTree as ET


def block(source, marker):
    """Extract one balanced Java declaration/block, preserving production bytes."""
    start = source.index(marker)
    opening = source.index("{", start)
    depth = 0
    for end in range(opening, len(source)):
        depth += (source[end] == "{") - (source[end] == "}")
        if depth == 0:
            return source[start:end + 1]
    raise AssertionError("Unclosed Java block: " + marker)


def lower_resource_use():
    if hasattr(ctypes, "windll"):
        kernel = ctypes.windll.kernel32
        kernel.GetCurrentProcess.restype = ctypes.c_void_p
        kernel.SetPriorityClass.argtypes = [ctypes.c_void_p, ctypes.c_ulong]
        kernel.SetProcessAffinityMask.argtypes = [ctypes.c_void_p, ctypes.c_size_t]
        kernel.GetProcessAffinityMask.argtypes = [
            ctypes.c_void_p, ctypes.POINTER(ctypes.c_size_t), ctypes.POINTER(ctypes.c_size_t)]
        handle = kernel.GetCurrentProcess()
        if not kernel.SetPriorityClass(handle, 0x40):
            raise OSError("Cannot set idle priority")
        process_mask, system_mask = ctypes.c_size_t(), ctypes.c_size_t()
        if not kernel.GetProcessAffinityMask(handle, ctypes.byref(process_mask), ctypes.byref(system_mask)):
            raise OSError("Cannot read CPU affinity")
        one_cpu = process_mask.value & -process_mask.value
        if not kernel.SetProcessAffinityMask(handle, one_cpu):
            raise OSError("Cannot restrict regression process to one CPU")


STUBS = {
    "android/text/SpannableStringBuilder.java": """package android.text;
import java.util.*;import org.telegram.tgnet.TLRPC;
public class SpannableStringBuilder implements CharSequence {
 public String value;public final ArrayList<TLRPC.MessageEntity> entities;
 public SpannableStringBuilder(CharSequence source){value=source.toString();
  entities=source instanceof SpannableStringBuilder ? new ArrayList<>(((SpannableStringBuilder)source).entities) : new ArrayList<>();}
 public int length(){return value.length();}public char charAt(int i){return value.charAt(i);}
 public CharSequence subSequence(int a,int b){return value.substring(a,b);}public String toString(){return value;}
}""",
    "org/telegram/messenger/MediaDataController.java": """package org.telegram.messenger;
import android.text.SpannableStringBuilder;import java.util.*;import org.telegram.tgnet.TLRPC;
public class MediaDataController {
 public static int accountUsed,parses;
 public static MediaDataController getInstance(int account){accountUsed=account;return new MediaDataController();}
 public ArrayList<TLRPC.MessageEntity> getEntities(CharSequence[] text,boolean allowStrike){
  parses++;
  SpannableStringBuilder parsed=(SpannableStringBuilder)text[0];
  text[0]=parsed.toString().trim();
  return parsed.entities;
 }
}""",
    "org/telegram/messenger/UserConfig.java": """package org.telegram.messenger;
public class UserConfig {
 public static final int MAX_ACCOUNT_COUNT=10; public static int selectedAccount;
 private static final UserConfig[] all=new UserConfig[10];
 public long userId; public String sessionId; public boolean active;
 public static UserConfig getInstance(int account){if(all[account]==null)all[account]=new UserConfig();return all[account];}
 public long getClientUserId(){return userId;}
 public String getNotificationSessionId(){return sessionId;}
 public boolean isClientActivated(){return active;}
 public static void reset(){for(int a=0;a<10;a++){UserConfig c=getInstance(a);c.userId=1000+a;c.sessionId="session-"+a;c.active=true;}selectedAccount=9;}
}""",
    "org/telegram/messenger/MessagesStorage.java": """package org.telegram.messenger;
public class MessagesStorage {
 public static class TopicKey {public long dialogId,topicId;public static TopicKey of(long d,long t){TopicKey k=new TopicKey();k.dialogId=d;k.topicId=t;return k;}}
}""",
    "org/telegram/messenger/DialogObject.java": """package org.telegram.messenger;
import org.telegram.tgnet.TLRPC;
public class DialogObject {
 public static long getPeerDialogId(Object peer){return 0;}
 public static boolean isEncryptedDialog(long dialogId){return false;}
}""",
    "org/telegram/messenger/ForwardReceipt.java": """package org.telegram.messenger;
import java.util.function.IntSupplier;
public class ForwardReceipt {
 public record Submission(int sendResult, int capturedCount) {}
 public void select(MessagesStorage.TopicKey target) {}
 public void recordLocalRejection(MessagesStorage.TopicKey target, int code) {}
 public static Submission submitBody(int account, long dialogId, IntSupplier nativeSend) {
  int code = nativeSend.getAsInt();
  return new Submission(code, code == 0 ? 1 : 0);
 }
}""",
    "org/telegram/messenger/MessagesController.java": """package org.telegram.messenger;
import java.util.*;import org.telegram.tgnet.TLRPC;
public class MessagesController {
 private static final MessagesController[] all=new MessagesController[10];
 public final Set<Long> protectedPeers=new HashSet<>(); public final Prefs prefs=new Prefs();
 public static MessagesController getInstance(int a){if(all[a]==null)all[a]=new MessagesController();return all[a];}
 public boolean isPeerNoForwards(long peer){return protectedPeers.contains(peer);}
 public boolean isMonoForum(long dialogId){return false;}
 public TopicsController getTopicsController(){return new TopicsController();}
 public static Prefs getNotificationsSettings(int a){return getInstance(a).prefs;}
 public static class TopicsController {public TLRPC.TL_forumTopic findTopic(long chatId,long topicId){return null;}}
 public static class Prefs {public final Set<String> enabled=new HashSet<>();public boolean getBoolean(String k,boolean fallback){return enabled.contains(k)||fallback;}}
}""",
    "org/telegram/tgnet/InputSerializedData.java": """package org.telegram.tgnet;
public interface InputSerializedData {int readInt32(boolean strict);long readInt64(boolean strict);String readString(boolean strict);}""",
    "org/telegram/tgnet/OutputSerializedData.java": """package org.telegram.tgnet;
import java.util.*;public class OutputSerializedData {
 public final List<Long> words=new ArrayList<>();
 public void writeInt32(int v){words.add((long)v);}public void writeInt64(long v){words.add(v);}
 public void writeString(String v){throw new UnsupportedOperationException();}
}""",
    "org/telegram/tgnet/SerializedData.java": """package org.telegram.tgnet;
import java.io.*;
public class SerializedData extends OutputSerializedData implements InputSerializedData {
 private final ByteArrayOutputStream buffer;private final DataOutputStream out;private final DataInputStream in;
 public SerializedData(int size){buffer=new ByteArrayOutputStream(size);out=new DataOutputStream(buffer);in=null;}
 public SerializedData(byte[] bytes){buffer=null;out=null;in=new DataInputStream(new ByteArrayInputStream(bytes));}
 public byte[] toByteArray(){return buffer.toByteArray();}
 public void writeInt32(int v){try{out.writeInt(v);}catch(IOException e){throw new AssertionError(e);}}
 public void writeInt64(long v){try{out.writeLong(v);}catch(IOException e){throw new AssertionError(e);}}
 public void writeString(String v){try{out.writeUTF(v);}catch(IOException e){throw new AssertionError(e);}}
 public int readInt32(boolean e){try{return in.readInt();}catch(IOException ex){throw new AssertionError(ex);}}
 public long readInt64(boolean e){try{return in.readLong();}catch(IOException ex){throw new AssertionError(ex);}}
 public String readString(boolean e){try{return in.readUTF();}catch(IOException ex){throw new AssertionError(ex);}}
}""",
    "org/telegram/tgnet/Vector.java": """package org.telegram.tgnet;
import java.util.*;public class Vector {
 public interface TLDeserializer<T>{T deserialize(InputSerializedData s,int constructor,boolean exception);}
 public static void serializeInt(OutputSerializedData s,List<Integer> xs){s.writeInt32(0x1cb5c415);s.writeInt32(xs.size());for(int x:xs)s.writeInt32(x);}
 public static void serializeLong(OutputSerializedData s,List<Long> xs){s.writeInt32(0x1cb5c415);s.writeInt32(xs.size());for(long x:xs)s.writeInt64(x);}
}""",
    "org/telegram/tgnet/TLMethod.java": "package org.telegram.tgnet;public class TLMethod<T> extends TLObject {}",
}

HARNESS = r"""package org.telegram.messenger;
import android.text.SpannableStringBuilder;
import java.util.*;
import org.telegram.tgnet.*;
public class ForwardingRegression {
 static int checks;
 static void check(boolean value,String label){checks++;if(!value)throw new AssertionError(label);}
 static MessageObject message(int account,int id,long source){MessageObject m=new MessageObject();m.currentAccount=account;m.messageOwner=new TLRPC.Message();m.messageOwner.id=id;m.dialogId=source;return m;}
 static ArrayList<MessageObject> messages(){return new ArrayList<>(Arrays.asList(message(9,41,-700),message(9,42,-700)));}
 static ArrayList<MessagesStorage.TopicKey> targets(){return new ArrayList<>(Arrays.asList(MessagesStorage.TopicKey.of(-101,11),MessagesStorage.TopicKey.of(-202,22),MessagesStorage.TopicKey.of(303,0)));}
 static ForwardingOptions.Snapshot snapshot(ForwardingOptions o){return o.snapshot(9,messages(),targets(),"caption preserved");}
 static void stateAndFreeze(){
  UserConfig.reset();
  ForwardingOptions options=new ForwardingOptions();
  check(!options.isHideSource(),"each new operation retains default attribution");
  options.toggleHideSource();check(options.isHideSource(),"toggle hides source");
  options.toggleHideSource();check(!options.isHideSource(),"second toggle restores source");
  options.setHideSource(true);
  ArrayList<MessageObject> source=messages();
  MessageObject first=source.get(0);
  ArrayList<MessagesStorage.TopicKey> destinations=targets();
  StringBuilder editable=new StringBuilder("original comment");
  ForwardingOptions.Snapshot frozen=options.snapshot(9,source,destinations,editable);
  source.clear();destinations.get(0).dialogId=999;destinations.get(1).topicId=999;destinations.clear();editable.append(" changed");options.setHideSource(false);
  check(frozen.account==9&&frozen.hideSource,"account and option frozen before async confirmation");
  check(frozen.comment.equals("original comment"),"editable comment converted to immutable text");
  check(frozen.copyMessages().size()==2&&frozen.copyMessages().get(0)==first,"message membership frozen");
  check(frozen.copyTargets().size()==3&&frozen.copyTargets().get(0).dialogId==-101&&frozen.copyTargets().get(1).topicId==22,"target values deep copied");
  frozen.copyMessages().clear();
  ArrayList<MessagesStorage.TopicKey> returned=frozen.copyTargets();returned.get(0).topicId=777;returned.clear();
  check(frozen.copyMessages().size()==2&&frozen.copyTargets().get(0).topicId==11,"caller cannot mutate stored snapshot containers or target values");
  ArrayList<MessagesStorage.TopicKey> scheduledTargets=targets();StringBuilder scheduledComment=new StringBuilder("scheduled");
  options.setHideSource(true);
  ForwardingOptions.Snapshot scheduled=options.snapshot(9,messages(),scheduledTargets,scheduledComment);
  scheduledTargets.get(0).dialogId=123;scheduledComment.append(" mutated");
  check(scheduled.hideSource&&scheduled.account==9&&scheduled.copyMessages().size()==2,"date callback retains pre-date source and option");
  check(scheduled.copyTargets().get(0).dialogId==-101&&scheduled.comment.equals("scheduled"),"date callback freezes destination/comment");
  check(frozen.comment.equals("original comment"),"retargeting does not mutate earlier snapshot");
  ArrayList<MessagesStorage.TopicKey> allowed=targets();allowed.remove(1);
  ForwardingOptions.Snapshot filtered=scheduled.withTargets(allowed);
  check(filtered.copyTargets().size()==2&&filtered.comment.equals("scheduled"),"permission filtering keeps scheduled content");
  UserConfig.selectedAccount=0;
  check(scheduled.isSessionValid()&&scheduled.account==9,"switching selected slot cannot redirect captured account");
  check(scheduled.beginSend(),"first actual submission accepted");
  check(!frozen.beginSend()&&!scheduled.beginSend(),"all snapshots share one submission gate");
  ForwardingOptions next=new ForwardingOptions();check(!next.isHideSource()&&snapshot(next).beginSend(),"next operation has fresh default and submission gate");
  ForwardingOptions cancelled=new ForwardingOptions();cancelled.setHideSource(true);snapshot(cancelled);
  check(snapshot(cancelled).beginSend(),"abandoning confirmation before submission does not consume operation");
  ForwardingOptions staleOptions=new ForwardingOptions();ForwardingOptions.Snapshot stale=snapshot(staleOptions);
  UserConfig.getInstance(9).active=false;check(!stale.isSessionValid()&&!stale.beginSend(),"logged-out account rejects pending submit");
  UserConfig.getInstance(9).active=true;UserConfig.getInstance(9).sessionId="relogged-same-user";
  check(!stale.isSessionValid()&&!stale.beginSend(),"same user with new login UUID rejects old callback");
  UserConfig.reset();ForwardingOptions.Snapshot differentUser=snapshot(new ForwardingOptions());UserConfig.getInstance(9).userId=777;
  check(!differentUser.isSessionValid()&&!differentUser.beginSend(),"reused slot with different user rejects callback");
  UserConfig.reset();UserConfig.getInstance(9).userId=0;ForwardingOptions.Snapshot noUser=snapshot(new ForwardingOptions());
  check(!noUser.isSessionValid()&&!noUser.beginSend(),"zero user identity never sends");
  UserConfig.reset();
 }
 static void restrictions(){
  ArrayList<MessageObject> all=messages();
  check(ForwardingOptions.getRestriction(9,all,true)==0,"ordinary text/media allowed to hide");
  all.get(1).currentAccount=0;check(ForwardingOptions.getRestriction(9,all,true)==1,"mixed-account message batch rejected");all.get(1).currentAccount=9;
  all.get(1).messageOwner.noforwards=true;check(ForwardingOptions.getRestriction(9,all,true)==1,"native protected message remains forbidden");all.get(1).messageOwner.noforwards=false;
  MessagesController.getInstance(9).protectedPeers.add(-700L);check(ForwardingOptions.getRestriction(9,all,true)==1,"source protected chat remains forbidden");MessagesController.getInstance(9).protectedPeers.clear();
  all.get(1).messageOwner.media=new TLRPC.TL_messageMediaWidget();
  check(ForwardingOptions.getRestriction(9,all,true)==2,"widget hide request rejected before partial batch");
  check(ForwardingOptions.getRestriction(9,all,false)==0,"widget ordinary native forwarding retained");all.get(1).messageOwner.media=null;
  all.get(1).messageOwner.id=0;check(ForwardingOptions.getRestriction(9,all,true)==2,"no stable server message id cannot use hidden native forward");
  check(ForwardingOptions.getRestriction(9,all,false)==0,"ordinary upstream local-message handling remains available");all.get(1).messageOwner.id=42;
  all.get(1).blurred=true;check(ForwardingOptions.getRestriction(9,all,true)!=0,"blurred/secret media restriction retained");all.get(1).blurred=false;
  all.get(1).liveLocation=true;check(ForwardingOptions.getRestriction(9,all,false)==1,"native live-location restriction retained");all.get(1).liveLocation=false;
  all.get(1).sponsored=true;check(ForwardingOptions.getRestriction(9,all,true)==1,"native sponsored-message restriction retained");all.get(1).sponsored=false;
  all.get(1).quickReply=true;check(ForwardingOptions.getRestriction(9,all,true)==1,"native quick-reply restriction retained");all.get(1).quickReply=false;
  all.get(1).messageOwner=new TLRPC.TL_message_secret();check(ForwardingOptions.getRestriction(9,all,true)==1,"secret message restriction retained");
  all.set(1,null);check(ForwardingOptions.getRestriction(9,all,true)==1,"null batch member rejected");
  all.set(1,message(9,42,-700));all.get(1).messageOwner=null;check(ForwardingOptions.getRestriction(9,all,true)==1,"missing message payload rejected");
 }
 static void requestParameters(){
  UserConfig.reset();
  for(boolean hide:new boolean[]{true,false})for(boolean notify:new boolean[]{true,false})for(int date:new int[]{0,1800000000,0x7ffffffe}){
   ForwardingOptions options=new ForwardingOptions();options.setHideSource(hide);ForwardingOptions.Snapshot frozen=snapshot(options);
   options.setHideSource(!hide);UserConfig.selectedAccount=0;
   int repeat=date==0?0:3600;
   check(frozen.beginSend(),"normal/silent/scheduled submission accepted once");
   for(MessagesStorage.TopicKey target:frozen.copyTargets()){
    TLRPC.TL_messages_forwardMessages req=ActualForwardRequest.build(frozen.account,target.dialogId,frozen.hideSource,false,notify,date,repeat);
    req.from_peer=new TLRPC.InputPeer(-700);req.id.add(41);req.id.add(42);req.random_id.add(111L);req.random_id.add(222L);
    OutputSerializedData wire=new OutputSerializedData();req.serializeToStream(wire);
    int flags=wire.words.get(1).intValue();
    check(req.to_peer.dialogId==target.dialogId,"each selected destination retained");
    check(req.drop_author==hide&&((flags&(1<<11))!=0)==hide,"actual drop_author field and wire flag match frozen option for every target");
    check(!req.drop_media_captions&&(flags&(1<<12))==0,"caption retained for every target and mode");
    check(req.silent==!notify&&((flags&(1<<5))!=0)==!notify,"silent independent from source hiding");
    check(req.schedule_date==date&&((flags&(1<<10))!=0)==(date!=0),"schedule date including send-when-online retained");
    check(req.schedule_repeat_period==repeat&&((flags&(1<<24))!=0)==(repeat!=0),"official repeat schedule retained");
    check(req.id.size()==2&&req.random_id.size()==2,"native forwarding keeps message ids and random ids");
   }
  }
  MessagesController.getNotificationsSettings(9).enabled.add("silent_-101");
  TLRPC.TL_messages_forwardMessages muted=ActualForwardRequest.build(9,-101,true,false,true,0,0);
  check(muted.silent,"per-account destination silent setting retained");
  TLRPC.TL_messages_forwardMessages other=ActualForwardRequest.build(0,-101,true,false,true,0,0);
  check(!other.silent,"silent preference cannot leak to another account");
  muted.from_peer=new TLRPC.InputPeer(-700);muted.flags|=1<<12;muted.drop_media_captions=false;muted.drop_author=false;OutputSerializedData wire=new OutputSerializedData();muted.serializeToStream(wire);
  check((wire.words.get(1).intValue()&((1<<11)|(1<<12)))==0,"real serializer clears stale hide/caption bits");
 }

 static void actualUiCalls(){
  UserConfig.reset();for(int account=0;account<10;account++)MessagesController.getNotificationsSettings(account).enabled.clear();
  for(boolean hide:new boolean[]{false,true})for(boolean notify:new boolean[]{false,true})for(int date:new int[]{0,1800000000,0x7ffffffe}){
   ForwardingOptions options=new ForwardingOptions();options.setHideSource(hide);ForwardingOptions.Snapshot frozen=snapshot(options);options.setHideSource(!hide);UserConfig.selectedAccount=0;
   java.util.List<SendMessagesHelper.Captured> chat=ActualUiForwardCalls.chat(frozen,notify,date,date==0?0:3600);
   check(chat.size()==3,"actual ChatActivity helper expression executes for all targets");
   for(int i=0;i<chat.size();i++){
    SendMessagesHelper.Captured sent=chat.get(i);MessagesStorage.TopicKey target=frozen.copyTargets().get(i);OutputSerializedData wire=new OutputSerializedData();sent.request.serializeToStream(wire);
    check(sent.account==9&&sent.request.to_peer.dialogId==target.dialogId,"actual ChatActivity expression uses captured account and target");
    check(sent.request.drop_author==hide&&!sent.request.drop_media_captions,"actual ChatActivity expression propagates hide and retains caption");
    check(sent.request.silent==!notify&&sent.request.schedule_date==date,"actual ChatActivity expression preserves send mode");
    check(sent.request.top_msg_id==target.topicId,"actual ChatActivity expression uses each target reply topic");
    check(((wire.words.get(1)&(1L<<11))!=0)==hide,"actual ChatActivity call reaches correct serialized hide flag");
   }
   if(date==0){
    java.util.List<SendMessagesHelper.Captured> shared=ActualUiForwardCalls.share(frozen,notify);
    check(shared.size()==3,"actual ShareAlert helper expression executes for all targets");
    for(int i=0;i<shared.size();i++){
     SendMessagesHelper.Captured sent=shared.get(i);MessagesStorage.TopicKey target=frozen.copyTargets().get(i);
     check(sent.account==9&&sent.request.to_peer.dialogId==target.dialogId,"actual ShareAlert expression uses captured account and target");
     check(sent.request.drop_author==hide&&!sent.request.drop_media_captions,"actual ShareAlert expression propagates hide and retains caption");
     check(sent.request.silent==!notify&&sent.request.top_msg_id==target.topicId,"actual ShareAlert expression preserves silent and target topic");
    }
   }
  }
 }

 static void addedEntryCalls(){
  UserConfig.reset();for(int account=0;account<10;account++)MessagesController.getNotificationsSettings(account).enabled.clear();
  for(int entry=0;entry<2;entry++)for(boolean hide:new boolean[]{false,true})for(boolean notify:new boolean[]{false,true})for(int date:new int[]{0,1800000000,0x7ffffffe}){
   ForwardingOptions options=new ForwardingOptions();options.setHideSource(hide);ForwardingOptions.Snapshot frozen=snapshot(options);options.setHideSource(!hide);UserConfig.selectedAccount=0;
   List<SendMessagesHelper.Captured> calls=entry==0?ActualUiForwardCalls.sharedMedia(frozen,notify,date,date==0?0:3600):ActualUiForwardCalls.search(frozen,notify,date,date==0?0:3600);
   check(calls.size()==3,"additional real entry invokes all selected target expressions");
   for(int i=0;i<calls.size();i++){
    SendMessagesHelper.Captured sent=calls.get(i);MessagesStorage.TopicKey target=frozen.copyTargets().get(i);
    OutputSerializedData wire=new OutputSerializedData();sent.request.serializeToStream(wire);
    check(sent.account==9&&sent.request.to_peer.dialogId==target.dialogId,"additional real entry retains frozen account and destination");
    check(sent.request.drop_author==hide&&!sent.request.drop_media_captions,"additional real entry applies hide choice with captions retained");
    check(sent.request.silent==!notify&&sent.request.schedule_date==date&&sent.request.schedule_repeat_period==(date==0?0:3600),"additional real entry retains silent/date/repeat parameters");
    check(sent.request.top_msg_id==target.topicId,"additional real entry retains each destination topic");
    check(((wire.words.get(1)&(1L<<11))!=0)==hide&&(wire.words.get(1)&(1L<<12))==0,"additional real entry reaches correct serialized hide/caption flags");
   }
  }
 }
 static void richCommentRequests(){
  UserConfig.reset();UserConfig.selectedAccount=0;
  String plain="中😀 粗体、斜体、下划线、网页、剧透";
  SpannableStringBuilder editable=new SpannableStringBuilder(" "+plain+" ");
  TLRPC.TL_messageEntityCustomEmoji emoji=new TLRPC.TL_messageEntityCustomEmoji();
  emoji.document_id=93212448765L;emoji.document=new TLRPC.Document();emoji.document.id=emoji.document_id;
  TLRPC.TL_messageEntityTextUrl link=new TLRPC.TL_messageEntityTextUrl();link.url="https://example.invalid/转发";
  TLRPC.MessageEntity[] formatted={emoji,new TLRPC.TL_messageEntityBold(),new TLRPC.TL_messageEntityItalic(),
      new TLRPC.TL_messageEntityUnderline(),link,new TLRPC.TL_messageEntitySpoiler()};
  String[] segments={"😀","粗体","斜体","下划线","网页","剧透"};
  for(int i=0;i<formatted.length;i++){formatted[i].offset=plain.indexOf(segments[i]);formatted[i].length=segments[i].length();editable.entities.add(formatted[i]);}
  ForwardingOptions options=new ForwardingOptions();options.setHideSource(true);
  int parseCount=MediaDataController.parses;
  ArrayList<MessagesStorage.TopicKey> requested=targets();
  ForwardingOptions.Snapshot captured=options.snapshot(9,messages(),requested,editable);
  check(MediaDataController.accountUsed==9&&MediaDataController.parses==parseCount+1,"entity parser runs once on the originating account");
  check(captured.comment.equals(plain)&&editable.toString().equals(" "+plain+" "),"parser normalization freezes the matched text without changing the composer");
  requested.remove(1);editable.entities.clear();editable.value="edited behind the date/paid dialog";
  emoji.document_id=1;emoji.document.id=1;link.url="mutated draft URL";formatted[1].offset=0;options.setHideSource(false);
  ForwardingOptions.Snapshot approved=captured.withTargets(requested);
  requested.clear();
  check(approved.comment.equals(plain)&&approved.hideSource&&approved.copyTargets().size()==2,"filtered targets preserve the captured comment and option");
  for(int entry=0;entry<4;entry++)for(boolean notify:new boolean[]{false,true})for(int date:new int[]{0,1800000000}){
   if(entry==3&&date!=0) continue;
   if(entry==0) ActualUiForwardCalls.chat(approved,notify,date,date==0?0:3600);
   if(entry==1) ActualUiForwardCalls.sharedMedia(approved,notify,date,date==0?0:3600);
   if(entry==2) ActualUiForwardCalls.search(approved,notify,date,date==0?0:3600);
   if(entry==3) ActualUiForwardCalls.share(approved,notify);
   List<SendMessagesHelper.CapturedComment> comments=SendMessagesHelper.sentComments;
   check(comments.size()==2,"each approved recipient gets a comment after confirmation");
   for(int i=0;i<comments.size();i++){
    SendMessagesHelper.CapturedComment request=comments.get(i);
    SendMessagesHelper.SendMessageParams params=request.params;
    check(request.account==9&&params.peer==approved.copyTargets().get(i).dialogId,"comment follows the same frozen account and recipient");
    check(params.message.equals(plain)&&params.entities.size()==segments.length,"wire params have frozen normalized text and all entities");
    check(params.notify==notify&&params.scheduleDate==date&&params.scheduleRepeatPeriod==(date==0?0:3600)&&params.payStars==7L,
      "comment retains actual silent/scheduled/repeat/paid request arguments");
    for(int j=0;j<segments.length;j++){
     TLRPC.MessageEntity entity=params.entities.get(j);
     check(entity.getClass()==formatted[j].getClass()&&entity.offset==plain.indexOf(segments[j])&&entity.length==segments[j].length(),
       "native class, UTF-16 offset and length survive into the outbound request");
    }
    TLRPC.TL_messageEntityCustomEmoji requestEmoji=(TLRPC.TL_messageEntityCustomEmoji)params.entities.get(0);
    check(requestEmoji.document_id==93212448765L&&requestEmoji.document.id==93212448765L,"frozen custom emoji document and document ID survive");
    check(params.entities.get(4).url.equals("https://example.invalid/转发"),"frozen text-link URL survives");
    requestEmoji.document.id=77;params.entities.get(4).url="recipient-local change";
   }
  }
  check(MediaDataController.parses==parseCount+1,"target filtering and callbacks never re-read or re-parse the comment");
  check(options.snapshot(9,messages(),targets(),"  ").comment==null,"a normalized empty comment is not sent or counted");
 }
 public static void main(String[] args){
  if(args.length>0&&args[0].equals("entry-bridges")){addedEntryCalls();System.out.println("PASS "+checks+" incremental assertions: actual ForwardMediaPicker/SearchViewPager invocation expressions -> actual native fields/TL serializer; no Android/UI/network execution claimed.");return;}
  stateAndFreeze();restrictions();requestParameters();actualUiCalls();addedEntryCalls();richCommentRequests();
  System.out.println("PASS "+checks+" assertions: real forwarding snapshots/restrictions and extracted native request fields/TL serialization; no UI/device/network test claimed.");
 }
}
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jdk", type=Path, required=True)
    parser.add_argument("--source-root", type=Path, default=Path(__file__).resolve().parents[2])
    parser.add_argument("--base-root", type=Path, help="Unmodified dependencies for an overlay checkout")
    parser.add_argument("--work-dir", type=Path, help="Writable temporary compilation parent")
    parser.add_argument("--entry-bridges-only", action="store_true", help="Run only the two additional native entry invocation bridges")
    args = parser.parse_args()
    lower_resource_use()
    java_prefix = Path("TMessagesProj/src/main/java")
    def source(relative):
        path = args.source_root / java_prefix / relative
        if not path.exists() and args.base_root:
            path = args.base_root / java_prefix / relative
        return path.read_text(encoding="utf-8-sig")
    files = dict(STUBS)
    files["org/telegram/messenger/ForwardingOptions.java"] = source("org/telegram/messenger/ForwardingOptions.java")
    eligibility = block(source("org/telegram/messenger/MessageObject.java"), "public boolean canForwardMessage()")
    constants = sorted(set(re.findall(r"\bTYPE_[A-Z_]+\b", eligibility)))
    files["org/telegram/messenger/MessageObject.java"] = """package org.telegram.messenger;
import org.telegram.tgnet.TLRPC;public class MessageObject {
 public int currentAccount,type; public long dialogId; public TLRPC.Message messageOwner;
 public boolean blurred,liveLocation,sponsored,quickReply,isTopicMainMessage;
 public MessageObject(){}
 public MessageObject(int account,TLRPC.Message message,boolean generateLayout,boolean checkMediaExists){currentAccount=account;messageOwner=message;}
 public int getId(){return messageOwner.id;} public long getDialogId(){return dialogId;}
 public boolean needDrawBluredPreview(){return blurred;}public boolean isLiveLocation(){return liveLocation;}
 public boolean isSponsored(){return sponsored;}public boolean isQuickReply(){return quickReply;}
""" + "\n".join("public static final int %s=%d;" % (name, i + 1) for i, name in enumerate(constants)) + "\n" + eligibility + "\n}"
    tl_source = source("org/telegram/tgnet/TLRPC.java")
    tlclass = block(tl_source, "public static class TL_messages_forwardMessages ")
    entity_names = ["TL_messageEntityBold", "TL_messageEntityItalic", "TL_messageEntityUnderline",
                    "TL_messageEntityTextUrl", "TL_messageEntitySpoiler", "TL_messageEntityCustomEmoji"]
    entity_cases = "\n".join(f"case {name}.constructor: result=new {name}();break;" for name in entity_names)
    entity_types = []
    for name in entity_names:
        java = block(tl_source, f"public static class {name} extends")
        constructor = re.search(r"public static final int constructor = [^;]+;", java).group()
        optional_fields = "public long document_id;public Document document;" if name == "TL_messageEntityCustomEmoji" else ""
        entity_types.append(f"public static class {name} extends MessageEntity {{ {constructor} {optional_fields}\n"
                            + block(java, "public void readParams(") + "\n" + block(java, "public void serializeToStream(") + "\n}")
    files["org/telegram/tgnet/TLRPC.java"] = """package org.telegram.tgnet;
import java.util.*;public class TLRPC {
 public static class Message {public int id;public boolean noforwards;public Object media;}
 public static class TL_messageEmpty extends Message {}
 public static class TL_forumTopic {public Object from_id;public Message topicStartMessage;}
 public static class TL_message_secret extends Message {}
 public static class TL_messageMediaWidget {}
 public static class InputPeer extends TLObject {public long dialogId;public InputPeer(long id){dialogId=id;}public void serializeToStream(OutputSerializedData s){s.writeInt64(dialogId);}}
 public static class InputReplyTo extends TLObject {}
 public static class InputQuickReplyShortcut extends TLObject {}
 public static class SuggestedPost extends TLObject {}
 public static class Updates {public static Updates TLdeserialize(InputSerializedData s,int c,boolean e){return new Updates();}}
 public static class Document extends TLObject {
  public long id;
  public void serializeToStream(OutputSerializedData s){s.writeInt32(1);s.writeInt64(id);}
  public static Document TLdeserialize(InputSerializedData s,int c,boolean e){Document d=new Document();d.id=s.readInt64(e);return d;}
 }
 public static class MessageEntity extends TLObject {
  public int offset,length;public String url;
  public void readParams(InputSerializedData s,boolean e){}
  public static MessageEntity TLdeserialize(InputSerializedData s,int c,boolean e){MessageEntity result;switch(c){
""" + entity_cases + "\ndefault:throw new AssertionError(c);}\n  result.readParams(s,e);return result;}\n }\n" + "\n".join(entity_types) + "\n" + tlclass + "\n}"
    deep_copy = block(source("org/telegram/tgnet/TLObject.java"), "public static <T extends TLObject> T deepCopy(")
    files["org/telegram/tgnet/TLObject.java"] = "package org.telegram.tgnet;public class TLObject {\n" + "\n".join("public static final int FLAG_%d=1<<%d;" % (i,i) for i in range(32)) + """
 public static int setFlag(int flags,int bit,boolean value){return value?flags|bit:flags&~bit;}
 public static boolean hasFlag(int flags,int bit){return (flags&bit)!=0;}
 public void serializeToStream(OutputSerializedData stream){}
 public int getObjectSize(){return 64;}
""" + deep_copy + "\n}"
    helper = source("org/telegram/messenger/SendMessagesHelper.java")
    request_start = helper.index("final TLRPC.TL_messages_forwardMessages req = new TLRPC.TL_messages_forwardMessages();")
    request = helper[request_start:helper.index("req.with_my_score", request_start)]
    def statement(name):
        match = re.search(r"\breq\." + re.escape(name) + r"\s*=[^;]+;", request)
        if not match:
            raise AssertionError("Missing real forwarding request assignment: " + name)
        return match.group()
    files["org/telegram/messenger/ActualForwardRequest.java"] = """package org.telegram.messenger;
import org.telegram.tgnet.*;public class ActualForwardRequest {
 public static TLRPC.TL_messages_forwardMessages build(int currentAccount,long peer,boolean forwardFromMyName,boolean hideCaption,boolean notify,int scheduleDate,int scheduleRepeatPeriod){
 TLRPC.InputPeer inputPeer=new TLRPC.InputPeer(peer);
 final TLRPC.TL_messages_forwardMessages req=new TLRPC.TL_messages_forwardMessages();
""" + "\n".join([statement("to_peer"), statement("silent"), block(request, "if (scheduleDate != 0)"), statement("drop_author"), statement("drop_media_captions")]) + "\nreturn req;}\n}"

    # Compile the actual two UI helper invocation expressions. Surrounding Android
    # widgets are not simulated; the call arguments are never retyped in the test.
    chat_source = source("org/telegram/ui/ChatActivity.java")
    share_source = source("org/telegram/ui/Components/ShareAlert.java")
    def invocation(text, marker):
        start = text.index(marker)
        return text[start:text.index(";", start) + 1]
    def call_expression(text, marker):
        start = text.index(marker)
        paren = text.index("(", start)
        depth = 1
        end = paren + 1
        while depth:
            depth += (text[end] == "(") - (text[end] == ")")
            end += 1
        return text[start:end] + ";"
    def comment_invocations(text, marker, tail):
        start = text.index(marker)
        end = text.index(tail, start)
        end = text.index(";", end) + 1
        return text[start:end]
    chat_call = call_expression(chat_source, "sender.sendMessage(fmessages, did,")
    share_call = call_expression(share_source, "sender.sendMessage(sendingMessageObjects, did,")
    chat_comment = comment_invocations(chat_source, "SendMessagesHelper.SendMessageParams params = SendMessagesHelper.SendMessageParams.of(message,", "sender.sendMessage(params);")
    share_comment = comment_invocations(share_source, "SendMessagesHelper.SendMessageParams params = SendMessagesHelper.SendMessageParams.of(\n                                            forwardingSnapshot.comment, did", "sender.sendMessage(params);")
    files["org/telegram/messenger/MessageSuggestionParams.java"] = "package org.telegram.messenger;public class MessageSuggestionParams {}"
    files["org/telegram/messenger/WegramChatPreferences.java"] = "package org.telegram.messenger;public class WegramChatPreferences {public static boolean isLinkPreviewEnabled(){return true;}}"
    files["org/telegram/messenger/SendMessagesHelper.java"] = """package org.telegram.messenger;
import java.util.*;import org.telegram.tgnet.*;
public class SendMessagesHelper {
 public static class Captured {public int account;public TLRPC.TL_messages_forwardMessages request;}
 public static class SendMessageParams {
  public String message;public ArrayList<TLRPC.MessageEntity> entities;public long peer,payStars,monoForumPeer;
  public Object sendMessageChatArguments,suggestionParams;public int scheduleDate,scheduleRepeatPeriod;public boolean notify;
  public static SendMessageParams of(String text,long peer,MessageObject reply,MessageObject topic,Object page,boolean search,
     ArrayList<TLRPC.MessageEntity> entities,Object markup,Object extra,boolean notify,int date,int repeat,Object animation,boolean update){
   SendMessageParams p=new SendMessageParams();p.peer=peer;p.message=text;p.entities=entities;p.notify=notify;p.scheduleDate=date;p.scheduleRepeatPeriod=repeat;return p;
  }
 }
 public static class CapturedComment {public int account;public SendMessageParams params;}
 public static final List<CapturedComment> sentComments=new ArrayList<>();
 public static final List<Captured> sent=new ArrayList<>();private final int account;
 private SendMessagesHelper(int a){account=a;}public static SendMessagesHelper getInstance(int a){return new SendMessagesHelper(a);}
 public void sendMessage(SendMessageParams params){CapturedComment c=new CapturedComment();c.account=account;c.params=params;sentComments.add(c);}
 public int sendMessage(ArrayList<MessageObject> messages,long peer,boolean hide,boolean captions,boolean notify,int date,int repeat,MessageObject reply,int timestamp,long price,long mono,MessageSuggestionParams suggestion){
  Captured c=new Captured();c.account=account;c.request=ActualForwardRequest.build(account,peer,hide,captions,notify,date,repeat);
  ActualForwardRequest.applyTopic(c.request,reply);c.request.from_peer=new TLRPC.InputPeer(-700);
  for(MessageObject m:messages){c.request.id.add(m.getId());c.request.random_id.add((long)m.getId()+1000);}
  sent.add(c);return 0;
 }
}"""
    files["org/telegram/messenger/ActualForwardRequest.java"] = files["org/telegram/messenger/ActualForwardRequest.java"].removesuffix("\n}") + """
 public static void applyTopic(TLRPC.TL_messages_forwardMessages req,MessageObject replyToTopMsg){
""" + block(request, "if (replyToTopMsg != null)") + "\n}\n}"
    files["org/telegram/messenger/ActualUiForwardCalls.java"] = """package org.telegram.messenger;
import java.util.*;public class ActualUiForwardCalls {
 private static MessageObject reply(MessagesStorage.TopicKey key){if(key.topicId==0)return null;MessageObject m=new MessageObject();m.messageOwner=new org.telegram.tgnet.TLRPC.Message();m.messageOwner.id=(int)key.topicId;return m;}
 public static List<SendMessagesHelper.Captured> chat(ForwardingOptions.Snapshot snapshot,boolean notify,int scheduleDate,int scheduleRepeatPeriod){
  SendMessagesHelper.sent.clear();SendMessagesHelper.sentComments.clear();final int forwardingAccount=snapshot.account;final SendMessagesHelper sender=SendMessagesHelper.getInstance(forwardingAccount);final ArrayList<MessageObject> fmessages=snapshot.copyMessages();final ArrayList<MessagesStorage.TopicKey> dids=snapshot.copyTargets();
  ArrayList<MessageObject> replyTopics=new ArrayList<>();ArrayList<Long> monoForumPeers=new ArrayList<>();MessageSuggestionParams suggestion=null;Object sendArguments=null;final String message=snapshot.comment;
  for(MessagesStorage.TopicKey target:dids){replyTopics.add(reply(target));monoForumPeers.add(0L);}
  for(int a=0;a<dids.size();a++){final long did=dids.get(a).dialogId;final MessageObject reply=replyTopics.get(a);final long payStars=7L;final long monoPeer=monoForumPeers.get(a);
   if(message!=null){
""" + chat_comment + "\n}\n" + chat_call + """
  }return new ArrayList<>(SendMessagesHelper.sent);
 }
 public static List<SendMessagesHelper.Captured> share(ForwardingOptions.Snapshot forwardingSnapshot,boolean withSound){
  SendMessagesHelper.sent.clear();SendMessagesHelper.sentComments.clear();final int currentAccount=forwardingSnapshot.account;final SendMessagesHelper sender=SendMessagesHelper.getInstance(currentAccount);final ArrayList<MessageObject> sendingMessageObjects=forwardingSnapshot.copyMessages();final int video_timestamp=-1;
  for(MessagesStorage.TopicKey target:forwardingSnapshot.copyTargets()){long did=target.dialogId;long price=7L;long monoPeer=0;MessageObject reply=reply(target);boolean searchTextLinks=true;
   if(forwardingSnapshot.comment!=null){
""" + share_comment + "\n}\n" + share_call + """
  }return new ArrayList<>(SendMessagesHelper.sent);
 }
}"""

    for component, method_name in (("ForwardMediaPicker", "sharedMedia"), ("SearchViewPager", "search")):
        component_source = source("org/telegram/ui/Components/" + component + ".java")
        selected_call = call_expression(component_source, "sender.sendMessage(messages, did,")
        selected_comment = comment_invocations(component_source, "SendMessagesHelper.SendMessageParams params = SendMessagesHelper.SendMessageParams.of(snapshot.comment,", "sender.sendMessage(params);")
        entry_bridge = """
 public static List<SendMessagesHelper.Captured> """ + method_name + """(ForwardingOptions.Snapshot snapshot,boolean notify,int scheduleDate,int scheduleRepeatPeriod){
  SendMessagesHelper.sent.clear();SendMessagesHelper.sentComments.clear();final int forwardingAccount=snapshot.account;final SendMessagesHelper sender=SendMessagesHelper.getInstance(forwardingAccount);final ArrayList<MessageObject> messages=snapshot.copyMessages();final ArrayList<MessagesStorage.TopicKey> targets=snapshot.copyTargets();
  ArrayList<MessageObject> replyTopics=new ArrayList<>();ArrayList<Long> monoForumPeers=new ArrayList<>();
  for(MessagesStorage.TopicKey target:targets){replyTopics.add(reply(target));monoForumPeers.add(0L);}
  for(int i=0;i<targets.size();i++){final long did=targets.get(i).dialogId;final MessageObject reply=replyTopics.get(i);final long payStars=7L;final long monoPeer=monoForumPeers.get(i);
   if(snapshot.comment!=null){
""" + selected_comment + "\n}\n" + selected_call + """
  }return new ArrayList<>(SendMessagesHelper.sent);
 }
"""
        files["org/telegram/messenger/ActualUiForwardCalls.java"] = files["org/telegram/messenger/ActualUiForwardCalls.java"].removesuffix("\n}") + entry_bridge + "\n}"

    preview = block(chat_source, "void showFieldPanelForForward(boolean show, ArrayList<MessageObject> messages, boolean hideSource)")
    assert "messagePreviewParams.hideForwardSendersName = hideSource;" in preview
    assert "messagePreviewParams.hideCaption = false;" in preview
    update_forward = block(source("org/telegram/messenger/MessagePreviewParams.java"), "public void updateForward(")
    assert not re.search(r"hide(?:ForwardSendersName|Caption)\s*=", update_forward), "Preview update overwrites operation options"
    share_menu = block(share_source, "private boolean onSendLongClick(")
    assert "showSendersName = true" not in share_menu, "Reopening share menu resets the chosen hide option"
    assert "forwardingOptions.isHideSource()" in share_menu
    assert re.search(r"ensurePaidMessagesMultiConfirmationTopicKeys\([^;]*sendingMessageObjects\.size\(\) \+ \(includeComment \? 1 : 0\)", share_source), "Paid confirmation must count source messages per target"
    print("PASS static UI wiring: single preview preserves source/caption choices; reopening share menu retains option.", flush=True)


    picker_menu = block(source("org/telegram/ui/DialogsActivity.java"), "private boolean onSendLongClick(")
    for key in ("WegramHideForwardSource", "WegramHideForwardSourceInfo"):
        assert f"WegramStrings.getString(view.getContext(), R.string.{key})" in picker_menu, key + " must use the app's Android string resources"

    resource_keys = None
    for locale in ("values", "values-zh", "values-zh-rCN", "values-zh-rTW"):
        resource = args.source_root / "TMessagesProj/src/main/res" / locale / "wegram_forwarding.xml"
        if not resource.exists() and args.base_root:
            resource = args.base_root / "TMessagesProj/src/main/res" / locale / "wegram_forwarding.xml"
        elements = ET.fromstring(resource.read_text(encoding="utf-8-sig")).findall("string")
        keys = {entry.attrib["name"] for entry in elements}
        assert len(keys) == len(elements), "Duplicate forwarding strings: " + locale
        assert keys == {
            "WegramHideForwardSource", "WegramHideForwardSourceInfo", "WegramForwardingUnavailable",
            "WegramForwardingPartial", "WegramHideSourceUnavailable", "WgForwardCheckTimeout",
        }, "Unexpected forwarding resource keys: " + locale
        assert all("".join(entry.itertext()).strip() for entry in elements), "Empty forwarding string: " + locale
        if resource_keys is None:
            resource_keys = keys
        assert keys == resource_keys, "Forwarding localization keys differ: " + locale
    print("PASS resource coverage: English, Simplified Chinese and Traditional Chinese keys match.", flush=True)

    files["org/telegram/messenger/ForwardingRegression.java"] = HARNESS
    if args.work_dir:
        args.work_dir.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="wegram-forwarding-", dir=args.work_dir) as temporary:
        temp = Path(temporary)
        java_files = []
        for relative, content in files.items():
            target = temp / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(content, encoding="utf-8", newline="\n")
            java_files.append(str(target))
        suffix = ".exe" if hasattr(ctypes, "windll") else ""
        javac = args.jdk / "bin" / ("javac" + suffix)
        java = args.jdk / "bin" / ("java" + suffix)
        subprocess.run([str(javac), "-J-XX:ActiveProcessorCount=1", "-J-XX:+UseSerialGC",
                        "-J-Xmx192m", "-encoding", "UTF-8", "-d", str(temp / "classes"),
                        *java_files], check=True, timeout=60)
        subprocess.run([str(java), "-XX:ActiveProcessorCount=1", "-XX:+UseSerialGC",
                        "-Xms16m", "-Xmx96m", "-cp", str(temp / "classes"),
                        "org.telegram.messenger.ForwardingRegression",
                        *(["entry-bridges"] if args.entry_bridges_only else [])], check=True, timeout=30)


if __name__ == "__main__":
    main()
