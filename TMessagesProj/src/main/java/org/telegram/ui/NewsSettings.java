package org.telegram.ui;

import android.content.SharedPreferences;
import android.os.Looper;
import android.text.TextUtils;
import android.util.Base64;

import org.telegram.messenger.AccountInstance;
import org.telegram.messenger.AndroidUtilities;
import org.telegram.messenger.ChatObject;
import org.telegram.messenger.FileLog;
import org.telegram.messenger.LocalAccountSession;
import org.telegram.messenger.WegramLocal;
import org.telegram.messenger.WegramNewsFollowing;
import org.telegram.messenger.MessagesController;
import org.telegram.messenger.MessagesStorage;
import org.telegram.messenger.NotificationCenter;
import org.telegram.messenger.UserConfig;
import org.telegram.messenger.Utilities;
import org.telegram.tgnet.ConnectionsManager;
import org.telegram.tgnet.SerializedData;
import org.telegram.tgnet.TLRPC;
import org.telegram.tgnet.TLObject;
import org.telegram.tgnet.tl.TL_feed;

import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Set;

/**
 * [NEWS-SETTINGS] A server snapshot may refresh only fields with no pending local changes.
 * Sources, translation, tab and interests have independent acknowledgements, even when a
 * save returns a snapshot of all settings. Changes are sent through the native requests:
 * - Added's sources (archive, folders) through feed.getFeed with settings: FeedSourcesSettings;
 * - For you's translation through feed.setForYouSettings;
 * - the last tab through feed.setSelectedTab;
 * - hidden channels through feed.setChannelHidden (the list itself stays on the server).
 * NotificationCenter.newsSettingsUpdated follows a server answer that changed the cache. UI thread.
 */
public class NewsSettings implements NotificationCenter.NotificationCenterDelegate {

    /** Added's sources card: none, the archive question, the folders question. */
    public static final int CARD_NONE = 0, CARD_ARCHIVE = 1, CARD_FOLDERS = 2;

    private static final String CACHE_KEY = "news_settings_cache";
    private static final String INTERESTS_KEY = "news_interests_cache";
    private static final NewsSettings[] instances = new NewsSettings[UserConfig.MAX_ACCOUNT_COUNT];

    private static final String PENDING_KEY = "news_pending_settings";
    private static final int SOURCES = 1, TRANSLATION = 2, TAB = 4, INTERESTS = 8;
    // Saving starts when the user confirms the card or leaves the settings page.
    private int editing, pending;
    private final java.util.HashMap<Integer, Object> saving = new java.util.HashMap<>();
    private Runnable interestSaveSuperseded;
    private long revision, interestsRevision;
    private boolean observingReconnect;

    private final LocalAccountSession login;
    private final SharedPreferences preferences;

    private NewsSettings(LocalAccountSession login) {
        this.login = login;
        // Keep legacy slot-only cache files untouched. Only Telegram can repopulate the new cache.
        preferences = WegramLocal.settings("native_news", login.owner());
        if (login.isCurrent()) read();
    }

    private static synchronized NewsSettings get(int account) {
        NewsSettings cached = instances[account];
        if (cached == null || !cached.login.isCurrent()) {
            cached = new NewsSettings(LocalAccountSession.capture(account));
            instances[account] = cached;
        }
        return cached;
    }

    static SharedPreferences preferences(int account) {
        return get(account).preferences;
    }

    public static synchronized void onLogout(int account) {
        NewsSettings old = instances[account];
        if (old != null && !old.login.isCurrent()) instances[account] = null;
        NewsTranslator.onLogout(account);
    }

    // the defaults until a server answer is cached: translation is off
    private boolean includeArchive = true;
    private final HashSet<Integer> folders = new HashSet<>();
    private boolean openAdded;
    private boolean translateEnabled;
    /** For you's target; null: the app's language (kept while translation is off, the server has none then) */
    private String translateTarget;
    /** Don't translate; null: the server has no list yet */
    private HashSet<String> skipped;
    /** channels hidden from For you this session (the server keeps the list), so For you leaves them out at once */
    private final ArrayList<Long> hidden = new ArrayList<>();
    private final java.util.HashMap<Long, Object> pendingVisibility = new java.util.HashMap<>();

