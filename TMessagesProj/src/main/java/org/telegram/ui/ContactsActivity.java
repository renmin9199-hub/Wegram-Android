/*
 * This is the source code of Telegram for Android v. 5.x.x.
 * It is licensed under GNU GPL v. 2 or later.
 * You should have received a copy of the license in this archive (see LICENSE).
 *
 * Copyright Nikolai Kudashov, 2013-2018.
 *
 * Wegram changes recorded through 2026-12-10: local contact-folder controls and filtering.
 * See COPYRIGHT.md in the repository root for the development record.
 */

package org.telegram.ui;

import static org.telegram.messenger.AndroidUtilities.dp;
import static org.telegram.messenger.AndroidUtilities.lerp;
import static org.telegram.messenger.LocaleController.getString;

import android.Manifest;
import android.annotation.TargetApi;
import android.app.Activity;
import android.app.Dialog;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.PackageManager;
import android.graphics.Canvas;
import android.graphics.PorterDuff;
import android.net.Uri;
import android.os.Build;
import android.os.Bundle;
import android.os.SystemClock;
import android.provider.Settings;
import android.text.Editable;
import android.text.InputType;
import android.text.TextWatcher;
import android.util.TypedValue;
import android.view.Gravity;
import android.view.MotionEvent;
import android.view.View;
import android.view.ViewPropertyAnimator;
import android.view.ViewGroup;
import android.view.inputmethod.EditorInfo;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.ImageView;
import android.widget.TextView;

import androidx.annotation.Keep;
import androidx.annotation.NonNull;
import androidx.collection.LongSparseArray;
import androidx.core.graphics.Insets;
import androidx.core.view.ViewCompat;
import androidx.core.view.WindowInsetsCompat;
import androidx.recyclerview.widget.DefaultItemAnimator;
import androidx.recyclerview.widget.LinearLayoutManager;
import androidx.recyclerview.widget.RecyclerView;

import org.telegram.messenger.AndroidUtilities;
import org.telegram.messenger.ApplicationLoader;
import org.telegram.messenger.BuildConfig;
import org.telegram.messenger.BuildVars;
import org.telegram.messenger.ChatObject;
import org.telegram.messenger.ContactsController;
import org.telegram.messenger.FileLog;
import org.telegram.messenger.LocaleController;
import org.telegram.messenger.MessageObject;
import org.telegram.messenger.MessagesController;
import org.telegram.messenger.MessagesStorage;
import org.telegram.messenger.NotificationCenter;
import org.telegram.messenger.R;
import org.telegram.messenger.SecretChatHelper;
import org.telegram.messenger.SharedConfig;
import org.telegram.messenger.UserConfig;
import org.telegram.messenger.UserObject;
import org.telegram.messenger.Utilities;
import org.telegram.messenger.WegramContactFolders;
import org.telegram.tgnet.TLRPC;
import org.telegram.ui.ActionBar.ActionBar;
import org.telegram.utils.glass.BaseFragmentSimpleGlass;
import org.telegram.utils.glass.source.GlassSourceRenderNode;
import org.telegram.ui.ActionBar.SimpleActionBarMenuItem;
import org.telegram.ui.ActionBar.SimpleActionBarMenu;
import org.telegram.ui.ActionBar.SimpleTextView;
import org.telegram.ui.ActionBar.ActionBarMenuItem;
import org.telegram.ui.ActionBar.AlertDialog;
import org.telegram.ui.ActionBar.BackDrawable;
import org.telegram.ui.ActionBar.BaseFragment;
import org.telegram.ui.ActionBar.Theme;
import org.telegram.ui.ActionBar.ThemeBind;
import org.telegram.ui.ActionBar.ThemeDescription;
import org.telegram.ui.Adapters.ContactHistorySearchAdapter;
import org.telegram.ui.Adapters.ContactsAdapter;
import org.telegram.ui.Adapters.SearchAdapter;
import org.telegram.ui.Cells.GraySectionCell;
import org.telegram.ui.Cells.LetterSectionCell;
import org.telegram.ui.Cells.ProfileSearchCell;
import org.telegram.ui.Cells.TextCell;
import org.telegram.ui.Cells.UserCell;
import org.telegram.ui.Components.AlertsCreator;
import org.telegram.ui.Components.WegramPlayPrivacy;
import org.telegram.ui.Components.Bulletin;
import org.telegram.ui.Components.BulletinFactory;
import org.telegram.ui.Components.ContactsEmptyView;
import org.telegram.ui.Components.CubicBezierInterpolator;
import org.telegram.ui.Components.EditTextBoldCursor;
import org.telegram.ui.Components.FilterTabsView;
import org.telegram.ui.Components.FlickerLoadingView;
import org.telegram.ui.Components.FragmentFloatingButton;
import org.telegram.ui.Components.LayoutHelper;
import org.telegram.ui.Components.RecyclerAnimationScrollHelper;
import org.telegram.ui.Components.RecyclerListView;
import org.telegram.ui.Components.SizeNotifierFrameLayout;
import org.telegram.ui.Components.StickerEmptyView;
import org.telegram.ui.Components.blur3.BlurredBackgroundDrawableViewFactory;
import org.telegram.ui.Components.blur3.drawable.BlurredBackgroundDrawable;
import org.telegram.ui.Components.blur3.drawable.color.impl.BlurredBackgroundProviderImpl;
import org.telegram.ui.Components.blur3.utils.Blur3Utils;
import org.telegram.ui.Components.inset.WindowAnimatedInsetsProvider;
import org.telegram.utils.glass.fade.GlassFadeBlurredDrawable;
import org.telegram.utils.localization.WegramStrings;

import java.util.ArrayList;
import java.util.Collections;
import java.util.HashSet;
import java.util.List;

import me.vkryl.android.animator.BoolAnimator;
import me.vkryl.android.animator.FactorAnimator;

public class ContactsActivity extends BaseFragment implements FactorAnimator.Target, NotificationCenter.NotificationCenterDelegate, MainTabsActivity.TabFragmentDelegate, WindowAnimatedInsetsProvider.Listener {
    private static final int ANIMATOR_ID_SECTION_LETTERS = 0;
    private static final int ANIMATOR_ID_SEARCH_PAGE_VISIBLE = 1;
    private static final int FOLDER_ASSIGN = 101;
    private static final int FOLDER_TAB_HEIGHT = DialogsActivity.FILTER_TABS_HEIGHT + 7 + 7;

    private final Theme.ResourcesProvider wallpaperContactColors = new Theme.ResourcesProvider() {
        @Override
        public int getColor(int key) {
            if (!searching && simpleActionBar != null && !simpleActionBar.isActionModeShowed() && hasThemedHeader()) {
                if (key == Theme.key_windowBackgroundWhiteGrayText && DialogsActivity.ThemedPageReadability.hasPistachioCherryArtwork()) {
                    return DialogsActivity.ThemedPageReadability.PISTACHIO_CHERRY_SECONDARY_TEXT;
                }
                return WegramDialogsHeader.cardTextColor(key, Theme.getColor(key, getResourceProvider()));
            }
            return Theme.getColor(key, getResourceProvider());
        }

        @Override
        public Theme.ThemeInfo getEffectiveTheme() {
            return Theme.getEffectiveTheme(getResourceProvider());
        }

        @Override
        public boolean hasThemeKey(int key) {
            return Theme.hasThemeKey(key, getResourceProvider());
        }
    };

    // As in Settings, the page starts fading with the tap, even if the toolbar's first frame is still at zero.
    private final BoolAnimator animatorSearchPageVisible = new BoolAnimator(ANIMATOR_ID_SEARCH_PAGE_VISIBLE,
            this, CubicBezierInterpolator.EASE_OUT_QUINT, 350);

    /** Section letters appear after the list fades in with the name sorting. */
    private final FactorAnimator animatorSectionLetters = new FactorAnimator(ANIMATOR_ID_SECTION_LETTERS,
        this, CubicBezierInterpolator.EASE_OUT_QUINT, 380, 1f);

    @Keep
    public int phonebookRow = 0;

    private ContactsAdapter listViewAdapter;
    private StickerEmptyView emptyView;
    private RecyclerListView listView;
    private RecyclerAnimationScrollHelper scrollHelper;
    private LinearLayoutManager layoutManager;
    private SearchAdapter searchListViewAdapter;
    private ContactHistorySearchAdapter contactHistorySearchAdapter;

    private SimpleActionBarMenuItem sortItem;
    private SimpleActionBarMenuItem folderAssignItem;
    private FilterTabsView contactFolderTabs;
    private TextView contactFolderEmptyView;
    private FolderContactsAdapter folderContactsAdapter;
    private WegramContactFolders contactFolderStore;
    private List<WegramContactFolders.Folder> contactFolders = Collections.emptyList();
    private long selectedContactFolderId;
    private long displayedContactFolderAccount;
    private final HashSet<Long> requestedContactFolderUsers = new HashSet<>();
    private boolean sortByName;

    private FragmentFloatingButton floatingButton;
    private boolean floatingButtonVisibleByScroll = true;
    private SizeNotifierFrameLayout contentView;
    private float themedBackgroundAlpha;
    private float themedToolbarListClip;
    private boolean wallpaperContactCards;

    private boolean searchWas;
    private boolean searching;
    private boolean onlyUsers;
    private boolean needPhonebook;
    public boolean hasMainTabs;
    private boolean destroyAfterSelect;
    private boolean returnAsResult;
    private boolean createSecretChat;
    private boolean creatingChat;
    private boolean allowSelf = true;
    private boolean allowBots = true;
    private boolean needForwardCount = true;
    private boolean needFinishFragment = true;
    private boolean resetDelegate = true;
    private long channelId;
    private long chatId;
    private String selectAlertString = null;
    private LongSparseArray<TLRPC.User> ignoreUsers;
    private boolean allowUsernameSearch = true;
    private ContactsActivityDelegate delegate;
    private String initialSearchString;

    private AlertDialog permissionDialog;
    private boolean askAboutContacts = true;

    private boolean disableSections;

    private final LongSparseArray<TLRPC.User> selectedContacts = new LongSparseArray<>();

    private SimpleActionBarMenuItem searchItem;

    private String searchQuery;

    private boolean checkPermission = true;
    private long permissionRequestTime;

    private final static int search_button = 0;
    private final static int sort_button = 1;

    private final static int delete = 100;



    public interface ContactsActivityDelegate {
        void didSelectContact(TLRPC.User user, String param, ContactsActivity activity);
    }

    public ContactsActivity(Bundle args) {
        super(args);
    }

