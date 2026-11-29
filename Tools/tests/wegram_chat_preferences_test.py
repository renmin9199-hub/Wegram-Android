"""Exercise account/device chat preferences and next-channel safeguards using a host JVM."""

import argparse
from pathlib import Path
import runpy
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
JAVA = ROOT / "TMessagesProj/src/main/java/org/telegram"

HARNESS = r"""
package org.telegram.messenger;

import android.content.Context;
import android.content.SharedPreferences;

public class ChatPreferencesHarness {
    private static int checks;

    private static void require(boolean condition, String description) {
        if (!condition) throw new AssertionError(description);
        checks++;
    }

    private static SharedPreferences stored(long owner) {
        return ApplicationLoader.applicationContext.getSharedPreferences("wegram_chat_behavior_" + owner, 0);
    }

    public static void main(String[] args) {
        SharedPreferences device = stored(0);
        SharedPreferences accountA = stored(101);
        SharedPreferences accountB = stored(202);
        require(!WegramChatPreferences.hideAllTab(0) && !WegramChatPreferences.hideFolderTabs(0), "fresh A enables neither hide option");
        require(!WegramChatPreferences.hideAllTab(1) && !WegramChatPreferences.hideFolderTabs(1), "fresh B enables neither hide option");
        require(!WegramChatPreferences.isNextChannelDisabled() && WegramChatPreferences.isLinkPreviewEnabled(), "native defaults for both device features");
        require(device.getAll().isEmpty() && accountA.getAll().isEmpty() && accountB.getAll().isEmpty(), "reading defaults performs no writes");

        WegramChatPreferences.setHideAllTab(0, false);
        require(accountA.contains("hide_all_tab") && !accountA.getBoolean("hide_all_tab", true), "explicit off is stored by stable identity");
        require(NotificationCenter.posts == 0, "no visible-setting notification for matching default");
        WegramChatPreferences.setHideAllTab(0, true);
        WegramChatPreferences.setHideFolderTabs(1, true);
        require(WegramChatPreferences.hideAllTab(0) && !WegramChatPreferences.hideFolderTabs(0), "A independent flags");
        require(!WegramChatPreferences.hideAllTab(1) && WegramChatPreferences.hideFolderTabs(1), "B independent flags");
        require(NotificationCenter.posts == 2 && NotificationCenter.lastAccount == 1, "one update routed to each owning slot");
        WegramChatPreferences.setHideAllTab(0, true);
        require(NotificationCenter.posts == 2, "idempotent setting");

        accountA.failNextCommit();
        WegramChatPreferences.setHideAllTab(0, false);
        require(WegramChatPreferences.hideAllTab(0) && NotificationCenter.posts == 2 && FileLog.errors == 1, "failed storage returns prior value");
        SharedPreferences accountC = stored(303);
        UserConfig.owners[0] = 303;
        require(!WegramChatPreferences.hideAllTab(0) && !WegramChatPreferences.hideFolderTabs(0), "a different user reusing A's slot starts from defaults");
        accountC.failNextCommit();
        WegramChatPreferences.setHideFolderTabs(0, true);
        require(!accountC.contains("hide_folder_tabs") && NotificationCenter.posts == 2 && FileLog.errors == 2, "failed first write restores absent state");
        UserConfig.owners[0] = 0;
        WegramChatPreferences.setHideFolderTabs(0, true);
        require(!WegramChatPreferences.hideFolderTabs(0) && device.getAll().isEmpty(), "logged-out slot cannot write the device file");
        UserConfig.owners[0] = 202;
        UserConfig.owners[1] = 101;
        require(WegramChatPreferences.hideFolderTabs(0) && WegramChatPreferences.hideAllTab(1), "choices follow identity when slots change");

        ChatGate channel = new ChatGate(false);
        ChatGate topic = new ChatGate(true);
        require(channel.allowsPull() && topic.allowsPull(), "native channel and forum paths enabled by default");
        channel.release();
        require(channel.navigationCount == 1, "native channel navigation gate starts open");
        WegramChatPreferences.setNextChannelDisabled(true);
        require(device.getBoolean("disable_next_channel", false) && !accountA.contains("disable_next_channel"), "channel gesture choice is device-wide");
        require(!channel.allowsPull() && topic.allowsPull(), "disabled only for channels");
        channel.release();
        topic.release();
        require(channel.navigationCount == 1 && topic.navigationCount == 1, "queued channel callback is blocked and native forum callback is allowed");
        topic.pullingDownDrawable = null;
        topic.release();
        require(topic.navigationCount == 1, "native missing target guard still applies");
        WegramChatPreferences.setLinkPreviewEnabled(false);
        require(!WegramChatPreferences.isLinkPreviewEnabled() && device.contains("text_link_preview") && !accountB.contains("text_link_preview"), "preview choice is independently device-wide");
        ApplicationLoader.applicationContext = new Context("installation");
        require(WegramChatPreferences.isNextChannelDisabled() && !WegramChatPreferences.isLinkPreviewEnabled(), "device choices remain under a recreated context backed by same storage");
        require(WegramChatPreferences.hideFolderTabs(0) && WegramChatPreferences.hideAllTab(1), "account choices remain under a recreated context");
        WegramChatPreferences.setNextChannelDisabled(false);
        require(channel.allowsPull() && !WegramChatPreferences.isLinkPreviewEnabled(), "gesture can be reenabled without affecting preview");
        channel.release();
        require(channel.navigationCount == 2, "native navigation path reenabled on same object");
        device.failNextCommit();
        WegramChatPreferences.setLinkPreviewEnabled(true);
        require(!WegramChatPreferences.isLinkPreviewEnabled() && FileLog.errors == 3, "failed device write keeps previous preview choice");
        require(NotificationCenter.posts == 2, "device-only controls emit no account-folder refresh");
        System.out.println("PASS " + checks + " stable-account/device prefs and native channel gate assertions (Android APIs stubbed).");
    }
}

class ChatGate {
    final boolean isTopic;
    Object pullingDownDrawable = new Object();
    int navigationCount;
    ChatGate(boolean isTopic) { this.isTopic = isTopic; }
    boolean allowsPull() { return isNextChatPullEnabled(); }
    void release() { animateToNextChat(); }

    // PRODUCTION_GATE
    // PRODUCTION_NAVIGATION_GUARD
}
"""


