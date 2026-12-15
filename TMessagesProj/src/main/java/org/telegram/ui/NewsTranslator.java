package org.telegram.ui;

import org.telegram.messenger.LocalAccountSession;

import android.text.TextUtils;

import org.telegram.messenger.AndroidUtilities;
import org.telegram.messenger.ApplicationLoader;
import org.telegram.messenger.FileLog;
import org.telegram.messenger.LanguageDetector;
import org.telegram.messenger.MessageObject;
import org.telegram.messenger.MessagesController;
import org.telegram.messenger.TranslateController;
import org.telegram.messenger.UserConfig;
import org.telegram.messenger.Utilities;
import org.telegram.tgnet.ConnectionsManager;
import org.telegram.tgnet.SerializedData;
import org.telegram.tgnet.TLRPC;
import org.telegram.tgnet.tl.TL_feed;

import java.io.File;
import java.io.FileOutputStream;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.HashSet;
import java.util.LinkedHashMap;
import java.util.List;
import java.util.Map;

/**
 * [NEWS-TRANSLATE] For you's translation (FeedSettings.for_you_translate_to_lang; Premium only), on demand: only posts
 * on screen are translated (check), as a chat does. A post's language is detected on the device (LanguageDetector);
 * posts in another language that the user didn't list under "Don't translate" are gathered for a moment and sent in one
 * batch (feed.translatePosts: posts of any channels, up to 20 and 32000 characters), at once when a batch is full.
 * Posts show at once, "Translating…" until their translation arrives. Translations are kept on the device by post,
 * edit and target language. Added is never translated.
 */
public class NewsTranslator {
    public static final int STATE_NONE = 0, STATE_TRANSLATING = 1, STATE_TRANSLATED = 2, STATE_ORIGINAL = 3;
    /** a detected language that no detector could name: translated anyway, shown without its name */
    public static final String UNKNOWN = "?";

    private static final int BATCH = 20, BATCH_CHARS = 32000;
    /** as chats group their translations (TranslateController) */
    private static final int GROUPING_DELAY = 80;

    private final int account;
    private final LocalAccountSession login;
    private final Cache cache;
    private Utilities.Callback<TLRPC.Message> onChanged;
    /** detected languages by post ("" none) */
    private static <V> LinkedHashMap<String, V> recentPosts() {
        return new LinkedHashMap<String, V>(64, .75f, true) {
            @Override protected boolean removeEldestEntry(Map.Entry<String, V> eldest) {
                return size() > Cache.MAX;
            }
        };
    }
    private final Map<String, String> languages = recentPosts();
    /** detections running, with what waits on each */
    private final java.util.HashMap<String, ArrayList<Runnable>> detecting = new java.util.HashMap<>();
    /** posts queued or in a request, by post and target */
    private final HashSet<String> translating = new HashSet<>();
    /**
     * posts the server had no translation of, or whose request failed, by post and target: not asked again this
     * session, and shown as they are
     */
    private final java.util.Set<String> untranslatable = java.util.Collections.newSetFromMap(recentPosts());
    /** requests in flight */
    private final ArrayList<Batch> sending = new ArrayList<>();

    /** One feed.translatePosts: its posts, and those still wanted (the others left the list). */
    private static class Batch {
        final ArrayList<TLRPC.Message> posts;
        final String[] keys;
        final HashSet<String> live = new HashSet<>();
        int requestId;
        boolean cancelled;

        Batch(ArrayList<TLRPC.Message> posts, String to) {
            this.posts = posts;
            keys = new String[posts.size()];
            for (int i = 0; i < posts.size(); i++) live.add(keys[i] = cacheKey(posts.get(i), to));
        }
    }
    /** posts the user switched back to their original */
    private final java.util.Set<String> shownOriginal = java.util.Collections.newSetFromMap(recentPosts());
    private final ArrayList<TLRPC.Message> queue = new ArrayList<>();
    private Runnable flush;
    private int queuedChars;
    private boolean stopped; // the server refused (a quota): no more requests this session

    public NewsTranslator(int account, Utilities.Callback<TLRPC.Message> onChanged) {
        this.account = account;
        this.onChanged = onChanged;
        this.login = LocalAccountSession.capture(account);
        this.cache = Cache.get(login);
        cache.load(null);
    }

