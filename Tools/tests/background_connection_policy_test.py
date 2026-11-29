#!/usr/bin/env python3
"""Compile the real background policy and service-start helper against host Android stubs.

Exercises settings, account routing, startup config loading and foreground-service
dispatch. It does not simulate Android process survival, Doze, FCM or message delivery.
"""
import argparse
from pathlib import Path
import shutil
import subprocess
import tempfile


def method(source, signature):
    start = source.index(signature)
    opening = source.index('{', start)
    depth = 0
    for end in range(opening, len(source)):
        depth += (source[end] == '{') - (source[end] == '}')
        if depth == 0:
            return source[start:end + 1]
    raise AssertionError('Missing closing brace: ' + signature)


STUBS = {
    'android/content/SharedPreferences.java': '''package android.content;
import java.util.*;
public class SharedPreferences {
 private final Map<String,Boolean> values=new HashMap<>();
 public boolean contains(String key){return values.containsKey(key);}
 public boolean getBoolean(String key,boolean fallback){return values.getOrDefault(key,fallback);}
 public Editor edit(){return new Editor();}
 public class Editor {
  private final Map<String,Boolean> pending=new HashMap<>();private boolean clear;
  public Editor putBoolean(String key,boolean value){pending.put(key,value);return this;}
  public Editor clear(){clear=true;return this;}
  public boolean commit(){if(clear)values.clear();values.putAll(pending);return true;}
 }
}''',
    'android/content/Intent.java': '''package android.content;
public class Intent { public final Class<?> target;public Intent(Context context,Class<?> target){this.target=target;} }
''',
    'android/content/Context.java': '''package android.content;
import java.util.*;
public class Context {
 public static final int MODE_PRIVATE=0;
 public final Map<String,SharedPreferences> prefs=new HashMap<>();
 public int foregroundStarts,plainStarts,stops;public boolean rejectStart,rejectStop;
 public SharedPreferences getSharedPreferences(String name,int mode){return prefs.computeIfAbsent(name,k->new SharedPreferences());}
 public Object startForegroundService(Intent intent){foregroundStarts++;if(rejectStart)throw new IllegalStateException("background start denied");return null;}
 public Object startService(Intent intent){plainStarts++;if(rejectStart)throw new SecurityException("service permission denied");return null;}
 public boolean stopService(Intent intent){stops++;if(rejectStop)throw new IllegalStateException("stop denied");return true;}
}''',
    'android/os/Build.java': 'package android.os;public class Build {public static class VERSION {public static int SDK_INT=36;}}',
    'org/telegram/messenger/BuildConfig.java': 'package org.telegram.messenger;public class BuildConfig {public static boolean WEGRAM_FIREBASE_ENABLED=false;}',
    'org/telegram/messenger/UserConfig.java': '''package org.telegram.messenger;
public class UserConfig {
 public static final int MAX_ACCOUNT_COUNT=10;public static int selectedAccount;
 public static UserConfig[] instances=new UserConfig[10];public static boolean[] diskActive=new boolean[10];
 public int loads;private boolean loaded,active;private final int account;
 private UserConfig(int account){this.account=account;}
 public static UserConfig getInstance(int account){if(instances[account]==null)instances[account]=new UserConfig(account);return instances[account];}
 public void loadConfig(){loads++;if(!loaded){active=diskActive[account];loaded=true;}}
 public boolean isClientActivated(){return active;}
 public static void activate(int account,boolean active){diskActive[account]=active;instances[account]=null;}
 public static void reset(){instances=new UserConfig[10];diskActive=new boolean[10];selectedAccount=0;}
}''',
    'org/telegram/tgnet/ConnectionsManager.java': '''package org.telegram.tgnet;
public class ConnectionsManager {
 public static ConnectionsManager[] instances=new ConnectionsManager[10];
 public int calls;public boolean enabled;
 public static ConnectionsManager getInstance(int account){if(instances[account]==null)instances[account]=new ConnectionsManager();return instances[account];}
 public void setPushConnectionEnabled(boolean value){calls++;enabled=value;}
 public static int totalCalls(){int n=0;for(ConnectionsManager c:instances)if(c!=null)n+=c.calls;return n;}
}''',
    'org/telegram/messenger/NotificationsService.java': 'package org.telegram.messenger;public class NotificationsService {}',
    'org/telegram/messenger/FileLog.java': '''package org.telegram.messenger;
public class FileLog {public static int errors;public static void e(String message,Throwable error){errors++;}}
''',
    'org/telegram/messenger/BackgroundPolicyHarness.java': '''package org.telegram.messenger;
import android.content.*;import android.os.Build;import org.telegram.tgnet.ConnectionsManager;
public class BackgroundPolicyHarness {
 static int checks;
 static void check(boolean ok,String label){checks++;if(!ok)throw new AssertionError(label);}
 static Context context(){return ApplicationLoader.applicationContext;}
 static SharedPreferences prefs(String name){return context().getSharedPreferences(name,0);}
 static void reset(){ApplicationLoader.applicationContext=new Context();UserConfig.reset();ConnectionsManager.instances=new ConnectionsManager[10];BuildConfig.WEGRAM_FIREBASE_ENABLED=false;Build.VERSION.SDK_INT=36;FileLog.errors=0;}
 public static void main(String[] args){
  reset();
  for(int a=0;a<10;a++)check(BackgroundConnectionPolicy.isConnectionEnabled(a),"no FCM connection default slot "+a);
  check(BackgroundConnectionPolicy.isServiceEnabled(),"no FCM service default");
  check(!BackgroundConnectionPolicy.hasActiveAccounts(),"logged-out installation");
  check(!BackgroundConnectionPolicy.shouldRunService(),"no service without login");
  ApplicationLoader.startPushService();check(context().foregroundStarts==0&&context().stops==1,"logged-out startup does not start FGS");
  UserConfig.activate(9,true);
  check(!UserConfig.getInstance(9).isClientActivated(),"test begins with unloaded account config");
  check(BackgroundConnectionPolicy.hasActiveAccounts(),"loads saved tenth account");
  check(UserConfig.getInstance(9).loads>0&&BackgroundConnectionPolicy.shouldRunService(),"saved tenth account starts service");
  ApplicationLoader.startPushService();check(context().foregroundStarts==1&&context().plainStarts==0,"API 36 uses FGS");
  Build.VERSION.SDK_INT=25;ApplicationLoader.startPushService();check(context().plainStarts==1,"API 25 uses normal service");
  BackgroundConnectionPolicy.setConnectionEnabled(9,false);
  check(!BackgroundConnectionPolicy.isConnectionEnabled(9),"explicit false beats no-FCM default");
  check(ConnectionsManager.getInstance(9).calls==1&&!ConnectionsManager.getInstance(9).enabled,"toggle applies to tenth native connection");
  check(ConnectionsManager.totalCalls()==1,"other native connections untouched");
  check(!BackgroundConnectionPolicy.shouldRunService(),"one active account with connection disabled");
  ApplicationLoader.startPushService();check(context().stops==2,"disabled last connection stops service");
  UserConfig.instances=new UserConfig[10];
  check(!BackgroundConnectionPolicy.isConnectionEnabled(9),"explicit false survives config reconstruction");

  reset();
  for(int a=0;a<10;a++){UserConfig.activate(a,true);BackgroundConnectionPolicy.setConnectionEnabled(a,false);}
  check(!BackgroundConnectionPolicy.shouldRunService(),"ten active but explicitly disabled connections");
  BackgroundConnectionPolicy.setConnectionEnabled(9,true);UserConfig.selectedAccount=0;
  check(BackgroundConnectionPolicy.shouldRunService(),"enabled tenth account keeps service running");
  for(int a=0;a<10;a++){
   check(BackgroundConnectionPolicy.isConnectionEnabled(a)==(a==9),"per-account preference isolation "+a);
   check(ConnectionsManager.getInstance(a).calls==(a==9?2:1),"per-account native update isolation "+a);
  }
  UserConfig.selectedAccount=9;
  check(!BackgroundConnectionPolicy.isConnectionEnabled(0)&&BackgroundConnectionPolicy.isConnectionEnabled(9),"selection does not change another slot's policy");
  int nativeCalls=ConnectionsManager.totalCalls();BackgroundConnectionPolicy.setServiceEnabled(false);
  check(!BackgroundConnectionPolicy.shouldRunService(),"explicit service false");
  check(ConnectionsManager.totalCalls()==nativeCalls&&ConnectionsManager.getInstance(9).enabled,"service toggle does not disable native connections");

  reset();prefs("Notifications").edit().putBoolean("pushService",false).commit();
  check(!BackgroundConnectionPolicy.isServiceEnabled(),"migrates explicit legacy global false");
  prefs("Notifications").edit().putBoolean("pushService",true).commit();
  check(!BackgroundConnectionPolicy.isServiceEnabled(),"legacy migration runs once");
  BackgroundConnectionPolicy.setServiceEnabled(true);UserConfig.activate(9,true);
  prefs("Notifications").edit().clear().commit();UserConfig.activate(0,false);
  check(BackgroundConnectionPolicy.isServiceEnabled()&&BackgroundConnectionPolicy.shouldRunService(),"account zero logout does not erase global choice or stop active tenth account");
  prefs("Notifications9").edit().putBoolean("pushService",false).commit();
  check(BackgroundConnectionPolicy.isServiceEnabled(),"per-account legacy service flags cannot override app choice");
  BackgroundConnectionPolicy.setServiceEnabled(false);prefs("Notifications").edit().clear().commit();
  check(!BackgroundConnectionPolicy.isServiceEnabled(),"global disabled choice also survives account zero logout");
  reset();prefs("Notifications").edit().putBoolean("pushService",true).commit();
  check(BackgroundConnectionPolicy.isServiceEnabled(),"migrates explicit legacy global true");
  BuildConfig.WEGRAM_FIREBASE_ENABLED=true;check(BackgroundConnectionPolicy.isServiceEnabled(),"migrated true remains user choice after enabling FCM");
  reset();check(BackgroundConnectionPolicy.isServiceEnabled(),"absent legacy uses fallback");
  prefs("Notifications").edit().putBoolean("pushService",false).commit();
  check(BackgroundConnectionPolicy.isServiceEnabled(),"later legacy value does not reopen migration");
  reset();prefs("wegram_background").edit().putBoolean("serviceEnabled",true).commit();prefs("Notifications").edit().putBoolean("pushService",false).commit();
  check(BackgroundConnectionPolicy.isServiceEnabled(),"migration never overwrites an existing new choice");

  reset();BuildConfig.WEGRAM_FIREBASE_ENABLED=true;UserConfig.activate(9,true);
  check(!BackgroundConnectionPolicy.isServiceEnabled(),"FCM build does not default to extra foreground service");
  for(int a=0;a<10;a++)check(!BackgroundConnectionPolicy.isConnectionEnabled(a),"FCM baseline connection default "+a);
  prefs("mainconfig9").edit().putBoolean("backgroundConnection",true).commit();
  check(BackgroundConnectionPolicy.isConnectionEnabled(9)&&!BackgroundConnectionPolicy.isConnectionEnabled(0),"FCM server defaults belong to own account");
  BackgroundConnectionPolicy.setConnectionEnabled(9,false);
  check(!BackgroundConnectionPolicy.isConnectionEnabled(9),"explicit false beats own server default");
  BuildConfig.WEGRAM_FIREBASE_ENABLED=false;check(!BackgroundConnectionPolicy.isConnectionEnabled(9),"explicit false remains authoritative when FCM is disabled");
  reset();prefs("Notifications").edit().putBoolean("pushConnection",false).commit();
  check(BackgroundConnectionPolicy.isConnectionEnabled(9),"account zero flag does not suppress other accounts");
  BackgroundConnectionPolicy.setConnectionEnabled(8,false);check(ConnectionsManager.totalCalls()==0,"inactive account preference does not initialize native connection");
  check(!BackgroundConnectionPolicy.isConnectionEnabled(-1)&&!BackgroundConnectionPolicy.isConnectionEnabled(10),"out-of-range getters fail closed");
  for(int a:new int[]{-1,10}){boolean caught=false;try{BackgroundConnectionPolicy.setConnectionEnabled(a,true);}catch(IllegalArgumentException expected){caught=true;}check(caught,"reject invalid setter "+a);}

  reset();UserConfig.activate(9,true);Build.VERSION.SDK_INT=31;context().rejectStart=true;
  ApplicationLoader.startPushService();check(FileLog.errors==1&&context().foregroundStarts==1,"API 31 rejection is caught and logged without retry loop");
  context().rejectStart=false;ApplicationLoader.startPushService();check(context().foregroundStarts==2,"later foreground retry can start successfully");
  BackgroundConnectionPolicy.setServiceEnabled(false);context().rejectStop=true;ApplicationLoader.startPushService();
  check(FileLog.errors==2,"stop failure is also logged");
  ApplicationLoader.applicationContext=null;
  check(!BackgroundConnectionPolicy.hasActiveAccounts()&&!BackgroundConnectionPolicy.shouldRunService(),"pre-context startup is safe");
  ApplicationLoader.startPushService();
  System.out.println("PASS "+checks+" assertions: actual background policy and service-start helper; ten slots, explicit choices, saved account loading, account-zero logout, one-time migration, FCM defaults, native routing, API dispatch and rejection handling.");
 }
}'''
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--javac', default='javac')
    parser.add_argument('--java', default='java')
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    source = root/'TMessagesProj/src/main/java/org/telegram/messenger'
    application = (source/'ApplicationLoader.java').read_text(encoding='utf-8')
    start = method(application, 'public static void startPushService()')
    foreground = method(application, 'public void onActivityStarted(Activity activity)')
    assert 'if (wasInBackground)' in foreground and 'startPushService();' in foreground
    settings = (root/'TMessagesProj/src/main/java/org/telegram/ui/NotificationsSettingsActivity.java').read_text(encoding='utf-8')
    reset = settings.split('} else if (position == resetNotificationsRow) {', 1)[1].split('} else if (position == inappSoundRow)', 1)[0]
    cleared = reset.index('editor.commit();')
    applied = reset.index('BackgroundConnectionPolicy.isConnectionEnabled(currentAccount)', cleared)
    restarted = reset.index('ApplicationLoader.startPushService();', applied)
    assert cleared < applied < restarted < reset.index('adapter.notifyDataSetChanged();')
    with tempfile.TemporaryDirectory(prefix='background-policy-', dir=Path(__file__).resolve().parent) as temp:
        folder = Path(temp)
        for name, text in STUBS.items():
            file = folder/name
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(text, encoding='utf-8')
        generated = '''package org.telegram.messenger;
import android.content.*;import android.os.Build;
public class ApplicationLoader {public static Context applicationContext=new Context();
''' + start + '\n}\n'
        (folder/'org/telegram/messenger/ApplicationLoader.java').write_text(generated, encoding='utf-8')
        shutil.copyfile(source/'BackgroundConnectionPolicy.java', folder/'org/telegram/messenger/BackgroundConnectionPolicy.java')
        files = [str(file) for file in folder.rglob('*.java')]
        subprocess.run([args.javac, '-encoding', 'UTF-8', '-d', str(folder/'classes'), *files], check=True, timeout=120)
        subprocess.run([args.java, '-cp', str(folder/'classes'), 'org.telegram.messenger.BackgroundPolicyHarness'], check=True, timeout=60)
    print('Limits: Android preferences, service starts and native connection calls are stubbed; no device, Doze, process recovery, notification or network delivery test.')


if __name__ == '__main__':
    main()
