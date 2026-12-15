package org.telegram.messenger;

import android.content.SharedPreferences;
import android.database.sqlite.SQLiteDatabase;
import android.os.Process;
import android.os.SystemClock;

import org.json.JSONArray;
import org.json.JSONException;
import org.telegram.tgnet.ConnectionsManager;
import org.telegram.tgnet.SerializedData;
import org.telegram.tgnet.TLObject;
import org.telegram.tgnet.TLRPC;

import java.util.ArrayList;
import java.util.Collections;
import java.util.HashMap;
import java.util.LinkedHashMap;
import java.util.LinkedHashSet;
import java.util.List;
import java.util.Locale;
import java.util.Map;
import java.util.concurrent.LinkedBlockingQueue;
import java.util.concurrent.ThreadPoolExecutor;
import java.util.concurrent.TimeUnit;
import java.util.concurrent.atomic.AtomicReference;
import java.util.concurrent.atomic.AtomicReferenceArray;
import java.util.function.UnaryOperator;

/** Collects matching posts from existing native traffic without polling or starting an account. */
public final class WegramNewsFollowing {
    static final String SECTION = "news_following";
    public static final int MAX_WORDS = 100;
    public static final int MAX_WORD_LENGTH = 256;
    private static final int RETENTION_SECONDS = 30 * 24 * 60 * 60;
    private static final int MAX_PAYLOAD = 64 * 1024;
    private static final long PENDING_ALBUM_MILLIS = 2000;
    private static final int MAX_PENDING_ALBUMS = 32;
    private static final int MAX_ALBUM_PARTS = 10;
    private static final String WORDS = "words";
    private static final String WORDS_SINCE = "words_since";
    private static final String ALERTS_SINCE = "alerts_since";
    private static final AtomicReferenceArray<Rules> rulesBySlot = new AtomicReferenceArray<>(UserConfig.MAX_ACCOUNT_COUNT);
    private static final WegramKeywordPersistence.ReadFence<Rules> rulesWrite = new WegramKeywordPersistence.ReadFence<>();
    private static final AtomicReference<Session> requested = new AtomicReference<>();
    private static final AtomicReference<Snapshot> snapshot = new AtomicReference<>();

    private WegramNewsFollowing() {}

    private static final class Storage {
        private static final ThreadPoolExecutor QUEUE = createQueue();
        private static Session pendingPublish; // Only accessed on QUEUE.
        private static final LinkedHashMap<AlbumKey, PendingAlbum> pendingAlbums = new LinkedHashMap<>();
        private static WegramNewsFollowingStore store;

        private static ThreadPoolExecutor createQueue() {
            ThreadPoolExecutor queue = new ThreadPoolExecutor(1, 1, 15, TimeUnit.SECONDS,
                    new LinkedBlockingQueue<>(), work -> new Thread(() -> {
                        Process.setThreadPriority(Process.THREAD_PRIORITY_BACKGROUND);
                        work.run();
                    }, "WegramNewsFollowing"));
            queue.allowCoreThreadTimeOut(true);
            return queue;
        }

        private static WegramNewsFollowingStore store() {
            if (store == null) {
                store = new WegramNewsFollowingStore();
            }
            return store;
        }
    }

    private static final class Session {
        final int account;
        final long owner;
        final long generation;

        Session(int account, long owner, long generation) {
            this.account = account;
            this.owner = owner;
            this.generation = generation;
        }

        boolean active() {
            return generation != 0 && UserConfig.getInstance(account).getLocalDataSession(owner) == generation;
        }

        boolean same(Session other) {
            return other != null && account == other.account && owner == other.owner && generation == other.generation;
        }
    }

    private static final class Rules {
        final Session session;
        final List<String> words;
        final List<String> folded;
        final int wordsSince;
        final int alertsSince;
        final boolean readable;

        Rules(Session session, List<String> words, int wordsSince, int alertsSince) {
            this(session, words, wordsSince, alertsSince, true);
        }

