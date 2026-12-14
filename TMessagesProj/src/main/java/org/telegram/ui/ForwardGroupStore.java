/*
 * Wegram project contribution: device-local storage for saved forwarding targets.
 * See COPYRIGHT.md in the repository root for provenance and rights-holder status.
 */

package org.telegram.ui;

import android.content.SharedPreferences;
import android.text.TextUtils;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;
import org.telegram.messenger.AndroidUtilities;
import org.telegram.messenger.DialogObject;
import org.telegram.messenger.FileLog;
import org.telegram.messenger.MessagesController;
import org.telegram.messenger.MessagesStorage.TopicKey;
import org.telegram.messenger.UserConfig;
import org.telegram.messenger.UserObject;
import org.telegram.messenger.Utilities;
import org.telegram.messenger.WegramLocal;
import org.telegram.tgnet.TLRPC;

import java.util.ArrayList;
import java.util.Collection;
import java.util.Collections;
import java.util.Comparator;
import java.util.HashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.UUID;
import java.util.WeakHashMap;
import java.util.function.Supplier;

/** Device-local forward groups. The file and record format are shared with older Wegram builds. */
public final class ForwardGroupStore {
    // A failed SharedPreferences commit can still update its in-memory values. Readers in
    // other fragments must keep seeing the last confirmed snapshot while the queue repairs it.
    private static final Map<SharedPreferences, PendingWrite> pendingWrites = new WeakHashMap<>();
    private static final String ORDER_KEY = "group_order";
    static final int MAX_GROUPS = 100;
    static final int MAX_TARGETS_PER_GROUP = 250;
    public static final int MAX_NAME_LENGTH = 64;
    private static final Comparator<Group> BY_NAME = Comparator
            .comparing((Group group) -> group.name, String.CASE_INSENSITIVE_ORDER)
            .thenComparing(group -> group.id);

    private final int account;
    private final long owner;
    private final String session;
    private final SharedPreferences preferences;
    private int queuedWrites; // UI thread only.

    public enum WriteResult { SAVED, INVALID, DUPLICATE, CAPACITY_LIMIT, STORAGE_ERROR, STALE }

    public ForwardGroupStore(int account) {
        this.account = account;
        owner = WegramLocal.owner(account);
        session = owner == 0 ? null : UserConfig.getInstance(account).getNotificationSessionId();
        preferences = owner == 0 ? null : WegramLocal.settings("targets", owner);
    }

    public boolean isActive() {
        return owner != 0 && account == UserConfig.selectedAccount && owner == WegramLocal.owner(account)
                && session.equals(UserConfig.getInstance(account).getNotificationSessionId());
    }

    public int getAccount() {
        return account;
    }

    public boolean isWriting() {
        return queuedWrites != 0;
    }

    public List<Group> list() {
        if (!isActive()) {
            return Collections.emptyList();
        }
        List<Group> groups = readGroups(confirmedValues());
        return isActive() ? groups : Collections.emptyList();
    }

    public Group get(String id) {
        if (!isActive() || !validId(id)) {
            return null;
        }
        Group group = readGroup(id, confirmedValues().get(id));
        return isActive() ? group : null;
    }

    public void save(String id, String name, Collection<TopicKey> targets, Utilities.Callback<WriteResult> completion) {
        enqueueSave(id, name, targets, false, completion);
    }

    public void update(String id, String name, Collection<TopicKey> targets, Utilities.Callback<WriteResult> completion) {
        enqueueSave(id, name, targets, true, completion);
    }

    private void enqueueSave(String id, String name, Collection<TopicKey> targets, boolean mustExist,
            Utilities.Callback<WriteResult> completion) {
        List<TopicKey> selection = new ArrayList<>();
        if (targets != null) {
            for (TopicKey target : targets) {
                selection.add(target == null ? null : TopicKey.of(target.dialogId, target.topicId));
            }
        }
        write(() -> save(id, name, selection, mustExist), completion);
    }

