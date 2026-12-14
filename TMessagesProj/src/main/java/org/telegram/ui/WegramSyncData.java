package org.telegram.ui;

import android.content.SharedPreferences;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;
import org.json.JSONTokener;
import org.telegram.messenger.AndroidUtilities;
import org.telegram.messenger.DialogObject;
import org.telegram.messenger.MessagesStorage.TopicKey;
import org.telegram.messenger.QuickReplyStore;
import org.telegram.messenger.UserConfig;
import org.telegram.messenger.Utilities;
import org.telegram.messenger.WegramContactFolders;
import org.telegram.messenger.WegramLocal;

import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.HashSet;
import java.util.Iterator;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.TreeSet;

/** User-initiated portable settings. Only the selected sections go into Saved Messages. */
final class WegramSyncData {
    private static final int VERSION = 1;
    private static final int MAX_BYTES = 12 * 1024 * 1024;
    static final int CONTACTS = 1, NOTES = 2, GROUPS = 4, REPLIES = 8;
    private final int account;
    private final long owner, session;
    private final WegramContactFolders contacts;
    private final ForwardGroupStore groups;

    static WegramSyncData capture(int account) {
        WegramContactFolders store = WegramContactFolders.forAccount(account);
        if (store == null) return null;
        WegramSyncData data = new WegramSyncData(account, store);
        return data.isActive() ? data : null;
    }

    private WegramSyncData(int account, WegramContactFolders store) {
        this.account = account;
        contacts = store;
        groups = new ForwardGroupStore(account);
        owner = WegramLocal.owner(account);
        session = UserConfig.getInstance(account).getLocalDataSession(owner);
    }

    long owner() {
        return owner;
    }

    boolean isActive() {
        return owner > 0 && session != 0 && contacts.isActive() && groups.isActive()
                && UserConfig.getInstance(account).getLocalDataSession(owner) == session;
    }

    static boolean hasData(String json) {
        try {
            JSONObject root = parseRoot(json);
            return root.getJSONObject("contacts").getJSONArray("folders").length() > 0
                    || root.getJSONObject("notes").length() > 0 || root.getJSONArray("groups").length() > 0
                    || root.getJSONArray("replies").length() > 0;
        } catch (JSONException | RuntimeException invalid) {
            return false;
        }
    }

    void exportAsync(Utilities.Callback<String> done) {
        exportAsync(CONTACTS | NOTES | GROUPS | REPLIES, done);
    }

    void exportAsync(int selected, Utilities.Callback<String> done) {
        contacts.runAsync(() -> exportSnapshot(selected), json -> done.run(isActive() ? json : null));
    }

    private String exportSnapshot(int selected) {
        if (!isActive()) return null;
        try {
            String contactData = (selected & CONTACTS) == 0 ? contacts.emptyBackup() : contacts.exportBackup();
            if (contactData == null) return null;
            JSONObject notes = new JSONObject();
            if ((selected & NOTES) != 0) {
                for (Map.Entry<String, ?> entry : WegramLocal.settings("notes", owner).getAll().entrySet()) {
                    if ("wegram_deletion_disk_write".equals(entry.getKey())) continue;
                    if (!validNote(entry.getKey(), entry.getValue())) return null;
                    notes.put(entry.getKey(), entry.getValue());
                }
            }
            JSONArray portable = new JSONArray();
            List<ForwardGroupStore.Group> selectedGroups = (selected & GROUPS) == 0 ? Collections.emptyList() : groups.list();
            for (ForwardGroupStore.Group group : selectedGroups) {
                JSONArray targets = new JSONArray();
                for (TopicKey target : group.targets) {
                    // A partial group with the same name could send to the wrong audience.
                    if (DialogObject.isEncryptedDialog(target.dialogId)) break;
                    targets.put(new JSONArray().put(target.dialogId).put(target.topicId));
                }
                if (targets.length() != group.targets.size()) continue;
                portable.put(new JSONObject().put("id", group.id).put("name", group.name).put("targets", targets));
            }
            if (parseGroups(portable) == null || !isActive()) return null;
            JSONArray replies = (selected & REPLIES) == 0 ? new JSONArray() : QuickReplyStore.exportForSync(account, owner, session);
            if (replies == null) return null;
            String json = new JSONObject().put("version", VERSION).put("ownerId", Long.toString(owner))
                    .put("contacts", new JSONObject(contactData)).put("notes", notes).put("groups", portable)
                    .put("replies", replies).toString();
            return isActive() && fits(json) ? json : null;
        } catch (JSONException | RuntimeException invalid) {
            return null;
        }
    }

    private static boolean fits(String json) {
        return json != null && json.length() <= MAX_BYTES && json.getBytes(StandardCharsets.UTF_8).length <= MAX_BYTES;
    }

    private static JSONObject parseRoot(String json) throws JSONException {
        if (!fits(json)) throw new JSONException("Snapshot size");
        JSONTokener tokener = new JSONTokener(json);
        Object value;
        try {
            value = tokener.nextValue();
        } catch (StackOverflowError nested) {
            throw new JSONException("Snapshot nesting");
        }
        if (!(value instanceof JSONObject root) || tokener.nextClean() != 0 || root.length() != 6
                || !Integer.valueOf(VERSION).equals(root.opt("version"))) throw new JSONException("Snapshot format");
        return root;
    }

    private static boolean validNote(String id, Object value) {
        if (!(value instanceof String note) || note.length() > 64 || note.trim().isEmpty()) return false;
        try {
            long peer = Long.parseLong(id);
            return DialogObject.isUserDialog(peer) && Long.toString(peer).equals(id);
        } catch (NumberFormatException invalid) {
            return false;
        }
    }

