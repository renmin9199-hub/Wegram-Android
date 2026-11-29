#!/usr/bin/env python3
"""Compile the production foreground service against Android test doubles and test lifecycle behavior.

Usage: python test_notifications_service.py --jdk PATH_TO_JDK
This tests Java behavior and API branches, not a device or the full Android build.
"""
from pathlib import Path
import argparse
import subprocess
import tempfile

parser = argparse.ArgumentParser()
parser.add_argument('--jdk', type=Path, required=True)
args = parser.parse_args()
root = Path(__file__).resolve().parents[2]
files = {
'android/content/Context.java':'''package android.content; public class Context { public static final String NOTIFICATION_SERVICE="notification"; public Object getSystemService(String s){return android.app.Service.manager;} public String getString(int id){return "string"+id;} }''',
'android/content/Intent.java':'''package android.content; public class Intent { public static final String ACTION_MAIN="main", CATEGORY_LAUNCHER="launcher", ACTION_BOOT_COMPLETED="boot"; public static final int FLAG_ACTIVITY_NEW_TASK=1,FLAG_ACTIVITY_CLEAR_TOP=2; public String action; public int flags; public Class<?> target; public Intent(){} public Intent(Context c,Class<?> target){this.target=target;} public Intent setAction(String v){action=v;return this;} public String getAction(){return action;} public Intent addCategory(String v){return this;} public Intent addFlags(int v){flags|=v;return this;} }''',
'android/content/BroadcastReceiver.java':'''package android.content; public abstract class BroadcastReceiver { public abstract void onReceive(Context c,Intent i); }''',
'android/os/IBinder.java':'''package android.os; public interface IBinder {}''',
'android/os/Build.java':'''package android.os; public class Build { public static class VERSION { public static int SDK_INT=34; } public static class VERSION_CODES { public static final int M=23,N=24,O=26; } }''',
'android/content/pm/ServiceInfo.java':'''package android.content.pm; public class ServiceInfo { public static final int FOREGROUND_SERVICE_TYPE_SPECIAL_USE=1073741824; }''',
'android/app/Notification.java':'''package android.app; public class Notification { public PendingIntent content; public int defaults,priority; public boolean ongoing,once,showWhen; public Object sound; public long[] vibration; }''',
'android/app/PendingIntent.java':'''package android.app; import android.content.*; public class PendingIntent { public static final int FLAG_UPDATE_CURRENT=4, FLAG_IMMUTABLE=8; public Intent intent; public int flags,id; public static PendingIntent getActivity(Context c,int id,Intent i,int flags){PendingIntent p=new PendingIntent();p.intent=i;p.flags=flags;p.id=id;return p;} }''',
'android/app/NotificationChannel.java':'''package android.app; public class NotificationChannel { public String id; public int importance; public Object sound; public boolean vibrate,lights,badge; public NotificationChannel(String id,CharSequence s,int imp){this.id=id;importance=imp;} public void setDescription(String s){} public void setSound(Object s,Object a){sound=s;} public void enableVibration(boolean b){vibrate=b;} public void enableLights(boolean b){lights=b;} public void setShowBadge(boolean b){badge=b;} }''',
'android/app/NotificationManager.java':'''package android.app; public class NotificationManager { public static final int IMPORTANCE_LOW=2; public NotificationChannel channel; public void createNotificationChannel(NotificationChannel c){channel=c;} }''',
'android/app/Service.java':'''package android.app; import android.content.*; import android.os.*; import org.telegram.messenger.ApplicationLoader; public class Service extends Context { public static final int START_STICKY=1,START_NOT_STICKY=2,STOP_FOREGROUND_REMOVE=1; public static NotificationManager manager=new NotificationManager(); public static boolean reject; public int promotionCount,type,id,stops,removals; public Notification notification; public void onCreate(){} public int onStartCommand(Intent i,int f,int s){return 0;} public IBinder onBind(Intent i){return null;} public void onDestroy(){} public void startForeground(int id,Notification n){if(reject)throw new SecurityException("denied");this.id=id;notification=n;promotionCount++;ApplicationLoader.events.add("foreground");} public void startForeground(int id,Notification n,int t){startForeground(id,n);type=t;} public void stopForeground(int f){removals++;} public void stopForeground(boolean b){removals++;} public void stopSelf(){stops++;} }''',
'androidx/core/app/NotificationCompat.java':'''package androidx.core.app; import android.app.*; import android.content.*; public class NotificationCompat { public static final String CATEGORY_SERVICE="service"; public static final int PRIORITY_LOW=-1,VISIBILITY_PUBLIC=1; public static class Builder { Notification n=new Notification(); public Builder(Context c,String id){} public Builder setSmallIcon(int i){return this;} public Builder setContentTitle(CharSequence s){return this;} public Builder setContentText(CharSequence s){return this;} public Builder setContentIntent(PendingIntent p){n.content=p;return this;} public Builder setCategory(String s){return this;} public Builder setPriority(int p){n.priority=p;return this;} public Builder setVisibility(int v){return this;} public Builder setOngoing(boolean b){n.ongoing=b;return this;} public Builder setOnlyAlertOnce(boolean b){n.once=b;return this;} public Builder setShowWhen(boolean b){n.showWhen=b;return this;} public Builder setDefaults(int d){n.defaults=d;return this;} public Builder setSound(Object s){n.sound=s;return this;} public Builder setVibrate(long[] v){n.vibration=v;return this;} public Notification build(){return n;} } }''',
'org/telegram/ui/LaunchActivity.java':'''package org.telegram.ui; public class LaunchActivity {}''',
'org/telegram/messenger/R.java':'''package org.telegram.messenger; public class R { public static class string { public static final int WegramBackgroundConnectionChannel=1,WegramBackgroundConnectionDescription=2,WegramBackgroundConnectionTitle=3,WegramBackgroundConnectionText=4; } public static class drawable { public static final int notification=1; } }''',
'org/telegram/messenger/FileLog.java':'''package org.telegram.messenger; public class FileLog { public static int failures; public static void e(String s,Throwable t){failures++;} }''',
'org/telegram/messenger/ApplicationLoader.java':'''package org.telegram.messenger; public class ApplicationLoader { public static java.util.List<String> events=new java.util.ArrayList<>(); public static boolean initialized; public static int initCalls,starts; public static void postInitApplication(){if(initialized)return;initialized=true;initCalls++;events.add("init");} public static void startPushService(){starts++;} }''',
'org/telegram/messenger/UserConfig.java':'''package org.telegram.messenger; public class UserConfig { public static final int MAX_ACCOUNT_COUNT=10; public static boolean[] active=new boolean[10]; private int account; UserConfig(int a){account=a;} public static UserConfig getInstance(int a){return new UserConfig(a);} public boolean isClientActivated(){return active[account];} }''',
'org/telegram/messenger/BackgroundConnectionPolicy.java':'''package org.telegram.messenger; public class BackgroundConnectionPolicy { public static boolean run; public static boolean[] enabled=new boolean[10]; public static boolean shouldRunService(){return run;} public static boolean isConnectionEnabled(int a){return enabled[a];} }''',
'org/telegram/tgnet/ConnectionsManager.java':'''package org.telegram.tgnet; public class ConnectionsManager { public static int[] calls=new int[10]; public static boolean[] values=new boolean[10]; private int account; ConnectionsManager(int a){account=a;} public static ConnectionsManager getInstance(int a){return new ConnectionsManager(a);} public void setPushConnectionEnabled(boolean enabled){calls[account]++;values[account]=enabled;} }''',
'org/telegram/messenger/AndroidUtilities.java':'''package org.telegram.messenger; public class AndroidUtilities { public static void runOnUIThread(Runnable r){r.run();} }''',
'org/telegram/messenger/SharedConfig.java':'''package org.telegram.messenger; public class SharedConfig { public static String passcodeHash=""; public static boolean appLocked; public static void loadConfig(){} public static void saveConfig(){} }''',
'org/telegram/messenger/ServiceLifecycleTest.java':'''package org.telegram.messenger;
import android.app.*; import android.os.Build; import android.content.*; import org.telegram.tgnet.ConnectionsManager;
public class ServiceLifecycleTest {
 static int assertions;
 static void check(boolean value,String message){assertions++;if(!value)throw new AssertionError(message);}
 static void reset(int api){Build.VERSION.SDK_INT=api;Service.reject=false;Service.manager=new NotificationManager();ApplicationLoader.events.clear();ApplicationLoader.initialized=false;ApplicationLoader.initCalls=0;ApplicationLoader.starts=0;BackgroundConnectionPolicy.run=true;UserConfig.active=new boolean[10];BackgroundConnectionPolicy.enabled=new boolean[10];ConnectionsManager.calls=new int[10];ConnectionsManager.values=new boolean[10];}
 public static void main(String[] args){
  for(int api:new int[]{21,23,26,34,36}){
   reset(api);UserConfig.active[0]=UserConfig.active[5]=UserConfig.active[9]=true;BackgroundConnectionPolicy.enabled[0]=BackgroundConnectionPolicy.enabled[9]=true;
   NotificationsService service=new NotificationsService();service.onCreate();
   check(ApplicationLoader.events.toString().equals("[foreground, init]"),"promotion precedes native init");
   check(service.id==0x57474247,"dedicated notification id");check(service.type==(api>=34?1073741824:0),"correct type by API");
   check(service.notification.ongoing&&service.notification.once&&!service.notification.showWhen,"quiet ongoing notification");
   check(service.notification.defaults==0&&service.notification.sound==null&&service.notification.vibration.length==0,"silent legacy notification");
   check(service.notification.content.intent.target==org.telegram.ui.LaunchActivity.class,"click opens application");
   check(((service.notification.content.flags&PendingIntent.FLAG_IMMUTABLE)!=0)==(api>=23),"immutable PendingIntent when supported");
   check((Service.manager.channel!=null)==(api>=26),"channels gated to O");
   if(api>=26){check(Service.manager.channel.importance==2&&!Service.manager.channel.vibrate&&!Service.manager.channel.badge&&Service.manager.channel.sound==null,"silent low channel");}
   check(service.onStartCommand(null,0,1)==Service.START_STICKY,"system sticky restart valid");
   check(ConnectionsManager.calls[0]==1&&ConnectionsManager.calls[5]==1&&ConnectionsManager.calls[9]==1,"all active slots applied");
   check(ConnectionsManager.calls[8]==0,"inactive slot untouched");
   check(ConnectionsManager.values[0]&&!ConnectionsManager.values[5]&&ConnectionsManager.values[9],"account policies independent");
   service.onStartCommand(new Intent(),0,2);check(ApplicationLoader.initCalls==1,"repeated start no initialization loop");
   BackgroundConnectionPolicy.run=false;check(service.onStartCommand(null,0,3)==Service.START_NOT_STICKY,"disabled service not sticky");
   check(service.stops==1&&service.removals==1,"stop removes notification");
   service.onDestroy();check(service.removals==1&&ApplicationLoader.starts==0,"destroy no restart or duplicate removal");
   check(ConnectionsManager.values[9],"destroy preserves independent connection choice");
  }
  reset(34);BackgroundConnectionPolicy.run=false;NotificationsService disabled=new NotificationsService();disabled.onCreate();check(ApplicationLoader.initCalls==0,"disabled cold start avoids native init");check(disabled.onStartCommand(null,0,1)==Service.START_NOT_STICKY,"disabled cold start stops");check(disabled.removals==1,"disabled cold start removes temporary foreground");
  reset(34);Service.reject=true;NotificationsService rejected=new NotificationsService();rejected.onCreate();check(ApplicationLoader.initCalls==0&&rejected.stops==1,"promotion rejection stops without init");check(rejected.onStartCommand(null,0,1)==Service.START_NOT_STICKY,"rejection no restart storm");check(FileLog.failures>0,"promotion rejection recorded");
  reset(34);AppStartReceiver receiver=new AppStartReceiver();receiver.onReceive(new Context(),new Intent().setAction("org.telegram.start"));check(ApplicationLoader.starts==0,"legacy broadcast ignored");BackgroundConnectionPolicy.run=false;receiver.onReceive(new Context(),new Intent().setAction(Intent.ACTION_BOOT_COMPLETED));check(ApplicationLoader.starts==0,"disabled boot no start");BackgroundConnectionPolicy.run=true;SharedConfig.passcodeHash="configured";receiver.onReceive(new Context(),new Intent().setAction(Intent.ACTION_BOOT_COMPLETED));check(ApplicationLoader.starts==1&&SharedConfig.appLocked,"enabled boot starts and preserves lock");
  System.out.println("PASS: "+assertions+" lifecycle assertions; APIs 21/23/26/34/36, active slots 1/6/10, policy stop, FGS rejection, boot receiver.");
 }
}'''
}
with tempfile.TemporaryDirectory(prefix='wegram-service-test-') as temporary:
    base = Path(temporary)
    for relative, content in files.items():
        path = base / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding='utf-8')
    for name in ['NotificationsService', 'AppStartReceiver']:
        source = root / f'TMessagesProj/src/main/java/org/telegram/messenger/{name}.java'
        (base / f'org/telegram/messenger/{name}.java').write_text(source.read_text(encoding='utf-8'), encoding='utf-8')
    out = base / 'classes'
    out.mkdir()
    executable_suffix = '.exe' if (args.jdk / 'bin/javac.exe').exists() else ''
    command = [str(args.jdk / f'bin/javac{executable_suffix}'), '-encoding', 'UTF-8', '-d', str(out)]
    command += [str(path) for path in base.rglob('*.java')]
    subprocess.run(command, check=True)
    subprocess.run([str(args.jdk / f'bin/java{executable_suffix}'), '-cp', str(out), 'org.telegram.messenger.ServiceLifecycleTest'], check=True)
