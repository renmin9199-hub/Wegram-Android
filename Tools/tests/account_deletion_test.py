"""Non-network tests of the production permanent-deletion gate and TL payload."""
from pathlib import Path
from tempfile import TemporaryDirectory
import argparse
import re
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
    tl = (src / "tgnet" / "tl" / "TL_account.java").read_text(encoding="utf-8")

    keys = set(re.findall(r"R\.string\.(WgDelete\w+)", flow + row))
    resources = app / "res"
    for locale in ("values", "values-zh", "values-zh-rCN", "values-zh-rTW"):
        result = ET.parse(resources / locale / "wegram_account_deletion.xml").getroot()
        actual = [n.attrib["name"] for n in result if n.text and n.text.strip()]
        assert set(actual) == keys and len(actual) == len(keys), locale
        assert "%1$s" in next(n.text for n in result if n.attrib["name"] == "WgDeleteConfirmMessage")
    assert "0x418d4e0b" in block(tl, "public static class deleteAccount extends")
    assert "clearConfig(true)" in block(config, "public void clearConfig()")
    assert "if (!hasActivated && clearSharedConfigWhenLast)" in block(config, "void clearConfig(boolean")
    assert "bindRequestToGuid(token, classGuid)" in block(flow, "private void checkPasswordState")
    assert "password.has_password" in block(flow, "private void checkPasswordState")
    assert "SRPHelper.startCheck" in block(flow, "private void derivePasswordProof")
    assert "password != null" in block(tl, "public static class deleteAccountAuthenticated")
    assert flow.count("new TL_account.deleteAccountAuthenticated()") == 1
    assert flow.count(".setPositiveButton(text(context, R.string.WgDeleteMyAccount), null)") == 2
    assert "WgDeleteUsernameUnavailable" in flow
    assert "LocaleController.formatPluralString(\"Seconds\", seconds)" in flow
    assert "if (getMessagesController().performConfirmedAccountDeletion(userId, sessionId))" in flow
    assert "TextUtils.equals(input.getText(), keyword)" in block(flow, "private void showFinalConfirmation")
    assert row.index("items.add(InfoCell.Factory.of(BUTTON_LOGOUT") < row.index("items.add(InfoCell.Factory.of(BUTTON_DELETE_ACCOUNT")

    java = STUBS.replace("/* TL_REQUEST */", block(tl, "public static class deleteAccountAuthenticated"))
    java = java.replace("/* SLOT_CLEANUP */", block(controller, "public boolean performConfirmedAccountDeletion"))
    java = java.replace("/* PREF_CLEANUP */", block(local, "static void clearDeletedAccountData"))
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
    }
    static final class TL_account {
        /* TL_REQUEST */
    }
    static final class UserConfig {
        static int selectedAccount = 2;
        long uid = 111;
        String session = "first";
        boolean isClientActivated() { return uid > 0; }
        long getClientUserId() { return uid; }
        String getNotificationSessionId() { return session; }
    }
    static final class WegramLocal {
        static final Map<String, Map<String, Object>> map = new HashMap<>();
        static Pref settings(String section, long uid) {
            return new Pref(map.computeIfAbsent(section + ":" + uid, s -> new HashMap<>()));
        }
        static final class Pref {
            final Map<String, Object> data;
            Pref(Map<String, Object> data) { this.data = data; }
            Pref edit() { return this; }
            Pref clear() { data.clear(); return this; }
            Pref remove(String key) { data.remove(key); return this; }
            void apply() {}
        }
        /* PREF_CLEANUP */
    }
    static final class MessagesController {
        final UserConfig config;
        int clears;
        MessagesController(UserConfig config) { this.config = config; }
        UserConfig getUserConfig() { return config; }
        void performLogout(int type, boolean clearSharedConfigWhenLast) {
            check(type == 0 && !clearSharedConfigWhenLast);
            clears++;
            config.uid = 0;
        }
        /* SLOT_CLEANUP */
    }
    static final class Context {}
    static final class Toast {
        static final int LENGTH_LONG = 1;
        static int shown;
        static Toast makeText(Context context, String message, int length) {
            check(message.equals("Account permanently deleted"));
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
                WgDeleteRateLimited = 7, WgDeleteRequestFailed = 8, WgDeleteSucceeded = 9;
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
            controller = new MessagesController(config);
        }
        UserConfig getUserConfig() { return config; }
        MessagesController getMessagesController() { return controller; }
        Connections getConnectionsManager() { return connections; }
        boolean isUiActive() { return active; }
        void setWorking(boolean value) { working = value; }
        void showProblem(int id) { lastProblem = id; }
        void showRequestProblem(TLRPC.TL_error error) { showProblem(messageFor(error)); }
        static String text(Context context, int id) { return id == R.string.WgDeleteSucceeded ? "Account permanently deleted" : ""; }
        /* FLOW */
    }
    public static void main(String[] args) {
        for (String section : new String[]{"notes", "targets", "managed_folder", "forward_errors", "chat_behavior"}) {
            WegramLocal.settings(section, 111).data.put("x", 1);
            WegramLocal.settings(section, 222).data.put("x", 2);
        }
        WegramLocal.settings("download", 0).data.put("user_111", 0);
        WegramLocal.settings("download", 0).data.put("user_222", 7);
        WegramLocal.settings("download", 0).data.put("migrated", true);
        WegramLocal.settings("notification_scope", 0).data.put("all", false);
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
        page.submitDeletion(null);
        original.uid = 222;
        original.session = "replacement";
        page.connections.pending.complete(new TLRPC.TL_boolTrue(), null);
        check(page.controller.clears == 0 && original.uid == 222 && WegramLocal.settings("notes", 222).data.size() == 1);
        original.uid = 111;
        original.session = "first";
        page.submitDeletion(null);
        original.session = "new login for same ID";
        page.connections.pending.complete(new TLRPC.TL_boolTrue(), null);
        check(page.controller.clears == 0 && WegramLocal.settings("notes", 111).data.size() == 1 && Toast.shown == 0);
        original.session = "first";
        page.submitDeletion(null);
        UserConfig.selectedAccount = 3;
        page.active = false;
        page.connections.pending.complete(new TLRPC.TL_boolTrue(), null);
        check(page.controller.clears == 1 && original.uid == 0 && UserConfig.selectedAccount == 3 && Toast.shown == 1);
        for (String section : new String[]{"notes", "targets", "managed_folder", "forward_errors", "chat_behavior"}) {
            check(WegramLocal.settings(section, 111).data.isEmpty());
            check(WegramLocal.settings(section, 222).data.get("x").equals(2));
        }
        check(WegramLocal.settings("download", 0).data.equals(Map.of("user_222", 7, "migrated", true)));
        check(WegramLocal.settings("notification_scope", 0).data.equals(Map.of("all", false)));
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
