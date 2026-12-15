"""Check production quick reply insertion, scope, and inline arbitration on a host JVM."""

import argparse
from pathlib import Path
import re
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
JAVA = ROOT / "TMessagesProj/src/main/java/org/telegram"

HARNESS = r"""
public class ComposerQuickReplyTest {
    static class BaseInputConnection {
        static int getComposingSpanStart(Editable text) { return text.composing ? 0 : -1; }
    }

    static class Editable implements CharSequence {
        final StringBuilder contents;
        final Editor editor;
        boolean composing;
        int replacements;

        Editable(String initial, Editor editor) {
            contents = new StringBuilder(initial);
            this.editor = editor;
        }

        public int length() { return contents.length(); }
        public char charAt(int i) { return contents.charAt(i); }
        public CharSequence subSequence(int start, int end) { return contents.subSequence(start, end); }
        public String toString() { return contents.toString(); }

        public void replace(int start, int end, CharSequence replacement) {
            replacements++;
            contents.replace(start, end, replacement.toString());
            editor.onChanged(this, start, end - start, replacement.length());
        }
    }

    static class ComposerHistory {
        boolean composing, applying;
        int opened, closed;

        boolean inComposition() { return composing; }
        boolean applying() { return applying; }
        void begin() { opened++; }
        void end() { closed++; }
    }

    static class Editor {
        final ComposerHistory composerHistory = new ComposerHistory();
        final Editable builder;
        final Editor messageEditText = this;
        boolean replacingComposerText;
        boolean sendByEnter = true, ctrlPressed, shiftPressed, ignoreTextChange, isPaste, nextChangeIsSend;
        Object editingMessageObject;
        int sends, selection, refreshedSpans;

        Editor(String initial) { builder = new Editable(initial, this); }

        Editable getText() { return builder; }
        void setSelection(int position) { selection = position; }
        void invalidateQuotes(boolean updateLayout) {}
        void invalidateSpoilers() {}
        void notifySpansChanged() { refreshedSpans++; }

        /* BEGIN */
        /* END */
        /* HAS_COMPOSITION */
        /* PROGRAMMATIC */
        /* REPLACE */

        void onChanged(CharSequence charSequence, int start, int before, int count) {
            /* INFER_ENTER */
            if (nextChangeIsSend) {
                nextChangeIsSend = false;
                sends++;
            }
        }
    }

    static class QuickReplyStore {
        static class Reply {}
        static class Match {
            final int start, end;
            Match(int start, int end) { this.start = start; this.end = end; }
        }
    }

    static class QuickRepliesController { static class QuickReply {} }
    static class TLRPC {
        static class User { long id; }
        static class Chat { long id; }
    }
    static class MediaDataController { static class KeywordResult { String keyword, emoji; } }

    // One visible row. The store reuses its Reply while a cursor refresh replaces the result.
    static class Adapter { public void notifyDataSetChanged() {} }
    static class MentionsAdapter extends Adapter {
        static class StickerResult { Object sticker; }
        final ChatActivity chat = new ChatActivity();
        final QuickReplyStore.Reply cached = new QuickReplyStore.Reply();
        ChatActivity.LocalQuickReplyResults bound;
        int lastItemCount = 1;
        Object[] lastData = {cached};
        final boolean USE_DIVIDERS = false;
        MentionsAdapter delegate = this;
        void onItemCountUpdate(int oldCount, int newCount) {}
        int getItemCount() { return 1; }
        Object getItem(int position) { return cached; }
        void notifyItemChanged(int position) { bound = chat.visible; }
        void notifyItemRangeInserted(int start, int count) { expect(count == 0, "unexpected insertion"); }
        void notifyItemRangeRemoved(int start, int count) { expect(count == 0, "unexpected removal"); }
        /* ITEMS_EQUAL */
        /* NOTIFY_CHANGED */
    }

    static class ChatActivity {
        int currentAccount;
        long dialog, thread, topic;

        long getDialogId() { return dialog; }
        long getThreadId() { return thread; }
        long getTopicId() { return topic; }

        /* RESULTS */
        final ChatActivity mentionContainer = this;
        LocalQuickReplyResults visible, dismissedLocalReply;
        ChatActivity getAdapter() { return this; }
        LocalQuickReplyResults getLocalQuickReplyResults() { return visible; }
        void clearLocalQuickReplies() { visible = null; }
        /* DISMISS */
        LocalQuickReplyResults filter(LocalQuickReplyResults result) {
            /* FILTER_DISMISSED */
        }

        LocalQuickReplyResults capture(long owner, int start, int end, String trigger) {
            return new LocalQuickReplyResults(this, owner, new QuickReplyStore.Match(start, end), trigger, trigger.startsWith("//"));
        }
    }

    static void expect(boolean condition, String failure) {
        if (!condition) throw new AssertionError(failure);
    }

    static void checkRefreshedClose(String trigger) {
        MentionsAdapter adapter = new MentionsAdapter();
        ChatActivity chat = adapter.chat;
        int end = 5 + trigger.length();
        var old = adapter.bound = chat.capture(101, 5, end, trigger);
        var current = chat.visible = chat.capture(101, 5, end, trigger);
        adapter.notifyDataSetChanged();
        chat.dismissLocalQuickReplies(old);
        expect(chat.visible == current, "stale close callback must still be ignored");
        chat.dismissLocalQuickReplies(adapter.bound);
        expect(chat.visible == null, "close must bind the refreshed result for " + trigger);
        expect(chat.filter(chat.capture(101, 5, end, trigger)) == null, "same trigger stays dismissed");
        String edited = trigger.substring(0, trigger.length() - 1) + "x";
        expect(chat.filter(chat.capture(101, 5, end, edited)) != null && chat.filter(current) != null,
                "same-length trigger edit restores candidates and clears suppression for " + trigger);
    }

    public static void main(String[] args) {
        checkRefreshedClose("//wgqa74409");
        checkRefreshedClose("wgkeyword74409");
        System.out.println("PASS refreshed command and keyword close buttons, stale result rejection and suppression");
        Editor editor = new Editor("keep //test suffix");
        expect(editor.replaceComposerText(5, 11, "reply\n😀"), "replace composer range");
        expect(editor.getText().toString().equals("keep reply\n😀 suffix"), "preserve the leading and trailing draft");
        expect(editor.selection == 13 && editor.getText().replacements == 1, "caret follows the single in-place edit");
        expect(editor.composerHistory.opened == 1 && editor.composerHistory.closed == 1, "one native history batch");
        expect(editor.refreshedSpans == 1 && !editor.isProgrammaticComposerEdit(), "refresh spans and clear edit guard");

        Editor mentioned = new Editor("保留 @某人 价格 后文");
        int start = mentioned.getText().toString().indexOf("价格");
        expect(mentioned.replaceComposerText(start, start + 2, "报价已发") &&
                mentioned.getText().toString().equals("保留 @某人 报价已发 后文") &&
                mentioned.selection == start + 4 && mentioned.sends == 0,
                "keyword insertion keeps mention, prefix and suffix without sending");

        Editor trailing = new Editor("//test");
        expect(trailing.replaceComposerText(0, 6, "multiline response\n"), "insert trailing newline");
        expect(trailing.sends == 0, "inserting a trailing newline must not automatically send");

        trailing.composerHistory.applying = true;
        trailing.getText().replace(0, trailing.getText().length(), "//test");
        trailing.getText().replace(0, trailing.getText().length(), "multiline response\n");
        trailing.composerHistory.applying = false;
        expect(trailing.sends == 0, "history redo of a trailing newline must not automatically send");
        trailing.getText().replace(trailing.getText().length(), trailing.getText().length(), "\n");
        expect(trailing.sends == 1, "ordinary send by Enter retains its normal behavior");

        Editor composing = new Editor("//test");
        composing.getText().composing = true;
        expect(!composing.replaceComposerText(0, 6, "draft"), "reject native composing region");
        composing.getText().composing = false;
        composing.composerHistory.composing = true;
        expect(!composing.replaceComposerText(0, 6, "draft"), "reject active composing transaction");
        expect(composing.composerHistory.opened == 0 && composing.getText().replacements == 0,
                "composition is left untouched");
        expect(!editor.replaceComposerText(0, 999, "invalid"), "reject stale out-of-bounds ranges");

        ChatActivity chat = new ChatActivity();
        chat.dialog = 23;
        chat.thread = 42;
        chat.topic = 42;
        ChatActivity.LocalQuickReplyResults shown = chat.capture(101, 0, 6, "//test");
        chat.visible = shown;
        chat.dismissLocalQuickReplies(chat.capture(101, 0, 6, "//test"));
        expect(chat.visible == shown, "a recycled close control cannot dismiss the latest suggestions");
        chat.dismissLocalQuickReplies(shown);
        expect(chat.visible == null && chat.filter(chat.capture(101, 0, 6, "//test")) == null,
                "closing the panel suppresses the same word across refreshes");
        expect(chat.filter(chat.capture(101, 0, 6, "//next")) != null && chat.filter(shown) != null,
                "a different word restores suggestions, including a later return to the original word");
        expect(shown.sameTrigger(chat.capture(101, 0, 6, "//test")), "same composer and trigger");
        expect(!shown.sameTrigger(chat.capture(202, 0, 6, "//test")), "reject reused account slot");
        expect(!shown.sameTrigger(chat.capture(101, 1, 7, "//test")), "reject moved trigger");
        expect(!shown.sameTrigger(chat.capture(101, 0, 6, "//else")), "reject edited trigger");
        chat.topic++;
        expect(!shown.sameTrigger(chat.capture(101, 0, 6, "//test")), "reject topic change");
        chat.topic--;
        chat.thread++;
        expect(!shown.sameTrigger(chat.capture(101, 0, 6, "//test")), "reject thread change");
        chat.thread--;
        chat.dialog++;
        expect(!shown.sameTrigger(chat.capture(101, 0, 6, "//test")), "reject chat change");
        chat.dialog--;
        chat.currentAccount++;
        expect(!shown.sameTrigger(chat.capture(101, 0, 6, "//test")), "reject account change");
        System.out.println("PASS in-place composer insertion, one history transaction, send-by-enter, IME and stale scope guards");
    }
}
"""

