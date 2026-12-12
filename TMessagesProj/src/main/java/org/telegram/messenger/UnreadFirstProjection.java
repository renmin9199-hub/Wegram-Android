/*
 * Wegram project contribution: the stable unread-first dialog list projection.
 * See COPYRIGHT.md in the repository root for provenance and rights-holder status.
 */

package org.telegram.messenger;

import org.telegram.tgnet.TLRPC;

import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.function.Predicate;
import java.util.function.ToIntFunction;

/** Reorders a display copy while keeping every fixed row in its native slot. */
public final class UnreadFirstProjection {
    private ArrayList<TLRPC.Dialog> previous;

    public boolean hasOrder() {
        return previous != null;
    }

    public void reset() {
        previous = null;
    }

    public static ArrayList<TLRPC.Dialog> arrange(List<TLRPC.Dialog> nativeRows, Predicate<TLRPC.Dialog> pinned,
            ToIntFunction<TLRPC.Dialog> tier) {
        ArrayList<TLRPC.Dialog> mentions = new ArrayList<>();
        ArrayList<TLRPC.Dialog> unread = new ArrayList<>();
        ArrayList<TLRPC.Dialog> read = new ArrayList<>();
        ArrayList<Integer> slots = new ArrayList<>();
        for (int i = 0; i < nativeRows.size(); i++) {
            TLRPC.Dialog dialog = nativeRows.get(i);
            if (isFixed(dialog, pinned)) continue;
            slots.add(i);
            switch (tier.applyAsInt(dialog)) {
                case UnreadFirstOrder.MENTION:
                    mentions.add(dialog);
                    break;
                case UnreadFirstOrder.UNREAD:
                    unread.add(dialog);
                    break;
                default:
                    read.add(dialog);
            }
        }
        ArrayList<TLRPC.Dialog> result = new ArrayList<>(nativeRows);
        int slot = writeSlots(result, slots, 0, mentions);
        slot = writeSlots(result, slots, slot, unread);
        writeSlots(result, slots, slot, read);
        return result;
    }

    public ArrayList<TLRPC.Dialog> project(ArrayList<TLRPC.Dialog> nativeRows, Predicate<TLRPC.Dialog> pinned,
            ToIntFunction<TLRPC.Dialog> tier, boolean enabled, boolean defer) {
        if (!enabled && (!defer || previous == null)) {
            reset();
            return nativeRows;
        }
        if (!defer) {
            previous = arrange(nativeRows, pinned, tier);
        } else if (previous == null) {
            previous = new ArrayList<>(nativeRows);
        } else {
            previous = keepDisplayedOrder(nativeRows, pinned);
        }
        return previous;
    }

    private ArrayList<TLRPC.Dialog> keepDisplayedOrder(List<TLRPC.Dialog> nativeRows, Predicate<TLRPC.Dialog> pinned) {
        ArrayList<TLRPC.Dialog> result = new ArrayList<>(nativeRows);
        HashMap<Long, TLRPC.Dialog> remaining = new HashMap<>();
        ArrayList<Integer> slots = new ArrayList<>();
        for (int i = 0; i < nativeRows.size(); i++) {
            TLRPC.Dialog dialog = nativeRows.get(i);
            if (isFixed(dialog, pinned)) continue;
            remaining.put(dialog.id, dialog);
            slots.add(i);
        }

        int slot = 0;
        for (TLRPC.Dialog old : previous) {
            if (old == null) continue;
            TLRPC.Dialog current = remaining.remove(old.id);
            if (current != null) result.set(slots.get(slot++), current);
        }
        // Preserve the native relative order of newly added rows until the next idle update.
        for (TLRPC.Dialog dialog : nativeRows) {
            if (dialog == null) continue;
            TLRPC.Dialog current = remaining.remove(dialog.id);
            if (current != null) result.set(slots.get(slot++), current);
        }
        return result;
    }

    private static boolean isFixed(TLRPC.Dialog dialog, Predicate<TLRPC.Dialog> pinned) {
        return !(dialog instanceof TLRPC.TL_dialog) || dialog.id == 0 || dialog.isFolder
                || DialogObject.isFolderDialogId(dialog.id) || pinned.test(dialog);
    }

    private static int writeSlots(ArrayList<TLRPC.Dialog> result, ArrayList<Integer> slots, int offset,
            List<TLRPC.Dialog> rows) {
        for (TLRPC.Dialog dialog : rows) {
            result.set(slots.get(offset++), dialog);
        }
        return offset;
    }
}