    // MARK: the cache

    private void read() {
        String value = preferences.getString(CACHE_KEY, null);
        if (value == null) return;
        try {
            SerializedData data = new SerializedData(Base64.decode(value, Base64.DEFAULT));
            includeArchive = data.readBool(false);
            for (int i = 0, n = data.readInt32(false); i < n; i++) folders.add(data.readInt32(false));
            openAdded = data.readBool(false);
            translateEnabled = data.readBool(false);
            String to = data.readString(false);
            translateTarget = to.isEmpty() ? null : to;
            if (data.readBool(false)) {
                skipped = new HashSet<>();
                for (int i = 0, n = data.readInt32(false); i < n; i++) skipped.add(data.readString(false));
            }
            data.cleanup();
            pending = preferences.getInt(PENDING_KEY, 0);
        } catch (Exception e) {
            FileLog.e(e);
        }
    }

    private void write(int account) {
        if (!login.isCurrent()) return;
        SerializedData data = new SerializedData();
        data.writeBool(includeArchive);
        data.writeInt32(folders.size());
        for (int id : folders) data.writeInt32(id);
        data.writeBool(openAdded);
        data.writeBool(translateEnabled);
        data.writeString(translateTarget == null ? "" : translateTarget);
        data.writeBool(skipped != null);
        if (skipped != null) {
            data.writeInt32(skipped.size());
            for (String code : skipped) data.writeString(code);
        }
        preferences.edit().putString(CACHE_KEY, Base64.encodeToString(data.toByteArray(), Base64.NO_WRAP))
                .putInt(PENDING_KEY, pending).apply();
        data.cleanup();
    }

    static long revision(int account) {
        return get(account).revision;
    }

    static void applySnapshot(int account, long owner, long session, long revision, TL_feed.FeedSettings settings) {
        LocalAccountSession login = new LocalAccountSession(account, owner, session);
        if (login.isCurrent() && get(account).revision == revision) apply(login, settings);
    }

    public static void apply(int account, TL_feed.FeedSettings settings) {
        apply(LocalAccountSession.capture(account), settings);
    }

    public static void apply(int account, long owner, long session, TL_feed.FeedSettings settings) {
        apply(new LocalAccountSession(account, owner, session), settings);
    }

    private static void apply(LocalAccountSession login, TL_feed.FeedSettings settings) {
        if (settings == null || !login.isCurrent()) return;
        if (Looper.myLooper() != Looper.getMainLooper()) {
            AndroidUtilities.runOnUIThread(() -> apply(login, settings));
            return;
        }
        int account = login.account();
        NewsSettings s = get(account);
        if (!s.login.equals(login)) return;
        // a choice made on another device answers the cards' questions
        if (settings.exclude_archive) NewsHints.setArchiveAnswered(account);
        if (!settings.filter_ids.isEmpty()) NewsHints.setFoldersAnswered(account);
        if (!TextUtils.isEmpty(settings.for_you_translate_to_lang)) NewsHints.setTranslateAnswered(account);
        int local = s.editing | s.pending;
        boolean include = (local & SOURCES) != 0 ? s.includeArchive : !settings.exclude_archive;
        HashSet<Integer> filter = new HashSet<>((local & SOURCES) != 0 ? s.folders : settings.filter_ids);
        boolean added = (local & TAB) != 0 ? s.openAdded : settings.open_added;
        String to = settings.for_you_translate_to_lang;
        boolean enabled = !TextUtils.isEmpty(to);
        HashSet<String> skip = settings.for_you_do_not_translate_langs == null ? null : new HashSet<>(settings.for_you_do_not_translate_langs);
        if ((local & TRANSLATION) != 0) {
            enabled = s.translateEnabled;
            to = s.translateTarget;
            skip = s.skipped;
        }
        boolean changed = include != s.includeArchive || !filter.equals(s.folders) || added != s.openAdded
            || enabled != s.translateEnabled || enabled && !TextUtils.equals(to, s.translateTarget)
            || (skip == null ? s.skipped != null : !skip.equals(s.skipped));
        if (!changed) return;
        s.includeArchive = include;
        s.folders.clear();
        s.folders.addAll(filter);
        s.openAdded = added;
        s.translateEnabled = enabled;
        if (enabled) s.translateTarget = to;
        s.skipped = skip;
        s.write(account);
        NotificationCenter.getInstance(account).postNotificationName(NotificationCenter.newsSettingsUpdated);
    }