INLINE_HARNESS = r"""
import java.util.HashMap;
import java.util.Map;
import java.util.Objects;

public class InlineQuickReplyTest {
    static class TLObject {}
    static class TLRPC {
        static class User extends TLObject {
            final boolean bot;
            final String bot_inline_placeholder;

            User(boolean bot, String placeholder) {
                this.bot = bot;
                this.bot_inline_placeholder = placeholder;
            }
        }
    }

    static class MessagesController {
        static final MessagesController instance = new MessagesController();
        final Map<String, TLObject> cachedPeers = new HashMap<>();

        static MessagesController getInstance(int account) { return instance; }
        TLObject getUserOrChat(String username) { return cachedPeers.get(username); }
    }

    static class ChatActivity {
        int refreshCount;
        void scheduleLocalQuickReplyRefresh() { refreshCount++; }

        static class LocalQuickReplyResults {
            static class Match { int start; }
            final Match match = new Match();
            final boolean command;
            LocalQuickReplyResults(boolean command) { this.command = command; }
        }
    }

    static class Delegate {
        void needChangePanelVisibility(boolean visible) {}
    }

    final int currentAccount = 0;
    final ChatActivity parentFragment = new ChatActivity();
    final Delegate delegate = new Delegate();
    boolean needBotContext = true;
    boolean allowBots = true;
    boolean noUserName;
    String searchingContextUsername;
    String nativeUsername;
    String nativeQuery;
    int nativeCalls;
    ChatActivity.LocalQuickReplyResults localQuickReplyResults;
    boolean localQuickReplyWaitingForInlineBot;

    void notifyDataSetChanged() {}

    // The two UI destinations are recorded, while the actual production decision is compiled below.
    void searchForContextBot(String username, String query) {
        nativeCalls++;
        nativeUsername = username;
        nativeQuery = query;
    }

    void showLocalQuickReplies(ChatActivity.LocalQuickReplyResults results, boolean preserveInlineRejection) {
        localQuickReplyWaitingForInlineBot = false;
        if (!preserveInlineRejection) {
            noUserName = false;
            searchingContextUsername = null;
        }
        localQuickReplyResults = results;
    }

    /* INLINE_METHODS */

    static void require(boolean ok, String detail) {
        if (!ok) throw new AssertionError(detail);
    }

    public static void main(String[] args) {
        final var match = new ChatActivity.LocalQuickReplyResults(true);
        final var adapter = new InlineQuickReplyTest();
        final var peers = MessagesController.instance.cachedPeers;

        adapter.showLocalQuickReplies(match, false);
        require(adapter.handleLocalQuickReplyCommand("@gif //", match), "pending bot claims the command");
        require(adapter.localQuickReplyResults == null, "a pending @gif query clears the previous local menu");
        require(adapter.localQuickReplyWaitingForInlineBot, "pending native result can recover after rejection");
        require(Objects.equals(adapter.nativeUsername, "gif") && Objects.equals(adapter.nativeQuery, "//"),
                "native lookup receives the slash query verbatim");
        require(adapter.hasInlineBotPriority("@gif //"), "pending bot also blocks a delayed local click");

        peers.put("gif", new TLRPC.User(true, "Search GIFs"));
        adapter.handleLocalQuickReplyCommand("@gif cats //客服", match);
        require(adapter.localQuickReplyResults == null && Objects.equals(adapter.nativeQuery, "cats //客服"),
                "resolved inline bot retains the full query");
        adapter.handleLocalQuickReplyCommand("正文 //客服", match);
        require(adapter.localQuickReplyResults == match, "ordinary text regains quick replies after inline mode");

        peers.put("someone", new TLRPC.User(false, null));
        final int callsBeforeOrdinary = adapter.nativeCalls;
        adapter.handleLocalQuickReplyCommand("@someone 你好 //客服", match);
        require(adapter.localQuickReplyResults == match && adapter.nativeCalls == callsBeforeOrdinary,
                "a cached ordinary leading mention allows immediate local replies");
        peers.put("publicchannel", new TLObject());
        require(!adapter.hasInlineBotPriority("@publicchannel //"), "a cached non-user peer is not an inline bot");
        peers.put("regularbot", new TLRPC.User(true, null));
        require(!adapter.hasInlineBotPriority("@regularbot //"), "a non-inline bot is treated as ordinary text");

        adapter.handleLocalQuickReplyCommand("@newperson 你好 //客服", match);
        require(adapter.localQuickReplyResults == null, "an uncached peer keeps native priority while unresolved");
        adapter.searchingContextUsername = "newperson";
        adapter.noUserName = true;
        adapter.resumeLocalQuickRepliesAfterInlineRejection();
        require(adapter.parentFragment.refreshCount == 1, "a native rejection requests a fresh composer evaluation");
        adapter.handleLocalQuickReplyCommand("@newperson 你好 //客服", match);
        require(adapter.localQuickReplyResults == match && !adapter.hasInlineBotPriority("@newperson 你好 //客服"),
                "after rejection the same ordinary query can show and insert a local template");
        require(adapter.hasInlineBotPriority("@otherperson 你好 //客服"), "a rejection does not apply to a different username");

        adapter.handleLocalQuickReplyCommand("@otherperson //", match);
        adapter.clearLocalQuickReplies();
        adapter.resumeLocalQuickRepliesAfterInlineRejection();
        require(adapter.parentFragment.refreshCount == 1, "a cancelled local candidate ignores a late rejection");
        require(!adapter.hasInlineBotPriority("前缀 @gif //") && !adapter.hasInlineBotPriority("@-gif //")
                && !adapter.hasInlineBotPriority("@gif　//"), "only the native leading ASCII username and space start inline mode");
        require(InlineBotQuery.parse("@somebot").query.isEmpty(), "native no-space bot suffix still requests an empty query");
        var inlineKeyword = new ChatActivity.LocalQuickReplyResults(false);
        inlineKeyword.match.start = 5;
        require(adapter.handleLocalQuickReplyCommand("@gif 价格", inlineKeyword)
                && adapter.localQuickReplyResults == null && Objects.equals(adapter.nativeQuery, "价格"),
                "native inline search owns the full query even if it matches a local keyword");
        adapter.needBotContext = false;
        adapter.handleLocalQuickReplyCommand("@gif //", match);
        require(adapter.localQuickReplyResults == match, "contexts without inline search can still show local commands");
        ChatActivity.LocalQuickReplyResults embedded = new ChatActivity.LocalQuickReplyResults(false);
        embedded.match.start = 4;
        require(adapter.handleLocalQuickReplyCommand("@某人 价格", embedded)
                && adapter.localQuickReplyResults == embedded, "keyword after mention uses current token");
        require(!adapter.handleLocalQuickReplyCommand("@gif //", new ChatActivity.LocalQuickReplyResults(false)),
                "ordinary keyword matches still use the native arbitration path");
        System.out.println("PASS inline pending, recognized, rejected, cancelled, and ordinary mention arbitration");
    }
}
"""


