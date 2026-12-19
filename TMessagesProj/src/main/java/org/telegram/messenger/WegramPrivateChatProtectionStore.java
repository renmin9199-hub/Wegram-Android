package org.telegram.messenger;

import android.content.SharedPreferences;
import android.os.Build;
import android.os.SystemClock;

import com.google.re2j.Pattern;
import com.google.re2j.PatternSyntaxException;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;
import org.telegram.tgnet.ConnectionsManager;

import java.text.Normalizer;
import java.util.ArrayList;
import java.util.Arrays;
import java.util.Calendar;
import java.util.Collections;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Set;
import java.util.concurrent.atomic.AtomicReferenceArray;

/** Per-owner local rules and bounded metadata for private chat protection. */
public final class WegramPrivateChatProtectionStore {
    public static final String SECTION = "private_chat_protection";
    public static final int MAX_RULES = 100;
    public static final int MAX_RULE_SOURCE_LENGTH = 32768;
    public static final int MAX_REGEX_LENGTH = 256;
    public static final int MAX_RULE_LENGTH = MAX_REGEX_LENGTH + 2;
    public static final int MAX_HISTORY = 500;
    private static final int MAX_ALLOWLIST = 2000;
    private static final int MAX_MATCH_TEXT_LENGTH = 16384;
    private static final long MATCH_BUDGET_NS = 20_000_000L;
    private static final String POLICY = "policy";
    private static final String RECEIPTS = "receipts";
    private static final AtomicReferenceArray<Snapshot> cache = new AtomicReferenceArray<>(UserConfig.MAX_ACCOUNT_COUNT);
    private static final AtomicReferenceArray<Login> warmRequests = new AtomicReferenceArray<>(UserConfig.MAX_ACCOUNT_COUNT);
    private record CaptureGate(long owner, long session, String policy, int enabledAt) {}
    private static final AtomicReferenceArray<CaptureGate> captureGates = new AtomicReferenceArray<>(UserConfig.MAX_ACCOUNT_COUNT);
    private static final WegramKeywordPersistence.ReadFence<Snapshot> policyWrite = new WegramKeywordPersistence.ReadFence<>();

    public enum Action { DELETE_MESSAGES, DELETE_CHAT, BLOCK_AND_DELETE_CHAT }
    public enum Target { NAME, MESSAGE }
    public enum MassSpamReason { TEXT, TARGET, JOINT_TEXT, JOINT_TARGET }
    public enum Status { PENDING, FAILED, SUCCESS, PARTIAL }
    public enum Error { STALE, STORAGE, STORAGE_UNKNOWN, TOO_MANY_RULES, TOO_LONG, INVALID_PATTERN, INVALID_LITERAL, CONSENT_REQUIRED }

    private static final Settings DEFAULT = new Settings(false, Action.DELETE_MESSAGES,
            false, "", "", Collections.emptySet());

    private WegramPrivateChatProtectionStore() {}

    public static final class Settings {
        public final boolean enabled;
        public final Action action;
        public final boolean dangerConsent;
        public final boolean massSpamDetectionEnabled;
        public final boolean massSpamDangerConsent;
        public final String nameRules;
        public final String messageRules;
        public final Set<Long> allowlist;

        public Settings(boolean enabled, Action action, boolean dangerConsent,
                String nameRules, String messageRules, Set<Long> allowlist) {
            this(enabled, action, dangerConsent, nameRules, messageRules, allowlist, false, false);
        }

        public Settings(boolean enabled, Action action, boolean dangerConsent,
                String nameRules, String messageRules, Set<Long> allowlist,
                boolean massSpamDetectionEnabled, boolean massSpamDangerConsent) {
            this.enabled = enabled;
            this.massSpamDetectionEnabled = massSpamDetectionEnabled;
            this.massSpamDangerConsent = massSpamDetectionEnabled && enabled && dangerConsent
                    && action != Action.DELETE_MESSAGES && massSpamDangerConsent;
            this.action = action;
            this.dangerConsent = dangerConsent;
            this.nameRules = nameRules == null ? "" : nameRules;
            this.messageRules = messageRules == null ? "" : messageRules;
            this.allowlist = allowlist == null ? Collections.emptySet()
                    : Collections.unmodifiableSet(new LinkedHashSet<>(allowlist));
        }

        Settings withRules(String names, String messages) {
            return new Settings(enabled, action, dangerConsent, names, messages, allowlist,
                    massSpamDetectionEnabled, massSpamDangerConsent);
        }
    }

    public static final class Match {
        public final Target target;
        public final int line;
        public final boolean regex;
        public final String rule;
        public final MassSpamReason massSpamReason;

        private Match(Target target, int line, boolean regex, String rule) {
            this(target, line, regex, rule, null);
        }

        private Match(Target target, int line, boolean regex, String rule, MassSpamReason reason) {
            massSpamReason = reason;
            this.target = target;
            this.line = line;
            this.regex = regex;
            this.rule = rule;
        }

