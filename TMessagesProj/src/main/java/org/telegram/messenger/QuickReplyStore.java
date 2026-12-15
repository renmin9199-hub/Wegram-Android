/*
 * Wegram project contribution: local rich-text quick-reply storage.
 * See COPYRIGHT.md in the repository root for provenance and rights-holder status.
 */

package org.telegram.messenger;

import android.content.SharedPreferences;
import android.graphics.Paint;
import android.text.SpannableStringBuilder;
import android.text.Spanned;
import android.text.TextUtils;
import android.util.Base64;
import android.util.LruCache;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;
import org.json.JSONTokener;
import org.telegram.tgnet.SerializedData;
import org.telegram.tgnet.TLRPC;
import org.telegram.tgnet.Vector;
import org.telegram.ui.Components.ChatActivityEnterView;
import org.telegram.utils.code.highlight.CodeHighlighting;

import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Objects;
import java.util.UUID;
import java.util.concurrent.Executor;
import java.util.concurrent.Executors;

/** Local templates keyed by the Telegram user ID, independent of the login slot. */
public final class QuickReplyStore {
    private static final String SECTION = "quick_replies";
    private static final String REPLIES = "replies";
    private static final String LAST_GOOD = "replies_last_good";
    private static final int MAX_REPLIES = 1_000;
    private static final int MAX_LIBRARY_BYTES = 2 * 1024 * 1024;
    private static final Object INVALID_PREFERENCE = new Object();
    private static final LruCache<Long, Snapshot> cache = new LruCache<>(UserConfig.MAX_ACCOUNT_COUNT);
    private static final Executor writer = Executors.newSingleThreadExecutor(
            task -> new Thread(task, "WegramQuickReplies"));
    // Guarded by the class lock. Readers keep seeing the confirmed state while commit changes memory.
    private static final HashMap<Long, Snapshot> writing = new HashMap<>();
    private static final HashMap<Long, Snapshot> unconfirmed = new HashMap<>();
    private static final HashSet<Long> deleting = new HashSet<>();

    public enum ReadState { EMPTY, READY, PARTIAL, UNREADABLE, UNAVAILABLE }
    public enum WriteResult { SAVED, INVALID_FIELDS, CAPACITY_LIMIT, STALE, READ_ONLY, STORAGE_ERROR }

    public interface WriteCallback {
        void onComplete(WriteResult result);
    }

    public static final class Library {
        public final ReadState state;
        public final List<Reply> replies;

        private Library(ReadState state, List<Reply> replies) {
            this.state = state;
            this.replies = Collections.unmodifiableList(replies);
        }

        public boolean canWrite() {
            return state == ReadState.EMPTY || state == ReadState.READY;
        }
    }

    private static final Library UNAVAILABLE = new Library(ReadState.UNAVAILABLE, Collections.emptyList());

    private QuickReplyStore() {
    }

    public static long owner(int account) {
        if (account < 0 || account >= UserConfig.MAX_ACCOUNT_COUNT) {
            return 0;
        }
        return UserConfig.getInstance(account).getClientUserId();
    }

    public static long session(int account, long owner) {
        return account >= 0 && account < UserConfig.MAX_ACCOUNT_COUNT && owner > 0
                ? UserConfig.getInstance(account).getLocalDataSession(owner) : 0;
    }

    public static List<Reply> list(int account, long owner) {
        return library(account, owner).replies;
    }

    public static synchronized Library library(int account, long owner) {
        if (owner <= 0 || owner != owner(account) || deleting.contains(owner)) {
            return UNAVAILABLE;
        }
        return snapshot(WegramLocal.settings(SECTION, owner), owner).library;
    }

    /** Warm the existing confirmed snapshot before the first composer lookup. Called on the UI thread. */
    public static void prepareForTyping(int account, long owner, Runnable ready) {
        final long login = session(account, owner);
        if (login == 0) return;
        if (cache.get(owner) != null) {
            ready.run();
            return;
        }
        writer.execute(() -> {
            if (session(account, owner) != login) return;
            try {
                if (library(account, owner) == UNAVAILABLE) return;
            } catch (RuntimeException e) {
                FileLog.e("Could not preload the quick reply library");
                return;
            }
            AndroidUtilities.runOnUIThread(() -> {
                if (session(account, owner) == login) ready.run();
            });
        });
    }

