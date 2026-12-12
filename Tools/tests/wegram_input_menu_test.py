"""Run production input editing menu preferences and grouping on a host JVM."""

import argparse
from pathlib import Path
import re
import runpy
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[2]
JAVA = ROOT / "TMessagesProj/src/main/java/org/telegram"

HARNESS = r"""
package org.telegram.messenger;

import android.content.SharedPreferences;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Collections;
import java.util.EnumSet;
import java.util.List;
import java.util.Set;

import static org.telegram.messenger.InputMenuPreferences.Action.*;

public class InputMenuHarness {
    private static int checks;

    private static void check(boolean valid, String message) {
        if (!valid) throw new AssertionError(message);
        checks++;
    }

    private record Native(int id, String localizedTitle) {
        Native(InputMenuPreferences.Action action, String title) { this(action.menuItemId, title); }
    }

    public static void main(String[] args) {
        Native copy = new Native(COPY, "Copy");
        Native paste = new Native(PASTE, "粘贴");
        Native plain = new Native(PASTE_PLAIN, "Paste as plain text");
        Native quote = new Native(QUOTE, "引用");
        Native clear = new Native(CLEAR_FORMATTING, "Clear");
        Native undo = new Native(UNDO, "撤销");
        Native cleanup = new Native(CLEAR_DELETED_ACCOUNTS, "Clear Deleted Accounts");
        Native external = new Native(987654, "Dictionary");
        Native secondExternal = new Native(789456, "OEM action");
        List<Native> available = Arrays.asList(paste, quote, external, copy, clear, plain, secondExternal);
        SharedPreferences store = WegramLocal.settings("input_edit_menu", 0);
        SharedPreferences messageMenu = WegramLocal.settings("message_menu", 0);

        check(InputMenuPreferences.catalog().size() == 17 && InputMenuPreferences.catalog().containsAll(List.of(FORMATTED_DATE, UNDO, CLEAR_DELETED_ACCOUNTS)), "catalog contains native operations, Undo, and deleted-account cleanup");
        check(UNDO.menuItemId == android.R.id.undo && InputMenuPreferences.Action.forMenuItemId(undo.id) == UNDO, "reuse Android's Undo action");
        check(InputMenuPreferences.Action.forMenuItemId(copy.id) == COPY, "native action mapping");
        check(InputMenuPreferences.Action.forMenuItemId(external.id) == null, "unknown action type stays uncataloged");
        check(!InputMenuPreferences.load().custom && InputMenuPreferences.project(available, Native::id) == null, "fresh profile leaves native rendering unchanged");
        check(store.getAll().isEmpty(), "native read never writes preferences");
        check(InputMenuPreferences.load().favorites.contains(COPY) && !InputMenuPreferences.load().favorites.contains(QUOTE), "default settings preview");
        InputMenuPreferences.observeNativeLayout(Arrays.asList(quote, paste, copy, cleanup), List.of(copy), Native::id);
        InputMenuPreferences.Layout observed = InputMenuPreferences.load();
        check(observed.favorites.contains(QUOTE) && !observed.favorites.contains(COPY), "reflect measured native main and overflow");
        check(!observed.favorites.contains(CLEAR_DELETED_ACCOUNTS), "cleanup remains a default overflow action");
        check(observed.order.indexOf(QUOTE) < observed.order.indexOf(PASTE) && observed.order.indexOf(PASTE) < observed.order.indexOf(COPY), "reflect the order of observed native actions");
        InputMenuPreferences.observeNativeLayout(List.of(paste), Collections.emptyList(), Native::id);
        check(InputMenuPreferences.load().favorites.contains(QUOTE) && !InputMenuPreferences.load().favorites.contains(COPY), "caret observation keeps unobserved selection actions");
        check(!InputMenuPreferences.load().custom && store.getAll().isEmpty(), "observing actual menu does not write or enable customization");

        List<InputMenuPreferences.Action> order = Arrays.asList(COPY, PASTE_PLAIN, QUOTE, CLEAR_FORMATTING, PASTE);
        check(InputMenuPreferences.save(order, EnumSet.of(QUOTE, PASTE)), "explicit configuration persisted");
        InputMenuPreferences.Layout custom = InputMenuPreferences.load();
        check(custom.custom && custom.order.subList(0, 5).equals(order), "absolute order kept across favorite grouping");
        check(store.getString("layout_v1", "").startsWith("copy:0,paste_plain:0,quote:1,clear_formatting:0,paste:1"), "durable ID and boolean values, no localized title");
        InputMenuPreferences.Projection<Native> projection = InputMenuPreferences.project(available, Native::id);
        check(projection.favorites.equals(Arrays.asList(quote, paste)), "favorites use configured relative order");
        check(projection.more.equals(Arrays.asList(copy, plain, clear, external, secondExternal)), "unchecked and native unknowns remain reachable in More");
        check(projection.favorites.get(0) == quote && projection.more.get(0) == copy, "projection preserves original native objects and their actions");
        check(available.get(0) == paste && available.get(1) == quote, "native list order is not modified");
        projection = InputMenuPreferences.project(Arrays.asList(copy, plain), Native::id);
        check(projection.favorites.isEmpty() && projection.more.equals(Arrays.asList(copy, plain)), "never synthesizes unavailable selected-edit or clipboard actions");
        check(InputMenuPreferences.save(custom.order, EnumSet.of(COPY, QUOTE)), "move to favorites leaves absolute order");
        check(InputMenuPreferences.load().order.equals(custom.order), "checkbox toggles don't reorder absolute preferences");
        check(InputMenuPreferences.project(available, Native::id).favorites.equals(Arrays.asList(copy, quote)), "rechecking uses original position");
        check(InputMenuPreferences.save(custom.order, Collections.emptySet()), "allow everything unchecked");
        projection = InputMenuPreferences.project(available, Native::id);
        check(projection.favorites.isEmpty() && projection.more.size() == available.size(), "every valid item stays accessible when none checked");
        check(InputMenuPreferences.save(custom.order, Set.copyOf(InputMenuPreferences.catalog())), "allow all relevant actions checked");
        projection = InputMenuPreferences.project(Arrays.asList(clear, copy, paste), Native::id);
        check(projection.more.isEmpty() && projection.favorites.equals(Arrays.asList(copy, clear, paste)), "when every available favorite fits, there is no explicit More group");

        store.edit().putString("layout_v1", "future_action:1,quote:0,redo:1,copy:1,quote:1,bad,formatted_date:9").apply();
        custom = InputMenuPreferences.load();
        check(custom.custom && custom.order.subList(0, 2).equals(Arrays.asList(QUOTE, COPY)), "partially supported stored layouts keep earlier action order");
        check(custom.favorites.equals(EnumSet.of(COPY)), "explicit false preserved and unseen new actions start in More");
        check(custom.order.indexOf(UNDO) < custom.order.indexOf(CLEAR_DELETED_ACCOUNTS) && !custom.favorites.contains(UNDO), "keep Undo ahead of the new overflow action without moving saved actions");
        projection = InputMenuPreferences.project(Arrays.asList(quote, copy, new Native(FORMATTED_DATE, "new"), external, undo, cleanup), Native::id);
        check(projection.favorites.equals(List.of(copy)) && projection.more.size() == 5 && projection.more.containsAll(List.of(undo, cleanup)), "previously unchecked, newly added, and unknown operations all remain accessible");
        check(InputMenuPreferences.save(custom.order, EnumSet.of(COPY, UNDO)), "Undo can become a favorite");
        check(InputMenuPreferences.project(List.of(undo, copy), Native::id).favorites.equals(List.of(copy, undo)), "same Undo object and saved order when promoted");
        check(InputMenuPreferences.save(custom.order, EnumSet.of(COPY, UNDO, CLEAR_DELETED_ACCOUNTS)), "cleanup can become a favorite explicitly");
        check(InputMenuPreferences.project(List.of(cleanup, undo, copy), Native::id).favorites.equals(List.of(copy, undo, cleanup)), "cleanup follows existing favorite order when promoted");
        check(InputMenuPreferences.project(List.of(copy, undo), Native::id).favorites.equals(List.of(copy, undo)), "a saved favorite cannot synthesize cleanup outside its owning composer");
        check(store.getString("layout_v1", "").contains("future_action:1") && !store.getString("layout_v1", "").contains("redo:"), "retired Redo is dropped while unknown preferences persist");
        String persisted = store.getString("layout_v1", "");
        store.failNextCommit();
        check(!InputMenuPreferences.save(custom.order, EnumSet.of(QUOTE)) && store.getString("layout_v1", "").equals(persisted), "failed disk commit rolls back the memory snapshot");
        store.failNextCommit();
        check(!InputMenuPreferences.reset() && InputMenuPreferences.load().custom, "failed restore retains prior settings");
        messageMenu.edit().putString("order", "6,2").apply();
        check(InputMenuPreferences.reset() && !store.contains("layout_v1") && !InputMenuPreferences.load().custom, "restore to untouched native defaults");
        check(InputMenuPreferences.project(available, Native::id) == null && messageMenu.getString("order", "").equals("6,2"), "reset affects only editor preferences");
        store.edit().putInt("layout_v1", 42).apply();
        check(InputMenuPreferences.project(available, Native::id) == null, "invalid stored type does not break native menu");
        store.edit().putString("layout_v1", "nothing").apply();
        check(InputMenuPreferences.project(available, Native::id) == null, "invalid content falls back to native menu");
        System.out.println("PASS " + checks + " input-menu preference and native projection assertions.");
    }
}
"""