        Rules(Session session, List<String> words, int wordsSince, int alertsSince, boolean readable) {
            this.session = session;
            this.words = Collections.unmodifiableList(words);
            ArrayList<String> folded = new ArrayList<>(words.size());
            for (String word : words) {
                folded.add(fold(word));
            }
            this.folded = Collections.unmodifiableList(folded);
            this.wordsSince = wordsSince;
            this.alertsSince = alertsSince;
            this.readable = readable;
        }

        boolean matches(String body) {
            for (String word : folded) {
                if (body.contains(word)) {
                    return true;
                }
            }
            return false;
        }
    }

    private static final class Candidate {
        final TLRPC.Message message;
        final TLRPC.Chat channel;

        Candidate(TLRPC.Message message, TLRPC.Chat channel) {
            this.message = message;
            this.channel = channel;
        }
    }

    private record AlbumKey(int account, long owner, long generation, long channel, long group, boolean official) {}

    private static final class PendingAlbum {
        final Rules rules;
        final long expiresAt;
        final LinkedHashMap<Integer, TLRPC.Message> parts = new LinkedHashMap<>();

        PendingAlbum(Rules rules, long expiresAt) {
            this.rules = rules;
            this.expiresAt = expiresAt;
        }
    }

    private static final class Item {
        final String body;
        final MessageObject post;
        final TLRPC.Chat channel;

        Item(String body, MessageObject post, TLRPC.Chat channel) {
            this.body = body;
            this.post = post;
            this.channel = channel;
        }
    }

    private static final class Snapshot {
        final Session session;
        final List<String> foldedWords;
        final List<Item> posts;
        final boolean failed;

        Snapshot(Rules rules, List<Item> posts) {
            this(rules, posts, false);
        }

        Snapshot(Rules rules, List<Item> posts, boolean failed) {
            this.failed = failed;
            this.session = rules.session;
            this.foldedWords = rules.folded;
            this.posts = posts;
        }

        Snapshot withRules(Rules rules) {
            if (foldedWords.equals(rules.folded)) return this;
            ArrayList<Item> matching = new ArrayList<>();
            for (Item item : posts) {
                if (rules.matches(item.body)) matching.add(item);
            }
            return new Snapshot(rules, matching);
        }
    }

    private static Session current(int account) {
        UserConfig config = UserConfig.getInstance(account);
        long owner = config.getClientUserId();
        return new Session(account, owner, config.getLocalDataSession(owner));
    }

    static String fold(String value) {
        return value == null ? "" : value.toLowerCase(Locale.ROOT);
    }

    static List<String> normalizeWords(List<String> values) {
        Map<String, String> unique = new LinkedHashMap<>();
        for (String value : values) {
            String word = value == null ? "" : value.trim();
            if (word.isEmpty()) {
                continue;
            }
            if (word.length() > MAX_WORD_LENGTH || word.indexOf('\n') >= 0 || word.indexOf('\r') >= 0) {
                return null;
            }
            unique.putIfAbsent(fold(word), word);
            if (unique.size() > MAX_WORDS) {
                return null;
            }
        }
        return new ArrayList<>(unique.values());
    }

    private static Rules rules(Session session) {
        Rules cached = rulesBySlot.get(session.account);
        if (cached != null && session.same(cached.session) && session.active()) return cached;
        try (var fence = rulesWrite.acquire(session.owner)) {
            for (int attempt = 0; attempt < 2 && session.active(); attempt++) {
                cached = rulesBySlot.get(session.account);
                if (cached != null && session.same(cached.session)) return cached;
                WegramKeywordPersistence.ReadFence.Stamp<Rules> stamp = fence.current();
                Rules previous = stamp.previous();
                if (previous != null) {
                    // The same owner can sign in again while the old session's commit rolls back.
                    return new Rules(session, previous.words, previous.wordsSince, previous.alertsSince, previous.readable);
                }
                Rules loaded = loadRules(session);
                if (stamp != fence.current()) continue;
                if (session.active() && rulesBySlot.compareAndSet(session.account, cached, loaded)) return loaded;
            }
        }
        return new Rules(session, Collections.emptyList(), 0, 0, false);
    }