        public static Match massSpam(boolean target, boolean joint) {
            MassSpamReason reason = joint
                    ? (target ? MassSpamReason.JOINT_TARGET : MassSpamReason.JOINT_TEXT)
                    : (target ? MassSpamReason.TARGET : MassSpamReason.TEXT);
            return new Match(Target.MESSAGE, 0, false, "", reason);
        }

        public boolean isMassSpam() {
            return massSpamReason != null;
        }
    }

    public static final class HistoryEntry {
        public final long userId;
        public final int messageId;
        public final int date;
        public final String displayName;
        public final String username;
        public final Action action;
        public final Match match;
        public final Status status;
        private final boolean visible;
        final long attemptId;
        private final long massSpamGeneration;

        public HistoryEntry(long userId, int messageId, int date, String displayName, String username,
                Action action, Match match, Status status, long attemptId) {
            this(userId, messageId, date, displayName, username, action, match, status, true, attemptId, 0);
        }

        private HistoryEntry(long userId, int messageId, int date, String displayName, String username,
                Action action, Match match, Status status, boolean visible, long attemptId, long massSpamGeneration) {
            this.userId = userId;
            this.messageId = messageId;
            this.date = date;
            this.displayName = bounded(displayName, 160);
            this.username = bounded(username, 64);
            this.action = action;
            this.match = match;
            this.status = status;
            this.visible = visible;
            this.attemptId = attemptId;
            this.massSpamGeneration = massSpamGeneration;
        }

        private HistoryEntry withState(Action action, Status status, int date, long generation) {
            return new HistoryEntry(userId, messageId, date, displayName, username, action, match, status, visible, attemptId, generation);
        }

        private HistoryEntry hide() {
            return new HistoryEntry(userId, messageId, date, "", "", action,
                    match.isMassSpam() ? match : new Match(match.target, match.line, match.regex, ""),
                    status, false, attemptId, massSpamGeneration);
        }
    }

    // The login token survives process restarts. A new login or either switch being
    // turned off retires this generation, even if the server clock is in the same second.
    private record MassActivation(int enabledAt, long generation, String loginToken) {}

    public static final class Snapshot {
        public final long owner;
        public final long session;
        public final long revision;
        public final int enabledAt;
        public final int massSpamEnabledAt;
        public final long massSpamGeneration;
        private final MassActivation massActivation;
        public final Settings settings;
        public final List<HistoryEntry> history;
        private final List<HistoryEntry> receipts;
        private final int statsDay;
        private final long todaySuccesses;
        private final List<Rule> names;
        private final List<Rule> messages;

        private Snapshot(Login login, long revision, int enabledAt, MassActivation activation, Settings settings, List<Rule> names,
                List<Rule> messages, List<HistoryEntry> receipts, int statsDay, long todaySuccesses) {
            owner = login.owner;
            session = login.session;
            this.revision = revision;
            this.enabledAt = enabledAt;
            massActivation = activation;
            massSpamEnabledAt = activation == null ? 0 : activation.enabledAt;
            massSpamGeneration = activation == null ? 0 : activation.generation;
            this.settings = settings;
            this.names = names;
            this.messages = messages;
            this.statsDay = statsDay;
            this.todaySuccesses = todaySuccesses;
            this.receipts = Collections.unmodifiableList(new ArrayList<>(receipts));
            ArrayList<HistoryEntry> visible = new ArrayList<>();
            for (HistoryEntry entry : receipts) {
                if (entry.visible) visible.add(entry);
            }
            history = Collections.unmodifiableList(visible);
        }

        public long todaySuccessCount() {
            return statsDay == dayAt(System.currentTimeMillis()) ? todaySuccesses : 0;
        }

        public HistoryEntry receipt(long userId, int messageId) {
            int index = receiptIndex(userId, messageId);
            return index < 0 ? null : receipts.get(index);
        }

        boolean blocksAttempt(long userId, int messageId) {
            HistoryEntry entry = receipt(userId, messageId);
            return entry != null && entry.status != Status.FAILED;
        }

        boolean wasHandledSuccessfully(long userId, int messageId) {
            HistoryEntry entry = receipt(userId, messageId);
            return entry != null && entry.status == Status.SUCCESS;
        }

        public boolean hasRules() {
            return !names.isEmpty() || !messages.isEmpty() || massSpamActive();
        }

        public boolean massSpamActive() {
            return settings.enabled && settings.massSpamDetectionEnabled && massActivation != null;
        }

        public Action massSpamAction() {
            return massSpamActive() && settings.massSpamDangerConsent ? settings.action : Action.DELETE_MESSAGES;
        }

        private boolean allowsAction(HistoryEntry entry) {
            if (!entry.match.isMassSpam()) return entry.action == settings.action;
            return massSpamActive() && (entry.action == Action.DELETE_MESSAGES || entry.action == massSpamAction());
        }