    @Override
    public boolean onFragmentCreate() {
        super.onFragmentCreate();
        NotificationCenter.getInstance(currentAccount).addWeakObserver(this, NotificationCenter.contactsDidLoad);
        NotificationCenter.getInstance(currentAccount).addWeakObserver(this, NotificationCenter.updateInterfaces);
        NotificationCenter.getInstance(currentAccount).addWeakObserver(this, NotificationCenter.encryptedChatCreated);
        NotificationCenter.getInstance(currentAccount).addWeakObserver(this, NotificationCenter.closeChats);
        checkPermission = UserConfig.getInstance(currentAccount).syncContacts;
        if (arguments != null) {
            onlyUsers = arguments.getBoolean("onlyUsers", false);
            destroyAfterSelect = arguments.getBoolean("destroyAfterSelect", false);
            returnAsResult = arguments.getBoolean("returnAsResult", false);
            createSecretChat = arguments.getBoolean("createSecretChat", false);
            selectAlertString = arguments.getString("selectAlertString");
            allowUsernameSearch = arguments.getBoolean("allowUsernameSearch", true);
            needForwardCount = arguments.getBoolean("needForwardCount", true);
            allowBots = arguments.getBoolean("allowBots", true);
            allowSelf = arguments.getBoolean("allowSelf", true);
            channelId = arguments.getLong("channelId", 0);
            needFinishFragment = arguments.getBoolean("needFinishFragment", true);
            chatId = arguments.getLong("chat_id", 0);
            disableSections = arguments.getBoolean("disableSections", false);
            resetDelegate = arguments.getBoolean("resetDelegate", false);
            needPhonebook = arguments.getBoolean("needPhonebook", false);
            hasMainTabs = arguments.getBoolean("hasMainTabs", false);
        } else {
            needPhonebook = true;
        }

        if (!createSecretChat && !returnAsResult) {
            sortByName = SharedConfig.sortContactsByName;
        }

        getContactsController().checkInviteText();
        getContactsController().reloadContactsStatusesMaybe(false);

        additionNavigationBarHeight = hasMainTabs ? dp(DialogsActivity.MAIN_TABS_HEIGHT_WITH_MARGINS) : 0;
        additionFloatingButtonOffset = hasMainTabs ? dp(DialogsActivity.MAIN_TABS_HEIGHT + DialogsActivity.MAIN_TABS_MARGIN) : 0;

        return true;
    }

    @Override
    public void onFragmentDestroy() {
        animatorSearchPageVisible.cancel();
        if (contactHistorySearchAdapter != null) {
            contactHistorySearchAdapter.search(null);
        }
        super.onFragmentDestroy();
        NotificationCenter.getInstance(currentAccount).removeObserver(this, NotificationCenter.contactsDidLoad);
        NotificationCenter.getInstance(currentAccount).removeObserver(this, NotificationCenter.updateInterfaces);
        NotificationCenter.getInstance(currentAccount).removeObserver(this, NotificationCenter.encryptedChatCreated);
        NotificationCenter.getInstance(currentAccount).removeObserver(this, NotificationCenter.closeChats);
        delegate = null;
    }

    @Override
    public void onTransitionAnimationProgress(boolean isOpen, float progress) {
        super.onTransitionAnimationProgress(isOpen, progress);
        if (fragmentView != null) {
            fragmentView.invalidate();
        }
    }

    @Override
    protected boolean useSimpleActionBar() {
        return true;
    }

