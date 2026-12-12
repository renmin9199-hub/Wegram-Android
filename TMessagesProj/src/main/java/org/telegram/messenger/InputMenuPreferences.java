/*
 * Wegram project contribution: local ordering and visibility preferences for editing actions.
 * See COPYRIGHT.md in the repository root for provenance and rights-holder status.
 */

package org.telegram.messenger;

import android.content.SharedPreferences;

import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collection;
import java.util.Collections;
import java.util.EnumMap;
import java.util.EnumSet;
import java.util.Iterator;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.function.ToIntFunction;

/** Device-wide preferences for the editor's native text menu. */
public final class InputMenuPreferences {
    private static final String LAYOUT = "layout_v1";
    private static final String RETIRED_REDO = "redo";

    public enum Action {
        CUT("cut", android.R.id.cut, R.string.WgInputCut),
        COPY("copy", android.R.id.copy, R.string.Copy),
        PASTE("paste", android.R.id.paste, R.string.Paste),
        PASTE_PLAIN("paste_plain", android.R.id.pasteAsPlainText, R.string.WgInputPastePlain),
        SELECT_ALL("select_all", android.R.id.selectAll, R.string.SelectAll),
        QUOTE("quote", R.id.menu_quote, R.string.Quote),
        SPOILER("spoiler", R.id.menu_spoiler, R.string.Spoiler),
        BOLD("bold", R.id.menu_bold, R.string.Bold),
        ITALIC("italic", R.id.menu_italic, R.string.Italic),
        MONO("monospace", R.id.menu_mono, R.string.Mono),
        STRIKE("strikethrough", R.id.menu_strike, R.string.Strike),
        UNDERLINE("underline", R.id.menu_underline, R.string.Underline),
        LINK("link", R.id.menu_link, R.string.CreateLink),
        FORMATTED_DATE("formatted_date", R.id.menu_date, R.string.FormattedDate),
        CLEAR_FORMATTING("clear_formatting", R.id.menu_regular, R.string.WgInputClearFormatting),
        UNDO("undo", android.R.id.undo, R.string.WgInputUndo),
        CLEAR_DELETED_ACCOUNTS("clear_deleted_accounts", R.id.menu_clear_deleted_accounts, R.string.WgClearDeletedAccounts);

        public final String id;
        public final int menuItemId;
        public final int labelRes;

        Action(String id, int menuItemId, int labelRes) {
            this.id = id;
            this.menuItemId = menuItemId;
            this.labelRes = labelRes;
        }

        public static Action forMenuItemId(int id) {
            for (Action action : CATALOG) {
                if (action.menuItemId == id) {
                    return action;
                }
            }
            return null;
        }

        private static Action forStorageId(String id) {
            for (Action action : CATALOG) {
                if (action.id.equals(id)) {
                    return action;
                }
            }
            return null;
        }
    }

    public static final class Layout {
        public final List<Action> order;
        public final Set<Action> favorites;
        public final boolean custom;

        private Layout(Collection<Action> order, Set<Action> favorites, boolean custom) {
            this.order = Collections.unmodifiableList(new ArrayList<>(order));
            this.favorites = Collections.unmodifiableSet(EnumSet.copyOf(favorites));
            this.custom = custom;
        }
    }

    public static final class Projection<T> {
        public final List<T> favorites;
        public final List<T> more;

        private Projection(List<T> favorites, List<T> more) {
            this.favorites = Collections.unmodifiableList(favorites);
            this.more = Collections.unmodifiableList(more);
        }
    }

    private static final List<Action> CATALOG = Collections.unmodifiableList(Arrays.asList(Action.values()));
    // Until a native menu is measured, use the common clipboard actions as the settings preview.
    private static volatile Layout nativeLayout = new Layout(CATALOG,
            EnumSet.of(Action.CUT, Action.COPY, Action.PASTE, Action.SELECT_ALL), false);

    private InputMenuPreferences() {}

    public static List<Action> catalog() {
        return CATALOG;
    }

    public static Layout load() {
        Layout custom = readCustomLayout(readStoredLayout(preferences()));
        return custom != null ? custom : nativeLayout;
    }

    public static synchronized boolean save(List<Action> order, Collection<Action> favorites) {
        SharedPreferences prefs = preferences();
        String previous = readStoredLayout(prefs);
        LinkedHashMap<String, Boolean> values = new LinkedHashMap<>();
        LinkedHashSet<Action> actions = new LinkedHashSet<>(order);
        actions.remove(null);
        actions.addAll(CATALOG);
        for (Action action : actions) {
            values.put(action.id, favorites.contains(action));
        }
        // Retain entries from a newer build if this build does not know their IDs yet.
        for (Map.Entry<String, Boolean> saved : decode(previous).entrySet()) {
            if (Action.forStorageId(saved.getKey()) == null) {
                values.put(saved.getKey(), saved.getValue());
            }
        }
        StringBuilder serialized = new StringBuilder();
        for (Map.Entry<String, Boolean> value : values.entrySet()) {
            if (serialized.length() > 0) {
                serialized.append(',');
            }
            serialized.append(value.getKey()).append(':').append(value.getValue() ? '1' : '0');
        }
        String configuration = serialized.toString();
        return configuration.equals(previous) || saveLayout(prefs, previous, configuration);
    }