        private int receiptIndex(long userId, int messageId) {
            for (int i = 0; i < receipts.size(); i++) {
                HistoryEntry history = receipts.get(i);
                if (history.userId == userId && history.messageId == messageId) return i;
            }
            return -1;
        }

        public Match match(String displayName, String username, String messageText) {
            return match(displayName, username, messageText, Collections.emptyList());
        }

        public Match match(String displayName, String username, String messageText, List<String> urls) {
            final long deadline = SystemClock.elapsedRealtimeNanos() + MATCH_BUDGET_NS;
            if (!names.isEmpty()) {
                Match matched = matchFields(names, Arrays.asList(new MatchField(displayName), new MatchField(username)), deadline);
                if (matched != null) return matched;
            }
            if (messages.isEmpty() || budgetExpired(deadline)) return null;
            ArrayList<MatchField> fields = new ArrayList<>();
            fields.add(new MatchField(messageText));
            if (urls != null) {
                for (int i = 0; i < urls.size() && i < MAX_RULES; i++) {
                    fields.add(new MatchField(urls.get(i)));
                }
            }
            return matchFields(messages, fields, deadline);
        }

        private Snapshot withReceipts(Login login, List<HistoryEntry> entries, int day, long successes) {
            return new Snapshot(login, revision, enabledAt, massActivation, settings, names, messages, entries, day, successes);
        }
    }

    public static final class SaveResult {
        public final Snapshot snapshot;
        public final Error error;
        public final int line;
        public final boolean nameRule;

        private SaveResult(Snapshot snapshot, Error error, int line, boolean nameRule) {
            this.snapshot = snapshot;
            this.error = error;
            this.line = line;
            this.nameRule = nameRule;
        }
    }

    private static final class Login {
        final int account;
        final long owner;
        final long session;

        Login(int account, long owner, long session) {
            this.account = account;
            this.owner = owner;
            this.session = session;
        }

        boolean current() {
            return session != 0 && UserConfig.isAccountActivated(account)
                    && UserConfig.getInstance(account).getLocalDataSession(owner) == session;
        }

        boolean matches(Snapshot snapshot) {
            return snapshot != null && snapshot.owner == owner && snapshot.session == session;
        }
    }

    private static Login login(int account) {
        if (!UserConfig.isAccountActivated(account)) return null;
        UserConfig config = UserConfig.getInstance(account);
        long owner = config.getClientUserId();
        long session = config.getLocalDataSession(owner);
        return owner > 0 && session != 0 ? new Login(account, owner, session) : null;
    }

    public static Snapshot cached(int account) {
        if (account < 0 || account >= UserConfig.MAX_ACCOUNT_COUNT) return null;
        Snapshot snapshot = cache.get(account);
        if (snapshot != null && !new Login(account, snapshot.owner, snapshot.session).current()) {
            cache.compareAndSet(account, snapshot, null);
            return null;
        }
        return snapshot;
    }

    public static void invalidate(int account) {
        captureGates.set(account, null);
        cache.set(account, null);
        warmRequests.set(account, null);
        WegramPrivateChatProtection.onMassAccountRetired(account);
    }

    public static void warm(int account) {
        if (cached(account) != null) return;
        Login login = login(account);
        if (login == null || !warmRequests.compareAndSet(account, null, login)) return;
        Utilities.globalQueue.postRunnable(() -> {
            try {
                if (warmRequests.get(account) == login) load(login);
            } finally {
                warmRequests.compareAndSet(account, login, null);
            }
        });
    }

    /** Reads only the capture gate on the storage queue, before the native message transaction. */
    static int activationForCapture(int account, long owner, long session) {
        Login login = new Login(account, owner, session);
        if (!login.current()) return 0;
        Snapshot snapshot = cached(account);
        if (login.matches(snapshot)) {
            return snapshot.settings.enabled && snapshot.hasRules() ? snapshot.enabledAt : 0;
        }
        try (var fence = policyWrite.acquire(owner)) {
            for (int attempt = 0; attempt < 2 && login.current(); attempt++) {
                WegramKeywordPersistence.ReadFence.Stamp<Snapshot> stamp = fence.current();
                Snapshot previous = stamp.previous();
                if (previous != null) {
                    return login.current() && previous.settings.enabled && previous.hasRules() ? previous.enabledAt : 0;
                }
                String value = WegramLocal.settings(SECTION, owner).getString(POLICY, null);
                if (stamp != fence.current()) continue;
                if (value == null) return 0;
                // SharedPreferences reuses its immutable String until the policy changes.
                // Keep this check inside the write fence, including for background accounts.
                CaptureGate gate = captureGates.get(account);
                if (gate != null && gate.owner == owner && gate.session == session && gate.policy == value) {
                    return login.current() ? gate.enabledAt : 0;
                }
                JSONObject policy = new JSONObject(value);
                int enabledAt = policy.getBoolean("enabled")
                        && (policy.optBoolean("massSpamDetectionEnabled", false)
                            || !policy.getString("name_rules").trim().isEmpty() || !policy.getString("message_rules").trim().isEmpty())
                        ? policy.getInt("enabled_at") : 0;
                if (!login.current()) return 0;
                if (stamp != fence.current()) continue;
                captureGates.set(account, new CaptureGate(owner, session, value, enabledAt));
                return enabledAt;
            }
            return -1;
        } catch (JSONException | RuntimeException e) {
            return -1;
        }
    }