    static void onLogout(int account) {
        Cache.forgetRetired(account);
    }

    public static void trimInactiveCaches() {
        Cache.trimInactive();
    }

    void destroy() {
        // The translation cache belongs to the login, queued work to this page.
        onChanged = null;
        if (login.isCurrent()) retain(java.util.Collections.emptySet());
        if (flush != null) AndroidUtilities.cancelRunOnUIThread(flush);
        flush = null;
        queue.clear();
        detecting.clear();
        translating.clear();
        for (Batch batch : sending) batch.cancelled = true;
        sending.clear();
    }

    /** Whether For you is translated now: turned on, and the user has Premium. */
    public static boolean isActive(int account) {
        // nothing is assumed before the server's settings arrive
        return NewsSettings.isTranslateEnabled(account) && UserConfig.getInstance(account).isPremium();
    }

    /** The language posts are translated into: the one picked in News Settings, else the app's. */
    public static String target(int account) {
        String picked = NewsSettings.getTranslateTarget(account);
        if (!TextUtils.isEmpty(picked)) return normalize(picked);
        String lang = TranslateController.currentLanguage();
        return lang == null ? "en" : normalize(lang);
    }

    static String key(TLRPC.Message m) {
        return MessageObject.getDialogId(m) + "_" + m.id;
    }

    private static String cacheKey(TLRPC.Message m, String to) {
        return key(m) + "_" + m.edit_date + ">" + to;
    }

    static String normalize(String lang) {
        if (lang == null) return "";
        lang = lang.toLowerCase();
        int cut = lang.indexOf('-');
        if (cut < 0) cut = lang.indexOf('_');
        return cut > 0 ? lang.substring(0, cut) : lang;
    }

    private static boolean hasText(TLRPC.Message m) {
        return m != null && m.id > 0 && !TextUtils.isEmpty(m.message);
    }

    // MARK: what a post shows

    public int state(TLRPC.Message m) {
        if (!login.isCurrent() || !hasText(m) || !isActive(account)) return STATE_NONE;
        final String to = target(account), k = key(m);
        final boolean translated = hasTranslation(m, to); // (a cached one also names the language)
        // a language put on Don't translate leaves its posts as they are, a translation already made included
        if (isSkipped(languages.get(k))) return STATE_NONE;
        if (translated) return shownOriginal.contains(k) ? STATE_ORIGINAL : STATE_TRANSLATED;
        String lang = languages.get(k);
        if (lang == null) return STATE_NONE;
        if (!wanted(lang, to) || untranslatable.contains(cacheKey(m, to)) || stopped) return STATE_NONE;
        return STATE_TRANSLATING;
    }

    /** The language the post was translated from (UNKNOWN when no detector named it), or null. */
    public String sourceLanguage(TLRPC.Message m) {
        if (!login.isCurrent() || m == null) return null;
        String lang = languages.get(key(m));
        if (TextUtils.isEmpty(lang) && m.originalLanguage != null) lang = normalize(m.originalLanguage);
        return TextUtils.isEmpty(lang) ? null : lang;
    }

    /** Show Original / Show Translation. */
    public void toggleOriginal(TLRPC.Message m) {
        if (onChanged == null || !login.isCurrent()) return;
        final String k = key(m);
        if (!shownOriginal.remove(k)) shownOriginal.add(k);
        onChanged.run(m);
    }

    private boolean hasTranslation(TLRPC.Message m, String to) {
        if (m.translatedText != null && to.equals(m.translatedToLanguage) && !TextUtils.isEmpty(m.translatedText.text)) return true;
        Translation cached = cache.get(cacheKey(m, to));
        if (cached == null) return false;
        m.translatedText = cached.text;
        m.translatedToLanguage = to;
        if (!TextUtils.isEmpty(cached.from) && languages.get(key(m)) == null) languages.put(key(m), cached.from);
        return true;
    }

    private boolean isSkipped(String lang) {
        if (TextUtils.isEmpty(lang)) return false;
        java.util.HashSet<String> skip = NewsSettings.getSkippedLanguages(account);
        return skip != null && skip.contains(lang);
    }