    private static Rules loadRules(Session session) {
        SharedPreferences prefs = WegramLocal.settings(SECTION, session.owner);
        ArrayList<String> words = new ArrayList<>();
        boolean readable = true;
        try {
            JSONArray json = new JSONArray(prefs.getString(WORDS, "[]"));
            for (int i = 0; i < json.length() && i < MAX_WORDS; i++) {
                words.add(json.getString(i));
            }
        } catch (JSONException error) {
            words.clear();
            readable = false;
            FileLog.e("Wegram News Following word list could not be read");
        }
        List<String> normalized = normalizeWords(words);
        return new Rules(session, normalized == null ? Collections.emptyList() : normalized,
                prefs.getInt(WORDS_SINCE, 0), prefs.getInt(ALERTS_SINCE, 0), readable && normalized != null);
    }

    public static List<String> getWords(int account) {
        return rules(current(account)).words;
    }

    public static void readWords(int account, long owner, long generation, Utilities.Callback<List<String>> completion) {
        Session session = new Session(account, owner, generation);
        Storage.QUEUE.execute(() -> {
            List<String> words = null;
            try {
                if (session.active()) {
                    Rules current = rules(session);
                    if (current.readable) words = current.words;
                }
            } catch (RuntimeException ignored) {
                // Propagate an unavailable read without replacing the editor's current list.
            }
            final List<String> result = words;
            AndroidUtilities.runOnUIThread(() -> completion.run(session.active() ? result : null));
        });
    }

    public static boolean areAlertsEnabled(int account) {
        return rules(current(account)).alertsSince > 0;
    }

    public static void setWords(int account, long owner, long generation, List<String> expectedWords,
                                List<String> words, Utilities.Callback<WegramKeywordPersistence.Result> completion) {
        List<String> normalized = normalizeWords(words);
        if (normalized == null) {
            AndroidUtilities.runOnUIThread(() -> completion.run(WegramKeywordPersistence.Result.FAILED));
            return;
        }
        Session session = new Session(account, owner, generation);
        updateSettings(session, expectedWords, prior -> {
            int since = normalized.isEmpty() ? 0 : prior.wordsSince > 0 ? prior.wordsSince : serverTime(account);
            return !normalized.isEmpty() && since <= 0 ? null
                    : new Rules(session, normalized, since, prior.alertsSince);
        }, completion);
    }

    public static void setAlertsEnabled(int account, long owner, long generation, boolean enabled,
                                        Utilities.Callback<Boolean> completion) {
        Session session = new Session(account, owner, generation);
        updateSettings(session, null, prior -> {
            int since = !enabled ? 0 : prior.alertsSince > 0 ? prior.alertsSince : serverTime(account);
            return enabled && since <= 0 ? null : new Rules(session, prior.words, prior.wordsSince, since);
        }, result -> completion.run(result == WegramKeywordPersistence.Result.SAVED));
    }

    private static void updateSettings(Session session, List<String> expectedWords, UnaryOperator<Rules> update,
            Utilities.Callback<WegramKeywordPersistence.Result> completion) {
        Storage.QUEUE.execute(() -> {
            WegramKeywordPersistence.Result result = WegramKeywordPersistence.Result.STALE;
            try {
                if (session.active()) {
                    Rules prior = rules(session);
                    if (expectedWords != null && !prior.readable) {
                        result = WegramKeywordPersistence.Result.UNKNOWN;
                    } else if (expectedWords == null || prior.words.equals(expectedWords)) {
                        Rules next = update.apply(prior);
                        result = next == null ? WegramKeywordPersistence.Result.FAILED : persistRules(prior, next);
                        if (result == WegramKeywordPersistence.Result.SAVED && session.active() && !prior.words.equals(next.words)) {
                            Storage.pendingAlbums.keySet().removeIf(key -> key.owner() == session.owner);
                            refreshDisplayedPosts(session, next);
                            pruneRules(session);
                        }
                    }
                }
            } catch (RuntimeException error) {
                if (result == WegramKeywordPersistence.Result.STALE) {
                    result = WegramKeywordPersistence.Result.FAILED;
                }
            }
            final WegramKeywordPersistence.Result persisted = result;
            AndroidUtilities.runOnUIThread(() -> completion.run(session.active() ? persisted : WegramKeywordPersistence.Result.STALE));
        });
    }