    static Snapshot readForProcessing(int account, long owner, long session) {
        return session == 0 ? null : load(new Login(account, owner, session));
    }

    public static void read(int account, Utilities.Callback<Snapshot> callback) {
        Login login = login(account);
        Utilities.globalQueue.postRunnable(() -> {
            Snapshot snapshot = login == null ? null : load(login);
            AndroidUtilities.runOnUIThread(() -> callback.run(login != null && login.current() ? snapshot : null));
        });
    }

    public static void save(int account, long owner, long session, long revision, Settings draft,
            Utilities.Callback<SaveResult> callback) {
        Login login = new Login(account, owner, session);
        Utilities.globalQueue.postRunnable(() -> completePolicySave(login, writePolicy(login, load(login), revision, draft), callback));
    }

    public static void saveKeywordRules(int account, long owner, long session, long revision,
            Target target, String source, Utilities.Callback<SaveResult> callback) {
        Login login = new Login(account, owner, session);
        Utilities.globalQueue.postRunnable(() -> {
            Snapshot old = load(login);
            if (old == null || old.revision != revision) {
                completePolicySave(login, error(old, old == null && login.current() ? Error.STORAGE : Error.STALE), callback);
                return;
            }
            Settings prior = old.settings;
            Settings draft = prior.withRules(target == Target.NAME ? source : prior.nameRules,
                    target == Target.MESSAGE ? source : prior.messageRules);
            completePolicySave(login, writePolicy(login, old, revision, draft), callback);
        });
    }

    private static void completePolicySave(Login login, SaveResult result, Utilities.Callback<SaveResult> callback) {
        AndroidUtilities.runOnUIThread(() -> callback.run(login.current() ? result : error(null, Error.STALE)));
        if (result.error == null && login.current()) {
            WegramPrivateChatProtection.onPolicyChanged(login.account);
        }
    }

    private static SaveResult writePolicy(Login login, Snapshot old, long revision, Settings draft) {
        if (old == null || old.revision != revision) return error(old, Error.STALE);
        if (draft == null || draft.action == null) return error(old, Error.STORAGE);
        if (draft.enabled && draft.action != Action.DELETE_MESSAGES && !draft.dangerConsent) {
            return error(old, Error.CONSENT_REQUIRED);
        }
        if (!validAllowlist(draft.allowlist)) return error(old, Error.TOO_LONG);
        try {
            List<Rule> names = compile(draft.nameRules, Target.NAME);
            List<Rule> messages = compile(draft.messageRules, Target.MESSAGE);
            int enabledAt = 0;
            MassActivation activation = null;
            if (draft.enabled) {
                ConnectionsManager clock = ConnectionsManager.getInstanceIfCreated(login.account);
                int now = clock == null ? 0 : clock.getCurrentTime();
                enabledAt = old.settings.enabled ? old.enabledAt : now;
                if (enabledAt <= 0) return error(old, Error.STORAGE);
                if (draft.massSpamDetectionEnabled) {
                    activation = old.massActivation;
                    if (activation == null) {
                        if (now <= 0 || !login.current()) return error(old, Error.STORAGE);
                        activation = new MassActivation(now, revision + 1,
                                UserConfig.getInstance(login.account).getNotificationSessionId());
                    }
                }
            }
            Snapshot next = new Snapshot(login, revision + 1, enabledAt, activation, draft, names, messages, old.receipts,
                    old.statsDay, old.todaySuccesses);
            SharedPreferences preferences = WegramLocal.settings(SECTION, login.owner);
            String previousPolicy = preferences.getString(POLICY, null);
            SharedPreferences.Editor restore = preferences.edit();
            if (previousPolicy == null) restore.remove(POLICY);
            else restore.putString(POLICY, previousPolicy);
            SharedPreferences.Editor editor = preferences.edit().putString(POLICY, encodePolicy(next));
            try (var fence = policyWrite.acquire(login.owner)) {
                fence.begin(old);
                try {
                    WegramKeywordPersistence.Result result = WegramKeywordPersistence.save(preferences, editor, restore, login::current);
                    switch (result) {
                        case STALE: return error(old, Error.STALE);
                        case FAILED: return error(old, Error.STORAGE);
                        case UNKNOWN: return error(old, Error.STORAGE_UNKNOWN);
                        case SAVED: break;
                    }
                    if (!publish(login, next)) return error(old, Error.STALE);
                    return new SaveResult(next, null, 0, false);
                } finally {
                    fence.end();
                }
            }
        } catch (InvalidRule bad) {
            return new SaveResult(old, bad.error, bad.line, bad.target == Target.NAME);
        } catch (JSONException | RuntimeException error) {
            return error(old, Error.STORAGE);
        }
    }

