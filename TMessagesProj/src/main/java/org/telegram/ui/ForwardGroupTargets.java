/*
 * Wegram project contribution: selection bookkeeping for saved forwarding groups.
 * See COPYRIGHT.md in the repository root for provenance and rights-holder status.
 */

package org.telegram.ui;

import org.telegram.messenger.AndroidUtilities;
import org.telegram.messenger.DialogObject;
import org.telegram.messenger.MessagesController;
import org.telegram.messenger.MessagesStorage;
import org.telegram.messenger.MessagesStorage.TopicKey;
import org.telegram.messenger.R;
import org.telegram.messenger.UserObject;
import org.telegram.tgnet.TLRPC;

import java.util.ArrayList;
import java.util.Collection;
import java.util.Collections;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;

/** Resolves saved recipients into the host picker's existing selection. */
public final class ForwardGroupTargets {
    public interface Picker {
        int account();
        boolean active();
        boolean selected(TopicKey target);
        default boolean supportsMultipleTopics() { return true; }
        int error(TopicKey target);
        void select(TopicKey target);
        void refresh();
        void report(List<String> errors);
        String label(int resourceId);
    }

    private static final long LOAD_TIMEOUT = 12_000;
    // Above 50, MessagesStorage.getUsersInternal may return the same partial
    // in-memory user that triggered WgCheck instead of the complete stored row.
    private static final int USER_READ_BATCH = 50;

    private final Picker picker;
    private final Map<TopicKey, Lookup> pending = new LinkedHashMap<>();
    private final Map<TopicKey, Long> manualChanges = new HashMap<>();
    private final Map<TopicKey, String> errors = new LinkedHashMap<>();
    private long sequence;

    public ForwardGroupTargets(Picker picker) {
        this.picker = picker;
    }

    public void manualChange(long dialogId) {
        manualChange(TopicKey.of(dialogId, 0));
    }

    public void manualChange(TopicKey target) {
        if (pending.isEmpty()) {
            return;
        }
        manualChanges.put(TopicKey.of(target.dialogId, target.topicId), ++sequence);
        errors.keySet().removeIf(key -> key.equals(target) || target.topicId == 0 && key.dialogId == target.dialogId);
        for (Lookup lookup : new ArrayList<>(pending.values())) {
            if (isOverridden(lookup, lookup.resolved)) {
                forget(lookup);
            }
        }
        reportWhenReady();
    }

    public boolean isApplying() {
        return !pending.isEmpty();
    }

    public void apply(Collection<TopicKey> savedTargets) {
        if (!picker.active() || savedTargets.isEmpty()) {
            return;
        }
        final long batch = ++sequence;
        MessagesController controller = MessagesController.getInstance(picker.account());
        ArrayList<Lookup> missing = new ArrayList<>();
        boolean changed = false;
        for (TopicKey saved : new LinkedHashSet<>(savedTargets)) {
            TopicKey original = TopicKey.of(saved.dialogId, saved.topicId);
            TopicKey target = migrated(controller, original);
            Lookup existing = pending.get(target);
            if (!picker.supportsMultipleTopics()) {
                // A newer group can replace a still unresolved alternative for a peer. The
                // native share sheet keeps an already selected topic and exposes its conflict.
                for (Lookup older : new ArrayList<>(pending.values())) {
                    if (older != existing && older.batch < batch && older.resolved.dialogId == target.dialogId) {
                        forget(older);
                    }
                }
            }
            if (picker.selected(target)) {
                if (existing != null) forget(existing);
                errors.remove(target);
                continue;
            }
            int error = picker.error(target);
            if (error == R.string.WgCheck) {
                if (existing != null) {
                    existing.batch = batch;
                } else {
                    Lookup lookup = new Lookup(original, target, batch);
                    pending.put(target, lookup);
                    AndroidUtilities.runOnUIThread(lookup.timeout, LOAD_TIMEOUT);
                    missing.add(lookup);
                }
            } else {
                if (existing != null) forget(existing);
                changed |= applyTarget(target, error);
            }
        }
        if (!missing.isEmpty()) load(missing, controller);
        if (changed) picker.refresh();
        reportWhenReady();
    }