    public static TL_feed.FeedSettings settingsOf(TL_feed.FeedMessages response) {
        if (response instanceof TL_feed.TL_feedMessages) return ((TL_feed.TL_feedMessages) response).settings;
        if (response instanceof TL_feed.TL_feedMessagesNotModified) return ((TL_feed.TL_feedMessagesNotModified) response).settings;
        return null;
    }

    // MARK: requests

    /** News opens: the full settings from the server. */
    public static void load(int account) {
        LocalAccountSession login = LocalAccountSession.capture(account);
        if (!login.isCurrent()) return;
        NewsSettings settings = get(account);
        settings.retryPending();
        long revision = settings.revision;
        ConnectionsManager.getInstance(account).sendRequest(new TL_feed.TL_feed_getSettings(), (response, error) -> {
            if (response instanceof TL_feed.FeedSettings) AndroidUtilities.runOnUIThread(() ->
                    applySnapshot(account, login.owner(), login.generation(), revision, (TL_feed.FeedSettings) response));
        });
    }

    private void edited(int group) {
        editing |= group;
        saving.remove(group); // An earlier acknowledgement cannot confirm a newer edit.
        revision++;
        write(login.account());
    }

    private void retryPending() {
        int account = login.account();
        if (pending == 0 || !login.isCurrent() || account != UserConfig.selectedAccount
                || !WegramNewsFollowing.canUseOfficialNews(account)) return;
        for (int group = SOURCES; group <= INTERESTS; group <<= 1) {
            if ((pending & group) != 0 && (editing & group) == 0 && !saving.containsKey(group)) save(group, null);
        }
    }

    @Override
    public void didReceivedNotification(int id, int account, Object... args) {
        if (id == NotificationCenter.didUpdateConnectionState && account == login.account() && pending != 0
                && login.isCurrent() && ConnectionsManager.getInstance(account).getConnectionState() == ConnectionsManager.ConnectionStateConnected) {
            retryPending();
        }
    }

    private void save(int group, Utilities.Callback<Boolean> done) {
        if (!login.isCurrent()) return;
        int account = login.account();
        TLObject request;
        if (group == SOURCES) {
            TL_feed.TL_feed_getFeed req = new TL_feed.TL_feed_getFeed();
            req.limit = 1;
            req.settings = new TL_feed.FeedSourcesSettings();
            req.settings.exclude_archive = !includeArchive;
            req.settings.filter_ids = new ArrayList<>(folders);
            request = req;
        } else if (group == TRANSLATION) {
            TL_feed.TL_feed_setForYouSettings req = new TL_feed.TL_feed_setForYouSettings();
            if (translateEnabled) req.translate_to_lang = NewsTranslator.target(account);
            req.do_not_translate_langs = skipped == null ? new ArrayList<>() : new ArrayList<>(skipped);
            request = req;
        } else if (group == TAB) {
            TL_feed.TL_feed_setSelectedTab req = new TL_feed.TL_feed_setSelectedTab();
            req.open_added = openAdded;
            request = req;
        } else {
            TL_feed.TL_interestCategories cached = getInterests(account);
            if (cached == null || cached.selected.isEmpty()) {
                if (done != null) done.run(false);
                return;
            }
            TL_feed.TL_feed_setInterestCategories req = new TL_feed.TL_feed_setInterestCategories();
            req.category_ids.addAll(cached.selected);
            request = req;
        }
        Object token = new Object();
        saving.put(group, token);
        editing &= ~group;
        pending |= group;
        revision++;
        write(account);
        ConnectionsManager.getInstance(account).sendRequest(request, (response, error) -> AndroidUtilities.runOnUIThread(() -> {
            if (!login.isCurrent() || saving.get(group) != token) return;
            saving.remove(group);
            if (group == INTERESTS) interestSaveSuperseded = null;
            boolean ok = error == null && (group == SOURCES
                    ? response instanceof TL_feed.FeedMessages && settingsOf((TL_feed.FeedMessages) response) != null
                    : group == INTERESTS ? response instanceof TLRPC.TL_boolTrue : response instanceof TL_feed.FeedSettings);
            if (ok) {
                // Never reapply the other fields in a save response. They can predate a concurrent save.
                pending &= ~group;
                revision++;
                if (group == INTERESTS) interestsRevision++;
                write(account);
            } else if (!observingReconnect) {
                observingReconnect = true;
                NotificationCenter.getInstance(account).addWeakObserver(this, NotificationCenter.didUpdateConnectionState);
            }
            if (done != null) done.run(ok);
        }));
    }