    public static synchronized boolean reset() {
        SharedPreferences prefs = preferences();
        return !prefs.contains(LAYOUT) || saveLayout(prefs, readStoredLayout(prefs), null);
    }

    /**
     * The editor supplies already-filtered native actions. Width-dependent overflow of favorites
     * is left to its toolbar, which places them ahead of the More list.
     */
    public static <T> Projection<T> project(List<T> available, ToIntFunction<T> itemId) {
        Layout layout = load();
        if (!layout.custom) {
            return null;
        }
        EnumMap<Action, List<T>> byAction = new EnumMap<>(Action.class);
        List<T> unmatched = new ArrayList<>();
        for (T item : available) {
            Action action = Action.forMenuItemId(itemId.applyAsInt(item));
            if (action != null) {
                byAction.computeIfAbsent(action, ignored -> new ArrayList<>()).add(item);
            } else {
                unmatched.add(item);
            }
        }
        List<T> favorites = new ArrayList<>();
        List<T> more = new ArrayList<>();
        for (Action action : layout.order) {
            List<T> items = byAction.get(action);
            if (items != null) {
                (layout.favorites.contains(action) ? favorites : more).addAll(items);
            }
        }
        more.addAll(unmatched);
        return new Projection<>(favorites, more);
    }

    /** Update the settings preview from the native toolbar without persisting defaults. */
    public static synchronized <T> void observeNativeLayout(List<T> available, List<T> overflow,
            ToIntFunction<T> itemId) {
        LinkedHashSet<Action> observed = new LinkedHashSet<>();
        for (T item : available) {
            Action action = Action.forMenuItemId(itemId.applyAsInt(item));
            if (action != null && action != Action.CLEAR_DELETED_ACCOUNTS) {
                observed.add(action);
            }
        }
        if (observed.isEmpty()) {
            return;
        }

        EnumSet<Action> folded = EnumSet.noneOf(Action.class);
        for (T item : overflow) {
            Action action = Action.forMenuItemId(itemId.applyAsInt(item));
            if (action != null) {
                folded.add(action);
            }
        }
        Layout previous = nativeLayout;
        List<Action> order = new ArrayList<>(previous.order);
        EnumSet<Action> favorites = EnumSet.noneOf(Action.class);
        favorites.addAll(previous.favorites);
        favorites.addAll(observed);
        favorites.removeAll(folded);
        Iterator<Action> ordered = observed.iterator();
        for (int i = 0; i < order.size(); i++) {
            if (observed.contains(order.get(i))) {
                order.set(i, ordered.next());
            }
        }
        nativeLayout = new Layout(order, favorites, false);
    }

    private static Layout readCustomLayout(String stored) {
        LinkedHashSet<Action> order = new LinkedHashSet<>();
        EnumSet<Action> favorites = EnumSet.noneOf(Action.class);
        for (Map.Entry<String, Boolean> entry : decode(stored).entrySet()) {
            Action action = Action.forStorageId(entry.getKey());
            if (action != null) {
                order.add(action);
                if (entry.getValue()) {
                    favorites.add(action);
                }
            }
        }
        if (order.isEmpty()) {
            return null;
        }
        // Actions introduced after saving a layout appear in More.
        order.addAll(CATALOG);
        return new Layout(order, favorites, true);
    }

    private static LinkedHashMap<String, Boolean> decode(String stored) {
        LinkedHashMap<String, Boolean> values = new LinkedHashMap<>();
        if (stored != null) {
            for (String entry : stored.split(",")) {
                int delimiter = entry.indexOf(':');
                if (delimiter <= 0 || delimiter != entry.length() - 2) {
                    continue;
                }
                char group = entry.charAt(delimiter + 1);
                String actionId = entry.substring(0, delimiter);
                if (!RETIRED_REDO.equals(actionId) && (group == '0' || group == '1')) {
                    values.putIfAbsent(actionId, group == '1');
                }
            }
        }
        return values;
    }

    private static SharedPreferences preferences() {
        return WegramLocal.settings("input_edit_menu", 0);
    }

    private static String readStoredLayout(SharedPreferences prefs) {
        Object value = prefs.getAll().get(LAYOUT);
        return value instanceof String ? (String) value : null;
    }

    private static boolean saveLayout(SharedPreferences prefs, String previous, String updated) {
        SharedPreferences.Editor editor = prefs.edit();
        if (updated != null) {
            editor.putString(LAYOUT, updated);
        } else {
            editor.remove(LAYOUT);
        }
        if (editor.commit()) {
            return true;
        }
        // Restore the previous in-memory choice if Android failed to store the edit.
        SharedPreferences.Editor rollback = prefs.edit();
        if (previous != null) {
            rollback.putString(LAYOUT, previous);
        } else {
            rollback.remove(LAYOUT);
        }
        rollback.apply();
        FileLog.e("Could not save the input editing menu layout");
        return false;
    }
}

