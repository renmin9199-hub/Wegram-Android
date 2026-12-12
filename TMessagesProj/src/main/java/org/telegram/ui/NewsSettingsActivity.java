package org.telegram.ui;

import static org.telegram.messenger.LocaleController.getString;

import android.content.Context;
import android.text.InputFilter;
import android.text.InputType;
import android.text.TextUtils;
import android.view.Gravity;
import android.view.View;
import android.widget.FrameLayout;

import androidx.recyclerview.widget.DefaultItemAnimator;
import androidx.recyclerview.widget.RecyclerView;

import org.telegram.messenger.AndroidUtilities;
import org.telegram.messenger.Emoji;
import org.telegram.messenger.MessagesController;
import org.telegram.messenger.NotificationCenter;
import org.telegram.messenger.R;
import org.telegram.messenger.UserConfig;
import org.telegram.messenger.Utilities;
import org.telegram.messenger.WegramNewsFollowing;
import org.telegram.tgnet.ConnectionsManager;
import org.telegram.tgnet.TLRPC;
import org.telegram.tgnet.tl.TL_feed;
import org.telegram.ui.ActionBar.AlertDialog;
import org.telegram.ui.ActionBar.Theme;
import org.telegram.ui.ActionBar.ThemeBind;
import org.telegram.ui.Cells.FeedPromptCell;
import org.telegram.ui.Components.BulletinFactory;
import org.telegram.ui.Components.CubicBezierInterpolator;
import org.telegram.ui.Components.EditTextBoldCursor;
import org.telegram.ui.Components.LayoutHelper;
import org.telegram.ui.Components.RecyclerListView;
import org.telegram.ui.Components.TranslateAlert2;
import org.telegram.ui.Components.UItem;
import org.telegram.ui.Components.UniversalAdapter;
import org.telegram.ui.Components.UniversalFragment;

import java.util.ArrayList;
import java.util.HashSet;
import java.util.List;
import java.util.Locale;

/**
 * [NEWS-SETTINGS] News Settings: interests, Added's sources, For you's translation and hidden channels, all on the server.
 * The page edits NewsSettings (the server's settings, in memory) and shows them loading until the server sends
 * them; as it closes, what changed is saved (interests with
 * feed.setInterestCategories, sources through feed.getFeed, translation with feed.setForYouSettings), and the feed's
 * "Settings saved" waits for all of them. Wegram's news following settings are saved on this device.
 */
public class NewsSettingsActivity extends UniversalFragment implements NotificationCenter.NotificationCenterDelegate {

    public interface Delegate {
        /** The page closed with a change: the feed shows it at once. */
        void onNewsSettingsChanged();
        /** Every change reached the server; sources: Added's sources were among them. */
        default void onNewsSettingsSaved(boolean sources) {}
    }

    private static final int ID_ARCHIVE = 1, ID_TRANSLATE = 2, ID_HIDDEN_PAGE = 3;
    /** every row needs its own id: the adapter's diff matches rows of a type by id (all spaces would be one row) */
    private static final int ID_TRANSLATE_HEADER = 10, ID_GAP_TRANSLATE = 11, ID_GAP_LANGUAGES = 12, ID_TOP = 13;
    private static final int ID_FOLLOWING_HEADER = 14, ID_FOLLOWING_WORDS = 15, ID_FOLLOWING_ALERTS = 16,
            ID_GAP_FOLLOWING = 17;
    private static final int MAX_FOLLOW_EDITOR_LENGTH = WegramNewsFollowing.MAX_WORDS
            * (WegramNewsFollowing.MAX_WORD_LENGTH + 2);

    /** how long rows wait for the rows sliding through their place: a moving row isn't seen through a fading one */
    private static final long SLIDE_WAIT = 150;


    /** the gap between islands without a caption */
    private static final int ISLAND_GAP = 14;

    private final Delegate delegate;
    private boolean changed, sourcesChanged, forYouChanged;
    private boolean nativeSettingsShown;
    private boolean nativeSettingsLoaded;
    private boolean followingSavePending;
    private long settingsOwner;
    private long settingsSession;

    private final ArrayList<TL_feed.InterestCategory> categories = new ArrayList<>();
    private final HashSet<Integer> interests = new HashSet<>(), savedInterests = new HashSet<>();
    private boolean categoriesLoaded;
    private final ArrayList<MessagesController.DialogFilter> folders = new ArrayList<>();
    private final HashSet<Integer> shownFolders = new HashSet<>();
    private org.telegram.ui.Components.TranslateAlert3.Header translateHeader;
    private final HashSet<String> skipped = new HashSet<>();
    /** hidden channels: the server's count */
    private int hiddenCount;