def block(source: str, anchor: str) -> str:
    """Extract a simple production Java declaration through its closing brace."""
    start = source.index(anchor)
    start_brace = source.index("{", start)
    depth = 1
    index = start_brace + 1
    while depth:
        depth += (source[index] == "{") - (source[index] == "}")
        index += 1
    return source[start:index]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jdk", required=True, type=Path)
    args = parser.parse_args()

    caption = (JAVA / "ui/Components/EditTextCaption.java").read_text(encoding="utf-8")
    enter = (JAVA / "ui/Components/ChatActivityEnterView.java").read_text(encoding="utf-8")
    chat = (JAVA / "ui/ChatActivity.java").read_text(encoding="utf-8")
    adapter = (JAVA / "ui/Adapters/MentionsAdapter.java").read_text(encoding="utf-8")
    find = block(chat, "public LocalQuickReplyResults findLocalQuickReplies(")
    insert = block(chat, "private void insertLocalQuickReply(")
    assert "hasComposerComposition()" in find and "QuickReplyStore.find(currentAccount, localQuickReplyOwner," in find
    assert "localQuickReplyOwner != QuickReplyStore.owner(currentAccount)" in find
    assert "localQuickReplyOwner = QuickReplyStore.owner(currentAccount)" in block(chat, "public boolean onFragmentCreate()")
    assert find.index("!localQuickRepliesReady") < find.index("QuickReplyStore.find(")
    prewarm = block(chat, "QuickReplyStore.prepareForTyping(")
    assert "isFinished" in prewarm and "scheduleLocalQuickReplyRefresh()" in prewarm
    assert "insertLocalQuickReply" not in prewarm and "setText(" not in prewarm
    assert "shown.sameTrigger(current)" in insert and "replaceWithLocalQuickReply" in insert
    assert "sendMessage(" not in insert
    assert "handleLocalQuickReplyCommand(text, local)" in block(adapter, "public void searchUsernameOrHashtag(")
    assert "adapter.hasInlineBotPriority(input)" in insert
    assert "result.sameTrigger(dismissedLocalReply)" in chat and "dismissedLocalReply = shown" in chat
    assert "dismissLocalQuickReplies(" in adapter and "ic_ab_close" in adapter
    assert re.search(r"if \(foundType == -1\) \{\s*if \(local != null\) \{\s*showLocalQuickReplies", adapter)

    source = HARNESS
    for marker, method in {
        "BEGIN": "private void beginHistoryEdit()",
        "END": "private void endHistoryEdit()",
        "HAS_COMPOSITION": "boolean hasComposerComposition()",
        "PROGRAMMATIC": "boolean isProgrammaticComposerEdit()",
        "REPLACE": "boolean replaceComposerText(",
    }.items():
        source = source.replace(f"/* {marker} */", block(caption, method))
    enter_condition = re.search(r"if \([^\n]*sendByEnter && !ctrlPressed[^\n]*\)\s*\{\s*nextChangeIsSend = true;\s*\}", enter)
    assert enter_condition
    source = source.replace("/* INFER_ENTER */", enter_condition[0])
    source = source.replace("/* RESULTS */", block(chat, "public static final class LocalQuickReplyResults"))
    source = source.replace("/* ITEMS_EQUAL */", block(adapter, "private boolean itemsEqual("))
    source = source.replace("/* NOTIFY_CHANGED */", block(adapter, "public void notifyDataSetChanged()"))
    source = source.replace("/* DISMISS */", block(chat, "public void dismissLocalQuickReplies("))
    start = chat.index("if (result.sameTrigger(dismissedLocalReply))")
    source = source.replace("/* FILTER_DISMISSED */", chat[start:chat.index("return result;", start)+len("return result;")])
    source = source.replace("android.view.inputmethod.BaseInputConnection", "BaseInputConnection")
    with tempfile.TemporaryDirectory(prefix="wegram-quick-reply-") as tmp:
        path = Path(tmp) / "ComposerQuickReplyTest.java"
        path.write_text(source, encoding="utf-8")
        subprocess.run([str(args.jdk / "bin/java"), str(path)], check=True)
        inline_methods = (
            "private static boolean isInlineBot(",
            "private static final class InlineBotQuery",
            "private boolean isRejectedInlineBot(",
            "private boolean hasInlineBotPriority(",
            "public boolean hasInlineBotPriority(",
            "private void resumeLocalQuickRepliesAfterInlineRejection(",
            "private boolean handleLocalQuickReplyCommand(",
            "public void clearLocalQuickReplies()",
        )
        inline_source = INLINE_HARNESS.replace("/* INLINE_METHODS */", "\n\n".join(block(adapter, method) for method in inline_methods))
        path = Path(tmp) / "InlineQuickReplyTest.java"
        path.write_text(inline_source, encoding="utf-8")
        subprocess.run([str(args.jdk / "bin/java"), str(path)], check=True)


if __name__ == "__main__":
    main()