DRAG_HARNESS = r"""
package org.telegram.messenger;

import java.util.ArrayList;
import java.util.EnumSet;
import java.util.LinkedHashSet;

import org.telegram.messenger.InputMenuPreferences.Action;

public class InputMenuDragHarness {
    static final int RESTORE_ROW = 10000;
    static final int LAYOUT_DIRECTION_RTL = 1, LAYOUT_DIRECTION_LTR = 0;

    static class Build {
        static class VERSION { static final int SDK_INT = 36; }
    }
    static class ViewCompat {
        static void setElevation(View view, float elevation) {}
    }
    static class LocaleController {
        static boolean isRTL;
    }
    static class View {
        private Object tag;

        void setTag(Object value) { tag = value; }
        Object getTag() { return tag; }
        void setTranslationX(float value) {}
        void setTranslationY(float value) {}
        void setLayoutDirection(int direction) {}
        void invalidate() {}
    }
    static class CheckBox {
        void setChecked(boolean checked, boolean animated) {}
    }
    static class Label {
        void setText(CharSequence text) {}
    }
    static class UItem {
        int id;
        Object object;
        CharSequence text;
        boolean checked;

        UItem(Action action) {
            id = action.menuItemId;
            object = action;
            text = action.name();
            checked = InputMenuPreferences.load().favorites.contains(action);
        }
    }
    static class ActionCell extends View {
        final CheckBox checkbox = new CheckBox();
        final Label label = new Label();
        boolean divider;
        /* BOUND_ACTION */
        /* CELL_BIND */
    }
    static class TouchHelper {
        /* CLEAR_VIEW */
    }
    static class Adapter {
        int updates;

        void update(boolean animated) { updates++; }
    }
    static class ListView {
        final Adapter adapter = new Adapter();
        boolean reordering;

        boolean isReordering() { return reordering; }
    }

    final ListView listView = new ListView();
    /* ROW_CLICK */

    static void expect(boolean condition, String failure) {
        if (!condition) throw new AssertionError(failure);
    }

    public static void main(String[] args) {
        ArrayList<Action> order = new ArrayList<>(InputMenuPreferences.catalog());
        EnumSet<Action> favorites = EnumSet.of(Action.COPY);
        expect(InputMenuPreferences.save(order, favorites), "Fixture must save the initial layout");

        InputMenuDragHarness screen = new InputMenuDragHarness();
        UItem moved = new UItem(Action.QUOTE);
        ActionCell holder = new ActionCell();
        holder.bind(moved, true);

        screen.listView.reordering = true;
        screen.onClick(moved, holder, 1, 0, 0);
        expect(screen.listView.adapter.updates == 0, "A touch during drag must not toggle");

        order.remove(Action.QUOTE);
        order.add(0, Action.QUOTE);
        expect(InputMenuPreferences.save(order, favorites), "Reordered rows must save");
        new TouchHelper().clearView(holder);
        screen.listView.reordering = false;
        screen.onClick(moved, holder, 1, 0, 0);
        expect(InputMenuPreferences.load().favorites.equals(EnumSet.of(Action.COPY, Action.QUOTE)),
                "Dragged, unchecked row must toggle immediately after cleanup, with no rebind");
        expect(InputMenuPreferences.load().order.equals(order), "Toggling must retain the dropped order");
        expect(screen.listView.adapter.updates == 1, "Successful toggle must update the adapter");

        screen.onClick(new UItem(Action.COPY), holder, 2, 0, 0);
        expect(screen.listView.adapter.updates == 1, "A stale position for a different row must not toggle");

        screen.onClick(moved, holder, 1, 0, 0);
        expect(InputMenuPreferences.load().favorites.equals(favorites), "Same row can toggle back");
        expect(InputMenuPreferences.load().order.equals(order), "Toggling back must retain the dropped order");
        System.out.println("PASS dragged-row clear, immediate toggle, stale row, and saved order assertions.");
    }
}
"""


