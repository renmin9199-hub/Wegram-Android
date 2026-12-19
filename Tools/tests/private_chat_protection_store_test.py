#!/usr/bin/env python3
"""Runs the actual private-chat-protection preferences store with host-side Android stubs."""

import argparse
import json
import os
from pathlib import Path
import re
import xml.etree.ElementTree as ET
import shutil
import subprocess
import tempfile


STUBS = {
    "android/content/SharedPreferences.java": """
package android.content;
import java.util.ArrayDeque;
import java.util.HashMap;
import java.util.Map;

public final class SharedPreferences {
    public enum Write { OK, FAIL, FAIL_AFTER_DISK, THROW }

    private final Map<String, String> values = new HashMap<>();
    private final Map<String, String> durable = new HashMap<>();
    private final ArrayDeque<Write> writes = new ArrayDeque<>();
    public boolean failNextEdit, failNextBoolean;
    public Runnable duringNextCommit;
    public int commits;

    public String getString(String key, String fallback) { return values.getOrDefault(key, fallback); }
    public boolean getBoolean(String key, boolean fallback) {
        return Boolean.parseBoolean(values.getOrDefault(key, Boolean.toString(fallback)));
    }
    public String durableString(String key) { return durable.get(key); }
    public void writes(Write... outcomes) { for (Write outcome : outcomes) writes.addLast(outcome); }
    public Editor edit() {
        if (failNextEdit) {
            failNextEdit = false;
            throw new IllegalStateException("editor creation failed");
        }
        return new Editor();
    }

    public final class Editor {
        private final Map<String, String> changes = new HashMap<>();
        public Editor putString(String key, String value) { changes.put(key, value); return this; }
        public Editor putBoolean(String key, boolean value) {
            if (failNextBoolean) {
                failNextBoolean = false;
                throw new IllegalStateException("editor mutation failed");
            }
            return putString(key, Boolean.toString(value));
        }
        public Editor remove(String key) { return putString(key, null); }
        public boolean commit() {
            commits++;
            for (var entry : changes.entrySet()) {
                if (entry.getValue() == null) values.remove(entry.getKey());
                else values.put(entry.getKey(), entry.getValue());
            }
            Runnable hook = duringNextCommit;
            duringNextCommit = null;
            if (hook != null) hook.run();
            Write outcome = writes.isEmpty() ? Write.OK : writes.removeFirst();
            if (outcome == Write.THROW) throw new IllegalStateException("commit failed after memory write");
            if (outcome == Write.OK || outcome == Write.FAIL_AFTER_DISK) {
                durable.clear();
                durable.putAll(values);
            }
            return outcome == Write.OK;
        }
    }
}
""",
    "android/os/Build.java": """
package android.os;
public final class Build { public static final class VERSION { public static final int SDK_INT = 23; } }
""",
    "android/os/SystemClock.java": """
package android.os;
public final class SystemClock { public static long elapsedRealtimeNanos() { return 1L; } }
""",
    "android/icu/text/Normalizer2.java": """
package android.icu.text;
public final class Normalizer2 {
    public static Normalizer2 getNFKCCasefoldInstance() { throw new AssertionError("API 23 fixture"); }
    public String normalize(CharSequence value) { throw new AssertionError("API 23 fixture"); }
}
""",
    "org/json/JSONException.java": """
package org.json;
public class JSONException extends Exception { public JSONException(String message) { super(message); } }
""",
    "org/json/JSONObject.java": """
package org.json;
import com.google.gson.*;

public final class JSONObject {
    final JsonObject data;
    public JSONObject() { this(new JsonObject()); }
    public JSONObject(String input) throws JSONException { this(JsonParser.parseString(input).getAsJsonObject()); }
    JSONObject(JsonObject data) { this.data = data; }
    public java.util.Iterator<String> keys() { return data.keySet().iterator(); }
    public int length() { return data.size(); }
    public Object opt(String key) { return JSONArray.convert(data.get(key)); }
    public String optString(String key, String fallback) { return opt(key) instanceof String s ? s : fallback; }
    public boolean optBoolean(String key, boolean fallback) { return data.has(key) ? getBoolean(key) : fallback; }
    public JSONArray optJSONArray(String key) {
        return data.has(key) && data.get(key).isJsonArray() ? getJSONArray(key) : null;
    }
    public JSONObject put(String key, String value) throws JSONException { data.addProperty(key, value); return this; }
    public JSONObject put(String key, long value) throws JSONException { data.addProperty(key, value); return this; }
    public JSONObject put(String key, boolean value) throws JSONException { data.addProperty(key, value); return this; }
    public JSONObject put(String key, JSONArray value) throws JSONException { data.add(key, value.data); return this; }
    public long getLong(String key) { return data.get(key).getAsLong(); }
    public long optLong(String key) { return data.has(key) ? getLong(key) : 0L; }
    public int getInt(String key) { return data.get(key).getAsInt(); }
    public String getString(String key) { return data.get(key).getAsString(); }
    public boolean getBoolean(String key) { return data.get(key).getAsBoolean(); }
    public JSONArray getJSONArray(String key) { return new JSONArray(data.getAsJsonArray(key)); }
    @Override public String toString() { return data.toString(); }
}
""",
    "org/json/JSONArray.java": """
package org.json;
import com.google.gson.*;

public final class JSONArray {
    final JsonArray data;
    public JSONArray() { this(new JsonArray()); }
    public JSONArray(String input) throws JSONException { this(JsonParser.parseString(input).getAsJsonArray()); }
    JSONArray(JsonArray data) { this.data = data; }
    public JSONArray(java.util.Collection<String> values) { this(); values.forEach(data::add); }
    public Object opt(int index) { return convert(data.get(index)); }
    static Object convert(JsonElement value) {
        return value != null && value.isJsonPrimitive() && value.getAsJsonPrimitive().isString()
            ? value.getAsString() : value;
    }
    public JSONArray put(JSONObject value) { data.add(value.data); return this; }
    public JSONArray put(long value) { data.add(value); return this; }
    public int length() { return data.size(); }
    public long getLong(int index) { return data.get(index).getAsLong(); }
    public JSONObject getJSONObject(int index) { return new JSONObject(data.get(index).getAsJsonObject()); }
}
""",
    "org/telegram/tgnet/ConnectionsManager.java": """
package org.telegram.tgnet;
public final class ConnectionsManager {
    public static int sleeping = -1;
    public static ConnectionsManager getInstanceIfCreated(int account) {
        return account == sleeping ? null : new ConnectionsManager();
    }
    public static int now = (int) (System.currentTimeMillis() / 1000L);
    public int getCurrentTime() { return now; }
}
""",
    "org/telegram/messenger/ProtectionStoreStubs.java": """
package org.telegram.messenger;
import android.content.SharedPreferences;
import java.util.HashMap;
import java.util.Map;

final class UserConfig {
    static final int MAX_ACCOUNT_COUNT = 30;
    static final UserConfig[] accounts = new UserConfig[MAX_ACCOUNT_COUNT];
    final long owner, session;
    UserConfig(long owner, long session) { this.owner = owner; this.session = session; }
    static boolean isAccountActivated(int account) { return accounts[account] != null; }
    static UserConfig getInstance(int account) { return accounts[account]; }
    long getClientUserId() { return owner; }
    String loginToken = java.util.UUID.randomUUID().toString();
    String getNotificationSessionId() { return loginToken; }
    long getLocalDataSession(long requestedOwner) { return requestedOwner == owner ? session : 0L; }
}

final class WegramLocal {
    private static final Map<Long, SharedPreferences> data = new HashMap<>();
    static SharedPreferences settings(String section, long owner) {
        return data.computeIfAbsent(owner, ignored -> new SharedPreferences());
    }
}

final class Utilities {
    interface Callback<T> { void run(T value); }
    static final Queue globalQueue = new Queue();
    static final class Queue { void postRunnable(Runnable run) { run.run(); } }
}

final class AndroidUtilities { static void runOnUIThread(Runnable run) { run.run(); } }

final class NotificationCenter {
    static final int wegramPrivateChatProtectionHistoryChanged = 1;
    static NotificationCenter getInstance(int account) { return new NotificationCenter(); }
    void postNotificationName(int id) {}
}

final class WegramPrivateChatProtection {
    static int changes, retirements;
    static void onPolicyChanged(int account) { changes++; }
    static void onMassAccountRetired(int account) { retirements++; }
}
""",
}


