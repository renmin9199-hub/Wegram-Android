#!/usr/bin/env python3
"""Runs real notification identity/receiver Java code against small host-side Android stubs.

This exercises login routing and delayed callbacks; it does not emulate Android's
NotificationManager, PendingIntent matching, SQLite, Telegram networking or push delivery.
"""
import argparse
import os
from pathlib import Path
import shutil
import subprocess
import tempfile
import xml.etree.ElementTree as ET


def extract_block(source, prefix):
    start = source.index(prefix)
    opening = source.index('{', start)
    depth = 0
    for end in range(opening, len(source)):
        depth += (source[end] == '{') - (source[end] == '}')
        if depth == 0:
            return source[start:end + 1]
    raise AssertionError('Unclosed source block: ' + prefix)


def persistence_harness(source):
    """Execute the real session getter and the real logout invalidation block."""
    config = (source/'UserConfig.java').read_text(encoding='utf-8')
    session = extract_block((source/'LocalAccountSession.java').read_text(encoding='utf-8'), 'record LocalAccountSession(')
    topic_guard = extract_block((source.parent/'ui/LaunchActivity.java').read_text(encoding='utf-8'),
                                'private boolean canOpenNotificationTopic(')
    getter = extract_block(config, 'public String getNotificationSessionId()')
    selector = extract_block(config, 'public static void setSelectedAccount(int account)')
    logout = extract_block(config, 'public void clearConfig()')
    assert 'clearConfig(true, 0, null);' in logout, 'Normal logout must invoke the shared invalidation path'
    clear = extract_block(config, 'private boolean clearConfig(boolean clearSharedConfigWhenLast,')
    invalidation = extract_block(clear, 'synchronized (sync)')
    return '''package persistence;
import java.util.*;
class Preferences {
 static final Map<Integer,Map<String,String>> accounts=new HashMap<>();
 final Map<String,String> values; Preferences(int a){values=accounts.computeIfAbsent(a,k->new HashMap<>());}
 String getString(String k,String d){return values.getOrDefault(k,d);}
 boolean contains(String k){return values.containsKey(k);}
 int getInt(String k,int d){return values.containsKey(k)?Integer.parseInt(values.get(k)):d;}
 Preferences putInt(String k,int v){values.put(k,Integer.toString(v));return this;}
 Preferences edit(){return this;} Preferences clear(){values.clear();return this;}
 Preferences putString(String k,String v){values.put(k,v);return this;} boolean commit(){return true;} void apply(){}
}
class UserConfig {
 final Object sync=new Object(); String notificationSessionId; final Preferences prefs;
 long localDataSession=1; Object currentUser; long clientUserId;
 boolean wasActivated,accountStartupPending;
 static final int MAX_ACCOUNT_COUNT=30; static int selectedAccount;
 static final UserConfig[] instances=new UserConfig[MAX_ACCOUNT_COUNT];
 long getClientUserId(){return clientUserId;}
 long getLocalDataSession(long owner){return owner==clientUserId ? localDataSession : 0;}
 static UserConfig getInstance(int a){if(instances[a]==null)instances[a]=new UserConfig(a);return instances[a];}
 void loadConfig(boolean startAccount){selectedAccount=getPreferences().getInt("selectedAccount",0);}
 void markActivated(boolean active){} void resetSessionState(){}
 boolean matchesLoginSession(long owner, String session){throw new AssertionError("ordinary logout checked a deletion session");}
 boolean persistDeletedSlotPreferences(){throw new AssertionError("ordinary logout used a deletion write");}
 UserConfig(int a){prefs=new Preferences(a);} Preferences getPreferences(){return prefs;}
''' + getter + '\n' + selector + '\npublic void clearConfig(){invalidateAccount(true,0,null);}' + '''
 private boolean invalidateAccount(boolean clearSharedConfigWhenLast,long deletionOwner,String deletionSession){
''' + invalidation + ''' return true;}
}
class BackgroundConnectionPolicy { static void onSelectedAccountChanged(){} }
class WegramPrivateChatProtection { static void onForegroundAccountChanged(){} }
class AccountNotificationScope { static boolean all; static boolean isAllAccounts(){return all;} }
class NotificationsController {
 static int refreshes;
 static void refreshAccountNotificationScope(){
  if(Thread.holdsLock(UserConfig.getInstance(0).sync))throw new AssertionError("refresh under account lock");
  refreshes++;
 }
}
class SharedConfig { static boolean appLocked,isWaitingForPasscodeEnter; }
class AndroidUtilities { static boolean needShowPasscode(boolean reset){return false;} }
''' + session + '''
public class SessionPersistenceHarness {
 int currentAccount=29; Object actionBarLayout=new Object();
 boolean isFinishing(){return false;} boolean isDestroyed(){return false;}
''' + topic_guard + '''
 public static void main(String[] args){
  String[] identities=new String[UserConfig.MAX_ACCOUNT_COUNT];Set<String> unique=new HashSet<>();int checks=0;
  for(int a=0;a<identities.length;a++){
   UserConfig c=new UserConfig(a);identities[a]=c.getNotificationSessionId();unique.add(identities[a]);
   if(!identities[a].equals(c.getNotificationSessionId()))throw new AssertionError("unstable session");checks++;
   if(!identities[a].equals(new UserConfig(a).getNotificationSessionId()))throw new AssertionError("restart changed session");checks++;
  }
  if(unique.size()!=identities.length)throw new AssertionError("session collision");checks++;
  UserConfig middle=new UserConfig(5);middle.clearConfig();
  if(identities[5].equals(middle.getNotificationSessionId()))throw new AssertionError("logout did not rotate");checks++;
  if(!middle.getNotificationSessionId().equals(new UserConfig(5).getNotificationSessionId()))throw new AssertionError("rotation not persisted");checks++;
  for(int a=0;a<identities.length;a++)if(a!=5){
   if(!identities[a].equals(new UserConfig(a).getNotificationSessionId()))throw new AssertionError("another slot changed");checks++;
  }
  for(int a=0;a<identities.length;a++){
   UserConfig.setSelectedAccount(a);
   if(new UserConfig(0).getPreferences().getInt("selectedAccount",-1)!=a)throw new AssertionError("selection not persisted immediately");checks++;
   if(NotificationsController.refreshes!=a)throw new AssertionError("current-only scope missed a change");checks++;
  }
  for(int a:new int[]{-1,30}){
   boolean rejected=false;try{UserConfig.setSelectedAccount(a);}catch(IllegalArgumentException expected){rejected=true;}
   if(!rejected||new UserConfig(0).getPreferences().getInt("selectedAccount",-1)!=29)throw new AssertionError("invalid selection changed stored account");checks++;
  }
  UserConfig owner=UserConfig.getInstance(29);owner.clientUserId=9900000001L;
  LocalAccountSession session=LocalAccountSession.capture(29);
  var launch=new SessionPersistenceHarness();
  if(!launch.canOpenNotificationTopic(session))throw new AssertionError("current topic blocked");checks++;
  SharedConfig.appLocked=true;
  if(launch.canOpenNotificationTopic(session))throw new AssertionError("topic opened behind passcode");checks++;
  SharedConfig.appLocked=false;AccountNotificationScope.all=true;
  UserConfig.setSelectedAccount(1);
  if(NotificationsController.refreshes!=29 || launch.canOpenNotificationTopic(session))throw new AssertionError("topic followed account switch");checks++;
  UserConfig.setSelectedAccount(29);owner.localDataSession++;
  if(launch.canOpenNotificationTopic(session))throw new AssertionError("topic survived same-user relogin");checks++;
  owner.clientUserId++;
  if(launch.canOpenNotificationTopic(session))throw new AssertionError("topic survived slot reuse");checks++;
  System.out.println("PASS "+checks+" assertions: 30 persisted sessions, logout rotation, selected account and scope refresh, delayed forum notification routing (preferences stubbed).");
 }
}'''