    public NewsSettingsActivity(Delegate delegate) {
        this.delegate = delegate;
    }

    @Override
    public boolean onFragmentCreate() {
        settingsOwner = getUserConfig().getClientUserId();
        settingsSession = getUserConfig().getLocalDataSession(settingsOwner);
        getNotificationCenter().addObserver(this, NotificationCenter.appConfigUpdated);
        getNotificationCenter().addObserver(this, NotificationCenter.currentUserPremiumStatusChanged);
        getNotificationCenter().addObserver(this, NotificationCenter.newsSettingsUpdated);
        NotificationCenter.getGlobalInstance().addObserver(this, NotificationCenter.reloadInterface);
        updateNativeSettingsAccess();
        return super.onFragmentCreate();
    }

    private void loadNativeSettings() {
        nativeSettingsLoaded = true;
        folders.addAll(NewsSettings.foldersWithChannels(currentAccount));
        if (folders.isEmpty()) {
            // no folder holds a channel yet: all source folders are listed
            for (MessagesController.DialogFilter filter : getMessagesController().getDialogFilters()) {
                if (NewsSettings.isSourceFolder(filter)) folders.add(filter);
            }
        }
        // the server's filter_ids; none means every channel: every folder ticked
        HashSet<Integer> filter = NewsSettings.getShownFolders(currentAccount);
        for (MessagesController.DialogFilter folder : folders) {
            if (filter.isEmpty() || filter.contains(folder.id)) shownFolders.add(folder.id);
        }
        HashSet<String> skip = NewsSettings.getSkippedLanguages(currentAccount);
        if (skip != null) skipped.addAll(skip);
        else skipped.addAll(NewsSettings.defaultSkippedLanguages(currentAccount));
        loadHiddenCount();
        // the cached interests show at once; the server's answer then updates them
        TL_feed.TL_interestCategories cachedInterests = NewsSettings.getInterests(currentAccount);
        if (cachedInterests != null) showInterests(cachedInterests);
        // opened without News too (the tab's long press): the server's settings replace the cached ones
        NewsSettings.load(currentAccount);
        loadCategories();
    }

    private void updateNativeSettingsAccess() {
        boolean allowed = WegramNewsFollowing.canUseOfficialNews(currentAccount);
        if (nativeSettingsShown == allowed) {
            return;
        }
        nativeSettingsShown = allowed;
        if (allowed && !nativeSettingsLoaded) {
            loadNativeSettings();
        }
        if (listView != null) {
            listView.adapter.update(true);
        }
    }

    /** [NEWS-SETTINGS] Another session changed the settings: the page shows them, except what was changed here. */
    @Override
    public void didReceivedNotification(int id, int account, Object... args) {
        if (id == NotificationCenter.reloadInterface) {
            if (listView != null) {
                listView.adapter.update(true);
            }
            return;
        }
        if (id == NotificationCenter.appConfigUpdated || id == NotificationCenter.currentUserPremiumStatusChanged) {
            updateNativeSettingsAccess();
            return;
        }
        if (id != NotificationCenter.newsSettingsUpdated || !nativeSettingsLoaded) return;
        if (!sourcesChanged) {
            shownFolders.clear();
            HashSet<Integer> filter = NewsSettings.getShownFolders(currentAccount);
            for (MessagesController.DialogFilter folder : folders) {
                if (filter.isEmpty() || filter.contains(folder.id)) shownFolders.add(folder.id);
            }
        }
        if (!forYouChanged) {
            skipped.clear();
            HashSet<String> skip = NewsSettings.getSkippedLanguages(currentAccount);
            if (skip != null) skipped.addAll(skip);
            else skipped.addAll(NewsSettings.defaultSkippedLanguages(currentAccount));
        }
        if (listView != null) listView.adapter.update(true);
    }

    private void loadHiddenCount() {
        TL_feed.TL_feed_getHiddenChannels req = new TL_feed.TL_feed_getHiddenChannels();
        req.limit = 1;
        getConnectionsManager().sendRequest(req, (response, error) -> AndroidUtilities.runOnUIThread(() -> {
            if (!(response instanceof TL_feed.HiddenChannels)) return;
            int count = ((TL_feed.HiddenChannels) response).count;
            if (count == 0) NewsSettings.setHiddenChannels(currentAccount, new ArrayList<>());
            if (count == hiddenCount) return;
            hiddenCount = count;
            if (listView != null) listView.adapter.update(true);
        }));
    }