HARNESS = r"""
package org.telegram.messenger;

import static org.telegram.messenger.WegramPrivateChatProtectionStore.*;
import android.content.SharedPreferences;
import android.content.SharedPreferences.Write;
import java.util.Collections;
import java.util.List;
import java.util.Set;
import org.telegram.messenger.WegramPrivateChatProtectionStore.Error;
import org.telegram.tgnet.ConnectionsManager;

public final class ProtectionStoreHarness {
    private static final long OWNER = 1001L;
    private static final long OTHER_OWNER = 1029L;
    private static final long PEER = 78001L;
    private static final int NOW = (int) (System.currentTimeMillis() / 1000L);
    private static Match rule;
    private static long revision;
    private static int checks;

    private static void check(boolean condition, String context) {
        if (!condition) throw new AssertionError(context);
        checks++;
    }

    private static HistoryEntry entry(int message, Status status, long attempt) {
        return new HistoryEntry(PEER, message, NOW, "Legacy Partner", "example_user",
                Action.DELETE_MESSAGES, rule, status, attempt);
    }

    private static boolean reserve(int slot, long owner, long session, long version, HistoryEntry entry) {
        boolean[] accepted = new boolean[1];
        begin(slot, owner, session, version, entry, success -> accepted[0] = success);
        return accepted[0];
    }

    private static Snapshot reload(int slot, long owner, long session) {
        invalidate(slot);
        return readForProcessing(slot, owner, session);
    }

    private static SaveResult saveWords(Snapshot previous, String names, String messages) {
        SaveResult[] result = new SaveResult[1];
        Settings old = previous.settings;
        save(0, previous.owner, previous.session, previous.revision,
                new Settings(old.enabled, old.action, old.dangerConsent, names, messages, old.allowlist),
                value -> result[0] = value);
        return result[0];
    }

    private static void checkRollback(Snapshot previous, String policy, SharedPreferences prefs, String context) {
        check(cached(0) == previous && policy.equals(prefs.getString("policy", null)), context + " preserves live policy");
        check(policy.equals(prefs.durableString("policy")), context + " confirms durable rollback");
    }

    private static Snapshot keywordWrites(Snapshot original) {
        SharedPreferences prefs = WegramLocal.settings(SECTION, original.owner);
        String previousPolicy = prefs.durableString("policy");
        int changes = WegramPrivateChatProtection.changes;

        prefs.failNextEdit = true;
        int commits = prefs.commits;
        check(saveWords(original, "replacement", "").error == Error.STORAGE, "editor creation failure");
        check(prefs.commits == commits, "editor creation failure performs no write");
        checkRollback(original, previousPolicy, prefs, "editor creation failure");

        prefs.failNextBoolean = true;
        check(saveWords(original, "word\naddition", "").error == Error.STORAGE, "editor mutation failure");
        checkRollback(original, previousPolicy, prefs, "editor mutation failure");

        prefs.writes(Write.THROW, Write.OK);
        check(saveWords(original, "word\naddition", "").error == Error.STORAGE, "exception after memory commit");
        checkRollback(original, previousPolicy, prefs, "exception after memory commit");

        prefs.writes(Write.FAIL_AFTER_DISK, Write.OK);
        check(saveWords(original, "", "").error == Error.STORAGE, "failed clear with possible disk write");
        checkRollback(original, previousPolicy, prefs, "failed clear");

        prefs.writes(Write.FAIL_AFTER_DISK, Write.FAIL);
        check(saveWords(original, "replacement", "message").error == Error.STORAGE_UNKNOWN,
                "unconfirmed rollback is not reported as unchanged");
        check(cached(0) == original && cached(0).match("word", "", "") != null
                && cached(0).match("replacement", "", "message") == null, "unknown result keeps prior matches active");
        check(!previousPolicy.equals(prefs.durableString("policy")), "fixture models unknown durable result");
        check(WegramPrivateChatProtection.changes == changes, "failed saves never wake matching with tentative rules");

        SaveResult retry = saveWords(original, "replacement", "message");
        check(retry.error == null && retry.snapshot.revision == original.revision + 1, "retry confirms a single policy revision");
        check(WegramPrivateChatProtection.changes == changes + 1, "only confirmed retry wakes matching");
        Snapshot updated = reload(0, original.owner, original.session);
        check(updated.match("replacement", "", "") != null && updated.match("word", "", "") == null
                && updated.match("", "", "message") != null, "retry activates both confirmed word lists after reload");
        check(updated.history.equals(original.history), "keyword writes preserve the history view");
        return updated;
    }

    private static List<String> parseKeywords(String input, boolean regex, List<String> existing) {
        int maxWordLength = regex ? MAX_RULE_LENGTH : 256;
        return WegramKeywordInput.parse(input, regex, existing, false, MAX_RULES,
                WegramKeywordInput.maxInputLength(MAX_RULES, maxWordLength));
    }

    private static void keywordInput() {
        List<String> empty = List.of();
        check(parseKeywords("  Alpha  ，， BETA, beta\r\n　中文　\n,,", false, empty)
                .equals(List.of("Alpha", "BETA", "中文")), "shared separators, whitespace and folded news duplicates");
        check(parseKeywords("Foo， ＦＯＯ, f-o-o, /Foo/, /foo/, /Foo/", true, empty)
                .equals(List.of("Foo", "/Foo/", "/foo/")), "anti-spam literal folding keeps regex case sensitivity");
        check(parseKeywords(" /go{1,2},x/， /[/,]/, /https:\\/\\/example.com\\/a,b/ \n next", true, empty)
                .equals(List.of("/go{1,2},x/", "/[/,]/", "/https:\\/\\/example.com\\/a,b/", "next")),
                "commas in regex body, character class, repetition, and escaped slash");
        check(parseKeywords("/broken[,regex/,other\nnext", true, empty)
                .equals(List.of("/broken[,regex/,other", "next")), "malformed regex remains a single invalid rule for the store");
        check(parseKeywords("/literal,phrase/", false, empty).equals(List.of("/literal", "phrase/")),
                "only anti-spam enables regex token detection");
        check(parseKeywords("comma\\,literal，汉\\，字, \\server\\folder", false, empty)
                .equals(List.of("comma,literal", "汉，字", "\\server\\folder")), "literal commas and backslashes");

        List<String> legacy = List.of("hello, world", "你好，世界", "one\\,two", "three\\\\，four",
                "\\\\network\\path", "embedded\u2028separator", "embedded\u2029paragraph", "　spaced word　");
        check(parseKeywords(WegramKeywordInput.formatForEditing(legacy, false), false, legacy).equals(legacy),
                "legacy news words with commas, backslashes, Unicode separators and spaces round-trip");
        List<String> legacyProtection = List.of("legacy, literal", "/slash/,group/", "/foo\\/,bar/");
        check(parseKeywords(WegramKeywordInput.formatForEditing(legacyProtection, true), true, legacyProtection)
                .equals(legacyProtection), "legacy anti-spam literals and regexes round-trip without reinterpreting comma");

        List<String> prior = List.of("one", "One", "TWO");
        check(WegramKeywordInput.parse("One， two, THREE, three", false, prior, true, 4, 100)
                .equals(List.of("one", "One", "TWO", "THREE")),
                "addition preserves prior contents and skips duplicates");
        check(parseKeywords("　，， ,\r\n", true, empty).isEmpty(), "empty normalized batch");
        check(WegramKeywordInput.parse("ＦＯＯ, F-o-o\nBAR, bar, /new{1,2}/, tail\nanother", true,
                List.of("foo"), true, 2, 100).equals(List.of("foo", "BAR", "/new{1,2}/")),
                "append stops at the first unique overflow, after deduplicating old and new words");
        check(WegramKeywordInput.parse("Alpha\nALPHA，beta\nthird, tail", false, empty, false, 2, 100)
                .equals(List.of("Alpha", "beta", "third")), "edit stops at the first unique overflow across lines");

        String escapedLegacyWord = "\\".repeat(255) + ",";
        List<String> largeLegacy = new java.util.ArrayList<>();
        for (int index = 0; index < 100; index++) {
            largeLegacy.add(String.format(java.util.Locale.ROOT, "%02d", index) + escapedLegacyWord.substring(2));
        }
        String encodedLegacy = WegramKeywordInput.formatForEditing(largeLegacy, false);
        int newsInputLength = WegramKeywordInput.maxInputLength(MAX_RULES, 256);
        check(encodedLegacy.length() <= newsInputLength && parseKeywords(encodedLegacy, false, largeLegacy).equals(largeLegacy),
                "all saved keywords with worst-case escaping can still be edited");
        check(WegramKeywordInput.parse(encodedLegacy, false, largeLegacy, false, MAX_RULES, encodedLegacy.length())
                .equals(largeLegacy), "parser accepts the exact input length limit");
        check(WegramKeywordInput.parse(encodedLegacy, false, largeLegacy, false, MAX_RULES, encodedLegacy.length() - 1) == null,
                "direct parser calls reject oversized input before tokenization");

        long owner = 1028L;
        UserConfig.accounts[28] = new UserConfig(owner, 499L);
        Snapshot current = reload(28, owner, 499L);
        List<String> valid = parseKeywords("ordinary, /go{1,2},x/", true, empty);
        save(28, owner, 499L, current.revision,
                new Settings(true, Action.DELETE_MESSAGES, false, String.join("\n", valid), "keepmessage", Set.of(7L)),
                result -> check(result.error == null && result.snapshot.match("goo,x", "", "") != null
                        && result.snapshot.match("ordinary_name", "", "") != null, "edited regex and plain term match through production store"));
        current = cached(28);
        saveKeywordRules(28, owner, 499L, current.revision, Target.NAME, "ordinary\n/[broken,regex/",
                result -> check(result.error == Error.INVALID_PATTERN && result.line == 2 && result.nameRule
                        && cached(28).match("goo,x", "", "") != null,
                        "invalid regex identifies the name keyword and preserves the prior matcher"));
        saveKeywordRules(28, owner, 499L, current.revision, Target.MESSAGE, "keepmessage\n🔥",
                result -> check(result.error == Error.INVALID_LITERAL && result.line == 2 && !result.nameRule
                        && cached(28).match("", "", "keepmessage") != null,
                        "invalid ordinary emoji keyword receives distinct validation and preserves the other field"));
        invalidate(28);
        saveKeywordRules(28, owner, 499L, current.revision, Target.NAME, "updated", result ->
                check(result.error == null && result.snapshot.settings.nameRules.equals("updated")
                        && result.snapshot.settings.messageRules.equals("keepmessage")
                        && result.snapshot.settings.allowlist.equals(Set.of(7L)) && result.snapshot.settings.enabled,
                        "cold-cache keyword save reloads persisted settings and merges the chosen list"));
        saveKeywordRules(28, owner, 499L, current.revision, Target.NAME, "stale", result ->
                check(result.error == Error.STALE && result.snapshot.settings.nameRules.equals("updated"),
                        "actual revision conflict preserves the new verified policy"));
    }

    private static Snapshot massPolicy(Snapshot prior, boolean enabled, boolean detect, Action action, boolean consent) {
        Settings draft = new Settings(enabled, action, action != Action.DELETE_MESSAGES,
                prior.settings.nameRules, prior.settings.messageRules, prior.settings.allowlist, detect, consent);
        save(27, prior.owner, prior.session, prior.revision, draft, result -> check(result.error == null, "mass policy save"));
        return cached(27);
    }

    private static HistoryEntry massEntry(long peer, int id, Action action, Match match, Status status, long attempt) {
        return new HistoryEntry(peer, id, NOW, "Test", "", action, match, status, attempt);
    }

    private static void massRules() throws Exception {
        final int slot = 27;
        final long owner = 101027L;
        UserConfig.accounts[slot] = new UserConfig(owner, 801);
        SharedPreferences prefs = WegramLocal.settings(SECTION, owner);
        org.json.JSONObject legacy = new org.json.JSONObject().put("enabled", true).put("enabled_at", NOW - 7200)
                .put("action", "DELETE_CHAT").put("danger_consent", true).put("revision", 7)
                .put("name_rules", "").put("message_rules", "").put("allowlist", new org.json.JSONArray().put(43L));
        prefs.edit().putString("policy", legacy.toString()).commit();
        check(activationForCapture(slot, owner, 801) == 0, "legacy empty rules stay off at cold start");
        Snapshot original = reload(slot, owner, 801);
        check(!original.hasRules() && !original.settings.massSpamDetectionEnabled, "missing opt-in defaults to off");

        int changed = WegramPrivateChatProtection.changes;
        ConnectionsManager.now = NOW;
        Snapshot on = massPolicy(original, true, true, Action.DELETE_CHAT, false);
        check(WegramPrivateChatProtection.changes == changed + 1, "activation notifies the engine");
        check(on.hasRules() && on.massSpamActive() && on.match("", "", "hello") == null, "no keyword required");
        check(on.massSpamEnabledAt == NOW && on.enabledAt == NOW - 7200 && on.massSpamGeneration > 0,
                "enabling mass detection starts a separate evidence window");
        check(on.massSpamAction() == Action.DELETE_MESSAGES && on.settings.action == Action.DELETE_CHAT,
                "manual consent does not authorize retrospective chat deletion");
        check(on.settings.allowlist.equals(Set.of(43L)), "preserve allowlist");
        int retired = WegramPrivateChatProtection.retirements;
        invalidate(slot);
        check(WegramPrivateChatProtection.retirements == retired + 1, "retirement reaches the engine");
        check(activationForCapture(slot, owner, 801) == on.enabledAt && cached(slot) == null, "cold mass-only gate");
        check(activationForCapture(slot, owner + 1, 801) == 0, "capture gate checks owner");
        String loginToken = UserConfig.accounts[slot].loginToken;
        UserConfig.accounts[slot] = new UserConfig(owner, 802);
        UserConfig.accounts[slot].loginToken = loginToken;
        ConnectionsManager.now = NOW + 60;
        Snapshot cold = reload(slot, owner, 802);
        check(cold.massSpamActive() && cold.massSpamEnabledAt == NOW && cold.massSpamGeneration == on.massSpamGeneration,
                "process restart keeps activation for the same login");

        Match joint = Match.massSpam(true, true);
        HistoryEntry dangerous = massEntry(PEER, 9, Action.DELETE_CHAT, joint, Status.PENDING, 110);
        check(!reserve(slot, owner, 802, cold.revision, dangerous), "unconfirmed chat deletion rejected");
        check(!reserve(slot, owner, 802, cold.revision, massEntry(43, 1, Action.DELETE_MESSAGES, joint,
                Status.PENDING, 111)), "mass allowlisted sender rejected");
        HistoryEntry fallback = massEntry(PEER, 9, Action.DELETE_MESSAGES, joint, Status.PENDING, 112);
        check(reserve(slot, owner, 802, cold.revision, fallback), "message-only fallback accepted");
        Snapshot pending = reload(slot, owner, 802);
        check(pending.receipt(PEER, 9).attemptId == 112 && pending.receipt(PEER + 1, 9) == null,
                "receipt keyed by sender and message across reload");
        check(!reserve(slot, owner, 802, pending.revision, fallback), "no pending retry");
        record(slot, owner, 802, massEntry(PEER, 9, Action.DELETE_MESSAGES, joint, Status.FAILED, 112));
        Snapshot approved = massPolicy(cached(slot), true, true, Action.DELETE_CHAT, true);
        check(approved.massSpamAction() == Action.DELETE_CHAT && approved.massSpamGeneration == on.massSpamGeneration,
                "explicit mass consent without resetting activation");
        check(reserve(slot, owner, 802, approved.revision, dangerous), "failed reservation can retry");
        record(slot, owner, 802, massEntry(PEER, 9, Action.DELETE_CHAT, joint, Status.SUCCESS, 110));
        check(cached(slot).receipt(PEER, 9).status == Status.SUCCESS && !reserve(slot, owner, 802, approved.revision, dangerous),
                "confirmed deletion never repeated");
        for (int i = 0; i < 4; i++) {
            Match reason = Match.massSpam((i & 1) != 0, (i & 2) != 0);
            check(reserve(slot, owner, 802, approved.revision, massEntry(PEER, 20 + i, Action.DELETE_MESSAGES,
                    reason, Status.PENDING, 120 + i)), "approved action may still be downgraded");
            record(slot, owner, 802, massEntry(PEER, 20 + i, Action.DELETE_MESSAGES, reason, Status.PARTIAL, 120 + i));
            HistoryEntry row = reload(slot, owner, 802).receipt(PEER, 20 + i);
            check(row.status == Status.PARTIAL && row.match.isMassSpam() && row.match.massSpamReason == reason.massSpamReason
                    && row.match.rule.isEmpty() && row.action == Action.DELETE_MESSAGES, "only reason and actual action persisted");
        }
        check(reserve(slot, owner, 802, approved.revision, massEntry(PEER, 25, Action.DELETE_CHAT, joint,
                Status.PENDING, 125)), "initially eligible for whole chat");
        record(slot, owner, 802, massEntry(PEER, 25, Action.DELETE_MESSAGES, joint, Status.PENDING, 125));
        check(reload(slot, owner, 802).receipt(PEER, 25).action == Action.DELETE_MESSAGES,
                "post-reservation downgrade preserved even for an unconfirmed reply");
        record(slot, owner, 802, massEntry(PEER, 25, Action.DELETE_CHAT, joint, Status.SUCCESS, 125));
        check(cached(slot).receipt(PEER, 25).action == Action.DELETE_MESSAGES,
                "late completion cannot upgrade action");
        saveKeywordRules(slot, owner, 802, approved.revision, Target.MESSAGE, "manual", result ->
                check(result.error == null, "add keyword while mass active"));
        Snapshot manual = reload(slot, owner, 802);
        check(manual.massSpamAction() == Action.DELETE_CHAT && manual.massSpamGeneration == approved.massSpamGeneration,
                "keyword edit keeps scoped approval and activation");
        Snapshot off = massPolicy(manual, true, false, Action.DELETE_CHAT, false);
        check(off.hasRules() && !off.massSpamActive() && off.massSpamEnabledAt == 0 && off.massSpamGeneration == 0
                && off.match("", "", "manual") != null && off.settings.dangerConsent, "disabling mass keeps manual protection");
        check(!reserve(slot, owner, 802, off.revision, massEntry(PEER, 31, Action.DELETE_MESSAGES, joint, Status.PENDING, 130)),
                "disabled detection rejects all mass actions even with manual keywords");
        Snapshot again = massPolicy(off, true, true, Action.BLOCK_AND_DELETE_CHAT, false);
        check(again.massSpamEnabledAt == NOW + 60 && again.massSpamGeneration > approved.massSpamGeneration
                && again.massSpamAction() == Action.DELETE_MESSAGES, "fresh activation and new action need consent");
        Snapshot stopped = massPolicy(again, false, true, Action.BLOCK_AND_DELETE_CHAT, true);
        invalidate(slot);
        check(activationForCapture(slot, owner, 802) == 0 && !stopped.massSpamActive() && stopped.massSpamGeneration == 0,
                "master switch retires detection");
        WegramSyncRules.restore(slot, owner, 802, new org.json.JSONObject().put("messages", "restored"),
                ok -> check(ok, "restore manual words while protection off"));
        check(cached(slot).settings.massSpamDetectionEnabled && cached(slot).settings.messageRules.equals("restored")
                && !cached(slot).massSpamActive(), "restore never imports or erases local opt-in");
        Snapshot resumed = massPolicy(cached(slot), true, true, Action.BLOCK_AND_DELETE_CHAT, true);
        check(resumed.massSpamGeneration > again.massSpamGeneration && resumed.massSpamEnabledAt == again.massSpamEnabledAt,
                "same-second master restart uses a different generation");
        check(reload(slot, owner, 802).massSpamAction() == Action.BLOCK_AND_DELETE_CHAT, "scoped approval persists");
        ConnectionsManager.now = NOW + 120;
        UserConfig.accounts[slot] = new UserConfig(owner, 803);
        ConnectionsManager.sleeping = slot;
        Snapshot sleeping = reload(slot, owner, 803);
        check(sleeping != null && !sleeping.massSpamActive() && cached(slot) == null,
                "dormant login cannot contribute with another session or prevent other enrollments");
        ConnectionsManager.sleeping = -1;
        Snapshot relogin = readForProcessing(slot, owner, 803);
        check(relogin.massSpamGeneration > resumed.massSpamGeneration && relogin.massSpamEnabledAt == NOW + 120
                && relogin.massSpamAction() == Action.DELETE_MESSAGES, "new login gets a fresh window without hazardous consent");
        check(readForProcessing(slot, owner, 802) == null, "new login rejects old session");
        org.json.JSONArray fullLedger = new org.json.JSONArray();
        for (int i = 1; i <= MAX_HISTORY; i++) {
            fullLedger.put(new org.json.JSONObject().put("user_id", PEER).put("message_id", i).put("date", NOW)
                    .put("display_name", "").put("username", "").put("action", "DELETE_MESSAGES")
                    .put("status", "PENDING").put("visible", true).put("attempt_id", i)
                    .put("mass_spam_reason", "JOINT_TARGET").put("mass_spam_generation", relogin.massSpamGeneration));
        }
        prefs.edit().putString("receipts", new org.json.JSONObject().put("items", fullLedger)
                .put("stats_day", 0).put("today_successes", 0).toString()).commit();
        Snapshot full = reload(slot, owner, 803);
        check(full != null && full.history.size() == MAX_HISTORY, "seed full pending ledger");
        HistoryEntry next = massEntry(PEER, MAX_HISTORY + 1, Action.DELETE_MESSAGES, joint, Status.PENDING, 4512);
        check(!reserve(slot, owner, 803, full.revision, next), "full pending ledger fails closed");
        record(slot, owner, 803, massEntry(PEER, 13, Action.DELETE_MESSAGES, joint, Status.SUCCESS, 13));
        check(reserve(slot, owner, 803, full.revision, next), "terminal receipt can be evicted first");
        check(reload(slot, owner, 803).receipt(PEER, MAX_HISTORY).status == Status.PENDING,
                "active pending receipt survives ledger pressure");
        Snapshot retiredWindow = massPolicy(cached(slot), true, false, Action.DELETE_MESSAGES, false);
        Snapshot freshWindow = massPolicy(retiredWindow, true, true, Action.DELETE_MESSAGES, false);
        check(reserve(slot, owner, 803, freshWindow.revision, massEntry(PEER, MAX_HISTORY + 2, Action.DELETE_MESSAGES,
                joint, Status.PENDING, 4513)), "retired pending windows cannot block a new one");
        UserConfig.accounts[slot] = new UserConfig(owner + 1, 804);
        Snapshot other = reload(slot, owner + 1, 804);
        check(!other.massSpamActive() && !other.settings.massSpamDetectionEnabled && other.receipt(PEER, 9) == null,
                "slot reuse does not leak setting or receipts");
        ConnectionsManager.now = NOW;
    }

    public static void main(String[] args) throws Exception {
        keywordInput();
        massRules();
        UserConfig.accounts[0] = new UserConfig(OWNER, 100L);
        UserConfig.accounts[29] = new UserConfig(OTHER_OWNER, 500L);
        WegramLocal.settings(SECTION, OWNER).edit().putString("receipts", args[0].replace("TIMESTAMP", String.valueOf(NOW))).commit();
        Snapshot older = reload(0, OWNER, 100L);
        check(older != null && older.history.size() == 2 && older.todaySuccessCount() == 1, "legacy array and daily stats");
        check(older.wasHandledSuccessfully(PEER, 1) && !older.blocksAttempt(PEER, 2), "legacy success and failed retry");
        check(reload(29, OTHER_OWNER, 500L).history.isEmpty(), "legacy history stays with owner");
        save(0, OWNER, 100L, older.revision,
                new Settings(true, Action.DELETE_MESSAGES, false, "word", "", Collections.emptySet()),
                result -> {
                    check(result.error == null, "policy save");
                    rule = result.snapshot.match("W o r d", "", "");
                    revision = result.snapshot.revision;
                });
        check(rule != null, "match from stored policy");
        check(!reserve(0, OWNER, 100L, revision, entry(1, Status.PENDING, 50L)), "legacy success cannot repeat");
        check(reserve(0, OWNER, 100L, revision, entry(2, Status.PENDING, 51L)), "legacy failure can retry");
        check(!reserve(0, OWNER, 100L, revision, entry(2, Status.PENDING, 52L)), "concurrent reservation rejected");
        record(0, OWNER, 100L, entry(2, Status.SUCCESS, 50L));
        record(29, OTHER_OWNER, 500L, entry(2, Status.SUCCESS, 51L));
        check(cached(0).todaySuccessCount() == 1, "stale attempt and wrong account cannot complete");
        record(0, OWNER, 100L, entry(2, Status.SUCCESS, 51L));
        record(0, OWNER, 100L, entry(2, Status.SUCCESS, 51L));
        check(reload(0, OWNER, 100L).todaySuccessCount() == 2, "terminal completion counted once across reload");

        for (int message = 3; message <= 505; message++) {
            check(reserve(0, OWNER, 100L, revision, entry(message, Status.PENDING, message)), "reserve " + message);
            record(0, OWNER, 100L, entry(message, Status.SUCCESS, message));
        }
        Snapshot full = reload(0, OWNER, 100L);
        check(full.history.size() == MAX_HISTORY && full.history.get(0).messageId == 505, "most recent 500 receipts");
        check(full.todaySuccessCount() == 505, "daily total persists after eviction");

        check(reserve(0, OWNER, 100L, revision, entry(506, Status.PENDING, 506L)), "pending before clear");
        clearHistory(0, OWNER, 100L, done -> check(done, "history clear persisted"));
        record(0, OWNER, 100L, entry(506, Status.SUCCESS, 506L));
        Snapshot cleared = reload(0, OWNER, 100L);
        check(cleared.history.isEmpty() && cleared.todaySuccessCount() == 0, "clear removes visible entries and count");
        check(cleared.blocksAttempt(PEER, 506), "clear preserves dedupe on already submitted requests");
        check(!WegramLocal.settings(SECTION, OWNER).getString("receipts", "").contains("Legacy Partner"),
                "clear scrubs stored names");
        check(reload(29, OTHER_OWNER, 500L).todaySuccessCount() == 0, "daily stats stay with owner");
        Snapshot updated = keywordWrites(cleared);
        SharedPreferences prefs = WegramLocal.settings(SECTION, OWNER);
        String confirmed = prefs.durableString("policy");
        prefs.duringNextCommit = () -> {
            invalidate(28);
            check(activationForCapture(28, 1028L, 499L) > 0, "cold capture for another owner continues during commit");
            UserConfig.accounts[0] = new UserConfig(OWNER, 101L);
            invalidate(0);
            check(activationForCapture(0, OWNER, 101L) == updated.enabledAt,
                    "fresh login reads confirmed capture policy before the interrupted clear rolls back");
        };
        check(saveWords(updated, "", "").error == Error.STALE, "retired login cannot clear a new session's words");
        check(confirmed.equals(prefs.durableString("policy")), "same-owner retirement restores the durable policy");
        Snapshot relogged = reload(0, OWNER, 101L);
        check(relogged.match("replacement", "", "") != null, "same-owner cold reload keeps the confirmed words");

        prefs.duringNextCommit = () -> {
            UserConfig.accounts[0] = new UserConfig(OTHER_OWNER, 501L);
            invalidate(0);
        };
        check(saveWords(relogged, "stale", "").error == Error.STALE, "retired login cannot publish committed work");
        check(confirmed.equals(prefs.durableString("policy")), "session retirement during write restores old owner's policy");
        check(!reserve(0, OWNER, 100L, revision, entry(507, Status.PENDING, 507L)), "retired login cannot reserve");
        Snapshot newOwner = reload(0, OTHER_OWNER, 501L);
        check(newOwner.history.isEmpty() && newOwner.settings.nameRules.isEmpty()
                && newOwner.settings.messageRules.isEmpty(), "reused slot does not expose previous account");
        System.out.println("PASS " + checks + " protection-store assertions");
    }
}
"""