def verify_open_chat_wiring(root):
    android = '{http://schemas.android.com/apk/res/android}'
    main = root / 'TMessagesProj/src/main'
    manifest = ET.parse(main / 'AndroidManifest.xml')
    app = manifest.getroot().find('application')
    services = {service.get(android + 'name'): service.get(android + 'exported') for service in app.findall('service')}
    for service in ('.BringAppForegroundService', '.VideoEncodingService',
                    'org.telegram.ui.Stories.recorder.StoryUploadingService', '.ImportingService',
                    '.LocationSharingService', '.MusicPlayerService'):
        assert services[service] == 'false', service
    assert services['.MusicBrowserService'] == 'true'
    for receiver in ('OpenChatReceiver', 'OpenAttachedMenuBotReceiver'):
        shortcut = next(activity for activity in app.findall('activity')
                        if activity.get(android + 'name') == f'org.telegram.messenger.{receiver}')
        assert shortcut.get(android + 'exported') == '@bool/legacy_chat_shortcut_exported'
    for qualified, value in (('values', 'true'), ('values-v26', 'false')):
        resource = ET.parse(main / 'res' / qualified / 'wegram_shortcut_access.xml')
        assert resource.getroot().find("bool[@name='legacy_chat_shortcut_exported']").text == value
    java = main / 'java/org/telegram'
    launcher = (java / 'ui/LaunchActivity.java').read_text(encoding='utf-8')
    open_intent = extract_block(launcher, 'private boolean handleIntent(Intent intent, boolean isNew, boolean restore, boolean fromPassword, Browser.Progress')
    assert open_intent.index('NotificationAccountIdentity.isCurrent(intent, requestedAccount)') < open_intent.index('switchToAccount')
    assert 'trustedAccount ? requestedAccount : fallbackAccount' in open_intent
    assert open_intent.index('if (passcodeRequired)') < open_intent.index('if (!passcodeRequired)')
    assert open_intent.index('if (!passcodeRequired)') < open_intent.index('switchToAccount')
    assert 'final boolean sharing = Intent.ACTION_SEND.equals(intent.getAction());' in open_intent
    assert 'final boolean trustedAccount = !sharing &&' in open_intent
    assert 'if (!sharing && !trustedAccount &&' in open_intent
    locked = extract_block(open_intent, 'if (passcodeRequired)')
    assert locked.index('passcodeSaveIntent = intent;') < locked.index('return false;')
    resolve = 'dialogId = resolveDirectShareDialog(intent, currentAccount);'
    assert open_intent.index(locked) < open_intent.index(resolve) < open_intent.index('openDialogsToSend(false)')
    assert 'openDialogsToSend(false)' in extract_block(open_intent[open_intent.index(resolve):], 'if (dialogId == 0)')
    publisher = extract_block((java / 'messenger/MediaDataController.java').read_text(encoding='utf-8'),
                              'public void buildShortcuts()')
    for extra in ('NotificationAccountIdentity.attach(shortcutIntent, currentAccount)',
                  'shortcutIntent.putExtra("dialogId", peerId)', 'shortcutIntent.putExtra("hash", SharedConfig.directShareHash)'):
        assert publisher.index(extra) < publisher.index('.setIntent(shortcutIntent)')
    for handler in ('GiftInfoBottomSheet.handleIntent', 'GiftRecipientSheet.handleIntent', 'AndroidUtilities.handleProxyIntent'):
        assert open_intent.index('switchToAccount') < open_intent.index(handler)
    assert 'OpenChatReceiver.isOpenChatAction(intent)' in open_intent
    topic = open_intent[open_intent.index('final LocalAccountSession topicSession = '):]
    assert topic.index('.loadTopic(') < topic.index('if (!canOpenNotificationTopic(topicSession)) return;') < topic.index('ForumUtilities.applyTopic(')
    assert open_intent.index('OpenAttachedMenuBotReceiver.getShortcutBotId') < open_intent.index('switchToAccount')
    attached = extract_block(launcher, 'private void processAttachedMenuBotFromShortcut(')
    assert 'MessagesStorage.getInstance(account)' in attached and 'controller.openApp(destination, bot,' in attached
    assert attached.count('canOpenAttachedBotShortcut(shortcut, account)') == 3
    for widget in ('ChatsWidgetProvider', 'ContactsWidgetProvider', 'FeedWidgetProvider'):
        update = (java / f'messenger/{widget}.java').read_text(encoding='utf-8')
        assert update.index('NotificationAccountIdentity.attach(intent, widgetAccount)') < update.index('PendingIntent.getActivity')
    print('PASS manifest and routing: internal services private, native media browser public, shortcut export by API, qualified widget/launch identity.')