    private boolean wanted(String lang, String to) {
        if (lang == null || lang.isEmpty() || "und".equals(lang) || lang.equals(to)) return false;
        java.util.HashSet<String> skip = NewsSettings.getSkippedLanguages(account);
        return skip == null || !skip.contains(lang);
    }

    // MARK: posts on screen

    /** A post on (or near) the screen: its language detected, then queued for the next batch if it needs translating. */
    public void check(TLRPC.Message m) {
        if (onChanged == null || !login.isCurrent() || !hasText(m) || !isActive(account) || stopped) return;
        cache.load(() -> detect(m, () -> {
            final String to = target(account);
            if (hasTranslation(m, to)) {
                onChanged.run(m);
                return;
            }
            final String ck = cacheKey(m, to);
            if (!wanted(languages.get(key(m)), to) || untranslatable.contains(ck) || translating.contains(ck)) return;
            translating.add(ck);
            queue.add(m);
            onChanged.run(m); // Translating…
            queuedChars += m.message.length();
            if (queue.size() >= BATCH || queuedChars >= BATCH_CHARS) {
                // a full batch goes at once
                if (flush != null) AndroidUtilities.cancelRunOnUIThread(flush);
                flush();
            } else if (flush == null) {
                AndroidUtilities.runOnUIThread(flush = this::flush, GROUPING_DELAY);
            }
        }));
    }

    /**
     * A post further down, not on screen yet: its language is found in advance (no request), so it shows Translating…
     * the moment it is bound, and a translation already on the device right away.
     */
    public void detectAhead(TLRPC.Message m) {
        if (onChanged == null || !login.isCurrent() || !hasText(m) || !isActive(account) || stopped) return;
        final String k = key(m);
        if (languages.containsKey(k) || detecting.containsKey(k)) return;
        cache.load(() -> {
            if (onChanged == null || !login.isCurrent()) return;
            if (hasTranslation(m, target(account))) {
                onChanged.run(m);
                return;
            }
            detect(m, () -> onChanged.run(m));
        });
    }

    private void detect(TLRPC.Message m, Runnable then) {
        if (onChanged == null || !login.isCurrent()) return;
        final String k = key(m);
        if (languages.containsKey(k)) {
            then.run();
            return;
        }
        ArrayList<Runnable> waiting = detecting.get(k);
        if (waiting != null) {
            // already being detected (ahead of the screen): this waits on the same answer
            waiting.add(then);
            return;
        }
        if (m.originalLanguage != null) {
            languages.put(k, normalize(m.originalLanguage));
            then.run();
            return;
        }
        final String to = target(account);
        final ArrayList<Runnable> pending = new ArrayList<>();
        final Utilities.Callback<String> done = result -> {
            if (!login.isCurrent() || detecting.get(k) != pending) return;
            String lang = normalize(result);
            if ((lang.isEmpty() || "und".equals(lang)) && mostlyOtherScript(m.message, to)) {
                // the detector gave up on a short, mixed post: its script's main language, or one with no name
                lang = scriptLanguage(m.message);
            }
            languages.put(k, lang);
            ArrayList<Runnable> all = detecting.remove(k);
            if (all != null) for (Runnable r : all) r.run();
        };
        pending.add(then);
        detecting.put(k, pending);
        try {
            LanguageDetector.detectLanguage(m.message,
                result -> AndroidUtilities.runOnUIThread(() -> done.run(result)),
                error -> AndroidUtilities.runOnUIThread(() -> done.run("")));
        } catch (Exception e) {
            done.run("");
        }
    }

    private static String scriptLanguage(String text) {
        int cyrillic = 0, arabic = 0, han = 0;
        for (int i = 0; i < text.length(); i++) {
            char c = text.charAt(i);
            if (!Character.isLetter(c)) continue;
            Character.UnicodeScript script = Character.UnicodeScript.of(c);
            if (script == Character.UnicodeScript.CYRILLIC) cyrillic++;
            else if (script == Character.UnicodeScript.ARABIC) arabic++;
            else if (script == Character.UnicodeScript.HAN) han++;
        }
        int top = Math.max(cyrillic, Math.max(arabic, han));
        if (top == 0) return UNKNOWN;
        return top == cyrillic ? "ru" : top == arabic ? "ar" : "zh";
    }

