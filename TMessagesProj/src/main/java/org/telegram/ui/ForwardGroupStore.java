package org.telegram.ui;

import android.content.SharedPreferences;
import android.text.TextUtils;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;
import org.telegram.messenger.DialogObject;
import org.telegram.messenger.MessagesController;
import org.telegram.messenger.MessagesStorage.TopicKey;
import org.telegram.messenger.UserConfig;
import org.telegram.messenger.UserObject;
import org.telegram.messenger.WegramLocal;
import org.telegram.tgnet.TLRPC;

import java.util.ArrayList;
import java.util.Collection;
import java.util.Collections;
import java.util.Comparator;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.UUID;

/** Device-local forward groups. The file and record format are shared with older Wegram builds. */
public final class ForwardGroupStore {
    private static final Object WRITE_LOCK = new Object();
    private static final Comparator<Group> BY_NAME = Comparator
            .comparing((Group group) -> group.name, String.CASE_INSENSITIVE_ORDER)
            .thenComparing(group -> group.id);

    private final int account;
    private final long owner;
    private final String session;
    private final SharedPreferences preferences;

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

    public List<Group> list() {
        if (!isActive()) {
            return Collections.emptyList();
        }
        List<Group> groups = readGroups(preferences.getAll());
        return isActive() ? groups : Collections.emptyList();
    }

    public Group get(String id) {
        if (!isActive() || !validId(id)) {
            return null;
        }
        Group group = readGroup(id, preferences.getAll().get(id));
        return isActive() ? group : null;
    }

    public boolean save(String id, String name, Collection<TopicKey> targets) {
        if (!validId(id) || name == null || name.trim().isEmpty() || targets == null || targets.isEmpty()) {
            return false;
        }
        final String cleanedName = name.trim();
        final LinkedHashSet<TopicKey> unique = new LinkedHashSet<>();
        for (TopicKey target : targets) {
            if (target == null || target.dialogId == 0) {
                return false;
            }
            unique.add(TopicKey.of(target.dialogId, target.topicId));
        }
        final JSONArray rows = new JSONArray();
        for (TopicKey target : unique) {
            rows.put(new JSONArray().put(target.dialogId).put(target.topicId));
        }
        synchronized (WRITE_LOCK) {
            if (!isActive()) {
                return false;
            }
            for (Group group : readGroups(preferences.getAll())) {
                if (!group.id.equals(id) && group.name.equalsIgnoreCase(cleanedName)) {
                    return false;
                }
            }
            try {
                final String entry = new JSONObject().put("name", cleanedName).put("targets", rows).toString();
                return isActive() && preferences.edit().putString(id, entry).commit();
            } catch (JSONException error) {
                return false;
            }
        }
    }

    public boolean remove(String id) {
        synchronized (WRITE_LOCK) {
            return isActive() && validId(id) && preferences.contains(id)
                    && preferences.edit().remove(id).commit();
        }
    }

    private static boolean validId(String id) {
        if (id == null || id.length() != 36) {
            return false;
        }
        try {
            return UUID.fromString(id).toString().equalsIgnoreCase(id);
        } catch (IllegalArgumentException ignored) {
            return false;
        }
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
        groups.sort(BY_NAME);
        return groups;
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

        private Group(String id, String name, List<TopicKey> targets) {
            this.id = id;
            this.name = name;
            this.targets = Collections.unmodifiableList(targets);
        }
    }
}