    public static void saveSources(int account, Utilities.Callback<Boolean> done) {
        get(account).save(SOURCES, done);
    }

    public static void saveForYou(int account, Utilities.Callback<Boolean> done) {
        get(account).save(TRANSLATION, done);
    }

    static void saveInterests(int account, Set<Integer> selected, Utilities.Callback<Boolean> done) {
        saveInterests(account, selected, done, null);
    }

    static void saveInterests(int account, Set<Integer> selected, Utilities.Callback<Boolean> done, Runnable onSuperseded) {
        NewsSettings s = get(account);
        if (!s.login.isCurrent()) return;
        TL_feed.TL_interestCategories cached = getInterests(account);
        if (cached == null || selected.isEmpty()) {
            if (done != null) done.run(false);
            return;
        }
        cached.selected = new ArrayList<>(selected);
        s.interestsRevision++;
        s.writeInterests(account);
        // The settings page can replace a pending feed-card save. Release the old UI
        // immediately, without treating its late acknowledgement as success or failure.
        Runnable previous = s.interestSaveSuperseded;
        s.interestSaveSuperseded = onSuperseded;
        s.save(INTERESTS, done);
        if (previous != null && s.login.isCurrent()) previous.run();
    }

    /** The user picked a News tab (not a page load or a search). */
    public static void setSelectedTab(int account, boolean added) {
        NewsSettings s = get(account);
        if (!s.login.isCurrent() || s.openAdded == added) return;
        s.openAdded = added;
        s.save(TAB, null);
    }

    /** Read all missing entities in one storage-queue query. Never overwrite a newer server answer. */
    static void loadCachedChannels(LocalAccountSession login, List<Long> channelIds, Runnable ready) {
        if (!login.isCurrent()) return;
        MessagesController controller = MessagesController.getInstance(login.account());
        ArrayList<Long> missing = new ArrayList<>();
        for (Long id : channelIds) {
            if (id != null && id > 0 && controller.getChat(id) == null) missing.add(id);
        }
        if (missing.isEmpty()) {
            ready.run();
            return;
        }
        MessagesStorage storage = MessagesStorage.getInstance(login.account());
        if (!storage.getStorageQueue().postRunnable(() -> {
            if (!login.isCurrent()) return;
            ArrayList<TLRPC.Chat> cached = storage.getChats(missing);
            AndroidUtilities.runOnUIThread(() -> {
                if (!login.isCurrent()) return;
                for (TLRPC.Chat chat : cached) {
                    if (controller.getChat(chat.id) == null) controller.putChat(chat, true);
                }
                ready.run();
            });
        })) ready.run();
    }

