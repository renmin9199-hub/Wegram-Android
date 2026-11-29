#!/usr/bin/env python3
"""Execute production unread tiers with native forum counters and mute logic."""
import argparse
from pathlib import Path
import subprocess
import tempfile
import textwrap

REPO = Path(__file__).resolve().parents[2]
JAVA = REPO / "TMessagesProj/src/main/java"
MESSENGER = "org/telegram/messenger/"


def read_method(filename, start, end):
    code = (JAVA / MESSENGER / filename).read_text(encoding="utf-8")
    return code[code.index(start):code.index(end, code.index(start))]


SOURCES = {
    "androidx/annotation/UiThread.java": """
        package androidx.annotation;
        public @interface UiThread {}
    """,
    "org/telegram/tgnet/TLRPC.java": """
        package org.telegram.tgnet;
        public class TLRPC {
            public static class Dialog {
                public long id;
                public int unread_count, unread_mentions_count, unread_reactions_count, unread_poll_votes_count;
                public boolean unread_mark, pinned, isFolder;
            }
            public static class TL_dialog extends Dialog {}
            public static class TL_dialogFolder extends Dialog {}
            public static class TL_dialogCommunity extends Dialog {}
            public static class Chat {
                public long id;
                public boolean forum, monoforum, megagroup, channel, canManage;
            }
            public static class TL_forumTopic {
                public int id, unread_count, unread_mentions_count, unread_reactions_count, unread_poll_votes_count;
            }
        }
    """,
    MESSENGER + "DialogObject.java": """
        package org.telegram.messenger;
        final class DialogObject {
            static boolean isChatDialog(long id) { return id < 0; }
            // NATIVE_FOLDER_ID
        }
    """,
    MESSENGER + "ChatObject.java": """
        package org.telegram.messenger;
        import org.telegram.tgnet.TLRPC;
        final class ChatObject {
            static boolean isMonoForum(TLRPC.Chat chat) { return chat != null && chat.monoforum; }
            static boolean canManageMonoForum(int account, TLRPC.Chat chat) { return chat.canManage; }
            static boolean isChannel(TLRPC.Chat chat) { return chat.channel; }
        }
    """,
    MESSENGER + "NotificationsController.java": """
        package org.telegram.messenger;
        final class NotificationsController {
            private static final NotificationsController[] ACCOUNTS = {
                new NotificationsController(), new NotificationsController()
            };
            boolean showBadgeMuted, globallyEnabled = true;
            static NotificationsController getInstance(int account) { return ACCOUNTS[account]; }
            static String getSharedPrefKey(long dialog, long topic) { return dialog + "_" + topic; }
            boolean isGlobalNotificationsEnabled(long dialog, Boolean forceChannel, boolean stories, boolean bots) {
                return globallyEnabled;
            }
        }
    """,
    MESSENGER + "MessagesController.java": """
        package org.telegram.messenger;
        import java.util.HashMap;
        import org.telegram.tgnet.TLRPC;
        final class MessagesController {
            private static final MessagesController[] ACCOUNTS = {
                new MessagesController(0), new MessagesController(1)
            };
            final int account;
            final HashMap<Long, TLRPC.Chat> chats = new HashMap<>();
            final Preferences notificationsPreferences = new Preferences();
            final Clock clock = new Clock();
            final TopicsController topics = new TopicsController(this);
            MessagesController(int account) { this.account = account; }
            static MessagesController getInstance(int account) { return ACCOUNTS[account]; }
            TopicsController getTopicsController() { return topics; }
            NotificationsController getNotificationsController() { return NotificationsController.getInstance(account); }
            Clock getConnectionsManager() { return clock; }
            TLRPC.Chat getChat(long id) { return chats.get(id); }
            void setMute(long dialog, long topic, int mode, int until) {
                String key = NotificationsController.getSharedPrefKey(dialog, topic);
                notificationsPreferences.put("notify2_" + key, mode);
                notificationsPreferences.put("notifyuntil_" + key, until);
            }
            static final class Preferences extends HashMap<String, Integer> {
                int getInt(String key, int fallback) { return getOrDefault(key, fallback); }
            }
            static final class Clock {
                int time = 100;
                int getCurrentTime() { return time; }
            }
            // NATIVE_MUTE
        }
    """,
    MESSENGER + "TopicsController.java": """
        package org.telegram.messenger;
        import java.util.ArrayList;
        import java.util.Arrays;
        import java.util.HashMap;
        import java.util.HashSet;
        import org.telegram.tgnet.TLRPC;
        final class TopicsController {
            final HashMap<Long, ArrayList<TLRPC.TL_forumTopic>> topicsByChatId = new HashMap<>();
            final HashSet<Long> loaded = new HashSet<>();
            final MessagesController messages;
            TopicsController(MessagesController messages) { this.messages = messages; }
            MessagesController getMessagesController() { return messages; }
            ArrayList<TLRPC.TL_forumTopic> getTopics(long chat) { return topicsByChatId.get(chat); }
            boolean endIsReached(long chat) { return loaded.contains(chat); }
            // NATIVE_COUNTERS
        }
    """,
    MESSENGER + "UnreadOrderHarness.java": """
        package org.telegram.messenger;
        import java.util.ArrayList;
        import java.util.Arrays;
        import org.telegram.tgnet.TLRPC;
        import static org.telegram.messenger.UnreadFirstOrder.*;
        public class UnreadOrderHarness {
            static int cases;
            static void expect(int expected, int account, TLRPC.Dialog dialog, String scenario) {
                cases++;
                int actual = tier(account, dialog);
                if (actual != expected) throw new AssertionError(scenario + ": " + actual + " != " + expected);
            }
            public static void main(String[] args) {
                MessagesController source = MessagesController.getInstance(0);
                NotificationsController notifications = NotificationsController.getInstance(0);
                TLRPC.Dialog privateChat = new TLRPC.Dialog();
                privateChat.id = 42;
                expect(OTHER, 0, privateChat, "ordinary read");
                privateChat.unread_reactions_count = privateChat.unread_poll_votes_count = 9;
                expect(OTHER, 0, privateChat, "unread reactions and poll votes are not unread messages or mentions");
                privateChat.unread_count = 4;
                expect(UNREAD, 0, privateChat, "ordinary unread");
                source.setMute(42, 0, 2, 0);
                expect(OTHER, 0, privateChat, "gray unread badge stays in the ordinary tier");
                expect(UNREAD, 1, privateChat, "same peer on account with no mute");
                notifications.showBadgeMuted = true;
                expect(OTHER, 0, privateChat, "including muted in the account badge does not promote a gray row");
                notifications.showBadgeMuted = false;
                privateChat.unread_mentions_count = 1;
                expect(MENTION, 0, privateChat, "muted unread mention always leads");
                privateChat.unread_count = 0;
                expect(MENTION, 0, privateChat, "mention count independent of message unread count");
                privateChat.unread_mentions_count = 0;
                privateChat.unread_mark = true;
                expect(OTHER, 0, privateChat, "muted manual unread shows a gray badge");
                expect(UNREAD, 1, privateChat, "ordinary manual unread");
                notifications.showBadgeMuted = true;
                expect(OTHER, 0, privateChat, "account badge preference does not promote muted manual unread");
                notifications.showBadgeMuted = false;
                source.setMute(42, 0, 3, 120);
                expect(OTHER, 0, privateChat, "temporarily muted manual unread");
                source.clock.time = 121;
                expect(UNREAD, 0, privateChat, "expired mute resolved from current native time");
                source.setMute(42, 0, -1, 0);
                notifications.globallyEnabled = false;
                expect(OTHER, 0, privateChat, "native global mute honored");
                notifications.globallyEnabled = true;
                privateChat.unread_mark = false;
                expect(OTHER, 0, privateChat, "manual unread cleared");

                TLRPC.Dialog group = new TLRPC.Dialog();
                group.id = -50;
                group.unread_count = 9;
                group.unread_mentions_count = 4;
                TLRPC.Chat chat = new TLRPC.Chat();
                chat.id = 50;
                chat.forum = true;
                source.chats.put(chat.id, chat);
                expect(MENTION, 0, group, "forum aggregate pending uses available dialog mention");
                group.unread_mentions_count = 0;
                expect(OTHER, 0, group, "forum raw unread cannot draw a blue topic aggregate before loading");
                group.unread_mark = true;
                expect(OTHER, 0, group, "forum pending manual mark has no unmuted topics");
                group.unread_mark = false;
                source.setMute(-50, 0, 2, 0);
                expect(OTHER, 0, group, "forum pending raw unread does not qualify under a muted parent either");

                TLRPC.TL_forumTopic topic = new TLRPC.TL_forumTopic();
                topic.id = 3;
                topic.unread_count = 7;
                source.topics.topicsByChatId.put(50L, new ArrayList<>(Arrays.asList(topic)));
                source.setMute(-50, 0, 0, 0);
                source.setMute(-50, 3, 2, 0);
                expect(OTHER, 0, group, "loaded forum uses muted topic, despite unmuted parent");
                notifications.showBadgeMuted = true;
                expect(OTHER, 0, group, "including muted in the account badge does not promote a gray forum row");
                notifications.showBadgeMuted = false;
                source.setMute(-50, 0, 2, 0);
                source.setMute(-50, 3, 0, 0);
                expect(UNREAD, 0, group, "loaded forum topic override can unmute beneath a muted parent");
                source.setMute(-50, 3, -1, 0);
                expect(OTHER, 0, group, "forum topic without override inherits parent mute");
                topic.unread_mentions_count = 1;
                expect(MENTION, 0, group, "real topic mention promotes muted forum");
                topic.unread_mentions_count = 0;
                topic.unread_count = 0;
                group.unread_mentions_count = 9;
                expect(OTHER, 0, group, "loaded topic counters replace stale raw mention after read");
                group.unread_mark = true;
                expect(OTHER, 0, group, "forum manual mark with no unmuted unread topics is gray");
                source.setMute(-50, 0, 0, 0);
                expect(OTHER, 0, group, "forum manual mark is gray even when its parent is unmuted");
                group.unread_mark = false;
                source.topics.topicsByChatId.get(50L).clear();
                source.topics.loaded.add(50L);
                expect(OTHER, 0, group, "completed empty forum avoids stale raw count");
                chat.forum = false;
                chat.monoforum = true;
                chat.canManage = false;
                expect(UNREAD, 0, group, "unmanaged monoforum keeps raw unread and suppresses mentions as DialogCell does");
                chat.canManage = true;
                expect(OTHER, 0, group, "managed monoforum with empty topics has no native unread count");
                group.unread_mark = true;
                expect(UNREAD, 0, group, "managed monoforum manual mark uses unmuted parent badge color");
                group.unread_mark = false;
                source.topics.topicsByChatId.get(50L).add(topic);
                topic.unread_count = 5;
                topic.unread_mentions_count = 3;
                source.setMute(-50, 3, 2, 0);
                expect(UNREAD, 0, group, "monoforum uses parent badge color despite muted topic with mention");
                source.setMute(-50, 0, 2, 0);
                source.setMute(-50, 3, 0, 0);
                expect(OTHER, 0, group, "monoforum with unread unmuted topic still shows gray when parent is muted");

                TLRPC.Dialog archive = new TLRPC.TL_dialogFolder();
                archive.id = 12;
                archive.unread_count = archive.unread_mentions_count = 80;
                expect(OTHER, 0, archive, "archive sentinel is never promoted");
                TLRPC.Dialog community = new TLRPC.TL_dialogCommunity();
                community.id = -13;
                community.unread_mark = true;
                expect(OTHER, 0, community, "community sentinel is never promoted");
                expect(OTHER, 0, new TLRPC.Dialog(), "empty synthetic dialog");
                expect(OTHER, 0, null, "missing dialog");
                System.out.println("PASS " + cases + " unread tier cases using native forum aggregation and mute rules.");
            }
        }
    """,
}


