"""Run the actual shared forward-group picker with deterministic host queue doubles."""

from argparse import ArgumentParser
from pathlib import Path
from subprocess import run
from tempfile import TemporaryDirectory


ROOT = Path(__file__).resolve().parents[2]
SOURCE = ROOT / "TMessagesProj/src/main/java/org/telegram/ui/ForwardGroupTargets.java"

STUBS = {
    "org/telegram/tgnet/TLRPC.java": """package org.telegram.tgnet;
public final class TLRPC {
    public static class Chat { public long id; public Chat migrated_to; public long channel_id; }
    public static class User { public long id; }
}""",
    "org/telegram/messenger/DialogObject.java": """package org.telegram.messenger;
public final class DialogObject {
    public static boolean isChatDialog(long id) { return id < 0; }
    public static boolean isUserDialog(long id) { return id > 0; }
}""",
    "org/telegram/messenger/UserObject.java": """package org.telegram.messenger;
public final class UserObject { public static boolean isBotForum(Object user) { return false; } }
""",
    "org/telegram/messenger/R.java": """package org.telegram.messenger;
public final class R { public static final class string { public static final int WgCheck = 1, WgForwardCheckTimeout = 3; } }
""",
    "org/telegram/messenger/AndroidUtilities.java": """package org.telegram.messenger;
import java.util.*;
public final class AndroidUtilities {
    public static final List<Runnable> timers = new ArrayList<>();
    public static void runOnUIThread(Runnable action) { action.run(); }
    public static void runOnUIThread(Runnable action, long delay) { timers.add(action); }
    public static void cancelRunOnUIThread(Runnable action) { timers.remove(action); }
    public static void expire() { for (Runnable timer : new ArrayList<>(timers)) if (timers.remove(timer)) timer.run(); }
}""",
    "org/telegram/messenger/MessagesStorage.java": """package org.telegram.messenger;
import java.util.*;
import org.telegram.tgnet.TLRPC;
public final class MessagesStorage {
    public static final MessagesStorage store = new MessagesStorage();
    public final Map<Long, TLRPC.Chat> chats = new HashMap<>();
    public final ArrayList<Runnable> tasks = new ArrayList<>();
    public static MessagesStorage getInstance(int account) { return store; }
    public MessagesStorage getStorageQueue() { return this; }
    public void postRunnable(Runnable action) { tasks.add(action); }
    public void drain() { while (!tasks.isEmpty()) tasks.remove(0).run(); }
    public int chatReads, userReads;
    public ArrayList<TLRPC.Chat> getChats(ArrayList<Long> ids) {
        chatReads++;
        ArrayList<TLRPC.Chat> result = new ArrayList<>();
        for (long id : ids) if (chats.containsKey(id)) result.add(chats.get(id));
        return result;
    }
    public ArrayList<TLRPC.User> getUsers(ArrayList<Long> ids) {
        if (ids.size() > 50) throw new AssertionError("bulk cache path can return partial users");
        userReads++;
        ArrayList<TLRPC.User> result = new ArrayList<>();
        for (long id : ids) { TLRPC.User user = new TLRPC.User(); user.id = id; result.add(user); }
        return result;
    }
    public TLRPC.Chat getChat(long id) { return chats.get(id); }
    public TLRPC.User getUser(long id) { return null; }
    public static final class TopicKey {
        public long dialogId, topicId;
        private TopicKey(long dialogId, long topicId) { this.dialogId = dialogId; this.topicId = topicId; }
        public static TopicKey of(long dialog, long topic) { return new TopicKey(dialog, topic); }
        @Override public boolean equals(Object obj) { return obj instanceof TopicKey k && k.dialogId == dialogId && k.topicId == topicId; }
        @Override public int hashCode() { return Objects.hash(dialogId, topicId); }
        @Override public String toString() { return dialogId + "/" + topicId; }
    }
}""",
    "org/telegram/messenger/MessagesController.java": """package org.telegram.messenger;
import java.util.*;
import org.telegram.messenger.MessagesStorage.TopicKey;
import org.telegram.tgnet.TLRPC;
public final class MessagesController {
    public static final MessagesController controller = new MessagesController();
    public final Map<Long, TLRPC.User> users = new HashMap<>();
    public final Map<Long, TLRPC.Chat> chats = new HashMap<>();
    public final Map<TopicKey, Runnable> requests = new HashMap<>();
    public final Set<TopicKey> topics = new HashSet<>();
    public static MessagesController getInstance(int account) { return controller; }
    public TLRPC.Chat getChat(long id) { return chats.get(id); }
    public TLRPC.User getUser(long id) { return users.get(id); }
    public void putChat(TLRPC.Chat item, boolean fromCache) { chats.put(item.id, item); }
    public void putUser(TLRPC.User item, boolean fromCache) { users.put(item.id, item); }
    public MessagesController getTopicsController() { return this; }
    public void loadTopic(long chatId, long topicId, Runnable loaded) { requests.put(TopicKey.of(-chatId, topicId), loaded); }
    public void reply(TopicKey key) { topics.add(key); requests.remove(key).run(); }
}""",
    "org/telegram/ui/ForwardGroupStore.java": """package org.telegram.ui;
import org.telegram.messenger.MessagesStorage.TopicKey;
public final class ForwardGroupStore { public static String title(int account, TopicKey key) { return key.toString(); } }
""",
}