def production_method(source, start, next_method):
    begin = source.index(start)
    return source[begin:source.index(next_method, begin)].strip()


def drag_harness():
    screen = (JAVA / "ui/WegramInputEditMenuActivity.java").read_text(encoding="utf-8")
    touch = (JAVA.parent.parent / "androidx/recyclerview/widget/ItemTouchUIUtilImpl.java").read_text(encoding="utf-8")
    bound_action = re.search(r"(?m)^        private Action boundAction;$", screen)
    return (
        DRAG_HARNESS
        .replace("/* BOUND_ACTION */", bound_action.group().strip() if bound_action else "")
        .replace("/* CELL_BIND */", production_method(screen, "private void bind(UItem item,", "        @Override"))
        .replace("/* CLEAR_VIEW */", production_method(touch, "public void clearView(View view)", "    @Override"))
        .replace("/* ROW_CLICK */", production_method(screen, "protected void onClick(UItem item,", "    @Override"))
    )


def make_resource_stub(namespace, kinds):
    lines = [f"package {namespace}; public class R {{"]
    next_id = 1000 if namespace == "android" else 5000
    for kind, names in kinds.items():
        lines.append(f"public static class {kind} {{")
        for name in sorted(set(names)):
            next_id += 1
            lines.append(f"public static final int {name} = {next_id};")
        lines.append("}")
    lines.append("}")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jdk", required=True, type=Path)
    args = parser.parse_args()
    model = (JAVA / "messenger/InputMenuPreferences.java").read_text(encoding="utf-8")
    native = (JAVA / "ui/ChatActivity.java").read_text(encoding="utf-8")
    composer = (JAVA / "ui/Components/ChatActivityEnterView.java").read_text(encoding="utf-8")
    for resource_id in re.findall(r"(?<!android\.)R\.id\.(\w+)", model):
        owner = composer if resource_id == "menu_clear_deleted_accounts" else native
        assert f"R.id.{resource_id}," in owner, f"Configured editor action has no menu entry: {resource_id}"
    assert 'WegramLocal.settings("input_edit_menu", 0)' in model

    stubs = {
        "android/content/SharedPreferences.java": runpy.run_path(str(Path(__file__).with_name("wegram_settings_test.py")))["PREFS"],
        "android/R.java": make_resource_stub("android", {"id": re.findall(r"android\.R\.id\.(\w+)", model)}),
        "org/telegram/messenger/R.java": make_resource_stub("org.telegram.messenger", {
            kind: re.findall(r"(?<!android\.)R\." + kind + r"\.(\w+)", model) for kind in ("id", "string")
        }),
        "org/telegram/messenger/WegramLocal.java": """package org.telegram.messenger;
            import android.content.SharedPreferences;
            import java.util.HashMap;
            class WegramLocal {
                static final HashMap<String, SharedPreferences> disk = new HashMap<>();
                static SharedPreferences settings(String section, long owner) {
                    if (owner != 0) throw new AssertionError("editor menu must be device-wide");
                    return disk.computeIfAbsent(section, s -> new SharedPreferences());
                }
            }""",
        "org/telegram/messenger/FileLog.java": "package org.telegram.messenger; class FileLog { static void e(String message) {} }",
        "org/telegram/messenger/InputMenuPreferences.java": model,
        "org/telegram/messenger/InputMenuHarness.java": HARNESS,
        "org/telegram/messenger/InputMenuDragHarness.java": drag_harness(),
    }
    with tempfile.TemporaryDirectory(prefix="wg-input-menu-") as tmp:
        output = Path(tmp)
        for relative, contents in stubs.items():
            target = output / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(contents, encoding="utf-8")
        subprocess.run([str(args.jdk / "bin/javac"), "-encoding", "UTF-8", "-d", str(output), *map(str, output.rglob("*.java"))], check=True)
        subprocess.run([str(args.jdk / "bin/java"), "-cp", str(output), "org.telegram.messenger.InputMenuHarness"], check=True)
        subprocess.run([str(args.jdk / "bin/java"), "-cp", str(output), "org.telegram.messenger.InputMenuDragHarness"], check=True)


if __name__ == "__main__":
    main()
