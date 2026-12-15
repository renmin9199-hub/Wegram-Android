"""Run the production muted-group projection against controlled list changes."""

import argparse
from pathlib import Path
import subprocess
import tempfile


ROOT = Path(__file__).resolve().parents[2]
PRODUCTION = ROOT / "TMessagesProj/src/main/java/org/telegram/messenger/WegramGroupPositionFreeze.java"
HARNESS = """
import java.util.*;
import java.util.function.*;

public class GroupPositionTest {
    static final class TLRPC {
        static class Dialog {
            final long id;
            Dialog(long id) { this.id = id; }
        }
        static class TL_dialogFolder extends Dialog {
            TL_dialogFolder(long id) { super(id); }
        }
        static class TL_dialogCommunity extends Dialog {
            TL_dialogCommunity(long id) { super(id); }
        }
    }
    static final class DialogObject {
        static boolean isChatDialog(long id) { return id < 0; }
    }

    // PRODUCTION

    static int checks;
    static final Set<Long> muted = new HashSet<>(List.of(-1L, -2L, -3L));
    static final long PIN = 100, PROMO = 101;
    static final LongPredicate ELIGIBLE = muted::contains;
    static final Predicate<TLRPC.Dialog> FIXED = row -> row.id == PIN || row.id == PROMO;

    static ArrayList<TLRPC.Dialog> rows(long... ids) {
        ArrayList<TLRPC.Dialog> rows = new ArrayList<>();
        for (long id : ids) rows.add(new TLRPC.Dialog(id));
        return rows;
    }

    static List<Long> ids(List<TLRPC.Dialog> rows) {
        return rows.stream().map(row -> row.id).toList();
    }

    static void check(boolean condition) {
        checks++;
        if (!condition) throw new AssertionError("Group projection assertion " + checks);
    }

    static void checkOrder(DisplayState state, long[] input, Long... expected) {
        ArrayList<TLRPC.Dialog> rows = rows(input);
        List<TLRPC.Dialog> output = project(rows, state, ELIGIBLE, FIXED);
        if (!ids(output).equals(List.of(expected))) {
            throw new AssertionError("Expected " + List.of(expected) + " but got " + ids(output));
        }
        checks++;
    }

    static int ordinaryBefore(List<TLRPC.Dialog> rows, long peer) {
        int count = 0;
        for (TLRPC.Dialog row : rows) {
            if (row.id == peer) return count;
            if (!muted.contains(row.id) && !FIXED.test(row)) count++;
        }
        throw new AssertionError("Missing row " + peer);
    }

    public static void main(String[] args) {
        DisplayState state = new DisplayState();
        checkOrder(state, new long[]{-1, -2, 1, 2}, -1L, -2L, 1L, 2L);
        checkOrder(state, new long[]{1, -1, -2, 2}, 1L, -1L, -2L, 2L);
        checkOrder(state, new long[]{-2, 1, -1, 2}, 1L, -1L, -2L, 2L);
        checkOrder(state, new long[]{2, -2, 1, -1}, 2L, 1L, -1L, -2L);

        state.reset();
        checkOrder(state, new long[]{PIN, 1, 2, 3, 4, PROMO, 5, 6, 7, -1},
                PIN, 1L, 2L, 3L, 4L, PROMO, 5L, 6L, 7L, -1L);
        checkOrder(state, new long[]{PIN, -1, 1, 2, 3, PROMO, 4, 5, 6, 7},
                PIN, 1L, 2L, 3L, 4L, PROMO, 5L, 6L, 7L, -1L);
        checkOrder(state, new long[]{PIN, -1, 6, 7}, PIN, 6L, 7L, -1L);
        muted.remove(-1L);
        checkOrder(state, new long[]{PIN, -1, 6, 7}, PIN, -1L, 6L, 7L);
        muted.add(-1L);

        // A newly muted or newly visible group cannot replace an ordinary chat in an old gap.
        state.reset();
        checkOrder(state, new long[]{1, -1}, 1L, -1L);
        checkOrder(state, new long[]{-2, -1, 1}, -2L, 1L, -1L);
        checkOrder(state, new long[]{-1, -2, 1}, -2L, 1L, -1L);
        state.reset();
        checkOrder(state, new long[]{1, 2, -1}, 1L, 2L, -1L);
        checkOrder(state, new long[]{-2, -1, PIN, 1, 2}, -2L, 1L, PIN, 2L, -1L);
        // Preserve new groups' native order when enough ordinary rows remain.
        state.reset();
        checkOrder(state, new long[]{1, -1, 2}, 1L, -1L, 2L);
        checkOrder(state, new long[]{1, -2, -1, 2}, 1L, -2L, -1L, 2L);

        state.reset();
        ArrayList<TLRPC.Dialog> sample = rows(1, 2, -1, 3, -2, 4, -3, PIN, PROMO);
        List<TLRPC.Dialog> displayed = project(sample, state, ELIGIBLE, FIXED);
        Random random = new Random(443207);
        for (int iteration = 0; iteration < 300; iteration++) {
            ArrayList<TLRPC.Dialog> next = new ArrayList<>(sample);
            Collections.shuffle(next, random);
            ArrayList<TLRPC.Dialog> output = project(next, state, ELIGIBLE, FIXED);
            check(new HashSet<>(ids(output)).equals(new HashSet<>(ids(next))) && output.size() == next.size());
            check(output.stream().filter(row -> muted.contains(row.id)).map(row -> row.id).toList()
                    .equals(List.of(-1L, -2L, -3L)));
            check(output.stream().filter(row -> !muted.contains(row.id) && !FIXED.test(row)).map(row -> row.id).toList()
                    .equals(next.stream().filter(row -> !muted.contains(row.id) && !FIXED.test(row)).map(row -> row.id).toList()));
            for (int i = 0; i < next.size(); i++) {
                if (FIXED.test(next.get(i))) check(output.get(i) == next.get(i));
            }
            for (long peer : muted) {
                check(ordinaryBefore(output, peer) >= ordinaryBefore(displayed, peer));
                check(ordinaryBefore(output, peer) >= ordinaryBefore(next, peer));
            }
            displayed = output;
        }
        System.out.println("PASS " + checks + " production mute projection assertions.");
    }
}
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jdk", required=True, type=Path)
    args = parser.parse_args()
    code = PRODUCTION.read_text(encoding="utf-8")
    start = code.index("    public static final class DisplayState")
    implementation = code[start:code.rindex("}")]
    with tempfile.TemporaryDirectory(prefix="wegram-group-position-") as tmp:
        directory = Path(tmp)
        source = directory / "GroupPositionTest.java"
        source.write_text(HARNESS.replace("// PRODUCTION", implementation), encoding="utf-8")
        subprocess.run([str(args.jdk / "bin/javac"), "-encoding", "UTF-8", "-d", tmp, str(source)], check=True)
        subprocess.run([str(args.jdk / "bin/java"), "-cp", tmp, "GroupPositionTest"], check=True)


if __name__ == "__main__":
    main()