def private_message_entry(source):
    """Run the notification identity/passcode gate and user-ID route with host UI doubles."""
    launch = (source.parent/'ui/LaunchActivity.java').read_text(encoding='utf-8')
    handle = extract_block(launch, 'private boolean handleIntent(Intent intent, boolean isNew, boolean restore, boolean fromPassword, Browser.Progress')
    switch = extract_block(handle, 'if (!passcodeRequired)')
    gate = handle[handle.index('final int requestedAccount ='):handle.index(switch)] + switch
    direct = extract_block(handle, 'if (OpenChatReceiver.isOpenChatAction(intent))')
    route = extract_block(direct[direct.index('push_chat_id = chatId;', direct.index('push_story_dids =')):],
                          'if (userId != 0)')
    assert 'long userId = intent.getLongExtra("userId", 0);' in direct
    assert 'args.putLong("user_id", push_user_id);' in handle
    assert 'handleIntent(passcodeSaveIntent, passcodeSaveIntentIsNew, passcodeSaveIntentIsRestore, true,' in launch
    nc = (source/'NotificationsController.java').read_text(encoding='utf-8')
    extra = nc[nc.index('private void showExtraNotifications('):]
    publish = extra[extra.index('intent.setAction("com.tmessages.openchat"'):extra.index('PendingIntent contentIntent = PendingIntent.getActivity(')]
    put = extract_block(publish[publish.index('} else if (DialogObject.isEncryptedDialog(dialogId))'):],
                        'if (DialogObject.isUserDialog(dialogId))')
    attach = 'NotificationAccountIdentity.attach(intent, currentAccount);'
    assert publish.index(attach) > publish.index(put)
    assert 'dialogPreviewEnabled' not in publish and 'EnablePreviewAll' not in publish
    assert 'PendingIntent.FLAG_IMMUTABLE | PendingIntent.FLAG_ONE_SHOT' in extra
    return (PRIVATE_MESSAGE_ROUTE.replace('@PUT_USER@', put).replace('@ATTACH@', attach)
            .replace('@GATE@', gate).replace('@ROUTE@', route))