    @Override
    public View createView(Context context) {
        searching = false;
        searchWas = false;
        animatorSearchPageVisible.setValue(false, false);

        if (destroyAfterSelect) {
            if (returnAsResult) {
                simpleActionBar.setTitle(getString(R.string.SelectContact));
            } else {
                simpleActionBar.setTitle(getString(createSecretChat ? R.string.NewSecretChat : R.string.NewMessageTitle));
            }
        } else {
            simpleActionBar.setTitle(getString(R.string.Contacts));
        }

        if (!hasMainTabs) {
            simpleActionBar.setBackButtonDrawable(new BackDrawable(false));
        }

        final SimpleActionBarMenu actionMode = simpleActionBar.createActionMode();
        actionMode.addItemWithWidth(delete, R.drawable.msg_delete, dp(54), getString(R.string.Delete));
        if (hasMainTabs) {
            folderAssignItem = actionMode.addItemWithWidth(FOLDER_ASSIGN, R.drawable.msg_folders, dp(54),
                    WegramStrings.getString(context, R.string.WgContactFolderAssign));
            folderAssignItem.setShown(false, false);
        }
        simpleActionBar.setActionBarMenuOnItemClick(new ActionBar.ActionBarMenuOnItemClick() {
            @Override
            public void onItemClick(int id) {
                if (id == -1) {
                    if (simpleActionBar.isActionModeShowed()) {
                        hideActionMode();
                    } else {
                        finishFragment();
                    }
                } else if (id == delete) {
                    performSelectedContactsDelete();
                } else if (id == FOLDER_ASSIGN && selectedContacts.size() == 1) {
                    showContactFolderAssignment(selectedContacts.valueAt(0));
                } else if (id == sort_button) {
                    toggleSort();
                }
            }
        });

        final SimpleActionBarMenu menu = simpleActionBar.createMenu();
        searchItem = menu.addItem(search_button, R.drawable.outline_header_search);
        searchItem.setContentDescription(getString(R.string.SearchContacts));
        searchItem.setIsSearchField(true).setActionBarMenuItemSearchListener(new ActionBarMenuItem.ActionBarMenuItemSearchListener() {
            @Override
            public void onSearchExpand() {
                searching = true;
                animatorSearchPageVisible.setValue(searching, wallpaperContactCards);
                if (contactFolderTabs != null) {
                    applyContactsAdapter();
                    updateContactFolderTabsVisibility();
                }
                checkUi_floatingButtonVisible();
                refreshWallpaperContactColors();
                invalidateContactBackground();
            }

            @Override
            public void onSearchCollapse() {
                searchContactResults(null);
                searchQuery = null;
                searching = false;
                animatorSearchPageVisible.setValue(searching, wallpaperContactCards);
                searchWas = false;
                applyContactsAdapter();
                listViewAdapter.notifyDataSetChanged();
                updateContactFolderTabsVisibility();
                checkUi_floatingButtonVisible();
                refreshWallpaperContactColors();
                invalidateContactBackground();
            }

            @Override
            public void onTextChanged(EditText editText) {
                final RecyclerView.Adapter<?> resultsAdapter = getContactsSearchAdapter();
                if (resultsAdapter == null) {
                    return;
                }
                String text = editText.getText().toString();
                searchQuery = text;
                if (!text.isEmpty()) {
                    searchWas = true;
                    if (listView != null) {
                        setContactsEmptyView(emptyView);
                        listView.setAdapter(resultsAdapter);
                        listView.setSectionsType(RecyclerListView.SECTIONS_TYPE_SIMPLE);
                        resultsAdapter.notifyDataSetChanged();
                        listView.setFastScrollVisible(false);
                        listView.setVerticalScrollBarEnabled(true);
                    }
                    emptyView.showProgress(true, true);
                    searchContactResults(text);
                } else {
                    searchWas = false;
                    searchContactResults(null);
                    if (listView != null) {
                        applyContactsAdapter();
                    }
                }
            }
        });
        if (!createSecretChat && !returnAsResult) {
            sortItem = menu.addItem(sort_button, sortByName ? R.drawable.msg_contacts_time : R.drawable.msg_contacts_name);
            sortItem.setContentDescription(getString(R.string.AccDescrContactSorting));
        }

        listView = new RecyclerListView(context);
        if (hasMainTabs && !createSecretChat && !returnAsResult && chatId == 0 && channelId == 0) {
            if (contactHistorySearchAdapter != null) {
                contactHistorySearchAdapter.search(null);
            }
            searchListViewAdapter = null;
            contactHistorySearchAdapter = new ContactHistorySearchAdapter(context, currentAccount, classGuid, resourceProvider, selectedContacts, () -> {
                if (listView.getAdapter() == contactHistorySearchAdapter && contactHistorySearchAdapter.getItemCount() == 0) {
                    emptyView.showProgress(contactHistorySearchAdapter.isLoading(), true);
                }
            });
        } else {
            contactHistorySearchAdapter = null;
            searchListViewAdapter = new SearchAdapter(listView, context, ignoreUsers, selectedContacts, allowUsernameSearch, false, false, allowBots, allowSelf, true, 0, resourceProvider) {
                @Override
                protected void onSearchProgressChanged() {
                    if (!searchInProgress() && getItemCount() == 0) {
                        emptyView.showProgress(false, true);
                    }
                }
            };
            searchListViewAdapter.includeSearch = false;
        }
        int inviteViaLink;
        if (chatId != 0) {
            TLRPC.Chat chat = getMessagesController().getChat(chatId);
            inviteViaLink = ChatObject.canUserDoAdminAction(chat, ChatObject.ACTION_INVITE) ? 1 : 0;
        } else if (channelId != 0) {
            TLRPC.Chat chat = getMessagesController().getChat(channelId);
            inviteViaLink = ChatObject.canUserDoAdminAction(chat, ChatObject.ACTION_INVITE) && !ChatObject.isPublic(chat) ? 2 : 0;
        } else {
            inviteViaLink = 0;
        }
        listViewAdapter = new ContactsAdapter(context, this, onlyUsers ? 1 : 0, needPhonebook, ignoreUsers, selectedContacts, inviteViaLink) {
            @Override
            protected Theme.ResourcesProvider contactCardColors() {
                return hasThemedHeader() ? wallpaperContactColors : null;
            }

            @Override
            protected UserCell createContactUserCell(Context context) {
                return hasThemedHeader() ? createWallpaperContactCell(context, 58) : super.createContactUserCell(context);
            }

            @Override
            public void notifyDataSetChanged() {
                super.notifyDataSetChanged();
                if (listView != null && listView.getAdapter() == this) {
                    int count = super.getItemCount();
                    if (needPhonebook) {
                        //  emptyView.setVisibility(count == 2 ? View.VISIBLE : View.GONE);
                        listView.setFastScrollVisible(count != 2);
                    } else {
                        //emptyView.setVisibility(count == 0 ? View.VISIBLE : View.GONE);
                        listView.setFastScrollVisible(count != 0);
                    }
                }
            }

            @Override
            public int getSectionCount() {
                final int result = super.getSectionCount();
                checkUi_floatingButtonVisible();
                checkUi_sortItem();
                checkUi_searchFieldHint();
                return result;
            }
        };
        listViewAdapter.setSortType(sortItem != null ? (sortByName ? 1 : 2) : 0, false);
        listViewAdapter.setSectionLetterTextSize(17);
        listViewAdapter.setDisableSections(disableSections);
        listViewAdapter.includeSearch = false;

        fragmentView = contentView = new SizeNotifierFrameLayout(context) {
            @Override
            protected void onSizeChanged(int w, int h, int oldw, int oldh) {
                super.onSizeChanged(w, h, oldw, oldh);
                if (w != oldw && hasThemedHeader()) {
                    WegramDialogsHeader.prepare(this, w);
                }
            }

            @Override
            protected void dispatchDraw(Canvas canvas) {
                final float previousAlpha = themedBackgroundAlpha;
                themedBackgroundAlpha = 0f;
                themedToolbarListClip = 0f;
                int actionBarFadeAlpha = 255;
                if (hasThemedHeader()) {
                    final float search = Math.max(simpleActionBar.getSearchFactor(), animatorSearchPageVisible.getFloatValue());
                    final float modeAlpha = Math.max(0f, 1f - Math.max(search, simpleActionBar.getActionModeFactor()));
                    if (WegramDialogsHeader.draw(canvas, this, 0, getHeight(), modeAlpha)) {
                        themedBackgroundAlpha = modeAlpha;
                        actionBarFadeAlpha = Math.round(255 * (1f - modeAlpha));
                        final float toolbarBottom = toolbarClipBottom();
                        themedToolbarListClip = toolbarBottom * modeAlpha;
                        if (modeAlpha < 1f) {
                            postInvalidateOnAnimation();
                        }
                    }
                }
                if (previousAlpha != themedBackgroundAlpha && listView != null) {
                    listView.invalidate();
                }
                if (simpleActionBar.getBackground() instanceof GlassFadeBlurredDrawable fade
                        && fade.getAlpha() != actionBarFadeAlpha) {
                    fade.setAlpha(actionBarFadeAlpha);
                }
                super.dispatchDraw(canvas);
            }

            private float toolbarClipBottom() {
                float bottom = simpleActionBar.getBottom();
                if (contactFolderTabs != null && contactFolderTabs.getVisibility() == View.VISIBLE) {
                    bottom = Math.max(bottom, contactFolderTabs.getY() + contactFolderTabs.getHeight());
                }
                if (listView.getLayoutParams() instanceof MarginLayoutParams layout) {
                    bottom = Math.max(bottom, layout.topMargin + listView.getPaddingTop());
                }
                return Math.min(bottom, getHeight());
            }

            @Override
            protected boolean drawChild(Canvas canvas, View child, long drawingTime) {
                if (child != listView || themedToolbarListClip <= 0f) {
                    return super.drawChild(canvas, child, drawingTime);
                }
                final int save = canvas.save();
                canvas.clipRect(0, themedToolbarListClip, getWidth(), getHeight());
                final boolean result = super.drawChild(canvas, child, drawingTime);
                canvas.restoreToCount(save);
                return result;
            }

            @Override
            protected void onMeasure(int widthMeasureSpec, int heightMeasureSpec) {
                measureChildWithMargins(simpleActionBar, widthMeasureSpec, 0, heightMeasureSpec, 0);
                if (contactFolderTabs != null) {
                    ((MarginLayoutParams) contactFolderTabs.getLayoutParams()).topMargin = simpleActionBar.getMeasuredHeight();
                    checkUi_listViewPadding();
                }
                // where the list content starts: under the header, or under the embedding screen's one (block user picker)
                ((MarginLayoutParams) emptyView.getLayoutParams()).topMargin = ((MarginLayoutParams) listView.getLayoutParams()).topMargin + listView.getPaddingTop();
                if (contactFolderEmptyView != null) {
                    ((MarginLayoutParams) contactFolderEmptyView.getLayoutParams()).topMargin = ((MarginLayoutParams) emptyView.getLayoutParams()).topMargin;
                }
                super.onMeasure(widthMeasureSpec, heightMeasureSpec);
            }

            @Override
            protected void onLayout(boolean changed, int left, int top, int right, int bottom) {
                super.onLayout(changed, left, top, right, bottom);

                checkUi_emptyView();
                checkUi_sortItem();
                checkUi_floatingButtonPosition();
            }
        };
        listView.setSections();
        wallpaperContactCards = false;
        updateWallpaperContactCards();
        ThemeBind.backgroundColor(contentView, Theme.key_windowBackgroundGray, getResourceProvider());

        FlickerLoadingView flickerLoadingView = new FlickerLoadingView(context);
        flickerLoadingView.setViewType(FlickerLoadingView.PROFILE_SEARCH_CELL);
        flickerLoadingView.showDate(false);

        emptyView = new StickerEmptyView(context, flickerLoadingView, StickerEmptyView.STICKER_TYPE_SEARCH);
        emptyView.addView(flickerLoadingView, 0);
        emptyView.setAnimateLayoutChange(true);
        emptyView.showProgress(true, false);
        emptyView.title.setText(getString(R.string.NoResult));
        emptyView.subtitle.setText(getString(R.string.SearchEmptyViewFilteredSubtitle2));
        contentView.addView(emptyView, LayoutHelper.createFrame(LayoutHelper.MATCH_PARENT, LayoutHelper.MATCH_PARENT, Gravity.FILL, 12, 12, 12, 0));

        DefaultItemAnimator defaultItemAnimator = new DefaultItemAnimator();
        defaultItemAnimator.setDelayAnimations(false);
        defaultItemAnimator.setDurations(150);
        defaultItemAnimator.setSupportsChangeAnimations(false);
        listView.setItemAnimator(defaultItemAnimator);
        listView.setSectionsType(RecyclerListView.SECTIONS_TYPE_STICKY_HEADERS);
        listView.setVerticalScrollBarEnabled(false);
        listView.setFastScrollEnabled(RecyclerListView.FastScroll.LETTER_TYPE);
        listView.setLayoutManager(layoutManager = new LinearLayoutManager(context, LinearLayoutManager.VERTICAL, false));
        listView.setAdapter(listViewAdapter);
        listView.setClipToPadding(false);
        scrollHelper = new RecyclerAnimationScrollHelper(listView, layoutManager);
        contentView.addView(listView, LayoutHelper.createFrame(LayoutHelper.MATCH_PARENT, LayoutHelper.MATCH_PARENT));

        listView.setEmptyView(emptyView);
        listView.setAnimateEmptyView(true, RecyclerListView.EMPTY_VIEW_ANIMATION_TYPE_ALPHA);
        if (hasMainTabs) {
            createContactFolderTabs(context);
        }
        listView.setOnItemClickListener((view, position, x, y) -> {
            if (listView.getAdapter() == folderContactsAdapter) {
                openFolderContact(position, view);
            } else if (contactHistorySearchAdapter != null && listView.getAdapter() == contactHistorySearchAdapter) {
                openContactHistorySearchResult(view, position);
            } else if (listView.getAdapter() == searchListViewAdapter) {
                if (searchListViewAdapter.includeSearch) {
                    if (position == 0) return;
                    position--;
                }
                Object object = searchListViewAdapter.getItem(position);

                if (!selectedContacts.isEmpty() && view instanceof ProfileSearchCell) {
                    ProfileSearchCell cell = (ProfileSearchCell) view;
                    if (cell.getUser() != null && cell.getUser().contact) {
                        showOrUpdateActionMode(cell);
                    }

                    return;
                }

                if (object instanceof TLRPC.User) {
                    TLRPC.User user = (TLRPC.User) object;
                    if (searchListViewAdapter.isGlobalSearch(position)) {
                        ArrayList<TLRPC.User> users = new ArrayList<>();
                        users.add(user);
                        getMessagesController().putUsers(users, false);
                        MessagesStorage.getInstance(currentAccount).putUsersAndChats(users, null, false, true);
                    }
                    if (returnAsResult) {
                        if (ignoreUsers != null && ignoreUsers.indexOfKey(user.id) >= 0) {
                            return;
                        }
                        didSelectResult(user, true, null);
                    } else {
                        if (createSecretChat) {
                            if (user.id == UserConfig.getInstance(currentAccount).getClientUserId()) {
                                return;
                            }
                            creatingChat = true;
                            SecretChatHelper.getInstance(currentAccount).startSecretChat(getParentActivity(), user);
                        } else {
                            Bundle args = new Bundle();
                            args.putLong("user_id", user.id);
                            if (getMessagesController().checkCanOpenChat(args, ContactsActivity.this)) {
                                presentFragment(new ChatActivity(args), needFinishFragment);
                            }
                        }
                    }
                } else if (object instanceof String) {
                    String str = (String) object;
                    if (!str.equals("section")) {
                        if (MessagesController.getInstance(currentAccount).isFrozen()) {
                            AccountFrozenAlert.show(currentAccount);
                            return;
                        }
                        NewContactBottomSheet activity = new NewContactBottomSheet(ContactsActivity.this, getContext());
                        activity.setInitialPhoneNumber(str, true);
                        activity.show();
                    }
                } else if (object instanceof ContactsController.Contact) {
                    ContactsController.Contact contact = (ContactsController.Contact) object;
                    AlertsCreator.createContactInviteDialog(ContactsActivity.this, contact.first_name, contact.last_name, contact.phones.get(0));
                }
            } else {
                if (listViewAdapter.includeSearch) {
                    if (position == 0) return;
                    position--;
                }
                int section = listViewAdapter.getSectionForPosition(position);
                int row = listViewAdapter.getPositionInSectionForPosition(position);

                if (row < 0 || section < 0) {
                    return;
                }

                //if (view instanceof InviteUserCell) {
                //    InviteUserCell cell = (InviteUserCell) view;
                //    ContactsController.Contact contact = cell.getContact();
                //    AlertsCreator.createContactInviteDialog(ContactsActivity.this, contact.first_name, contact.last_name, contact.phones.get(0));
                //    return;
                //}

                if (view instanceof ViewGroup && ((ViewGroup) view).getChildAt(0) instanceof ContactsEmptyView) {
                    if (floatingButton != null) {
                        floatingButton.performClick();
                    }
                    return;
                }

                if (!selectedContacts.isEmpty() && view instanceof UserCell) {
                    UserCell userCell = (UserCell) view;
                    showOrUpdateActionMode(userCell);
                    return;
                }

//                if (listViewAdapter.hasStories && section == 1) {
//                    if (!(view instanceof UserCell)) {
//                        return;
//                    }
//                    UserCell userCell = (UserCell) view;
//                    long dialogId = userCell.getDialogId();
//                    getOrCreateStoryViewer().open(getContext(), dialogId, StoriesListPlaceProvider.of(listView));
//                    return;
//                } else if (listViewAdapter.hasStories && section > 1) {
//                    section--;
//                }
                if ((!onlyUsers || inviteViaLink != 0) && section == 0) {
                    if (needPhonebook) {
                        if (row == 0) {
                            if (MessagesController.getInstance(currentAccount).isFrozen()) {
                                AccountFrozenAlert.show(currentAccount);
                                return;
                            }
                            presentFragment(new InviteContactsActivity());
                        } else if (row == 1) {
                            presentFragment(new CallLogActivity());
                        }
                    } else if (inviteViaLink != 0) {
                        if (row == 0) {
                            if (MessagesController.getInstance(currentAccount).isFrozen()) {
                                AccountFrozenAlert.show(currentAccount);
                                return;
                            }
                            presentFragment(new GroupInviteActivity(chatId != 0 ? chatId : channelId));
                        }
                    } else {
                        if (row == 0) {
                            if (MessagesController.getInstance(currentAccount).isFrozen()) {
                                AccountFrozenAlert.show(currentAccount);
                                return;
                            }
                            Bundle args = new Bundle();
                            presentFragment(new GroupCreateActivity(args), false);
                        } else if (row == 1) {
                            if (MessagesController.getInstance(currentAccount).isFrozen()) {
                                AccountFrozenAlert.show(currentAccount);
                                return;
                            }
                            SharedPreferences preferences = MessagesController.getGlobalMainSettings();
                            if (!BuildVars.DEBUG_VERSION && preferences.getBoolean("channel_intro", false)) {
                                Bundle args = new Bundle();
                                args.putInt("step", 0);
                                presentFragment(new ChannelCreateActivity(args));
                            } else {
                                presentFragment(new ActionIntroActivity(ActionIntroActivity.ACTION_TYPE_CHANNEL_CREATE));
                                preferences.edit().putBoolean("channel_intro", true).commit();
                            }
                        }
                    }
                } else {
                    section = listViewAdapter.getSectionForPosition(position);
                    row = listViewAdapter.getPositionInSectionForPosition(position);
                    Object item1 = listViewAdapter.getItem(section, row);

                    if (item1 instanceof TLRPC.User) {
                        TLRPC.User user = (TLRPC.User) item1;
                        if (returnAsResult) {
                            if (ignoreUsers != null && ignoreUsers.indexOfKey(user.id) >= 0) {
                                return;
                            }
                            didSelectResult(user, true, null);
                        } else {
                            if (createSecretChat) {
                                creatingChat = true;
                                SecretChatHelper.getInstance(currentAccount).startSecretChat(getParentActivity(), user);
                            } else {
                                Bundle args = new Bundle();
                                args.putLong("user_id", user.id);
                                if (getMessagesController().checkCanOpenChat(args, ContactsActivity.this)) {
                                    presentFragment(new ChatActivity(args), needFinishFragment);
                                }
                            }
                        }
                    } else if (item1 instanceof ContactsController.Contact) {
                        ContactsController.Contact contact = (ContactsController.Contact) item1;
                        String usePhone = null;
                        if (!contact.phones.isEmpty()) {
                            usePhone = contact.phones.get(0);
                        }
                        if (usePhone == null || getParentActivity() == null) {
                            return;
                        }
                        AlertDialog.Builder builder = new AlertDialog.Builder(getParentActivity());
                        builder.setMessage(getString(R.string.InviteUser));
                        builder.setTitle(getString(R.string.AppName));
                        final String arg1 = usePhone;
                        builder.setPositiveButton(getString(R.string.OK), (dialogInterface, i) -> {
                            try {
                                Intent intent = new Intent(Intent.ACTION_VIEW, Uri.fromParts("sms", arg1, null));
                                intent.putExtra("sms_body", ContactsController.getInstance(currentAccount).getInviteText(1));
                                getParentActivity().startActivityForResult(intent, 500);
                            } catch (Exception e) {
                                FileLog.e(e);
                            }
                        });
                        builder.setNegativeButton(getString(R.string.Cancel), null);
                        showDialog(builder.create());
                    }
                }
            }
        });
        listView.setOnItemLongClickListener((view, position) -> {
            if (listView.getAdapter() == folderContactsAdapter) {
                final TLRPC.User user = getCurrentFolderContact(position, view);
                if (user == null) {
                    return false;
                }
                if (user.contact) {
                    showOrUpdateActionMode(view);
                } else if (selectedContacts.isEmpty()) {
                    showContactFolderAssignment(user);
                }
                return true;
            }
            if (listView.getAdapter() == listViewAdapter) {
                int section = listViewAdapter.getSectionForPosition(position);
                int row = listViewAdapter.getPositionInSectionForPosition(position);
                if (Bulletin.getVisibleBulletin() != null) {
                    Bulletin.getVisibleBulletin().hide();
                }
                if (row < 0 || section < 0) {
                    return false;
                }
//                if (listViewAdapter.hasStories && section == 1 && view instanceof UserCell) {
//                    UserCell userCell = (UserCell) view;
//                    long dialogId = userCell.getDialogId();
//                    TLRPC.User user = MessagesController.getInstance(currentAccount).getUser(dialogId);
//                    final String key = NotificationsController.getSharedPrefKey(dialogId, 0);
//                    boolean muted = !NotificationsCustomSettingsActivity.areStoriesNotMuted(currentAccount, dialogId);
//                    ItemOptions filterOptions = ItemOptions.makeOptions(ContactsActivity.this, view)
//                            //.setViewAdditionalOffsets(0, dp(8), 0, 0)
//                            .setScrimViewBackground(Theme.createRoundRectDrawable(0, 0, getThemedColor(Theme.key_windowBackgroundWhite)))
//                            .add(R.drawable.msg_discussion, getString(R.string.SendMessage), () -> presentFragment(ChatActivity.of(dialogId)))
//                            .add(R.drawable.msg_openprofile, getString(R.string.OpenProfile), () -> presentFragment(ProfileActivity.of(dialogId)))
//                            .addIf(!muted, R.drawable.msg_mute, getString(R.string.NotificationsStoryMute), () -> {
//                                MessagesController.getNotificationsSettings(currentAccount).edit().putBoolean("stories_" + key, false).apply();
//                                getNotificationsController().updateServerNotificationsSettings(dialogId, 0);
//                                String name = user == null ? "" : user.first_name.trim();
//                                int index = name.indexOf(" ");
//                                if (index > 0) {
//                                   name = name.substring(0, index);
//                               }
//                                BulletinFactory.of(ContactsActivity.this).createUsersBulletin(Arrays.asList(user), AndroidUtilities.replaceTags(LocaleController.formatString("NotificationsStoryMutedHint", R.string.NotificationsStoryMutedHint, name))).show();
//                            })
//                            .addIf(muted, R.drawable.msg_unmute, getString(R.string.NotificationsStoryUnmute), () -> {
//                                MessagesController.getNotificationsSettings(currentAccount).edit().putBoolean("stories_" + key, true).apply();
//                                getNotificationsController().updateServerNotificationsSettings(dialogId, 0);
//                                String name = user == null ? "" : user.first_name.trim();
//                                int index = name.indexOf(" ");
//                                if (index > 0) {
//                                    name = name.substring(0, index);
//                                }
//                                BulletinFactory.of(ContactsActivity.this).createUsersBulletin(Arrays.asList(user), AndroidUtilities.replaceTags(LocaleController.formatString("NotificationsStoryUnmutedHint", R.string.NotificationsStoryUnmutedHint, name))).show();
//                            });
//                    // if (user.stories_hidden) {
//                    filterOptions.add(R.drawable.msg_viewintopic, getString(R.string.ShowInChats), () -> {
//                        // listViewAdapter.removeStory(dialogId);
//                        getMessagesController().getStoriesController().toggleHidden(dialogId, false, false, true);
//                        BulletinFactory.UndoObject undoObject = new BulletinFactory.UndoObject();
//                        undoObject.onUndo = () -> getMessagesController().getStoriesController().toggleHidden(dialogId, true, false, true);
//                        undoObject.onAction = () -> getMessagesController().getStoriesController().toggleHidden(dialogId, false, true, true);
//                        BulletinFactory.global().createUsersBulletin(
//                            Arrays.asList(user),
//                            AndroidUtilities.replaceTags(LocaleController.formatString("StoriesMovedToDialogs", R.string.StoriesMovedToDialogs, ContactsController.formatName(user.first_name, null, 20))),
//                            null,
//                            undoObject
//                        ).show();
//
//                    });
//                    } else {
//                        filterOptions.add(R.drawable.msg_cancel, LocaleController.getString(R.string.Hide), () -> {
//                            BulletinFactory.global().createUndoBulletin(
//                                    AndroidUtilities.replaceTags(LocaleController.formatString("StoriesMovedToContacts", R.string.StoriesMovedToContacts, user.first_name)),
//                                    () -> {
//                                        //undo
//                                        getMessagesController().getStoriesController().toggleHidden(dialogId, false, false, true);
//                                    }, () -> {
//                                        //action
//                                        getMessagesController().getStoriesController().toggleHidden(dialogId, true, true, true);
//                                    }).show();
//                        });
//                    }
//
//                    filterOptions.setGravity(Gravity.RIGHT)
//                            .show();
//                    return true;
//                }
            }

            if (contactHistorySearchAdapter != null && listView.getAdapter() == contactHistorySearchAdapter
                    && selectedContacts.isEmpty() && isContactFolderAccountActive() && selectedContactFolderId != 0) {
                Object result = contactHistorySearchAdapter.getItem(position);
                long id = result instanceof MessageObject ? ((MessageObject) result).getDialogId()
                        : result instanceof TLRPC.User ? ((TLRPC.User) result).id : 0;
                final WegramContactFolders.Folder folder = getSelectedContactFolder();
                if (folder == null || !folder.userIds.contains(id) || !contactHistorySearchAdapter.canOpenUser(id)) return false;
                TLRPC.User member = getMessagesController().getUser(id);
                if (canAssignContactFolder(member) && !member.contact) {
                    showContactFolderAssignment(member);
                    return true;
                }
            }
            if (!returnAsResult && !createSecretChat && view instanceof UserCell) {
                UserCell cell = (UserCell) view;
                showOrUpdateActionMode(cell);
                return true;
            }

            if (!returnAsResult && !createSecretChat && view instanceof ProfileSearchCell) {
                ProfileSearchCell cell = (ProfileSearchCell) view;
                if (cell.getUser() != null && cell.getUser().contact) {
                    showOrUpdateActionMode(cell);
                }
                return true;
            }
            return false;
        });
        listView.setOnScrollListener(new RecyclerView.OnScrollListener() {
            private boolean scrollUpdated;
            private boolean scrollingManually;

            @Override
            public void onScrollStateChanged(@NonNull RecyclerView recyclerView, int newState) {
                if (newState == RecyclerView.SCROLL_STATE_DRAGGING) {
                    if (searching && searchWas) {
                        AndroidUtilities.hideKeyboard(getParentActivity().getCurrentFocus());
                    }
                    scrollingManually = true;
                } else {
                    scrollingManually = false;
                }
            }

            @Override
            public void onScrolled(@NonNull RecyclerView recyclerView, int dx, int dy) {
                final ContactHistorySearchAdapter results = contactHistorySearchAdapter;
                if (dy > 0 && results != null && recyclerView.getAdapter() == results
                        && recyclerView.getLayoutManager() instanceof LinearLayoutManager) {
                    final int position = ((LinearLayoutManager) recyclerView.getLayoutManager()).findLastVisibleItemPosition();
                    recyclerView.post(() -> {
                        if (recyclerView.getAdapter() == results) {
                            results.maybeLoadMore(position);
                        }
                    });
                }
                if (floatingButton != null && !searching) {
                    boolean goingDown = dy > 0;
                    if (dy != 0 && scrollUpdated && (goingDown || scrollingManually)) {
                        floatingButtonVisibleByScroll = !goingDown;
                        checkUi_floatingButtonVisible();
                    }
                    scrollUpdated = true;
                }
            }
        });

        if (!createSecretChat && !returnAsResult) {
            floatingButton = new FragmentFloatingButton(context, resourceProvider);
            floatingButton.setImageResource(R.drawable.msg_contact_add);
            contentView.addView(floatingButton, FragmentFloatingButton.createDefaultLayoutParams());
            floatingButton.setOnClickListener(v -> {
                if (MessagesController.getInstance(currentAccount).isFrozen()) {
                    AccountFrozenAlert.show(currentAccount);
                    return;
                }
                new NewContactBottomSheet(ContactsActivity.this, getContext()).show();
            });

            floatingButton.setContentDescription(getString(R.string.CreateNewContact));
        }

        if (initialSearchString != null) {
            simpleActionBar.openSearchField(initialSearchString, false);
            initialSearchString = null;
        }

        checkUi_searchFieldHint();

        Bulletin.addDelegate(this, new Bulletin.Delegate() {
            @Override
            public void onBottomOffsetChange(float offset) {
                additionalFloatingTranslation = Math.max(0, offset - navigationBarHeight - additionFloatingButtonOffset);
                checkUi_floatingButtonPosition();
            }

            @Override
            public int getBottomOffset(int tag) {
                return navigationBarHeight + additionFloatingButtonOffset;
            }
        });
        if (LaunchActivity.instance != null) {
            LaunchActivity.instance.getRootAnimatedInsetsListener().subscribeToWindowInsetsAnimation(this);
        }
        ViewCompat.setOnApplyWindowInsetsListener(fragmentView, this::onApplyWindowInsets);
        return fragmentView;
    }


