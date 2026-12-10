package org.telegram.ui;

import android.content.Context;
import android.content.DialogInterface;
import android.graphics.PorterDuff;
import android.text.TextUtils;
import android.view.Gravity;
import android.view.View;
import android.view.ViewGroup;
import android.view.inputmethod.EditorInfo;
import android.widget.TextView;

import androidx.recyclerview.widget.LinearLayoutManager;
import androidx.recyclerview.widget.RecyclerView;

import org.telegram.messenger.ChatObject;
import org.telegram.messenger.DialogObject;
import org.telegram.messenger.MessagesStorage.TopicKey;
import org.telegram.messenger.NotificationCenter;
import org.telegram.messenger.R;
import org.telegram.messenger.WegramLocal;
import org.telegram.tgnet.TLRPC;
import org.telegram.ui.ActionBar.ActionBar;
import org.telegram.ui.ActionBar.AlertDialog;
import org.telegram.ui.ActionBar.BaseFragment;
import org.telegram.ui.ActionBar.SimpleActionBarDoneButton;
import org.telegram.ui.ActionBar.Theme;
import org.telegram.ui.ActionBar.ThemeBind;
import org.telegram.ui.Cells.EditEmojiTextCell;
import org.telegram.ui.Cells.HeaderCell;
import org.telegram.ui.Cells.ShadowSectionCell;
import org.telegram.ui.Cells.TextCell;
import org.telegram.ui.Cells.TextInfoPrivacyCell;
import org.telegram.ui.Cells.UserCell;
import org.telegram.ui.Components.BulletinFactory;
import org.telegram.ui.Components.EditTextEmoji;
import org.telegram.ui.Components.EditTextSuggestionsFix;
import org.telegram.ui.Components.EmojiView;
import org.telegram.ui.Components.LayoutHelper;
import org.telegram.ui.Components.RecyclerListView;
import org.telegram.ui.Components.SizeNotifierFrameLayout;
import org.telegram.ui.ForwardGroupStore.WriteResult;
import org.telegram.utils.localization.WegramStrings;

import java.util.ArrayList;
import java.util.Collections;
import java.util.List;
import java.util.UUID;

import static org.telegram.messenger.LocaleController.getString;

/** Edits a local forwarding group using the controls from the chat-folder editor. */
public final class WegramForwardGroupEditActivity extends BaseFragment implements NotificationCenter.NotificationCenterDelegate {
    private static final int DONE = 1;
    private static final int FIRST_TARGET_ROW = 5;
    private static final int NAME_HEADER = 0;
    private static final int NAME = 1;
    private static final int GAP = 2;
    private static final int TARGETS_HEADER = 3;
    private static final int ADD_TARGETS = 4;
    private static final int TARGET = 5;
    private static final int INFO = 6;
    private static final int DELETE = 7;

    private final ForwardGroupStore store;
    private final String groupId;
    private final ArrayList<TopicKey> targets;
    private List<TopicKey> originalTargets;
    private String originalName = "";
    private String name = "";
    private RecyclerListView listView;
    private EditorAdapter adapter;
    private EditEmojiTextCell nameCell;
    private SimpleActionBarDoneButton done;

    public WegramForwardGroupEditActivity(int account, String groupId, ArrayList<TopicKey> initialTargets) {
        setCurrentAccount(account);
        store = new ForwardGroupStore(account);
        this.groupId = groupId;
        targets = initialTargets == null ? new ArrayList<>() : new ArrayList<>(initialTargets);
    }

    @Override
    public boolean onFragmentCreate() {
        if (!store.isActive() || !super.onFragmentCreate()) {
            return false;
        }
        if (groupId != null) {
            ForwardGroupStore.Group group = store.get(groupId);
            if (group == null) {
                return false;
            }
            originalName = name = group.name;
            targets.clear();
            targets.addAll(group.targets);
        }
        originalTargets = groupId == null ? Collections.emptyList() : new ArrayList<>(targets);
        getNotificationCenter().addObserver(this, NotificationCenter.appDidLogout);
        return true;
    }

