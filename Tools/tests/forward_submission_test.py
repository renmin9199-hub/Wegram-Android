"""Exercise production topic resolution and local forwarding outcomes on a host JVM."""

import argparse
from pathlib import Path
import runpy
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parents[2]
HARNESS = """
import java.util.*;
import java.util.function.IntSupplier;

public class ForwardSubmissionTest {
    static final class TLRPC {
        static class Message {}
        static class TL_messageEmpty extends Message {}
        static class TL_forumTopic {
            Message topicStartMessage;
            long from_id;
            TL_forumTopic(Message message, long fromId) {
                topicStartMessage = message;
                from_id = fromId;
            }
        }
    }
    static final class MessageObject {
        boolean isTopicMainMessage;
        final int account;
        MessageObject(int account, TLRPC.Message message, boolean thumb, boolean layout) {
            if (message == null) throw new AssertionError("null native message");
            this.account = account;
        }
    }
    static final class MessagesStorage {
        record TopicKey(long dialogId, long topicId) {
            static TopicKey of(long dialogId, long topicId) { return new TopicKey(dialogId, topicId); }
        }
    }
    static final class MessagesController {
        static final MessagesController INSTANCE = new MessagesController();
        static MessagesController getInstance(int account) { return INSTANCE; }
        final Map<MessagesStorage.TopicKey, TLRPC.TL_forumTopic> topics = new HashMap<>();
        MessagesController getTopicsController() { return this; }
        TLRPC.TL_forumTopic findTopic(long chat, long topic) {
            return topics.get(MessagesStorage.TopicKey.of(-chat, topic));
        }
        boolean isMonoForum(long peer) { return peer == -12; }
    }
    static final class DialogObject {
        static long getPeerDialogId(long from) { return from; }
        static boolean isEncryptedDialog(long id) { return id == 1000; }
    }
    static final class ForwardReceipt {
        record Submission(int sendResult, int capturedCount) {}
        static int queued;
        int recordedError;
        MessagesStorage.TopicKey selected;
        void select(MessagesStorage.TopicKey target) { selected = target; }
        void recordLocalRejection(MessagesStorage.TopicKey target, int error) {
            if (!target.equals(selected)) throw new AssertionError("wrong receipt target");
            recordedError = error;
        }
        static Submission submitBody(int account, long dialog, IntSupplier submit) {
            return new Submission(submit.getAsInt(), queued);
        }
    }
    // PRODUCTION METHODS

    public static void main(String[] args) {
        var normal = MessagesStorage.TopicKey.of(-11, 2);
        var mono = MessagesStorage.TopicKey.of(-12, 3);
        var messages = MessagesController.INSTANCE.topics;
        check(resolveTopics(0, List.of(normal)) == null);
        messages.put(normal, new TLRPC.TL_forumTopic(null, 0));
        check(resolveTopics(0, List.of(normal)) == null);
        messages.put(normal, new TLRPC.TL_forumTopic(new TLRPC.TL_messageEmpty(), 0));
        check(resolveTopics(0, List.of(normal)) == null);
        messages.put(normal, new TLRPC.TL_forumTopic(new TLRPC.Message(), 0));
        messages.put(mono, new TLRPC.TL_forumTopic(null, 0));
        check(resolveTopics(0, List.of(normal, mono)) == null);
        messages.put(mono, new TLRPC.TL_forumTopic(null, 25));
        var both = resolveTopics(1, List.of(normal, mono, MessagesStorage.TopicKey.of(33, 0)));
        check(both.get(0).reply(1).isTopicMainMessage && both.get(0).reply(1).account == 1);
        check(both.get(1).reply(1) == null && both.get(1).monoForumPeer() == 25);
        check(both.get(2).reply(1) == null && both.get(2).monoForumPeer() == 0);
        var anotherTopic = MessagesStorage.TopicKey.of(normal.dialogId, 4);
        check(copyTargets(List.of(normal, anotherTopic, normal)).equals(List.of(normal, anotherTopic)));

        List<String> events = new ArrayList<>();
        ForwardReceipt receipt = new ForwardReceipt();
        ForwardReceipt.queued = 2;
        var result = submitTarget(0, normal, 2, receipt, () -> {
            events.add("body");
            return 0;
        }, () -> events.add("comment"));
        check(result.complete() && result.submitted() && events.equals(List.of("body", "comment")));
        ForwardReceipt.queued = 0;
        result = submitTarget(0, normal, 2, receipt, () -> 0, () -> events.add("orphan"));
        check(!result.complete() && !result.submitted() && events.size() == 2);
        result = submitTarget(0, normal, 2, receipt, () -> 4, () -> events.add("orphan"));
        check(!result.submitted() && receipt.recordedError == 4 && events.size() == 2);
        ForwardReceipt.queued = 1;
        result = submitTarget(0, normal, 2, receipt, () -> 8, () -> events.add("orphan"));
        check(result.submitted() && !result.complete() && receipt.recordedError == 8 && events.size() == 2);
        result = submitTarget(0, normal, 2, null, () -> 0, () -> events.add("orphan"));
        check(result.submitted() && !result.complete() && events.size() == 2);
        ForwardReceipt.queued = 0;
        result = submitTarget(0, MessagesStorage.TopicKey.of(1000, 0), 2, null, () -> 0, null);
        check(result.submitted() && result.complete());
        System.out.println("PASS " + checks + " production topic resolution and forwarding submission assertions.");
    }
    static int checks;
    static void check(boolean condition) {
        if (!condition) throw new AssertionError("forwarding assertion " + (checks + 1));
        checks++;
    }
}
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jdk", required=True, type=Path)
    args = parser.parse_args()
    source = (ROOT / "TMessagesProj/src/main/java/org/telegram/messenger/ForwardingOptions.java").read_text(encoding="utf-8")
    block = runpy.run_path(str(Path(__file__).with_name("verify_forwarding_entry_wiring.py")))["block"]
    methods = source[source.index("public record TopicDestination"):source.index("public static final class Snapshot")]
    methods += block(source, "private static ArrayList<MessagesStorage.TopicKey> copyTargets(")
    with tempfile.TemporaryDirectory(prefix="wegram-forward-") as folder:
        path = Path(folder) / "ForwardSubmissionTest.java"
        path.write_text(HARNESS.replace("// PRODUCTION METHODS", methods), encoding="utf-8")
        subprocess.run([str(args.jdk / "bin/javac"), "-encoding", "UTF-8", "-d", folder, str(path)], check=True)
        subprocess.run([str(args.jdk / "bin/java"), "-cp", folder, path.stem], check=True)


if __name__ == "__main__":
    main()
