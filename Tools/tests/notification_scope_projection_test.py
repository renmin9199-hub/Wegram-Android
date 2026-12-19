#!/usr/bin/env python3
"""Run the notification display and scope branches with host-side Java stubs."""

import argparse
from pathlib import Path
import subprocess
import tempfile

def extract_block(source, method):
    start = source.index(method)
    opening = source.index('{', start)
    depth = 0
    for end in range(opening, len(source)):
        depth += (source[end] == '{') - (source[end] == '}')
        if depth == 0:
            return source[start:end + 1]
    raise AssertionError(f'Unclosed Java method: {method}')


def make_harness(controller):
    show_update = controller.index('private void showOrUpdateNotification(boolean notifyAboutLast)')
    show_update_end = controller.index('        try {\n            getConnectionsManager().resumeNetworkMaybe();', show_update)
    methods = [
        *(line.strip() for line in controller.splitlines() if line.strip().startswith((
            'private static final String WEGRAM_NEWS_FOLLOWING_CHANNEL =',
            'private static final String SUMMARY_TAG_PREFIX =',
            'private static final String DIALOG_TAG_PREFIX ='))),
        extract_block(controller, 'private static String wegramNewsFollowingNotificationPrefix('),
        extract_block(controller, 'private static void cancelPostedNotifications('),
        extract_block(controller, 'public void hideNotifications()'),
        extract_block(controller, 'public void showNotifications()'),
        extract_block(controller, 'private void dismissNotification()'),
        controller[show_update:show_update_end] + 'displayed.add(notifyAboutLast);\n}',
    ]
    if 'private void cancelDisplayedNotifications()' in controller:
        methods.append(extract_block(controller, 'private void cancelDisplayedNotifications()'))
    popup_checks = ''
    if 'private boolean canShowNotificationPopup(String session)' in controller:
        for popup_method, insertion in [
            ('protected void forceShowPopupForReply()', 'popupReplyMessages = popupArray;'),
            ('public void processNewMessages(', 'popupMessages.addAll(0, popupArrayAdd);'),
        ]:
            body = extract_block(controller, popup_method)
            assert body.index('getPopupSession()') < body.index('notificationsQueue.postRunnable(')
            assert body.index('canShowNotificationPopup(popupSession)') < body.index(insertion)
        methods.extend([
            extract_block(controller, 'private String getPopupSession()'),
            extract_block(controller, 'private boolean canShowNotificationPopup(String session)'),
            extract_block(controller, 'public static void refreshAccountNotificationScope()').replace(
                'NotificationsController ', 'NotificationScopeProjectionHarness '),
            extract_block(controller, 'private static void setBadge(int count)'),
            extract_block(controller, 'public void updateBadge()'),
        ])
        popup_checks = '''
        NotificationScopeProjectionHarness selected = getInstance(9);
        NotificationScopeProjectionHarness excluded = getInstance(0);
        String selectedSession = selected.getPopupSession();
        String excludedSession = excluded.getPopupSession();
        check(selected.canShowNotificationPopup(selectedSession), "selected account lost native popup access");
        check(!excluded.canShowNotificationPopup(excludedSession), "excluded account could open a native popup");

        selected.popupMessages.add(96);
        selected.pushMessages.add(96);
        excluded.popupMessages.add(97);
        excluded.pushMessages.add(97);
        excluded.pushMessagesDict.add(97);
        int popupUpdates = NotificationCenter.updates;
        // Simulate surviving system posts after all in-memory IDs and slot 29's controller were lost.
        var kept = List.of(new StatusBarNotification("chelp_dialog_9", 7),
                new StatusBarNotification("chelp_summary_9", 10),
                new StatusBarNotification("wegram_news_following_9_12_34_56", 7),
                new StatusBarNotification(null, 7), new StatusBarNotification("call", 7),
                new StatusBarNotification("chelp_dialog_29_other", 7),
                new StatusBarNotification("chelp_dialog_30", 7));
        notificationManager.active.addAll(kept);
        notificationManager.active.add(new StatusBarNotification("chelp_dialog_0", 7));
        notificationManager.active.add(new StatusBarNotification("chelp_dialog_29", 7));
        notificationManager.active.add(new StatusBarNotification("chelp_summary_29", 30));
        notificationManager.active.add(new StatusBarNotification("wegram_news_following_0_12_34_56", 7));
        refreshAccountNotificationScope();
        check(selected.popupMessages.equals(List.of(96)), "scope refresh changed selected account popup content");
        check(excluded.popupMessages.isEmpty(), "scope refresh left the old popup projection visible");
        check(excluded.pushMessages.equals(List.of(97)) && excluded.pushMessagesDict.contains(97), "popup refresh discarded pending system notifications");
        check(NotificationCenter.updates == popupUpdates + 1, "popup refresh missed one consolidated UI update");
        check(accounts.size() == 2, "scope refresh created unrelated slots");
        while (!queuedTasks.isEmpty()) queuedTasks.remove(0).run();
        check(notificationManager.active.equals(kept), "cold slots, exact tags or service notification isolation");
        check(notificationManager.scans == 1 && accounts.size() == 2, "scope sweep woke dormant slots or scanned twice");
        excluded.updateBadge();
        selected.updateBadge();
        selected.updateBadge();
        while (!queuedTasks.isEmpty()) queuedTasks.remove(0).run();
        check(NotificationBadge.writes.equals(List.of(1, 2, 1)), "launcher badge must be shared across controllers");

        AccountNotificationScope.allAccounts = true;
        cancelPostedNotifications(-1);
        check(notificationManager.active.equals(kept) && notificationManager.scans == 1, "all accounts lost posted notifications");
        var neighbor = new StatusBarNotification("wegram_news_following_10_12_34_56", 7);
        notificationManager.active.add(neighbor);
        notificationManager.active.add(new StatusBarNotification("wegram_news_following_1_12_34_56", 7));
        notificationManager.active.add(new StatusBarNotification("chelp_dialog_1", 7));
        cancelPostedNotifications(1);
        check(notificationManager.active.contains(neighbor) && notificationManager.active.containsAll(kept)
                && notificationManager.active.size() == kept.size() + 1, "logout affected a neighboring slot");
        check(excluded.canShowNotificationPopup(excludedSession), "all-accounts mode blocked a valid login");
        excluded.config.session = "after-logout";
        check(!excluded.canShowNotificationPopup(excludedSession), "delayed popup from a previous login survived slot reuse");
        check(excluded.canShowNotificationPopup(excluded.getPopupSession()), "fresh login cannot show its own popup");
        excluded.config.active = false;
        check(!excluded.canShowNotificationPopup(excluded.getPopupSession()), "inactive login could show a popup");
'''
    return '''
import java.util.*;

public class NotificationScopeProjectionHarness {
    private static final Map<Integer, NotificationScopeProjectionHarness> accounts = new HashMap<>();
    private final int currentAccount;
    private final int notificationId = 1;
    private final String summaryNotificationTag = "summary";
    private final String dialogNotificationTag = "dialog";
    private final List<Integer> pushMessages = new ArrayList<>();
    private final Set<Integer> pushMessagesDict = new HashSet<>();
    private final List<Integer> storyPushMessages = new ArrayList<>();
    private final List<Integer> popupMessages = new ArrayList<>();
    private final Set<Long> openedInBubbleDialogs = new HashSet<>();
    private final Map<Long, Integer> lastWearNotifiedMessageId = new HashMap<>();
    private final List<Boolean> displayed = new ArrayList<>();
    private final UserConfig config = new UserConfig();
    private final WearNotificationIds wearNotificationsIds = new WearNotificationIds();
    private static final NotificationManager notificationManager = new NotificationManager();
    private static final NotificationManager systemNotificationManager = notificationManager;
    private static final List<Runnable> queuedTasks = new ArrayList<>();
    private static final DispatchQueue notificationsQueue = new DispatchQueue();
    private static int lastBadgeCount = -1;
    private int getTotalAllUnreadCount() { return currentAccount == 9 ? 1 : 2; }
    private static NotificationScopeProjectionHarness getInstanceIfCreated(int i) { return accounts.get(i); }
    private static class NotificationBadge {
        static List<Integer> writes = new ArrayList<>();
        static void applyCount(int count) { writes.add(count); }
    }

    NotificationScopeProjectionHarness(int account) { currentAccount = account; }
    private UserConfig getUserConfig() { return config; }
    private static NotificationScopeProjectionHarness getInstance(int account) {
        return accounts.computeIfAbsent(account, NotificationScopeProjectionHarness::new);
    }

    private static class UserConfig {
        static final int MAX_ACCOUNT_COUNT = 30;
        boolean active = true;
        String session = "initial";
        boolean isClientActivated() { return active; }
    }
    private static class AccountNotificationScope {
        static int selectedAccount;
        static boolean allAccounts;
        static boolean isAllAccounts() { return allAccounts; }
        static boolean allowsAccount(int account) { return allAccounts || account == selectedAccount; }
    }
    private static class NotificationAccountIdentity {
        static String sessionKey(int account) { return account + ":" + getInstance(account).config.session; }
    }
    private static class WearNotificationIds extends LinkedHashMap<Long, Integer> {
        long keyAt(int index) { return new ArrayList<>(keySet()).get(index); }
        int valueAt(int index) { return new ArrayList<>(values()).get(index); }
    }
    private record StatusBarNotification(String tag, int id) {
        String getTag() { return tag; }
        int getId() { return id; }
    }
    private static class NotificationManager {
        int scans;
        final List<StatusBarNotification> active = new ArrayList<>();
        StatusBarNotification[] getActiveNotifications() { scans++; return active.toArray(StatusBarNotification[]::new); }
        final List<String> cancelled = new ArrayList<>();
        void cancel(String tag, int id) {
            cancelled.add(tag + ":" + id);
            active.remove(new StatusBarNotification(tag, id));
        }
    }
    private static class NotificationCenter {
        static final int pushMessagesUpdated = 1;
        static int updates;
        static NotificationCenter getGlobalInstance() { return new NotificationCenter(); }
        void postNotificationName(int notification) { updates++; }
    }
    private static class AndroidUtilities {
        static void runOnUIThread(Runnable runnable) { runnable.run(); }
        static void executeOnUIThread(Runnable runnable) { runnable.run(); }
    }
    private static class FileLog {
        static void d(String message) {}
        static void e(Exception error) { throw new AssertionError(error); }
    }
    private static class DispatchQueue {
        void postRunnable(Runnable runnable) { queuedTasks.add(runnable); }
    }
    ''' + '\n'.join(methods) + '''

    private static void check(boolean condition, String message) {
        if (!condition) throw new AssertionError(message);
    }

    public static void main(String[] args) {
        NotificationScopeProjectionHarness hidden = new NotificationScopeProjectionHarness(9);
        hidden.wearNotificationsIds.put(20L, 2);
        hidden.lastWearNotifiedMessageId.put(20L, 200);
        hidden.pushMessages.add(99);
        hidden.pushMessagesDict.add(99);
        hidden.storyPushMessages.add(44);
        hidden.showOrUpdateNotification(true);
        check(hidden.notificationManager.cancelled.equals(List.of("summary:1", "dialog:2")), "hidden account leaves display visible");
        check(hidden.displayed.isEmpty(), "hidden account still rendered or alerted");
        check(hidden.pushMessages.equals(List.of(99)), "hidden account lost its pending message");
        check(hidden.pushMessagesDict.contains(99), "hidden account lost its deduplication entry");
        check(hidden.storyPushMessages.equals(List.of(44)), "hidden account lost its pending story");

        hidden.hideNotifications();
        hidden.queuedTasks.remove(0).run();
        check(hidden.pushMessages.equals(List.of(99)) && hidden.pushMessagesDict.contains(99), "explicit scope refresh lost pending state");

        AccountNotificationScope.selectedAccount = 9;
        hidden.showNotifications();
        hidden.queuedTasks.remove(0).run();
        check(hidden.displayed.equals(List.of(false)), "account reselection did not restore silently");
        check(hidden.pushMessages.equals(List.of(99)) && hidden.pushMessagesDict.contains(99), "restoring display changed pending state");

        NotificationScopeProjectionHarness other = new NotificationScopeProjectionHarness(0);
        other.storyPushMessages.add(45);
        other.showOrUpdateNotification(true);
        check(other.displayed.isEmpty(), "excluded story-only account rendered a notification");
        check(other.storyPushMessages.equals(List.of(45)), "story-only account lost pending state");

        hidden.config.active = false;
        hidden.showOrUpdateNotification(true);
        check(hidden.pushMessages.isEmpty() && hidden.pushMessagesDict.isEmpty(), "inactive slot missed existing dismissal cleanup");
        check(hidden.displayed.equals(List.of(false)), "inactive slot rendered a notification");

        NotificationScopeProjectionHarness empty = new NotificationScopeProjectionHarness(9);
        notificationManager.cancelled.clear();
        empty.wearNotificationsIds.put(21L, 3);
        empty.openedInBubbleDialogs.add(21L);
        empty.showOrUpdateNotification(true);
        check(empty.notificationManager.cancelled.equals(List.of("summary:1")), "ordinary empty dismissal changed open-bubble behavior");
''' + popup_checks + '''
        System.out.println("PASS: actual notification scope, cancellation, dismissal, quiet redisplay and popup projection against host stubs.");
    }
}
'''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--javac', default='javac')
    parser.add_argument('--java', default='java')
    parser.add_argument('--controller', type=Path, default=Path(__file__).resolve().parents[2] /
                        'TMessagesProj/src/main/java/org/telegram/messenger/NotificationsController.java')
    args = parser.parse_args()
    controller = args.controller.read_text(encoding='utf-8')
    with tempfile.TemporaryDirectory(prefix='wegram-notification-scope-') as directory:
        harness = Path(directory) / 'NotificationScopeProjectionHarness.java'
        harness.write_text(make_harness(controller), encoding='utf-8')
        subprocess.run([args.javac, '-encoding', 'UTF-8', str(harness)], check=True)
        subprocess.run([args.java, '-cp', directory, harness.stem], check=True)


if __name__ == '__main__':
    main()