    /** Whether most letters of the text are outside the target's script (Latin or not). */
    private static boolean mostlyOtherScript(String text, String to) {
        int latin = 0, other = 0;
        for (int i = 0; i < text.length(); i++) {
            char c = text.charAt(i);
            if (!Character.isLetter(c)) continue;
            if (Character.UnicodeScript.of(c) == Character.UnicodeScript.LATIN) latin++; else other++;
        }
        boolean latinTarget = !"ru".equals(to) && !"uk".equals(to) && !"ar".equals(to) && !"fa".equals(to) && !"zh".equals(to) && !"ja".equals(to) && !"ko".equals(to);
        int total = latin + other;
        return total >= 8 && (latinTarget ? other > total * .5f : latin > total * .5f);
    }

    private void flush() {
        flush = null;
        if (onChanged == null || !login.isCurrent()) return;
        queuedChars = 0;
        final String to = target(account);
        ArrayList<TLRPC.Message> posts = new ArrayList<>(queue);
        queue.clear();
        for (ArrayList<TLRPC.Message> batch : batches(posts)) send(batch, to);
    }

    private static ArrayList<ArrayList<TLRPC.Message>> batches(List<TLRPC.Message> posts) {
        ArrayList<ArrayList<TLRPC.Message>> result = new ArrayList<>();
        ArrayList<TLRPC.Message> batch = new ArrayList<>();
        int chars = 0;
        for (TLRPC.Message m : posts) {
            int length = m.message == null ? 0 : m.message.length();
            if (!batch.isEmpty() && (batch.size() >= BATCH || chars + length > BATCH_CHARS)) {
                result.add(batch);
                batch = new ArrayList<>();
                chars = 0;
            }
            batch.add(m);
            chars += length;
        }
        if (!batch.isEmpty()) result.add(batch);
        return result;
    }

    private void send(ArrayList<TLRPC.Message> posts, String to) {
        if (!login.isCurrent()) return;
        final Batch batch = new Batch(posts, to);
        TL_feed.TL_feed_translatePosts req = new TL_feed.TL_feed_translatePosts();
        for (TLRPC.Message m : posts) {
            translating.add(cacheKey(m, to));
            TL_feed.TL_inputFeedPost post = new TL_feed.TL_inputFeedPost();
            post.peer = MessagesController.getInstance(account).getInputPeer(MessageObject.getDialogId(m));
            post.msg_id = m.id;
            req.posts.add(post);
        }
        req.to_lang = to;
        sending.add(batch);
        batch.requestId = ConnectionsManager.getInstance(account).sendRequest(req, (response, error) -> AndroidUtilities.runOnUIThread(() -> {
            sending.remove(batch);
            if (onChanged == null || batch.cancelled || !login.isCurrent()) return;
            ArrayList<TLRPC.TL_textWithEntities> result = response instanceof TLRPC.TL_messages_translateResult ? ((TLRPC.TL_messages_translateResult) response).result : null;
            if (error != null) {
                FileLog.d("news translate: " + error.text);
                if (error.text != null && (error.text.contains("QUOTA") || error.text.contains("PREMIUM") || error.text.contains("FLOOD"))) stopped = true;
            }
            for (int i = 0; i < posts.size(); i++) {
                final String ck = batch.keys[i];
                // a post that left the list was let go: a later request may have it now
                if (!batch.live.contains(ck)) continue;
                TLRPC.Message m = posts.get(i);
                translating.remove(ck);
                // in the posts' order; an empty text for a post the server couldn't read
                TLRPC.TL_textWithEntities text = result != null && i < result.size() ? result.get(i) : null;
                if (text == null || TextUtils.isEmpty(text.text) || TextUtils.equals(text.text, m.message)) {
                    // no translation, or the request failed: remembered, not asked again; the post shows as it is
                    untranslatable.add(ck);
                } else {
                    m.translatedText = text;
                    m.translatedToLanguage = to;
                    cache.put(ck, languages.get(key(m)), text);
                }
                onChanged.run(m);
            }
        }));
    }

