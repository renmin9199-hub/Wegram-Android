"""Test managed-list publication and scroll anchors with the real view methods on a host JVM."""

import argparse
from pathlib import Path
import subprocess
import tempfile

SOURCE = Path(__file__).resolve().parents[2] / "TMessagesProj/src/main/java/org/telegram/ui/ManagedChatsActivity.java"

HARNESS = r"""
import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;

public class ManagedViewportTest {
    private static class TLRPC {
        static class Dialog {
            final long id;
            Dialog(long id) { this.id = id; }
        }
    }

    private static class View {
        int top;
        View(int top) { this.top = top; }
        int getTop() { return top; }
    }

    private static class DialogCell extends View {
        final long id;
        DialogCell(long id, int top) { super(top); this.id = id; }
        long getDialogId() { return id; }
    }

    private static class ListView {
        int firstVisible, padding = 8, anchor = -1, offset, framePosts;
        Runnable frame;
        List<DialogCell> children = new ArrayList<>();
        int getFirstVisiblePosition() { return firstVisible; }
        int getPaddingTop() { return padding; }
        int getChildCount() { return children.size(); }
        View getChildAt(int pos) { return pos < children.size() ? children.get(pos) : null; }
        void setSelectionFromTop(int pos, int offset) { anchor = pos; this.offset = offset; }
        void postOnAnimation(Runnable runnable) { frame = runnable; framePosts++; }
        void runFrame() {
            Runnable run = frame;
            frame = null;
            if (run != null) run.run();
        }
    }

    private static class Adapter {
        int publications;
        void notifyDataSetChanged() { publications++; }
    }

    private final ArrayList<TLRPC.Dialog> rows = dialogs(-1, -2, -3, -4, -5);
    private final ListView listView = new ListView();
    private final Adapter adapter = new Adapter();
    private final ArrayList<Long> rebound = new ArrayList<>();
    private boolean refreshPending, refreshScheduled, touchingList, scrollingList, paused;
    private final Runnable applyPendingRefresh = this::applyPendingRefresh;
    private int refreshes;
    private static int checks;

    private void refresh() { refreshes++; }
    private boolean isPaused() { return paused; }
    private void bindDialog(DialogCell cell, TLRPC.Dialog dialog, int position) {
        if (cell.id != dialog.id) throw new AssertionError("rebound wrong dialog");
        rebound.add(dialog.id);
    }

    // SOURCE_METHODS

    private static ArrayList<TLRPC.Dialog> dialogs(long... ids) {
        ArrayList<TLRPC.Dialog> result = new ArrayList<>();
        for (long id : ids) result.add(new TLRPC.Dialog(id));
        return result;
    }

    private static void check(boolean ok) {
        if (!ok) throw new AssertionError("viewport check " + (checks + 1));
        checks++;
    }

    public static void main(String[] args) {
        ManagedViewportTest view = new ManagedViewportTest();
        view.listView.children = Arrays.asList(new DialogCell(-1, 8), new DialogCell(-2, 58));
        view.publishRows(dialogs(-3, -1, -2, -4, -5));
        check(view.adapter.publications == 1 && view.listView.anchor == 0 && view.listView.offset == 0);
        view.listView.firstVisible = 1;
        view.listView.children = Arrays.asList(new DialogCell(-1, -12), new DialogCell(-2, 38));
        view.publishRows(dialogs(-5, -3, -2, -4, -1));
        check(view.adapter.publications == 2 && view.listView.anchor == 4 && view.listView.offset == -20);
        view.listView.firstVisible = 1;
        view.listView.children = Arrays.asList(new DialogCell(-3, -12), new DialogCell(-2, 38));
        view.publishRows(dialogs(-5, -4, -2, -1));
        check(view.adapter.publications == 3 && view.listView.anchor == 2 && view.listView.offset == 30);
        view.listView.firstVisible = 1;
        view.listView.children = Arrays.asList(new DialogCell(-4, -12), new DialogCell(-2, 38));
        view.publishRows(dialogs(-5, -4, -2, -1));
        check(view.adapter.publications == 3 && view.rebound.equals(Arrays.asList(-4L, -2L)));
        view.listView.firstVisible = 3;
        view.listView.children = Arrays.asList(new DialogCell(-1, -12));
        view.publishRows(dialogs(-5, -4, -2));
        check(view.adapter.publications == 4 && view.listView.anchor == 2 && view.listView.offset == -20);

        view.touchingList = true;
        view.requestRefresh();
        check(view.refreshPending && view.refreshes == 0 && view.listView.framePosts == 0);
        view.touchingList = false;
        view.scrollingList = true;
        view.scheduleRefresh();
        check(view.refreshPending && view.listView.framePosts == 0);
        view.scrollingList = false;
        view.scheduleRefresh();
        view.requestRefresh();
        check(view.listView.framePosts == 1 && view.refreshScheduled);
        view.touchingList = true;
        view.listView.runFrame();
        check(view.refreshes == 0 && view.refreshPending && !view.refreshScheduled);
        view.touchingList = false;
        view.paused = true;
        view.scheduleRefresh();
        check(view.listView.framePosts == 1);
        view.paused = false;
        view.scheduleRefresh();
        view.listView.runFrame();
        check(view.refreshes == 1 && !view.refreshPending && !view.refreshScheduled);
        System.out.println("PASS " + checks + " managed unread viewport and interaction assertions");
    }
}
"""


def snippet(text, name):
    start = text.index(name)
    i = text.index("{", start) + 1
    level = 1
    while level:
        level += (text[i] == "{") - (text[i] == "}")
        i += 1
    return text[start:i]


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jdk", required=True, type=Path)
    args = parser.parse_args()
    code = SOURCE.read_text(encoding="utf-8")
    assert "boolean hasStableIds()" in code and "getDialogId() != id" in code
    assert "controller.sortDialogsList(managed)" in code and "dialog -> dialog.pinned" in code
    assert "ViewConfiguration.getPressedStateDuration()" in code and "SCROLL_STATE_IDLE" in code
    methods = (
        "private void requestRefresh(", "private void scheduleRefresh(", "private void applyPendingRefresh(",
        "private static int positionOf(", "private static boolean sameOrder(", "private void publishRows(",
    )
    harness = HARNESS.replace("// SOURCE_METHODS", "\n".join(snippet(code, method) for method in methods))
    with tempfile.TemporaryDirectory() as directory:
        source = Path(directory) / "ManagedViewportTest.java"
        source.write_text(harness, encoding="utf-8")
        subprocess.run([str(args.jdk / "bin/javac"), "-d", directory, str(source)], check=True)
        subprocess.run([str(args.jdk / "bin/java"), "-cp", directory, "ManagedViewportTest"], check=True)


if __name__ == "__main__":
    main()

