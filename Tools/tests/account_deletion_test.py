"""Non-network tests of the production permanent-deletion gate and TL payload."""
from pathlib import Path
from tempfile import TemporaryDirectory
import argparse
import re
import sqlite3
import subprocess
import xml.etree.ElementTree as ET

def block(source, signature):
    start = source.index(signature)
    i = source.index("{", start)
    depth = 1
    while depth:
        i += 1
        depth += (source[i] == "{") - (source[i] == "}")
    return source[start:i + 1]

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", type=Path, required=True)
    parser.add_argument("--jdk", type=Path, required=True)
    args = parser.parse_args()
    app = args.repo / "TMessagesProj" / "src" / "main"
    src = app / "java" / "org" / "telegram"
    flow = (src / "ui" / "AccountDeletionActivity.java").read_text(encoding="utf-8")
    row = (src / "ui" / "UserInfoActivity.java").read_text(encoding="utf-8")
    controller = (src / "messenger" / "MessagesController.java").read_text(encoding="utf-8")
    config = (src / "messenger" / "UserConfig.java").read_text(encoding="utf-8")
    local = (src / "messenger" / "WegramLocal.java").read_text(encoding="utf-8")
    folders = (src / "messenger" / "WegramContactFolders.java").read_text(encoding="utf-8")
    tokens = (src / "messenger" / "AuthTokensHelper.java").read_text(encoding="utf-8")
    tl = (src / "tgnet" / "tl" / "TL_account.java").read_text(encoding="utf-8")

    keys = set(re.findall(r"R\.string\.(WgDelete\w+)", flow + row))
    resources = app / "res"
    for locale in ("values", "values-zh", "values-zh-rCN", "values-zh-rTW"):
        result = ET.parse(resources / locale / "wegram_account_deletion.xml").getroot()
        actual = [n.attrib["name"] for n in result if n.text and n.text.strip()]
        assert set(actual) == keys and len(actual) == len(keys), locale
        assert "%1$s" in next(n.text for n in result if n.attrib["name"] == "WgDeleteConfirmMessage")
    assert "0x418d4e0b" in block(tl, "public static class deleteAccount extends")
    assert "clearConfig(true, 0, null)" in block(config, "public void clearConfig()")
    clear_config = block(config, "private boolean clearConfig(boolean")
    assert re.search(r"if\s*\(clearSharedConfigWhenLast\s*&&\s*getActivatedAccountsCount\(\)\s*==\s*0\)\s*\{\s*SharedConfig\.clearConfig\(\);", clear_config)
    assert clear_config.index("!persistDeletedSlotPreferences()") < clear_config.index("currentUser = null")
    assert "getUserConfig().clearConfig();" in block(controller, "public void performLogout(int type)")
    assert "bindRequestToGuid(token, classGuid)" in block(flow, "private void checkPasswordState")
    assert "password.has_password" in block(flow, "private void checkPasswordState")
    assert "SRPHelper.startCheck" in block(flow, "private void derivePasswordProof")
    assert "password != null" in block(tl, "public static class deleteAccountAuthenticated")
    assert flow.count("new TL_account.deleteAccountAuthenticated()") == 1
    assert flow.count(".setPositiveButton(text(context, R.string.WgDeleteMyAccount), null)") == 2
    assert "WgDeleteUsernameUnavailable" in flow
    assert "LocaleController.formatPluralString(\"Seconds\", seconds)" in flow
    assert "getMessagesController().performConfirmedAccountDeletion(userId, sessionId," in flow
    assert "WegramLocal.resumeConfirmedDeletions()" in (src / "messenger/ApplicationLoader.java").read_text(encoding="utf-8")
    assert "TextUtils.equals(input.getText(), keyword)" in block(flow, "private void showFinalConfirmation")
    assert row.index("items.add(InfoCell.Factory.of(BUTTON_LOGOUT") < row.index("items.add(InfoCell.Factory.of(BUTTON_DELETE_ACCOUNT")

    java = STUBS.replace("/* TL_REQUEST */", block(tl, "public static class deleteAccountAuthenticated"))
    java = java.replace("/* SLOT_CLEANUP */", "\n".join(block(controller, signature) for signature in [
        "public void performConfirmedAccountDeletion", "boolean logoutDeletedAccountIfCurrent",
    ]))
    java = java.replace("/* SLOT_PREFERENCES */", block(config, "private boolean persistDeletedSlotPreferences()"))
    deletion = local[local.index("private static final long DELETION_RETRY_DELAY"):local.index("public static long owner")]
    assert "written &= WegramListBackgrounds.clearDeletedOwner(userId);" in deletion
    assert deletion.index("BotAccountState.clearDeletedOwner(userId)") < deletion.index('"bot_biometry"')
    java = java.replace("/* PREF_CLEANUP */", deletion.replace("org.telegram.ui.bots.BotAccountState", "BotAccountState"))
    java = java.replace("/* FOLDER_CLEANUP */", block(folders, "static boolean clearDeletedOwner"))
    java = java.replace("/* TOKEN_CLEANUP */", "\n".join(block(tokens, signature) for signature in [
        "private static TLRPC.TL_auth_authorization decodeLogInToken", "static synchronized boolean clearDeletedLogInTokens",
    ]))
    java = java.replace("/* FLOW */", "\n".join(block(flow, signature) for signature in [
        "private boolean isSameSession", "private boolean isTargetActive", "private boolean canStart",
        "private void submitDeletion", "private static int messageFor", "private static int waitSeconds",
    ]))
    suffix = ".exe" if (args.jdk / "bin" / "javac.exe").exists() else ""
    with TemporaryDirectory() as tmp:
        root = Path(tmp)
        f = root / "DeletionGateTest.java"
        f.write_text(java, encoding="utf-8")
        subprocess.run([str(args.jdk / "bin" / ("javac" + suffix)), "-encoding", "UTF-8", "-d", tmp, str(f)], check=True)
        subprocess.run([str(args.jdk / "bin" / ("java" + suffix)), "-cp", tmp, "DeletionGateTest"], check=True)
    print(f"Localization and deletion wiring assertions passed across {len(keys)} resources in four locales.")

    # Run the exact CREATE TABLE expressions and deletion predicate against real host SQLite.
    names = dict(re.findall(r'private static final String (FOLDERS|MEMBERS) = "([^"]+)";', folders))
    schema = block(folders, "public void onCreate(SQLiteDatabase db)")
    deletion = block(folders, "static boolean clearDeletedOwner")
    predicate = re.search(r'db\.delete\(FOLDERS, "([^"]+)"', deletion).group(1)
    with sqlite3.connect(":memory:") as connection:
        connection.execute("PRAGMA foreign_keys=ON")
        for expression in re.findall(r'db\.execSQL\((.*?)\);', schema, flags=re.S):
            sql = "".join(value if value else names[symbol]
                          for value, symbol in re.findall(r'"([^"]*)"|\b(FOLDERS|MEMBERS)\b', expression))
            connection.execute(sql)
        connection.executemany("INSERT INTO contact_folders VALUES (?, ?, ?, 0)", [(1, 111, "A"), (2, 222, "B"), (3, 111, "A2")])
        connection.executemany("INSERT INTO contact_folder_members VALUES (?, 77, 0)", [(1,), (2,), (3,)])
        with connection:
            connection.execute("DELETE FROM " + names["FOLDERS"] + " WHERE " + predicate, (111,))
        assert connection.execute("SELECT _id,owner_id FROM contact_folders").fetchall() == [(2, 222)]
        assert connection.execute("SELECT folder_id,user_id FROM contact_folder_members").fetchall() == [(2, 77)]
    print("Host SQLite verified original schema and owner-scoped ON DELETE CASCADE; Android SQLite API remains stubbed in Java tests.")