    public static void save(int account, long owner, long id, String name, String command,
            String keywords, CharSequence content, WriteCallback callback) {
        final long session = session(account, owner);
        if (session == 0) {
            AndroidUtilities.runOnUIThread(() -> callback.onComplete(WriteResult.STALE));
            return;
        }
        final String replyName = trim(name);
        final String rawCommand = trim(command);
        int first = 0;
        while (first < rawCommand.length() && rawCommand.charAt(first) == '/') first++;
        final String replyCommand = trim(rawCommand.substring(first));
        if (id < 0 || replyName.isEmpty() || !isCommand(replyCommand) || content == null
                || trim(content.toString()).isEmpty() || isComposing(content)) {
            AndroidUtilities.runOnUIThread(() -> callback.onComplete(WriteResult.INVALID_FIELDS));
            return;
        }
        final Reply prepared;
        try {
            // Extract native spans in the caller's UI context. The worker only sees the immutable
            // template payload and does the library mutation, JSON serialization, and disk write.
            final CharSequence input = content instanceof Spanned ? new SpannableStringBuilder(content) : content.toString();
            prepared = makeReply(account, id, replyName, replyCommand, keywords, input);
        } catch (RuntimeException e) {
            AndroidUtilities.runOnUIThread(() -> callback.onComplete(WriteResult.INVALID_FIELDS));
            return;
        }
        if (decode(prepared.payload) == null) {
            AndroidUtilities.runOnUIThread(() -> callback.onComplete(WriteResult.INVALID_FIELDS));
            return;
        }
        enqueue(account, owner, session, current -> {
            int position = indexOf(current, id);
            if (id != 0 && position < 0) {
                return null;
            }
            long replyId = id;
            if (replyId == 0) {
                do {
                    replyId = UUID.randomUUID().getMostSignificantBits() & Long.MAX_VALUE;
                } while (replyId == 0 || indexOf(current, replyId) >= 0);
            }
            Reply reply = id != 0 ? prepared : new Reply(replyId, prepared.name, prepared.command,
                    prepared.keywords, prepared.text, prepared.payload);
            ArrayList<Reply> updated = new ArrayList<>(current);
            if (position >= 0) {
                updated.set(position, reply);
            } else {
                updated.add(reply);
            }
            return updated;
        }, callback);
    }

    public static void delete(int account, long owner, long id, WriteCallback callback) {
        enqueue(account, owner, session(account, owner), current -> {
            int position = indexOf(current, id);
            if (position < 0) {
                return null;
            }
            ArrayList<Reply> updated = new ArrayList<>(current);
            updated.remove(position);
            return updated;
        }, callback);
    }

    public static void reorder(int account, long owner, List<Long> ids, WriteCallback callback) {
        final List<Long> desired = new ArrayList<>(ids);
        enqueue(account, owner, session(account, owner), current -> {
            if (desired.size() != current.size()) {
                return null;
            }
            LinkedHashMap<Long, Reply> remaining = new LinkedHashMap<>();
            for (Reply reply : current) {
                remaining.put(reply.id, reply);
            }
            ArrayList<Reply> updated = new ArrayList<>(desired.size());
            for (Long id : desired) {
                Reply reply = remaining.remove(id);
                if (reply == null) {
                    return null;
                }
                updated.add(reply);
            }
            return updated;
        }, callback);
    }

    private interface Mutation {
        List<Reply> apply(List<Reply> current);
    }

    // Only the portable text and its formatting leave this device. In particular an input
    // mention embeds a session-specific InputUser/access hash. Keep its visible text only.
    private static boolean localEntity(TLRPC.MessageEntity entity) {
        if (entity instanceof TLRPC.TL_inputMessageEntityMentionName) return true;
        if (entity instanceof TLRPC.TL_messageEntityTextUrl) {
            String url = key(entity.url);
            return url.startsWith("file:") || url.startsWith("content:");
        }
        return false;
    }

