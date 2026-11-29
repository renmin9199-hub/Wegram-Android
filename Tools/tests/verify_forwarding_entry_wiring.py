#!/usr/bin/env python3
"""Static integration checks for the shared-media/search native forwarding entries.

Checks production call expressions and guards. Does not execute Android UI,
message delivery, payment dialogs, or the full Java classes.
"""
import argparse
from pathlib import Path
import re

def block(source, marker):
    start=source.index(marker)
    opening=source.index("{", start)
    depth=0
    for end in range(opening,len(source)):
        depth+=(source[end]=="{")-(source[end]=="}")
        if depth==0:
            return source[start:end+1]
    raise AssertionError("Unclosed block: "+marker)

def call_arguments(source, marker):
    start=source.index(marker)+len(marker)
    assert source[start]=="("
    start+=1
    depth=0
    args=[]
    head=start
    for i in range(start,len(source)):
        char=source[i]
        if char=="(":
            depth+=1
        elif char==")":
            if depth==0:
                args.append(re.sub(r"\s+","",source[head:i]))
                return args
            depth-=1
        elif char=="," and depth==0:
            args.append(re.sub(r"\s+","",source[head:i]))
            head=i+1
    raise AssertionError("Unclosed invocation: "+marker)

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root",type=Path,default=Path(__file__).resolve().parents[2])
    args=parser.parse_args()
    base=args.source_root/"TMessagesProj/src/main/java/org/telegram/ui"
    count=0
    def check(condition,label):
        nonlocal count
        count+=1
        if not condition:
            raise AssertionError(label)
    for name in ("SharedMediaLayout","SearchViewPager"):
        source=(base/"Components"/(name+".java")).read_text(encoding="utf-8-sig")
        helper=block(source,"private boolean sendSelectedForwarding(")
        preflight=block(source,"private boolean checkSelectedForwardingAllowed(")
        prepare=block(source,"public DialogsActivity.DialogsActivityDelegate prepareForSending(")
        entry=block(source,"public boolean didSelectDialogs(")
        call=call_arguments(helper,"SendMessagesHelper.getInstance(forwardingAccount).sendMessage")
        # The first invocation is a comment SendMessageParams. Find the actual
        # native forwarding overload, not the surrounding algorithm or a copy.
        marker="SendMessagesHelper.getInstance(forwardingAccount).sendMessage(messages"
        location=helper.index(marker)
        call=call_arguments(helper[location:],"SendMessagesHelper.getInstance(forwardingAccount).sendMessage")
        expected=["messages","did","snapshot.hideSource","false","notify","scheduleDate",
                  "scheduleRepeatPeriod","replyTopics.get(i)","-1","payStars",
                  "monoForumPeers.get(i)","null"]
        check(call==expected,name+": actual native request arguments preserve source/captions/send mode/target")
        check("final int forwardingAccount = snapshot.account;" in helper,name+": account captured")
        check("snapshot.copyTargets()" in helper and "snapshot.copyMessages()" in helper,name+": frozen source/destinations")
        check("targets.size() > 1" in helper,name+": multi-target direct branch")
        check("scheduleDate != 0 || !notify" in helper,name+": scheduled and silent single targets use direct send")
        check("for (int i = 0; i < targets.size(); i++)" in helper,name+": all selected targets sent")
        check("final long did = targets.get(i).dialogId;" in helper,name+": each target id")
        check("findTopic(-target.dialogId, target.topicId)" in helper,name+": target topic lookup")
        check("replyTopics.add(replyTopic)" in helper and "monoForumPeers.add(monoForumPeer)" in helper,name+": target metadata captured before confirmation")
        confirmation=helper.index("ensurePaidMessagesMultiConfirmationTopicKeys")
        guard=helper.index("!checkSelectedForwardingAllowed(snapshot, fragment) || !snapshot.beginSend()",confirmation)
        clear=helper.index("clearForwardingSelection()",confirmation)
        actual_send=helper.index(marker,confirmation)
        check(confirmation<guard<clear<actual_send,name+": revalidation and one-shot guard precede selection clearing and send")
        check("messages.size() + (TextUtils.isEmpty(snapshot.comment) ? 0 : 1)" in helper,name+": price count per target")
        check("params.payStars = payStars;" in helper,name+": approved per-target price")
        check("snapshot.comment" in helper,name+": immutable captured comment")
        check("chatActivity.setCurrentAccount(forwardingAccount);" in helper,name+": preview belongs to source account")
        check("ForumUtilities.applyTopic(chatActivity, target);" in helper,name+": preview target topic")
        check("chatActivity.showFieldPanelForForward(true, messages, snapshot.hideSource);" in helper,name+": preview preserves selected hide choice")
        check("if (!fragment.presentFragment(chatActivity, true)) return false;" in helper,name+": failed preview does not discard selection")
        check("if (!snapshot.isSessionValid()) return false;" in preflight,name+": stale login blocked")
        check("ForwardingOptions.getRestriction(snapshot.account, messages, snapshot.hideSource)" in preflight,name+": native source restrictions retained")
        check("snapshot.hideSource && DialogObject.isEncryptedDialog(target.dialogId)" in preflight,name+": no hidden-copy fallback into secret chat")
        check("SendMessagesHelper.canSendMessageToChat(chat, message)" in preflight,name+": target media rights retained")
        check("AlertsCreator.checkSlowMode(getContext(), snapshot.account" in preflight,name+": target slow mode retained")
        check("public boolean supportsForwardingOptions() { return true; }" in source,name+": hide-source picker menu enabled")
        check("final ForwardingOptions.Snapshot sourceSession" in source,name+": login identity captured on opening picker")
        check("sourceSession.isSessionValid()" in entry,name+": direct selection validates original login")
        check("sourceSession.isSessionValid()" in prepare,name+": date callback validates original login")
        check("prepared.withTargets(targets, comment)" in prepare,name+": date callback preserves pre-dialog source/options")
        check("forwardingAccount, sourceMessages, new ArrayList<>(), null" in prepare,name+": source freeze before date selection")
        print("PASS "+name+": actual 12 native arguments, preview handoff, account/session, schedule/price guards and target permissions")
    dialogs=(base/"DialogsActivity.java").read_text(encoding="utf-8-sig")
    menu=block(dialogs,"private boolean onSendLongClick(")
    check(menu.index("delegate.prepareForSending(DialogsActivity.this)")<menu.index("AlertsCreator.createScheduleDatePickerDialog"),"schedule captures source before date picker")
    check(menu.index("final String scheduledComment")<menu.index("AlertsCreator.createScheduleDatePickerDialog"),"schedule freezes comment before date picker")
    check("scheduledDelegate.didSelectDialogs(DialogsActivity.this, scheduledTargets, scheduledComment" in menu,"date callback uses frozen targets/comment and prepared delegate")
    check("delegate.supportsForwardingOptions()" in menu,"unrelated gift/URL delegates excluded from hide-source menu")
    print("PASS "+str(count)+" static integration assertions; no Java/UI/network execution claimed.")

if __name__=="__main__":
    main()