    public boolean addOrRemoveSelectedContact(UserCell cell) {
        long dialogId = cell.getDialogId();
        if (selectedContacts.indexOfKey(dialogId) >= 0) {
            selectedContacts.remove(dialogId);
            cell.setChecked(false, true);
        } else if (cell.getCurrentObject() instanceof TLRPC.User) {
            selectedContacts.put(dialogId, (TLRPC.User) cell.getCurrentObject());
            cell.setChecked(true, true);
            return true;
        }

        return false;
    }

    public boolean addOrRemoveSelectedContact(ProfileSearchCell cell) {
        long dialogId = cell.getDialogId();
        if (selectedContacts.indexOfKey(dialogId) >= 0) {
            selectedContacts.remove(dialogId);
            cell.setChecked(false, true);
        } else {
            if (cell.getUser() != null) {
                selectedContacts.put(dialogId, cell.getUser());
                cell.setChecked(true, true);
                return true;
            }
        }
        return false;
    }

    private void createContactFolderTabs(Context context) {
        folderContactsAdapter = new FolderContactsAdapter();
        contactFolderEmptyView = new TextView(context);
        contactFolderEmptyView.setText(WegramStrings.getString(context, R.string.WgContactFolderEmpty));
        contactFolderEmptyView.setTextSize(TypedValue.COMPLEX_UNIT_SP, 15);
        contactFolderEmptyView.setGravity(Gravity.CENTER);
        contactFolderEmptyView.setPadding(dp(24), 0, dp(24), 0);
        ThemeBind.textColor(contactFolderEmptyView, Theme.key_windowBackgroundWhiteGrayText, getResourceProvider());
        contactFolderEmptyView.setVisibility(View.GONE);
        contentView.addView(contactFolderEmptyView, LayoutHelper.createFrame(LayoutHelper.MATCH_PARENT, LayoutHelper.MATCH_PARENT,
                Gravity.FILL, 0, 0, 0, 0));

        contactFolderTabs = new FilterTabsView(context, getResourceProvider(), currentAccount);
        contactFolderTabs.setLayoutDirection(LocaleController.isRTL ? View.LAYOUT_DIRECTION_RTL : View.LAYOUT_DIRECTION_LTR);
        contactFolderTabs.setDefaultTabTitle(WegramStrings.getString(context, R.string.WgContactFolderAll));
        contactFolderTabs.setDelegate(new FilterTabsView.FilterTabsViewDelegate() {
            @Override
            public void onPageSelected(FilterTabsView.Tab tab, boolean forward) {
                if (tab.id < 0 || tab.id > contactFolders.size()) return;
                selectedContactFolderId = tab.id == 0 ? 0 : contactFolders.get(tab.id - 1).id;
                updateFolderContacts();
                applyContactsAdapter();
                listView.scrollToPosition(0);
            }

            @Override
            public void onPageScrolled(float progress) {}

            @Override
            public void onSamePageSelected() {
                onParentScrollToTop();
            }

            @Override
            public int getTabCounter(int tabId) {
                return 0;
            }

            @Override
            public boolean didSelectTab(FilterTabsView.TabView tabView, boolean selected) {
                // End the press before starting navigation. The tab strip uses selector type 9 (no drawable).
                contactFolderTabs.getTabsContainer().cancelClickRunnables(true);
                return openContactFolderManager();
            }

            @Override
            public boolean isTabMenuVisible() {
                return false;
            }

            @Override
            public void onDeletePressed(int id) {}

            @Override
            public void onPageReorder(int fromId, int toId) {}

            @Override
            public boolean canPerformActions() {
                return isContactFolderAccountActive() && !searching && !simpleActionBar.isActionModeShowed();
            }
        });

        BlurredBackgroundDrawableViewFactory factory = getBaseSimpleGlass().factory;
        BlurredBackgroundDrawable background = factory.create(contactFolderTabs, BlurredBackgroundProviderImpl.topPanel(getResourceProvider()));
        background.setRadius(dp(18));
        background.setPadding(dp(6.666f));
        contactFolderTabs.setPadding(0, dp(7), 0, dp(7));
        contactFolderTabs.setBlurredBackground(background);

        ImageView addFolder = new ImageView(context);
        addFolder.setImageResource(R.drawable.msg_add);
        addFolder.setScaleType(ImageView.ScaleType.CENTER);
        addFolder.setContentDescription(WegramStrings.getString(context, R.string.WgContactFolders));
        addFolder.setOnClickListener(v -> openContactFolderManager());
        ThemeBind.colorFilter(addFolder, Theme.key_windowBackgroundWhiteBlueIcon, getResourceProvider(), PorterDuff.Mode.SRC_IN);
        contactFolderTabs.setLocalAction(addFolder, 48);
        contentView.addView(contactFolderTabs, LayoutHelper.createFrame(LayoutHelper.MATCH_PARENT, FOLDER_TAB_HEIGHT, Gravity.TOP, 4, 0, 4, 0));
        refreshContactFolders();
    }