    private static WegramKeywordPersistence.Result persistRules(Rules previous, Rules next) {
        Session session = next.session;
        SharedPreferences prefs = WegramLocal.settings(SECTION, session.owner);
        SharedPreferences.Editor editor = settingsEditor(prefs, next);
        SharedPreferences.Editor restore = settingsEditor(prefs, previous);
        try (var fence = rulesWrite.acquire(session.owner)) {
            fence.begin(previous);
            try {
                WegramKeywordPersistence.Result result = WegramKeywordPersistence.save(prefs, editor, restore, session::active);
                if (result == WegramKeywordPersistence.Result.SAVED && session.active()) {
                    rulesBySlot.set(session.account, next);
                }
                return result;
            } finally {
                fence.end();
            }
        }
    }

    private static SharedPreferences.Editor settingsEditor(SharedPreferences prefs, Rules rules) {
        return prefs.edit().putString(WORDS, new JSONArray(rules.words).toString())
                .putInt(WORDS_SINCE, rules.wordsSince).putInt(ALERTS_SINCE, rules.alertsSince);
    }

    private static int serverTime(int account) {
        ConnectionsManager clock = ConnectionsManager.getInstanceIfCreated(account);
        return clock == null ? 0 : clock.getCurrentTime();
    }

    private static int retentionCutoff(int account) {
        return Math.max(0, serverTime(account) - RETENTION_SECONDS);
    }

    public static boolean canUseOfficialNews(int account) {
        return UserConfig.getInstance(account).isPremium() && MessagesController.getInstance(account).newsFeedAllowed();
    }

    // NewsActivity passes only native channel message items, never sponsored feed cards.
    public static void acceptNews(int account, long owner, long generation, List<TLRPC.Message> posts) {
        Session session = new Session(account, owner, generation);
        if (posts.isEmpty() || !session.active() || rules(session).words.isEmpty() || !canUseOfficialNews(account)) {
            return;
        }
        submit(session, new ArrayList<>(posts), Collections.emptyMap(), true);
    }

    public static void acceptSubscribedPosts(int account, long owner, long generation, List<TLRPC.Message> posts,
                                             Map<Long, TLRPC.Chat> channels) {
        Session session = new Session(account, owner, generation);
        if (!posts.isEmpty() && session.active() && !rules(session).words.isEmpty()) {
            submit(session, new ArrayList<>(posts), new HashMap<>(channels), false);
        }
    }

    private static void submit(Session session, List<TLRPC.Message> messages, Map<Long, TLRPC.Chat> channels,
                               boolean official) {
        if (!messages.isEmpty()) {
            Storage.QUEUE.execute(() -> {
                try {
                    ingest(session, messages, channels, official);
                } catch (RuntimeException error) {
                    FileLog.e("Wegram News Following could not collect posts", error);
                }
            });
        }
    }