    private WriteResult save(String id, String name, List<TopicKey> targets, boolean mustExist) {
        if (!validId(id) || name == null || name.trim().isEmpty() || targets == null || targets.isEmpty()) {
            return WriteResult.INVALID;
        }
        final String cleanedName = name.trim();
        final LinkedHashSet<TopicKey> unique = new LinkedHashSet<>();
        for (TopicKey target : targets) {
            if (target == null || target.dialogId == 0) {
                return WriteResult.INVALID;
            }
            unique.add(target);
        }
        Map<String, ?> saved = confirmedValues();
        Group existing = readGroup(id, saved.get(id));
        if (mustExist ? existing == null : saved.containsKey(id)) {
            return WriteResult.INVALID;
        }
        List<Group> groups = readGroups(saved);
        if (existing == null && groups.size() >= MAX_GROUPS || unique.size() > Math.max(MAX_TARGETS_PER_GROUP,
                existing == null ? 0 : existing.targets.size())) {
            return WriteResult.CAPACITY_LIMIT;
        }
        if (cleanedName.length() > Math.max(MAX_NAME_LENGTH, existing == null ? 0 : existing.name.length())) {
            return WriteResult.INVALID;
        }
        for (Group group : groups) {
            if (!group.id.equals(id) && group.name.equalsIgnoreCase(cleanedName)) {
                return WriteResult.DUPLICATE;
            }
        }
        final JSONArray rows = new JSONArray();
        for (TopicKey target : unique) {
            rows.put(new JSONArray().put(target.dialogId).put(target.topicId));
        }
        try {
            Map<String, String> changes = new HashMap<>();
            changes.put(id, new JSONObject().put("name", cleanedName).put("targets", rows).toString());
            if (existing == null && saved.containsKey(ORDER_KEY)) {
                changes.put(ORDER_KEY, groupOrder(groups, null).put(id).toString());
            }
            return commit(saved, changes);
        } catch (JSONException error) {
            return WriteResult.STORAGE_ERROR;
        }
    }

    public void remove(String id, Utilities.Callback<WriteResult> completion) {
        write(() -> {
            Map<String, ?> saved = confirmedValues();
            if (!validId(id) || !saved.containsKey(id)) {
                return WriteResult.INVALID;
            }
            Map<String, String> changes = new HashMap<>();
            changes.put(id, null);
            if (saved.containsKey(ORDER_KEY)) {
                changes.put(ORDER_KEY, groupOrder(readGroups(saved), id).toString());
            }
            return commit(saved, changes);
        }, completion);
    }

    private static JSONArray groupOrder(List<Group> groups, String omit) {
        JSONArray order = new JSONArray();
        for (Group group : groups) {
            if (!group.id.equals(omit)) {
                order.put(group.id);
            }
        }
        return order;
    }

    public void reorder(List<String> groupIds, Utilities.Callback<WriteResult> completion) {
        List<String> selection = groupIds == null ? Collections.emptyList() : new ArrayList<>(groupIds);
        write(() -> {
            Map<String, ?> saved = confirmedValues();
            LinkedHashSet<String> remaining = new LinkedHashSet<>();
            for (Group group : readGroups(saved)) {
                remaining.add(group.id);
            }
            JSONArray order = new JSONArray();
            for (String id : selection) {
                if (!remaining.remove(id)) {
                    return WriteResult.INVALID;
                }
                order.put(id);
            }
            if (order.length() == 0 || !remaining.isEmpty()) {
                return WriteResult.INVALID;
            }
            return commit(saved, Collections.singletonMap(ORDER_KEY, order.toString()));
        }, completion);
    }

    private void write(Supplier<WriteResult> operation, Utilities.Callback<WriteResult> completion) {
        queuedWrites++;
        // This is also the queue that deletes the owner's target preferences after account deletion.
        Utilities.globalQueue.postRunnable(() -> {
            WriteResult result;
            try {
                result = isActive() ? operation.get() : WriteResult.STALE;
            } catch (RuntimeException e) {
                FileLog.e("Wegram target group write failed: " + e.getClass().getSimpleName());
                result = WriteResult.STORAGE_ERROR;
            }
            final WriteResult completed = result;
            AndroidUtilities.runOnUIThread(() -> {
                queuedWrites--;
                completion.run(isActive() ? completed : WriteResult.STALE);
            });
        });
    }