def production_sources():
    sources = dict(SOURCES)
    mute = read_method("MessagesController.java", "    public boolean isDialogMuted(", "    public boolean isDialogNotificationsSoundEnabled(")
    mute += read_method("MessagesController.java", "    public boolean isDialogMuted(long dialogId, long topicId, TLRPC.Chat", "    public void markReactionsAsRead(")
    counts = read_method("TopicsController.java", "    private final static int[] countsTmp", "    public void onTopicCreated(")
    sources[MESSENGER + "MessagesController.java"] = sources[MESSENGER + "MessagesController.java"].replace("// NATIVE_MUTE", mute)
    sources[MESSENGER + "TopicsController.java"] = sources[MESSENGER + "TopicsController.java"].replace("// NATIVE_COUNTERS", counts)
    production = MESSENGER + "UnreadFirstOrder.java"
    sources[production] = (JAVA / production).read_text(encoding="utf-8")
    folder = read_method("DialogObject.java", "    public static boolean isFolderDialogId(", "\n\n")
    sources[MESSENGER + "DialogObject.java"] = sources[MESSENGER + "DialogObject.java"].replace("// NATIVE_FOLDER_ID", folder)
    return sources


def run_harness(binary, sources, class_name):
    with tempfile.TemporaryDirectory(prefix="wegram-unread-") as temporary:
        root = Path(temporary)
        files = []
        for relative, code in sources.items():
            path = root / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(textwrap.dedent(code), encoding="utf-8")
            files.append(str(path))
        classes = root / "classes"
        subprocess.run([
            str(binary / "javac"), "-J-Duser.language=en", "-encoding", "UTF-8", "-source", "8", "-target", "8", "-Xlint:-options",
            "-d", str(classes), *files,
        ], check=True)
        subprocess.run([str(binary / "java"), "-cp", str(classes), class_name], check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jdk", type=Path, required=True)
    args = parser.parse_args()
    binary = args.jdk.resolve() / "bin"
    run_harness(binary, production_sources(), "org.telegram.messenger.UnreadOrderHarness")


if __name__ == "__main__":
    main()