    private static void ingest(Session session, List<TLRPC.Message> messages, Map<Long, TLRPC.Chat> channels,
                               boolean official) {
        if (!session.active() || official && !canUseOfficialNews(session.account)) {
            return;
        }
        Rules options = rules(session);
        if (options.words.isEmpty()) {
            return;
        }
        int cutoff = retentionCutoff(session.account);
        long now = SystemClock.elapsedRealtime();
        prunePendingAlbums(now);
        MessagesController controller = MessagesController.getInstance(session.account);
        Map<String, List<Candidate>> candidates = new LinkedHashMap<>();
        for (TLRPC.Message message : messages) {
            if (!(message instanceof TLRPC.TL_message) || !(message.peer_id instanceof TLRPC.TL_peerChannel)
                    || !message.post || message.id <= 0 || message.date <= 0 || message.date < cutoff
                    || !official && message.date < options.wordsSince) {
                continue;
            }
            if (message.grouped_id == 0 && !options.matches(fold(message.message))) {
                continue;
            }
            TLRPC.Chat chat = controller.getChat(message.peer_id.channel_id);
            if (chat == null || chat.min) {
                chat = channels.get(message.peer_id.channel_id);
            }
            if (!canShow(controller, chat, official)
                    || controller.getRestrictionReason(message.restriction_reason) != null) {
                continue;
            }
            candidates.computeIfAbsent(chat.id + ":" + postKey(message), key -> new ArrayList<>())
                    .add(new Candidate(message, chat));
        }
        if (candidates.isEmpty() || !session.active()) {
            return;
        }
        WegramNewsFollowingStore store = Storage.store();
        ArrayList<Candidate> alerts = new ArrayList<>();
        ArrayList<AlbumKey> savedAlbums = new ArrayList<>();
        SQLiteDatabase db = store.getWritableDatabase();
        boolean changed = false;
        db.beginTransactionNonExclusive();
        try {
            for (List<Candidate> incoming : candidates.values()) {
                Candidate first = incoming.get(0);
                long group = first.message.grouped_id;
                AlbumKey key = group == 0 ? null
                        : new AlbumKey(session.account, session.owner, session.generation, first.channel.id, group, official);
                List<Candidate> parts = key == null ? incoming
                        : stageAlbum(key, options, incoming, now, cutoff, controller);
                if (!parts.isEmpty() && storeGroup(store, session.owner, options, parts, alerts)) {
                    changed = true;
                    if (key != null) {
                        savedAlbums.add(key);
                    }
                }
            }
            if (changed) {
                store.prune(session.owner, cutoff);
            }
            // Drop work for a slot retired during the transaction. Account erasure also
            // runs on this queue, so an already-committing owner write cannot recreate it.
            if (!session.active() || official && !canUseOfficialNews(session.account)) {
                return;
            }
            db.setTransactionSuccessful();
        } finally {
            db.endTransaction();
        }
        for (AlbumKey key : savedAlbums) {
            Storage.pendingAlbums.remove(key);
        }
        if (changed) {
            queuePublish(session);
            for (Candidate alert : alerts) {
                NotificationsController.notifyWegramNewsFollowingPost(session.account, session.owner, session.generation,
                        options.alertsSince, official, alert.channel.id, alert.message.id, alert.message.message);
            }
        }
    }

    // Keep writes and alerts immediate. Rebuild the displayed list at most once per
    // short burst, without postponing the deadline each time a post arrives.
    private static void queuePublish(Session session) {
        Session visible = requested.get();
        if (!session.same(visible) || session.account != UserConfig.selectedAccount || Storage.pendingPublish == visible) return;
        Storage.pendingPublish = visible;
        AndroidUtilities.runOnUIThread(() -> Storage.QUEUE.execute(() -> {
            if (Storage.pendingPublish != visible) return;
            Storage.pendingPublish = null;
            if (requested.get() == visible) publish(visible);
        }), 120);
    }

    private static void prunePendingAlbums(long now) {
        Storage.pendingAlbums.values().removeIf(album -> album.expiresAt <= now);
    }

    private static List<Candidate> stageAlbum(AlbumKey key, Rules options, List<Candidate> incoming,
                                              long now, int cutoff, MessagesController controller) {
        PendingAlbum album = Storage.pendingAlbums.get(key);
        if (album == null || album.rules.wordsSince != options.wordsSince || !album.rules.folded.equals(options.folded)) {
            if (album == null && Storage.pendingAlbums.size() >= MAX_PENDING_ALBUMS) {
                Storage.pendingAlbums.remove(Storage.pendingAlbums.keySet().iterator().next());
            }
            album = new PendingAlbum(options, now + PENDING_ALBUM_MILLIS);
            Storage.pendingAlbums.put(key, album);
        }
        LinkedHashMap<Integer, TLRPC.Message> combined = new LinkedHashMap<>(album.parts);
        for (Candidate candidate : incoming) {
            TLRPC.Message message = candidate.message;
            combined.put(message.id, message);
            if (album.parts.size() < MAX_ALBUM_PARTS || album.parts.containsKey(message.id)) {
                album.parts.put(message.id, message);
            }
        }
        // The current batch has revalidated this channel. Do not reuse channel permissions from earlier fragments.
        TLRPC.Chat channel = incoming.get(0).channel;
        ArrayList<Candidate> parts = new ArrayList<>(combined.size());
        for (TLRPC.Message part : combined.values()) {
            if (part.date >= cutoff && controller.getRestrictionReason(part.restriction_reason) == null) {
                parts.add(new Candidate(part, channel));
            }
        }
        return parts;
    }

