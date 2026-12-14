package org.telegram.messenger;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;
import org.telegram.messenger.WegramPrivateChatProtectionStore.Settings;
import org.telegram.messenger.WegramPrivateChatProtectionStore.Snapshot;
import org.telegram.messenger.WegramPrivateChatProtectionStore.Target;

import java.util.ArrayList;
import java.util.Collections;
import java.util.Iterator;
import java.util.List;

/** Rule text only. The snapshot caller checks the account and format version. */
public final class WegramSyncRules {
    private WegramSyncRules() {}

    private record Rules(String names, String messages, List<String> news) {
        boolean changes(Settings local) {
            return !names.isEmpty() && !names.equals(local.nameRules)
                    || !messages.isEmpty() && !messages.equals(local.messageRules);
        }

        JSONObject encode(boolean protection, boolean following) {
            JSONObject result = new JSONObject();
            try {
                if (protection && !names.isEmpty()) result.put("names", names);
                if (protection && !messages.isEmpty()) result.put("messages", messages);
                if (following && !news.isEmpty()) result.put("news", new JSONArray(news));
                return result;
            } catch (JSONException invalid) {
                return null;
            }
        }
    }

    private static Rules parse(JSONObject json) {
        if (json == null || json.length() > 3) return null;
        for (Iterator<String> i = json.keys(); i.hasNext();) {
            String key = i.next();
            if ("news".equals(key)) {
                if (json.optJSONArray(key) == null) return null;
            } else if (!("names".equals(key) || "messages".equals(key)) || !(json.opt(key) instanceof String)) {
                return null;
            }
        }
        String names = json.optString("names", "");
        String messages = json.optString("messages", "");
        if (!WegramPrivateChatProtectionStore.validSyncRules(names, Target.NAME)
                || !WegramPrivateChatProtectionStore.validSyncRules(messages, Target.MESSAGE)) return null;
        JSONArray array = json.optJSONArray("news");
        List<String> words = new ArrayList<>();
        if (array != null) {
            if (array.length() > WegramNewsFollowing.MAX_WORDS) return null;
            for (int i = 0; i < array.length(); i++) {
                if (!(array.opt(i) instanceof String word)) return null;
                words.add(word);
            }
            if (!words.equals(WegramNewsFollowing.normalizeWords(words))) return null;
        }
        return new Rules(names, messages, Collections.unmodifiableList(words));
    }

    public static boolean validate(JSONObject json) {
        return parse(json) != null;
    }

    public static boolean hasProtection(JSONObject json) {
        return json != null && (!json.optString("names", "").isEmpty() || !json.optString("messages", "").isEmpty());
    }

    public static boolean hasNews(JSONObject json) {
        return json != null && json.optJSONArray("news") != null && json.optJSONArray("news").length() > 0;
    }

    public static JSONObject selected(JSONObject json, boolean includeProtection, boolean includeNews) {
        Rules rules = parse(json);
        return rules == null ? null : rules.encode(includeProtection, includeNews);
    }

    private static boolean matches(LocalAccountSession login, Snapshot snapshot) {
        return snapshot != null && login.owner() == snapshot.owner && login.generation() == snapshot.session
                && login.isCurrent();
    }

    public static void exportRules(int account, long owner, long session, Utilities.Callback<JSONObject> done) {
        exportRules(account, owner, session, true, true, done);
    }

    public static void exportRules(int account, long owner, long session, boolean protection, boolean news,
                                   Utilities.Callback<JSONObject> done) {
        LocalAccountSession login = new LocalAccountSession(account, owner, session);
        if (!login.isCurrent()) {
            AndroidUtilities.runOnUIThread(() -> done.run(null));
            return;
        }
        if (!protection) {
            exportNews(login, "", "", news, done);
            return;
        }
        WegramPrivateChatProtectionStore.read(account, snapshot -> {
            if (!matches(login, snapshot)) {
                done.run(null);
                return;
            }
            exportNews(login, portableRules(snapshot.settings.nameRules), portableRules(snapshot.settings.messageRules), news, done);
        });
    }