    private void loadCategories() {
        getConnectionsManager().sendRequest(new TL_feed.TL_feed_getInterestCategories(), (response, error) -> AndroidUtilities.runOnUIThread(() -> {
            if (!(response instanceof TL_feed.TL_interestCategories)) return;
            TL_feed.TL_interestCategories result = (TL_feed.TL_interestCategories) response;
            NewsSettings.setInterests(currentAccount, result);
            if (showInterests(result) && listView != null) listView.adapter.update(true);
        }));
    }

    /** Takes the topics and the selection (cached or the server's), keeping a selection changed here; whether anything changed. */
    private boolean showInterests(TL_feed.TL_interestCategories result) {
        ArrayList<TL_feed.InterestCategory> ordered = NewsSettings.orderInterests(result.categories);
        HashSet<Integer> selected = new HashSet<>(result.selected);
        boolean sameList = sameIds(ordered, categories);
        boolean untouched = interests.equals(savedInterests);
        if (sameList && categoriesLoaded && (!untouched || selected.equals(savedInterests))) return false;
        categories.clear();
        categories.addAll(ordered);
        if (untouched) {
            interests.clear();
            interests.addAll(selected);
        }
        savedInterests.clear();
        savedInterests.addAll(selected);
        categoriesLoaded = true;
        return true;
    }

    private static boolean sameIds(ArrayList<TL_feed.InterestCategory> a, ArrayList<TL_feed.InterestCategory> b) {
        if (a.size() != b.size()) return false;
        for (int i = 0; i < a.size(); i++) {
            TL_feed.InterestCategory x = a.get(i), y = b.get(i);
            if (x.id != y.id || !TextUtils.equals(x.title, y.title) || !TextUtils.equals(x.emoji, y.emoji) || x.emoji_document_id != y.emoji_document_id) return false;
        }
        return true;
    }

    @Override
    protected boolean useSimpleActionBar() {
        return true;
    }

    @Override
    public View createView(Context context) {
        setHasOwnBackground(true);
        fragmentView = super.createView(context);
        listView.setSections();
        listView.setSectionsDrawBackground(true);
        listView.setItemAnimator(createItemAnimator());
        return fragmentView;
    }

    /**
     * The list's animator, but added rows fade in once the rows below have slid past their place and rows below slide
     * up once the removed rows faded out: the rows are transparent over the sections, so a row sliding through a fading
     * one (the archive toggle through "Don't translate posts in") shows through it.
     */
    private DefaultItemAnimator createItemAnimator() {
        DefaultItemAnimator animator = new DefaultItemAnimator() {
            @Override
            protected long getMoveAnimationDelay() {
                return SLIDE_WAIT;
            }
            @Override
            protected long getAddAnimationDelay(long removeDuration, long moveDuration, long changeDuration) {
                return (removeDuration > 0 ? SLIDE_WAIT : 0) + (moveDuration > 0 || changeDuration > 0 ? SLIDE_WAIT : 0);
            }
            @Override
            protected void onMoveAnimationUpdate(RecyclerView.ViewHolder holder) {
                super.onMoveAnimationUpdate(holder);
                if (listView != null) listView.invalidate();
            }
            @Override
            protected void onRemoveAnimationUpdate(RecyclerView.ViewHolder holder) {
                super.onRemoveAnimationUpdate(holder);
                if (listView != null) listView.invalidate();
            }
            @Override
            protected void onAddAnimationUpdate(RecyclerView.ViewHolder holder) {
                super.onAddAnimationUpdate(holder);
                if (listView != null) listView.invalidate();
            }
            @Override
            protected void onChangeAnimationUpdate(RecyclerView.ViewHolder holder) {
                super.onChangeAnimationUpdate(holder);
                if (listView != null) listView.invalidate();
            }
        };
        animator.setSupportsChangeAnimations(false);
        animator.setDelayAnimations(true);
        animator.setInterpolator(CubicBezierInterpolator.EASE_OUT_QUINT);
        animator.setDurations(350);
        return animator;
    }

    @Override
    protected RecyclerListView getListViewForSimpleGlass() {
        return listView;
    }

