"""Check the production local quick reply insertion, send guard, and scope snapshots on a host JVM."""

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
        static class Match {
            final int start, end;
            Match(int start, int end) { this.start = start; this.end = end; }
        }
    }

    static class ChatActivity {
        int currentAccount;
        long dialog, thread, topic;

        long getDialogId() { return dialog; }
        long getThreadId() { return thread; }
        long getTopicId() { return topic; }

        /* RESULTS */

        LocalQuickReplyResults capture(long owner, int start, int end, String trigger) {
            return new LocalQuickReplyResults(this, owner, new QuickReplyStore.Match(start, end), trigger, true);
        }
    }

    static void expect(boolean condition, String failure) {
        if (!condition) throw new AssertionError(failure);
    }

    public static void main(String[] args) {
        Editor editor = new Editor("keep //test suffix");
        expect(editor.replaceComposerText(5, 11, "reply\n😀"), "replace composer range");
        expect(editor.getText().toString().equals("keep reply\n😀 suffix"), "preserve the leading and trailing draft");
        expect(editor.selection == 13 && editor.getText().replacements == 1, "caret follows the single in-place edit");
        expect(editor.composerHistory.opened == 1 && editor.composerHistory.closed == 1, "one native history batch");
        expect(editor.refreshedSpans == 1 && !editor.isProgrammaticComposerEdit(), "refresh spans and clear edit guard");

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
    assert "shown.sameTrigger(current)" in insert and "replaceWithLocalQuickReply" in insert
    assert "sendMessage(" not in insert
    assert re.search(r"if \(local != null && local\.command\) \{\s*showLocalQuickReplies", adapter)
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
    source = source.replace("android.view.inputmethod.BaseInputConnection", "BaseInputConnection")
    with tempfile.TemporaryDirectory(prefix="wegram-quick-reply-") as tmp:
        path = Path(tmp) / "ComposerQuickReplyTest.java"
        path.write_text(source, encoding="utf-8")
        subprocess.run([str(args.jdk / "bin/java"), str(path)], check=True)


if __name__ == "__main__":
    main()