    private Map<String, ?> confirmedValues() {
        synchronized (pendingWrites) {
            PendingWrite pending = pendingWrites.get(preferences);
            return pending == null ? preferences.getAll() : pending.values;
        }
    }

    private WriteResult commit(Map<String, ?> saved, Map<String, String> changes) {
        if (!isActive()) {
            return WriteResult.STALE;
        }
        LinkedHashSet<String> keys = new LinkedHashSet<>();
        synchronized (pendingWrites) {
            PendingWrite pending = pendingWrites.get(preferences);
            if (pending != null) {
                keys.addAll(pending.keys);
            }
            keys.addAll(changes.keySet());
            pendingWrites.put(preferences, new PendingWrite(saved, keys));
        }
        if (writeValues(saved, keys, changes)) {
            releasePendingWrite();
            return WriteResult.SAVED;
        }
        if (writeValues(saved, keys, Collections.emptyMap())) {
            releasePendingWrite();
        }
        return WriteResult.STORAGE_ERROR;
    }

    private boolean writeValues(Map<String, ?> saved, Set<String> keys, Map<String, String> changes) {
        try {
            SharedPreferences.Editor editor = preferences.edit();
            for (String key : keys) {
                putValue(editor, key, changes.containsKey(key) ? changes.get(key) : saved.get(key));
            }
            return editor.commit();
        } catch (RuntimeException e) {
            FileLog.e("Wegram target group preferences could not be persisted: " + e.getClass().getSimpleName());
            return false;
        }
    }

    @SuppressWarnings("unchecked")
    private static void putValue(SharedPreferences.Editor editor, String key, Object value) {
        if (value instanceof String) editor.putString(key, (String) value);
        else if (value instanceof Set) editor.putStringSet(key, (Set<String>) value);
        else if (value instanceof Integer) editor.putInt(key, (Integer) value);
        else if (value instanceof Long) editor.putLong(key, (Long) value);
        else if (value instanceof Float) editor.putFloat(key, (Float) value);
        else if (value instanceof Boolean) editor.putBoolean(key, (Boolean) value);
        else editor.remove(key);
    }

    private void releasePendingWrite() {
        synchronized (pendingWrites) {
            pendingWrites.remove(preferences);
        }
    }

    private static final class PendingWrite {
        final Map<String, ?> values;
        final Set<String> keys;

        PendingWrite(Map<String, ?> values, Set<String> keys) {
            this.values = values;
            this.keys = keys;
        }
    }

    static boolean validId(String id) {
        if (id == null || id.length() != 36) {
            return false;
        }
        try {
            return UUID.fromString(id).toString().equalsIgnoreCase(id);
        } catch (IllegalArgumentException ignored) {
            return false;
        }
    }

    /** Called on globalQueue for writes, like save/remove. Recheck conflicts at commit time. */
    boolean mergeForSync(List<Group> incoming, boolean preview) throws JSONException {
        if (!isActive()) return false;
        if (incoming.isEmpty()) return true;
        Map<String, ?> saved = confirmedValues();
        List<Group> existing = readGroups(saved);
        Map<String, String> changes = new HashMap<>();
        JSONArray order = groupOrder(existing, null);
        Set<String> names = new java.util.TreeSet<>(String.CASE_INSENSITIVE_ORDER);
        Set<String> ids = new java.util.TreeSet<>(String.CASE_INSENSITIVE_ORDER);
        ids.addAll(saved.keySet());
        for (Group group : existing) names.add(group.name);
        for (Group group : incoming) {
            if (!validId(group.id) || group.name.trim().isEmpty() || group.name.length() > MAX_NAME_LENGTH
                    || group.targets.isEmpty() || group.targets.size() > MAX_TARGETS_PER_GROUP) return false;
            if (ids.contains(group.id) || names.contains(group.name)) continue;
            if (order.length() >= MAX_GROUPS) return false;
            JSONArray targets = new JSONArray();
            for (TopicKey target : group.targets) {
                if (target.dialogId == 0 || DialogObject.isEncryptedDialog(target.dialogId)) return false;
                targets.put(new JSONArray().put(target.dialogId).put(target.topicId));
            }
            changes.put(group.id, new JSONObject().put("name", group.name).put("targets", targets).toString());
            ids.add(group.id);
            names.add(group.name);
            order.put(group.id);
        }
        if (preview || changes.isEmpty()) return isActive();
        changes.put(ORDER_KEY, order.toString());
        return commit(saved, changes) == WriteResult.SAVED;
    }