    private static String portableRules(String source) {
        // Match the rule compiler's line separators and empty-line semantics. Keep real rules verbatim.
        return source.replace('\u2028', '\n').replace('\u2029', '\n').trim().isEmpty() ? "" : source;
    }

    private static void exportNews(LocalAccountSession login, String names, String messages, boolean news,
                                   Utilities.Callback<JSONObject> done) {
        Utilities.Callback<List<String>> finish = words -> done.run(words == null || !login.isCurrent()
                ? null : new Rules(names, messages, words).encode(true, news));
        if (news) WegramNewsFollowing.readWords(login.account(), login.owner(), login.generation(), finish);
        else AndroidUtilities.runOnUIThread(() -> finish.run(Collections.emptyList()));
    }

    /** Conservative when the policy has not yet been loaded. Use checkProtectionOff for a cold cache. */
    public static boolean needsProtectionOff(int account, JSONObject json) {
        if (!hasProtection(json)) return false;
        Snapshot snapshot = WegramPrivateChatProtectionStore.cached(account);
        Rules rules = parse(json);
        return snapshot == null || rules == null || snapshot.settings.enabled && rules.changes(snapshot.settings);
    }

    public static void checkProtectionOff(int account, long owner, long session, JSONObject json,
                                          Utilities.Callback<Boolean> done) {
        LocalAccountSession login = new LocalAccountSession(account, owner, session);
        Rules rules = parse(json);
        if (rules == null || !login.isCurrent() || !hasProtection(json)) {
            AndroidUtilities.runOnUIThread(() -> done.run(rules != null && login.isCurrent() ? Boolean.FALSE : null));
            return;
        }
        WegramPrivateChatProtectionStore.read(account, snapshot -> {
            if (!matches(login, snapshot)) done.run(null);
            else done.run(snapshot.settings.enabled && rules.changes(snapshot.settings));
        });
    }

    /** Replace nonempty lists only. Each store validates its own previous version at commit time. */
    public static void restore(int account, long owner, long session, JSONObject json, Utilities.Callback<Boolean> done) {
        LocalAccountSession login = new LocalAccountSession(account, owner, session);
        Rules rules = parse(json);
        if (rules == null || !login.isCurrent()) {
            AndroidUtilities.runOnUIThread(() -> done.run(false));
            return;
        }
        if (!hasProtection(json)) {
            restoreNews(login, rules, done);
            return;
        }
        WegramPrivateChatProtectionStore.read(account, snapshot -> {
            if (!matches(login, snapshot)) {
                done.run(false);
                return;
            }
            Settings old = snapshot.settings;
            if (!rules.changes(old)) {
                restoreNews(login, rules, done);
                return;
            }
            if (old.enabled) {
                done.run(false);
                return;
            }
            Settings next = new Settings(false, old.action, old.dangerConsent,
                    rules.names.isEmpty() ? old.nameRules : rules.names,
                    rules.messages.isEmpty() ? old.messageRules : rules.messages, old.allowlist);
            WegramPrivateChatProtectionStore.save(account, owner, session, snapshot.revision, next, result -> {
                if (result.error != null || !matches(login, result.snapshot)) done.run(false);
                else restoreNews(login, rules, done);
            });
        });
    }

    private static void restoreNews(LocalAccountSession login, Rules rules, Utilities.Callback<Boolean> done) {
        if (rules.news.isEmpty()) {
            AndroidUtilities.runOnUIThread(() -> done.run(login.isCurrent()));
            return;
        }
        WegramNewsFollowing.readWords(login.account(), login.owner(), login.generation(), words -> {
            if (words == null || !login.isCurrent()) done.run(false);
            else if (words.equals(rules.news)) done.run(true);
            else WegramNewsFollowing.setWords(login.account(), login.owner(), login.generation(), words, rules.news,
                    result -> done.run(login.isCurrent() && result == WegramKeywordPersistence.Result.SAVED));
        });
    }
}