    @Override
    public boolean isSupportEdgeToEdge() {
        return true;
    }

    @Override
    protected CharSequence getTitle() {
        return getString(R.string.NewsSettings);
    }

    @Override
    protected void fillItems(ArrayList<UItem> items, UniversalAdapter adapter) {
        // the list keeps its first row in place as rows are added above it: an empty first row makes the interests,
        // added on top once loaded, slide in on screen instead of above it
        items.add(UItem.asSpace(ID_TOP, 0));
        // the interests island shows once they are known: cached, else once the server sent them
        if (nativeSettingsShown && categoriesLoaded && !categories.isEmpty()) {
            items.add(UItem.asHeader(getString(R.string.NewsSettingsInterests)));
            FeedPromptCell.Prompt block = chipBlock("interests");
            for (TL_feed.InterestCategory category : categories) {
                FeedPromptCell.ChipSpec chip = new FeedPromptCell.ChipSpec(String.valueOf(category.id), category.title, category.emoji);
                chip.emojiDocumentId = category.emoji_document_id;
                block.chips.add(chip);
                if (interests.contains(category.id)) block.selected.add(chip.id);
            }
            block.onChip = id -> {
                if (!nativeSettingsShown) return;
                int categoryId = Integer.parseInt(id);
                if (!interests.remove(categoryId)) interests.add(categoryId);
                changed();
            };
            items.add(FeedPromptCell.Factory.of(block));
            items.add(UItem.asShadow(getString(R.string.NewsSettingsInterestsInfo)));
        }

        items.add(UItem.asHeader(ID_FOLLOWING_HEADER, WegramUi.text(getContext(), R.string.WgNewsFollowingTitle)));
        items.add(UItem.asSettingsCell(ID_FOLLOWING_WORDS, WegramUi.text(getContext(), R.string.WgNewsFollowingWords),
                String.valueOf(WegramNewsFollowing.getWords(currentAccount).size())));
        items.add(UItem.asCheck(ID_FOLLOWING_ALERTS, WegramUi.text(getContext(), R.string.WgNewsFollowingAlerts))
                .setChecked(WegramNewsFollowing.areAlertsEnabled(currentAccount)));
        if (!nativeSettingsShown) {
            return;
        }
        items.add(UItem.asSpace(ID_GAP_FOLLOWING, AndroidUtilities.dp(ISLAND_GAP)));

        // The island's header includes the translation target selector.
        boolean translate = NewsSettings.isTranslateEnabled(currentAccount);
        items.add(UItem.asCustom(ID_TRANSLATE_HEADER, translateHeader()));
        items.add(UItem.asCheck(ID_TRANSLATE, getString(R.string.NewsSettingsTranslatePosts)).setChecked(translate));
        items.add(UItem.asSpace(ID_GAP_TRANSLATE, AndroidUtilities.dp(ISLAND_GAP)));
        if (translate) {
            items.add(UItem.asHeader(getString(R.string.NewsTranslateSkip)));
            FeedPromptCell.Prompt block = chipBlock("languages");
            NewsActivity.addDontTranslateChips(block, currentAccount, skipped);
            block.onChip = code -> {
                if (!nativeSettingsShown) return;
                if (code.equals(NewsTranslator.target(currentAccount))) return;
                if (NewsActivity.CHIP_MORE.equals(code)) {
                    NewsLanguageMenu.showMulti(this, FeedPromptCell.lastChip, NewsTranslator.target(currentAccount), skipped, set -> {
                        if (!nativeSettingsShown) return;
                        skipped.clear();
                        skipped.addAll(set);
                        NewsSettings.setSkippedLanguages(currentAccount, skipped);
                        forYouChanged = true;
                        changed();
                    });
                    return;
                }
                if (!skipped.remove(code)) skipped.add(code);
                NewsSettings.setSkippedLanguages(currentAccount, skipped);
                forYouChanged = true;
                changed();
            };
            items.add(FeedPromptCell.Factory.of(block));
            items.add(UItem.asSpace(ID_GAP_LANGUAGES, AndroidUtilities.dp(ISLAND_GAP)));
        }

        items.add(UItem.asCheck(ID_ARCHIVE, getString(R.string.NewsSettingsIncludeArchive)).setChecked(NewsSettings.includesArchive(currentAccount)));
        items.add(UItem.asShadow(getString(R.string.NewsSettingsIncludeArchiveInfo)));

        if (!folders.isEmpty()) {
            items.add(UItem.asHeader(getString(R.string.NewsSettingsFolders)));
            FeedPromptCell.Prompt block = chipBlock("folders");
            for (MessagesController.DialogFilter folder : folders) {
                block.chips.add(new FeedPromptCell.ChipSpec(String.valueOf(folder.id), folder.name, null));
                if (shownFolders.contains(folder.id)) block.selected.add(String.valueOf(folder.id));
            }
            block.onChip = id -> {
                if (!nativeSettingsShown) return;
                int folderId = Integer.parseInt(id);
                // the last folder stays: no folder at all would mean every channel
                if (shownFolders.contains(folderId) && shownFolders.size() == 1) return;
                if (!shownFolders.remove(folderId)) shownFolders.add(folderId);
                saveFolders();
                changed();
            };
            items.add(FeedPromptCell.Factory.of(block));
            items.add(UItem.asShadow(getString(R.string.NewsSettingsFoldersInfo)));
        }

        // shown only while something is hidden
        if (hiddenCount > 0) {
            items.add(UItem.asSettingsCell(ID_HIDDEN_PAGE, getString(R.string.NewsSettingsHidden), String.valueOf(hiddenCount)));
            items.add(UItem.asShadow(getString(R.string.NewsSettingsHiddenInfo)));
        }
    }

