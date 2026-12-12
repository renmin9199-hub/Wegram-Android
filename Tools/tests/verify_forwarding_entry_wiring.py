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
        marker="sender.sendMessage(messages"
        location=helper.index(marker)
        call=call_arguments(helper[location:],"sender.sendMessage")
        expected=["messages","did","snapshot.hideSource","false","notify","scheduleDate",
                  "scheduleRepeatPeriod","reply","-1","payStars","monoPeer","null"]
        check(call==expected,name+": actual native request arguments preserve source/captions/send mode/target")
        check("final int forwardingAccount = snapshot.account;" in helper,name+": account captured")
        check("snapshot.copyTargets()" in helper and "snapshot.copyMessages()" in helper,name+": frozen source/destinations")
        check("targets.size() > 1" in helper,name+": multi-target direct branch")
        check("scheduleDate != 0 || !notify" in helper,name+": scheduled and silent single targets use direct send")
        check("for (int i = 0; i < targets.size(); i++)" in helper,name+": all selected targets sent")
        check("MessagesStorage.TopicKey target = targets.get(i);" in helper and "long did = target.dialogId;" in helper,name+": each target id")
        confirmation=helper.index("ensurePaidMessagesMultiConfirmationTopicKeys")
        check(helper.count("ForwardingOptions.resolveTopics(forwardingAccount, targets)") == 2,name+": validates topics before quoting and re-resolves after confirmation")
        guard=helper.index("if (!snapshot.beginSend())",confirmation)
        clear=helper.index("clearForwardingSelection()",confirmation)
        actual_send=helper.index(marker,confirmation)
        check(confirmation<guard<actual_send<clear,name+": revalidation and one-shot guard before send, selection cleared after accepted submission")
        check("messages.size() + (hasComment ? 1 : 0)" in helper,name+": price count per target")
        check("params.payStars = payStars;" in helper,name+": approved per-target price")
        comment=call_arguments(helper,"SendMessagesHelper.SendMessageParams.of")
        check(comment[0]=="snapshot.comment" and comment[6]=="snapshot.copyCommentEntities()",name+": forwards frozen text and entities")
        check(actual_send<helper.index("SendMessagesHelper.SendMessageParams.of",guard),name+": submit body before accompanying comment")
        check("fragment.showForwardingIssue(true, fragment::finishFragment)" in helper,name+": partial refusal remains visible until acknowledged")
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
        check("sendSelectedForwarding(nextPicker, prepared, notify, date, repeat)" in prepare,name+": date callback uses only the pre-dialog snapshot")
        check("forwardingAccount, sourceMessages, scheduledTargets, scheduledComment" in prepare,name+": freezes the source, targets, and comment before date selection")
        print("PASS "+name+": actual 12 native arguments, preview handoff, account/session, schedule/price guards and target permissions")
    dialogs=(base/"DialogsActivity.java").read_text(encoding="utf-8-sig")
    menu=block(dialogs,"private boolean onSendLongClick(")
    prepare_call="delegate.prepareForSending(DialogsActivity.this, scheduledTargets, comment)"
    check(menu.index("final CharSequence comment = commentView.getFieldText()")<menu.index(prepare_call)<menu.index("AlertsCreator.createScheduleDatePickerDialog"),"schedule captures the actual editable spans before date picker")
    check(menu.index("final String scheduledComment")<menu.index("AlertsCreator.createScheduleDatePickerDialog"),"schedule freezes comment before date picker")
    check(menu.index("forwardGroups.readyToSend()")<menu.index("final ArrayList<MessagesStorage.TopicKey> scheduledTargets"),"scheduled group sending never freezes a partially loaded selection")
    check("scheduledDelegate.didSelectDialogs(DialogsActivity.this, scheduledTargets, scheduledComment" in menu,"date callback uses frozen targets/comment and prepared delegate")
    check("delegate.supportsForwardingOptions()" in menu,"unrelated gift/URL delegates excluded from hide-source menu")
    chat=(base/"ChatActivity.java").read_text(encoding="utf-8-sig")
    chat_prepare=block(chat,"public DialogsActivity.DialogsActivityDelegate prepareForSending(")
    check("currentAccount, collectForwardingMessages(), scheduledTargets, scheduledComment" in chat_prepare,"chat captures rich scheduled content before picker")
    check("prepared, sendArguments, monoForumPeer, suggestion" in chat_prepare and "prepared.withTargets" not in chat_prepare,"chat date callback uses the frozen snapshot")
    chat_send=block(chat,"private boolean didSelectDialogs(DialogsActivity fragment, ArrayList<MessagesStorage.TopicKey> inputDids")
    chat_comment=call_arguments(chat_send,"SendMessagesHelper.SendMessageParams.of")
    check(chat_comment[0]=="message" and chat_comment[6]=="snapshot.copyCommentEntities()","chat comment sends independent snapshot entities")
    check(chat_send.index("if (!snapshot.beginSend())")<chat_send.index("SendMessagesHelper.SendMessageParams.of"),"chat applies one-shot gate before sending any comment")
    check(chat_send.count("ForwardingOptions.resolveTopics(") == 2,"chat validates the current topic again after pending confirmation")
    target_check=block((base/"ForwardGroups.java").read_text(encoding="utf-8-sig"),"ForwardingOptions.Snapshot checkTargets(")
    check("picker.groupTargetError(target, !TextUtils.isEmpty(input.comment), input.hideSource)" in target_check,"target revalidation reads the same frozen comment and hiding option")
    check("groupAdded.contains(target)" in target_check and "!readyToSend()" in target_check,"full picker rechecks group-added entries without filtering unrelated manual selections")
    check("picker.removeGroupTargets(unavailable)" in target_check and "return input.withTargets(Collections.emptyList());" in target_check,
          "revalidate every picked target, remove unavailable targets, and abort this attempt")
    share_code=(base/"Components/ShareAlert.java").read_text(encoding="utf-8-sig")
    share=block(share_code,"protected void sendInternal(")
    share_comment=call_arguments(share,"SendMessagesHelper.SendMessageParams.of")
    check(share_comment[0]=="forwardingSnapshot.comment" and share_comment[6]=="forwardingSnapshot.copyCommentEntities()","ShareAlert uses the same snapshot payload as the full picker")
    share_recheck=block(share_code,"private boolean recheckGroupSelection(")
    check(share_recheck.index("targetGroupPicker.isApplying()")<share_recheck.index("groupAddedDialogs.isEmpty()"),"ShareAlert waits before sending even if every selected group entry is still loading")
    check("return false;" in block(share_code,"public boolean supportsMultipleTopics("),"ShareAlert retains its native one-topic-per-peer rule")
    check("forwardingSnapshot.copyTargets().equals(currentGroupSelection())" in share,"late payment callback rejects stale grouped selections")
    check(share.count("ForwardingOptions.resolveTopics(currentAccount, targets)") == 2,"ShareAlert re-resolves live topics after payment")
    check("AlertsCreator.ensurePaidMessagesMultiConfirmationTopicKeys" in share,"ShareAlert quotes the exact forwarding targets and per-target count")
    operations=(base.parent/"messenger/ForwardingOptions.java").read_text(encoding="utf-8-sig")
    dispatch=block(operations,"public static TargetResult submitTarget(")
    check(dispatch.index("ForwardReceipt.submitBody") < dispatch.index("if (complete && comment != null) comment.run()"),
          "comment cannot be sent before the body is locally submitted")
    check("receipt.recordLocalRejection(target, result.sendResult())" in dispatch,"explicit native refusal reaches the target receipt")
    check("topic == null" in operations and "topic.topicStartMessage == null" in operations,"missing topics fail before constructing a MessageObject")
    print("PASS "+str(count)+" static integration assertions; no Java/UI/network execution claimed.")

if __name__=="__main__":
    main()