BASELINE = """package org.telegram.ui;
import java.util.*;
import org.telegram.messenger.*;
import org.telegram.messenger.MessagesStorage.TopicKey;
import org.telegram.tgnet.TLRPC;
public final class SelectionTest {
    public static void main(String[] args) {
        TopicKey first = TopicKey.of(-42, 1), second = TopicKey.of(-42, 2);
        TLRPC.Chat chat = new TLRPC.Chat(); chat.id = 42;
        MessagesController.controller.putChat(chat, true);
        Set<TopicKey> selected = new HashSet<>();
        var loader = new ForwardGroupTargets(new ForwardGroupTargets.Picker() {
            public int account() { return 0; }
            public boolean active() { return true; }
            public int error(TopicKey target) { return MessagesController.controller.topics.contains(target) ? 0 : R.string.WgCheck; }
            public void select(TopicKey key) { selected.add(key); }
            public void refresh() {}
            public void report(List<String> errors) {}
            public String label(int value) { return String.valueOf(value); }
        });
        loader.apply(List.of(second));
        loader.apply(List.of(second));
        if (MessagesStorage.store.tasks.size() != 2) throw new AssertionError("overlap did not reproduce duplicate loads");
        MessagesStorage.store.drain();
        loader.manualChange(first.dialogId);
        selected.add(first);
        MessagesController.controller.reply(second);
        AndroidUtilities.expire();
        if (!selected.equals(Set.of(first))) throw new AssertionError("forum peer-wide stamp did not miss pending topic");
        System.out.println("REPRODUCED duplicate loads for overlapping groups and independent topic dropped after a manual sibling selection.");
    }
}"""