    private static SaveResult error(Snapshot snapshot, Error error) {
        return new SaveResult(snapshot, error, 0, false);
    }

    private static boolean validAllowlist(Set<Long> allowlist) {
        if (allowlist.size() > MAX_ALLOWLIST) return false;
        for (Long id : allowlist) {
            if (id == null || id <= 0) return false;
        }
        return true;
    }

    /** Reserves the message once before an action can create network or local effects. */
    public static void begin(int account, long owner, long session, long revision, HistoryEntry entry,
            Utilities.Callback<Boolean> callback) {
        Login login = new Login(account, owner, session);
        Utilities.globalQueue.postRunnable(() -> {
            boolean stored = reserve(login, revision, entry);
            AndroidUtilities.runOnUIThread(() -> callback.run(stored && login.current()));
        });
    }

    private static boolean reserve(Login login, long revision, HistoryEntry entry) {
        Snapshot snapshot = load(login);
        if (snapshot == null || snapshot.revision != revision || !snapshot.settings.enabled
                || entry == null || entry.userId <= 0 || entry.userId == login.owner || entry.messageId <= 0
                || entry.date <= 0 || snapshot.settings.allowlist.contains(entry.userId)
                || entry.match == null || !snapshot.allowsAction(entry) || entry.status != Status.PENDING
                || snapshot.blocksAttempt(entry.userId, entry.messageId)) {
            return false;
        }
        ArrayList<HistoryEntry> entries = new ArrayList<>(snapshot.receipts);
        int oldIndex = snapshot.receiptIndex(entry.userId, entry.messageId);
        if (oldIndex >= 0) entries.remove(oldIndex);
        if (entries.size() >= MAX_HISTORY) {
            // An outstanding automatic request must be reconciled before it may be sent again.
            int index = entries.size() - 1;
            while (index >= 0 && snapshot.massSpamActive() && entries.get(index).status == Status.PENDING
                    && entries.get(index).massSpamGeneration == snapshot.massSpamGeneration) {
                index--;
            }
            if (index < 0) return false;
            entries.remove(index);
        }
        entries.add(0, entry.match.isMassSpam()
                ? entry.withState(entry.action, entry.status, entry.date, snapshot.massSpamGeneration) : entry);
        return storeReceipts(login, snapshot, entries, snapshot.statsDay, snapshot.todaySuccesses);
    }

    public static void record(int account, long owner, long session, HistoryEntry entry) {
        if (entry == null || entry.status == null) return;
        if (entry.status == Status.PENDING && (entry.match == null || !entry.match.isMassSpam()
                || entry.action != Action.DELETE_MESSAGES)) return;
        Login login = new Login(account, owner, session);
        Utilities.globalQueue.postRunnable(() -> {
            Snapshot snapshot = load(login);
            if (snapshot == null) return;
            int index = snapshot.receiptIndex(entry.userId, entry.messageId);
            if (index < 0) return;
            HistoryEntry previous = snapshot.receipts.get(index);
            if (previous.status != Status.PENDING || previous.attemptId != entry.attemptId) return;
            // A final check can find unrelated messages or a draft after reservation.
            // Record the safer action, never upgrade the original authorization.
            boolean downgrade = previous.match.isMassSpam() && entry.match != null
                    && previous.match.massSpamReason == entry.match.massSpamReason
                    && previous.action != Action.DELETE_MESSAGES && entry.action == Action.DELETE_MESSAGES;
            if (entry.status == Status.PENDING && !downgrade) return;
            ArrayList<HistoryEntry> entries = new ArrayList<>(snapshot.receipts);
            HistoryEntry completed = previous.withState(downgrade ? Action.DELETE_MESSAGES : previous.action,
                    entry.status, entry.date, previous.massSpamGeneration);
            if (entry.status == Status.PENDING) {
                entries.set(index, completed);
                storeReceipts(login, snapshot, entries, snapshot.statsDay, snapshot.todaySuccesses);
                return;
            }
            if (previous.visible) {
                entries.remove(index);
                entries.add(0, completed);
            } else {
                entries.set(index, completed);
            }
            int day = dayAt(entry.date * 1000L);
            long successes = snapshot.statsDay == day ? snapshot.todaySuccesses : 0;
            if (entry.status == Status.SUCCESS && previous.visible) successes++;
            storeReceipts(login, snapshot, entries, day, successes);
        });
    }

    public static void clearHistory(int account, long owner, long session, Utilities.Callback<Boolean> callback) {
        Login login = new Login(account, owner, session);
        Utilities.globalQueue.postRunnable(() -> {
            Snapshot snapshot = load(login);
            boolean stored = false;
            if (snapshot != null) {
                ArrayList<HistoryEntry> entries = new ArrayList<>();
                for (HistoryEntry previous : snapshot.receipts) {
                    entries.add(previous.hide());
                }
                stored = storeReceipts(login, snapshot, entries, dayAt(System.currentTimeMillis()), 0);
            }
            final boolean success = stored;
            AndroidUtilities.runOnUIThread(() -> callback.run(success && login.current()));
        });
    }