    /**
     * For you's list now holds only these posts (by key): the others were refreshed away or removed. Their queued or
     * requested translations are dropped, and a request none of whose posts is left is cancelled.
     */
    public void retain(java.util.Set<String> present) {
        if (!login.isCurrent()) return;
        shownOriginal.retainAll(present);
        languages.keySet().retainAll(present);
        detecting.keySet().retainAll(present);
        java.util.Iterator<String> failed = untranslatable.iterator();
        while (failed.hasNext()) {
            String id = failed.next();
            int split = id.lastIndexOf('_');
            if (split < 0 || !present.contains(id.substring(0, split))) failed.remove();
        }
        final String to = target(account);
        for (int i = queue.size() - 1; i >= 0; i--) {
            TLRPC.Message m = queue.get(i);
            if (present.contains(key(m))) continue;
            queue.remove(i);
            translating.remove(cacheKey(m, to));
            queuedChars -= m.message == null ? 0 : m.message.length();
        }
        if (queue.isEmpty()) {
            queuedChars = 0;
            if (flush != null) {
                AndroidUtilities.cancelRunOnUIThread(flush);
                flush = null;
            }
        }
        for (int b = sending.size() - 1; b >= 0; b--) {
            Batch batch = sending.get(b);
            for (int i = 0; i < batch.posts.size(); i++) {
                final String ck = batch.keys[i];
                if (!batch.live.contains(ck) || present.contains(key(batch.posts.get(i)))) continue;
                batch.live.remove(ck);
                translating.remove(ck);
            }
            if (batch.live.isEmpty()) {
                // every post of it is gone: the request itself goes
                batch.cancelled = true;
                sending.remove(b);
                ConnectionsManager.getInstance(account).cancelRequest(batch.requestId, true);
            }
        }
    }

    // MARK: the device's translations

    private static class Translation {
        String from;
        TLRPC.TL_textWithEntities text;
    }

    /** The last translations, by post, edit and target language, kept in a file per account. */
    private static class Cache {
        private static final int MAX = 600;
        private static final int MAX_BYTES = 8 * 1024 * 1024;
        // A page or a queued load/save may still own the cache. Release only the
        // static pin, keeping the same instance discoverable while it is in use.
        private static final class Slot extends java.lang.ref.WeakReference<Cache> {
            Cache pinned;

            Slot(Cache cache) {
                super(cache);
                pinned = cache;
            }

            Cache current() {
                return pinned != null ? pinned : get();
            }
        }
        private static final Slot[] instances = new Slot[UserConfig.MAX_ACCOUNT_COUNT];

        static synchronized void trimInactive() {
            for (int account = 0; account < instances.length; account++) {
                if (instances[account] != null && account != UserConfig.selectedAccount) {
                    instances[account].pinned = null;
                }
            }
        }

        static synchronized Cache get(LocalAccountSession login) {
            int account = login.account();
            Slot slot = instances[account];
            Cache cache = slot == null ? null : slot.current();
            if (cache == null || !cache.login.equals(login)) {
                cache = new Cache(login);
                instances[account] = new Slot(cache);
            } else {
                slot.pinned = cache;
            }
            return cache;
        }

        static synchronized void forgetRetired(int account) {
            Cache retired = instances[account] == null ? null : instances[account].current();
            if (retired != null && retired.login.isCurrent()) return;
            instances[account] = null;
            if (retired != null && retired.save != null) AndroidUtilities.cancelRunOnUIThread(retired.save);
            Utilities.globalQueue.postRunnable(() -> {
                File cache = fileFor(account);
                cache.delete();
                new File(cache.getPath() + ".tmp").delete();
            });
        }

        private final LocalAccountSession login;
        private final LinkedHashMap<String, Translation> entries = new LinkedHashMap<String, Translation>(64, .75f, true) {
            @Override
            protected boolean removeEldestEntry(Map.Entry<String, Translation> eldest) {
                return size() > MAX;
            }
        };
        private boolean loaded, loading;
        private final ArrayList<Runnable> waiting = new ArrayList<>();
        private Runnable save;

        private Cache(LocalAccountSession login) {
            this.login = login;
        }

        private File file() {
            return fileFor(login.account());
        }