TEST = """package org.telegram.ui;
import java.util.*;
import org.telegram.messenger.*;
import org.telegram.messenger.MessagesStorage.TopicKey;
import org.telegram.tgnet.TLRPC;
public final class SelectionTest {
    private static final MessagesController controller = MessagesController.controller;
    private static final MessagesStorage storage = MessagesStorage.store;
    private static int checks;

    private static void check(boolean value, String name) {
        checks++;
        if (!value) throw new AssertionError(name);
    }

    private static TLRPC.Chat chat(long id) { TLRPC.Chat chat = new TLRPC.Chat(); chat.id = id; return chat; }

    private static final class Picker implements ForwardGroupTargets.Picker {
        final ForwardGroupTargets groups = new ForwardGroupTargets(this);
        final Set<TopicKey> selection = new LinkedHashSet<>();
        final List<String> errors = new ArrayList<>();
        final boolean multipleTopics;
        boolean active = true;
        int adds, refreshes;

        Picker(boolean multipleTopics) {
            this.multipleTopics = multipleTopics;
            controller.chats.clear(); controller.chats.put(42L, chat(42));
            controller.users.clear();
            controller.topics.clear(); controller.requests.clear();
            storage.chats.clear(); storage.tasks.clear(); AndroidUtilities.timers.clear();
        }

        public int account() { return 0; }
        public boolean active() { return active; }
        public boolean selected(TopicKey target) { return selection.contains(target); }
        public boolean supportsMultipleTopics() { return multipleTopics; }
        public int error(TopicKey target) {
            if (!multipleTopics && selection.stream().anyMatch(key -> key.dialogId == target.dialogId && !key.equals(target))) return 2;
            if (target.dialogId > 0) return controller.getUser(target.dialogId) == null ? R.string.WgCheck : 0;
            if (controller.getChat(-target.dialogId) == null || target.topicId != 0 && !controller.topics.contains(target)) return R.string.WgCheck;
            return 0;
        }
        public void select(TopicKey target) { adds++; selection.add(target); }
        public void refresh() { refreshes++; }
        public void report(List<String> errors) { this.errors.addAll(errors); }
        public String label(int value) { return Integer.toString(value); }
    }

    public static void main(String[] args) {
        TopicKey first = TopicKey.of(-42, 1), second = TopicKey.of(-42, 2), third = TopicKey.of(-42, 3);
        TopicKey overlap = TopicKey.of(-60, 0);
        Picker full = new Picker(true);
        controller.chats.put(60L, chat(60));
        full.groups.apply(List.of(second, overlap, overlap));
        full.groups.apply(List.of(overlap, second, third));
        check(full.selection.equals(Set.of(overlap)) && full.adds == 1, "overlapping cached target merged once");
        check(full.groups.isApplying() && storage.tasks.size() == 2, "exact overlapping target has just one lookup");
        storage.drain();
        full.groups.manualChange(first);
        full.selection.add(first);
        controller.reply(third);
        controller.reply(second);
        check(full.selection.equals(Set.of(first, second, third, overlap)) && full.adds == 3,
                "independent forum topics still merge after a manual sibling choice");
        check(!full.groups.isApplying() && AndroidUtilities.timers.isEmpty(), "completed requests leave no timers");

        Picker manual = new Picker(true);
        manual.groups.apply(List.of(first, second));
        storage.drain();
        manual.groups.manualChange(first);
        manual.selection.add(first);
        manual.groups.manualChange(first);
        manual.selection.remove(first);
        controller.reply(first);
        controller.reply(second);
        check(manual.selection.equals(Set.of(second)) && manual.errors.isEmpty(), "late callback cannot reselect a manually removed topic");
        manual.groups.apply(List.of(first));
        check(manual.selection.equals(Set.of(first, second)), "a later explicit group tap can select the topic again");

        Picker share = new Picker(false);
        share.groups.apply(List.of(first));
        storage.drain();
        share.groups.apply(List.of(second));
        storage.drain();
        controller.reply(first);
        check(share.selection.isEmpty() && share.groups.isApplying(), "older pending share topic cannot preempt newer topic for the same peer");
        controller.reply(second);
        share.groups.apply(List.of(first));
        check(share.selection.equals(Set.of(second)) && share.errors.equals(List.of("-42/1 · 2")),
                "share still preserves the native single-topic selection and conflict feedback");

        Picker timeout = new Picker(true);
        timeout.groups.apply(List.of(first));
        storage.drain();
        AndroidUtilities.expire();
        check(!timeout.groups.isApplying() && timeout.errors.equals(List.of("-42/1 · 3")), "timeout shows a distinct error rather than checking");
        controller.reply(first);
        check(timeout.selection.isEmpty() && timeout.errors.size() == 1, "late response cannot alter a timed-out selection or report again");

        Picker dismissed = new Picker(true);
        dismissed.groups.apply(List.of(first, second));
        storage.drain();
        dismissed.active = false;
        controller.reply(first);
        AndroidUtilities.expire();
        check(dismissed.selection.isEmpty() && dismissed.errors.isEmpty() && !dismissed.groups.isApplying(),
                "closed or old-account picker does not accept any callbacks");

        Picker alias = new Picker(true);
        TopicKey old = TopicKey.of(-100, 0), current = TopicKey.of(-101, 0);
        TLRPC.Chat legacy = chat(100); legacy.migrated_to = chat(101); legacy.migrated_to.channel_id = 101;
        storage.chats.put(100L, legacy); storage.chats.put(101L, chat(101));
        alias.groups.apply(List.of(old, current));
        storage.drain();
        check(alias.selection.equals(Set.of(current)) && alias.adds == 1, "late migrated alias merges with its canonical target");

        Picker markedAlias = new Picker(true);
        storage.chats.put(100L, legacy); storage.chats.put(101L, chat(101));
        markedAlias.groups.apply(List.of(old));
        markedAlias.groups.manualChange(current.dialogId);
        storage.drain();
        check(markedAlias.selection.isEmpty() && !markedAlias.groups.isApplying(), "manual change to canonical peer wins over late migration");

        Picker lateAlias = new Picker(true);
        storage.chats.put(100L, legacy); storage.chats.put(101L, chat(101));
        lateAlias.groups.apply(List.of(old));
        storage.drain();
        check(lateAlias.selection.equals(Set.of(current)) && AndroidUtilities.timers.isEmpty(),
                "missing migrated destination is loaded within the original timeout");
        Picker cold = new Picker(true);
        List<TopicKey> saved = new ArrayList<>();
        for (long i = 1000; i < 1250; i++) {
            saved.add(TopicKey.of(-i, 0));
            storage.chats.put(i, chat(i));
        }
        storage.chatReads = storage.userReads = 0;
        cold.groups.apply(saved);
        check(storage.tasks.size() == 1, "cold group posts one storage task");
        cold.groups.manualChange(-1001);
        storage.drain();
        check(storage.chatReads == 1 && storage.userReads == 0 && cold.refreshes == 1,
                "250 cold chats share one query and refresh");
        check(cold.selection.size() == 249 && !cold.selection.contains(saved.get(1))
                && !cold.groups.isApplying() && AndroidUtilities.timers.isEmpty(), "manual change wins over whole batch");
        Picker users = new Picker(true);
        saved.clear();
        for (long id = 1; id <= 250; id++) saved.add(TopicKey.of(id, 0));
        users.groups.apply(saved);
        storage.drain();
        check(users.selection.size() == 250 && storage.userReads == 5 && users.refreshes == 1,
                "cold user batches bypass partial cache and update the picker once");
        System.out.println("PASS " + checks + " shared picker overlap, manual topic, timeout, late callback and native share constraints (host doubles).");
    }
}"""