    private static JSONArray encodeRows(List<Reply> replies, boolean portable) throws JSONException {
        JSONArray rows = new JSONArray();
        for (Reply reply : replies) {
            byte[] payload = reply.payload;
            if (portable) {
                TLRPC.TL_textWithEntities formatted = decode(payload);
                if (formatted == null) return null;
                if (formatted.entities.removeIf(QuickReplyStore::localEntity)) {
                    SerializedData data = new SerializedData();
                    try {
                        formatted.serializeToStream(data);
                        payload = data.toByteArray();
                    } finally {
                        data.cleanup();
                    }
                }
            }
            rows.put(new JSONObject().put("id", reply.id).put("name", reply.name)
                    .put("command", reply.command).put("keywords", new JSONArray(reply.keywords))
                    .put("content", Base64.encodeToString(payload, Base64.NO_WRAP)));
        }
        return rows;
    }

    public static JSONArray exportForSync(int account, long owner, long session) throws JSONException {
        if (session == 0 || session(account, owner) != session) return null;
        Library library = library(account, owner);
        if (!library.canWrite() || library.replies.size() > MAX_REPLIES) return null;
        JSONArray rows = encodeRows(library.replies, true);
        return session(account, owner) == session && parseSync(rows) != null ? rows : null;
    }

    private static List<Reply> parseSync(JSONArray rows) {
        if (rows == null || rows.length() > MAX_REPLIES) return null;
        String raw = rows.toString();
        if (raw == null || raw.getBytes(StandardCharsets.UTF_8).length > MAX_LIBRARY_BYTES) return null;
        Library library = read(raw);
        if (!library.canWrite()) return null;
        for (Reply reply : library.replies) {
            if (reply.nameKey.isEmpty() || !isCommand(reply.command) || trim(reply.text).isEmpty()) return null;
            TLRPC.TL_textWithEntities formatted = decode(reply.payload);
            if (formatted == null) return null;
            for (TLRPC.MessageEntity entity : formatted.entities) {
                if (localEntity(entity)) return null;
            }
        }
        return library.replies;
    }

    private static List<Reply> mergedReplies(List<Reply> local, List<Reply> imported) {
        HashSet<String> commands = new HashSet<>();
        for (Reply reply : local) commands.add(reply.commandKey);
        ArrayList<Reply> merged = new ArrayList<>(local);
        for (Reply reply : imported) {
            if (indexOf(local, reply.id) < 0 && !commands.contains(reply.commandKey)) merged.add(reply);
        }
        return merged;
    }

    /** Validate against the current library before applying any of the snapshot's categories. */
    public static boolean canMergeForSync(int account, long owner, long session, JSONArray rows) throws JSONException {
        if (session == 0 || session(account, owner) != session) return false;
        List<Reply> imported = parseSync(rows);
        if (imported == null) return false;
        if (imported.isEmpty()) return true;
        Library library = library(account, owner);
        if (!library.canWrite()) return false;
        List<Reply> merged = mergedReplies(library.replies, imported);
        return merged.size() <= MAX_REPLIES
                && encodeRows(merged, false).toString().getBytes(StandardCharsets.UTF_8).length <= MAX_LIBRARY_BYTES;
    }

    public static void mergeForSync(int account, long owner, long session, JSONArray rows, WriteCallback callback) {
        List<Reply> imported = parseSync(rows);
        if (imported == null || imported.isEmpty()) {
            AndroidUtilities.runOnUIThread(() -> callback.onComplete(imported == null ? WriteResult.INVALID_FIELDS
                    : session != 0 && session(account, owner) == session ? WriteResult.SAVED : WriteResult.STALE));
            return;
        }
        enqueue(account, owner, session, current -> mergedReplies(current, imported), callback);
    }

    private static synchronized void enqueue(int account, long owner, long session, Mutation mutation, WriteCallback callback) {
        if (session == 0 || deleting.contains(owner)) {
            AndroidUtilities.runOnUIThread(() -> callback.onComplete(WriteResult.STALE));
            return;
        }
        final UserConfig config = UserConfig.getInstance(account);
        writer.execute(() -> {
            final WriteResult result = runMutation(config, session, owner, mutation);
            AndroidUtilities.runOnUIThread(() -> callback.onComplete(
                    config.getLocalDataSession(owner) == session ? result : WriteResult.STALE));
        });
    }