    private static List<Group> readGroups(Map<String, ?> saved) {
        final ArrayList<Group> groups = new ArrayList<>(saved.size());
        for (Map.Entry<String, ?> entry : saved.entrySet()) {
            if (!validId(entry.getKey())) {
                continue;
            }
            Group group = readGroup(entry.getKey(), entry.getValue());
            if (group != null) {
                groups.add(group);
            }
        }
        Map<String, Integer> order = readOrder(saved.get(ORDER_KEY));
        groups.sort(Comparator.comparingInt((Group group) -> order.getOrDefault(group.id, Integer.MAX_VALUE))
                .thenComparing(BY_NAME));
        return groups;
    }

    private static Map<String, Integer> readOrder(Object saved) {
        Map<String, Integer> result = new HashMap<>();
        if (saved instanceof String) {
            try {
                JSONArray order = new JSONArray((String) saved);
                for (int index = 0; index < order.length(); index++) {
                    String id = order.optString(index, null);
                    if (validId(id)) {
                        result.putIfAbsent(id, index);
                    }
                }
            } catch (JSONException ignored) {
                // Older or damaged preferences use the original alphabetical order.
            }
        }
        return result;
    }

    private static Group readGroup(String id, Object saved) {
        if (!(saved instanceof String)) {
            return null;
        }
        try {
            JSONObject entry = new JSONObject((String) saved);
            Object rawName = entry.opt("name");
            if (!(rawName instanceof String) || ((String) rawName).trim().isEmpty()) {
                return null;
            }
            final LinkedHashSet<TopicKey> targets = new LinkedHashSet<>();
            JSONArray rows = entry.optJSONArray("targets");
            if (rows != null) {
                for (int index = 0; index < rows.length(); index++) {
                    JSONArray pair = rows.optJSONArray(index);
                    if (pair == null || pair.length() != 2) {
                        continue;
                    }
                    Long dialogId = storedLong(pair.opt(0));
                    Long topicId = storedLong(pair.opt(1));
                    if (dialogId != null && dialogId != 0 && topicId != null) {
                        targets.add(TopicKey.of(dialogId, topicId));
                    }
                }
            }
            return new Group(id, (String) rawName, new ArrayList<>(targets));
        } catch (JSONException ignored) {
            return null;
        }
    }

    private static Long storedLong(Object value) {
        // JSONTokener uses Integer or Long for integral values. A Double can lose the peer ID.
        return value instanceof Integer || value instanceof Long ? ((Number) value).longValue() : null;
    }

    public static String title(int account, TopicKey target) {
        MessagesController controller = MessagesController.getInstance(account);
        TLRPC.Chat chat = DialogObject.isChatDialog(target.dialogId) ? controller.getChat(-target.dialogId) : null;
        TLRPC.EncryptedChat encrypted = DialogObject.isEncryptedDialog(target.dialogId)
                ? controller.getEncryptedChat(DialogObject.getEncryptedChatId(target.dialogId)) : null;
        TLRPC.User user = chat == null ? controller.getUser(encrypted == null ? target.dialogId : encrypted.user_id) : null;
        String name = chat != null ? WegramLocal.title(account, chat)
                : user != null ? UserObject.getUserName(user) : Long.toString(target.dialogId);
        if (target.topicId == 0) {
            return name;
        }
        TLRPC.TL_forumTopic topic = DialogObject.isChatDialog(target.dialogId)
                ? controller.getTopicsController().findTopic(-target.dialogId, target.topicId) : null;
        return name + " / " + (topic == null || TextUtils.isEmpty(topic.title) ? Long.toString(target.topicId) : topic.title);
    }

    public static final class Group {
        public final String id;
        public final String name;
        public final List<TopicKey> targets;

        Group(String id, String name, List<TopicKey> targets) {
            this.id = id;
            this.name = name;
            this.targets = Collections.unmodifiableList(targets);
        }
    }
}
