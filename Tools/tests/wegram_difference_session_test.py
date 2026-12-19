"""Host regression for same-slot replacements across pending tasks, read receipts and difference callbacks."""

import argparse
from pathlib import Path
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parents[2] / "TMessagesProj/src/main/java/org/telegram/messenger"


def section(source, head, tail):
    start = source.index(head)
    return source[start:source.index(tail, start)]


def fixture():
    mc = (ROOT / "MessagesController.java").read_text(encoding="utf-8")
    db = (ROOT / "MessagesStorage.java").read_text(encoding="utf-8")
    login = (ROOT / "LocalAccountSession.java").read_text(encoding="utf-8")
    auth = section((ROOT.parent / "ui/LoginActivity.java").read_text(encoding="utf-8"),
                   "private void onAuthSuccess(TLRPC.TL_auth_authorization res, boolean afterSignup)", "updateDcSettings();")
    assert auth.index("setCurrentUser(res.user)") < auth.index("MessagesStorage.getInstance(currentAccount).cleanup(true)")
    pending = section(db, "private void loadPendingTasks()", "cursor.dispose()")
    assert "epoch != pendingTaskEpoch || !login.isCurrent()" in pending
    callbacks = [s for s in pending.splitlines() if "runOnUIThread(" in s or "stageQueue.postRunnable(" in s]
    assert callbacks and all("guardedPendingTask(login," in s for s in callbacks)
    reads = section(mc, "public void markDialogAsRead(long dialogId,", "if (createReadTask)")
    assert reads.count("processPendingRead(login,") == 2
    for ui in reads.split("postRunnable(() -> AndroidUtilities.runOnUIThread(() -> {")[1:]:
        assert ui.lstrip().startswith("if (!login.isCurrent()) return;")
    assert "completeDialogsReset(login," in db
    assert "getDifference(newPts, date, qts, false, login)" in mc
    assert "getChannelDifference(channelId, 0, 0, null, login)" in mc
    assert "getChannelDifference(update.channel_id, 1, 0, null, updateLogin)" in mc
    assert "getDifference(res.intermediate_state.pts" in mc
    pinned = section(mc, "public void loadPinnedDialogs(", "public void generateJoinMessage(")
    assert pinned.split("sendRequest(req, (response, error) -> {", 1)[1].lstrip().startswith("if (!login.isCurrent()) return;")
    ui = pinned.split("getStorageQueue().postRunnable(() -> AndroidUtilities.runOnUIThread(() -> {", 1)[1]
    assert ui.lstrip().startswith("if (!login.isCurrent()) return;")
    assert "if (login.isCurrent()) loadingPinnedDialogs.delete(folderId);" in ui
    for line in mc.splitlines():
        if "getDifference(res.intermediate_state.pts" in line:
            assert "true, login)" in line
    return (HARNESS.replace("@SESSION@", login[login.index("public record LocalAccountSession"):])
            .replace("@NOTIFY@", section(mc, "private void finishNotificationSettingsRequest(", "public void forceResetDialogs("))
            .replace("@COLORS@", section(mc, "private boolean loadingPeerColors,", "public void setStoryQuality("))
            .replace("@RESET@", section(mc, "loadingNotificationSettings = 0;", "loadingPinnedDialogs.clear();"))
            .replace("@LOGIN_CLEANUP@", section(db, "private volatile Object pendingTaskEpoch", "public void saveSecretParams("))
            .replace("@GUARD@", section(db, "private static Runnable guardedPendingTask(", "private void loadPendingTasks()"))
            .replace("@STATE@", section(mc, "public void loadCurrentState()", "private int getUpdateSeq("))
            .replace("@READ@", section(mc, "private static class ReadTask {", "public static class PrintingUser"))
            .replace("@FINISH@", section(mc, "private void completeReadTask(", "public void markMentionsAsRead("))
            .replace("@ENQUEUE@", section(mc, "if (createReadTask) {", "public void fetchCommunityPendingJoinRequests(")))


