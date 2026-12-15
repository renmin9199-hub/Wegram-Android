// SPDX-License-Identifier: GPL-2.0-or-later

package org.telegram.ui;

import android.content.Context;
import android.text.Editable;
import android.text.TextWatcher;
import android.view.Gravity;
import android.view.View;
import android.view.inputmethod.EditorInfo;
import android.widget.FrameLayout;
import android.widget.LinearLayout;

import org.telegram.messenger.AndroidUtilities;
import org.telegram.messenger.NotificationCenter;
import org.telegram.messenger.R;
import org.telegram.messenger.UserConfig;
import org.telegram.messenger.WegramTestUpdatePackage;
import org.telegram.ui.ActionBar.BaseFragment;
import org.telegram.ui.ActionBar.Theme;
import org.telegram.ui.ActionBar.ThemeBind;
import org.telegram.ui.Cells.TextCell;
import org.telegram.ui.Components.FragmentSearchField;
import org.telegram.ui.Components.LayoutHelper;
import org.telegram.ui.Components.RecyclerListView;
import org.telegram.ui.Components.UItem;
import org.telegram.ui.Components.UniversalAdapter;
import org.telegram.ui.Components.UniversalFragment;

import java.util.ArrayList;
import java.util.EnumMap;
import java.util.EnumSet;
import java.util.HashSet;
import java.util.List;

final class WegramFeatureGuideActivity extends UniversalFragment implements NotificationCenter.NotificationCenterDelegate {
    private final EnumMap<WegramFeatureGuide.Category, CategoryCard> cards = new EnumMap<>(WegramFeatureGuide.Category.class);
    private final EnumSet<WegramFeatureGuide.Category> expanded = EnumSet.noneOf(WegramFeatureGuide.Category.class);
    private final EnumSet<WegramFeatureGuide.Category> collapsedInSearch = EnumSet.noneOf(WegramFeatureGuide.Category.class);
    private final HashSet<String> expandedFeatures = new HashSet<>();
    private ArrayList<WegramFeatureGuide.Feature> features = new ArrayList<>();
    private String[] searchTerms = new String[0];
    private FragmentSearchField search;
    private UItem searchItem;
    private long owner;
    private long session;

    WegramFeatureGuideActivity(int account) {
        setCurrentAccount(account);
    }

    @Override
    public boolean onFragmentCreate() {
        if (!super.onFragmentCreate()) {
            return false;
        }
        owner = getUserConfig().getClientUserId();
        session = getUserConfig().getLocalDataSession(owner);
        NotificationCenter.getGlobalInstance().addObserver(this, NotificationCenter.reloadInterface);
        return true;
    }

    @Override
    public void onFragmentDestroy() {
        NotificationCenter.getGlobalInstance().removeObserver(this, NotificationCenter.reloadInterface);
        super.onFragmentDestroy();
    }

    @Override
    public boolean isSupportEdgeToEdge() {
        return true;
    }

    @Override
    protected boolean useSimpleActionBar() {
        return true;
    }

    @Override
    protected RecyclerListView getListViewForSimpleGlass() {
        return listView;
    }

    @Override
    public View createView(Context context) {
        setHasOwnBackground(true);
        features = WegramFeatureGuide.load(context, currentAccount);
        cards.clear();
        searchTerms = new String[0];
        collapsedInSearch.clear();
        search = new FragmentSearchField(context, getResourceProvider());
        search.setWhiteBackground();
        search.setHintText(text(R.string.WgGuideSearch), false);
        search.editText.setOnEditorActionListener((v, action, event) -> {
            if (action == EditorInfo.IME_ACTION_SEARCH) {
                AndroidUtilities.hideKeyboard(search.editText);
                return true;
            }
            return false;
        });
        search.editText.addTextChangedListener(new TextWatcher() {
            @Override
            public void beforeTextChanged(CharSequence s, int start, int count, int after) {}

            @Override
            public void onTextChanged(CharSequence s, int start, int before, int count) {
                String query = WegramFeatureGuide.normalize(s.toString());
                searchTerms = query.isEmpty() ? new String[0] : query.split("\\s+");
                collapsedInSearch.clear();
                if (listView != null) {
                    listView.adapter.update(true);
                }
            }

            @Override
            public void afterTextChanged(Editable s) {}
        });
        FrameLayout searchRow = new FrameLayout(context);
        searchRow.addView(search, LayoutHelper.createFrame(LayoutHelper.MATCH_PARENT, 44,
                Gravity.TOP, 16, 8, 16, 10));
        searchItem = UItem.asCustomShadow(searchRow, 62);

        View view = super.createView(context);
        ThemeBind.backgroundColor(contentView, Theme.key_windowBackgroundGray, getResourceProvider());
        contentView.setFocusableInTouchMode(true);
        contentView.requestFocus();
        listView.adapter.setApplyBackground(false);
        listView.setOnItemClickListener((RecyclerListView.OnItemClickListenerExtended) null);
        listView.setOnItemLongClickListener((RecyclerListView.OnItemLongClickListenerExtended) null);
        listView.setItemAnimator(null);
        return view;
    }