    static synchronized void clearDeletedOwner(long owner, Utilities.Callback<Boolean> callback) {
        if (!deleting.add(owner)) {
            callback.run(false);
            return;
        }
        writer.execute(() -> {
            boolean saved = false;
            try {
                saved = WegramLocal.deleteOwnerSettings(SECTION, owner);
                if (!saved) {
                    FileLog.e("Could not persist confirmed deletion of the quick reply library");
                }
            } catch (RuntimeException e) {
                FileLog.e("Could not clear the deleted account's quick reply library");
            } finally {
                synchronized (QuickReplyStore.class) {
                    cache.remove(owner);
                    unconfirmed.remove(owner);
                    deleting.remove(owner);
                }
            }
            callback.run(saved);
        });
    }

    private static Reply makeReply(int account, long id, String name, String command, String keywords, CharSequence content) {
        CharSequence[] editable = {content};
        TLRPC.TL_textWithEntities formatted = new TLRPC.TL_textWithEntities();
        ArrayList<TLRPC.MessageEntity> entities = MediaDataController.getInstance(account).getEntities(editable, true, false);
        formatted.text = editable[0].toString();
        if (entities != null) {
            formatted.entities = entities;
        }
        SerializedData data = new SerializedData();
        byte[] payload;
        try {
            formatted.serializeToStream(data);
            payload = data.toByteArray();
        } finally {
            data.cleanup();
        }
        LinkedHashSet<String> words = new LinkedHashSet<>();
        if (keywords != null) {
            for (String word : keywords.split("[,，、\\r\\n]+")) {
                word = trim(word);
                if (!word.isEmpty()) {
                    words.add(word);
                }
            }
        }
        return new Reply(id, name, command, new ArrayList<>(words), formatted.text, payload);
    }

    public static Match find(int account, long owner, CharSequence text, int cursor) {
        if (text == null || cursor < 0 || cursor > text.length() || isComposing(text)) {
            return null;
        }
        List<Reply> saved = list(account, owner);
        if (saved.isEmpty()) {
            return null;
        }

        int start = cursor;
        while (start > 0 && !isSpace(text.charAt(start - 1))) {
            start--;
        }
        int end = cursor;
        while (end < text.length() && !isSpace(text.charAt(end))) {
            end++;
        }

        int wordStart = start;
        int wordEnd = end;
        boolean command = cursor - start >= 2 && text.charAt(start) == '/' && text.charAt(start + 1) == '/';
        String query;
        if (command) {
            if (TextUtils.indexOf(text, '/', start + 2, end) >= 0) {
                return null;
            }
            query = key(text.subSequence(start + 2, cursor).toString());
        } else {
            start = 0;
            end = text.length();
            while (start < end && isSpace(text.charAt(start))) {
                start++;
            }
            while (end > start && isSpace(text.charAt(end - 1))) {
                end--;
            }
            if (start == end) {
                return null;
            }
            query = key(text.subSequence(start, end).toString());
        }

        ArrayList<Reply> matches = new ArrayList<>();
        for (Reply reply : saved) {
            if (command && (query.isEmpty() || reply.commandKey.contains(query) || reply.nameKey.contains(query))) {
                matches.add(reply);
            } else {
                for (String word : reply.keywordKeys) {
                    if (command ? word.contains(query) : word.equals(query)) {
                        matches.add(reply);
                        break;
                    }
                }
            }
        }
        // Prefer an exact phrase, then a whole word at the caret. Never replace the
        // preceding mention or a suffix that is part of a longer, unmatched word.
        if (matches.isEmpty() && !command && wordStart < cursor && (start != wordStart || end != wordEnd)) {
            String word = key(text.subSequence(wordStart, wordEnd).toString());
            for (Reply reply : saved) {
                if (reply.keywordKeys.contains(word)) matches.add(reply);
            }
            start = wordStart;
            end = wordEnd;
        }
        return matches.isEmpty() || owner != owner(account) ? null : new Match(start, end, matches);
    }

    private static boolean isComposing(CharSequence text) {
        if (text instanceof Spanned) {
            Spanned spanned = (Spanned) text;
            for (Object span : spanned.getSpans(0, text.length(), Object.class)) {
                if ((spanned.getSpanFlags(span) & Spanned.SPAN_COMPOSING) != 0) {
                    return true;
                }
            }
        }
        return false;
    }