    static boolean canDeliverAlert(int account, long owner, long generation, int alertsSince, boolean official, String preview) {
        Session session = new Session(account, owner, generation);
        if (!session.active() || official && !canUseOfficialNews(account)) {
            return false;
        }
        Rules current = rules(session);
        return alertsSince > 0 && current.alertsSince == alertsSince && current.matches(fold(preview));
    }

    private static boolean storeGroup(WegramNewsFollowingStore store, long owner, Rules options,
                                      List<Candidate> parts, List<Candidate> alerts) {
        Candidate first = parts.get(0);
        long album = first.message.grouped_id;
        StringBuilder body = new StringBuilder();
        Candidate matching = null;
        for (Candidate part : parts) {
            String text = fold(part.message.message);
            if (options.matches(text) && (matching == null || part.message.id < matching.message.id)) {
                matching = part;
            }
            if (!text.isEmpty() && body.length() + text.length() < MAX_PAYLOAD) {
                body.append(text).append('\n');
            }
        }
        if (album != 0) {
            String cached = store.getAlbumBody(owner, first.channel.id, album);
            if (body.length() == 0) {
                body.append(cached);
            } else if (cached.length() + body.length() < MAX_PAYLOAD && !cached.contains(body)) {
                body.append(cached);
            }
        }
        String normalized = body.toString();
        if (!options.matches(normalized)) {
            return false;
        }
        byte[] channel = serialize(first.channel);
        if (channel == null) {
            return false;
        }
        boolean written = album != 0 && store.updateAlbumBody(owner, first.channel.id, album, normalized);
        boolean canAlert = false;
        for (Candidate part : parts) {
            TLRPC.Message message = part.message;
            byte[] payload = serialize(message);
            if (payload != null && payload.length + channel.length <= MAX_PAYLOAD) {
                written |= store.putPost(owner, new WegramNewsFollowingStore.Post(first.channel.id, message.id, album,
                        message.date, normalized, payload, channel));
                canAlert |= part == matching;
            }
        }
        if (written && canAlert && options.alertsSince > 0
                && matching.message.date > Math.max(options.alertsSince, options.wordsSince)
                && store.reserveAlert(owner, first.channel.id, postKey(matching.message), matching.message.date)) {
            alerts.add(matching);
        }
        return written;
    }

    private static String postKey(TLRPC.Message message) {
        return message.grouped_id == 0 ? "m" + message.id : "g" + message.grouped_id;
    }

    private static byte[] serialize(TLObject object) {
        int size = object.getObjectSize();
        if (size <= 0 || size > MAX_PAYLOAD) {
            return null;
        }
        SerializedData data = new SerializedData(size);
        try {
            object.serializeToStream(data);
            return data.toByteArray();
        } finally {
            data.cleanup();
        }
    }

    private static boolean canShow(MessagesController controller, TLRPC.Chat chat, boolean official) {
        if (!(chat instanceof TLRPC.TL_channel) || chat.min || !chat.broadcast || chat.megagroup || chat.kicked
                || controller.getRestrictionReason(chat.restriction_reason) != null) {
            return false;
        }
        return !ChatObject.isNotInChat(chat) || official && ChatObject.isPublic(chat);
    }

    public enum LoadState { LOADING, READY, FAILED }

    public static LoadState loadState(int account) {
        Session session = current(account);
        Snapshot available = snapshot.get();
        if (available == null || !session.same(available.session) || !session.active()
                || account != UserConfig.selectedAccount) return LoadState.LOADING;
        return available.failed ? LoadState.FAILED : LoadState.READY;
    }

