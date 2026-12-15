package org.telegram.ui;

import static org.telegram.messenger.AndroidUtilities.dp;

import android.annotation.SuppressLint;
import android.content.Context;
import android.graphics.Canvas;
import android.graphics.PorterDuff;
import android.text.InputType;
import android.text.TextUtils;
import android.view.ActionMode;
import android.view.Gravity;
import android.view.Menu;
import android.view.MotionEvent;
import android.view.View;
import android.view.accessibility.AccessibilityNodeInfo;
import android.view.inputmethod.BaseInputConnection;
import android.widget.ImageView;
import android.widget.LinearLayout;
import android.widget.TextView;

import androidx.recyclerview.widget.RecyclerView;

import org.telegram.messenger.AndroidUtilities;
import org.telegram.messenger.LocaleController;
import org.telegram.messenger.NotificationCenter;
import org.telegram.messenger.QuickReplyStore;
import org.telegram.messenger.QuickReplyStore.Library;
import org.telegram.messenger.QuickReplyStore.Reply;
import org.telegram.messenger.QuickReplyStore.WriteResult;
import org.telegram.messenger.R;
import org.telegram.messenger.UserConfig;
import org.telegram.ui.ActionBar.AlertDialog;
import org.telegram.ui.ActionBar.Theme;
import org.telegram.ui.ActionBar.ThemeBind;
import org.telegram.ui.Components.BulletinFactory;
import org.telegram.ui.Components.EditTextBoldCursor;
import org.telegram.ui.Components.EditTextCaption;
import org.telegram.ui.Components.LayoutHelper;
import org.telegram.ui.Components.RecyclerListView;
import org.telegram.ui.Components.UItem;
import org.telegram.ui.Components.UniversalAdapter;
import org.telegram.ui.Components.UniversalFragment;
import org.telegram.ui.Components.UniversalRecyclerView;

import java.util.ArrayList;
import java.util.List;

final class WegramQuickRepliesActivity extends UniversalFragment implements NotificationCenter.NotificationCenterDelegate {
    private static final int ADD_ROW = 1;
    private final long owner;
    private final long ownerSession;
    private int writeVersion;
    private boolean writePending;

    WegramQuickRepliesActivity(int account) {
        setCurrentAccount(account);
        owner = QuickReplyStore.owner(account);
        ownerSession = QuickReplyStore.session(account, owner);
    }

    @Override
    public boolean onFragmentCreate() {
        if (!hasOwner() || !super.onFragmentCreate()) {
            return false;
        }
        NotificationCenter.getGlobalInstance().addObserver(this, NotificationCenter.reloadInterface);
        getNotificationCenter().addObserver(this, NotificationCenter.appDidLogout);
        return true;
    }

    @Override
    public void onFragmentDestroy() {
        writeVersion++;
        NotificationCenter.getGlobalInstance().removeObserver(this, NotificationCenter.reloadInterface);
        getNotificationCenter().removeObserver(this, NotificationCenter.appDidLogout);
        super.onFragmentDestroy();
    }

    @Override
    protected boolean useSimpleActionBar() {
        return true;
    }

    @Override
    public boolean isSupportEdgeToEdge() {
        return true;
    }

    @Override
    protected RecyclerListView getListViewForSimpleGlass() {
        return listView;
    }

    @Override
    public View createView(Context context) {
        setHasOwnBackground(true);
        View view = super.createView(context);
        listView.adapter.setApplyBackground(false);
        listView.setSections();
        listView.setSectionsDrawBackground(true);
        listView.listenReorder((section, rows) -> {
            if (writePending || !hasOwner()) {
                return;
            }
            List<Long> ids = new ArrayList<>(rows.size());
            for (UItem row : rows) {
                ids.add((Long) row.object);
            }
            final int operation = beginWrite();
            QuickReplyStore.reorder(currentAccount, owner, ids,
                    result -> finishListWrite(operation, result));
        });
        listView.setReorderLongPressEnabled(false);
        updateReorderAllowed();
        return view;
    }

    @Override
    public void onResume() {
        super.onResume();
        if (!hasOwner()) {
            finishFragment();
            return;
        }
        refreshRows(false);
    }

