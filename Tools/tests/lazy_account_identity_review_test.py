#!/usr/bin/env python3
"""Verify production account backend lookups without starting a connection."""

import argparse
from pathlib import Path
import subprocess
import tempfile


def body(source, declaration):
    start = source.index(declaration)
    depth = 0
    for end in range(source.index("{", start), len(source)):
        depth += (source[end] == "{") - (source[end] == "}")
        if depth == 0:
            return source[start:end + 1]
    raise AssertionError(declaration)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--javac", default="javac")
    parser.add_argument("--java", default="java")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2] / "TMessagesProj/src/main/java/org/telegram"
    connections = (root / "tgnet/ConnectionsManager.java").read_text(encoding="utf-8")
    accounts = (root / "messenger/UserConfig.java").read_text(encoding="utf-8")
    login = (root / "ui/LoginActivity.java").read_text(encoding="utf-8")
    passkeys = (root / "messenger/PasskeysController.java").read_text(encoding="utf-8")
    passkey_login = body(passkeys, "public static Runnable login(")
    assert passkey_login.index("!mayFinishLogin.test(userId)") < passkey_login.index("sendRequestTyped(req2")

    with tempfile.TemporaryDirectory(prefix="wegram-lazy-account-", dir=Path(__file__).parent) as directory:
        folder = Path(directory)
        java_file = folder / "BackendHeaderHarness.java"
        java_file.write_text(
            """import java.io.*;
import java.nio.*;
import java.nio.file.*;

@interface Nullable {}
class ApplicationLoader {
    static File root;
    static File getFilesDirFixed() { return root; }
}
class ConnectionsManager {
    static final ConnectionsManager[] Instance = new ConnectionsManager[30];
    static ConnectionsManager getInstanceIfCreated(int account) { return Instance[account]; }
    // Supply the native getter directly, including for dormant slots. Different fixture values
    // exercise both builds and mixed-account selection without starting any connection.
    static final boolean[] testBuild = new boolean[30];
    static int native_isTestBackend(int account) { return testBuild[account] ? 1 : 0; }
"""
            + body(connections, "private enum StoredBackend")
            + "\n"
            + body(connections, "public static Boolean getAccountTestBackend(")
            + "\n"
            + body(connections, "private static StoredBackend readTestBackend(")
            + """
}

class TLRPC {
    static class User {
        final long id;
        final String phone;
        User(long id, String phone) { this.id = id; this.phone = phone; }
    }
}

class PhoneNumberUtils {
    static boolean compare(String first, String second) {
        return java.util.Objects.equals(first, second);
    }
}

class UserConfig {
    static int selectedAccount;
    static int[] active = {};
    static final UserConfig[] slots = new UserConfig[30];
    final TLRPC.User user;
    UserConfig(TLRPC.User user) { this.user = user; }
    static int[] getActivatedAccounts() { return active; }
    static boolean isAccountActivated(int slot) {
        return java.util.Arrays.stream(active).anyMatch(activeSlot -> slot == activeSlot);
    }
    static UserConfig getAccountForDisplay(int slot) { return slots[slot]; }
    TLRPC.User getCurrentUser() { return user; }
    boolean isClientActivated() { return user != null; }
"""
            + body(accounts, "public static int getProductionAccount(")
            + "\n"
            + body(accounts, "public static int findProductionAccount(")
            + "\n"
            + body(accounts, "private static boolean isKnownProductionAccount(")
            + """
}

class LoginActivity {
    private static final int NO_DUPLICATE_LOGIN = -1;
    private static final int UNVERIFIED_LOGIN_BACKEND = -2;
    static int duplicate(String phone, long userId, boolean testBackend) {
        return findDuplicateLoginAccount(phone, userId, testBackend);
    }
"""
            + body(login, "private static int findDuplicateLoginAccount(")
            + """
}

public class BackendHeaderHarness {
    static final int TRUE = 0x997275b5, FALSE = 0xbc799737;
    static void header(Path file, int size, int version, int tag) throws IOException {
        Files.write(file, ByteBuffer.allocate(12).order(ByteOrder.LITTLE_ENDIAN)
                .putInt(size).putInt(version).putInt(tag).array());
    }
    static void check(Boolean actual, Boolean expected, String reason) {
        if (!java.util.Objects.equals(actual, expected)) {
            throw new AssertionError(reason + ": got " + actual);
        }
    }
    static void check(int actual, int expected, String reason) {
        if (actual != expected) {
            throw new AssertionError(reason + ": got " + actual);
        }
    }
    public static void main(String[] args) throws IOException {
        Path root = Path.of(args[0]);
        ApplicationLoader.root = root.toFile();
        Path last = Files.createDirectory(root.resolve("account29"));
        Path primary = last.resolve("tgnet.dat");
        Path backup = last.resolve("tgnet.dat.bak");
        header(root.resolve("tgnet.dat"), 8, 5, FALSE);
        header(primary, 8, 5, TRUE);
        check(ConnectionsManager.getAccountTestBackend(0), false, "primary production");
        check(ConnectionsManager.getAccountTestBackend(29), null, "opposite primary must not be adopted");
        ConnectionsManager.testBuild[29] = true;
        check(ConnectionsManager.getAccountTestBackend(29), true, "dormant high-slot test");
        header(backup, 8, 5, FALSE);
        check(ConnectionsManager.getAccountTestBackend(29), true, "opposite backup cannot change the fixed build");
        ConnectionsManager.testBuild[29] = false;
        check(ConnectionsManager.getAccountTestBackend(29), null, "matching backup cannot excuse an opposite primary");
        Files.delete(primary);
        check(ConnectionsManager.getAccountTestBackend(29), false, "matching backup recovers an absent primary");
        header(primary, 8, 5, TRUE);
        ConnectionsManager.testBuild[29] = true;
        Files.write(backup, new byte[8]);
        check(ConnectionsManager.getAccountTestBackend(29), true, "malformed backup falls back to valid primary");
        header(backup, 8, 6, FALSE);
        check(ConnectionsManager.getAccountTestBackend(29), null, "unsupported backup cannot be guessed from primary");
        header(backup, 8, 5, 0);
        check(ConnectionsManager.getAccountTestBackend(29), true, "invalid backend tag falls back to valid primary");
        Files.delete(backup);
        header(primary, 9, 5, TRUE);
        check(ConnectionsManager.getAccountTestBackend(29), null, "truncated full record");
        header(primary, 8, 6, TRUE);
        check(ConnectionsManager.getAccountTestBackend(29), null, "unknown format version");
        header(primary, 8, 5, 0);
        check(ConnectionsManager.getAccountTestBackend(29), null, "invalid backend tag");
        check(ConnectionsManager.getAccountTestBackend(28), null, "absent dormant configuration");
        check(ConnectionsManager.getAccountTestBackend(30), null, "out-of-range slot");
        check(ConnectionsManager.getAccountTestBackend(-1), null, "negative slot");
        if (ConnectionsManager.Instance[29] != null) throw new AssertionError("metadata started connection");
        ConnectionsManager.Instance[29] = new ConnectionsManager();
        check(ConnectionsManager.getAccountTestBackend(29), null, "unsupported stored mode is unknown even with a live manager");
        header(primary, 8, 5, TRUE);
        check(ConnectionsManager.getAccountTestBackend(29), true, "matched live mode is confirmed");
        header(primary, 8, 5, FALSE);
        check(ConnectionsManager.getAccountTestBackend(29), null, "disagreement with a live manager stays unverified");
        ConnectionsManager.Instance[29] = null;

        UserConfig.slots[0] = new UserConfig(new TLRPC.User(123, "123"));
        UserConfig.slots[29] = new UserConfig(new TLRPC.User(123, "123"));
        UserConfig.selectedAccount = 29;
        UserConfig.active = new int[] {29, 0};
        header(primary, 8, 5, TRUE);
        check(UserConfig.findProductionAccount(29), 0, "find confirmed production behind preferred test account");
        check(UserConfig.getProductionAccount(), 0, "shared entry chooses confirmed production");
        check(LoginActivity.duplicate("123", 0, false), 0, "phone duplicate on production");
        check(LoginActivity.duplicate(null, 123, true), 29, "passkey duplicate on test");
        header(primary, 8, 6, TRUE);
        check(LoginActivity.duplicate("123", 0, false), 0, "known match wins over an unverified account");
        check(LoginActivity.duplicate(null, 123, true), -2, "exact unverified identity blocks test login");
        check(LoginActivity.duplicate("unrelated", 0, false), -1, "unrelated unverified accounts do not block login");
        UserConfig.active = new int[] {29};
        check(UserConfig.findProductionAccount(29), -1, "unknown activated account and dormant non-account files are skipped");
        check(UserConfig.getProductionAccount(), 29, "legacy entry retains selected account as ordinary fallback");
        check(LoginActivity.duplicate("123", 0, false), -2, "exact unverified identity blocks production login");
        header(primary, 8, 5, TRUE);
        check(LoginActivity.duplicate("123", 0, false), -1, "known test matching phone permits a production login");
        check(LoginActivity.duplicate(null, 123, true), 29, "known test matching identity is a duplicate");
        header(primary, 8, 5, FALSE);
        check(UserConfig.findProductionAccount(29), -1, "opposite build remains unverified");
        ConnectionsManager.testBuild[29] = false;
        check(UserConfig.findProductionAccount(29), 29, "prefer freshly confirmed production on the last slot");
        if (ConnectionsManager.Instance[29] != null || ConnectionsManager.Instance[0] != null) {
            throw new AssertionError("production or duplicate lookup started a connection");
        }
        System.out.println("PASS: backend recovery, production selection, duplicate login, and non-starting lookups.");
    }
}
""",
            encoding="utf-8",
        )
        subprocess.run([args.javac, "-encoding", "UTF-8", str(java_file)], check=True)
        subprocess.run(
            [args.java, "-cp", str(folder), "BackendHeaderHarness", str(folder)],
            check=True,
        )


if __name__ == "__main__":
    main()