    private View translateHeader() {
        if (translateHeader == null) {
            translateHeader = new org.telegram.ui.Components.TranslateAlert3.Header(getContext(), getResourceProvider()) {
                @Override
                public void updateColors() {
                    super.updateColors();
                    text1View.setTextColor(org.telegram.ui.ActionBar.Theme.getColor(org.telegram.ui.ActionBar.Theme.key_windowBackgroundWhiteBlueHeader, getResourceProvider()));
                }
            };
            for (android.widget.TextView tv : new android.widget.TextView[] {translateHeader.text1View, translateHeader.text2View}) {
                tv.setTextSize(android.util.TypedValue.COMPLEX_UNIT_DIP, 15);
                tv.setTypeface(AndroidUtilities.bold());
            }
            translateHeader.setPadding(AndroidUtilities.dp(20), AndroidUtilities.dp(15), AndroidUtilities.dp(21), AndroidUtilities.dp(4));
            translateHeader.setLayoutParams(new android.view.ViewGroup.LayoutParams(android.view.ViewGroup.LayoutParams.MATCH_PARENT, android.view.ViewGroup.LayoutParams.WRAP_CONTENT));
        }
        String target = NewsTranslator.target(currentAccount);
        String name = TranslateAlert2.appLanguageNameCapital(target);
        translateHeader.set(getString(R.string.NewsSettingsTranslateTo) + " ", name == null ? target : name, null,
            v -> showTargetLanguages(translateHeader.layout2), false, null, null);
        translateHeader.updateColors();
        return translateHeader;
    }

    /** The target language menu, under the language selector lifted over the dim; a pick sets News's target. */
    private void showTargetLanguages(View anchor) {
        NewsLanguageMenu.showSingle(this, translateHeader != null ? translateHeader.layout2 : anchor, NewsTranslator.target(currentAccount), this::setTarget);
    }

    private void setTarget(String code) {
        if (!nativeSettingsShown) return;
        NewsSettings.setTranslateTarget(currentAccount, code);
        forYouChanged = true;
        changed();
    }

    private void saveFolders() {
        HashSet<Integer> offered = new HashSet<>();
        for (MessagesController.DialogFilter folder : folders) offered.add(folder.id);
        NewsSettings.setFolders(currentAccount, offered, shownFolders);
        sourcesChanged = true;
    }

    /** A block of the feed cards' chips for an island. */
    private static FeedPromptCell.Prompt chipBlock(String key) {
        FeedPromptCell.Prompt block = new FeedPromptCell.Prompt("settings_" + key, key);
        block.bare = true;
        return block;
    }

    private void changed() {
        changed = true;
        listView.adapter.update(true);
    }

    private boolean isCurrentSettingsSession() {
        return !isFinished && currentAccount == UserConfig.selectedAccount && settingsSession != 0
                && getUserConfig().getLocalDataSession(settingsOwner) == settingsSession;
    }