    @Override
    public void onResume() {
        super.onResume();
        refreshGuide();
    }

    @Override
    public void didReceivedNotification(int id, int account, Object... args) {
        if (id == NotificationCenter.reloadInterface) {
            refreshGuide();
        }
    }

    private void refreshGuide() {
        if (search == null || listView == null || getContext() == null) {
            return;
        }
        features = WegramFeatureGuide.load(getContext(), currentAccount);
        simpleActionBar.setTitle(getTitle());
        search.setHintText(text(R.string.WgGuideSearch), false);
        listView.adapter.update(true);
    }

    private String text(int resource) {
        return WegramUi.text(getContext(), resource);
    }

    @Override
    protected CharSequence getTitle() {
        return text(R.string.WgFeatureGuide);
    }

    @Override
    protected void fillItems(ArrayList<UItem> items, UniversalAdapter adapter) {
        if (searchItem != null) {
            items.add(searchItem);
        }
        boolean found = false;
        for (WegramFeatureGuide.Category category : WegramFeatureGuide.Category.values()) {
            ArrayList<WegramFeatureGuide.Feature> matches = new ArrayList<>();
            for (WegramFeatureGuide.Feature feature : features) {
                if (feature.category() == category && feature.matches(searchTerms)) {
                    matches.add(feature);
                }
            }
            if (matches.isEmpty()) {
                continue;
            }
            found = true;
            CategoryCard card = cards.computeIfAbsent(category, key -> new CategoryCard(search.getContext(), key));
            card.bind(matches);
            items.add(card.item);
        }
        if (!found) {
            items.add(WegramSettingsRows.hint(text(R.string.WgGuideEmpty)));
        }
    }

    private TextCell clickableRow(Context context) {
        Theme.ResourcesProvider provider = getResourceProvider();
        TextCell cell = new TextCell(context, provider);
        int selector = Theme.key_settings_listSelector;
        ThemeBind.selectorBackground(cell, Theme.createSelectorDrawable(Theme.getColor(selector, provider), Theme.RIPPLE_MASK_ALL),
                null, ThemeBind.of(selector), provider);
        return cell;
    }

    private final class CategoryCard extends FrameLayout {
        final UItem item;
        private final WegramFeatureGuide.Category category;
        private final TextCell header;
        private final LinearLayout body;
        private List<WegramFeatureGuide.Feature> matches = List.of();
        private int themeGeneration = ThemeBind.generation();

        CategoryCard(Context context, WegramFeatureGuide.Category category) {
            super(context);
            this.category = category;
            item = UItem.asCustomShadow(category.ordinal() + 1, this);
            item.intValue = LayoutHelper.WRAP_CONTENT;

            // The background belongs to this view, so changing the contents only resizes the card.
            LinearLayout card = new LinearLayout(context);
            card.setOrientation(LinearLayout.VERTICAL);
            Theme.ResourcesProvider provider = getResourceProvider();
            ThemeBind.fillBackground(card, Theme.createRoundRectDrawable(AndroidUtilities.dp(16),
                    Theme.getColor(Theme.key_windowBackgroundWhite, provider)),
                    ThemeBind.of(Theme.key_windowBackgroundWhite), provider);
            card.setClipToOutline(true);
            addView(card, LayoutHelper.createFrame(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT,
                    Gravity.TOP, 12, 0, 12, 12));

            header = clickableRow(context);
            header.setOnClickListener(v -> {
                EnumSet<WegramFeatureGuide.Category> state = searchTerms.length == 0 ? expanded : collapsedInSearch;
                if (!state.add(category)) {
                    state.remove(category);
                }
                updateExpanded();
            });
            card.addView(header, LayoutHelper.createLinear(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT));
            body = new LinearLayout(context);
            body.setOrientation(LinearLayout.VERTICAL);
            card.addView(body, LayoutHelper.createLinear(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT));
        }

        @Override
        protected void onAttachedToWindow() {
            super.onAttachedToWindow();
            int generation = ThemeBind.generation();
            if (themeGeneration != generation) {
                themeGeneration = generation;
                ThemeBind.updateTree(this, false);
            }
        }

        @Override
        protected void dispatchSetPressed(boolean pressed) {
            // The RecyclerView wrapper must leave the native click feedback on the individual rows.
        }

        void bind(List<WegramFeatureGuide.Feature> matches) {
            if (!this.matches.equals(matches)) {
                this.matches = matches;
                body.removeAllViews();
            }
            updateExpanded();
        }

        private void updateExpanded() {
            boolean searching = searchTerms.length > 0;
            boolean open = searching ? !collapsedInSearch.contains(category) : expanded.contains(category);
            header.setTextAndValueAndIcon(text(category.title), Integer.toString(matches.size()),
                    open ? R.drawable.caption_arrow_up : R.drawable.caption_arrow_down, open);
            if (open && body.getChildCount() == 0) {
                for (int i = 0; i < matches.size(); i++) {
                    body.addView(new FeatureRows(getContext(), matches.get(i), i + 1 < matches.size()),
                            LayoutHelper.createLinear(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT));
                }
            }
            body.setVisibility(open ? VISIBLE : GONE);
        }
    }