    public static void load(int account) {
        Session session = current(account);
        if (!session.active() || account != UserConfig.selectedAccount) {
            return;
        }
        Session previous = requested.get();
        if (session.same(previous) && loadState(account) != LoadState.FAILED) {
            return;
        }
        requested.set(session);
        Rules rules = rules(session);
        if (rules.words.isEmpty()) {
            snapshot.set(new Snapshot(rules, Collections.emptyList()));
        } else {
            snapshot.set(null);
            Storage.QUEUE.execute(() -> publish(session));
        }
    }

    public static void unload(int account, long owner, long generation) {
        Session shown = requested.get();
        if (shown != null && shown.account == account && shown.owner == owner && shown.generation == generation
                && requested.compareAndSet(shown, null)) {
            snapshot.set(null);
        }
    }

    private static boolean dataExists() {
        return ApplicationLoader.applicationContext.getDatabasePath(WegramNewsFollowingStore.FILE).isFile();
    }

    private static void refreshDisplayedPosts(Session session, Rules rules) {
        Session visible = requested.get();
        if (!session.same(visible) || !session.active() || session.account != UserConfig.selectedAccount) {
            return;
        }
        // Recheck the displayed posts on the worker before touching the database. A failed
        // cleanup can then leave valid matches visible while the updated words take effect.
        for (int attempt = 0; attempt < 2 && requested.get() == visible; attempt++) {
            Snapshot available = snapshot.get();
            if (available == null || !session.same(available.session)) break;
            Snapshot checked = available.withRules(rules);
            if (checked == available || snapshot.compareAndSet(available, checked)) break;
        }
        AndroidUtilities.runOnUIThread(() -> {
            if (requested.get() == visible && session.active() && session.account == UserConfig.selectedAccount
                    && rules(session).folded.equals(rules.folded)) {
                NotificationCenter.getInstance(session.account).postNotificationName(NotificationCenter.wegramNewsFollowingChanged);
            }
        });
    }

    private static void pruneRules(Session session) {
        try {
            if (session.active() && dataExists()) {
                WegramNewsFollowingStore store = Storage.store();
                SQLiteDatabase db = store.getWritableDatabase();
                db.beginTransactionNonExclusive();
                try {
                    store.removeNonMatching(session.owner, rules(session)::matches);
                    store.prune(session.owner, retentionCutoff(session.account));
                    if (session.active()) {
                        db.setTransactionSuccessful();
                    }
                } finally {
                    db.endTransaction();
                }
            }
        } catch (RuntimeException error) {
            FileLog.e("Wegram News Following could not remove unmatched posts", error);
        }
        publish(session);
    }

