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
import org.telegram.tgnet.SerializedData;
import org.telegram.tgnet.TLRPC;
import org.telegram.ui.Components.ChatActivityEnterView;
import org.telegram.utils.code.highlight.CodeHighlighting;

import java.util.ArrayList;
import java.util.Collections;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.UUID;

/** Local templates keyed by the Telegram user ID, independent of the login slot. */
public final class QuickReplyStore {
    private static final String SECTION = "quick_replies";
    private static final String REPLIES = "replies";
    private static final LruCache<Long, Snapshot> cache = new LruCache<>(UserConfig.MAX_ACCOUNT_COUNT);

    private QuickReplyStore() {
    }

    public static long owner(int account) {
        if (account < 0 || account >= UserConfig.MAX_ACCOUNT_COUNT) {
            return 0;
        }
        return UserConfig.getInstance(account).getClientUserId();
    }

    public static synchronized List<Reply> list(int account, long owner) {
        if (owner <= 0 || owner != owner(account)) {
            return Collections.emptyList();
        }
        String raw = WegramLocal.settings(SECTION, owner).getString(REPLIES, "");
        Snapshot snapshot = cache.get(owner);
        if (snapshot == null || !snapshot.raw.equals(raw)) {
            snapshot = new Snapshot(raw, read(raw));
            cache.put(owner, snapshot);
        }
        return snapshot.replies;
    }

    public static synchronized boolean save(int account, long owner, long id, String name,
            String command, String keywords, CharSequence content) {
        if (owner <= 0 || owner != owner(account) || content == null) {
            return false;
        }
        name = trim(name);
        command = trim(command);
        if (command.startsWith("//")) {
            command = trim(command.substring(2));
        }
        if (name.isEmpty() || !isCommand(command)
                || id < 0 || trim(content.toString()).isEmpty()) {
            return false;
        }

        List<Reply> current = list(account, owner);
        int position = indexOf(current, id);
        if (id != 0 && position < 0) {
            return false;
        }
        if (id == 0) {
            do {
                id = UUID.randomUUID().getMostSignificantBits() & Long.MAX_VALUE;
            } while (id == 0 || indexOf(current, id) >= 0);
        }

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
        Reply reply = new Reply(id, name, command, new ArrayList<>(words), formatted.text, payload);
        ArrayList<Reply> updated = new ArrayList<>(current);
        if (position >= 0) {
            updated.set(position, reply);
        } else {
            updated.add(reply);
        }
        return persist(account, owner, updated);
    }

    public static synchronized boolean delete(int account, long owner, long id) {
        ArrayList<Reply> updated = new ArrayList<>(list(account, owner));
        int position = indexOf(updated, id);
        if (position < 0) {
            return false;
        }
        updated.remove(position);
        return persist(account, owner, updated);
    }

    public static synchronized boolean reorder(int account, long owner, List<Long> ids) {
        List<Reply> current = list(account, owner);
        if (owner <= 0 || owner != owner(account) || ids.size() != current.size()) {
            return false;
        }
        LinkedHashMap<Long, Reply> remaining = new LinkedHashMap<>();
        for (Reply reply : current) {
            remaining.put(reply.id, reply);
        }
        ArrayList<Reply> updated = new ArrayList<>(ids.size());
        for (Long id : ids) {
            Reply reply = remaining.remove(id);
            if (reply == null) {
                return false;
            }
            updated.add(reply);
        }
        return persist(account, owner, updated);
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

    private static boolean persist(int account, long owner, List<Reply> replies) {
        if (owner <= 0 || owner != owner(account)) {
            return false;
        }
        try {
            JSONArray rows = new JSONArray();
            for (Reply reply : replies) {
                rows.put(new JSONObject().put("id", reply.id).put("name", reply.name)
                        .put("command", reply.command).put("keywords", new JSONArray(reply.keywords))
                        .put("content", Base64.encodeToString(reply.payload, Base64.NO_WRAP)));
            }
            String raw = rows.toString();
            SharedPreferences preferences = WegramLocal.settings(SECTION, owner);
            preferences.edit().putString(REPLIES, raw).apply();
            cache.put(owner, new Snapshot(raw, replies));
            return true;
        } catch (JSONException e) {
            FileLog.e(e);
            return false;
        }
    }

    private static List<Reply> read(String raw) {
        ArrayList<Reply> replies = new ArrayList<>();
        if (raw.isEmpty()) {
            return replies;
        }
        JSONArray rows;
        try {
            rows = new JSONArray(raw);
        } catch (JSONException e) {
            FileLog.e(e);
            return replies;
        }
        for (int i = 0; i < rows.length(); i++) {
            JSONObject row = rows.optJSONObject(i);
            if (row == null) {
                continue;
            }
            try {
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
                    keywords.add(words.getString(j));
                }
                replies.add(new Reply(id, row.getString("name"), row.getString("command"),
                        keywords, formatted.text, payload));
            } catch (JSONException | RuntimeException e) {
                FileLog.e(e);
            }
        }
        return replies;
    }

    private static TLRPC.TL_textWithEntities decode(byte[] payload) {
        SerializedData data = new SerializedData(payload);
        try {
            return TLRPC.TL_textWithEntities.TLdeserialize(data, data.readInt32(true), true);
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
        final String raw;
        final List<Reply> replies;

        Snapshot(String raw, List<Reply> replies) {
            this.raw = raw;
            this.replies = Collections.unmodifiableList(replies);
        }
    }
}
