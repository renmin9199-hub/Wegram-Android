#!/usr/bin/env python3
"""Run the real Java send handoffs against a controlled slot, storage, stage and UI."""
import argparse
from pathlib import Path
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2] / "TMessagesProj/src/main/java/org/telegram/messenger"


def method(src, start):
    i = src.index(start)
    return src[i:src.index("\n    }", i) + 6]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jdk", required=True, type=Path)
    jdk = parser.parse_args().jdk.resolve()
    sm = (ROOT / "SendMessagesHelper.java").read_text(encoding="utf8")
    storage = method((ROOT / "MessagesStorage.java").read_text(encoding="utf8"),
                     "public void getUnsentMessages(int count)")
    secret = method((ROOT / "SecretChatHelper.java").read_text(encoding="utf8"),
                    "private void resendMessages(")
    for body in (storage, secret):
        assert body.index("LocalAccountSession.capture(") < body.index(".postRunnable(")
        assert "processUnsentMessages(login, messages," in body
        assert body.index("!login.isCurrent()") < body.index("database.queryFinalized" if body == storage else "getDatabase().queryFinalized")
    assert secret.index("if (!login.isCurrent()) return;", secret.index("AndroidUtilities.runOnUIThread(")) < secret.index("retrySendMessage(")
    assert "postPreparedSend(login," in method(sm, "protected void processUnsentMessages(")
    assert "postPreparedSend(login," in method(sm, "private static void finishGroup(")
    assert sm.count("prepareSendingDocumentInternal(login, accountInstance,") == 4
    assert sm.count("finishGroup(login, accountInstance,") == 6
    assert "postPreparedSend(login," in method(sm, "private static int prepareSendingDocumentInternal(")
    for name, worker, minimum in (("Media", "mediaSendQueue.postRunnable(", 4), ("Video", "new Thread(", 1),
                                  ("AudioDocuments", "new Thread(", 2), ("Documents", "Utilities.globalQueue.postRunnable(", 0)):
        part = method(sm, sm[sm.rindex("public static void prepareSending" + name + "("):].split("\n")[0])
        assert part.index("LocalAccountSession.capture(") < part.index(worker) < part.index("!login.isCurrent()")
        assert part.count("postPreparedSend(login,") >= minimum
        assert "AndroidUtilities.runOnUIThread(" not in part
    assert sm.count("continueMediaSendOnUIThread(message.login,") == 5
    assert "continueMediaSendOnUIThread(login," in sm
    assert "private final LocalAccountSession login = LocalAccountSession.capture(currentAccount);" in sm
    assert sm.count("Runnable retry = forSendLogin(login,") == 2
    sections = (
        "private static Runnable forSendLogin(",
        "private static void postPreparedSend(",
        "private void continueMediaSendOnUIThread(",
        "public static void prepareSendingText(AccountInstance accountInstance, CharSequence text, long dialogId, long topicId,\n",
    )
    with tempfile.TemporaryDirectory(prefix="wg-send-") as tmp:
        folder = Path(tmp)
        fixture = folder / "SendMessagesHelper.java"
        fixture.write_text(HARNESS.replace("/* methods */", "\n".join(method(sm, item) for item in sections)), encoding="utf8")
        subprocess.run([jdk / "bin/javac", "-encoding", "UTF-8", "-d", folder, fixture, ROOT / "LocalAccountSession.java"],
                       check=True, timeout=45)
        subprocess.run([jdk / "bin/java", "-cp", folder, "org.telegram.messenger.SendMessagesHelper"],
                       check=True, timeout=30)