    private final class FeatureRows extends LinearLayout implements Theme.Colorable {
        private final WegramFeatureGuide.Feature feature;
        private final boolean followedByFeature;
        private final TextCell header;
        private final LinearLayout details;
        private TextCell link;
        private int linkColorKey = -1;

        FeatureRows(Context context, WegramFeatureGuide.Feature feature, boolean followedByFeature) {
            super(context);
            this.feature = feature;
            this.followedByFeature = followedByFeature;
            setOrientation(VERTICAL);
            header = clickableRow(context);
            header.setOnClickListener(v -> {
                if (!expandedFeatures.add(feature.id())) {
                    expandedFeatures.remove(feature.id());
                }
                updateExpanded();
            });
            addView(header, LayoutHelper.createLinear(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT));
            details = new LinearLayout(context);
            details.setOrientation(VERTICAL);
            addView(details, LayoutHelper.createLinear(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT));
            updateExpanded();
        }

        private void updateExpanded() {
            boolean open = expandedFeatures.contains(feature.id());
            header.setTextAndIcon(feature.title(), open ? R.drawable.caption_arrow_up : R.drawable.caption_arrow_down,
                    open || followedByFeature);
            if (open && details.getChildCount() == 0) {
                addDetail(R.string.WgGuidePurpose, feature.purpose());
                addDetail(R.string.WgGuideEntry, feature.entry());
                addDetail(R.string.WgGuideUsage, feature.usage());
                if (!feature.rules().isEmpty()) {
                    addDetail(R.string.WgGuideRules, feature.rules());
                }
                if (feature.action() != null) {
                    link = clickableRow(getContext());
                    link.setTextAndIcon(text(R.string.WgGuideOpenSettings), R.drawable.msg_arrowright, followedByFeature);
                    updateColors();
                    link.setOnClickListener(v -> openSettings(feature));
                    details.addView(link, LayoutHelper.createLinear(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT));
                }
            }
            details.setVisibility(open ? VISIBLE : GONE);
        }

        @Override
        public void updateColors() {
            if (link == null) return;
            int key = Theme.isWegramMistyCeladon(getResourceProvider())
                    ? Theme.key_windowBackgroundWhiteBlueIcon : Theme.key_windowBackgroundWhiteBlueText4;
            if (linkColorKey != key) {
                linkColorKey = key;
                link.setColors(key, key);
            }
        }

        private void addDetail(int title, String value) {
            details.addView(WegramSettingsRows.detailView(getContext(), getResourceProvider(), text(title), value),
                    LayoutHelper.createLinear(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT));
        }
    }

    private void openSettings(WegramFeatureGuide.Feature feature) {
        if (currentAccount != UserConfig.selectedAccount || owner == 0 || session == 0
                || getUserConfig().getClientUserId() != owner || getUserConfig().getLocalDataSession(owner) != session
                || !features.contains(feature)) {
            return;
        }
        final String action = feature.action();
        BaseFragment destination = switch (action) {
            case "message_menu" -> new WegramMessageMenuActivity(currentAccount);
            case "input_edit_menu" -> new WegramInputEditMenuActivity(currentAccount);
            case "quick_replies" -> new WegramQuickRepliesActivity(currentAccount);
            case "forward_groups" -> new WegramForwardGroupsActivity(currentAccount);
            case "contact_folders" -> new WegramContactFoldersActivity(currentAccount);
            case "protection" -> new WegramPrivateChatProtectionActivity(currentAccount);
            case "manage_accounts" -> new SleepingAccountsActivity(currentAccount);
            case "cross_device_sync" -> new WegramSyncActivity(currentAccount);
            case "notifications" -> new NotificationsSettingsActivity();
            case "news_settings" -> WegramKeywordSettingsActivity.forNewsFollowing(currentAccount);
            case "themes", "launcher_icons" -> new ThemeActivity(ThemeActivity.THEME_TYPE_BASIC);
            case "bot_box" -> new WegramBotBoxActivity(currentAccount);
            case "about" -> new WegramAboutActivity(currentAccount);
            case "public_updates" -> WegramTestUpdatePackage.isPublicBetaAvailable(getContext())
                    ? new WegramTestingUpdatesActivity(currentAccount, true) : null;
            default -> null;
        };
        if (destination != null) {
            if (search != null) {
                AndroidUtilities.hideKeyboard(search.editText);
            }
            destination.setCurrentAccount(currentAccount);
            presentFragment(destination);
        }
    }

    @Override
    protected void onClick(UItem item, View view, int position, float x, float y) {}

    @Override
    protected boolean onLongClick(UItem item, View view, int position, float x, float y) {
        return false;
    }
}