    private void refreshContactFolders() {
        if (contactFolderTabs == null) return;
        final boolean sameSession = isContactFolderAccountActive();
        final WegramContactFolders request = WegramContactFolders.forAccount(currentAccount);
        contactFolderStore = request;
        long userId = request != null ? getUserConfig().getClientUserId() : 0;
        if (!sameSession || displayedContactFolderAccount != userId) {
            selectedContactFolderId = 0;
            requestedContactFolderUsers.clear();
            displayedContactFolderAccount = userId;
            showContactFolders(Collections.emptyList());
        }
        if (request != null) {
            request.loadFolders(folders -> {
                if (isFinished || contactFolderTabs == null || contactFolderStore != request || !request.isActive()) return;
                if (folders != null) showContactFolders(folders);
            });
        }
    }

    private void showContactFolders(List<WegramContactFolders.Folder> folders) {
        final boolean reuseTabs = canReuseContactFolderTabs(folders);
        contactFolders = folders;
        if (selectedContactFolderId != 0 && getSelectedContactFolder() == null) {
            selectedContactFolderId = 0;
        }
        if (!reuseTabs) rebuildContactFolderTabs();
        updateFolderContacts();
        if (!searchWas) {
            applyContactsAdapter();
        } else {
            checkUi_searchFieldHint();
            searchContactResults(searchQuery);
        }
        updateContactFolderTabsVisibility();
    }

    private boolean isContactFolderAccountActive() {
        return contactFolderStore != null && contactFolderStore.isActive();
    }

    private boolean openContactFolderManager() {
        return isContactFolderAccountActive() && presentFragment(
                new WegramContactFoldersActivity(currentAccount, contactFolders));
    }

    private WegramContactFolders.Folder getSelectedContactFolder() {
        for (WegramContactFolders.Folder folder : contactFolders) {
            if (folder.id == selectedContactFolderId) return folder;
        }
        return null;
    }

    // The store returns new Folder objects on resume. Membership changes affect
    // the contact list, but should not reset the tab indicator or horizontal offset.
    private boolean canReuseContactFolderTabs(List<WegramContactFolders.Folder> folders) {
        if (contactFolderTabs.getTabsCount() != folders.size() + 1 || contactFolders.size() != folders.size()) {
            return false;
        }
        int selected = selectedContactFolderId == 0 ? 0 : -1;
        for (int i = 0; i < folders.size(); i++) {
            WegramContactFolders.Folder old = contactFolders.get(i);
            WegramContactFolders.Folder next = folders.get(i);
            if (old.id != next.id || !old.name.equals(next.name)) return false;
            if (next.id == selectedContactFolderId) selected = i + 1;
        }
        return selected >= 0 && selected == contactFolderTabs.getCurrentTabId();
    }

    private void rebuildContactFolderTabs() {
        contactFolderTabs.removeTabs();
        contactFolderTabs.addTab(0, 0, WegramStrings.getString(getContext(), R.string.WgContactFolderAll), null, false, true, false);
        int selectedTabId = 0;
        for (int i = 0; i < contactFolders.size(); i++) {
            WegramContactFolders.Folder folder = contactFolders.get(i);
            int tabId = i + 1;
            contactFolderTabs.addTab(tabId, tabId, folder.name, null, false, false, false);
            if (folder.id == selectedContactFolderId) {
                selectedTabId = tabId;
            }
        }
        contactFolderTabs.setPageTab(selectedTabId);
        contactFolderTabs.finishAddingTabs(false);
    }

    private void updateContactFolderTabsVisibility() {
        if (contactFolderTabs == null) return;
        contactFolderTabs.setVisibility(isContactFolderAccountActive() && !searching && !simpleActionBar.isActionModeShowed() ? View.VISIBLE : View.GONE);
        checkUi_listViewPadding();
    }

    private RecyclerView.Adapter<?> getContactsSearchAdapter() {
        return contactHistorySearchAdapter != null ? contactHistorySearchAdapter : searchListViewAdapter;
    }

    private void searchContactResults(String query) {
        if (contactHistorySearchAdapter != null) {
            final List<TLRPC.User> members = isContactFolderAccountActive() && selectedContactFolderId != 0
                    && folderContactsAdapter != null ? folderContactsAdapter.users : null;
            contactHistorySearchAdapter.search(query, members);
        } else if (searchListViewAdapter != null) {
            searchListViewAdapter.searchDialogs(query);
        }
    }

    private void openContactHistorySearchResult(View view, int position) {
        if (contactHistorySearchAdapter.isMoreRow(position)) {
            contactHistorySearchAdapter.loadMore();
            return;
        }
        if (!selectedContacts.isEmpty()) {
            if (view instanceof ProfileSearchCell) {
                final ProfileSearchCell contact = (ProfileSearchCell) view;
                if (contact.getUser() != null && contact.getUser().contact) {
                    showOrUpdateActionMode(contact);
                }
            }
            return;
        }
        final Object item = contactHistorySearchAdapter.getItem(position);
        final Bundle args = new Bundle();
        if (item instanceof MessageObject) {
            final MessageObject message = (MessageObject) item;
            if (!contactHistorySearchAdapter.canOpenDialog(message.getDialogId())) {
                return;
            }
            args.putLong("user_id", message.getDialogId());
            args.putInt("message_id", message.getId());
        } else if (item instanceof TLRPC.User) {
            final TLRPC.User user = (TLRPC.User) item;
            if (!contactHistorySearchAdapter.canOpenUser(user.id)) return;
            args.putLong("user_id", user.id);
        } else {
            return;
        }
        if (getMessagesController().checkCanOpenChat(args, this)) {
            final ChatActivity chat = new ChatActivity(args);
            chat.setCurrentAccount(currentAccount);
            presentFragment(chat, needFinishFragment);
        }
    }

    private UserCell createWallpaperContactCell(Context context, int avatarPadding) {
        return new UserCell(context, avatarPadding, 1, false, wallpaperContactColors) {
            @Override
            protected void onAttachedToWindow() {
                super.onAttachedToWindow();
                updateColors();
            }
        };
    }

    private void refreshWallpaperContactColors() {
        if (listView == null) return;
        if (listViewAdapter != null) listViewAdapter.refreshContactCardColors(listView);
        for (int i = 0; i < listView.getChildCount(); i++) {
            if (listView.getChildAt(i) instanceof UserCell cell) {
                cell.updateColors();
            }
        }
    }

    private void setContactsEmptyView(View desired) {
        View previous = listView.getEmptyView();
        if (previous != desired) {
            if (previous != null) previous.setVisibility(View.GONE);
            listView.setEmptyView(desired);
        }
    }

    private void applyContactsAdapter() {
        final boolean showingFolder = isContactFolderAccountActive() && selectedContactFolderId != 0 && !searchWas;
        checkUi_searchFieldHint();
        setContactsEmptyView(showingFolder ? contactFolderEmptyView : emptyView);
        RecyclerView.Adapter<?> adapter = showingFolder ? folderContactsAdapter : listViewAdapter;
        if (listView.getAdapter() != adapter) listView.setAdapter(adapter);
        listView.setSectionsType(showingFolder ? RecyclerListView.SECTIONS_TYPE_SIMPLE : RecyclerListView.SECTIONS_TYPE_STICKY_HEADERS);
        listView.setFastScrollVisible(!showingFolder);
        listView.setVerticalScrollBarEnabled(false);
        checkUi_sortItem();
    }

    private void updateFolderContacts() {
        if (folderContactsAdapter == null) return;
        final WegramContactFolders.Folder folder = isContactFolderAccountActive() ? getSelectedContactFolder() : null;
        final ArrayList<TLRPC.User> users = new ArrayList<>();
        final ArrayList<Long> missing = new ArrayList<>();
        if (folder != null) {
            for (long id : folder.userIds) {
                if (!contactFolderStore.isMemberId(id)) continue;
                TLRPC.User user = getMessagesController().getUser(id);
                if (user == null) {
                    if (requestedContactFolderUsers.add(id)) missing.add(id);
                } else if (canAssignContactFolder(user)) {
                    users.add(user);
                }
            }
        }
        folderContactsAdapter.setUsers(users);
        if (!missing.isEmpty()) {
            final int account = currentAccount;
            final long userId = displayedContactFolderAccount;
            final WegramContactFolders store = contactFolderStore;
            final MessagesStorage storage = MessagesStorage.getInstance(account);
            storage.getStorageQueue().postRunnable(() -> {
                final ArrayList<TLRPC.User> loaded = storage.getUsers(missing);
                AndroidUtilities.runOnUIThread(() -> {
                    if (isFinished || currentAccount != account || !store.isActive() || displayedContactFolderAccount != userId) return;
                    getMessagesController().putUsers(loaded, true);
                    updateFolderContacts();
                    if (searchWas && !loaded.isEmpty()) searchContactResults(searchQuery);
                });
            });
        }
    }