    @Override
    public void onFragmentDestroy() {
        getNotificationCenter().removeObserver(this, NotificationCenter.appDidLogout);
        releaseNameCell();
        super.onFragmentDestroy();
    }

    @Override
    public void clearViews() {
        releaseNameCell();
        super.clearViews();
    }

    @Override
    public void onResume() {
        super.onResume();
        if (!store.isActive()) {
            finishFragment();
        } else if (nameCell != null) {
            nameCell.editTextEmoji.onResume();
        }
    }

    @Override
    public void onPause() {
        if (nameCell != null) {
            nameCell.editTextEmoji.onPause();
        }
        super.onPause();
    }

    @Override
    public void didReceivedNotification(int id, int account, Object... arguments) {
        if (id == NotificationCenter.appDidLogout && account == currentAccount) {
            finishFragment();
        }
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
        simpleActionBar.setBackButtonImage(R.drawable.ic_ab_back);
        simpleActionBar.setTitle(groupId == null ? text(R.string.WgNewTargetGroup) : originalName);
        simpleActionBar.setActionBarMenuOnItemClick(new ActionBar.ActionBarMenuOnItemClick() {
            @Override
            public void onItemClick(int id) {
                if (id == DONE) {
                    save();
                } else if (id == -1 && onBackPressed(true)) {
                    finishFragment();
                }
            }
        });
        done = simpleActionBar.createDoneButton(DONE, getString(groupId == null ? R.string.Create : R.string.Save));
        done.setActive(hasChanges(), false);

        SizeNotifierFrameLayout root = new SizeNotifierFrameLayout(context) {
            @Override
            public void addView(View child) {
                if (child instanceof EmojiView) {
                    addView(child, LayoutHelper.createFrame(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT, Gravity.BOTTOM));
                } else {
                    super.addView(child);
                }
            }
        };
        fragmentView = root;
        root.setFocusableInTouchMode(true);
        listView = new RecyclerListView(context, getResourceProvider()) {
            @Override
            public Integer getSelectorColor(int position) {
                return adapter != null && position >= 0 && position < adapter.getItemCount() && adapter.getItemViewType(position) == DELETE
                        ? Theme.multAlpha(getThemedColor(Theme.key_text_RedRegular), .12f)
                        : getThemedColor(Theme.key_listSelector);
            }
        };
        listView.setSections();
        ThemeBind.backgroundColor(root, Theme.key_windowBackgroundGray, getResourceProvider());
        listView.setSectionsDrawBackground(true);
        listView.setVerticalScrollBarEnabled(false);
        listView.setLayoutManager(new LinearLayoutManager(context));
        root.addView(listView, LayoutHelper.createFrame(LayoutHelper.MATCH_PARENT, LayoutHelper.MATCH_PARENT));
        adapter = new EditorAdapter(context, root);
        listView.setAdapter(adapter);
        listView.setOnItemClickListener((view, position) -> {
            if (!canInteract() || position < 0 || position >= adapter.getItemCount()) {
                return;
            }
            int type = adapter.getItemViewType(position);
            if (type == ADD_TARGETS) {
                chooseTargets();
            } else if (type == TARGET) {
                confirmRemove(position, (UserCell) view);
            } else if (type == DELETE) {
                ForwardGroupStore.Group group = store.get(groupId);
                if (group != null) {
                    closeInput();
                    confirmDelete(this, store, group, this::finishFragment);
                }
            }
        });
        listView.setOnItemLongClickListener((view, position) -> {
            if (!canInteract() || !(view instanceof UserCell) || position < FIRST_TARGET_ROW || position >= FIRST_TARGET_ROW + targets.size()) {
                return false;
            }
            confirmRemove(position, (UserCell) view);
            return true;
        });
        return root;
    }