    private static List<ForwardGroupStore.Group> parseGroups(JSONArray rows) throws JSONException {
        if (rows.length() > ForwardGroupStore.MAX_GROUPS) return null;
        List<ForwardGroupStore.Group> result = new ArrayList<>();
        Set<String> ids = new TreeSet<>(String.CASE_INSENSITIVE_ORDER);
        Set<String> names = new TreeSet<>(String.CASE_INSENSITIVE_ORDER);
        for (int i = 0; i < rows.length(); i++) {
            JSONObject group = rows.getJSONObject(i);
            if (group.length() != 3 || !(group.opt("id") instanceof String id) || !ForwardGroupStore.validId(id)
                    || !ids.add(id) || !(group.opt("name") instanceof String name) || name.trim().isEmpty()
                    || !name.equals(name.trim()) || name.length() > ForwardGroupStore.MAX_NAME_LENGTH
                    || !names.add(name)) return null;
            JSONArray targets = group.getJSONArray("targets");
            if (targets.length() == 0 || targets.length() > ForwardGroupStore.MAX_TARGETS_PER_GROUP) return null;
            LinkedHashSet<TopicKey> peers = new LinkedHashSet<>();
            for (int j = 0; j < targets.length(); j++) {
                JSONArray pair = targets.getJSONArray(j);
                if (pair.length() != 2) return null;
                Object dialog = pair.get(0), topic = pair.get(1);
                if (!(dialog instanceof Long || dialog instanceof Integer)
                        || !(topic instanceof Long || topic instanceof Integer)) return null;
                long peer = ((Number) dialog).longValue();
                long thread = ((Number) topic).longValue();
                if (!(DialogObject.isChatDialog(peer) || DialogObject.isUserDialog(peer))
                    || thread != 0 && !DialogObject.isUserDialog(thread)
                       && !(DialogObject.isChatDialog(peer) && DialogObject.isChatDialog(thread))
                        || !peers.add(TopicKey.of(peer, thread))) return null;
            }
            result.add(new ForwardGroupStore.Group(id, name, new ArrayList<>(peers)));
        }
        return result;
    }

    private record Import(Map<String, String> notes, List<ForwardGroupStore.Group> groups, JSONArray replies) {}

    // Validate the entire envelope first. Each store serializes its own writes. Retrying after
    // an interruption is safe because merges do not replace existing local entries.
    void restoreAsync(String json, Utilities.Callback<Boolean> done) {
        contacts.runAsync(() -> prepareAndRestoreContacts(json), data -> {
            if (data == null || !isActive()) {
                done.run(false);
                return;
            }
            Utilities.globalQueue.postRunnable(() -> {
                try {
                    if (isActive() && groups.mergeForSync(data.groups, false) && mergeNotes(data.notes) && isActive()) {
                        QuickReplyStore.mergeForSync(account, owner, session, data.replies,
                                result -> done.run(result == QuickReplyStore.WriteResult.SAVED && isActive()));
                        return;
                    }
                } catch (JSONException | RuntimeException ignored) {
                    // Never log a snapshot, note or private destination.
                }
                AndroidUtilities.runOnUIThread(() -> done.run(false));
            });
        });
    }

    private Import prepareAndRestoreContacts(String json) {
        if (!isActive()) return null;
        try {
            JSONObject root = parseRoot(json);
            if (!Long.toString(owner).equals(root.opt("ownerId"))) return null;
            JSONObject rawNotes = root.getJSONObject("notes");
            Map<String, String> notes = new HashMap<>();
            for (Iterator<String> it = rawNotes.keys(); it.hasNext(); ) {
                String key = it.next();
                if (!validNote(key, rawNotes.opt(key))) return null;
                notes.put(key, rawNotes.getString(key));
            }
            List<ForwardGroupStore.Group> incoming = parseGroups(root.getJSONArray("groups"));
            JSONArray replies = root.getJSONArray("replies");
            if (incoming == null || !groups.mergeForSync(incoming, true)
                    || !QuickReplyStore.canMergeForSync(account, owner, session, replies)) return null;
            if (!isActive() || !contacts.restoreBackup(root.getJSONObject("contacts").toString())) return null;
            return new Import(notes, incoming, replies);
        } catch (JSONException | RuntimeException invalid) {
            return null;
        }
    }

    private boolean mergeNotes(Map<String, String> incoming) {
        if (incoming.isEmpty()) return true;
        SharedPreferences prefs = WegramLocal.settings("notes", owner);
        synchronized (prefs) {
            if (!isActive()) return false;
            SharedPreferences.Editor editor = prefs.edit();
            Set<String> inserted = new HashSet<>();
            for (Map.Entry<String, String> note : incoming.entrySet()) {
                if (!prefs.contains(note.getKey())) {
                    editor.putString(note.getKey(), note.getValue());
                    inserted.add(note.getKey());
                }
            }
            if (inserted.isEmpty()) return true;
            if (!isActive()) return false;
            if (editor.commit()) {
                AndroidUtilities.runOnUIThread(() -> {
                    if (!isActive()) return;
                    org.telegram.messenger.NotificationCenter events = org.telegram.messenger.NotificationCenter.getInstance(account);
                    events.postNotificationName(org.telegram.messenger.NotificationCenter.updateInterfaces,
                            org.telegram.messenger.MessagesController.UPDATE_MASK_ALL);
                    events.postNotificationName(org.telegram.messenger.NotificationCenter.dialogsNeedReload);
                });
                return true;
            }
            SharedPreferences.Editor rollback = prefs.edit();
            for (String key : inserted) rollback.remove(key);
            rollback.apply();
            return false;
        }
    }
}