STUBS = r'''
import java.util.*;

public final class DeletionGateTest {
    static int checks;
    static void check(boolean result) {
        checks++;
        if (!result) throw new AssertionError("check " + checks);
    }
    static final class InputSerializedData {}
    static final class OutputSerializedData {
        final List<Object> tokens = new ArrayList<>();
        void writeInt32(int value) { tokens.add(value); }
        void writeString(String value) { tokens.add(value); }
    }
    static class TLObject {
        public TLObject deserializeResponse(InputSerializedData stream, int constructor, boolean exception) { return null; }
        public void serializeToStream(OutputSerializedData stream) {}
    }
    static final class TLRPC {
        static class Bool extends TLObject {
            static Bool TLdeserialize(InputSerializedData stream, int constructor, boolean exception) {
                return constructor == 0x997275b5 ? new TL_boolTrue() : new Bool();
            }
        }
        static class TL_boolTrue extends Bool {}
        static class TL_error {
            final String text;
            TL_error(String text) { this.text = text; }
        }
        static class InputCheckPasswordSRP extends TLObject {}
        static class TL_inputCheckPasswordSRP extends InputCheckPasswordSRP {
            public void serializeToStream(OutputSerializedData stream) { stream.writeInt32(0xd27ff082); }
        }
        static class User { long id; User(long id) { this.id = id; } }
        static class auth_Authorization {
            static auth_Authorization TLdeserialize(SerializedData stream,int constructor,boolean exception) {
                return new TL_auth_authorization(new User(Long.parseLong(stream.value)));
            }
        }
        static class TL_auth_authorization extends auth_Authorization {
            User user;
            TL_auth_authorization(User user) { this.user = user; }
        }
    }
    static final class TL_account {
        /* TL_REQUEST */
    }
    static final class UserConfig {
        static final int MAX_ACCOUNT_COUNT = 10;
        static int selectedAccount = 2;
        final int currentAccount = 2;
        final SharedPreferences preferences = new SharedPreferences();
        long uid = 111;
        String session = "first";
        boolean loaded = true;
        static UserConfig getAccountForDisplay(int account) {
            check(account == 2);
            UserConfig config = MessagesController.slot.config;
            config.loaded = true;
            return config;
        }
        boolean isClientActivated() { return loaded && uid > 0; }
        long getClientUserId() { return loaded ? uid : 0; }
        String getNotificationSessionId() { return loaded ? session : ""; }
        boolean matchesLoginSession(long owner, String captured) {
            return loaded && uid == owner && captured != null && captured.equals(session);
        }
        SharedPreferences getPreferences() { return preferences; }
        boolean clearConfigForConfirmedDeletion(long owner, String captured) {
            if (!matchesLoginSession(owner, captured) || !persistDeletedSlotPreferences()) return false;
            uid = 0;
            return true;
        }
        /* SLOT_PREFERENCES */
    }
    static final class WegramLocal {
        /* PREF_CLEANUP */
    }
    static final class LegacyForwardErrors {
        static void cleanup(Context context) {}
    }
    static final class BotAccountState { static boolean clearDeletedOwner(long id) { check(id==111); return true; } }
    static final class FeedReports { static boolean clearDeletedOwner(long id) { check(id==111); return true; } }
    static final class WegramListBackgrounds { static boolean clearDeletedOwner(long id) { check(id==111); return true; } }
    static final class WegramMassSpam {
        static final Set<Long> owners = new HashSet<>(List.of(111L,222L));
        static boolean failOnce = true;
        static boolean clearDeletedOwner(long id) {
            check(id==111);
            if (failOnce) { failOnce = false; return false; }
            owners.remove(id);
            return true;
        }
    }
    static final class SharedPreferences {
        final Map<String,Object> data = new HashMap<>(), disk = new HashMap<>();
        int failWrites;
        boolean getBoolean(String k, boolean alternative) { return (boolean) data.getOrDefault(k, alternative); }
        int getInt(String k, int alternative) { return (int) data.getOrDefault(k, alternative); }
        String getString(String k, String alternative) { return (String) data.getOrDefault(k, alternative); }
        Map<String,?> getAll() { return new HashMap<>(data); }
        Editor edit() { return new Editor(); }
        class Editor {
            boolean clearFirst;
            final Map<String,Object> writes = new HashMap<>();
            Editor clear() { clearFirst = true; return this; }
            Editor remove(String k) { writes.put(k,null); return this; }
            Editor putString(String k,String v) { writes.put(k,v); return this; }
            Editor putBoolean(String k,boolean v) { writes.put(k,v); return this; }
            Editor putInt(String k,int v) { writes.put(k,v); return this; }
            boolean commit() {
                Map<String,Object> previous = new HashMap<>(data);
                if (clearFirst) data.clear();
                writes.forEach((key, value) -> { if (value == null) data.remove(key); else data.put(key, value); });
                if (previous.equals(data)) return true;  // Old Android can skip unchanged writes.
                if (failWrites > 0) { failWrites--; return false; }
                disk.clear(); disk.putAll(data);
                return true;
            }
            void apply() { commit(); }
        }
        void restart() { data.clear(); data.putAll(disk); }
    }
    static final class Utilities {
        interface Callback<T> { void run(T value); }
        static final Queue globalQueue = new Queue();
        static String hexToBytes(String value) { return value; }
    }
    static final class Queue {
        final ArrayDeque<Runnable> immediate = new ArrayDeque<>(), delayed = new ArrayDeque<>();
        void postRunnable(Runnable r) { immediate.add(r); }
        void postRunnable(Runnable r,long delay) { check(delay > 0); delayed.add(r); }
        void drain() { while (!immediate.isEmpty()) immediate.remove().run(); }
        void retry() { immediate.addAll(delayed); delayed.clear(); drain(); }
    }
    static final class FileLog { static void e(String msg) {} }
    static final class TextUtils { static boolean isEmpty(String value) { return value == null || value.isEmpty(); } }
    static final class SQLiteDatabase {
        final Map<Long,Set<Long>> owners = new HashMap<>();
        boolean failWrite, transaction, success;
        long deleteOwner;
        void beginTransaction() { check(!transaction); transaction = true; success = false; }
        int delete(String table, String predicate, String[] args) {
            check(transaction && table.equals("contact_folders") && predicate.equals("owner_id = ?"));
            if (failWrite) { failWrite = false; throw new IllegalStateException("fake disk failure"); }
            deleteOwner = Long.parseLong(args[0]);
            return owners.getOrDefault(deleteOwner, Set.of()).size();
        }
        void setTransactionSuccessful() { success = true; }
        void endTransaction() {
            if (success) owners.remove(deleteOwner);
            transaction = false;
        }
        SQLiteDatabase getWritableDatabase() { return this; }
    }
    static final class WegramContactFolders {
        static final String FOLDERS = "contact_folders";
        static final class DatabaseHolder { static final SQLiteDatabase INSTANCE = new SQLiteDatabase(); }
        static String decimal(long owner) { return Long.toString(owner); }
        static void clearDeletedOwnerAsync(long owner, Utilities.Callback<Boolean> completion) {
            Utilities.globalQueue.postRunnable(() -> completion.run(clearDeletedOwner(owner)));
        }
        /* FOLDER_CLEANUP */
    }
    static final class SerializedData {
        final String value;
        SerializedData(String value) { this.value = value; }
        int readInt32(boolean exception) { return 0x01; }
        void cleanup() {}
    }
    static final class AuthTokensHelper {
        /* TOKEN_CLEANUP */
    }
    static final class WegramUnrepliedStore {
        static final Set<Long> owners = new HashSet<>(List.of(111L, 222L));
        static void clearDeletedOwnerAsync(long owner, Utilities.Callback<Boolean> callback) {
            Utilities.globalQueue.postRunnable(() -> {
                owners.remove(owner);
                callback.run(true);
            });
        }
    }
    static final class WegramNewsFollowing {
        static final Set<Long> owners = new HashSet<>(List.of(111L, 222L));
        static void clearDeletedOwner(long owner, Utilities.Callback<Boolean> callback) {
            Utilities.globalQueue.postRunnable(() -> {
                owners.remove(owner);
                callback.run(true);
            });
        }
    }
    static final class WegramDeletedDialogsCleanup {
        static final String FAILURE_STORE = "deleted_dialog_cleanup";
    }
    static final class WegramPrivateChatProtectionStore {
        static final String SECTION = "private_chat_protection";
    }
    static final class QuickReplyStore {
        static void clearDeletedOwner(long owner, Utilities.Callback<Boolean> callback) {
            callback.run(WegramLocal.deleteOwnerSettings("quick_replies", owner));
        }
    }
    static final class ConnectionsManager {
        void cleanup(boolean resetKeys) { check(!resetKeys); }
    }
    static final class MessagesController {
        static MessagesController slot;
        final int currentAccount = 2;
        final UserConfig config;
        int clears;
        MessagesController(UserConfig config) { this.config = config; slot = this; }
        static MessagesController getInstance(int account) { check(account == 2); return slot; }
        UserConfig getUserConfig() { return config; }
        ConnectionsManager getConnectionsManager() { return new ConnectionsManager(); }
        void performLogout(int type) {
            check(type == 1);
            config.uid = 0;
            finishLogout();
        }
        void finishLogout() {
            check(config.uid == 0);
            clears++;
        }
        /* SLOT_CLEANUP */
    }
    static final class Context {
        static final int MODE_PRIVATE = 0;
        final Map<String,SharedPreferences> files = new HashMap<>();
        boolean failDelete;
        SharedPreferences getSharedPreferences(String name,int mode) { return files.computeIfAbsent(name, key -> new SharedPreferences()); }
        boolean deleteSharedPreferences(String name) {
            if (failDelete) return false;
            files.remove(name);
            return true;
        }
        void restart() { files.values().forEach(SharedPreferences::restart); }
    }
    static final class Build {
        static final class VERSION { static int SDK_INT = 23; }
        static final class VERSION_CODES { static final int N = 24; }
    }
    static final class Toast {
        static final int LENGTH_LONG = 1;
        static int shown, pending;
        static Toast makeText(Context context, String message, int length) {
            check(message.equals("Account permanently deleted") || message.equals("Local cleanup pending"));
            if (message.equals("Local cleanup pending")) pending++;
            return new Toast();
        }
        void show() { shown++; }
    }
    static final class ApplicationLoader {
        static final Context applicationContext = new Context();
        static boolean online = true;
        static boolean isNetworkOnline() { return online; }
    }
    static final class AndroidUtilities {
        static void runOnUIThread(Runnable callback) { callback.run(); }
    }
    static final class R {
        static final class string {
            static final int WgDeleteAccountChanged = 1, WgDeleteInProgress = 2, WgDeleteOffline = 3,
                WgDeletePasswordInvalid = 4, WgDeletePasswordChanged = 5, WgDeleteSecurityWait = 6,
                WgDeleteRateLimited = 7, WgDeleteRequestFailed = 8, WgDeleteSucceeded = 9, WgDeleteCleanupPending = 10;
        }
    }
    interface Callback { void complete(TLObject result, TLRPC.TL_error error); }
    static final class Connections {
        int sent;
        Callback pending;
        TLObject request;
        void sendRequest(TLObject request, Callback callback, int flags) {
            sent++;
            this.request = request;
            pending = callback;
        }
    }
    static final class AccountDeletionActivity {
        final long userId;
        final String sessionId;
        final UserConfig config;
        final int currentAccount = 2;
        final MessagesController controller;
        final Connections connections = new Connections();
        static final int REQUEST_FLAGS = 1026;
        static final Map<Integer, AccountDeletionActivity> submittedDeletions = new HashMap<>();
        boolean working;
        boolean active = true;
        int lastProblem;
        AccountDeletionActivity(UserConfig config) {
            this.config = config;
            userId = config.uid;
            sessionId = config.session;
            controller = MessagesController.slot != null && MessagesController.slot.config == config
                    ? MessagesController.slot : new MessagesController(config);
        }
        UserConfig getUserConfig() { return config; }
        MessagesController getMessagesController() { return controller; }
        Connections getConnectionsManager() { return connections; }
        boolean isUiActive() { return active; }
        void setWorking(boolean value) { working = value; }
        void showProblem(int id) { lastProblem = id; }
        void showRequestProblem(TLRPC.TL_error error) { showProblem(messageFor(error)); }
        static String text(Context context, int id) {
            if (id == R.string.WgDeleteSucceeded) return "Account permanently deleted";
            if (id == R.string.WgDeleteCleanupPending) return "Local cleanup pending";
            return "";
        }
        /* FLOW */
    }
    public static void main(String[] args) {
        for (String section : new String[]{"notes", "targets", "managed_folder", "forward_errors", "chat_behavior"}) {
            WegramLocal.settings(section, 111).edit().putInt("x", 1).commit();
            WegramLocal.settings(section, 222).edit().putInt("x", 2).commit();
        }
        WegramLocal.settings("download", 0).edit().putInt("user_111", 0).putInt("user_222", 7).putBoolean("migrated", true).commit();
        WegramLocal.settings("notification_scope", 0).edit().putBoolean("all", false).commit();
        WegramLocal.settings("quick_replies", 111).edit().putString("text", "old template").commit();
        WegramLocal.settings("quick_replies", 222).edit().putString("text", "retained template").commit();
        var folders = WegramContactFolders.DatabaseHolder.INSTANCE;
        folders.owners.put(111L, Set.of(1L, 3L));
        folders.owners.put(222L, Set.of(2L));
        var login = ApplicationLoader.applicationContext.getSharedPreferences("saved_tokens_login", 0);
        login.edit().putInt("count", 4).putString("log_in_token_0", "111").putString("log_in_token_1", "222")
                .putString("log_in_token_2", "invalid").putString("log_in_token_3", "111").commit();
        var loggedOut = ApplicationLoader.applicationContext.getSharedPreferences("saved_tokens", 0);
        loggedOut.edit().putString("anonymous", "keep").commit();
        UserConfig regular = new UserConfig();
        new MessagesController(regular).performLogout(1);
        Utilities.globalQueue.drain();
        check(regular.uid == 0 && folders.owners.containsKey(111L) && login.getInt("count", 0) == 4);
        check(WegramLocal.settings("notes", 111).data.containsKey("x") && WegramLocal.deletionJournal().data.isEmpty());
        UserConfig original = new UserConfig();
        AccountDeletionActivity page = new AccountDeletionActivity(original);
        ApplicationLoader.online = false;
        page.submitDeletion(null);
        check(page.connections.sent == 0 && page.lastProblem == R.string.WgDeleteOffline);
        ApplicationLoader.online = true;
        UserConfig.selectedAccount = 3;
        page.submitDeletion(null);
        check(page.connections.sent == 0 && page.lastProblem == R.string.WgDeleteAccountChanged);
        UserConfig.selectedAccount = 2;
        page.active = false;
        page.submitDeletion(null);
        check(page.connections.sent == 0);
        page.active = true;
        original.session = "changed";
        page.submitDeletion(null);
        check(page.connections.sent == 0 && original.uid == 111);
        original.session = "first";
        page.submitDeletion(null);
        check(page.connections.sent == 1 && page.working);
        OutputSerializedData plain = new OutputSerializedData();
        page.connections.request.serializeToStream(plain);
        check(plain.tokens.equals(List.of(0xa2c0cf74, 0, "")));
        AccountDeletionActivity duplicate = new AccountDeletionActivity(original);
        duplicate.submitDeletion(null);
        check(duplicate.connections.sent == 0 && duplicate.lastProblem == R.string.WgDeleteInProgress);
        page.connections.pending.complete(new TLRPC.Bool(), null);
        check(page.controller.clears == 0 && original.uid == 111 && !page.working);
        page.submitDeletion(null);
        page.connections.pending.complete(null, new TLRPC.TL_error("2FA_CONFIRM_WAIT_604800"));
        check(page.controller.clears == 0 && page.lastProblem == R.string.WgDeleteSecurityWait);
        page.submitDeletion(new TLRPC.TL_inputCheckPasswordSRP());
        OutputSerializedData secure = new OutputSerializedData();
        page.connections.request.serializeToStream(secure);
        check(secure.tokens.equals(List.of(0xa2c0cf74, 1, "", 0xd27ff082)));
        page.connections.pending.complete(new TLRPC.TL_boolTrue(), new TLRPC.TL_error("PASSWORD_HASH_INVALID"));
        check(page.controller.clears == 0 && page.lastProblem == R.string.WgDeletePasswordInvalid);
        check(WegramLocal.deletionJournal().data.isEmpty() && folders.owners.containsKey(111L) && login.getInt("count", 0) == 4);

        page.submitDeletion(null);
        Callback delayed = page.connections.pending;
        original.uid = 222;
        original.session = "replacement";
        AccountDeletionActivity replacement = new AccountDeletionActivity(original);
        replacement.submitDeletion(null);
        check(replacement.working && replacement.connections.sent == 1);
        folders.failWrite = true;
        login.failWrites = 1;
        delayed.complete(new TLRPC.TL_boolTrue(), null);
        Utilities.globalQueue.drain();
        check(page.controller.clears == 0 && original.uid == 222 && WegramLocal.settings("notes", 222).data.size() == 1);
        check(replacement.working && AccountDeletionActivity.submittedDeletions.get(2) == replacement);
        check(Toast.shown == 1 && Toast.pending == 1 && folders.owners.containsKey(111L));
        check(WegramLocal.deletionJournal().disk.containsKey("111") && login.disk.get("count").equals(4));
        check(WegramMassSpam.owners.contains(111L) && !WegramMassSpam.failOnce);
        check(WegramLocal.settings("quick_replies", 111).disk.isEmpty());

        // Simulate interruption after partial cleanup. The new process only has committed markers.
        Utilities.globalQueue.delayed.clear();
        WegramLocal.deletionWriteRetries.clear();
        WegramLocal.runningDeletions.clear();
        ApplicationLoader.applicationContext.restart();
        WegramLocal.resumeConfirmedDeletions();
        Utilities.globalQueue.drain();
        check(!folders.owners.containsKey(111L) && folders.owners.get(222L).equals(Set.of(2L)));
        check(WegramUnrepliedStore.owners.equals(Set.of(222L)) && WegramNewsFollowing.owners.equals(Set.of(222L)));
        check(WegramMassSpam.owners.equals(Set.of(222L)));
        check(login.disk.equals(Map.of("count", 2,"log_in_token_0", "222", "log_in_token_1", "invalid")));
        check(WegramLocal.deletionJournal().disk.isEmpty() && loggedOut.disk.equals(Map.of("anonymous", "keep")));
        check(page.controller.clears == 0 && replacement.controller.clears == 0 && original.uid == 222);
        check(WegramLocal.settings("quick_replies", 222).disk.equals(Map.of("text", "retained template")));
        replacement.connections.pending.complete(null, new TLRPC.TL_error("PASSWORD_HASH_INVALID"));

        original.uid = 111;
        original.session = "first";
        page.submitDeletion(null);
        original.session = "new login for same ID";
        page.connections.pending.complete(new TLRPC.TL_boolTrue(), null);
        Utilities.globalQueue.drain();
        check(page.controller.clears == 0 && original.uid == 111 && Toast.shown == 2 && Toast.pending == 1);

        // In-process retry must force a write when Android memory was modified despite a failed commit.
        var notes = WegramLocal.settings("notes", 111);
        notes.edit().putInt("x", 1).commit();
        notes.failWrites = 1;
        original.session = "first";
        page.submitDeletion(null);
        UserConfig.selectedAccount = 3;
        page.active = false;
        page.connections.pending.complete(new TLRPC.TL_boolTrue(), null);
        Utilities.globalQueue.drain();
        check(page.controller.clears == 1 && original.uid == 0 && UserConfig.selectedAccount == 3 && Toast.pending == 2);
        check(notes.disk.containsKey("x") && WegramLocal.deletionJournal().disk.containsKey("111"));
        Utilities.globalQueue.retry();
        check(notes.disk.isEmpty() && WegramLocal.deletionJournal().disk.isEmpty());
        for (String section : new String[]{"notes", "targets", "managed_folder", "forward_errors", "chat_behavior"}) {
            check(WegramLocal.settings(section, 111).data.isEmpty());
            check(WegramLocal.settings(section, 222).data.get("x").equals(2));
        }
        check(WegramLocal.settings("download", 0).data.equals(Map.of("user_222", 7, "migrated", true)));
        check(WegramLocal.settings("notification_scope", 0).data.equals(Map.of("all", false)));

        Build.VERSION.SDK_INT = 24;
        var context = ApplicationLoader.applicationContext;
        var file = WegramLocal.settings("notes", 777);
        file.edit().putString("private", "owner note").commit();
        context.failDelete = true;
        check(!WegramLocal.deleteOwnerSettings("notes", 777) && !file.disk.containsKey("private"));
        context.failDelete = false;
        check(WegramLocal.deleteOwnerSettings("notes", 777) && !context.files.containsKey("wegram_notes_777"));
        check(context.files.containsKey("wegram_notes_222"));
        Build.VERSION.SDK_INT = 23;

        // A crash before the initial local logout is recovered only for the captured session.
        original.uid = 111;
        original.session = "first";
        MessagesController.slot = page.controller;
        WegramLocal.recordConfirmedDeletion(111, 2, "first");
        WegramLocal.resumeConfirmedDeletions();
        Utilities.globalQueue.drain();
        check(original.uid == 0 && page.controller.clears == 2 && WegramLocal.deletionJournal().disk.isEmpty());
        original.uid = 111;
        notes.edit().putInt("x", 3).commit();
        WegramLocal.deletionJournal().failWrites = 1;
        page.controller.performConfirmedAccountDeletion(111, "first", result -> check(!result));
        Utilities.globalQueue.drain();
        check(page.controller.clears == 2 && original.uid == 111 && notes.disk.containsKey("x"));
        check(WegramLocal.deletionJournal().disk.isEmpty() && !Utilities.globalQueue.delayed.isEmpty());
        Utilities.globalQueue.retry();
        check(page.controller.clears == 3 && original.uid == 0 && notes.disk.isEmpty() && WegramLocal.deletionJournal().disk.isEmpty());
        // An unloaded sleeping slot must still load persisted UserConfig before logout recovery.
        original.uid = 111;
        original.session = "first";
        original.loaded = false;
        WegramLocal.recordConfirmedDeletion(111, 2, "first");
        WegramLocal.resumeConfirmedDeletions();
        Utilities.globalQueue.drain();
        check(original.loaded && original.uid == 0 && page.controller.clears == 4 && WegramLocal.deletionJournal().disk.isEmpty());

        // A failed slot write must leave the deletion journal and owner data durable for restart.
        original.uid = 111;
        original.session = "first";
        original.preferences.edit().putString("user", "persisted user").commit();
        notes.edit().putInt("x", 9).commit();
        original.preferences.failWrites = 1;
        page.controller.performConfirmedAccountDeletion(111, "first", result -> check(!result));
        Utilities.globalQueue.drain();
        check(page.controller.clears == 4 && original.uid == 111 && notes.disk.containsKey("x"));
        check(original.preferences.disk.containsKey("user") && WegramLocal.deletionJournal().disk.containsKey("111"));
        Utilities.globalQueue.delayed.clear();
        original.preferences.restart();
        WegramLocal.resumeConfirmedDeletions();
        Utilities.globalQueue.drain();
        check(page.controller.clears == 5 && original.uid == 0 && original.preferences.disk.isEmpty());
        check(notes.disk.isEmpty() && WegramLocal.deletionJournal().disk.isEmpty());
        check(AccountDeletionActivity.messageFor(new TLRPC.TL_error("SRP_ID_INVALID")) == R.string.WgDeletePasswordChanged);
        check(AccountDeletionActivity.messageFor(new TLRPC.TL_error("SESSION_TOO_FRESH_900")) == R.string.WgDeleteSecurityWait);
        check(AccountDeletionActivity.messageFor(new TLRPC.TL_error("FLOOD_WAIT_60")) == R.string.WgDeleteRateLimited);
        check(AccountDeletionActivity.messageFor(null) == R.string.WgDeleteRequestFailed);
        check(AccountDeletionActivity.waitSeconds(new TLRPC.TL_error("2FA_CONFIRM_WAIT_604800")) == 604800);
        check(AccountDeletionActivity.waitSeconds(new TLRPC.TL_error("FLOOD_PREMIUM_WAIT_75")) == 75);
        check(AccountDeletionActivity.waitSeconds(new TLRPC.TL_error("2FA_RECENT_CONFIRM")) == 0);
        check(AccountDeletionActivity.waitSeconds(new TLRPC.TL_error("FLOOD_WAIT_2147483648")) == 0);
        System.out.println(checks + " permanent-deletion request, guard and targeted-cleanup assertions passed.");
    }
}
'''

if __name__ == "__main__":
    main()