    private static boolean storeReceipts(Login login, Snapshot previous, List<HistoryEntry> entries, int day, long successes) {
        try {
            Snapshot next = previous.withReceipts(login, entries, day, successes);
            JSONObject data = new JSONObject().put("items", encodeReceipts(entries))
                    .put("stats_day", day).put("today_successes", successes);
            if (!persist(login, RECEIPTS, data.toString()) || !publish(login, next)) return false;
            AndroidUtilities.runOnUIThread(() -> {
                if (login.current()) {
                    NotificationCenter.getInstance(login.account).postNotificationName(
                            NotificationCenter.wegramPrivateChatProtectionHistoryChanged);
                }
            });
            return true;
        } catch (JSONException | RuntimeException error) {
            return false;
        }
    }

    private static int dayAt(long timeMs) {
        Calendar day = Calendar.getInstance();
        day.setTimeInMillis(timeMs);
        return day.get(Calendar.YEAR) * 1000 + day.get(Calendar.DAY_OF_YEAR);
    }

    private static Snapshot load(Login login) {
        if (!login.current()) return null;
        Snapshot existing = cached(login.account);
        if (login.matches(existing)) return existing;
        try {
            SharedPreferences prefs = WegramLocal.settings(SECTION, login.owner);
            String policy = prefs.getString(POLICY, null);
            String receiptData = prefs.getString(RECEIPTS, null);
            JSONObject ledger = receiptData != null && receiptData.startsWith("{") ? new JSONObject(receiptData) : null;
            List<HistoryEntry> entries = receiptData == null ? Collections.emptyList()
                    : readReceipts(ledger == null ? new JSONArray(receiptData) : ledger.getJSONArray("items"));
            int today = dayAt(System.currentTimeMillis());
            int statsDay = ledger == null ? today : ledger.getInt("stats_day");
            long successes = ledger == null ? 0 : ledger.getLong("today_successes");
            if (ledger == null) {
                for (HistoryEntry entry : entries) {
                    if (entry.visible && entry.status == Status.SUCCESS && dayAt(entry.date * 1000L) == today) successes++;
                }
            }
            Snapshot snapshot = policy == null
                    ? new Snapshot(login, 0, 0, null, DEFAULT, Collections.emptyList(), Collections.emptyList(), entries, statsDay, successes)
                    : readPolicy(login, new JSONObject(policy), entries, statsDay, successes);
            if (snapshot.settings.enabled && snapshot.settings.massSpamDetectionEnabled && !snapshot.massSpamActive()) {
                // A sleeping slot may still be in the index under an old login. Retire its
                // participation without starting the network or caching a stale activation.
                if (ConnectionsManager.getInstanceIfCreated(login.account) == null) {
                    return login.current() ? snapshot : null;
                }
                // The same owner signed in again. Renew before accepting evidence.
                SaveResult renewed = writePolicy(login, snapshot, snapshot.revision, snapshot.settings);
                return renewed.error == null ? renewed.snapshot : null;
            }
            return publish(login, snapshot) ? snapshot : null;
        } catch (JSONException | InvalidRule | RuntimeException error) {
            // A damaged policy or ledger cannot safely authorize further actions.
            return null;
        }
    }

    private static boolean publish(Login login, Snapshot snapshot) {
        if (!login.current()) return false;
        cache.set(login.account, snapshot);
        captureGates.set(login.account, null);
        if (login.current()) return true;
        cache.compareAndSet(login.account, snapshot, null);
        return false;
    }

    private static boolean persist(Login login, String key, String value) {
        if (!login.current()) return false;
        // Policy writes, receipts, and permanent owner cleanup share globalQueue.
        // Account rotation can proceed during the disk write, but cannot publish a stale result.
        SharedPreferences prefs = WegramLocal.settings(SECTION, login.owner);
        String previous = prefs.getString(key, null);
        if (!login.current()) return false;
        if (prefs.edit().putString(key, value).commit() && login.current()) return true;

        SharedPreferences.Editor restore = prefs.edit();
        if (previous == null) restore.remove(key);
        else restore.putString(key, previous);
        restore.commit();
        return false;
    }

    private static String encodePolicy(Snapshot snapshot) throws JSONException {
        Settings policy = snapshot.settings;
        JSONArray allowlist = new JSONArray();
        for (long id : policy.allowlist) allowlist.put(id);
        JSONObject data = new JSONObject().put("revision", snapshot.revision).put("enabled_at", snapshot.enabledAt)
                .put("massSpamDetectionEnabled", policy.massSpamDetectionEnabled)
                .put("enabled", policy.enabled).put("action", policy.action.name())
                .put("danger_consent", policy.dangerConsent).put("name_rules", policy.nameRules)
                .put("message_rules", policy.messageRules).put("allowlist", allowlist);
        if (snapshot.massSpamActive()) {
            data.put("mass_spam_enabled_at", snapshot.massSpamEnabledAt)
                    .put("mass_spam_generation", snapshot.massSpamGeneration)
                    .put("mass_spam_login", snapshot.massActivation.loginToken);
            if (policy.massSpamDangerConsent) data.put("mass_spam_confirmed_action", policy.action.name());
        }
        return data.toString();
    }