    private static int indexOf(List<Reply> replies, long id) {
        for (int i = 0; i < replies.size(); i++) {
            if (replies.get(i).id == id) {
                return i;
            }
        }
        return -1;
    }

    private static WriteResult runMutation(UserConfig config, long session, long owner, Mutation mutation) {
        try {
            return mutate(config, session, owner, mutation);
        } catch (RuntimeException e) {
            FileLog.e("Could not open the quick reply library for writing");
            return WriteResult.STORAGE_ERROR;
        }
    }

    private static WriteResult mutate(UserConfig config, long session, long owner, Mutation mutation) {
        final SharedPreferences preferences = WegramLocal.settings(SECTION, owner);
        final Snapshot before;
        synchronized (QuickReplyStore.class) {
            if (config.getLocalDataSession(owner) != session || deleting.contains(owner)) {
                return WriteResult.STALE;
            }
            before = snapshot(preferences, owner);
            if (!before.library.canWrite()) {
                return WriteResult.READ_ONLY;
            }
            writing.put(owner, before);
        }
        boolean commitAttempted = false;
        boolean confirmed = false;
        try {
            final List<Reply> replies = mutation.apply(before.library.replies);
            if (replies == null || config.getLocalDataSession(owner) != session) {
                return WriteResult.STALE;
            }
            // A library created by an earlier version can still be edited to reduce its size.
            if (replies.size() > Math.max(MAX_REPLIES, before.library.replies.size())) {
                return WriteResult.CAPACITY_LIMIT;
            }
            String raw = encodeRows(replies, false).toString();
            int size = raw.getBytes(StandardCharsets.UTF_8).length;
            if (size > MAX_LIBRARY_BYTES && (!(before.raw instanceof String)
                    || size > ((String) before.raw).getBytes(StandardCharsets.UTF_8).length)) {
                return WriteResult.CAPACITY_LIMIT;
            }
            if (config.getLocalDataSession(owner) != session) {
                return WriteResult.STALE;
            }
            commitAttempted = true;
            confirmed = preferences.edit().putString(REPLIES, raw).putString(LAST_GOOD, raw).commit();
            if (confirmed) {
                synchronized (QuickReplyStore.class) {
                    unconfirmed.remove(owner);
                    cache.put(owner, new Snapshot(raw, raw, healthy(replies), replies));
                }
                return WriteResult.SAVED;
            }
        } catch (RuntimeException | JSONException e) {
            FileLog.e("Could not update the quick reply library");
        } finally {
            if (commitAttempted && !confirmed) {
                restoreLastConfirmed(preferences, owner, before);
                FileLog.e("Quick reply write was not confirmed");
            }
            synchronized (QuickReplyStore.class) {
                writing.remove(owner);
            }
        }
        return WriteResult.STORAGE_ERROR;
    }

    private static void restoreLastConfirmed(SharedPreferences preferences, long owner, Snapshot before) {
        synchronized (QuickReplyStore.class) {
            unconfirmed.put(owner, before);
        }
        try {
            // commit(false) can still change the process's preferences. Restore memory as well as
            // the disk snapshot, and keep the confirmed in-process view if the rollback also fails.
            final SharedPreferences.Editor rollback = preferences.edit()
                    .putString(REPLIES, (String) before.raw).putString(LAST_GOOD, (String) before.backup);
            if (rollback.commit()) {
                synchronized (QuickReplyStore.class) {
                    unconfirmed.remove(owner);
                }
            }
        } catch (RuntimeException e) {
            FileLog.e("Could not restore the previous quick reply preferences");
        }
    }