    @Override
    public void didReceivedNotification(int id, int account, Object... args) {
        if (id == NotificationCenter.appDidLogout) {
            finishFragment();
        } else if (id == NotificationCenter.reloadInterface && listView != null) {
            if (simpleActionBar != null) {
                simpleActionBar.setTitle(getTitle());
            } else if (actionBar != null) {
                actionBar.setTitle(getTitle());
            }
            if (listView.isReordering()) {
                listView.adapter.reorderDone();
            }
            refreshRows(false);
        }
    }

    @Override
    protected CharSequence getTitle() {
        return text(R.string.WgQuickReplies);
    }

    @Override
    protected void fillItems(ArrayList<UItem> items, UniversalAdapter adapter) {
        if (!hasOwner()) {
            return;
        }
        final Library library = QuickReplyStore.library(currentAccount, owner);
        final List<Reply> replies = library.replies;
        final int hint;
        if (library.canWrite()) {
            items.add(UItem.asButton(ADD_ROW, R.drawable.msg_add, text(R.string.WgQuickReplyAdd)).accent());
            hint = replies.isEmpty() ? R.string.WgQuickReplyEmpty : R.string.WgQuickReplyManageInfo;
        } else {
            hint = R.string.WgQuickReplyReadOnly;
        }
        items.add(UItem.asShadow(text(hint)));
        if (!replies.isEmpty()) {
            adapter.reorderSectionStart();
            for (Reply reply : replies) {
                items.add(ReplyCell.Factory.of(reply, library.canWrite() && replies.size() > 1));
            }
            adapter.reorderSectionEnd();
            items.add(UItem.asShadow(null));
        }
    }

    @Override
    protected void onClick(UItem item, View view, int position, float x, float y) {
        if (!canEdit() || listView.isReordering()) {
            return;
        }
        if (item.id == ADD_ROW) {
            showEditor(null);
        } else {
            Reply reply = getClickedReply(item, view);
            if (reply != null) {
                showEditor(reply);
            }
        }
    }

    @Override
    protected boolean onLongClick(UItem item, View view, int position, float x, float y) {
        if (!canEdit() || listView.isReordering()) {
            return false;
        }
        Reply reply = getClickedReply(item, view);
        if (reply == null) {
            return false;
        }
        confirmDelete(reply);
        return true;
    }

    private Reply getClickedReply(UItem item, View view) {
        if (!(item.object instanceof Long) || !(view instanceof ReplyCell)) {
            return null;
        }
        final long id = (Long) item.object;
        if (((ReplyCell) view).boundReplyId != id) {
            return null;
        }
        for (Reply reply : QuickReplyStore.list(currentAccount, owner)) {
            if (reply.id == id) {
                return reply;
            }
        }
        return null;
    }

    private boolean hasOwner() {
        return ownerSession != 0 && currentAccount == UserConfig.selectedAccount
                && QuickReplyStore.session(currentAccount, owner) == ownerSession;
    }

    private boolean canEdit() {
        return hasOwner() && !writePending && QuickReplyStore.library(currentAccount, owner).canWrite();
    }

    private void updateReorderAllowed() {
        if (listView != null) {
            listView.allowReorder(canEdit());
        }
    }

    private int beginWrite() {
        writePending = true;
        updateReorderAllowed();
        return ++writeVersion;
    }

    private boolean finishWrite(int operation) {
        if (operation != writeVersion || isFinished || !hasOwner()) {
            return false;
        }
        writePending = false;
        return true;
    }

    private void finishListWrite(int operation, WriteResult result) {
        if (finishWrite(operation)) {
            refreshRows(result == WriteResult.SAVED);
            if (result != WriteResult.SAVED && !isPaused()) {
                showUpdateError(result);
            }
        }
    }

    private void refreshRows(boolean animated) {
        if (listView != null && !listView.isReordering()) {
            updateReorderAllowed();
            listView.adapter.update(animated);
        }
    }

    private void showEditor(Reply reply) {
        Context context = getParentActivity();
        if (context == null || !canEdit()) {
            return;
        }
        LinearLayout fields = new LinearLayout(context);
        fields.setOrientation(LinearLayout.VERTICAL);
        fields.setPadding(dp(24), 0, dp(24), dp(8));

        EditTextBoldCursor name = new EditTextBoldCursor(context);
        name.setSingleLine(true);
        bindField(fields, name, R.string.WgQuickReplyName, 0, reply == null ? "" : reply.name);

        EditTextBoldCursor command = new EditTextBoldCursor(context);
        command.setSingleLine(true);
        bindField(fields, command, R.string.WgQuickReplyCommand, R.string.WgQuickReplyCommandHint,
                reply == null ? "" : reply.command);

        EditTextBoldCursor keywords = new EditTextBoldCursor(context);
        keywords.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_MULTI_LINE);
        keywords.setMaxLines(2);
        bindField(fields, keywords, R.string.WgQuickReplyKeywords, R.string.WgQuickReplyKeywordsHint,
                reply == null ? "" : TextUtils.join(", ", reply.keywords));