    /** Hides a channel from For you (and its search), or lets it back; this session's list follows at once. */
    public static void setChannelHidden(int account, long chatId, boolean hide, Utilities.Callback<TLRPC.TL_error> done) {
        NewsSettings settings = get(account);
        if (!settings.login.isCurrent() || account != UserConfig.selectedAccount) return;
        if (hide) addHiddenChannel(account, chatId);
        else removeHiddenChannel(account, chatId);
        Object change = new Object();
        settings.pendingVisibility.put(chatId, change);
        loadCachedChannels(settings.login, java.util.Collections.singletonList(chatId), () -> {
            if (!settings.login.isCurrent() || settings.pendingVisibility.get(chatId) != change) return;
            // The from-message variant of getInputChannel uses the selected account.
            TLRPC.InputChannel channel = account == UserConfig.selectedAccount
                    ? MessagesController.getInstance(account).getInputChannel(chatId) : null;
            if (channel == null || channel instanceof TLRPC.TL_inputChannelEmpty) {
                settings.pendingVisibility.remove(chatId);
                if (hide) removeHiddenChannel(account, chatId); else addHiddenChannel(account, chatId);
                if (done != null && account == UserConfig.selectedAccount) done.run(new TLRPC.TL_error(400, "CHANNEL_INVALID"));
                return;
            }
            TL_feed.TL_feed_setChannelHidden req = new TL_feed.TL_feed_setChannelHidden();
            req.channel = channel;
            req.hidden = hide;
            ConnectionsManager.getInstance(account).sendRequest(req, (response, error) -> AndroidUtilities.runOnUIThread(() -> {
                if (!settings.login.isCurrent() || settings.pendingVisibility.get(chatId) != change) return;
                settings.pendingVisibility.remove(chatId);
                if (error != null && hide && "HIDDEN_CHANNELS_LIMIT".equals(error.text)) removeHiddenChannel(account, chatId);
                if (error != null && !hide) addHiddenChannel(account, chatId);
                if (done != null && account == UserConfig.selectedAccount) done.run(error);
            }));
        });
    }

    // MARK: [NEWS-SOURCES]

    public static boolean includesArchive(int account) {
        return get(account).includeArchive;
    }

    public static void setIncludesArchive(int account, boolean include) {
        NewsHints.setArchiveAnswered(account);
        NewsSettings s = get(account);
        s.includeArchive = include;
        s.edited(SOURCES);
    }

    /** The folders whose channels Added shows (the server's filter_ids); empty: every channel. */
    public static HashSet<Integer> getShownFolders(int account) {
        return new HashSet<>(get(account).folders);
    }

    /**
     * The folders picked out of the offered ones. Every offered folder (or none) picked means no limit: an empty
     * filter_ids, every channel.
     */
    public static void setFolders(int account, Set<Integer> offered, Set<Integer> shown) {
        NewsHints.setFoldersAnswered(account);
        HashSet<Integer> filter = new HashSet<>(shown);
        if (filter.containsAll(offered)) filter.clear();
        NewsSettings s = get(account);
        s.folders.clear();
        s.folders.addAll(filter);
        s.edited(SOURCES);
    }

    /** Broadcast channels in the archive (folder 1), as far as the dialogs are loaded. */
    public static int countArchivedChannels(int account) {
        MessagesController controller = MessagesController.getInstance(account);
        int count = 0;
        ArrayList<TLRPC.Dialog> dialogs = controller.getDialogs(1);
        if (dialogs == null) return 0;
        for (TLRPC.Dialog dialog : dialogs) {
            if (dialog == null || dialog.id >= 0) continue;
            TLRPC.Chat chat = controller.getChat(-dialog.id);
            if (ChatObject.isChannelAndNotMegaGroup(chat) && !ChatObject.isNotInChat(chat)) count++;
        }
        return count;
    }

    /**
     * Whether a folder is offered as a source for Added: one of the user's own folders (not All Chats, not locked)
     * made of picked chats. A folder that picks chats by kind or state (Unread, Unmuted, Channels, Contacts, Bots…)
     * is left out.
     */
    public static boolean isSourceFolder(MessagesController.DialogFilter filter) {
        if (filter == null || filter.isDefault() || filter.locked) return false;
        int rules = MessagesController.DIALOG_FILTER_FLAG_ALL_CHATS
            | MessagesController.DIALOG_FILTER_FLAG_EXCLUDE_READ
            | MessagesController.DIALOG_FILTER_FLAG_EXCLUDE_MUTED;
        return (filter.flags & rules) == 0;
    }