    /** Call with the class lock held, never from inside a disk commit. */
    private static Snapshot snapshot(SharedPreferences preferences, long owner) {
        Snapshot pending = writing.get(owner);
        if (pending == null) {
            pending = unconfirmed.get(owner);
        }
        if (pending != null) {
            return pending;
        }
        final Object raw = readPreference(preferences, REPLIES);
        final Object backup = readPreference(preferences, LAST_GOOD);
        final Snapshot cached = cache.get(owner);
        if (cached != null && Objects.equals(cached.raw, raw) && Objects.equals(cached.backup, backup)) {
            return cached;
        }

        Library library = read(raw);
        List<Reply> lastGood = null;
        if (!library.canWrite() || library.state == ReadState.EMPTY && (raw == null || "".equals(raw))) {
            final Library backupLibrary = read(backup);
            if (backup != null && backupLibrary.canWrite()) {
                lastGood = backupLibrary.replies;
            } else if (cached != null) {
                lastGood = cached.lastGood;
            }
            if (library.state == ReadState.UNREADABLE || library.state == ReadState.EMPTY && lastGood != null && !lastGood.isEmpty()) {
                library = new Library(ReadState.UNREADABLE, lastGood == null ? Collections.emptyList() : lastGood);
            }
        }
        if (library.canWrite()) {
            lastGood = library.replies;
            if (backup != null && !Objects.equals(raw, backup) && !read(backup).canWrite()) {
                library = new Library(ReadState.PARTIAL, library.replies);
            }
        }
        Snapshot snapshot = new Snapshot(raw, backup, library, lastGood);
        cache.put(owner, snapshot);
        return snapshot;
    }

    private static Object readPreference(SharedPreferences preferences, String key) {
        try {
            return preferences.getString(key, null);
        } catch (ClassCastException e) {
            return INVALID_PREFERENCE;
        }
    }

    private static Library healthy(List<Reply> replies) {
        return new Library(replies.isEmpty() ? ReadState.EMPTY : ReadState.READY, replies);
    }

    private static Library read(Object raw) {
        ArrayList<Reply> replies = new ArrayList<>();
        if (raw == null || "".equals(raw)) {
            return healthy(replies);
        }
        if (!(raw instanceof String)) {
            return new Library(ReadState.UNREADABLE, replies);
        }
        final JSONArray rows;
        try {
            JSONTokener tokenizer = new JSONTokener((String) raw);
            Object root = tokenizer.nextValue();
            if (!(root instanceof JSONArray) || tokenizer.nextClean() != 0) {
                return new Library(ReadState.UNREADABLE, replies);
            }
            rows = (JSONArray) root;
        } catch (JSONException e) {
            return new Library(ReadState.UNREADABLE, replies);
        }
        boolean hasUnknownFields = false;
        for (int i = 0; i < rows.length(); i++) {
            JSONObject row = rows.optJSONObject(i);
            try {
                if (row == null || !(row.opt("id") instanceof Integer || row.opt("id") instanceof Long)
                        || !(row.opt("name") instanceof String) || !(row.opt("command") instanceof String)
                        || !(row.opt("content") instanceof String)) {
                    continue;
                }
                long id = row.getLong("id");
                if (id <= 0 || indexOf(replies, id) >= 0) {
                    continue;
                }
                byte[] payload = Base64.decode(row.getString("content"), Base64.NO_WRAP);
                TLRPC.TL_textWithEntities formatted = decode(payload);
                if (formatted == null) {
                    continue;
                }
                JSONArray words = row.getJSONArray("keywords");
                ArrayList<String> keywords = new ArrayList<>(words.length());
                for (int j = 0; j < words.length(); j++) {
                    Object word = words.get(j);
                    if (!(word instanceof String)) {
                        break;
                    }
                    keywords.add((String) word);
                }
                if (keywords.size() != words.length()) {
                    continue;
                }
                hasUnknownFields |= row.length() != 5;
                replies.add(new Reply(id, row.getString("name"), row.getString("command"),
                        keywords, formatted.text, payload));
            } catch (JSONException | RuntimeException e) {
                // Preserve unreadable rows in the original preference and mark the library read-only.
            }
        }
        // Extra fields can belong to a newer version. They may be safe to display, but
        // the legacy writer cannot round-trip them, so they also make the library read-only.
        return !hasUnknownFields && replies.size() == rows.length()
                ? healthy(replies) : new Library(ReadState.PARTIAL, replies);
    }