    private static void publish(Session session) {
        Session visible = requested.get();
        if (!session.same(visible) || !session.active() || session.account != UserConfig.selectedAccount) {
            return;
        }
        ArrayList<Item> result = new ArrayList<>();
        Rules rules = rules(session);
        try {
            if (!rules.words.isEmpty() && dataExists()) {
                List<WegramNewsFollowingStore.Post> records = Storage.store().readPosts(session.owner, retentionCutoff(session.account));
                MessagesController controller = MessagesController.getInstance(session.account);
                LinkedHashSet<Long> missing = new LinkedHashSet<>();
                for (WegramNewsFollowingStore.Post record : records) {
                    if (controller.getChat(record.channelId) == null) {
                        missing.add(record.channelId);
                    }
                }
                Map<Long, TLRPC.Chat> localChats = new HashMap<>();
                if (!missing.isEmpty() && session.active()) {
                    for (TLRPC.Chat chat : MessagesStorage.getInstance(session.account).getChatsSync(new ArrayList<>(missing))) {
                        localChats.put(chat.id, chat);
                    }
                }
                if (!session.active() || requested.get() != visible) {
                    return;
                }
                for (WegramNewsFollowingStore.Post cached : records) {
                    if (!rules.matches(cached.body)) {
                        continue;
                    }
                    SerializedData postData = new SerializedData(cached.message);
                    SerializedData chatData = new SerializedData(cached.channel);
                    try {
                        TLRPC.Message post = TLRPC.Message.TLdeserialize(postData, postData.readInt32(false), false);
                        TLRPC.Chat chat = TLRPC.Chat.TLdeserialize(chatData, chatData.readInt32(false), false);
                        if (post != null && chat != null && post.id == cached.messageId && chat.id == cached.channelId) {
                            TLRPC.Chat local = localChats.get(chat.id);
                            if (local != null || controller.getChat(chat.id) != null || ChatObject.isPublic(chat)) {
                                result.add(new Item(cached.body, new MessageObject(session.account, post, false, false),
                                        local != null ? local : chat));
                            }
                        }
                    } finally {
                        postData.cleanup();
                        chatData.cleanup();
                    }
                }
            }
        } catch (RuntimeException error) {
            FileLog.e("Wegram News Following could not load collected posts", error);
            AndroidUtilities.runOnUIThread(() -> {
                // A failed background refresh must not displace a previously displayed snapshot.
                if (requested.get() == visible && session.active() && session.account == UserConfig.selectedAccount
                        && rules(session).folded.equals(rules.folded)
                        && snapshot.compareAndSet(null, new Snapshot(rules, Collections.emptyList(), true))) {
                    NotificationCenter.getInstance(session.account).postNotificationName(NotificationCenter.wegramNewsFollowingChanged);
                }
            });
            return;
        }
        AndroidUtilities.runOnUIThread(() -> {
            Snapshot available = snapshot.get();
            if (requested.get() == visible && session.active() && session.account == UserConfig.selectedAccount
                    && rules(session).folded.equals(rules.folded)
                    && snapshot.compareAndSet(available, new Snapshot(rules, result))) {
                NotificationCenter.getInstance(session.account).postNotificationName(NotificationCenter.wegramNewsFollowingChanged);
            }
        });
    }

    public static List<MessageObject> getPosts(int account, String word) {
        Session session = current(account);
        Snapshot available = snapshot.get();
        if (available == null || !session.same(available.session) || !session.active()
                || account != UserConfig.selectedAccount || !available.foldedWords.equals(rules(session).folded)) {
            return Collections.emptyList();
        }
        ArrayList<MessageObject> result = new ArrayList<>();
        String filter = fold(word);
        MessagesController controller = MessagesController.getInstance(account);
        boolean official = canUseOfficialNews(account);
        for (Item item : available.posts) {
            if (!item.body.contains(filter)) {
                continue;
            }
            TLRPC.Chat current = controller.getChat(item.channel.id);
            TLRPC.Chat chat = current != null ? current : item.channel;
            if (canShow(controller, chat, official)
                    && controller.getRestrictionReason(item.post.messageOwner.restriction_reason) == null) {
                if (current == null) {
                    controller.putChat(chat, true);
                }
                result.add(item.post);
            }
        }
        return result;
    }

    static void clearDeletedOwner(long owner, Utilities.Callback<Boolean> completion) {
        Storage.QUEUE.execute(() -> {
            boolean success = false;
            try {
                Storage.pendingAlbums.keySet().removeIf(key -> key.owner() == owner);
                if (dataExists()) {
                    WegramNewsFollowingStore store = Storage.store();
                    SQLiteDatabase db = store.getWritableDatabase();
                    db.beginTransactionNonExclusive();
                    try {
                        store.clearOwner(owner);
                        db.setTransactionSuccessful();
                    } finally {
                        db.endTransaction();
                    }
                }
                success = WegramLocal.deleteOwnerSettings(SECTION, owner);
                for (int slot = 0; slot < rulesBySlot.length(); slot++) {
                    Rules cached = rulesBySlot.get(slot);
                    if (cached != null && cached.session.owner == owner) {
                        rulesBySlot.compareAndSet(slot, cached, null);
                    }
                }
            } catch (RuntimeException error) {
                FileLog.e("Wegram News Following could not clear deleted account data", error);
                success = false;
            }
            final boolean cleared = success;
            Utilities.globalQueue.postRunnable(() -> completion.run(cleared));
        });
    }
}
