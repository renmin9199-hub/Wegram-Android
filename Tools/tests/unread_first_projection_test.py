"""Verify unread-first display ordering against the production tier and projection on a host JVM."""

import argparse
from pathlib import Path
import importlib.util


FIXTURE = """
package org.telegram.messenger;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.List;
import java.util.function.Predicate;
import java.util.function.ToIntFunction;
import org.telegram.tgnet.TLRPC;

public final class UnreadFirstDisplayFixture {
    private static final Predicate<TLRPC.Dialog> FIXED =
            dialog -> dialog.pinned;
    private static final ToIntFunction<TLRPC.Dialog> TIER = dialog -> UnreadFirstOrder.tier(0, dialog);
    private static int assertions;

    private static TLRPC.Dialog dialog(char label, int unread, int mentions) {
        TLRPC.Dialog dialog = new TLRPC.TL_dialog();
        dialog.id = label;
        dialog.unread_count = unread;
        dialog.unread_mentions_count = mentions;
        return dialog;
    }

    private static String order(List<TLRPC.Dialog> dialogs) {
        List<String> labels = new ArrayList<>();
        for (TLRPC.Dialog dialog : dialogs) labels.add(String.valueOf((char) dialog.id));
        return String.join(",", labels);
    }

    private static void check(boolean condition, String description) {
        if (!condition) throw new AssertionError(description);
        assertions++;
    }

    public static void main(String[] args) {
        TLRPC.Dialog a = dialog('A', 1, 1); // Oldest: muted, with an unread mention.
        TLRPC.Dialog b = dialog('B', 1, 0); // Middle: ordinary unread.
        TLRPC.Dialog c = dialog('C', 0, 0); // Newest: read.
        MessagesController account = MessagesController.getInstance(0);
        account.setMute(a.id, 0, 2, 0);
        check(account.isDialogMuted(a.id, 0), "fixture applies native mute to A");
        check(TIER.applyAsInt(a) == UnreadFirstOrder.MENTION, "muted @ has mention priority");
        check(TIER.applyAsInt(b) == UnreadFirstOrder.UNREAD, "ordinary unread priority");
        check(TIER.applyAsInt(c) == UnreadFirstOrder.OTHER, "read priority");

        ArrayList<TLRPC.Dialog> nativeOrder = new ArrayList<>(Arrays.asList(c, b, a));
        UnreadFirstProjection projection = new UnreadFirstProjection();
        String before = order(projection.project(nativeOrder, FIXED, TIER, false, false));
        String after = order(projection.project(nativeOrder, FIXED, TIER, true, false));
        check(before.equals("C,B,A"), "disabled displays native order");
        check(after.equals("A,B,C"), "enabled prioritizes mention, unread, read");
        check(order(nativeOrder).equals("C,B,A"), "projection does not mutate native order");
        check(order(projection.project(nativeOrder, FIXED, TIER, false, false)).equals("C,B,A"),
                "disabling restores native order");
        System.out.println("Fixture display disabled: " + before);
        System.out.println("Fixture display enabled:  " + after);

        // A newer gray numeric badge must not jump above B's existing blue unread.
        TLRPC.Dialog gray = dialog('G', 2, 0);
        account.setMute(gray.id, 0, 2, 0);
        check(account.isDialogMuted(gray.id, 0), "fixture applies native mute to G");
        ArrayList<TLRPC.Dialog> mixedBadges = new ArrayList<>(Arrays.asList(gray, c, b, a));
        NotificationsController notifications = NotificationsController.getInstance(0);
        String orderedMixed = order(projection.project(mixedBadges, FIXED, TIER, true, false));
        check(orderedMixed.equals("A,B,G,C"), "blue ordinary unread precedes gray ordinary unread");
        notifications.showBadgeMuted = true;
        check(order(projection.project(mixedBadges, FIXED, TIER, true, false)).equals(orderedMixed),
                "launcher include-muted preference does not give gray ordinary unread priority");
        check(order(projection.project(mixedBadges, FIXED, TIER, false, false)).equals("G,C,B,A"),
                "disabling restores mixed native order");
        notifications.showBadgeMuted = false;
        System.out.println("Fixture mixed badges disabled: G,C,B,A");
        System.out.println("Fixture mixed badges enabled:  " + orderedMixed + " (both launcher mute settings)");

        TLRPC.Dialog pinned = dialog('P', 0, 0);
        pinned.pinned = true;
        TLRPC.Dialog archive = new TLRPC.TL_dialogFolder();
        archive.id = 'S';
        List<TLRPC.Dialog> fixedBefore = Arrays.asList(pinned, c, archive, b, a);
        List<TLRPC.Dialog> fixedAfter = UnreadFirstProjection.arrange(fixedBefore, FIXED, TIER);
        check(order(fixedAfter).equals("P,A,S,B,C"), "fixed rows hold absolute positions");
        check(fixedAfter.get(0) == pinned && fixedAfter.get(2) == archive, "fixed rows keep object identity");
        check(order(fixedBefore).equals("P,C,S,B,A"), "fixed input is not mutated");
        System.out.println("Fixture fixed rows before: " + order(fixedBefore));
        System.out.println("Fixture fixed rows after:  " + order(fixedAfter));

        TLRPC.Dialog d = dialog('D', 1, 0);
        TLRPC.Dialog e = dialog('E', 1, 1);
        TLRPC.Dialog f = dialog('F', 0, 0);
        check(order(UnreadFirstProjection.arrange(Arrays.asList(c, e, b, d, a, f), FIXED, TIER))
                .equals("E,A,B,D,C,F"), "equal-tier rows retain their native order");

        projection.project(nativeOrder, FIXED, TIER, true, false);
        a.unread_mentions_count = 0;
        a.unread_count = 0;
        b.unread_count = 0;
        check(order(projection.project(nativeOrder, FIXED, TIER, true, true)).equals("A,B,C"),
                "touch/scroll deferral holds the established projection");
        check(order(projection.project(nativeOrder, FIXED, TIER, true, false)).equals("C,B,A"),
                "idle refresh observes read state without changing native order");
        ArrayList<TLRPC.Dialog> nullableRows = new ArrayList<>(Arrays.asList(c, null, a));
        projection.project(nullableRows, FIXED, TIER, true, false);
        a.unread_mentions_count = 1;
        List<TLRPC.Dialog> touchRows = projection.project(nullableRows, FIXED, TIER, true, true);
        check(touchRows.get(0) == c && touchRows.get(1) == null && touchRows.get(2) == a,
                "temporary null sentinel is fixed and does not break touch deferral");
        List<TLRPC.Dialog> idleRows = projection.project(nullableRows, FIXED, TIER, true, false);
        check(idleRows.get(0) == a && idleRows.get(1) == null && idleRows.get(2) == c,
                "idle promotion crosses the fixed sentinel without displacing it");
        System.out.println("PASS " + assertions + " production display assertions");
    }
}
"""


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jdk", required=True, type=Path)
    args = parser.parse_args()
    # The restored embedded Python does not add the script directory to sys.path.
    support_file = Path(__file__).with_name("wegram_unread_tier_test.py")
    spec = importlib.util.spec_from_file_location("wegram_unread_tier_test", support_file)
    support = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(support)

    sources = support.production_sources()
    sources.pop(support.MESSENGER + "UnreadOrderHarness.java")
    production = support.MESSENGER + "UnreadFirstProjection.java"
    sources[production] = (support.JAVA / production).read_text(encoding="utf-8")
    sources[support.MESSENGER + "UnreadFirstDisplayFixture.java"] = FIXTURE
    support.run_harness(args.jdk.resolve() / "bin", sources, "org.telegram.messenger.UnreadFirstDisplayFixture")


if __name__ == "__main__":
    main()