    /** The user's source folders ({@link #isSourceFolder}) that hold at least one broadcast channel, in the folder tabs' order. */
    public static ArrayList<MessagesController.DialogFilter> foldersWithChannels(int account) {
        MessagesController controller = MessagesController.getInstance(account);
        AccountInstance instance = AccountInstance.getInstance(account);
        ArrayList<MessagesController.DialogFilter> result = new ArrayList<>();
        ArrayList<TLRPC.Dialog> all = new ArrayList<>(controller.getAllDialogs());
        for (MessagesController.DialogFilter filter : controller.getDialogFilters()) {
            if (!isSourceFolder(filter)) continue;
            for (TLRPC.Dialog dialog : all) {
                if (dialog == null || dialog.id >= 0) continue;
                TLRPC.Chat chat = controller.getChat(-dialog.id);
                if (!ChatObject.isChannelAndNotMegaGroup(chat)) continue;
                if (filter.includesDialog(instance, dialog.id, dialog, true)) {
                    result.add(filter);
                    break;
                }
            }
        }
        return result;
    }

    /**
     * Whether Added leaves out this channel's posts (as the server does, for posts already on screen): an archived
     * channel when the archive is out, a channel in none of the picked folders. A channel added to News by hand
     * (in_news) always stays.
     */
    public static boolean isExcludedFromAdded(int account, long dialogId) {
        MessagesController controller = MessagesController.getInstance(account);
        TLRPC.Chat chat = controller.getChat(-dialogId);
        if (chat == null || chat.in_news) return false;
        TLRPC.Dialog dialog = controller.dialogs_dict.get(dialogId);
        if (dialog == null) return false;
        if (dialog.folder_id == 1 && !includesArchive(account)) return true;
        HashSet<Integer> shown = get(account).folders;
        if (shown.isEmpty()) return false;
        AccountInstance instance = AccountInstance.getInstance(account);
        for (MessagesController.DialogFilter filter : controller.getDialogFilters()) {
            if (filter == null || !shown.contains(filter.id)) continue;
            if (filter.includesDialog(instance, dialogId, dialog, true)) return false;
        }
        return true;
    }

    // MARK: the open tab

    /** The tab News opens on: Added if the user left it there, else For you. */
    public static boolean isOpenAdded(int account) {
        return get(account).openAdded;
    }

    // MARK: [NEWS-TRANSLATE]

    public static boolean isTranslateEnabled(int account) {
        return get(account).translateEnabled;
    }

    /** Saved with saveForYou; answered: the For you card's question is answered. */
    public static void setTranslate(int account, boolean answered, boolean enabled) {
        if (answered) NewsHints.setTranslateAnswered(account);
        NewsSettings s = get(account);
        if (enabled == s.translateEnabled) return;
        s.translateEnabled = enabled;
        s.edited(TRANSLATION);
    }

    /** The language News translates into; null = the app's language. */
    public static String getTranslateTarget(int account) {
        return get(account).translateTarget;
    }

    public static void setTranslateTarget(int account, String code) {
        NewsSettings s = get(account);
        s.translateTarget = code;
        s.edited(TRANSLATION);
    }

    /** Languages (ISO 639-1) never translated in For you: the server's list; null until it has one. */
    public static HashSet<String> getSkippedLanguages(int account) {
        HashSet<String> skipped = get(account).skipped;
        return skipped == null ? null : new HashSet<>(skipped);
    }

    public static void setSkippedLanguages(int account, Set<String> codes) {
        NewsSettings s = get(account);
        s.skipped = new HashSet<>(codes);
        s.edited(TRANSLATION);
    }

    /**
     * What Don't translate starts with when translation is turned on: the languages of the device's keyboards, less
     * the target; the device's language when no keyboard names one.
     */
    public static HashSet<String> defaultSkippedLanguages(int account) {
        HashSet<String> set = new HashSet<>();
        try {
            android.view.inputmethod.InputMethodManager imm = (android.view.inputmethod.InputMethodManager) org.telegram.messenger.ApplicationLoader.applicationContext.getSystemService(android.content.Context.INPUT_METHOD_SERVICE);
            for (android.view.inputmethod.InputMethodInfo method : imm.getEnabledInputMethodList()) {
                for (android.view.inputmethod.InputMethodSubtype subtype : imm.getEnabledInputMethodSubtypeList(method, true)) {
                    if (!"keyboard".equals(subtype.getMode())) continue;
                    String tag = android.os.Build.VERSION.SDK_INT >= 24 && !TextUtils.isEmpty(subtype.getLanguageTag()) ? subtype.getLanguageTag() : subtype.getLocale();
                    String code = NewsTranslator.normalize(tag);
                    if (!code.isEmpty() && org.telegram.ui.Components.TranslateAlert2.languageName(code) != null) set.add(code);
                }
            }
        } catch (Exception e) {
            FileLog.e(e);
        }
        if (set.isEmpty()) set.add(NewsActivity.systemLanguage());
        set.remove(NewsTranslator.target(account));
        return set;
    }