        private static File fileFor(int account) {
            // One replaceable cache per slot. The header authenticates neither contents nor identity,
            // but prevents mixing data from different owners. Older unscoped files are never imported.
            return new File(ApplicationLoader.applicationContext.getCacheDir(), "news_translations_v2_" + account + ".dat");
        }

        void load(Runnable then) {
            if (!login.isCurrent()) return;
            if (loaded) {
                if (then != null) then.run();
                return;
            }
            if (then != null) waiting.add(then);
            if (loading) return;
            loading = true;
            Utilities.globalQueue.postRunnable(() -> {
                final LinkedHashMap<String, Translation> read = new LinkedHashMap<>();
                try {
                    File f = file();
                    if (login.isCurrent() && f.isFile() && f.length() <= MAX_BYTES) {
                        SerializedData data = new SerializedData(f);
                        int version = data.readInt32(false);
                        int count = version == 2 && data.readInt64(false) == login.owner()
                                ? Math.min(MAX, data.readInt32(false)) : 0;
                        for (int i = 0; i < count; i++) {
                            String key = data.readString(false);
                            Translation e = new Translation();
                            e.from = data.readString(false);
                            e.text = TLRPC.TL_textWithEntities.TLdeserialize(data, data.readInt32(false), false);
                            if (key != null && e.text != null) read.put(key, e);
                        }
                        data.cleanup();
                    }
                } catch (Exception e) {
                    FileLog.e(e);
                }
                AndroidUtilities.runOnUIThread(() -> {
                    if (!login.isCurrent()) {
                        waiting.clear();
                        return;
                    }
                    for (Map.Entry<String, Translation> e : read.entrySet()) if (!entries.containsKey(e.getKey())) entries.put(e.getKey(), e.getValue());
                    loaded = true;
                    loading = false;
                    ArrayList<Runnable> run = new ArrayList<>(waiting);
                    waiting.clear();
                    for (Runnable r : run) r.run();
                });
            });
        }

        Translation get(String key) {
            return entries.get(key);
        }

        void put(String key, String from, TLRPC.TL_textWithEntities text) {
            Translation e = new Translation();
            e.from = from == null ? "" : from;
            e.text = text;
            entries.put(key, e);
            if (save != null) AndroidUtilities.cancelRunOnUIThread(save);
            AndroidUtilities.runOnUIThread(save = this::save, 2000);
        }

        private void save() {
            save = null;
            if (!login.isCurrent()) return;
            final ArrayList<Map.Entry<String, Translation>> copy = new ArrayList<>();
            for (Map.Entry<String, Translation> e : entries.entrySet()) {
                copy.add(new java.util.AbstractMap.SimpleImmutableEntry<>(e));
            }
            Utilities.globalQueue.postRunnable(() -> {
                if (!login.isCurrent()) return;
                File tmp = new File(file().getPath() + ".tmp");
                SerializedData data = null;
                try {
                    // Entries are LRU ordered. Keep the newest suffix that actually fits.
                    int start = copy.size(), bytes = 16;
                    while (start > 0) {
                        Map.Entry<String, Translation> e = copy.get(start - 1);
                        SerializedData size = new SerializedData(true);
                        size.writeString(e.getKey());
                        size.writeString(e.getValue().from);
                        e.getValue().text.serializeToStream(size);
                        if (size.length() > MAX_BYTES - bytes) break;
                        bytes += size.length();
                        start--;
                    }
                    data = new SerializedData(bytes);
                    data.writeInt32(2);
                    data.writeInt64(login.owner());
                    data.writeInt32(copy.size() - start);
                    for (int i = start; i < copy.size(); i++) {
                        Map.Entry<String, Translation> e = copy.get(i);
                        data.writeString(e.getKey());
                        data.writeString(e.getValue().from);
                        e.getValue().text.serializeToStream(data);
                    }
                    if (data.length() > MAX_BYTES || !login.isCurrent()) return;
                    try (FileOutputStream out = new FileOutputStream(tmp)) {
                        out.write(data.toByteArray());
                    }
                    if (login.isCurrent() && !tmp.renameTo(file())) FileLog.d("news translations: can't save");
                } catch (Exception e) {
                    FileLog.e(e);
                } finally {
                    if (data != null) data.cleanup();
                    if (tmp.exists()) tmp.delete();
                }
            });
        }
    }
}