    private void load(List<Lookup> lookups, MessagesController controller) {
        // Share one storage task per selection. Permissions and manual overrides
        // are still checked per target on the UI thread, in the original order.
        LinkedHashSet<Long> chatIds = new LinkedHashSet<>(), userIds = new LinkedHashSet<>();
        for (Lookup lookup : lookups) {
            long id = lookup.resolved.dialogId;
            if (DialogObject.isChatDialog(id)) chatIds.add(-id);
            else if (DialogObject.isUserDialog(id)) userIds.add(id);
        }
        MessagesStorage storage = MessagesStorage.getInstance(picker.account());
        storage.getStorageQueue().postRunnable(() -> {
            Map<Long, TLRPC.Chat> chats = new HashMap<>();
            Map<Long, TLRPC.User> users = new HashMap<>();
            if (!chatIds.isEmpty()) {
                for (TLRPC.Chat chat : storage.getChats(new ArrayList<>(chatIds))) chats.put(-chat.id, chat);
            }
            if (!userIds.isEmpty()) {
                ArrayList<Long> ids = new ArrayList<>(userIds);
                for (int start = 0; start < ids.size(); start += USER_READ_BATCH) {
                    int end = Math.min(start + USER_READ_BATCH, ids.size());
                    for (TLRPC.User user : storage.getUsers(new ArrayList<>(ids.subList(start, end)))) {
                        users.put(user.id, user);
                    }
                }
            }
            AndroidUtilities.runOnUIThread(() -> {
                boolean changed = false;
                for (Lookup lookup : lookups) {
                    if (!current(lookup)) continue;
                    TopicKey target = lookup.resolved;
                    TLRPC.Chat chat = chats.remove(target.dialogId);
                    TLRPC.User user = users.remove(target.dialogId);
                    if (chat != null) controller.putChat(chat, true);
                    if (user != null) controller.putUser(user, true);
                    boolean knownTopicPeer = DialogObject.isChatDialog(target.dialogId)
                            ? controller.getChat(-target.dialogId) != null
                            : UserObject.isBotForum(controller.getUser(target.dialogId));
                    if (target.topicId != 0 && knownTopicPeer && picker.error(target) == R.string.WgCheck) {
                        controller.getTopicsController().loadTopic(-target.dialogId, target.topicId, () -> resolve(lookup, false));
                    } else {
                        changed |= resolveTarget(lookup, false);
                    }
                }
                if (changed && picker.active()) picker.refresh();
                reportWhenReady();
            });
        });
    }

    private void resolve(Lookup lookup, boolean timedOut) {
        if (!current(lookup)) return;
        if (resolveTarget(lookup, timedOut)) picker.refresh();
        reportWhenReady();
    }

    private boolean resolveTarget(Lookup lookup, boolean timedOut) {
        MessagesController controller = MessagesController.getInstance(picker.account());
        TopicKey target = migrated(controller, lookup.original);
        if (isOverridden(lookup, target) || picker.selected(target)) {
            forget(lookup);
            return false;
        }
        if (!target.equals(lookup.resolved)) {
            Lookup other = pending.get(target);
            if (other != null && other != lookup) {
                forget(lookup);
                return false;
            }
            if (!timedOut && picker.error(target) == R.string.WgCheck) {
                pending.remove(lookup.resolved);
                lookup.resolved = target;
                pending.put(target, lookup);
                load(Collections.singletonList(lookup), controller);
                return false;
            }
        }
        forget(lookup);
        int error = picker.error(target);
        return applyTarget(target, timedOut && error == R.string.WgCheck ? R.string.WgForwardCheckTimeout : error);
    }

    private boolean current(Lookup lookup) {
        if (pending.get(lookup.resolved) != lookup) return false;
        if (picker.active()) return true;
        forget(lookup);
        reportWhenReady();
        return false;
    }

    private boolean isOverridden(Lookup lookup, TopicKey target) {
        return modifiedAfter(lookup.original, lookup.batch) || modifiedAfter(target, lookup.batch);
    }

    private boolean modifiedAfter(TopicKey target, long batch) {
        return manualChanges.getOrDefault(target, 0L) > batch
                || target.topicId != 0 && manualChanges.getOrDefault(TopicKey.of(target.dialogId, 0), 0L) > batch;
    }

    private void forget(Lookup lookup) {
        pending.remove(lookup.resolved);
        AndroidUtilities.cancelRunOnUIThread(lookup.timeout);
    }

    private void reportWhenReady() {
        if (pending.isEmpty()) {
            manualChanges.clear();
            List<String> result = new ArrayList<>(errors.values());
            errors.clear();
            if (!result.isEmpty() && picker.active()) picker.report(result);
        }
    }

    private boolean applyTarget(TopicKey target, int error) {
        if (error == 0) {
            errors.remove(target);
            picker.select(target);
            return true;
        } else {
            errors.put(target, ForwardGroupStore.title(picker.account(), target) + " · " + picker.label(error));
            return false;
        }
    }

    private final class Lookup {
        final TopicKey original;
        final Runnable timeout = () -> resolve(this, true);
        TopicKey resolved;
        long batch;

        Lookup(TopicKey original, TopicKey resolved, long batch) {
            this.original = original;
            this.resolved = resolved;
            this.batch = batch;
        }
    }

    private static TopicKey migrated(MessagesController controller, TopicKey target) {
        if (!DialogObject.isChatDialog(target.dialogId) || target.topicId != 0) {
            return target;
        }
        TLRPC.Chat chat = controller.getChat(-target.dialogId);
        return chat != null && chat.migrated_to != null ? TopicKey.of(-chat.migrated_to.channel_id, 0) : target;
    }
}