VALIDATION = """package org.telegram.ui;
import java.util.*;
import org.telegram.messenger.MessagesStorage;
import org.telegram.messenger.MessagesStorage.TopicKey;

final class TargetValidationTest {
    private static final class ForwardingOptions {
        private record Snapshot(List<TopicKey> targets, String comment, boolean hideSource) {
            boolean isSessionValid() { return true; }
            List<TopicKey> copyTargets() { return new ArrayList<>(targets); }
            Snapshot withTargets(List<TopicKey> targets) { return new Snapshot(targets, comment, hideSource); }
        }
    }

    private static final class TextUtils {
        static boolean isEmpty(String text) { return text == null || text.isEmpty(); }
    }

    private final class Picker {
        final List<TopicKey> invalid = new ArrayList<>();
        final ArrayList<Long> selectedDialogs = new ArrayList<>();
        final LinkedHashSet<TopicKey> forwardTopics = new LinkedHashSet<>();
        final Map<Long, Boolean> checkboxes = new HashMap<>();
        int refreshCalls, checked;
        int groupTargetError(TopicKey target, boolean hasComment, boolean hideSource) {
            if (!hasComment || !hideSource) throw new AssertionError("Must check the frozen comment and source flag");
            checked++;
            return invalid.contains(target) ? 5 : 0;
        }
        void findAndUpdateCheckBox(long dialogId, boolean selected) { checkboxes.put(dialogId, selected); }
        void refreshGroupSelection() { refreshCalls++; }
        // REMOVE_TARGETS
    }

    final Picker picker = new Picker();
    final Set<TopicKey> groupAdded = new HashSet<>();
    List<String> displayed = List.of();
    boolean loading;
    boolean active() { return true; }
    boolean readyToSend() { return !loading; }
    void report(List<String> errors) { displayed = errors; }
    String title(TopicKey target) { return target.toString(); }
    String reason(int error) { return "blocked"; }

    // CHECK_TARGETS

    public static void main(String[] args) {
        TopicKey first = TopicKey.of(-42, 1), stale = TopicKey.of(-42, 2);
        TopicKey ordinary = TopicKey.of(54, 0), manual = TopicKey.of(53, 0);
        var input = new ForwardingOptions.Snapshot(List.of(first, stale, ordinary, manual), "note", true);
        var check = new TargetValidationTest();
        check.groupAdded.addAll(List.of(first, stale, ordinary));
        check.picker.invalid.addAll(List.of(stale, ordinary));
        check.picker.selectedDialogs.addAll(List.of(-42L, 54L, 53L));
        check.picker.forwardTopics.addAll(List.of(first, stale));
        check.loading = true;
        if (!check.checkTargets(input).targets.isEmpty() || check.picker.refreshCalls != 0) {
            throw new AssertionError("Wait for target resolution before sending or removing choices");
        }
        check.loading = false;
        var blocked = check.checkTargets(input);
        if (!blocked.targets.isEmpty() || !blocked.comment.equals("note") || !blocked.hideSource
                || !check.picker.selectedDialogs.equals(List.of(-42L, 53L))
                || !check.picker.forwardTopics.equals(Set.of(first))
                || !check.picker.checkboxes.equals(Map.of(-42L, true, 54L, false))
                || check.picker.refreshCalls != 1 || !check.groupAdded.equals(Set.of(first))
                || check.picker.checked != 3 || !check.displayed.equals(List.of("-42/2 · blocked", "54/0 · blocked"))) {
            throw new AssertionError("A partial restriction must deselect the unavailable chat and topic without unchecking a surviving topic");
        }
        var retry = new ForwardingOptions.Snapshot(List.of(first, manual), "note", true);
        if (check.checkTargets(retry) != retry || check.picker.refreshCalls != 1) {
            throw new AssertionError("A second, explicit submission keeps surviving group and manual choices");
        }
        System.out.println("PASS actual grouped-target check aborts the first batch, reports the reason, and preserves surviving choices.");
    }
}
"""