        final Theme.ResourcesProvider resources = getResourceProvider();
        EditTextCaption content = new EditTextCaption(context, resources) {
            @Override
            protected void extendActionMode(ActionMode actionMode, Menu menu) {
                super.extendActionMode(actionMode, menu);
                if (hasSelection()) {
                    ChatActivity.fillActionModeMenu(menu, null, true, true);
                }
            }
        };
        content.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_MULTI_LINE |
                InputType.TYPE_TEXT_FLAG_CAP_SENTENCES);
        content.setTextSize(android.util.TypedValue.COMPLEX_UNIT_DIP, 16);
        content.setGravity(Gravity.TOP | Gravity.START);
        content.setMinLines(3);
        content.setMaxLines(6);
        content.setAllowTextEntitiesIntersection(true);
        content.setDelegate(content::invalidateEffects);
        bindField(fields, content, R.string.WgQuickReplyContent, R.string.WgQuickReplyFormatHint,
                reply == null ? "" : reply.formattedText(content.getPaint().getFontMetricsInt()));

        AlertDialog.Builder builder = new AlertDialog.Builder(context, resources)
                .setTitle(text(reply == null ? R.string.WgQuickReplyAdd : R.string.WgQuickReplyEdit))
                .setView(fields)
                .setNegativeButton(LocaleController.getString(R.string.Cancel), null)
                .setPositiveButton(LocaleController.getString(R.string.Save), null);
        if (reply != null) {
            builder.setNeutralButton(LocaleController.getString(R.string.Delete),
                    (d, which) -> AndroidUtilities.runOnUIThread(() -> confirmDelete(reply)));
        }
        AlertDialog dialog = builder.create();
        if (showDialog(dialog) == null) {
            return;
        }
        View save = dialog.getButton(AlertDialog.BUTTON_POSITIVE);
        if (save == null) {
            return;
        }
        final EditTextBoldCursor[] inputs = {name, command, keywords, content};
        final View[] buttons = {save, dialog.getButton(AlertDialog.BUTTON_NEGATIVE), dialog.getButton(AlertDialog.BUTTON_NEUTRAL)};
        save.setOnClickListener(v -> {
            if (!hasOwner()) {
                dialog.dismiss();
                return;
            }
            if (writePending) {
                return;
            }
            for (EditTextBoldCursor input : inputs) {
                input.clearComposingText();
                if (input.getText() != null) {
                    BaseInputConnection.removeComposingSpans(input.getText());
                }
                input.setError(null);
            }
            if (!requireText(name) || !requireText(command) || !requireText(content)) {
                return;
            }
            dialog.setMessage(null);
            final int operation = beginWrite();
            setEditorWriting(dialog, inputs, buttons, true);
            QuickReplyStore.save(currentAccount, owner, reply == null ? 0 : reply.id,
                    name.getText().toString(), command.getText().toString(), keywords.getText().toString(),
                    content.getTextToUse(), result -> {
                        if (!finishWrite(operation)) {
                            return;
                        }
                        refreshRows(result == WriteResult.SAVED);
                        if (!dialog.isShowing()) {
                            return;
                        }
                        if (result == WriteResult.SAVED) {
                            AndroidUtilities.hideKeyboard(fields.findFocus());
                            dialog.dismiss();
                            return;
                        }
                        setEditorWriting(dialog, inputs, buttons, false);
                        if (result == WriteResult.INVALID_FIELDS) {
                            command.setError(text(R.string.WgQuickReplySaveError));
                            command.requestFocus();
                        } else {
                            dialog.setMessage(updateErrorText(result));
                        }
                    });
        });
        if (reply == null) {
            name.requestFocus();
            name.post(() -> {
                if (dialog.isShowing() && name.hasFocus()) {
                    AndroidUtilities.showKeyboard(name);
                }
            });
        }
    }

    private static void setEditorWriting(AlertDialog dialog, EditTextBoldCursor[] fields, View[] buttons, boolean writing) {
        dialog.setCancelable(!writing);
        for (EditTextBoldCursor field : fields) {
            field.setEnabled(!writing);
        }
        for (View button : buttons) {
            if (button != null) {
                button.setEnabled(!writing);
            }
        }
    }

    private void bindField(LinearLayout fields, EditTextBoldCursor field, int label, int help, CharSequence initial) {
        Context context = fields.getContext();
        Theme.ResourcesProvider resources = getResourceProvider();
        TextView labelView = new TextView(context);
        labelView.setText(text(label));
        labelView.setTextSize(android.util.TypedValue.COMPLEX_UNIT_DIP, 13);
        labelView.setLabelFor(View.generateViewId());
        field.setId(labelView.getLabelFor());
        ThemeBind.textColor(labelView, Theme.key_dialogTextGray, resources);
        fields.addView(labelView, LayoutHelper.createLinear(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT,
                0, 0, 10, 0, 0));

        field.setTextSize(android.util.TypedValue.COMPLEX_UNIT_DIP, 16);
        field.setPadding(0, dp(5), 0, dp(8));
        field.setBackground(Theme.createEditTextDrawable(context, Theme.getColor(Theme.key_dialogInputField, resources),
                Theme.getColor(Theme.key_dialogInputFieldActivated, resources)));
        ThemeBind.textColor(field, Theme.key_dialogTextBlack, resources);
        ThemeBind.cursorColor(field, Theme.key_dialogTextBlack, resources);
        ThemeBind.linkTextColor(field, Theme.key_dialogTextLink, resources);
        field.setText(initial);
        fields.addView(field, LayoutHelper.createLinear(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT));
        if (help != 0) {
            TextView helpView = new TextView(context);
            helpView.setText(text(help));
            helpView.setTextSize(android.util.TypedValue.COMPLEX_UNIT_DIP, 13);
            ThemeBind.textColor(helpView, Theme.key_dialogTextGray, resources);
            fields.addView(helpView, LayoutHelper.createLinear(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT,
                    0, 0, 4, 0, 0));
        }
    }

    private boolean requireText(EditTextBoldCursor field) {
        if (TextUtils.getTrimmedLength(field.getText()) != 0) {
            return true;
        }
        field.setError(text(R.string.WgQuickReplyRequired));
        field.requestFocus();
        AndroidUtilities.showKeyboard(field);
        return false;
    }

    private void confirmDelete(Reply reply) {
        final Context context = getParentActivity();
        if (context == null || !canEdit()) {
            return;
        }
        AlertDialog dialog = new AlertDialog.Builder(context, getResourceProvider())
                .setMessage(String.format(text(R.string.WgQuickReplyDeleteConfirm), reply.name))
                .setNegativeButton(LocaleController.getString(R.string.Cancel), null)
                .setPositiveButton(LocaleController.getString(R.string.Delete), (d, which) -> {
                    if (canEdit()) {
                        final int operation = beginWrite();
                        QuickReplyStore.delete(currentAccount, owner, reply.id,
                                result -> finishListWrite(operation, result));
                    }
                }).create();
        if (showDialog(dialog) != null) {
            dialog.makeRed(AlertDialog.BUTTON_POSITIVE);
        }
    }

    private void showUpdateError(WriteResult result) {
        if (getContext() != null) {
            BulletinFactory.of(this).createErrorBulletin(updateErrorText(result)).show();
        }
    }

    private String updateErrorText(WriteResult result) {
        return text(switch (result) {
            case READ_ONLY -> R.string.WgQuickReplyReadOnly;
            case CAPACITY_LIMIT -> R.string.WgQuickReplyCapacityLimit;
            case STORAGE_ERROR -> R.string.WgQuickReplyStorageError;
            default -> R.string.WgQuickReplyChangeError;
        });
    }

    private String text(int resource) {
        return WegramUi.text(getContext(), resource);
    }

    private static final class ReplyCell extends LinearLayout {
        private final TextView name;
        private final TextView command;
        private final ImageView handle;
        private final Theme.ResourcesProvider theme;
        private long boundReplyId;
        private boolean divider;

        ReplyCell(Context context, Theme.ResourcesProvider theme) {
            super(context);
            this.theme = theme;
            setLayoutParams(new RecyclerView.LayoutParams(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT));
            setOrientation(HORIZONTAL);
            setGravity(Gravity.CENTER_VERTICAL);
            setPaddingRelative(dp(21), dp(6), dp(8), dp(6));
            setMinimumHeight(dp(60));
            setWillNotDraw(false);

            LinearLayout labels = new LinearLayout(context);
            labels.setOrientation(VERTICAL);
            addView(labels, new LayoutParams(0, LayoutHelper.WRAP_CONTENT, 1));

            name = new TextView(context);
            name.setTextSize(android.util.TypedValue.COMPLEX_UNIT_DIP, 16);
            name.setMaxLines(1);
            name.setEllipsize(TextUtils.TruncateAt.END);
            ThemeBind.textColor(name, Theme.key_windowBackgroundWhiteBlackText, theme);
            labels.addView(name, new LayoutParams(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT));

            command = new TextView(context);
            command.setTextSize(android.util.TypedValue.COMPLEX_UNIT_DIP, 13);
            command.setMaxLines(1);
            command.setEllipsize(TextUtils.TruncateAt.END);
            ThemeBind.textColor(command, Theme.key_windowBackgroundWhiteGrayText2, theme);
            labels.addView(command, new LayoutParams(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT));

            handle = new ImageView(context);
            handle.setImageResource(R.drawable.list_reorder);
            handle.setScaleType(ImageView.ScaleType.CENTER);
            ThemeBind.colorFilter(handle, Theme.key_stickers_menu, theme, PorterDuff.Mode.MULTIPLY);
            addView(handle, new LayoutParams(dp(48), dp(42)));
        }

        private void bind(UItem item, boolean divider) {
            boundReplyId = (Long) item.object;
            setLayoutDirection(LocaleController.isRTL ? LAYOUT_DIRECTION_RTL : LAYOUT_DIRECTION_LTR);
            name.setText(item.text);
            command.setText(item.subtext);
            handle.setVisibility(item.checked ? VISIBLE : GONE);
            this.divider = divider;
            invalidate();
        }

        @Override
        protected void onDraw(Canvas canvas) {
            super.onDraw(canvas);
            if (divider) {
                boolean rtl = getLayoutDirection() == LAYOUT_DIRECTION_RTL;
                canvas.drawLine(rtl ? 0 : dp(21), getHeight() - 1,
                        getWidth() - (rtl ? dp(21) : 0), getHeight() - 1,
                        Theme.getThemePaint(Theme.key_paint_divider, theme));
            }
        }

        @Override
        public void onInitializeAccessibilityNodeInfo(AccessibilityNodeInfo info) {
            super.onInitializeAccessibilityNodeInfo(info);
            info.setText(TextUtils.concat(name.getText(), ", ", command.getText()));
        }

        private static final class Factory extends UItem.UItemFactory<ReplyCell> {
            static {
                setup(new Factory());
            }

            @SuppressLint("ClickableViewAccessibility")
            @Override
            public ReplyCell createView(Context context, RecyclerListView listView, int account, int classGuid,
                                        Theme.ResourcesProvider theme) {
                ReplyCell cell = new ReplyCell(context, theme);
                if (listView instanceof UniversalRecyclerView) {
                    UniversalRecyclerView recycler = (UniversalRecyclerView) listView;
                    cell.handle.setOnTouchListener((view, event) -> {
                        if (event.getActionMasked() != MotionEvent.ACTION_DOWN || !recycler.isReorderAllowed()
                                || recycler.itemTouchHelper == null) {
                            return false;
                        }
                        RecyclerView.ViewHolder holder = recycler.findContainingViewHolder(cell);
                        if (holder == null) {
                            return false;
                        }
                        recycler.itemTouchHelper.startDrag(holder);
                        return true;
                    });
                }
                return cell;
            }

            @Override
            public void bindView(View view, UItem item, boolean divider, UniversalAdapter adapter,
                                 UniversalRecyclerView listView) {
                ((ReplyCell) view).bind(item, divider);
            }

            @Override
            public boolean equals(UItem oldItem, UItem newItem) {
                return oldItem.object.equals(newItem.object);
            }

            @Override
            public boolean contentsEquals(UItem oldItem, UItem newItem) {
                return TextUtils.equals(oldItem.text, newItem.text)
                        && TextUtils.equals(oldItem.subtext, newItem.subtext) && oldItem.checked == newItem.checked;
            }

            private static UItem of(Reply reply, boolean movable) {
                UItem item = UItem.ofFactory(Factory.class);
                item.object = reply.id;
                item.text = reply.name;
                item.subtext = "//" + reply.command;
                return item.setChecked(movable);
            }
        }
    }
}
