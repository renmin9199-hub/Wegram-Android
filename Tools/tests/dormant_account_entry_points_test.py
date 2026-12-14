#!/usr/bin/env python3
"""Exercise import service lifetime and check the scoped account entry points."""
import argparse
from pathlib import Path
import subprocess
import tempfile


STUBS = {
    'android/app/Service.java': '''package android.app;
public class Service {
    public static final int START_NOT_STICKY = 2;
    public int stops;
    public void onDestroy() {}
    public void stopForeground(boolean remove) {}
    public void stopSelf() { stops++; }
    public void startForeground(int id, Object notification) {}
    public void onTimeout(int startId, int type) {}
}''',
    'android/content/Intent.java': 'package android.content; public class Intent {}',
    'android/os/IBinder.java': 'package android.os; public interface IBinder {}',
    'android/R.java': 'package android; public class R { public static class drawable { public static int stat_sys_upload; } }',
    'androidx/core/app/NotificationCompat.java': '''package androidx.core.app;
public class NotificationCompat {
    public static class Builder {
        public Builder(Object context) {}
        public void setSmallIcon(int id) {}
        public void setWhen(long time) {}
        public void setChannelId(String id) {}
        public void setContentTitle(String text) {}
        public void setTicker(String text) {}
        public void setContentText(String text) {}
        public void setProgress(int max, int progress, boolean indeterminate) {}
        public Object build() { return new Object(); }
    }
}''',
    'androidx/core/app/NotificationManagerCompat.java': '''package androidx.core.app;
public class NotificationManagerCompat {
    public static NotificationManagerCompat from(Object context) { return new NotificationManagerCompat(); }
    public void cancel(int id) {}
    public void notify(int id, Object notification) {}
}''',
    'org/telegram/messenger/ImportingHarness.java': '''package org.telegram.messenger;
class ApplicationLoader { static Object applicationContext = new Object(); }
class BuildVars { static boolean LOGS_ENABLED; }
class FileLog { static void d(String message) {} static void e(Throwable error) {} }
class LocaleController { static String getString(int id) { return ""; } }
class R { static class string { static int AppName, ImporImportingService, ImporImportingStickersService; } }
class UserConfig { static int[] getActivatedAccounts() { return new int[] {1, 9, 29}; } }
class SendMessagesHelper {
    static final SendMessagesHelper[] accounts = new SendMessagesHelper[30];
    static SendMessagesHelper getInstanceIfCreated(int account) { return accounts[account]; }
    boolean history, stickers;
    boolean isImportingHistory() { return history; }
    boolean isImportingStickers() { return stickers; }
}
class NotificationsController {
    static String OTHER_NOTIFICATIONS_CHANNEL = "other";
    static void checkOtherNotificationsChannel() {}
}
class NotificationCenter {
    static final int historyImportProgressChanged = 1, stickersImportProgressChanged = 2;
    static final NotificationCenter[] accounts = new NotificationCenter[30];
    static int created, added, removed;
    static NotificationCenter getInstance(int account) {
        created |= 1 << account;
        if (accounts[account] == null) accounts[account] = new NotificationCenter();
        return accounts[account];
    }
    interface NotificationCenterDelegate { void didReceivedNotification(int id, int account, Object... args); }
    void addObserver(NotificationCenterDelegate observer, int event) { added++; }
    void removeObserver(NotificationCenterDelegate observer, int event) { removed++; }
}
public class ImportingHarness {
    private static void check(boolean valid, String reason) { if (!valid) throw new AssertionError(reason); }
    public static void main(String[] args) {
        ImportingService service = new ImportingService();
        service.onStartCommand(null, 0, 1);
        check(service.stops == 1 && NotificationCenter.created == 0, "idle import should not create observers");
        SendMessagesHelper.accounts[1] = new SendMessagesHelper();
        SendMessagesHelper.accounts[1].stickers = true;
        SendMessagesHelper.accounts[29] = new SendMessagesHelper();
        SendMessagesHelper.accounts[29].history = true;
        service.onStartCommand(null, 0, 2);
        check(NotificationCenter.created == ((1 << 1) | (1 << 29)) && NotificationCenter.added == 4, "observe only import owners");
        SendMessagesHelper.accounts[1].stickers = false;
        service.didReceivedNotification(NotificationCenter.stickersImportProgressChanged, 1);
        check(service.stops == 1, "a sticker completion must not stop active history import");
        SendMessagesHelper.accounts[9] = new SendMessagesHelper();
        SendMessagesHelper.accounts[9].history = true;
        service.onStartCommand(null, 0, 3);
        check(NotificationCenter.added == 6, "register a newly importing account exactly once");
        SendMessagesHelper.accounts[29].history = false;
        service.didReceivedNotification(NotificationCenter.historyImportProgressChanged, 29);
        check(service.stops == 1, "one history completion retains the other import");
        SendMessagesHelper.accounts[9].history = false;
        service.didReceivedNotification(NotificationCenter.historyImportProgressChanged, 9);
        check(service.stops == 2, "the last completion stops the service");
        service.onDestroy();
        check(NotificationCenter.removed == NotificationCenter.added, "detach only registered observers");
        System.out.println("PASS: seven import lifetime cases with Android service and notification doubles.");
    }
}''',
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--javac', default='javac')
    parser.add_argument('--java', default='java')
    args = parser.parse_args()
    source = Path(__file__).resolve().parents[2] / 'TMessagesProj/src/main/java/org/telegram'
    importing_service = (source / 'messenger/ImportingService.java').read_text(encoding='utf-8')
    sessions = (source / 'ui/SessionsActivity.java').read_text(encoding='utf-8')
    terminate = sessions.split('private void terminateOtherSessions()', 1)[1].split('public void loadSessions', 1)[0]
    assert sessions.count('terminateOtherSessions();') == 2
    assert terminate.index('config.matchesLoginSession(owner, session)') < terminate.index('refreshPushRegistration()')
    assert 'for (' not in terminate and 'ConnectionsManager.getInstance(' not in terminate
    wear = (source / 'ui/WearAuthSheet.java').read_text(encoding='utf-8')
    assert 'for (int account : UserConfig.getActivatedAccounts())' in wear
    assert 'sendForegroundUrlAuthRequest(account, owner, loginSession' in wear
    assert wear.index('matchesLoginSession(owner, loginSession)', wear.index('pendingAuth[0] = ConnectionsManager')) < wear.index('final String tgWebAuthToken')
    context_view = (source / 'ui/Components/FragmentContextView.java').read_text(encoding='utf-8')
    assert 'GroupCallMessagesController.getInstanceIfCreated(a)' in context_view
    with tempfile.TemporaryDirectory(prefix='dormant-entry-points-') as tmp:
        folder = Path(tmp)
        sources = STUBS | {
            'org/telegram/messenger/ImportingService.java': importing_service,
            'WidgetSessionHarness.java': widget_session_harness(source / 'messenger'),
        }
        for path, content in sources.items():
            java = folder / path
            java.parent.mkdir(parents=True, exist_ok=True)
            java.write_text(content, encoding='utf-8')
        subprocess.run([args.javac, '-encoding', 'UTF-8', '-d', str(folder / 'classes'), *map(str, folder.rglob('*.java'))], check=True, timeout=120)
        subprocess.run([args.java, '-cp', str(folder / 'classes'), 'org.telegram.messenger.ImportingHarness'], check=True, timeout=60)
        subprocess.run([args.java, '-cp', str(folder / 'classes'), 'WidgetSessionHarness'], check=True, timeout=60)
    print('PASS: scoped Sessions refresh, wearable account/session binding, and non-creating group-call cleanup wiring.')


def widget_session_harness(source):
    guards = []
    for kind in ('Chats', 'Contacts'):
        widget = (source / f'{kind}WidgetService.java').read_text(encoding='utf-8')
        refresh = widget.split('public void onDataSetChanged()', 1)[1]
        render = widget.split('public RemoteViews getViewAt(int position)', 1)[1]
        assert widget.index('ApplicationLoader.postInitApplication()') < widget.index('return new ')
        assert 'UserConfig.isValidAccount(accountId)' in widget
        assert refresh.index('isLoggedOff()') < refresh.index('getWidgetDialogs')
        assert refresh.index('runForLocalDataSession(owner, session,') < refresh.index('putUsers')
        assert 'return isLoggedOff() ? null : rv;' in render
        assert 'FileLoader.getInstance(accountInstance.getCurrentAccount())' in render
        start = widget.index('private boolean isLoggedOff()')
        guard = widget[start:widget.index('\n    }', start) + len('\n    }')]
        guards.append(f'static class {kind} extends Widget {{ boolean reject() {{ return isLoggedOff(); }} {guard} }}')
    return '''
public class WidgetSessionHarness {
    static abstract class Widget {
        final int appWidgetId = 31;
        long owner = 15, session = 31, currentOwner = owner, currentSession = session;
        int ownerSlot = 17, widgetSlot = ownerSlot;
        boolean deleted;
        Account accountInstance = new Account();
        Preferences widgetPreferences = new Preferences();
        abstract boolean reject();
        class Account {
            int getCurrentAccount() { return ownerSlot; }
            Account getUserConfig() { return this; }
            long getLocalDataSession(long id) { return id == currentOwner ? currentSession : 0; }
        }
        class Preferences {
            boolean getBoolean(String key, boolean fallback) { return deleted; }
            int getInt(String key, int fallback) { return widgetSlot; }
        }
    }
    ''' + '\n'.join(guards) + '''
    static void check(boolean condition, String reason) { if (!condition) throw new AssertionError(reason); }
    static void verify(Widget widget) {
        check(!widget.reject(), "valid dormant login");
        widget.currentSession++;
        check(widget.reject(), "same owner with a replaced login");
        widget.currentSession--;
        widget.currentOwner++;
        check(widget.reject(), "slot reused by another owner");
        widget.currentOwner--;
        widget.widgetSlot++;
        check(widget.reject(), "widget reassigned to another slot");
        widget.widgetSlot--;
        widget.deleted = true;
        check(widget.reject(), "widget retired on logout");
        widget.deleted = false;
        check(!widget.reject(), "still-current account");
        widget.session = 0;
        widget.accountInstance = null;
        check(widget.reject(), "no login bound to the factory");
    }
    public static void main(String[] args) {
        verify(new Chats());
        verify(new Contacts());
        System.out.println("PASS: 14 widget login/session, slot reuse and rebind cases using both production guards.");
    }
}'''


if __name__ == '__main__':
    main()