PRIVATE_MESSAGE_ROUTE = """
 static final class LaunchProbe {
  int currentAccount;
  long destination;
  boolean passcodeSaveIntentIsNew, passcodeSaveIntentIsRestore, voipLaunchedInBackground;
  Intent passcodeSaveIntent;
  static final class NotificationCenter {
   static int closeChats;
   static NotificationCenter getInstance(int slot){check(slot==UserConfig.selectedAccount,"close chats on destination account");return new NotificationCenter();}
   void postNotificationName(int id){}
  }
  void showPasscodeActivity(boolean a,boolean b,int c,int d,Object e,Object f){}
  void switchToAccount(int slot,boolean removeAll){currentAccount=UserConfig.selectedAccount=slot;}
  static Intent produce(int currentAccount,long dialogId){
   Intent intent=new Intent().setAction("com.tmessages.openchat.testing");
   @PUT_USER@
   @ATTACH@
   return intent;
  }
  boolean open(Intent intent,boolean fromPassword,boolean isNew){
   boolean restore=false;
   @GATE@
   long userId=intent.getLongExtra("userId",0),push_user_id=0;
   @ROUTE@
   destination=push_user_id;
   return destination>0;
  }
 }
 static void verifyPrivateNotification(){
  long peer=5_000_000_053L;
  for(boolean background:new boolean[]{false,true}){
   ApplicationLoader.mainInterfacePaused=background;
   for(int target:new int[]{0,6,9}){
    for(int origin:new int[]{target,2}){
     UserConfig.selectedAccount=origin;
     LaunchProbe probe=new LaunchProbe();probe.currentAccount=origin;
     Intent intent=LaunchProbe.produce(target,peer);
     check(probe.open(intent,false,!background)&&probe.currentAccount==target&&probe.destination==peer,"direct private notification");
     UserConfig.selectedAccount=origin;
     probe=new LaunchProbe();probe.currentAccount=origin;
     SharedConfig.isWaitingForPasscodeEnter=true;
     check(!probe.open(intent,false,!background)&&probe.passcodeSaveIntent==intent&&probe.destination==0
       &&UserConfig.selectedAccount==origin,"no routing before passcode");
     SharedConfig.isWaitingForPasscodeEnter=false;
     check(probe.open(probe.passcodeSaveIntent,true,probe.passcodeSaveIntentIsNew)
       &&probe.currentAccount==target&&probe.destination==peer,"resume to original user and slot");
    }
   }
  }
  ApplicationLoader.mainInterfacePaused=false;
  UserConfig.selectedAccount=2;
  UserConfig target=UserConfig.getInstance(6);
  LaunchProbe probe=new LaunchProbe();probe.currentAccount=2;
  Intent old=LaunchProbe.produce(6,peer);
  SharedConfig.isWaitingForPasscodeEnter=true;
  check(!probe.open(old,false,true)&&probe.passcodeSaveIntent==old,"defer old intent");
  SharedConfig.isWaitingForPasscodeEnter=false;
  target.session+="-new-login";
  check(!probe.open(probe.passcodeSaveIntent,true,true)&&probe.destination==0&&probe.currentAccount==2,
       "old private notification after same-user login");
  Intent prior=LaunchProbe.produce(6,peer);
  target.userId++;
  check(!probe.open(prior,false,true)&&probe.destination==0&&probe.currentAccount==2,"replaced owner");
  check(!probe.open(new Intent().setAction("com.tmessages.openchat.testing").putExtra("userId",peer),false,true)
       &&probe.currentAccount==2,"unbound openchat must not use selected account");
  System.out.println("PASS private notification route and passcode replay (host Intent, UI and app-state doubles).");
 }
"""