def main():
    parser = ArgumentParser(description=__doc__)
    parser.add_argument("--jdk", type=Path, required=True)
    parser.add_argument("--source", type=Path, default=SOURCE)
    parser.add_argument("--baseline", action="store_true")
    args = parser.parse_args()
    suffix = ".exe" if (args.jdk / "bin/javac.exe").exists() else ""
    with TemporaryDirectory(prefix="wegram-forward-selection-") as directory:
        temp = Path(directory)
        classes = temp / "classes"
        files = STUBS | {
            "org/telegram/ui/ForwardGroupTargets.java": args.source.read_text(encoding="utf-8"),
            "org/telegram/ui/SelectionTest.java": BASELINE if args.baseline else TEST,
        }
        if not args.baseline:
            forward_group = SOURCE.with_name("ForwardGroups.java").read_text(encoding="utf-8")
            start = forward_group.index("    ForwardingOptions.Snapshot checkTargets(")
            end = forward_group.index("    boolean readyToSend()", start)
            dialogs = SOURCE.with_name("DialogsActivity.java").read_text(encoding="utf-8")
            remove_start = dialogs.index("    void removeGroupTargets(")
            remove_end = dialogs.index("    public void showForwardingIssue(", remove_start)
            files["org/telegram/ui/TargetValidationTest.java"] = (
                VALIDATION.replace("// CHECK_TARGETS", forward_group[start:end])
                .replace("// REMOVE_TARGETS", dialogs[remove_start:remove_end])
            )
        for relative, contents in files.items():
            path = temp / relative
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(contents, encoding="utf-8")
        run([args.jdk / "bin" / ("javac" + suffix), "-encoding", "UTF-8", "-d", classes,
             *(temp.rglob("*.java"))], check=True)
        run([args.jdk / "bin" / ("java" + suffix), "-cp", classes, "org.telegram.ui.SelectionTest"], check=True)
        if not args.baseline:
            run([args.jdk / "bin" / ("java" + suffix), "-cp", classes, "org.telegram.ui.TargetValidationTest"], check=True)


if __name__ == "__main__":
    main()