    private void editFollowingWords() {
        Context context = getContext();
        if (context == null || followingSavePending || !isCurrentSettingsSession()) {
            return;
        }
        EditTextBoldCursor editor = new EditTextBoldCursor(context);
        editor.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_MULTI_LINE | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS);
        editor.setTextSize(16);
        editor.setGravity(Gravity.START | Gravity.TOP);
        editor.setMinLines(4);
        editor.setMaxLines(9);
        editor.setHint(WegramUi.text(context, R.string.WgNewsFollowingWordsHint));
        editor.setHintTextColor(getThemedColor(Theme.key_dialogTextHint));
        ThemeBind.textColor(editor, Theme.key_dialogTextBlack, getResourceProvider());
        editor.setFilters(new InputFilter[]{(source, start, end, dest, dstart, dend) -> {
            if ((long) dest.length() - (dend - dstart) + (end - start) <= MAX_FOLLOW_EDITOR_LENGTH) {
                return null;
            }
            editor.setError(WegramUi.text(context, R.string.WgNewsFollowingWordsLimit));
            return dest.subSequence(dstart, dend);
        }});
        editor.setText(TextUtils.join("\n", WegramNewsFollowing.getWords(currentAccount)));
        editor.setSelection(editor.length());
        FrameLayout content = new FrameLayout(context);
        content.addView(editor, LayoutHelper.createFrame(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT,
                Gravity.TOP | Gravity.LEFT, 24, 0, 24, 0));
        AlertDialog dialog = new AlertDialog.Builder(context, getResourceProvider())
                .setTitle(WegramUi.text(context, R.string.WgNewsFollowingWords))
                .setView(content)
                .setNeutralButton(getString(R.string.Clear), null)
                .setNegativeButton(getString(R.string.Cancel), null)
                .setPositiveButton(getString(R.string.Save), null)
                .create();
        if (showDialog(dialog) == null) {
            return;
        }
        dialog.getButton(AlertDialog.BUTTON_NEUTRAL).setOnClickListener(view -> {
            if (!followingSavePending) {
                editor.setText("");
                editor.setError(null);
            }
        });
        dialog.getButton(AlertDialog.BUTTON_POSITIVE).setOnClickListener(view -> {
            if (followingSavePending || !isCurrentSettingsSession() || isPaused()) {
                return;
            }
            List<String> words = readFollowingWords(editor);
            if (words != null) {
                WegramNewsFollowing.setWords(currentAccount, settingsOwner, settingsSession, words,
                        beginFollowingSettingsSave(dialog));
            }
        });
        editor.requestFocus();
        AndroidUtilities.runOnUIThread(() -> {
            if (dialog.isShowing() && isCurrentSettingsSession()) {
                AndroidUtilities.showKeyboard(editor);
            }
        }, 100);
    }

    private List<String> readFollowingWords(EditTextBoldCursor editor) {
        HashSet<String> seen = new HashSet<>();
        ArrayList<String> words = new ArrayList<>();
        for (String line : editor.getText().toString().split("\\r\\n|[\\n\\r]")) {
            String word = line.trim();
            if (word.isEmpty() || !seen.add(word.toLowerCase(Locale.ROOT))) {
                continue;
            }
            if (word.length() > WegramNewsFollowing.MAX_WORD_LENGTH) {
                editor.setError(WegramUi.text(editor.getContext(), R.string.WgNewsFollowingWordTooLong));
                return null;
            }
            if (words.size() == WegramNewsFollowing.MAX_WORDS) {
                editor.setError(WegramUi.text(editor.getContext(), R.string.WgNewsFollowingWordsLimit));
                return null;
            }
            words.add(word);
        }
        return words;
    }

    private Utilities.Callback<Boolean> beginFollowingSettingsSave(AlertDialog editor) {
        followingSavePending = true;
        return persisted -> {
            followingSavePending = false;
            if (!isCurrentSettingsSession()) {
                return;
            }
            if (persisted) {
                if (editor != null && editor.isShowing()) {
                    editor.dismiss();
                }
                if (listView != null) {
                    listView.adapter.update(true);
                }
            } else if (!isPaused()) {
                BulletinFactory.of(this).createErrorBulletin(getString(R.string.ErrorOccurred)).show();
            }
        };
    }

    @Override
    protected void onClick(UItem item, View view, int position, float x, float y) {
        final int id = item.id;
        if (id == ID_FOLLOWING_WORDS) {
            editFollowingWords();
            return;
        }
        if (id == ID_FOLLOWING_ALERTS) {
            if (!followingSavePending && isCurrentSettingsSession()) {
                boolean enabled = !WegramNewsFollowing.areAlertsEnabled(currentAccount);
                WegramNewsFollowing.setAlertsEnabled(currentAccount, settingsOwner, settingsSession, enabled,
                        beginFollowingSettingsSave(null));
            }
            return;
        }
        if (!nativeSettingsShown || !WegramNewsFollowing.canUseOfficialNews(currentAccount)) {
            return;
        }
        if (id == ID_HIDDEN_PAGE) {
            presentFragment(new NewsHiddenChannelsActivity(count -> {
                changed = true;
                pendingHiddenCount = count;
            }));
            return;
        }
        if (id == ID_ARCHIVE) {
            NewsSettings.setIncludesArchive(currentAccount, !NewsSettings.includesArchive(currentAccount));
            sourcesChanged = true;
        } else if (id == ID_TRANSLATE) {
            boolean enable = !NewsSettings.isTranslateEnabled(currentAccount);
            // turned on with no list on the server yet: it starts with the keyboards' languages
            if (enable && NewsSettings.getSkippedLanguages(currentAccount) == null) {
                skipped.clear();
                skipped.addAll(NewsSettings.defaultSkippedLanguages(currentAccount));
                NewsSettings.setSkippedLanguages(currentAccount, skipped);
            }
            NewsSettings.setTranslate(currentAccount, true, enable);
            forYouChanged = true;
        } else {
            return;
        }
        changed = true;
        listView.adapter.update(true);
    }

    @Override
    protected boolean onLongClick(UItem item, View view, int position, float x, float y) {
        return false;
    }

    /** the hidden channels' count Hidden Channels left, shown once this page is back in view */
    private int pendingHiddenCount = -1;

    @Override
    public void onResume() {
        super.onResume();
        // back from Hidden Channels: the row follows once the page is in view
        final int now = pendingHiddenCount;
        pendingHiddenCount = -1;
        if (now < 0 || now == hiddenCount) return;
        AndroidUtilities.runOnUIThread(() -> {
            hiddenCount = now;
            if (listView != null) listView.adapter.update(true);
        }, now == 0 ? 320 : 0);
    }

    @Override
    public void onFragmentDestroy() {
        getNotificationCenter().removeObserver(this, NotificationCenter.appConfigUpdated);
        getNotificationCenter().removeObserver(this, NotificationCenter.currentUserPremiumStatusChanged);
        getNotificationCenter().removeObserver(this, NotificationCenter.newsSettingsUpdated);
        NotificationCenter.getGlobalInstance().removeObserver(this, NotificationCenter.reloadInterface);
        super.onFragmentDestroy();
        if (!nativeSettingsShown || !WegramNewsFollowing.canUseOfficialNews(currentAccount)
                || getUserConfig().getLocalDataSession(settingsOwner) != settingsSession) {
            return;
        }
        final boolean interestsChanged = categoriesLoaded && !interests.isEmpty() && !interests.equals(savedInterests);
        final boolean sources = sourcesChanged;
        final boolean anyChange = changed || interestsChanged;
        if (changed && delegate != null) delegate.onNewsSettingsChanged();
        // the changes go to the server as the page closes; "Settings saved" waits for every one of them
        final int account = currentAccount;
        final Delegate delegate = this.delegate;
        final int[] left = {1};
        final boolean[] failed = {false};
        final Utilities.Callback<Boolean> done = ok -> {
            if (!ok) failed[0] = true;
            if (--left[0] == 0 && !failed[0] && anyChange && delegate != null) delegate.onNewsSettingsSaved(sources);
        };
        if (interestsChanged) {
            left[0]++;
            TL_feed.TL_feed_setInterestCategories req = new TL_feed.TL_feed_setInterestCategories();
            req.category_ids.addAll(interests);
            ConnectionsManager.getInstance(account).sendRequest(req, (response, error) -> AndroidUtilities.runOnUIThread(() -> {
                final boolean ok = response instanceof TLRPC.TL_boolTrue;
                if (ok) NewsSettings.setSelectedInterests(account, req.category_ids);
                done.run(ok);
            }));
        }
        if (sources) {
            left[0]++;
            NewsSettings.saveSources(account, done);
        }
        if (forYouChanged) {
            left[0]++;
            NewsSettings.saveForYou(account, done);
        }
        done.run(true);
    }
}
