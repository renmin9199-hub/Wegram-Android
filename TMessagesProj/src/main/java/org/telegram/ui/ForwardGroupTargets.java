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
import java.util.HashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Objects;

/** Resolves saved recipients into the host picker's existing selection. */
public final class ForwardGroupTargets {
    public interface Picker {
        int account();
        boolean active();
        int error(TopicKey target);
        void select(TopicKey target);
        void refresh();
        void report(List<String> errors);
        String label(int resourceId);
    }

    private final Picker picker;
    private final Map<Long, Integer> manualChanges = new HashMap<>();
    private int pending;

    public ForwardGroupTargets(Picker picker) {
        this.picker = picker;
    }

    public void manualChange(long dialogId) {
        Integer previous = manualChanges.get(dialogId);
        manualChanges.put(dialogId, previous == null ? 1 : previous + 1);
    }

    public boolean isApplying() {
        return pending != 0;
    }

    public void apply(Collection<TopicKey> savedTargets) {
        if (!picker.active() || savedTargets.isEmpty()) {
            return;
        }
        MessagesController controller = MessagesController.getInstance(picker.account());
        LinkedHashSet<TopicKey> waiting = new LinkedHashSet<>();
        List<String> errors = new ArrayList<>();
        for (TopicKey saved : new LinkedHashSet<>(savedTargets)) {
            TopicKey target = migrated(controller, saved);
            int error = picker.error(target);
            if (error == R.string.WgCheck) {
                waiting.add(target);
            } else {
                applyTarget(target, error, errors);
            }
        }
        picker.refresh();
        if (waiting.isEmpty()) {
            picker.report(errors);
            return;
        }

        Map<Long, Integer> before = new HashMap<>(manualChanges);
        MessagesStorage storage = MessagesStorage.getInstance(picker.account());
        boolean[] finished = {false};
        int[] remaining = {waiting.size()};
        pending++;
        Runnable complete = () -> {
            if (finished[0]) {
                return;
            }
            finished[0] = true;
            pending--;
            if (!picker.active()) {
                return;
            }
            for (TopicKey saved : waiting) {
                TopicKey target = migrated(controller, saved);
                if (!Objects.equals(before.get(saved.dialogId), manualChanges.get(saved.dialogId))
                        || !Objects.equals(before.get(target.dialogId), manualChanges.get(target.dialogId))) {
                    continue;
                }
                applyTarget(target, picker.error(target), errors);
            }
            picker.refresh();
            picker.report(errors);
        };
        Runnable loaded = () -> {
            if (--remaining[0] == 0) {
                complete.run();
            }
        };
        AndroidUtilities.runOnUIThread(complete, 4500);
        for (TopicKey target : waiting) {
            storage.getStorageQueue().postRunnable(() -> {
                TLRPC.Chat chat = DialogObject.isChatDialog(target.dialogId) ? storage.getChat(-target.dialogId) : null;
                TLRPC.User user = DialogObject.isUserDialog(target.dialogId) ? storage.getUser(target.dialogId) : null;
                AndroidUtilities.runOnUIThread(() -> {
                    if (finished[0] || !picker.active()) {
                        return;
                    }
                    if (chat != null) {
                        controller.putChat(chat, true);
                    }
                    if (user != null) {
                        controller.putUser(user, true);
                    }
                    boolean knownTopicPeer = DialogObject.isChatDialog(target.dialogId)
                            ? controller.getChat(-target.dialogId) != null
                            : UserObject.isBotForum(controller.getUser(target.dialogId));
                    if (target.topicId != 0 && knownTopicPeer && picker.error(target) == R.string.WgCheck) {
                        controller.getTopicsController().loadTopic(-target.dialogId, target.topicId, loaded);
                    } else {
                        loaded.run();
                    }
                });
            });
        }
    }

    private void applyTarget(TopicKey target, int error, List<String> errors) {
        if (error == 0) {
            picker.select(target);
        } else {
            errors.add(ForwardGroupStore.title(picker.account(), target) + " · " + picker.label(error));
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