def method(source, marker):
    start = source.index(marker)
    end = source.index("{", start) + 1
    depth = 1
    while depth:
        depth += (source[end] == "{") - (source[end] == "}")
        end += 1
    return source[start:end]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jdk", required=True, type=Path)
    args = parser.parse_args()
    def read(path):
        return (JAVA / path).read_text(encoding="utf-8")

    chat = read("ui/ChatActivity.java")
    gate = method(chat, "private boolean isNextChatPullEnabled(")
    animate = method(chat, "private void animateToNextChat(")
    native_guard_end = animate.index("        if (isTopic)")
    harness = HARNESS.replace("// PRODUCTION_GATE", gate).replace(
        "// PRODUCTION_NAVIGATION_GUARD", animate[:native_guard_end] + "navigationCount++; }")
    assert "ACTION_UP && progress == 1 && isNextChatPullEnabled()" in chat
    assert "allowPullingDownScroll = isNextChatPullEnabled() && !isInPollAddOptionMode() && !hasSelectedMessages()" in chat
    assert "if (allowPullingDownScroll && dy > 0 && scrolled == 0" in chat
    assert "runOnAnimationFinish(() -> {\n                                animateToNextChat();" in chat
    assert "if (pullingDownDrawable == null || !isNextChatPullEnabled())" in animate

    settings = read("ui/WegramSettingsActivity.java")
    for method_name in ("setHideAllTab(currentAccount", "setHideFolderTabs(currentAccount", "setNextChannelDisabled(", "setLinkPreviewEnabled("):
        assert "WegramChatPreferences." + method_name in settings
    local = read("messenger/WegramLocal.java")
    stubs = {
        "android/content/SharedPreferences.java": runpy.run_path(str(Path(__file__).with_name("wegram_settings_test.py")))["PREFS"],
        "android/content/Context.java": """package android.content;
            import java.util.HashMap;
            import java.util.Map;
            public class Context {
                public static final int MODE_PRIVATE = 0;
                private static final Map<String, SharedPreferences> disk = new HashMap<>();
                private final String installation;
                public Context(String installation) { this.installation = installation; }
                public SharedPreferences getSharedPreferences(String name, int mode) {
                    return disk.computeIfAbsent(installation + '/' + name, ignored -> new SharedPreferences());
                }
            }""",
        "org/telegram/messenger/WegramChatPreferences.java": read("messenger/WegramChatPreferences.java"),
        "org/telegram/messenger/WegramLocal.java": "package org.telegram.messenger; import android.content.*; public class WegramLocal {" +
            method(local, "public static SharedPreferences settings(") + method(local, "public static long owner(") + "}",
        "org/telegram/messenger/ApplicationLoader.java": """package org.telegram.messenger;
            class ApplicationLoader { static android.content.Context applicationContext = new android.content.Context("installation"); }""",
        "org/telegram/messenger/UserConfig.java": """package org.telegram.messenger;
            class UserConfig {
                static long[] owners = {101, 202};
                final int slot;
                UserConfig(int slot) { this.slot = slot; }
                static UserConfig getInstance(int slot) { return new UserConfig(slot); }
                long getClientUserId() { return owners[slot]; }
            }""",
        "org/telegram/messenger/NotificationCenter.java": """package org.telegram.messenger;
            class NotificationCenter {
                static final int wegramChatTabsPreferenceChanged = 1;
                static int posts, lastAccount;
                final int account;
                NotificationCenter(int account) { this.account = account; }
                static NotificationCenter getInstance(int account) { return new NotificationCenter(account); }
                void postNotificationName(int event) {
                    if (event != wegramChatTabsPreferenceChanged) throw new AssertionError("incorrect event");
                    posts++;
                    lastAccount = account;
                }
            }""",
        "org/telegram/messenger/FileLog.java": "package org.telegram.messenger; class FileLog { static int errors; static void e(String message) { errors++; }}",
        "org/telegram/messenger/ChatPreferencesHarness.java": harness,
    }
    with tempfile.TemporaryDirectory(prefix="wg-chat-prefs-") as tmp:
        output = Path(tmp)
        for relative, content in stubs.items():
            path = output / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        subprocess.run([str(args.jdk / "bin/javac"), "-encoding", "UTF-8", "-d", str(output), *map(str, output.rglob("*.java"))], check=True)
        subprocess.run([str(args.jdk / "bin/java"), "-cp", str(output), "org.telegram.messenger.ChatPreferencesHarness"], check=True)
    print("PASS channel pull hint/release/navigation guards and WE settings wiring (source assertions).")


if __name__ == "__main__":
    main()