    private boolean canAssignContactFolder(TLRPC.User user) {
        return isContactFolderAccountActive() && contactFolderStore.canAssign(user);
    }

    private void showContactFolderAssignment(TLRPC.User user) {
        if (!isContactFolderAccountActive() || !canAssignContactFolder(user)) return;
        WegramContactFoldersActivity.showAssignment(this, user.id, () -> {
            if (simpleActionBar.isActionModeShowed()) hideActionMode();
            refreshContactFolders();
        });
    }

    private TLRPC.User getCurrentFolderContact(int position, View view) {
        final TLRPC.User boundUser = folderContactsAdapter.getUser(position);
        if (!isContactFolderAccountActive() || boundUser == null || !(view instanceof UserCell) || ((UserCell) view).getDialogId() != boundUser.id) {
            return null;
        }
        final TLRPC.User currentUser = getMessagesController().getUser(boundUser.id);
        if (!canAssignContactFolder(currentUser)) {
            updateFolderContacts();
            return null;
        }
        return currentUser;
    }

    private void openFolderContact(int position, View view) {
        final TLRPC.User user = getCurrentFolderContact(position, view);
        if (user == null) return;
        if (!selectedContacts.isEmpty()) {
            if (user.contact) showOrUpdateActionMode(view);
            return;
        }
        final Bundle args = new Bundle();
        args.putLong("user_id", user.id);
        if (getMessagesController().checkCanOpenChat(args, this)) {
            final ChatActivity chat = new ChatActivity(args);
            chat.setCurrentAccount(currentAccount);
            presentFragment(chat, needFinishFragment);
        }
    }

    private class FolderContactsAdapter extends RecyclerListView.SelectionAdapter {
        private final ArrayList<TLRPC.User> users = new ArrayList<>();

        FolderContactsAdapter() {
            setHasStableIds(true);
        }

        void setUsers(List<TLRPC.User> value) {
            users.clear();
            users.addAll(value);
            notifyDataSetChanged();
        }

        TLRPC.User getUser(int position) {
            return position >= 0 && position < users.size() ? users.get(position) : null;
        }

        @Override
        public long getItemId(int position) {
            return users.get(position).id;
        }

        @Override
        public int getItemCount() {
            return users.size();
        }

        @Override
        public boolean isEnabled(RecyclerView.ViewHolder holder) {
            return true;
        }

        @NonNull
        @Override
        public RecyclerView.ViewHolder onCreateViewHolder(@NonNull ViewGroup parent, int viewType) {
            final Theme.ResourcesProvider resources = getResourceProvider();
            UserCell cell = hasThemedHeader() && resources == null
                    ? createWallpaperContactCell(parent.getContext(), 8)
                    : new UserCell(parent.getContext(), 8, 1, false, resources);
            cell.setLayoutParams(new RecyclerView.LayoutParams(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT));
            cell.avatarImageView.getImageReceiver().setCurrentAccount(currentAccount);
            return new RecyclerListView.Holder(cell);
        }

        @Override
        public void onBindViewHolder(@NonNull RecyclerView.ViewHolder holder, int position) {
            TLRPC.User user = users.get(position);
            UserCell cell = (UserCell) holder.itemView;
            cell.setData(user, null, null, 0, position + 1 < users.size());
            cell.setChecked(selectedContacts.indexOfKey(user.id) >= 0, false);
        }
    }

    private void showOrUpdateActionMode(Object cell) {
        boolean checked;
        if (cell instanceof UserCell) {
            checked = addOrRemoveSelectedContact((UserCell) cell);
        } else if (cell instanceof ProfileSearchCell) {
            checked = addOrRemoveSelectedContact((ProfileSearchCell) cell);
        } else {
            return;
        }
        boolean updateAnimated = false;

        if (simpleActionBar.isActionModeShowed()) {
            if (selectedContacts.isEmpty()) {
                hideActionMode();
                return;
            }
            updateAnimated = true;
        } else if (checked) {
            AndroidUtilities.hideKeyboard(fragmentView.findFocus());
            simpleActionBar.setActionModeCount(selectedContacts.size(), false);
            simpleActionBar.showActionMode();
            refreshWallpaperContactColors();
            if (contentView != null) {
                contentView.invalidate();
            }
        }

        simpleActionBar.setActionModeCount(selectedContacts.size(), updateAnimated);
        if (folderAssignItem != null) {
            folderAssignItem.setShown(selectedContacts.size() == 1 && canAssignContactFolder(selectedContacts.valueAt(0)), false);
            updateContactFolderTabsVisibility();
        }
    }

    private void hideActionMode() {
        simpleActionBar.hideActionMode();
        refreshWallpaperContactColors();
        if (contentView != null) {
            contentView.invalidate();
        }
        int count = listView.getChildCount();
        for (int i = 0; i < count; i++) {
            View view = listView.getChildAt(i);
            if (view instanceof UserCell) {
                UserCell cell = (UserCell) view;
                if (selectedContacts.indexOfKey(cell.getDialogId()) >= 0) {
                    cell.setChecked(false, true);
                }
            } else if (view instanceof ProfileSearchCell) {
                ProfileSearchCell cell = (ProfileSearchCell) view;
                if (selectedContacts.indexOfKey(cell.getDialogId()) >= 0) {
                    cell.setChecked(false, true);
                }
            }
        }
        selectedContacts.clear();
        if (folderAssignItem != null) {
            folderAssignItem.setShown(false, false);
            updateContactFolderTabsVisibility();
        }
    }

    private ViewPropertyAnimator sortAnimator;

    /** The list fades out, changes the sorting and fades in; the section letters then appear. */
    private void toggleSort() {
        SharedConfig.toggleSortContactsByName();
        sortByName = SharedConfig.sortContactsByName;
        if (sortItem != null) {
            AndroidUtilities.updateImageViewImageAnimated(sortItem.getIconView(), sortByName ? R.drawable.msg_contacts_time : R.drawable.msg_contacts_name);
        }
        if (sortAnimator != null) {
            sortAnimator.cancel();
        }
        animatorSectionLetters.cancel();
        sortAnimator = listView.animate().alpha(0f).setDuration(120).setInterpolator(CubicBezierInterpolator.EASE_OUT).withEndAction(() -> {
            animatorSectionLetters.forceFactor(sortByName ? 0f : 1f);
            listViewAdapter.setSectionLettersProgress(animatorSectionLetters.getFactor());
            listViewAdapter.setSortType(sortByName ? ContactsAdapter.SORT_TYPE_BY_NAME : ContactsAdapter.SORT_TYPE_BY_TIME, false);
            listView.scrollToPosition(0);
            sortAnimator = listView.animate().alpha(1f).setDuration(220).setInterpolator(CubicBezierInterpolator.EASE_OUT_QUINT).withEndAction(() -> {
                sortAnimator = null;
            });
            sortAnimator.start();
            if (sortByName) {
                animatorSectionLetters.setStartDelay(80);
                animatorSectionLetters.animateTo(1f);
            }
        });
        sortAnimator.start();
    }

    private void performSelectedContactsDelete() {
        AlertDialog.Builder builder = new AlertDialog.Builder(getContext(), getResourceProvider());
        if (selectedContacts.size() == 1) {
            builder.setTitle(getString(R.string.DeleteContactTitle));
            builder.setMessage(getString(R.string.DeleteContactSubtitle));
        } else {
            builder.setTitle(LocaleController.formatPluralString("DeleteContactsTitle", selectedContacts.size()));
            builder.setMessage(getString(R.string.DeleteContactsSubtitle));
        }
        builder.setPositiveButton(getString(R.string.Delete), (dialog, which) -> {
            ArrayList<TLRPC.User> contacts = new ArrayList<>(selectedContacts.size());
            for (int i = 0; i < selectedContacts.size(); i++) {
                long key = selectedContacts.keyAt(i);
                TLRPC.User contact = selectedContacts.get(key);
                contacts.add(contact);
            }

            getContactsController().deleteContactsUndoable(getContext(), ContactsActivity.this, contacts);

            hideActionMode();
        });
        builder.setNegativeButton(getString(R.string.Cancel), (dialog, which) -> dialog.dismiss());
        AlertDialog dialog = builder.create();
        dialog.show();
        dialog.redPositive();
    }

    private void didSelectResult(final TLRPC.User user, boolean useAlert, String param) {
        if (useAlert && selectAlertString != null) {
            if (getParentActivity() == null) {
                return;
            }
            if (user.bot) {
                if (user.bot_nochats) {
                    try {
                        BulletinFactory.of(this).createErrorBulletin(getString(R.string.BotCantJoinGroups)).show();
                    } catch (Exception e) {
                        FileLog.e(e);
                    }
                    return;
                }
                if (channelId != 0) {
                    TLRPC.Chat chat = getMessagesController().getChat(channelId);
                    AlertDialog.Builder builder = new AlertDialog.Builder(getParentActivity());
                    if (ChatObject.canAddAdmins(chat)) {
                        builder.setTitle(getString(R.string.AddBotAdminAlert));
                        builder.setMessage(getString(R.string.AddBotAsAdmin));
                        builder.setPositiveButton(getString(R.string.AddAsAdmin), (dialogInterface, i) -> {
                            if (delegate != null) {
                                delegate.didSelectContact(user, param, this);
                                delegate = null;
                            }
                        });
                        builder.setNegativeButton(getString(R.string.Cancel), null);
                    } else {
                        builder.setMessage(getString(R.string.CantAddBotAsAdmin));
                        builder.setPositiveButton(getString(R.string.OK), null);
                    }
                    showDialog(builder.create());
                    return;
                }
            }
            AlertDialog.Builder builder = new AlertDialog.Builder(getParentActivity());
            builder.setTitle(getString(R.string.AppName));
            String message = LocaleController.formatStringSimple(selectAlertString, UserObject.getUserName(user));
            EditTextBoldCursor editText = null;
            if (!user.bot && needForwardCount) {
                message = String.format("%s\n\n%s", message, getString(R.string.AddToTheGroupForwardCount));
                editText = new EditTextBoldCursor(getParentActivity());
                editText.setTextSize(TypedValue.COMPLEX_UNIT_DIP, 18);
                editText.setText("50");
                ThemeBind.textColor(editText, Theme.key_dialogTextBlack, getResourceProvider());
                editText.setGravity(Gravity.CENTER);
                editText.setInputType(InputType.TYPE_CLASS_NUMBER);
                editText.setImeOptions(EditorInfo.IME_ACTION_DONE);
                editText.setBackground(Theme.createEditTextDrawable(getParentActivity(), true));
                final EditText editTextFinal = editText;
                editText.addTextChangedListener(new TextWatcher() {
                    @Override
                    public void beforeTextChanged(CharSequence s, int start, int count, int after) {

                    }

                    @Override
                    public void onTextChanged(CharSequence s, int start, int before, int count) {

                    }

                    @Override
                    public void afterTextChanged(Editable s) {
                        try {
                            String str = s.toString();
                            if (!str.isEmpty()) {
                                int value = Utilities.parseInt(str);
                                if (value < 0) {
                                    editTextFinal.setText("0");
                                    editTextFinal.setSelection(editTextFinal.length());
                                } else if (value > 300) {
                                    editTextFinal.setText("300");
                                    editTextFinal.setSelection(editTextFinal.length());
                                } else if (!str.equals("" + value)) {
                                    editTextFinal.setText("" + value);
                                    editTextFinal.setSelection(editTextFinal.length());
                                }
                            }
                        } catch (Exception e) {
                            FileLog.e(e);
                        }
                    }

                });
                builder.setView(editText);
            }
            builder.setMessage(message);
            final EditText finalEditText = editText;
            builder.setPositiveButton(getString(R.string.OK), (dialogInterface, i) -> didSelectResult(user, false, finalEditText != null ? finalEditText.getText().toString() : "0"));
            builder.setNegativeButton(getString(R.string.Cancel), null);
            showDialog(builder.create());
            if (editText != null) {
                ViewGroup.MarginLayoutParams layoutParams = (ViewGroup.MarginLayoutParams) editText.getLayoutParams();
                if (layoutParams != null) {
                    if (layoutParams instanceof FrameLayout.LayoutParams) {
                        ((FrameLayout.LayoutParams) layoutParams).gravity = Gravity.CENTER_HORIZONTAL;
                    }
                    layoutParams.rightMargin = layoutParams.leftMargin = dp(24);
                    layoutParams.height = dp(36);
                    editText.setLayoutParams(layoutParams);
                }
                editText.setSelection(editText.getText().length());
            }
        } else {
            if (delegate != null) {
                delegate.didSelectContact(user, param, this);
                if (resetDelegate) {
                    delegate = null;
                }
            }
            if (needFinishFragment) {
                finishFragment();
            }
        }
    }