HARNESS = """
import java.util.*;

class SessionTest {
    static class UserConfig {
        static final int MAX_ACCOUNT_COUNT = 30;
        static final UserConfig[] accounts = new UserConfig[MAX_ACCOUNT_COUNT];
        static UserConfig getInstance(int index) {
            if (accounts[index] == null) accounts[index] = new UserConfig();
            return accounts[index];
        }
        long id, session;
        boolean notificationsSettingsLoaded, notificationsSignUpSettingsLoaded;
        void saveConfig(boolean full) {}
        long getLocalDataSession(long owner) { return owner == id ? session : 0; }
        long getClientUserId() { return id; }
    }
    @SESSION@
    @GUARD@
    static class TLObject {}
    static class Error { int code; Error(int code) { this.code = code; } }
    static class TLRPC {
        static class TL_inputNotifyChats {}
        static class TL_inputNotifyUsers {}
        static class TL_inputNotifyBroadcasts {}
        static class TL_peerNotifySettings extends TLObject {
            int flags=1, mute_until;
            boolean show_previews, stories_muted, stories_hide_sender;
            Object android_sound;
        }
        static class TL_boolFalse extends TLObject {}
        static class TL_help_peerColors extends TLObject {}
        static class TL_help_getPeerColors extends TLObject { int hash; }
        static class TL_help_getPeerProfileColors extends TLObject { int hash; }
        static class TL_updates_getState extends TLObject {}
        static class TL_updates_state extends TLObject { int pts, date, seq, qts; }
        static class TL_messages_affectedMessages extends TLObject { int pts, pts_count; }
        static class InputPeer {}
        static class TL_inputPeerChannel extends InputPeer {}
        static class TL_messages_readHistory extends TLObject { InputPeer peer; int max_id; }
        static class TL_messages_readSavedHistory extends TL_messages_readHistory { InputPeer parent_peer; }
        static class TL_channels_readHistory extends TLObject { Object channel; int max_id; }
        static class TL_messages_readDiscussion extends TLObject { InputPeer peer; int msg_id, read_max_id; }
        static class EncryptedChat { long access_hash; int id; byte[] auth_key; }
        static class TL_encryptedChat extends EncryptedChat {}
        static class TL_inputEncryptedChat { int chat_id; long access_hash; }
        static class TL_messages_readEncryptedHistory extends TLObject { TL_inputEncryptedChat peer; int max_date; }
    }
    static class DialogObject {
        static boolean isEncryptedDialog(long id) { return false; }
        static int getEncryptedChatId(long id) { return 0; }
    }
    static class SystemClock { static long now; static long elapsedRealtime() { return now; } }
    static class Utilities {
        static final Utilities stageQueue = new Utilities();
        ArrayDeque<Runnable> tasks = new ArrayDeque<>();
        void postRunnable(Runnable r) { tasks.add(r); }
        void drain() { while (!tasks.isEmpty()) tasks.remove().run(); }
    }
    int currentAccount = 29;
    boolean updatingState;
    int saved, advanced, callbacks;
    interface Callback { void run(TLObject response, Error error); }
    List<TLObject> sent = new ArrayList<>();
    List<Callback> replies = new ArrayList<>();
    void sendRequest(TLObject request, Callback callback) { sent.add(request); replies.add(callback); }
    SessionTest getMessagesStorage() { return this; }
    SessionTest getConnectionsManager() { return this; }
    void setLastDateValue(int d) {} void setLastPtsValue(int p) {} void setLastSeqValue(int s) {} void setLastQtsValue(int q) {}
    int getLastDateValue() { return 0; } int getLastPtsValue() { return 0; } int getLastSeqValue() { return 0; } int getLastQtsValue() { return 0; }
    void processUpdatesQueue(int i, int j) {}
    void saveDiffParams(int s, int p, int d, int q) { saved++; }
    void processNewDifferenceParams(int a, int p, int c, int q) { advanced++; }
    TLRPC.InputPeer getInputPeer(long dialog) { return new TLRPC.InputPeer(); }
    Object getInputChannel(long dialog) { return null; }
    TLRPC.EncryptedChat getEncryptedChat(int id) { return null; }
    @STATE@
    static class TL_account {
        static class getNotifySettings extends TLObject { Object peer; }
        static class getReactionsNotifySettings extends TLObject {}
        static class getContactSignUpNotification extends TLObject {}
        static class TL_reactionNotificationsFromContacts {}
        static class TL_reactionsNotifySettings extends TLObject {
            Object messages_notify_from, stories_notify_from, sound;
            boolean show_previews;
        }
    }
    static class SharedPreferences {
        boolean contains(String key) { return false; }
        boolean getBoolean(String k, boolean d) { return d; }
        Editor edit() { return new Editor(); }
        static class Editor {
            Editor remove(String k) { return this; }
            Editor putBoolean(String k,boolean v) { return this; }
            Editor putInt(String k,int v) { return this; }
            Editor putString(String k,String v) { return this; }
            void apply() { writes++; }
            void commit() { writes++; }
        }
    }
    static class MessagesController {
        static SharedPreferences getNotificationsSettings(int a) { return new SharedPreferences(); }
    }
    static class AndroidUtilities {
        static final Utilities ui = new Utilities();
        static void runOnUIThread(Runnable r) { ui.postRunnable(r); }
    }
    static class NotificationCenter { static int notificationsSettingsUpdated; }
    static class PeerColors {
        static int TYPE_NAME, TYPE_PROFILE;
        int hash;
        boolean needUpdate() { return false; }
        static PeerColors fromTL(int kind, Object res) { return new PeerColors(); }
    }
    PeerColors peerColors, profilePeerColors;
    int loadingNotificationSettings;
    boolean loadingNotificationSignUpSettings, notificationSettingsFailed, enableJoined;
    static int writes, TYPE_REACTIONS_MESSAGES;
    SharedPreferences notificationsPreferences = new SharedPreferences(), mainPreferences = new SharedPreferences();
    UserConfig getUserConfig() { return UserConfig.getInstance(currentAccount); }
    SessionTest getNotificationsController() { return this; }
    SessionTest getNotificationsSettingsFacade() { return this; }
    SessionTest getNotificationCenter() { return this; }
    void postNotificationName(int key) {}
    void applySoundSettings(Object... args) {}
    void resetLoads() { @RESET@ }
    @NOTIFY@
    @COLORS@
    void settings(boolean sameUser) {
        writes = 0;
        replace(5000000001L);
        loadGlobalNotificationsSettings();
        checkPeerColors(true);
        reloadReactionsNotifySettings();
        assert sent.size() == 8;
        // Stale responses already queued on the UI, mixed with old requests dropped by the bridge.
        replies.get(0).run(new TLRPC.TL_peerNotifySettings(), null);
        replies.get(3).run(new TL_account.TL_reactionsNotifySettings(), null);
        replies.get(4).run(new TLRPC.TL_boolFalse(), null);
        replies.get(5).run(new TLRPC.TL_help_peerColors(), null);
        replies.get(7).run(new TL_account.TL_reactionsNotifySettings(), null);
        replace(sameUser ? 5000000001L : 9000000000L);
        resetLoads();
        loadGlobalNotificationsSettings();
        checkPeerColors(true);
        AndroidUtilities.ui.drain();
        assert sent.size()==15 && writes==0 && loadingNotificationSettings==4;
        assert loadingNotificationSignUpSettings && loadingPeerColors && loadingProfilePeerColors;
        for (int n=8; n<15; ++n) replies.get(n).run(null, new Error(500));
        AndroidUtilities.ui.drain();
        assert !getUserConfig().notificationsSettingsLoaded && !getUserConfig().notificationsSignUpSettingsLoaded;
        loadGlobalNotificationsSettings();
        checkPeerColors(true);
        assert sent.size()==22;
        for (int n=15; n<18; ++n) replies.get(n).run(new TLRPC.TL_peerNotifySettings(), null);
        replies.get(18).run(new TL_account.TL_reactionsNotifySettings(), null);
        replies.get(19).run(new TLRPC.TL_boolFalse(), null);
        replies.get(20).run(new TLRPC.TL_help_peerColors(), null);
        replies.get(21).run(new TLRPC.TL_help_peerColors(), null);
        AndroidUtilities.ui.drain();
        assert writes==7 && getUserConfig().notificationsSettingsLoaded && getUserConfig().notificationsSignUpSettingsLoaded;
        assert !loadingPeerColors && !loadingProfilePeerColors && enableJoined;
    }
    @READ@
    ArrayList<ReadTask> readTasks = new ArrayList<>(), repliesReadTasks = new ArrayList<>();
    HashMap<Long, ReadTask> readTasksMap = new HashMap<>();
    HashMap<String, ReadTask> threadsReadTasksMap = new HashMap<>();
    @FINISH@
    void enqueue(long dialogId, int maxPositiveId, long threadId, boolean readNow) {
        LocalAccountSession login = LocalAccountSession.capture(currentAccount);
        boolean createReadTask = true;
        int maxDate = 0;
        long monoForumPeerId = 0;
        @ENQUEUE@

    void replace(long owner) {
        UserConfig config = UserConfig.getInstance(currentAccount);
        config.id = owner;
        config.session++;
        updatingState = false; // logout clears this flag
    }
    final Utilities storageQueue = new Utilities();
    int opened, firstSyncs;
    void cleanupInternal(boolean reset) { assert reset; }
    void openDatabase(int attempt) { assert attempt == 1; opened++; }
    SessionTest getMessagesController() { return this; }
    void getDifference() { assert opened > firstSyncs; firstSyncs++; }
    @LOGIN_CLEANUP@
    void initialSync(boolean sameUser) {
        replace(5_000_000_001L);
        cleanup(true);
        assert firstSyncs == 0 && opened == 0;
        storageQueue.drain();
        assert opened == 1 && firstSyncs == 0;
        Utilities.stageQueue.drain();
        assert firstSyncs == 1;
        cleanup(true);
        storageQueue.drain();
        replace(sameUser ? 5_000_000_001L : 9_000_000_001L);
        Utilities.stageQueue.drain();
        assert firstSyncs == 1 : "old open callback must not synchronize another login";
        cleanup(true);
        storageQueue.drain();
        Utilities.stageQueue.drain();
        assert firstSyncs == 2 : "the replacement login must synchronize";
        cleanup(false);
        storageQueue.drain();
        Utilities.stageQueue.drain();
        assert firstSyncs == 2 : "logout is not a login";
    }
    void run(boolean sameUser) {
        loadCurrentState();
        assert sent.isEmpty();
        replace(5000000001L);
        loadCurrentState();
        Callback old = replies.get(0);
        Runnable pending = guardedPendingTask(LocalAccountSession.capture(currentAccount), () -> callbacks++);
        pending.run();
        enqueue(77, 22, 0, false);
        enqueue(77, 22, 1, false);
        enqueue(80, 23, 0, true);
        Utilities.stageQueue.drain();
        assert readTasks.size() == 1 && repliesReadTasks.size() == 1 && sent.size() == 2;
        enqueue(77, 99, 0, true);
        markDialogAsReadNow(77, 0);
        replace(sameUser ? 5000000001L : 9000000000L);
        loadCurrentState();
        pending.run();
        old.run(null, new Error(500));
        old.run(new TLRPC.TL_updates_state(), null);
        replies.get(1).run(new TLRPC.TL_messages_affectedMessages(), null);
        assert updatingState && saved == 0 && advanced == 0 && sent.size() == 3 && callbacks == 1;
        enqueue(77, 3, 0, false);
        Utilities.stageQueue.drain();
        assert readTasks.size() == 1 && sent.size() == 3;
        SystemClock.now += 6000;
        checkReadTasks();
        assert sent.size() == 4 && ((TLRPC.TL_messages_readHistory) sent.get(3)).max_id == 3;
        assert readTasks.isEmpty() && repliesReadTasks.isEmpty();
        replies.get(3).run(new TLRPC.TL_messages_affectedMessages(), null);
        assert advanced == 1;
        replies.get(2).run(null, new Error(500));
        assert sent.size() == 5 && updatingState;
        replies.get(4).run(new TLRPC.TL_updates_state(), null);
        assert saved == 1 && !updatingState;
        loadCurrentState();
        replies.get(5).run(null, new Error(-1000));
        assert sent.size() == 6 && !updatingState;
        loadCurrentState();
        replies.get(6).run(null, new Error(401));
        assert sent.size() == 7 && !updatingState;
    }
    public static void main(String[] args) {
        new SessionTest().run(false);
        UserConfig.accounts[29] = null;
        new SessionTest().run(true);
        for (boolean sameUser : new boolean[]{false, true}) {
            UserConfig.accounts[29] = null;
            new SessionTest().settings(sameUser);
            UserConfig.accounts[29] = null;
            new SessionTest().initialSync(sameUser);
        }
        System.out.println("PASS notification and peer color request retirement, queued UI rejection and failure retry");
        System.out.println("PASS first sync after database open, invalidated callback and new login (queue doubles)");
        System.out.println("PASS difference retries, pending tasks, delayed reads and slot 29 replacement / same-user login");
    }
}
"""


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--jdk", type=Path, required=True)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix="wegram-difference-") as temp:
        src = Path(temp, "SessionTest.java")
        src.write_text(fixture(), encoding="utf-8")
        subprocess.run([args.jdk / "bin/javac", "-encoding", "UTF-8", "-d", temp, src], check=True, timeout=45)
        subprocess.run([args.jdk / "bin/java", "-ea", "-cp", temp, "SessionTest"], check=True, timeout=35)