    // MARK: [NEWS-SETTINGS] hidden channels, as far as this session knows

    public static ArrayList<Long> getHiddenChannels(int account) {
        return new ArrayList<>(get(account).hidden);
    }

    public static void addHiddenChannel(int account, long chatId) {
        ArrayList<Long> hidden = get(account).hidden;
        hidden.remove(chatId);
        hidden.add(0, chatId);
    }

    public static void setHiddenChannels(int account, List<Long> chatIds) {
        ArrayList<Long> hidden = get(account).hidden;
        hidden.clear();
        hidden.addAll(chatIds);
    }

    public static void removeHiddenChannel(int account, long chatId) {
        get(account).hidden.remove(chatId);
    }

    // MARK: interests

    /** the last feed.getInterestCategories answer, with the selection as last saved; null: none yet */
    private TL_feed.TL_interestCategories interests;
    private boolean interestsRead;

    /** The cached interests (the topics and the selected ones), shown until the server answers; null: none cached. */
    public static TL_feed.TL_interestCategories getInterests(int account) {
        NewsSettings s = get(account);
        if (!s.interestsRead) {
            s.interestsRead = true;
            String value = s.preferences.getString(INTERESTS_KEY, null);
            if (value != null) {
                try {
                    SerializedData data = new SerializedData(Base64.decode(value, Base64.DEFAULT));
                    TL_feed.InterestCategories cached = TL_feed.InterestCategories.TLdeserialize(data, data.readInt32(false), false);
                    if (cached instanceof TL_feed.TL_interestCategories) s.interests = (TL_feed.TL_interestCategories) cached;
                    data.cleanup();
                } catch (Exception e) {
                    FileLog.e(e);
                }
            }
        }
        return s.interests;
    }

    static long interestsRevision(int account) {
        return get(account).interestsRevision;
    }

    /** Keep the current selection when this request started before the last local edit. */
    static void setInterests(int account, long revision, TL_feed.TL_interestCategories interests) {
        if (interests == null) return;
        NewsSettings s = get(account);
        if ((s.pending & INTERESTS) != 0 || s.interestsRevision != revision) {
            TL_feed.TL_interestCategories cached = getInterests(account);
            if (cached != null) interests.selected = new ArrayList<>(cached.selected);
        }
        s.interestsRead = true;
        s.interests = interests;
        s.writeInterests(account);
    }

    private void writeInterests(int account) {
        if (!login.isCurrent()) return;
        SerializedData data = new SerializedData();
        interests.serializeToStream(data);
        preferences.edit().putString(INTERESTS_KEY, Base64.encodeToString(data.toByteArray(), Base64.NO_WRAP)).apply();
        data.cleanup();
    }

    /** AI first, then an order that wraps into three balanced rows; unknown topics after them. */
    private static final String[] INTEREST_ORDER = {"ai", "psychology", "politics", "crypto", "biotech", "games", "sport", "health", "inspiration"};

    public static ArrayList<TL_feed.InterestCategory> orderInterests(List<TL_feed.InterestCategory> categories) {
        ArrayList<TL_feed.InterestCategory> ordered = new ArrayList<>(), rest = new ArrayList<>(categories);
        for (String name : INTEREST_ORDER) {
            for (int i = 0; i < rest.size(); i++) {
                TL_feed.InterestCategory category = rest.get(i);
                if (category.title != null && category.title.trim().equalsIgnoreCase(name)) {
                    ordered.add(category);
                    rest.remove(i);
                    break;
                }
            }
        }
        ordered.addAll(rest);
        return ordered;
    }
}