    private static Snapshot readPolicy(Login login, JSONObject data, List<HistoryEntry> entries,
            int statsDay, long successes) throws JSONException, InvalidRule {
        JSONArray ids = data.getJSONArray("allowlist");
        if (ids.length() > MAX_ALLOWLIST) throw new JSONException("Allowlist too large");
        Set<Long> allowlist = new LinkedHashSet<>();
        for (int i = 0; i < ids.length(); i++) {
            long id = ids.getLong(i);
            if (id > 0) allowlist.add(id);
        }
        boolean enabled = data.getBoolean("enabled");
        boolean detect = data.optBoolean("massSpamDetectionEnabled", false);
        Action action = Action.valueOf(data.getString("action"));
        int enabledAt = data.getInt("enabled_at");
        long revision = data.getLong("revision");
        MassActivation activation = null;
        if (enabled && detect && login.current()) {
            String token = data.optString("mass_spam_login", "");
            long generation = data.optLong("mass_spam_generation");
            long started = data.optLong("mass_spam_enabled_at");
            if (generation > 0 && generation <= revision && started > 0 && started <= Integer.MAX_VALUE
                    && token.equals(UserConfig.getInstance(login.account).getNotificationSessionId())) {
                activation = new MassActivation((int) started, generation, token);
            }
        }
        Settings settings = new Settings(enabled, action, data.getBoolean("danger_consent"), data.getString("name_rules"),
                data.getString("message_rules"), allowlist, detect,
                activation != null && action.name().equals(data.optString("mass_spam_confirmed_action", "")));
        if (revision < 0 || revision == Long.MAX_VALUE || settings.enabled && (enabledAt <= 0
                || settings.action != Action.DELETE_MESSAGES && !settings.dangerConsent)) {
            throw new JSONException("Invalid policy");
        }
        return new Snapshot(login, revision, enabledAt, activation, settings, compile(settings.nameRules, Target.NAME),
                compile(settings.messageRules, Target.MESSAGE), entries, statsDay, successes);
    }

    private static JSONArray encodeReceipts(List<HistoryEntry> entries) throws JSONException {
        JSONArray items = new JSONArray();
        for (HistoryEntry entry : entries) {
            JSONObject item = new JSONObject().put("user_id", entry.userId).put("message_id", entry.messageId)
                    .put("date", entry.date).put("display_name", entry.displayName).put("username", entry.username)
                    .put("action", entry.action.name()).put("status", entry.status.name()).put("visible", entry.visible)
                    .put("attempt_id", entry.attemptId)
                    .put("target", entry.match.target.name()).put("line", entry.match.line)
                    .put("regex", entry.match.regex).put("rule", entry.match.rule);
            if (entry.match.isMassSpam()) {
                item.put("mass_spam_reason", entry.match.massSpamReason.name());
                if (entry.status == Status.PENDING) item.put("mass_spam_generation", entry.massSpamGeneration);
            }
            items.put(item);
        }
        return items;
    }

    private static List<HistoryEntry> readReceipts(JSONArray items) throws JSONException {
        if (items.length() > MAX_HISTORY) throw new JSONException("Too many receipts");
        ArrayList<HistoryEntry> entries = new ArrayList<>();
        for (int i = 0; i < items.length(); i++) {
            JSONObject data = items.getJSONObject(i);
            String reason = data.optString("mass_spam_reason", "");
            Match match = reason.isEmpty()
                    ? new Match(Target.valueOf(data.getString("target")), data.getInt("line"),
                        data.getBoolean("regex"), bounded(data.getString("rule"), MAX_RULE_LENGTH))
                    : new Match(Target.MESSAGE, 0, false, "", MassSpamReason.valueOf(reason));
            entries.add(new HistoryEntry(data.getLong("user_id"), data.getInt("message_id"), data.getInt("date"),
                    data.getString("display_name"), data.getString("username"), Action.valueOf(data.getString("action")),
                    match, Status.valueOf(data.getString("status")), data.getBoolean("visible"), data.optLong("attempt_id"),
                    match.isMassSpam() ? data.optLong("mass_spam_generation") : 0));
        }
        return entries;
    }

    private static final class InvalidRule extends Exception {
        final Target target;
        final int line;
        final Error error;

        InvalidRule(Target target, int line, Error error) {
            this.target = target;
            this.line = line;
            this.error = error;
        }
    }

    private static final class Rule {
        final Match match;
        final Pattern pattern;
        final String literal;