    /** Strictly decodes a stored template, or returns null on malformed or invalid entity data. */
    static TLRPC.TL_textWithEntities decode(byte[] payload) {
        SerializedData data = new SerializedData(payload);
        try {
            if (data.readInt32(true) != TLRPC.TL_textWithEntities.constructor) {
                return null;
            }
            final TLRPC.TL_textWithEntities formatted = new TLRPC.TL_textWithEntities();
            formatted.text = data.readString(true);
            // The general TL_textWithEntities decoder clears all bad entities. In local storage,
            // detect that state first so the raw template can be retained for recovery.
            formatted.entities = Vector.deserialize(data, TLRPC.MessageEntity::TLdeserialize, true);
            if (data.remaining() != 0) {
                return null;
            }
            for (TLRPC.MessageEntity entity : formatted.entities) {
                if (entity == null || entity.offset < 0 || entity.offset > formatted.text.length()
                        || entity.length <= 0 || entity.length > formatted.text.length() - entity.offset) {
                    return null;
                }
            }
            return formatted;
        } catch (RuntimeException e) {
            return null;
        } finally {
            data.cleanup();
        }
    }

    private static String key(String text) {
        return trim(text).toLowerCase(Locale.ROOT);
    }

    private static String trim(String text) {
        if (text == null) {
            return "";
        }
        int start = 0;
        int end = text.length();
        while (start < end && isSpace(text.charAt(start))) {
            start++;
        }
        while (end > start && isSpace(text.charAt(end - 1))) {
            end--;
        }
        return text.substring(start, end);
    }

    private static boolean isSpace(char ch) {
        return Character.isWhitespace(ch) || Character.isSpaceChar(ch);
    }

    private static boolean isCommand(String value) {
        if (value.isEmpty()) {
            return false;
        }
        for (int i = 0; i < value.length(); i++) {
            if (value.charAt(i) == '/' || isSpace(value.charAt(i))) {
                return false;
            }
        }
        return true;
    }

    public static final class Match {
        public final int start;
        public final int end;
        public final List<Reply> replies;

        private Match(int start, int end, List<Reply> replies) {
            this.start = start;
            this.end = end;
            this.replies = Collections.unmodifiableList(replies);
        }
    }

    public static final class Reply {
        public final long id;
        public final String name;
        public final String command;
        public final List<String> keywords;
        public final String text;
        private final String nameKey;
        private final String commandKey;
        private final ArrayList<String> keywordKeys;
        private final byte[] payload;

        private Reply(long id, String name, String command, List<String> keywords, String text, byte[] payload) {
            this.id = id;
            this.name = name;
            this.command = command;
            this.keywords = Collections.unmodifiableList(keywords);
            this.text = text;
            this.payload = payload;
            nameKey = key(name);
            commandKey = key(command);
            keywordKeys = new ArrayList<>(keywords.size());
            for (String word : keywords) {
                keywordKeys.add(key(word));
            }
        }

        public CharSequence formattedText(Paint.FontMetricsInt metrics) {
            TLRPC.TL_textWithEntities formatted = decode(payload);
            if (formatted == null) {
                return text;
            }
            ArrayList<TLRPC.TL_messageEntityPre> codeBlocks = new ArrayList<>();
            ArrayList<TLRPC.MessageEntity> entities = new ArrayList<>();
            for (TLRPC.MessageEntity entity : formatted.entities) {
                if (entity instanceof TLRPC.TL_messageEntityPre) {
                    codeBlocks.add((TLRPC.TL_messageEntityPre) entity);
                } else {
                    entities.add(entity);
                }
            }
            CharSequence rich = ChatActivityEnterView.applyMessageEntities(entities, formatted.text, metrics);
            if (codeBlocks.isEmpty()) {
                return rich;
            }
            SpannableStringBuilder editable = new SpannableStringBuilder(rich);
            for (TLRPC.TL_messageEntityPre code : codeBlocks) {
                int start = code.offset;
                int end = start + code.length;
                if (start >= 0 && start < end && end <= editable.length()) {
                    editable.setSpan(new CodeHighlighting.Span(false, 0, null,
                                    code.language == null ? "" : code.language, editable.subSequence(start, end).toString()),
                            start, end, Spanned.SPAN_EXCLUSIVE_EXCLUSIVE);
                }
            }
            return editable;
        }
    }

    private static final class Snapshot {
        final Object raw;
        final Object backup;
        final Library library;
        final List<Reply> lastGood;

        Snapshot(Object raw, Object backup, Library library, List<Reply> lastGood) {
            this.raw = raw;
            this.backup = backup;
            this.library = library;
            this.lastGood = lastGood;
        }
    }
}
