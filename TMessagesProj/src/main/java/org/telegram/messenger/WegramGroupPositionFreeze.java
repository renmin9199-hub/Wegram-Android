package org.telegram.messenger;

import android.content.SharedPreferences;

import org.telegram.tgnet.TLRPC;

import java.util.ArrayList;
import java.util.Collections;
import java.util.Comparator;
import java.util.HashMap;
import java.util.Map;
import java.util.function.IntPredicate;
import java.util.function.LongPredicate;
import java.util.function.Predicate;

/** Stops muted groups from overtaking other chats in an enabled folder. */
public final class WegramGroupPositionFreeze {
    public static final int SYNTHETIC_GROUP_FILTER_ID = Integer.MAX_VALUE - 1;
    private static final String KEY_PREFIX = "freeze_muted_group_positions_";

    private WegramGroupPositionFreeze() {}

    public static boolean isEnabled(int account, int filterId) {
        if (filterId <= 0 || account != UserConfig.selectedAccount || !UserConfig.isAccountActivated(account)) {
            return false;
        }
        UserConfig config = UserConfig.getInstance(account);
        long owner = config.getClientUserId();
        if (owner <= 0 || config.getLocalDataSession(owner) == 0) return false;
        try {
            return WegramLocal.settings("chat_behavior", owner).getBoolean(KEY_PREFIX + filterId, false);
        } catch (RuntimeException error) {
            return false;
        }
    }

    public static boolean setEnabled(int account, int filterId, long owner, long session, boolean enabled) {
        if (filterId <= 0 || owner <= 0 || session == 0 || account != UserConfig.selectedAccount
                || !UserConfig.isAccountActivated(account)) {
            return false;
        }
        try {
            return UserConfig.getInstance(account).runForLocalDataSession(owner, session,
                    () -> account == UserConfig.selectedAccount && writeEnabled(owner, filterId, enabled));
        } catch (RuntimeException error) {
            return false;
        }
    }

    private static boolean writeEnabled(long owner, int filterId, boolean enabled) {
        SharedPreferences preferences = WegramLocal.settings("chat_behavior", owner);
        String key = KEY_PREFIX + filterId;
        boolean previous = preferences.getBoolean(key, false);
        if (previous == enabled) return true;
        SharedPreferences.Editor editor = preferences.edit();
        if (enabled) editor.putBoolean(key, true);
        else editor.remove(key);
        editor.apply();
        return true;
    }

    static void pruneRemovedNativeFolders(UserConfig config, long owner, long session, IntPredicate hasNativeFolder) {
        if (owner <= 0 || session == 0) return;
        try {
            config.runForLocalDataSession(owner, session, () -> {
                SharedPreferences preferences = WegramLocal.settings("chat_behavior", owner);
                SharedPreferences.Editor editor = null;
                for (String key : preferences.getAll().keySet()) {
                    if (!key.startsWith(KEY_PREFIX)) continue;
                    int id;
                    try {
                        id = Integer.parseInt(key.substring(KEY_PREFIX.length()));
                    } catch (NumberFormatException error) {
                        continue;
                    }
                    if (id <= 0 || id == SYNTHETIC_GROUP_FILTER_ID || hasNativeFolder.test(id)) continue;
                    if (editor == null) editor = preferences.edit();
                    editor.remove(key);
                }
                if (editor != null) editor.apply();
                return true;
            });
        } catch (RuntimeException error) {
            FileLog.e(error);
        }
    }

    /** Owned by one displayed account/list/filter and discarded on a context change. */
    public static final class DisplayState {
        private Map<Long, Position> previous = Collections.emptyMap();

        public void reset() {
            previous = Collections.emptyMap();
        }
    }

    private record Position(int index, int ordinaryBefore) {}

    private record Anchor(TLRPC.Dialog dialog, int previousIndex, int ordinaryBefore) {}

    /**
     * Projects already sorted native/Unread First rows. Fixed rows keep their exact slots.
     * The adapter calls this only while the feature is enabled.
     */
    public static ArrayList<TLRPC.Dialog> project(ArrayList<TLRPC.Dialog> next, DisplayState state,
            LongPredicate freezeEligible, Predicate<TLRPC.Dialog> isFixed) {
        Map<Long, Position> previous = state.previous;
        Map<Long, Position> current = null;
        int ordinaryBefore = 0;
        int unanchoredBefore = 0;
        int lastPreviousIndex = -1;
        boolean needsProjection = false;
        for (int i = 0; i < next.size(); i++) {
            TLRPC.Dialog row = next.get(i);
            if (isFixedRow(row, isFixed)) {
                continue;
            }
            if (DialogObject.isChatDialog(row.id) && freezeEligible.test(row.id)) {
                if (current == null) current = new HashMap<>();
                if (current.put(row.id, new Position(i, ordinaryBefore)) != null) {
                    state.reset();
                    return next;
                }
                Position before = previous.get(row.id);
                if (before != null) {
                    needsProjection |= before.ordinaryBefore > unanchoredBefore || before.index < lastPreviousIndex;
                    lastPreviousIndex = before.index;
                    continue;
                }
            } else {
                ordinaryBefore++;
            }
            unanchoredBefore++;
        }
        state.previous = current == null ? Collections.emptyMap() : current;
        return needsProjection ? placeAnchors(next, previous, current, isFixed) : next;
    }

    private static boolean isFixedRow(TLRPC.Dialog row, Predicate<TLRPC.Dialog> isFixed) {
        return row == null || row instanceof TLRPC.TL_dialogFolder || row instanceof TLRPC.TL_dialogCommunity
                || isFixed.test(row);
    }

    private static ArrayList<TLRPC.Dialog> placeAnchors(ArrayList<TLRPC.Dialog> next, Map<Long, Position> previous,
            Map<Long, Position> current, Predicate<TLRPC.Dialog> isFixed) {
        int[] movable = new int[next.size()];
        int count = 0;
        ArrayList<Anchor> anchors = new ArrayList<>();
        ArrayList<TLRPC.Dialog> unanchored = new ArrayList<>();
        for (int i = 0; i < next.size(); i++) {
            TLRPC.Dialog row = next.get(i);
            if (isFixedRow(row, isFixed)) continue;
            movable[count++] = i;
            Position before = current.containsKey(row.id) ? previous.get(row.id) : null;
            if (before == null) {
                unanchored.add(row);
            } else {
                // Keep the old relative gap as a lower bound. New activity above a muted group
                // can move it down naturally, and another muted group's promotion cannot displace it.
                anchors.add(new Anchor(row, before.index, Math.max(before.ordinaryBefore, unanchored.size())));
            }
        }

        anchors.sort(Comparator.comparingInt(Anchor::previousIndex));
        ArrayList<TLRPC.Dialog> result = null;
        int nextAnchor = 0;
        int nextUnanchored = 0;
        int ordinaryBefore = 0;
        for (int i = 0; i < count; i++) {
            Anchor anchor = nextAnchor < anchors.size() ? anchors.get(nextAnchor) : null;
            TLRPC.Dialog row;
            if (anchor != null && (nextUnanchored >= unanchored.size() || nextUnanchored >= anchor.ordinaryBefore)) {
                row = anchor.dialog;
                nextAnchor++;
            } else {
                row = unanchored.get(nextUnanchored++);
            }
            int slot = movable[i];
            if (current.containsKey(row.id)) {
                current.put(row.id, new Position(slot, ordinaryBefore));
            } else {
                ordinaryBefore++;
            }
            if (row != next.get(slot)) {
                if (result == null) result = new ArrayList<>(next);
                result.set(slot, row);
            }
        }
        return result == null ? next : result;
    }
}