    @Override
    public boolean onBackPressed(boolean invoked) {
        if (store.isWriting()) {
            return false;
        }
        if (nameCell != null && nameCell.editTextEmoji.isPopupShowing()) {
            if (invoked) {
                nameCell.editTextEmoji.hidePopup(true);
            }
            return false;
        }
        if (!canInteract() || !hasChanges()) {
            return true;
        }
        if (invoked) {
            closeInput();
            showDialog(new AlertDialog.Builder(getParentActivity(), getResourceProvider())
                    .setTitle(getString(R.string.FilterDiscardTitle))
                    .setPositiveButton(getString(groupId == null ? R.string.Create : R.string.Save), (dialog, which) -> save())
                    .setNegativeButton(getString(R.string.Discard), (dialog, which) -> finishFragment())
                    .create());
        }
        return false;
    }

    private void chooseTargets() {
        closeInput();
        DialogsActivity.editGroupTargets(this, targets, selected -> {
            if (!isFinished && store.isActive()) {
                targets.clear();
                targets.addAll(selected);
                refreshTargets();
            }
        });
    }

    private void confirmRemove(int position, UserCell cell) {
        TopicKey target = targets.get(position - FIRST_TARGET_ROW);
        CharSequence title = cell.getName();
        closeInput();
        AlertDialog dialog = new AlertDialog.Builder(getParentActivity(), getResourceProvider())
                .setTitle(getString(R.string.Remove))
                .setMessage(text(R.string.WgTargetGroupRemoveConfirm, title))
                .setNegativeButton(getString(R.string.Cancel), null)
                .setPositiveButton(getString(R.string.Remove), (unused, which) -> {
                    if (canInteract() && targets.remove(target)) {
                        refreshTargets();
                    }
                }).create();
        showDialog(dialog);
        colorDestructive(dialog, getResourceProvider());
    }

    static void confirmDelete(BaseFragment fragment, ForwardGroupStore store, ForwardGroupStore.Group group, Runnable onDeleted) {
        if (fragment.isFinished || fragment.getParentActivity() == null || !fragment.isLastFragment()
                || !store.isActive() || store.isWriting()) {
            return;
        }
        String prompt = WegramStrings.contextForLanguage(fragment.getContext()).getString(R.string.WgTargetGroupDeleteConfirm, group.name);
        AlertDialog dialog = new AlertDialog.Builder(fragment.getParentActivity(), fragment.getResourceProvider())
                .setTitle(getString(R.string.Delete))
                .setMessage(prompt)
                .setNegativeButton(getString(R.string.Cancel), null)
                .setPositiveButton(getString(R.string.Delete), (unused, which) -> {
                    if (fragment.isFinished || !fragment.isLastFragment() || !store.isActive() || store.isWriting()) {
                        return;
                    }
                    store.remove(group.id, result -> {
                        if (fragment.isFinished || fragment.getParentActivity() == null || !fragment.isLastFragment()
                                || result == WriteResult.STALE) {
                            return;
                        }
                        if (result == WriteResult.SAVED) {
                            onDeleted.run();
                        } else {
                            BulletinFactory.of(fragment).createErrorBulletin(WegramUi.text(fragment.getContext(), R.string.WgTargetGroupDeleteError)).show();
                        }
                    });
                }).create();
        fragment.showDialog(dialog);
        colorDestructive(dialog, fragment.getResourceProvider());
    }

    private static void colorDestructive(AlertDialog dialog, Theme.ResourcesProvider resourcesProvider) {
        View button = dialog.getButton(DialogInterface.BUTTON_POSITIVE);
        if (button instanceof TextView) {
            ThemeBind.textColor((TextView) button, Theme.key_text_RedBold, resourcesProvider);
        }
    }

    private void save() {
        if (!canInteract()) {
            return;
        }
        String cleanName = name.trim();
        if (cleanName.isEmpty() || cleanName.length() > Math.max(ForwardGroupStore.MAX_NAME_LENGTH, originalName.length())) {
            if (nameCell != null) {
                nameCell.editTextEmoji.getEditText().setError(text(R.string.WgGroupName));
                nameCell.editTextEmoji.openKeyboard();
            }
            return;
        }
        if (targets.isEmpty()) {
            BulletinFactory.of(this).createErrorBulletin(text(R.string.WgTargetGroupSelectionHint)).show();
            return;
        }
        if (groupId == null) {
            store.save(UUID.randomUUID().toString(), cleanName, targets, this::finishSave);
        } else {
            store.update(groupId, cleanName, targets, this::finishSave);
        }
        updateWriteState();
    }