    @Override
    public boolean onBackPressed(boolean invoked) {
        if (simpleActionBar.isActionModeShowed()) {
            if (invoked) hideActionMode();
            return false;
        } else if (simpleActionBar.isSearchFieldVisible()) {
            // the tab host does not let ActionBarLayout close the search of a tab
            if (invoked) simpleActionBar.closeSearchField();
            return false;
        }
        return super.onBackPressed(invoked);
    }

    @Override
    public void onResume() {
        super.onResume();
        updateWallpaperContactCards();
        if (hasThemedHeader()) {
            WegramDialogsHeader.onResume(contentView);
        }
        if (listViewAdapter != null) {
            listViewAdapter.notifyDataSetChanged();
            refreshWallpaperContactColors();
        }
        refreshContactFolders();
    }

    private void updateWallpaperTitleShadow() {
        if (simpleActionBar == null || !hasThemedHeader()) return;
        SimpleTextView title = simpleActionBar.getTitleTextView();
        if (title == null) return;
        if ("wegram_root_bg_misty_celadon.jpg".equals(Theme.getWegramDialogsHeaderAsset())) {
            title.getTextPaint().setShadowLayer(dp(2), 0, AndroidUtilities.dpf2(.5f), 0xff15282c);
        } else {
            title.getTextPaint().clearShadowLayer();
        }
        title.invalidate();
    }

    private void updateWallpaperContactCards() {
        if (listView == null) return;
        updateWallpaperTitleShadow();
        final boolean enabled = hasThemedHeader() && Theme.getWegramDialogsHeaderAsset() != null;
        if (wallpaperContactCards == enabled) return;
        // Draw the card's own corners so the artwork shows through instead of a solid corner patch.
        listView.setSectionsBackgroundDrawer(enabled ? (canvas, rect, top, bottom, alpha) ->
                RecyclerListView.drawBackgroundRect(canvas, rect, top, bottom, alpha, contactCardColor()) : null);
        wallpaperContactCards = enabled;
    }

    private int contactCardColor() {
        return WegramDialogsHeader.cardColor(getThemedColor(Theme.key_windowBackgroundWhite), themedBackgroundAlpha);
    }

    private boolean hasThemedHeader() {
        return delegate == null && !returnAsResult && !destroyAfterSelect && !createSecretChat
                && !onlyUsers && chatId == 0 && channelId == 0 && !inPreviewMode
                && WegramDialogsHeader.usesAppTheme(getResourceProvider());
    }

    @Override
    public void onBecomeFullyVisible() {
        super.onBecomeFullyVisible();
        if (checkPermission && Build.VERSION.SDK_INT >= 23) {
            Activity activity = getParentActivity();
            if (activity != null) {
                checkPermission = false;
                if (activity.checkSelfPermission(Manifest.permission.READ_CONTACTS) != PackageManager.PERMISSION_GRANTED/* ||
                    activity.checkSelfPermission(Manifest.permission.WRITE_CONTACTS) != PackageManager.PERMISSION_GRANTED*/) {
                    if (BuildConfig.WEGRAM_PLAY_RELEASE) {
                        if (askAboutContacts && getUserConfig().syncContacts) {
                            showDialog(WegramPlayPrivacy.contactSyncDisclosure(activity, getResourceProvider(), () -> askForPermissons(false)));
                        }
                        return;
                    }
                    if (activity.shouldShowRequestPermissionRationale(Manifest.permission.READ_CONTACTS)/* ||
                        activity.shouldShowRequestPermissionRationale(Manifest.permission.WRITE_CONTACTS)*/) {
                        AlertDialog.Builder builder = AlertsCreator.createContactsPermissionDialog(activity, param -> {
                            askAboutContacts = param != 0;
                            if (param == 0) {
                                return;
                            }
                            askForPermissons(false);
                        });
                        showDialog(permissionDialog = builder.create());
                    } else {
                        askForPermissons(true);
                    }
                }
            }
        }
    }

    protected RecyclerListView getListView() {
        return listView;
    }

    @Override
    protected void onDialogDismiss(Dialog dialog) {
        super.onDialogDismiss(dialog);
        if (permissionDialog != null && dialog == permissionDialog && getParentActivity() != null && askAboutContacts) {
            askForPermissons(false);
        }
    }

    @TargetApi(Build.VERSION_CODES.M)
    private void askForPermissons(boolean alert) {
        Activity activity = getParentActivity();
        if (activity == null || !UserConfig.getInstance(currentAccount).syncContacts || activity.checkSelfPermission(Manifest.permission.READ_CONTACTS) == PackageManager.PERMISSION_GRANTED/* && activity.checkSelfPermission(Manifest.permission.WRITE_CONTACTS) == PackageManager.PERMISSION_GRANTED*/) {
            return;
        }
        if (alert && askAboutContacts) {
            AlertDialog.Builder builder = AlertsCreator.createContactsPermissionDialog(activity, param -> {
                MessagesController.getGlobalNotificationsSettings().edit().putBoolean("askAboutContacts2", false).commit();
                NotificationCenter.getInstance(currentAccount).postNotificationName(NotificationCenter.contactsPermissionBadgeCheck);
                askAboutContacts = param != 0;
                if (param == 0) {
                    return;
                }
                askForPermissons(false);
            });
            showDialog(builder.create());
            return;
        }
        permissionRequestTime = SystemClock.elapsedRealtime();
        ArrayList<String> permissons = new ArrayList<>();
        permissons.add(Manifest.permission.READ_CONTACTS);
        permissons.add(Manifest.permission.WRITE_CONTACTS);
        permissons.add(Manifest.permission.GET_ACCOUNTS);
        String[] items = permissons.toArray(new String[0]);
        try {
            activity.requestPermissions(items, 1);
        } catch (Exception e) {
            FileLog.e(e);
        }
    }

    @Override
    public void onRequestPermissionsResultFragment(int requestCode, String[] permissions, int[] grantResults) {
        if (requestCode == 1) {
            for (int a = 0; a < permissions.length; a++) {
                if (grantResults.length <= a) {
                    continue;
                }
                if (Manifest.permission.READ_CONTACTS.equals(permissions[a])) {
                    if (grantResults[a] == PackageManager.PERMISSION_GRANTED) {
                        ContactsController.getInstance(currentAccount).forceImportContacts();
                    } else {
                        MessagesController.getGlobalNotificationsSettings().edit()
                            .putBoolean("askAboutContacts", askAboutContacts = false)
                            .putBoolean("askAboutContacts2", false)
                            .apply();
                        if (SystemClock.elapsedRealtime() - permissionRequestTime < 200) {
                            try {
                                Intent intent = new Intent(Settings.ACTION_APPLICATION_DETAILS_SETTINGS);
                                Uri uri = Uri.fromParts("package", ApplicationLoader.applicationContext.getPackageName(), null);
                                intent.setData(uri);
                                getParentActivity().startActivity(intent);
                            } catch (Exception e) {
                                FileLog.e(e);
                            }
                        }
                    }
                    break;
                }
            }
        }
    }

    @Override
    public void onPause() {
        super.onPause();
        if (simpleActionBar != null) {
            simpleActionBar.closeSearchField();
        }
    }

    @Override
    public void didReceivedNotification(int id, int account, Object... args) {
        if (id == NotificationCenter.contactsDidLoad) {
            if (listViewAdapter != null) {
                if (!sortByName) {
                    listViewAdapter.setSortType(2, true);
                }
                listViewAdapter.notifyDataSetChanged();
            }
            updateFolderContacts();
            final RecyclerView.Adapter<?> resultsAdapter = getContactsSearchAdapter();
            if (resultsAdapter != null && listView != null && listView.getAdapter() == resultsAdapter) {
                searchContactResults(searchQuery);
            }
        } else if (id == NotificationCenter.updateInterfaces) {
            int mask = (Integer) args[0];
            if ((mask & MessagesController.UPDATE_MASK_AVATAR) != 0 || (mask & MessagesController.UPDATE_MASK_NAME) != 0 || (mask & MessagesController.UPDATE_MASK_STATUS) != 0) {
                updateVisibleRows(mask);
            }
            if ((mask & MessagesController.UPDATE_MASK_STATUS) != 0 && !sortByName && listViewAdapter != null) {
                scheduleSort();
            }
        } else if (id == NotificationCenter.encryptedChatCreated) {
            if (createSecretChat && creatingChat) {
                TLRPC.EncryptedChat encryptedChat = (TLRPC.EncryptedChat) args[0];
                Bundle args2 = new Bundle();
                args2.putInt("enc_id", encryptedChat.id);
                NotificationCenter.getInstance(currentAccount).postNotificationName(NotificationCenter.closeChats);
                presentFragment(new ChatActivity(args2), false);
            }
        } else if (id == NotificationCenter.closeChats) {
            if (!creatingChat) {
                removeSelfFromStack(true);
            }
        }
    }

    boolean scheduled;
    Runnable sortContactsRunnable = new Runnable() {
        @Override
        public void run() {
            listViewAdapter.sortOnlineContacts();
            scheduled = false;
        }
    };

    private void scheduleSort() {
        if (!scheduled) {
            scheduled = true;
            AndroidUtilities.cancelRunOnUIThread(sortContactsRunnable);
            AndroidUtilities.runOnUIThread(sortContactsRunnable, 5000);
        }
    }

    private void updateVisibleRows(int mask) {
        if (listView != null) {
            int count = listView.getChildCount();
            for (int a = 0; a < count; a++) {
                View child = listView.getChildAt(a);
                if (child instanceof UserCell) {
                    ((UserCell) child).update(mask);
                }
            }
        }
    }

    public void setDelegate(ContactsActivityDelegate delegate) {
        this.delegate = delegate;
    }

    public void setIgnoreUsers(LongSparseArray<TLRPC.User> users) {
        ignoreUsers = users;
    }

    public void setInitialSearchString(String initialSearchString) {
        this.initialSearchString = initialSearchString;
    }

