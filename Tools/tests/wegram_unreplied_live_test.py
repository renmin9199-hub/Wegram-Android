#!/usr/bin/env python3
"""Run live Unreplied observation, publication and projection against real SQLite."""

import argparse
from pathlib import Path
import re
import subprocess
import sys
import tempfile


SQLITE_DRIVER = """
import base64
import sqlite3
import sys

with sqlite3.connect(":memory:", isolation_level=None) as db:
    for line in sys.stdin:
        encoded, *values = line.split()
        result = db.execute(base64.b64decode(encoded).decode("utf-8"), tuple(map(int, values))).fetchall()
        print(len(result))
        for row in result:
            print(" ".join(map(str, row)))
        sys.stdout.flush()
"""


def block(source, signature):
    start = source.index(signature)
    brace = source.index("{", start)
    level = 1
    end = brace + 1
    while level:
        level += (source[end] == "{") - (source[end] == "}")
        end += 1
    return source[start:end]


def nested(source, name):
    source = re.sub(r"(?m)^(?:package|import) .*;\n", "", source)
    return re.sub(r"(?:public )?final class " + name + r"\b", "static final class " + name, source, count=1)


def body(source, signature):
    method = block(source, signature)
    return method[method.index("{") + 1:-1]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--javac", default="javac")
    parser.add_argument("--java", default="java")
    parser.add_argument("--repo", type=Path, default=Path(__file__).resolve().parents[2])
    args = parser.parse_args()
    java = args.repo / "TMessagesProj/src/main/java/org/telegram"

    def read(file):
        return (java / file).read_text(encoding="utf-8")

    unreplied = nested(read("messenger/WegramUnreplied.java"), "WegramUnreplied")
    start = unreplied.index("    private static final class OutgoingCandidate")
    end = unreplied.index("    static void messageRemoved", start)
    # Exact outgoing RPC timing has its own fixture. This fixture uses authoritative receipts.
    unreplied = unreplied[:start] + """
    public static void onConnectionStateChanged(int account) {}
    static void queueExactOutgoing(int account, long owner, long session, long version, Map<Integer, Long> candidates) {
        queuedProofs.putAll(candidates);
    }
""" + unreplied[end:]
    unreplied = re.sub(r"(?m)^    private static final OutgoingProof\[\] outgoingProofs .*;\n", "", unreplied)

    store = nested(read("messenger/WegramUnrepliedStore.java"), "WegramUnrepliedStore")
    store, queues = re.subn(r"(?ms)^        private static final Executor QUEUE = Executors\.newSingleThreadExecutor\(.*?^        }, \"WegramUnreplied\"\)\);\n",
                          "        private static final Executor QUEUE = STORE::addLast;\n", store)
    assert queues == 1
    protection = read("messenger/WegramPrivateChatProtection.java")
    observe = block(protection, "static void observe(int account, List<TLRPC.Message> messages, boolean fullOutgoingProvenance, boolean captured)")
    evidence = read("messenger/WegramPrivateChatSenderHistory.java")
    classifier = block(evidence, "enum Evidence") + "\n" + block(evidence, "static Evidence classify(")
    message_object = read("messenger/MessageObject.java")
    dialog_id = block(message_object, "public static long getDialogId(TLRPC.Message message)")
    is_outgoing = block(message_object, "public static boolean isOut(TLRPC.Message message)")
    controller = read("messenger/MessagesController.java")
    storage = read("messenger/MessagesStorage.java")
    read_state = block(storage, "private void updateWegramUnrepliedReadState(")
    assert "updateWegramUnrepliedReadState(did, -1, unread)" in block(storage, "public void setDialogUnread(")
    block_methods = "\n".join(block(controller, signature) for signature in (
        "public void blockPeer(long id)", "private WegramUnrepliedStore.Block unrepliedBlock(",
        "private void dismissUnrepliedBlock(", "void applyAcknowledgedPeerBlock(",
        "private void markPeerBlocked(", "public void unblockPeer(long id, Runnable callback)"))
    session = block(read("messenger/LocalAccountSession.java"), "public record LocalAccountSession(")
    inbox = body(controller, "else if (baseUpdate instanceof TL_update.TL_updateReadHistoryInbox)")
    assert "capturePage(currentAccount, date)" in controller
    assert "WegramUnreplied.onCallRead(login, dialog, maxPositiveId)" in block(controller, "public void markDialogAsRead(")
    seed = block(storage, "private void seedWegramUnrepliedPage(")
    assert "WegramUnreplied.connectedCall(owner, last, message)" in seed
    assert "WegramUnrepliedStore.Event.suppressThrough(last, message.id)" in seed
    assert "WegramUnreplied.connectedCall(owner, peer, prior)" in block(storage, "private TLRPC.Message readUnrepliedBeforeAutomation(")
    assert "unrepliedPage.accept(resetDialogsPinned.dialogs" in controller
    assert "unrepliedPage.accept(resetDialogsAll.dialogs" in controller
    assert "unrepliedPage.accept(dialogsRes.dialogs" in controller
    assert "gap.acceptHistory(dialogId, automaticTop, res," in block(controller, "private void loadMessagesInternal(")
    assert "dismissUnrepliedBlock" in block(controller, "void applyAcknowledgedPeerBlock(")
    assert "dismissUnrepliedBlock" in block(controller, "public void blockPeer(")
    assert "dismissUnrepliedBlock" in block(controller, "public void unblockPeer(long id, Runnable")
    assert "dismissUnrepliedBlock" in block(controller, "else if (baseUpdate instanceof TL_update.TL_updatePeerBlocked)")
    assert "dismissBlocked" in block(controller, "public void getBlockedPeers(")
    logout = block(read("messenger/UserConfig.java"), "public void clearConfig()")
    assert logout.index("WegramUnrepliedStore.noteLogout(") < logout.index("clearConfig(true, 0, null)")
    dialogs = read("ui/DialogsActivity.java")
    resume = block(dialogs, "public void onResume()")
    has_resume = "WegramUnreplied.onDialogsResumed(currentAccount)" in resume
    resumption = (block(resume, "if (isMainAccountChatList())") if has_resume
                  else "WegramUnreplied.loadIfNeeded(currentAccount);")
    change = body(dialogs, "else if (id == NotificationCenter.wegramUnrepliedChanged)")
    native_reload = body(dialogs, "else if (id == NotificationCenter.dialogsNeedReload)")
    read_update = body(dialogs, "else if (id == NotificationCenter.updateInterfaces)").split("if (communityId != 0", 1)[0]
    reread = block(dialogs, "private void updateUnrepliedAfterRead()")

    dirs = Path(__file__).resolve().parent
    template = (dirs / "WegramUnrepliedLiveFixture.java.in").read_text(encoding="utf-8")
    source = (template.replace("/* PRODUCTION_UNREPLIED */", unreplied).replace("/* PRODUCTION_STORE */", store)
              .replace("/* PRODUCTION_OBSERVE */", observe).replace("/* PRODUCTION_CLASSIFIER */", classifier)
              .replace("/* PRODUCTION_MESSAGE_ID */", dialog_id + "\n" + is_outgoing)
              .replace("/* PRODUCTION_INBOX */", inbox)
              .replace("/* PRODUCTION_READ_STATE */", read_state)
              .replace("/* PRODUCTION_BLOCK_METHODS */", block_methods).replace("/* PRODUCTION_SESSION */", session)
              .replace("/* PRODUCTION_RESUME */", resumption).replace("/* PRODUCTION_CHANGED */", change)
              .replace("/* PRODUCTION_NATIVE_RELOAD */", native_reload)
              .replace("/* PRODUCTION_READ_UPDATE */", read_update)
              .replace("/* PRODUCTION_READ_REFRESH */", reread))
    with tempfile.TemporaryDirectory(prefix="wegram-unreplied-live-") as folder:
        scratch = Path(folder)
        fixture = scratch / "UnrepliedLiveFixture.java"
        fixture.write_text(source, encoding="utf-8")
        driver = scratch / "sqlite_driver.py"
        driver.write_text(SQLITE_DRIVER, encoding="utf-8")
        subprocess.run([args.javac, "-encoding", "UTF-8", "-d", scratch, fixture], check=True, timeout=35)
        subprocess.run([args.java, "-cp", scratch, "UnrepliedLiveFixture", sys.executable, driver],
                       check=True, timeout=35)

    assert has_resume


if __name__ == "__main__":
    main()