def check_mass_ui(main):
    source = (main / "java/org/telegram/ui/WegramPrivateChatProtectionActivity.java").read_text(encoding="utf-8")
    settings = source.split("private void fillSettings(", 1)[1].split("private void fillAllowlist(", 1)[0]
    assert re.findall(r"WegramSettingsRows\.toggle\((\w+),", settings) == ["ENABLE", "MASS_SPAM"]
    assert settings.index("action(MESSAGE_RULES,") < settings.index("toggle(MASS_SPAM,") < settings.index("action(ACTION,")
    assert settings.count("action(ACTION,") == 1
    expected = set(re.findall(r"R\.string\.(WgProtection\w+)", source))
    for locale in ("values", "values-zh", "values-zh-rCN", "values-zh-rTW"):
        resource = ET.parse(main / "res" / locale / "wegram_private_chat_protection.xml")
        labels = {item.attrib["name"]: item.text for item in resource.findall("string")}
        assert all(labels.get(key) for key in expected), locale
        if locale in ("values-zh", "values-zh-rCN"):
            assert labels["WgProtectionMassSpam"] == "群发广告识别"
        if locale == "values":
            assert labels["WgProtectionMassSpam"] == "Mass Spam Detection"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--jdk", type=Path, required=True)
    parser.add_argument("--gson", type=Path, required=True)
    parser.add_argument("--re2j", type=Path, required=True)
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[2]
    messenger = root / "TMessagesProj/src/main/java/org/telegram/messenger"
    check_mass_ui(root / "TMessagesProj/src/main")
    store = messenger / "WegramPrivateChatProtectionStore.java"
    persistence = messenger / "WegramKeywordPersistence.java"
    keyword_input = messenger / "WegramKeywordInput.java"
    news = (messenger / "WegramNewsFollowing.java").read_text(encoding="utf-8")
    normalization = news[news.index("static String fold("):news.index("private static Rules rules(")]
    limits = news[news.index("public static final int MAX_WORDS"):news.index("private static final int RETENTION_SECONDS")]
    rules_fixture = Path(__file__).with_name("WegramSyncRulesFixture.java.in").read_text(encoding="utf-8")
    legacy_entry = {
        "user_id": 78001, "date": 0, "display_name": "Legacy Partner", "username": "example_user",
        "action": "DELETE_MESSAGES", "visible": True, "target": "NAME", "line": 1,
        "regex": False, "rule": "word",
    }
    legacy = json.dumps([
        dict(legacy_entry, message_id=1, status="SUCCESS"),
        dict(legacy_entry, message_id=2, status="FAILED"),
    ]).replace('"date": 0', '"date": TIMESTAMP')
    with tempfile.TemporaryDirectory(prefix="wg-protection-", dir=root) as folder:
        classes = Path(folder)
        sources = []
        for filename, content in {**STUBS,
            "org/telegram/messenger/ProtectionStoreHarness.java": HARNESS,
            "org/telegram/messenger/WegramSyncRulesFixture.java": rules_fixture.replace("// NORMALIZE", limits + normalization),
            "org/telegram/messenger/FileLog.java": "package org.telegram.messenger; public class FileLog {public static void e(Exception e){}}",
            "org/telegram/tgnet/TLObject.java": "package org.telegram.tgnet; public class TLObject {}",
            "org/telegram/tgnet/TLRPC.java": """package org.telegram.tgnet; public class TLRPC {
                public static class BotApp { public long id; } public static class User { public long id; } }""",
            "androidx/annotation/Nullable.java": "package androidx.annotation; public @interface Nullable {}",
            "android/net/Uri.java": """package android.net; public class Uri {
                public static Uri parse(String s){return new Uri();} public String getQueryParameter(String name){return null;} }""",
            "android/text/TextUtils.java": """package android.text; public class TextUtils {
                public static boolean isEmpty(String s){ return s == null || s.isEmpty(); }
                public static boolean equals(String a,String b){ return java.util.Objects.equals(a,b); } }""",
            "org/telegram/ui/bots/BotWebViewAttachedSheet.java": """package org.telegram.ui.bots;
                public class BotWebViewAttachedSheet {public @interface WebViewType {}}""",
        }.items():
            file = classes / filename
            file.parent.mkdir(parents=True, exist_ok=True)
            file.write_text(content, encoding="utf-8")
            sources.append(file)
        jdk = args.jdk.resolve()
        gson, re2j = classes / "gson.jar", classes / "re2j.jar"
        shutil.copyfile(args.gson, gson)
        shutil.copyfile(args.re2j, re2j)
        classpath = os.pathsep.join(map(str, (classes, gson, re2j)))
        compiled = subprocess.run([jdk / "bin/javac", "-encoding", "UTF-8", "-cp", classpath, "-d", classes,
                                   store, persistence, keyword_input, messenger / "LocalAccountSession.java",
                                   messenger / "WegramSyncRules.java", messenger.parent / "ui/bots/WebViewRequestProps.java",
                                   *sources], capture_output=True)
        if compiled.returncode:
            raise SystemExit(compiled.stderr.decode(errors="replace"))
        subprocess.run([jdk / "bin/java", "-cp", classpath,
                        "org.telegram.messenger.ProtectionStoreHarness", legacy], check=True)
        subprocess.run([jdk / "bin/java", "-cp", classpath,
                        "org.telegram.messenger.WegramSyncRulesFixture"], check=True)


if __name__ == "__main__":
    main()