    private void finishSave(WriteResult result) {
        if (isFinished || getParentActivity() == null) {
            return;
        }
        updateWriteState();
        if (!canInteract() || result == WriteResult.STALE) {
            return;
        }
        if (result == WriteResult.SAVED) {
            closeInput();
            finishFragment();
        } else {
            int message = result == WriteResult.DUPLICATE ? R.string.WgDuplicate
                    : result == WriteResult.CAPACITY_LIMIT ? R.string.WgTargetGroupCapacityLimit
                    : R.string.WgTargetGroupSaveError;
            BulletinFactory.of(this).createErrorBulletin(text(message)).show();
        }
    }

    private void updateWriteState() {
        if (done != null) done.setLoading(store.isWriting(), true);
        if (nameCell != null) nameCell.editTextEmoji.getEditText().setEnabled(!store.isWriting());
    }

    private void refreshTargets() {
        if (adapter != null) {
            adapter.notifyDataSetChanged();
        }
        updateDone();
    }

    private boolean hasChanges() {
        return !originalName.equals(name.trim()) || !originalTargets.equals(targets);
    }

    private void updateDone() {
        if (done != null) {
            done.setActive(hasChanges(), true);
        }
    }

    private boolean canInteract() {
        return !isFinished && getParentActivity() != null && isLastFragment() && store.isActive() && !store.isWriting();
    }

    private void closeInput() {
        if (nameCell != null) {
            nameCell.editTextEmoji.hidePopup(true);
            nameCell.editTextEmoji.closeKeyboard();
            nameCell.editTextEmoji.getEditText().clearFocus();
        }
    }

    private void releaseNameCell() {
        if (nameCell != null) {
            nameCell.editTextEmoji.onDestroy();
            nameCell = null;
        }
    }

    private String text(int id, Object... args) {
        return args.length == 0 ? WegramUi.text(getContext(), id) : WegramStrings.contextForLanguage(getContext()).getString(id, args);
    }

    private class EditorAdapter extends RecyclerListView.SelectionAdapter {
        private final Context context;
        private final SizeNotifierFrameLayout root;

        EditorAdapter(Context context, SizeNotifierFrameLayout root) {
            this.context = context;
            this.root = root;
        }

        @Override
        public int getItemCount() {
            return FIRST_TARGET_ROW + targets.size() + (groupId == null ? 1 : 3);
        }

        @Override
        public int getItemViewType(int position) {
            if (position < FIRST_TARGET_ROW) {
                return position;
            }
            int following = position - FIRST_TARGET_ROW - targets.size();
            return following < 0 ? TARGET : following == 0 ? INFO : following == 1 ? DELETE : GAP;
        }

        @Override
        public boolean isEnabled(RecyclerView.ViewHolder holder) {
            int type = holder.getItemViewType();
            return type == ADD_TARGETS || type == TARGET || type == DELETE;
        }