    @Override
    public ArrayList<ThemeDescription> getThemeDescriptions() {
        ArrayList<ThemeDescription> themeDescriptions = new ArrayList<>();

        ThemeDescription.ThemeDescriptionDelegate cellDelegate = this::cellDelegateThemeColors;

        if (!hasMainTabs) {
            themeDescriptions.add(new ThemeDescription(fragmentView, 0, null, null, null, null, Theme.key_windowBackgroundGray));
        }
        themeDescriptions.add(new ThemeDescription(listView, ThemeDescription.FLAG_LISTGLOWCOLOR, null, null, null, null, Theme.key_actionBarDefault));




        themeDescriptions.add(new ThemeDescription(listView, ThemeDescription.FLAG_FASTSCROLL, null, null, null, null, Theme.key_fastScrollActive));
        themeDescriptions.add(new ThemeDescription(listView, ThemeDescription.FLAG_FASTSCROLL, null, null, null, null, Theme.key_fastScrollInactive));
        themeDescriptions.add(new ThemeDescription(listView, ThemeDescription.FLAG_FASTSCROLL, null, null, null, null, Theme.key_fastScrollText));

        themeDescriptions.add(new ThemeDescription(listView, 0, new Class[]{UserCell.class}, new String[]{"statusOnlineColor"}, null, null, cellDelegate, Theme.key_windowBackgroundWhiteBlueText));

        themeDescriptions.add(new ThemeDescription(listView, ThemeDescription.FLAG_TEXTCOLOR | ThemeDescription.FLAG_CHECKTAG, new Class[]{TextCell.class}, new String[]{"textView"}, null, null, null, Theme.key_windowBackgroundWhiteBlueText2));

        if (floatingButton != null) {
            themeDescriptions.add(new ThemeDescription(floatingButton.imageView, ThemeDescription.FLAG_BACKGROUNDFILTER, null, null, null, null, Theme.key_chats_actionBackground));
            themeDescriptions.add(new ThemeDescription(floatingButton.imageView, ThemeDescription.FLAG_BACKGROUNDFILTER | ThemeDescription.FLAG_DRAWABLESELECTEDSTATE, null, null, null, null, Theme.key_chats_actionPressedBackground));
        }


        return themeDescriptions;
    }

//    private int lastListScrollState;
//    private boolean canScrollByAnimation;
//    private float lastSearchFieldHeight;
//    private float scrollByAcc;

    private void invalidateContactBackground() {
        if (listView != null) listView.invalidate();
        if (contentView != null) contentView.invalidate();
    }

    @Override
    public void onFactorChanged(int id, float factor, float fraction, FactorAnimator callee) {
        if (id == ANIMATOR_ID_SEARCH_PAGE_VISIBLE) {
            invalidateContactBackground();
        } else if (id == ANIMATOR_ID_SECTION_LETTERS) {
            listViewAdapter.setSectionLettersProgress(factor);
            listView.invalidate();
        }
    }

    @Override
    public boolean canParentTabsSlide(MotionEvent ev, boolean forward) {
        if (contactFolderTabs != null && contactFolderTabs.getVisibility() == View.VISIBLE
                && ev.getY() >= contactFolderTabs.getTop() && ev.getY() < contactFolderTabs.getBottom()
                && ev.getX() >= contactFolderTabs.getLeft() && ev.getX() < contactFolderTabs.getRight()) {
            return false;
        }
        if (listView != null && listView.getFastScroll() != null && listView.getFastScroll().isPressed()) {
            return false;
        }
        return true;
    }


    /* * */

    @Override
    public boolean isSupportEdgeToEdge() {
        return true;
    }

    private int additionNavigationBarHeight;
    private int additionFloatingButtonOffset;
    private float additionalFloatingTranslation;
    private int navigationBarHeight;
    private int imeInsetAnimatedHeight;

    @Override
    public View getAnimatedInsetsTargetView() {
        return fragmentView;
    }

    @Override
    public void onAnimatedInsetsChanged(View view, WindowInsetsCompat insets) {
        imeInsetAnimatedHeight = insets.getInsets(WindowInsetsCompat.Type.ime()).bottom;
        checkUi_emptyView();
    }

    @NonNull
    private WindowInsetsCompat onApplyWindowInsets(@NonNull View v, @NonNull WindowInsetsCompat insets) {
        final Insets systemInsets = AndroidUtilities.getDefaultWindowInsets(insets, false);
        navigationBarHeight = systemInsets.bottom;
        statusBarInset = systemInsets.top;

        checkUi_listViewPadding();
        checkUi_floatingButtonPosition();
        checkUi_emptyView();

        return WindowInsetsCompat.CONSUMED;
    }

    @Override
    public void onInsets(int left, int top, int right, int bottom) {
        navigationBarHeight = bottom;
        statusBarInset = top;
        checkUi_listViewPadding();
        checkUi_floatingButtonPosition();
        checkUi_emptyView();
    }

    private void checkUi_emptyView() {
        if (emptyView != null) {
            emptyView.setKeyboardHeight(Math.max(navigationBarHeight + additionNavigationBarHeight, imeInsetAnimatedHeight), false);
        }
    }

    private int statusBarInset;

    private void checkUi_listViewPadding() {
        int headerHeight = ActionBar.getCurrentActionBarHeight();
        if (contactFolderTabs != null && contactFolderTabs.getVisibility() == View.VISIBLE) {
            headerHeight = Math.max(headerHeight, simpleActionBar.getMeasuredHeight() - statusBarInset) + dp(FOLDER_TAB_HEIGHT);
        }
        BaseFragmentSimpleGlass.setListViewParams(listView, statusBarInset, navigationBarHeight, headerHeight, additionNavigationBarHeight);
    }

    private boolean lastIsEmpty;

    private void checkUi_searchFieldHint() {
        final boolean isEmpty = listViewAdapter != null && listViewAdapter.isEmpty();

        final boolean inFolder = isContactFolderAccountActive() && selectedContactFolderId != 0;
        if (lastIsEmpty != isEmpty || lastHintInFolder != inFolder || !hintSet) {
            searchItem.setSearchFieldHint(inFolder ? WegramStrings.getString(getContext(), R.string.WgSearchInContactFolder)
                    : getString(isEmpty ? R.string.SearchPeopleByUsername : R.string.SearchContacts));
            lastHintInFolder = inFolder;
            lastIsEmpty = isEmpty;
            hintSet = true;
        }
    }

    private boolean hintSet;
    private boolean lastHintInFolder;


    private void checkUi_sortItem() {
        if (sortItem != null) {
            sortItem.setShown(listViewAdapter != null && !listViewAdapter.isEmpty() &&
                    (folderContactsAdapter == null || listView.getAdapter() != folderContactsAdapter), true);
        }
    }


    private void checkUi_floatingButtonPosition() {
        if (floatingButton != null) {
            floatingButton.setTranslationY(-navigationBarHeight - additionFloatingButtonOffset - additionalFloatingTranslation);
        }
    }

    private void checkUi_floatingButtonVisible() {
        if (floatingButton != null && listViewAdapter != null) {
            floatingButton.setButtonVisible(floatingButtonVisibleByScroll && !searching && !listViewAdapter.isEmpty(), true);
        }
    }



    /* Glass */

    @Override
    protected RecyclerListView getListViewForSimpleGlass() {
        return listView;
    }

    @Override
    protected void onViewCreated(View view) {
        super.onViewCreated(view);
        // BaseFragment installs its list-only capture after createView returns.
        glassEngine.setCaptureSignatureWriter(out -> {
            if (themedBackgroundAlpha > 0f) {
                WegramDialogsHeader.addCaptureSignature(out, contentView, themedBackgroundAlpha);
                out.add(contactCardColor());
                out.add(themedToolbarListClip);
            }
        });
        getBaseSimpleGlass().setCapture((canvas, position) -> {
            final int save = canvas.getSaveCount();
            if (themedBackgroundAlpha > 0f) {
                canvas.save();
                canvas.clipRect(position);
                WegramDialogsHeader.drawForCapture(canvas, contentView, 0, contentView.getHeight(), themedBackgroundAlpha);
                canvas.clipRect(0, themedToolbarListClip, contentView.getWidth(), contentView.getHeight());
            }
            Blur3Utils.captureRelativeParent(listView, canvas, position, listView, contentView);
            canvas.restoreToCount(save);
        });
    }

    @Override
    public GlassSourceRenderNode getGlassSource() {
        return getBaseSimpleGlass().getGlassSource();
    }

    @Override
    public GlassSourceRenderNode getFrostedGlassSource() {
        return getBaseSimpleGlass().getFrostedGlassSource();
    }

    @Override
    public boolean drawEdgeNavigationBar() {
        return !hasMainTabs;
    }


    @Override
    public void onParentScrollToTop() {
        if (layoutManager.findFirstVisibleItemPosition() < 15) {
            listView.smoothScrollToPosition(0);
        } else {
            scrollHelper.setScrollDirection(RecyclerAnimationScrollHelper.SCROLL_DIRECTION_UP);
            scrollHelper.scrollToPosition(0, 0, false, true);
        }
    }

    @Override
    public void onThemeColorsChanged() {
        try {
            super.onThemeColorsChanged();
            refreshWallpaperContactColors();
            cellDelegateThemeColors();
            applyThemeColorsHook();
    
        } catch (Exception e) {
            FileLog.e(e);
        }
    }

    private void applyThemeColorsHook() {
        try {
            if (listView != null) {
                updateWallpaperContactCards();
                listView.updateFastScrollColors();
                listView.invalidate();
            }
            if (contentView != null) {
                if (hasThemedHeader()) {
                    WegramDialogsHeader.prepare(contentView, contentView.getWidth());
                }
                contentView.invalidate();
            }
            if (contactFolderTabs != null) {
                contactFolderTabs.updateColors();
            }
        } catch (Exception e) {
            FileLog.e(e);
        }
    }

    private void cellDelegateThemeColors() {
        // the simple header is a Theme.Colorable, recolored by ThemeBind
    }

    /** theme editor: colors this page shows (former ThemeDescription keys) */
    @Override
    public void addThemeColorKeys(HashSet<Integer> keys) {
        super.addThemeColorKeys(keys);
        keys.add(Theme.key_chats_secretName);
        keys.add(Theme.key_chats_name);
        keys.add(Theme.key_windowBackgroundWhiteBlueText3);
        keys.add(Theme.key_windowBackgroundWhiteGrayText3);
        keys.add(Theme.key_chats_verifiedBackground);
        keys.add(Theme.key_chats_verifiedCheck);
        keys.add(Theme.key_graySection);
        keys.add(Theme.key_graySectionText);
        keys.add(Theme.key_windowBackgroundWhiteGrayIcon);
        keys.add(Theme.key_windowBackgroundWhiteBlackText);
        keys.add(Theme.key_avatar_backgroundPink);
        keys.add(Theme.key_avatar_backgroundBlue);
        keys.add(Theme.key_avatar_backgroundCyan);
        keys.add(Theme.key_avatar_backgroundGreen);
        keys.add(Theme.key_avatar_backgroundViolet);
        keys.add(Theme.key_avatar_backgroundOrange);
        keys.add(Theme.key_avatar_backgroundRed);
        keys.add(Theme.key_avatar_text);
        keys.add(Theme.key_windowBackgroundWhiteGrayText);
        keys.add(Theme.key_divider);
        keys.add(Theme.key_windowBackgroundWhiteGrayText4);
        keys.add(Theme.key_listSelector);
        keys.add(Theme.key_actionBarDefaultSelector);
        keys.add(Theme.key_actionBarDefaultTitle);
        keys.add(Theme.key_actionBarDefaultIcon);
        keys.add(Theme.key_actionBarDefault);
        keys.add(Theme.key_windowBackgroundGray);
        keys.add(Theme.key_windowBackgroundWhite);
    }
}