STUBS = {
    'android/content/Intent.java': '''package android.content;
public class Intent {
 private final java.util.Map<String,Object> extras = new java.util.HashMap<>();
 public static final String ACTION_SEND="android.intent.action.SEND";
 public int getFlags(){return 0;}
 public static final String CATEGORY_BROWSABLE="android.intent.category.BROWSABLE";
 private String category;
 public Intent addCategory(String value){category=value;return this;}
 public boolean hasCategory(String value){return value.equals(category);}
 private String action;
 public Intent(){}
 public Intent(Context context, Class<?> type){}
 public Intent setAction(String value){action=value;return this;}
 public String getAction(){return action;}
 public Intent putExtra(String key, Object value) { extras.put(key,value); return this; }
 public boolean hasExtra(String key) { return extras.containsKey(key); }
 public int getIntExtra(String key,int value) { Object o=extras.get(key);return o instanceof Integer?(Integer)o:value; }
 public long getLongExtra(String key,long value) { Object o=extras.get(key);return o instanceof Long?(Long)o:value; }
 public String getStringExtra(String key) { return (String)extras.get(key); }
 public byte[] getByteArrayExtra(String key) { return (byte[])extras.get(key); }
 public int[] getIntArrayExtra(String key) { return (int[])extras.get(key); }
 public Object get(String key) { return extras.get(key); }
}''',
    'android/content/Context.java': 'package android.content; public class Context {}',
    'android/app/Activity.java': '''package android.app;
public class Activity extends android.content.Context {
 public android.content.Intent input, launched;
 public boolean finished;
 public android.content.Intent getIntent(){return input;}
 protected void onCreate(android.os.Bundle saved){}
 public void startActivity(android.content.Intent target){launched=target;}
 public void finish(){finished=true;}
}''',
    'android/os/Build.java': '''package android.os; public class Build {
 public static class VERSION { public static int SDK_INT=25; }
 public static class VERSION_CODES { public static final int O=26; }
}''',
    'android/content/BroadcastReceiver.java': 'package android.content; public abstract class BroadcastReceiver { public abstract void onReceive(Context c,Intent i); }',
    'android/app/IntentService.java': 'package android.app; public abstract class IntentService { public IntentService(String s){} protected abstract void onHandleIntent(android.content.Intent i); }',
    'android/os/Bundle.java': '''package android.os; public class Bundle {
 public CharSequence text; public CharSequence getCharSequence(String key) { return text; }
}''',
    'android/text/TextUtils.java': 'package android.text; public class TextUtils { public static boolean isEmpty(CharSequence s){return s==null||s.length()==0;} }',
    'androidx/core/app/RemoteInput.java': 'package androidx.core.app; public class RemoteInput { public static android.os.Bundle getResultsFromIntent(android.content.Intent i){return (android.os.Bundle)i.get("remote");} }',
    'org/telegram/ui/LaunchActivity.java': 'package org.telegram.ui; public class LaunchActivity {}',
    'org/telegram/tgnet/TLRPC.java': '''package org.telegram.tgnet; public class TLRPC {
 public static class User {} public static class Chat {}
 public static class TL_message { public String message; public int id; public Object peer_id; public TL_messageActionTopicCreate action; }
 public static class TL_messageActionTopicCreate { public String title; }
}''',
    'org/telegram/messenger/Stubs.java': '''package org.telegram.messenger;
import java.util.*; import org.telegram.tgnet.TLRPC;
class UserConfig {
 static final int MAX_ACCOUNT_COUNT=10; static int selectedAccount=0;
 static final UserConfig[] accounts=new UserConfig[10];
 static {for(int i=0;i<10;i++)accounts[i]=new UserConfig(i);}
 boolean active=true; long userId; String session;
 void saveConfig(boolean ignored){}
 UserConfig(int a){userId=10000L+a;session="session-"+a;}
 static UserConfig getInstance(int a){return accounts[a];}
 static UserConfig getAccountForDisplay(int a){return accounts[a];}
 static int[] getActivatedAccounts(){return java.util.stream.IntStream.range(0,accounts.length).filter(a->accounts[a].active).toArray();}
 static boolean isValidAccount(int a){return a>=0&&a<10&&accounts[a].active;}
 boolean isClientActivated(){return active;} long getClientUserId(){return userId;} String getNotificationSessionId(){return session;}
 long getLocalDataSession(long owner){return active&&owner==userId?1:0;}
}
class ApplicationLoader { static boolean mainInterfacePaused; static final Object applicationContext=new Object(); static void postInitApplication(){} }
class SharedConfig { static boolean isWaitingForPasscodeEnter; static boolean directShare=true; static String directShareHash="device-hash"; }
class ShortcutInfoCompat {
 final String id; final android.content.Intent intent;
 ShortcutInfoCompat(String id,android.content.Intent intent){this.id=id;this.intent=intent;}
 String getId(){return id;} android.content.Intent getIntent(){return intent;}
}
class ShortcutManagerCompat {
 static final String EXTRA_SHORTCUT_ID="android.intent.extra.shortcut.ID";
 static List<ShortcutInfoCompat> shortcuts=new ArrayList<>();
 static List<ShortcutInfoCompat> getDynamicShortcuts(Object context){return shortcuts;}
}
class FileLog { static void e(Throwable error){} }
class Queue { final ArrayDeque<Runnable> tasks=new ArrayDeque<>(); void postRunnable(Runnable r){tasks.add(r);} void drain(){while(!tasks.isEmpty())tasks.remove().run();} }
class AndroidUtilities { static boolean needShowPasscode(boolean b){return false;} static Queue ui=new Queue(); static void runOnUIThread(Runnable r){ui.postRunnable(r);} }
class Utilities { static Queue globalQueue=new Queue(); }
class DialogObject { static boolean isUserDialog(long d){return d>0;} static boolean isChatDialog(long d){return d<0;} }
class AccountInstance {
 final int account; final MessagesController mc; final MessagesStorage storage=new MessagesStorage(); final SendMessagesHelper sender;
 static final AccountInstance[] all=new AccountInstance[10];
 static {for(int i=0;i<10;i++)all[i]=new AccountInstance(i);}
 AccountInstance(int a){account=a;mc=new MessagesController(a);sender=new SendMessagesHelper(a);}
 static AccountInstance getInstance(int a){return all[a];} int getCurrentAccount(){return account;}
 MessagesController getMessagesController(){return mc;} MessagesStorage getMessagesStorage(){return storage;}
 SendMessagesHelper getSendMessagesHelper(){return sender;}
}
class MessagesController {
 final int account; boolean cached=true; int reads,reactions,puts;
 MessagesController(int a){account=a;} static MessagesController getInstance(int a){return AccountInstance.getInstance(a).mc;}
 TLRPC.User getUser(long id){return cached?new TLRPC.User():null;} TLRPC.Chat getChat(long id){return cached?new TLRPC.Chat():null;}
 void putUser(TLRPC.User u,boolean b){puts++;} void putChat(TLRPC.Chat c,boolean b){puts++;}
 Object getPeer(long d){return new Object();}
 void markDialogAsRead(long d,int m,int n,int z,boolean b,long topic,int x,boolean y,int q){reads++;}
 void markReactionsAsRead(long d,int topic){reactions++;}
}
class MessagesStorage {
 TLRPC.User getUserSync(long id){return new TLRPC.User();} TLRPC.Chat getChatSync(long id){return new TLRPC.Chat();}
 void markVoiceMessageContentAsRead(long id,ArrayList<Integer> ids){}
}
class MessageObject { MessageObject(int a,TLRPC.TL_message m,boolean b,boolean c){} }
class SendMessagesHelper {
 final int account; int sends,callbacks; SendMessagesHelper(int a){account=a;}
 static SendMessagesHelper getInstance(int a){return AccountInstance.getInstance(a).sender;}
 void sendMessage(SendMessageParams p){sends++;} void sendNotificationCallback(long did,int mid,byte[] data){callbacks++;}
 static class SendMessageParams { static SendMessageParams of(Object... args){return new SendMessageParams();} }
}
class NotificationsController {
 static final String EXTRA_VOICE_REPLY="voice"; int repeats;
 static final NotificationsController[] all=new NotificationsController[10];
 static {for(int i=0;i<10;i++)all[i]=new NotificationsController();}
 static NotificationsController getInstance(int a){return all[a];} void repeatNotificationMaybe(){repeats++;}
}
''',
    'org/telegram/messenger/NotificationIdentityHarness.java': '''package org.telegram.messenger;
import android.content.Intent; import android.os.Bundle;
public class NotificationIdentityHarness {
 static int assertions;
 static void check(boolean b,String msg){assertions++;if(!b)throw new AssertionError(msg);}
 static Intent notification(int a){Intent i=new Intent();NotificationAccountIdentity.attach(i,a);return i;}
 /* PRIVATE_MESSAGE_ENTRY */
 /* DIRECT_SHARE_RESOLVER */
 static void verifyDirectShare(){
  UserConfig.selectedAccount=8;
  UserConfig owner=UserConfig.getInstance(8);
  final long did=-5000000033L;
  final String key="did3_"+did;
  final String hash=SharedConfig.directShareHash;
  Intent share=new Intent().putExtra(ShortcutManagerCompat.EXTRA_SHORTCUT_ID,key);
  Intent target=notification(8).putExtra("dialogId",did).putExtra("hash",hash);
  Intent unsigned=new Intent().putExtra("dialogId",did).putExtra("hash",hash);
  check(resolveDirectShareDialog(share,8)==0,"removed shortcut opens picker");
  ShortcutManagerCompat.shortcuts.add(new ShortcutInfoCompat(key,unsigned));
  check(resolveDirectShareDialog(share,8)==0,"hash alone cannot identify a published login");
  check(resolveDirectShareDialog(unsigned,8)==0,"hash alone cannot identify a direct target");
  ShortcutManagerCompat.shortcuts.set(0,new ShortcutInfoCompat(key,target));
  check(resolveDirectShareDialog(share,8)==did,"current login can use a chooser shortcut ID");
  check(resolveDirectShareDialog(target,8)==did,"current login can use inline target extras");
  UserConfig.selectedAccount=9;
  check(resolveDirectShareDialog(share,9)==0,"cached shortcut from another account opens picker");
  check(resolveDirectShareDialog(target,9)==0,"inline target from another account opens picker");
  check(resolveDirectShareDialog(share,8)==0,"outdated activity account opens picker");
  UserConfig.selectedAccount=8;
  String original=owner.session;
  owner.session="new-login";
  check(resolveDirectShareDialog(share,8)==0,"same owner re-login opens picker");
  check(resolveDirectShareDialog(target,8)==0,"stale inline target opens picker");
  owner.session=original;
  owner.userId++;
  check(resolveDirectShareDialog(share,8)==0,"reused slot opens picker");
  owner.userId--;
  SharedConfig.directShareHash="rotated";
  check(resolveDirectShareDialog(share,8)==0,"mismatched hash opens picker");
  SharedConfig.directShareHash=null;
  check(resolveDirectShareDialog(share,8)==0,"missing hash opens picker");
  SharedConfig.directShareHash=hash;
  SharedConfig.directShare=false;
  check(resolveDirectShareDialog(share,8)==0,"disabled direct share opens picker");
  SharedConfig.directShare=true;
  check(resolveDirectShareDialog(share.addCategory(Intent.CATEGORY_BROWSABLE),8)==0,"browsable share opens picker");
 }
 static Intent message(int a,long did){
  Intent i=notification(a).putExtra("dialog_id",did).putExtra("max_id",42).putExtra("mid",42).putExtra("did",did);
  Bundle reply=new Bundle();reply.text="hello";return i.putExtra("remote",reply);
 }
 static void drain(){Utilities.globalQueue.drain();AndroidUtilities.ui.drain();}
 static Intent shortcut(int account){return new Intent().setAction("com.tmessages.openchat.test")
     .putExtra("currentAccount",account).putExtra("userId",20000001L);}
 static Intent dispatchShortcut(Intent input){
  OpenChatReceiver receiver=new OpenChatReceiver();
  receiver.input=input;
  receiver.onCreate(null);
  check(receiver.finished,"shortcut activity finishes on every outcome");
  return receiver.launched;
 }
 static void verifyShortcuts(){
  android.os.Build.VERSION.SDK_INT=25;
  Intent legacy=shortcut(8);
  check(dispatchShortcut(legacy)==null,"legacy shortcut requires publisher proof");
  check(OpenChatReceiver.attachLegacyShortcutProof(legacy,8),"publisher can create legacy shortcut proof");
  Intent launch=dispatchShortcut(legacy.putExtra("unusedUiState",1));
  check(launch!=null&&NotificationAccountIdentity.isCurrent(launch,8),"legitimate legacy shortcut reaches its account");
  check(launch.getLongExtra("userId",0)==20000001L&&!launch.hasExtra("unusedUiState"),"only validated destination extras forwarded");
  String session=UserConfig.getInstance(8).session;
  UserConfig.getInstance(8).session="same-account-relogin";
  check(dispatchShortcut(legacy)==null,"legacy proof expires on login rotation");
  UserConfig.getInstance(8).session=session;
  Intent modern=shortcut(8);
  NotificationAccountIdentity.attach(modern,8);
  check(dispatchShortcut(modern)!=null,"authenticated launcher shortcut works on older versions");
  android.os.Build.VERSION.SDK_INT=34;
  check(dispatchShortcut(shortcut(8))!=null,"old publisher-owned shortcut works through the private activity");
  UserConfig.getInstance(8).session="modern-relogin";
  check(dispatchShortcut(modern)==null,"authenticated modern shortcut rejects stale login");
  UserConfig.getInstance(8).session=session;
 }
 static Intent attachedBotShortcut(int account, long bot){
  return new Intent().setAction(OpenAttachedMenuBotReceiver.ACTION+bot).putExtra("currentAccount",account).putExtra("botId",bot);
 }
 static Intent dispatchBotShortcut(Intent input){
  OpenAttachedMenuBotReceiver receiver=new OpenAttachedMenuBotReceiver();
  receiver.input=input;
  receiver.onCreate(null);
  check(receiver.finished,"attached bot activity always finishes");
  return receiver.launched;
 }
 static void verifyAttachedBotShortcuts(){
  long bot=70000009L;
  Intent legacy=attachedBotShortcut(8,bot);
  android.os.Build.VERSION.SDK_INT=25;
  check(dispatchBotShortcut(legacy)==null,"legacy attached bot shortcut requires publisher proof");
  check(OpenAttachedMenuBotReceiver.attachLegacyShortcutProof(legacy,8),"publisher signs legacy attached bot target");
  Intent launch=dispatchBotShortcut(legacy.putExtra("unusedUiState",1));
  check(launch!=null&&NotificationAccountIdentity.isCurrent(launch,8),"verified legacy attached bot opens its owning account");
  check(OpenAttachedMenuBotReceiver.getShortcutBotId(launch)==bot&&!launch.hasExtra("unusedUiState"),"only validated bot forwarded");
  String session=UserConfig.getInstance(8).session;
  UserConfig.getInstance(8).session="new-legacy-bot-session";
  check(dispatchBotShortcut(legacy)==null,"rotation invalidates legacy bot authorization");
  UserConfig.getInstance(8).session=session;
  Intent modern=attachedBotShortcut(8,bot);
  NotificationAccountIdentity.attach(modern,8);
  check(dispatchBotShortcut(modern)!=null,"modern bot shortcut recognizes current login");
  android.os.Build.VERSION.SDK_INT=34;
  check(dispatchBotShortcut(attachedBotShortcut(8,bot))!=null,"old Android 8+ pin launches through private publisher");
  check(dispatchBotShortcut(attachedBotShortcut(8,0))==null,"nonpositive bot destination rejected");
  Intent mismatch=attachedBotShortcut(8,bot).putExtra("botId",bot+1L);
  check(dispatchBotShortcut(mismatch)==null,"canonical shortcut action must match destination");
  UserConfig.getInstance(8).session="new-modern-bot-session";
  check(dispatchBotShortcut(modern)==null,"modern bot shortcut rejects stale login");
  UserConfig.getInstance(8).session=session;
 }
 public static void main(String[] args){
  Intent[] actions=new Intent[10]; java.util.Set<String> keys=new java.util.HashSet<>();
  for(int a=0;a<10;a++){
   actions[a]=message(a,-123456L);keys.add(NotificationAccountIdentity.sessionKey(a));
   for(int b=0;b<10;b++) check(NotificationAccountIdentity.isCurrent(actions[a],b)==(a==b),"slot identity "+a+"/"+b);
  }
  check(keys.size()==10,"ten independent sessions");
  // Every high slot receives the same channel action while another slot is selected.
  UserConfig.selectedAccount=0;
  for(int a=5;a<10;a++){
   new WearReplyReceiver().onReceive(null,actions[a]);
   new AutoMessageHeardReceiver().onReceive(null,actions[a]);
   new NotificationCallbackReceiver().onReceive(null,actions[a]);
   check(SendMessagesHelper.getInstance(a).sends==1,"reply slot "+a);
   check(SendMessagesHelper.getInstance(a).callbacks==1,"callback slot "+a);
   check(MessagesController.getInstance(a).reads==2,"read slot "+a);
  }
  check(SendMessagesHelper.getInstance(0).sends==0,"selected account untouched");
  // Logout and reuse the middle slot. Existing notifications must stay invalid.
  UserConfig middle=UserConfig.getInstance(6);middle.active=false;
  check(!NotificationAccountIdentity.isCurrent(actions[6],6),"logged-out slot rejected");
  middle.active=true;middle.userId=20006L;middle.session="replacement-6";
  new WearReplyReceiver().onReceive(null,actions[6]);new NotificationCallbackReceiver().onReceive(null,actions[6]);
  check(SendMessagesHelper.getInstance(6).sends==1,"old reply cannot send as replacement");
  check(SendMessagesHelper.getInstance(6).callbacks==1,"old callback cannot act as replacement");
  check(NotificationAccountIdentity.isCurrent(actions[9],9),"other slot unaffected");
  // Same user can log back in within the same second; generation still rejects the old action.
  UserConfig last=UserConfig.getInstance(9);last.session="relogin-9";
  check(!NotificationAccountIdentity.isCurrent(actions[9],9),"same-user relogin rejected");
  check(NotificationAccountIdentity.isStale(actions[9]),"stale activity navigation rejected");
  Intent fresh=message(9,-123456L);
  check(NotificationAccountIdentity.isCurrent(fresh,9),"fresh relogin accepted");
  check(!NotificationAccountIdentity.isStale(new Intent()),"ordinary deep links unchanged");
  check(!NotificationAccountIdentity.isCurrent(new Intent(),0),"unscoped action rejected");
  check(!NotificationAccountIdentity.isCurrent(fresh,-1)&&!NotificationAccountIdentity.isCurrent(fresh,10),"bounds rejected");
  // Fetching a missing peer is asynchronous: log out after the initial check, before delivery.
  for(long did:new long[]{123456L,-123456L}){
   MessagesController mc=MessagesController.getInstance(8);mc.cached=false;
   int sent=SendMessagesHelper.getInstance(8).sends,read=mc.reads,puts=mc.puts;
   Intent delayed=message(8,did);
   new WearReplyReceiver().onReceive(null,delayed);new AutoMessageHeardReceiver().onReceive(null,delayed);
   UserConfig.getInstance(8).session+="-logout";drain();
   check(SendMessagesHelper.getInstance(8).sends==sent,"late reply rejected "+did);
   check(mc.reads==read&&mc.puts==puts,"late read/peer mutation rejected "+did);
  }
  Intent repeat=notification(7);new NotificationRepeat().onHandleIntent(repeat);
  UserConfig.getInstance(7).session="replacement-7";drain();
  check(NotificationsController.getInstance(7).repeats==0,"late repeat rejected");
  new WearReplyReceiver().onReceive(null,null);new AutoMessageHeardReceiver().onReceive(null,null);
  for(int a=0;a<10;a++){
   UserConfig config=UserConfig.getInstance(a);config.userId=5000000000L+a;config.active=true;
   check(PushAccountRouter.findAccount(Long.toString(config.userId))==a,"64-bit string push ID slot "+a);
   check(PushAccountRouter.findAccount(config.userId)==a,"64-bit numeric push ID slot "+a);
  }
  check(PushAccountRouter.parseUserId(123)==123,"integer JSON value");
  check(PushAccountRouter.parseUserId("9223372036854775807")==Long.MAX_VALUE,"maximum long");
  for(Object invalid:new Object[]{null,new Object(),true,1.0,0,-1,-1L,"","0","-1","+12"," 12","12 ","1e4","1.0","id5000000009","5000000009x","9223372036854775808","999999999999999999999999999999999999999999999999","１２"}){
   check(PushAccountRouter.parseUserId(invalid)==0,"invalid push ID rejected: "+invalid);
   check(PushAccountRouter.findAccount(invalid)==-1,"invalid push ID has no selected-account fallback: "+invalid);
  }
  UserConfig.getInstance(5).active=false;
  check(PushAccountRouter.findAccount("5000000005")==-1,"logged-out push ID rejected");
  check(PushAccountRouter.findAccount("6000000000")==-1,"unknown push ID rejected");
  UserConfig pushOwner=UserConfig.getInstance(9);String pushSession=pushOwner.session;
  check(PushAccountRouter.isCurrent(9,pushOwner.userId,pushSession),"current push session accepted");
  pushOwner.session="new-push-session";
  check(!PushAccountRouter.isCurrent(9,pushOwner.userId,pushSession),"queued session-revoke from old login rejected");
  check(!PushAccountRouter.isCurrent(9,123L,pushOwner.session),"replacement push user rejected");
  check(!PushAccountRouter.isCurrent(5,5000000005L,UserConfig.getInstance(5).session),"inactive push session rejected");
  verifyShortcuts();
  verifyAttachedBotShortcuts();
  verifyDirectShare();
  verifyPrivateNotification();
  System.out.println("PASS direct share: current login and hash required for shortcut IDs and inline targets.");
  System.out.println("PASS "+assertions+" assertions: ten slot identities, high-slot reply/read/callback routing, logout/reuse, same-user relogin, stale navigation, delayed reply/read/repeat rejection, strict 64-bit push account parsing/routing.");
 }
}'''
}