HARNESS = """
package org.telegram.messenger;
import java.util.*;

class UserConfig {
    static final int MAX_ACCOUNT_COUNT = 30;
    static UserConfig[] slots = new UserConfig[MAX_ACCOUNT_COUNT];
    static int selectedAccount;
    static UserConfig getInstance(int a) { return slots[a]; }
    long owner, generation;
    void login(long id) { owner=id; generation++; }
    long getClientUserId() { return owner; }
    long getLocalDataSession(long id) { return owner == id ? generation : 0; }
}
public class SendMessagesHelper {
    final int currentAccount = 29;
    static final List<String> sent = new ArrayList<>();
    static final ArrayDeque<Runnable> queue = new ArrayDeque<>();
    static void drain() { while (!queue.isEmpty()) queue.remove().run(); }
    static class Utilities {
        static Utilities stageQueue = new Utilities();
        void postRunnable(Runnable r) { queue.add(r); }
    }
    static class AndroidUtilities { static void runOnUIThread(Runnable r) { queue.add(r); } }
    static class BackgroundConnectionPolicy {
        static int open;
        static class WorkLease {}
        static WorkLease acquireRequestLease(int account) { open++; return new WorkLease(); }
        static void runWithWorkLease(WorkLease l, Runnable r) { try { r.run(); } finally { open--; } }
    }
    static class AccountInstance {
        int getCurrentAccount() { return 29; }
        AccountInstance getMessagesStorage() { return this; }
        Utilities getStorageQueue() { return Utilities.stageQueue; }
        AccountInstance getMessagesController() { return this; }
        AccountInstance getMediaDataController() { return this; }
        AccountInstance getTopicsController() { return this; }
        TLRPC.TL_forumTopic findTopic(long id, long topic) { return null; }
        int getMaxMessageLength() { return 2; }
        ArrayList<TLRPC.MessageEntity> getEntities(CharSequence[] body, boolean t) { return null; }
        AccountInstance getSendMessagesHelper() { return this; }
        void sendMessage(SendMessageParams params) { sent.add(UserConfig.slots[29].owner + ":" + params.text); }
    }
    static class TLRPC {
        static class TL_forumTopic { Object topicStartMessage; }
        static class MessageEntity {}
    }
    static class MessageObject { boolean isTopicMainMessage; MessageObject(int a, Object b, boolean c, boolean d) {} }
    static class SendMessageParams {
        String text; long effect_id; ArrayList<TLRPC.MessageEntity> entities;
        static SendMessageParams of(String text, Object... args) {
            SendMessageParams p = new SendMessageParams(); p.text=text; return p;
        }
    }
    static CharSequence getTrimmedString(CharSequence text) { return text; }
    /* methods */
    static void send(String s) { prepareSendingText(new AccountInstance(),s,20L,0L,true,0,0,0L,true); }
    static void check(boolean v) { if (!v) throw new AssertionError(sent.toString()); }
    public static void main(String[] args) {
        UserConfig slot = UserConfig.slots[29] = new UserConfig();
        SendMessagesHelper sender = new SendMessagesHelper();
        for (int step=0;step<3;step++) {
            for (int next : new int[]{0,11,12}) {
                slot.login(11); send("old");
                for (int i=0;i<step;i++) queue.remove().run();
                slot.login(0); if(next!=0) slot.login(next);
                drain(); check(sent.isEmpty());
            }
        }
        slot.login(11); UserConfig.selectedAccount=29; send("abcd");
        UserConfig.selectedAccount=0; drain(); check(sent.equals(List.of("11:ab","11:cd")));
        sent.clear();
        LocalAccountSession a = LocalAccountSession.capture(29);
        Runnable failure = () -> { throw new AssertionError("wrong session"); };
        sender.continueMediaSendOnUIThread(a, failure);
        postPreparedSend(a, failure);
        Runnable oldRetry = forSendLogin(a, failure);
        slot.login(0); slot.login(12);
        sender.continueMediaSendOnUIThread(a, failure);
        oldRetry.run(); drain(); check(BackgroundConnectionPolicy.open == 0);
        LocalAccountSession b = LocalAccountSession.capture(29);
        sender.continueMediaSendOnUIThread(b, () -> sent.add("uploaded"));
        postPreparedSend(b, () -> sent.add("finished"));
        send("ok"); drain();
        check(sent.equals(List.of("uploaded", "finished", "12:ok")) && BackgroundConnectionPolicy.open == 0);
        System.out.println("PASS send sessions: original text pipeline, slot reuse, same-owner relogin, account switch, media callbacks, leases and retries");
    }
}
"""


if __name__ == "__main__":
    main()