        Rule(Match match, Pattern pattern, String literal) {
            this.match = match;
            this.pattern = pattern;
            this.literal = literal;
        }
    }

    static boolean validSyncRules(String source, Target target) {
        try {
            return source.isEmpty() || !compile(source, target).isEmpty();
        } catch (InvalidRule | RuntimeException invalid) {
            return false;
        }
    }

    private static List<Rule> compile(String text, Target target) throws InvalidRule {
        if (text.length() > MAX_RULE_SOURCE_LENGTH) throw new InvalidRule(target, 0, Error.TOO_LONG);
        String[] lines = text.split("\\r\\n|[\\n\\r\\u2028\\u2029]");
        ArrayList<Rule> rules = new ArrayList<>();
        for (int i = 0; i < lines.length; i++) {
            String rule = lines[i].trim();
            if (rule.isEmpty()) continue;
            int line = i + 1;
            if (rules.size() == MAX_RULES) throw new InvalidRule(target, line, Error.TOO_MANY_RULES);
            if (rule.length() > MAX_RULE_LENGTH) throw new InvalidRule(target, line, Error.TOO_LONG);
            if (rule.charAt(0) == '/') {
                if (rule.length() < 3 || rule.charAt(rule.length() - 1) != '/') {
                    throw new InvalidRule(target, line, Error.INVALID_PATTERN);
                }
                try {
                    Pattern pattern = Pattern.compile(rule.substring(1, rule.length() - 1));
                    rules.add(new Rule(new Match(target, line, true, rule), pattern, null));
                } catch (PatternSyntaxException unsupported) {
                    throw new InvalidRule(target, line, Error.INVALID_PATTERN);
                }
            } else {
                String literal = normalizeLiteral(rule);
                if (literal.isEmpty()) throw new InvalidRule(target, line, Error.INVALID_LITERAL);
                rules.add(new Rule(new Match(target, line, false, rule), null, literal));
            }
        }
        return Collections.unmodifiableList(rules);
    }

    private static final class MatchField {
        final String raw;
        private String literal;

        MatchField(String raw) {
            this.raw = raw == null || raw.length() > MAX_MATCH_TEXT_LENGTH ? "" : raw;
        }

        String literal() {
            if (literal == null) literal = normalizeLiteral(raw);
            return literal;
        }
    }

    private static Match matchFields(List<Rule> rules, List<MatchField> fields, long deadline) {
        for (Rule rule : rules) {
            for (MatchField field : fields) {
                if (budgetExpired(deadline)) return null;
                if (!field.raw.isEmpty() && (rule.pattern != null ? rule.pattern.matcher(field.raw).find()
                        : field.literal().contains(rule.literal))) {
                    return budgetExpired(deadline) ? null : rule.match;
                }
            }
        }
        return null;
    }

    private static boolean budgetExpired(long deadline) {
        return SystemClock.elapsedRealtimeNanos() >= deadline;
    }

    static String normalizeLiteral(String input) {
        // Keycap emoji carry a real digit. Remove the entire sequence before NFKC removes its selectors.
        StringBuilder noKeycaps = new StringBuilder(input.length());
        for (int i = 0; i < input.length(); i++) {
            char c = input.charAt(i);
            if (c >= '0' && c <= '9' || c == '#' || c == '*') {
                int next = i + 1;
                if (next < input.length() && input.charAt(next) == '\ufe0f') next++;
                if (next < input.length() && input.charAt(next) == '\u20e3') {
                    i = next;
                    continue;
                }
            }
            noKeycaps.append(c);
        }
        String normalized = Build.VERSION.SDK_INT >= 24 ? UnicodeCaseFold.fold(noKeycaps)
                : Normalizer.normalize(noKeycaps, Normalizer.Form.NFKC).toUpperCase(Locale.ROOT).toLowerCase(Locale.ROOT);
        StringBuilder result = new StringBuilder(normalized.length());
        for (int i = 0; i < normalized.length();) {
            int codePoint = normalized.codePointAt(i);
            i += Character.charCount(codePoint);
            int category = Character.getType(codePoint);
            if (Character.isLetterOrDigit(codePoint) || (category == Character.NON_SPACING_MARK
                    || category == Character.COMBINING_SPACING_MARK) && !isVariationSelector(codePoint)) {
                result.appendCodePoint(codePoint);
            }
        }
        return result.toString();
    }

    private static boolean isVariationSelector(int codePoint) {
        return (codePoint >= 0xfe00 && codePoint <= 0xfe0f) || (codePoint >= 0xe0100 && codePoint <= 0xe01ef);
    }

    private static final class UnicodeCaseFold {
        static String fold(CharSequence value) {
            return android.icu.text.Normalizer2.getNFKCCasefoldInstance().normalize(value);
        }
    }

    private static String bounded(String value, int max) {
        if (value == null) return "";
        if (value.length() <= max) return value;
        return value.substring(0, Character.isHighSurrogate(value.charAt(max - 1)) ? max - 1 : max);
    }
}