def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--javac', default='javac')
    parser.add_argument('--java', default='java')
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    verify_open_chat_wiring(root)
    source = root / 'TMessagesProj/src/main/java/org/telegram/messenger'
    resolver = extract_block((source.parent / 'ui/LaunchActivity.java').read_text(encoding='utf-8'),
                             'private static long resolveDirectShareDialog(')
    private_entry = private_message_entry(source)
    with tempfile.TemporaryDirectory(prefix='notification-identity-') as temp:
        folder = Path(temp)
        for name, text in STUBS.items():
            path = folder/name
            path.parent.mkdir(parents=True, exist_ok=True)
            text = text.replace('/* PRIVATE_MESSAGE_ENTRY */', private_entry)
            path.write_text(text.replace('/* DIRECT_SHARE_RESOLVER */', resolver), encoding='utf-8')
        persistence = folder/'persistence/SessionPersistenceHarness.java'
        persistence.parent.mkdir()
        persistence.write_text(persistence_harness(source), encoding='utf-8')
        for name in ('NotificationAccountIdentity', 'OpenChatReceiver', 'OpenAttachedMenuBotReceiver', 'WearReplyReceiver',
                     'AutoMessageHeardReceiver', 'NotificationCallbackReceiver', 'NotificationRepeat', 'PushAccountRouter'):
            shutil.copyfile(source/(name+'.java'), folder/'org/telegram/messenger'/(name+'.java'))
        files = [str(p) for p in folder.rglob('*.java')]
        subprocess.run([args.javac, '-encoding', 'UTF-8', '-d', str(folder/'classes'), *files], check=True, timeout=120)
        # Sandboxed Windows JDKs can fall back to the slow threaded seed generator.
        # Feed only this host-test JVM an OS-generated temporary entropy source.
        entropy = folder/'test-jvm-entropy.bin'
        entropy.write_bytes(os.urandom(1024))
        command = [args.java, '-Djava.security.egd=' + entropy.as_uri(), '-cp', str(folder/'classes')]
        subprocess.run([*command, 'org.telegram.messenger.NotificationIdentityHarness'], check=True, timeout=60)
        subprocess.run([*command, 'persistence.SessionPersistenceHarness'], check=True, timeout=60)
    print('Limits: Android APIs/controllers are stubs; no Android PendingIntent, notification display, database, network or real-account validation.')

if __name__ == '__main__':
    main()