        @Override
        public RecyclerView.ViewHolder onCreateViewHolder(ViewGroup parent, int type) {
            View view;
            switch (type) {
                case NAME_HEADER:
                case TARGETS_HEADER:
                    HeaderCell header = new HeaderCell(context, 22, getResourceProvider());
                    header.setText(type == NAME_HEADER ? text(R.string.WgGroupName) : getString(R.string.FilterInclude));
                    view = header;
                    break;
                case NAME:
                    nameCell = new EditEmojiTextCell(context, root, text(R.string.WgGroupName), false,
                            Math.max(ForwardGroupStore.MAX_NAME_LENGTH, originalName.length()),
                            EditTextEmoji.STYLE_GIFT, getResourceProvider()) {
                        @Override
                        protected void onTextChanged(CharSequence value) {
                            name = value.toString();
                            updateDone();
                        }
                    };
                    nameCell.setAllowEntities(false).setAllowEmojiSearch(true);
                    nameCell.editTextEmoji.getEditText().addTextChangedListener(new EditTextSuggestionsFix());
                    nameCell.whenHitEnter(WegramForwardGroupEditActivity.this::closeInput);
                    nameCell.editTextEmoji.getEditText().setImeOptions(EditorInfo.IME_ACTION_DONE | EditorInfo.IME_FLAG_NO_EXTRACT_UI);
                    view = nameCell;
                    break;
                case GAP:
                    view = new ShadowSectionCell(context, getResourceProvider());
                    break;
                case INFO:
                    TextInfoPrivacyCell info = new TextInfoPrivacyCell(context, getResourceProvider());
                    info.setText(text(R.string.WgTargetGroupSelectionHint));
                    view = info;
                    break;
                case TARGET:
                    UserCell user = new UserCell(context, 6, 0, false, getResourceProvider());
                    user.setSelfAsSavedMessages(true);
                    view = user;
                    break;
                default:
                    TextCell action = new TextCell(context, 24, false, false, getResourceProvider());
                    action.heightDp = 48;
                    view = action;
                    break;
            }
            return new RecyclerListView.Holder(view);
        }

        @Override
        public void onBindViewHolder(RecyclerView.ViewHolder holder, int position) {
            switch (holder.getItemViewType()) {
                case NAME:
                    EditEmojiTextCell field = (EditEmojiTextCell) holder.itemView;
                    if (!TextUtils.equals(name, field.getText())) {
                        field.setText(name);
                    }
                    break;
                case ADD_TARGETS:
                    TextCell add = (TextCell) holder.itemView;
                    add.setTextAndIcon(getString(R.string.FilterAddChats), R.drawable.msg2_chats_add, !targets.isEmpty());
                    add.setImageLeft(24);
                    add.setOffsetFromImage(72);
                    ThemeBind.textColor(add.getTextView(), Theme.key_windowBackgroundWhiteBlueText4, getResourceProvider());
                    ThemeBind.colorFilter(add.getImageView(), Theme.key_windowBackgroundWhiteBlueText2, getResourceProvider(), PorterDuff.Mode.MULTIPLY);
                    break;
                case TARGET:
                    int index = position - FIRST_TARGET_ROW;
                    bindTarget((UserCell) holder.itemView, targets.get(index), index < targets.size() - 1);
                    break;
                case DELETE:
                    TextCell delete = (TextCell) holder.itemView;
                    delete.setText(getString(R.string.Delete), false);
                    ThemeBind.textColor(delete.getTextView(), Theme.key_text_RedRegular, getResourceProvider());
                    break;
            }
        }
    }

    private void bindTarget(UserCell cell, TopicKey target, boolean divider) {
        long id = target.dialogId;
        if (DialogObject.isChatDialog(id)) {
            TLRPC.Chat chat = getMessagesController().getChat(-id);
            if (chat != null) {
                String name = WegramLocal.title(currentAccount, chat);
                String label = target.topicId == 0 ? name : ForwardGroupStore.title(currentAccount, target);
                String status = ChatObject.isChannelAndNotMegaGroup(chat) ? getString(R.string.FilterChannels) : getString(R.string.FilterGroups);
                cell.setData(chat, label, status, 0, divider);
                return;
            }
        } else {
            TLRPC.EncryptedChat encrypted = DialogObject.isEncryptedDialog(id)
                    ? getMessagesController().getEncryptedChat(DialogObject.getEncryptedChatId(id)) : null;
            TLRPC.User user = getMessagesController().getUser(encrypted == null ? id : encrypted.user_id);
            if (user != null) {
                String status = getString(user.bot ? R.string.Bot : user.contact ? R.string.FilterContact : R.string.FilterNonContact);
                cell.setData(user, encrypted, null, status, 0, divider);
                return;
            }
        }
        cell.setData("existing_chats", ForwardGroupStore.title(currentAccount, target), null, 0, divider);
    }
}
