package org.telegram.ui;

import android.content.Context;
import android.text.InputFilter;
import android.text.InputType;
import android.text.TextUtils;
import android.view.Gravity;
import android.view.View;
import android.widget.FrameLayout;
import android.widget.TextView;

import androidx.annotation.StringRes;

import org.telegram.messenger.AndroidUtilities;
import org.telegram.messenger.R;
import org.telegram.messenger.UserConfig;
import org.telegram.messenger.Utilities;
import org.telegram.messenger.WegramKeywordInput;
import org.telegram.messenger.WegramNewsFollowing;
import org.telegram.ui.ActionBar.AlertDialog;
import org.telegram.ui.ActionBar.Theme;
import org.telegram.ui.ActionBar.ThemeBind;
import org.telegram.ui.Components.BulletinFactory;
import org.telegram.ui.Components.EditTextBoldCursor;
import org.telegram.ui.Components.LayoutHelper;
import org.telegram.ui.Components.RecyclerListView;
import org.telegram.ui.Components.UItem;
import org.telegram.ui.Components.UniversalAdapter;
import org.telegram.ui.Components.UniversalFragment;
import org.telegram.utils.localization.WegramStrings;

import java.util.ArrayList;
import java.util.List;

import static org.telegram.messenger.LocaleController.getString;

final class WegramKeywordSettingsActivity extends UniversalFragment {
    private static final int ADD = 1;
    private static final int EDIT = 2;
    private static final int CLEAR = 3;
    private static final int RETRY = 4;
    private static final int FOLLOWING_ALERTS = 5;

    record State(List<String> words, long revision) {
        State {
            words = List.copyOf(words);
        }
    }

    enum SaveStatus { SAVED, FAILED, UNKNOWN, INVALID_REGEX, INVALID_LITERAL, LIMIT, TOO_LONG, STALE }

    record SaveResult(SaveStatus status, State state, int invalidEntry) {
        SaveResult(SaveStatus status, State state) {
            this(status, state, 0);
        }
    }

    interface Backend {
        // Both callbacks run on the UI thread.
        void load(int account, long owner, long session, Utilities.Callback<State> completion);
        void save(int account, long owner, long session, State expected, List<String> words,
                  Utilities.Callback<SaveResult> completion);
    }

    private final int title;
    private final boolean regex;
    private final int maxWords;
    private final int maxInputLength;
    private final Backend backend;
    private final boolean following;
    private long owner;
    private long session;
    private State state;
    private boolean loading;
    private boolean loadFailed;
    private boolean saving;
    private boolean savingAlerts;
    private EditorDraft failedDraft;
    private SaveNotice pendingNotice;

    private record EditorDraft(int operation, String input) {}
    private record SaveNotice(boolean success, String text) {}

    WegramKeywordSettingsActivity(int account, @StringRes int title, boolean regex, int maxWords,
                                  int maxWordLength, Backend backend) {
        this(account, title, regex, maxWords, maxWordLength, backend, false);
    }

    private WegramKeywordSettingsActivity(int account, @StringRes int title, boolean regex, int maxWords,
                                         int maxWordLength, Backend backend, boolean following) {
        setCurrentAccount(account);
        this.title = title;
        this.regex = regex;
        this.maxWords = maxWords;
        maxInputLength = WegramKeywordInput.maxInputLength(maxWords, maxWordLength);
        this.backend = backend;
        this.following = following;
    }

    static WegramKeywordSettingsActivity forNewsFollowing(int account) {
        return new WegramKeywordSettingsActivity(account, R.string.WgNewsFollowingTitle, false,
                WegramNewsFollowing.MAX_WORDS, WegramNewsFollowing.MAX_WORD_LENGTH, new FollowingKeywordBackend(), true);
    }

    @Override
    public boolean onFragmentCreate() {
        UserConfig config = getUserConfig();
        owner = config.getClientUserId();
        session = config.getLocalDataSession(owner);
        return isCurrentSession() && super.onFragmentCreate();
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
        return view;
    }

    @Override
    public void onResume() {
        super.onResume();
        showPendingNotice();
        load();
    }

    @Override
    public void onFragmentDestroy() {
        failedDraft = null;
        pendingNotice = null;
        super.onFragmentDestroy();
    }

    @Override
    protected CharSequence getTitle() {
        return text(title);
    }

    @Override
    protected void fillItems(ArrayList<UItem> items, UniversalAdapter adapter) {
        if (following) {
            items.add(UItem.asCheck(FOLLOWING_ALERTS, text(R.string.WgNewsFollowingAlerts))
                    .setChecked(WegramNewsFollowing.areAlertsEnabled(currentAccount)).setEnabled(canSave()));
            items.add(UItem.asShadow(null));
        }
        if (state == null) {
            items.add(UItem.asShadow(loadFailed ? text(R.string.WgKeywordLoadFailed) : getString(R.string.Loading)));
            if (loadFailed) {
                items.add(UItem.asButton(RETRY, getString(R.string.Retry)).accent().setEnabled(!loading));
                items.add(UItem.asShadow(null));
            }
            return;
        }

        Context localized = WegramStrings.contextForLanguage(getContext());
        List<String> words = state.words();
        boolean editable = canEdit();
        if (following) {
            items.add(WegramSettingsRows.header(text(R.string.WgNewsFollowingWords)));
        }
        items.add(UItem.asButton(ADD, localized.getString(R.string.WgKeywordAdd)).accent().setEnabled(editable));
        items.add(UItem.asButton(EDIT, localized.getString(R.string.WgKeywordEdit)).accent().setEnabled(editable));
        items.add(UItem.asShadow(null));
        items.add(WegramSettingsRows.header(localized.getString(R.string.WgKeywordCurrent, words.size(), maxWords)));
        items.add(WegramSettingsRows.hint(words.isEmpty()
                ? localized.getString(R.string.WgKeywordEmpty)
                : TextUtils.join(localized.getString(R.string.WgKeywordSeparator), words)));
        items.add(UItem.asButton(CLEAR, localized.getString(R.string.WgKeywordClear)).red().setEnabled(editable && !words.isEmpty()));
        String instructions = localized.getString(R.string.WgKeywordInstructions);
        if (regex) {
            instructions += "\n" + localized.getString(R.string.WgKeywordRegexInstructions);
        }
        items.add(UItem.asShadow(instructions));
    }

    @Override
    protected void onClick(UItem item, View view, int position, float x, float y) {
        if (item.id == FOLLOWING_ALERTS && following) {
            toggleFollowingAlerts();
        } else if (item.id == RETRY) {
            load();
        } else if (canEdit() && getVisibleDialog() == null
                && (item.id == ADD || item.id == EDIT || item.id == CLEAR && !state.words().isEmpty())) {
            showEditor(item.id);
        }
    }

    @Override
    protected boolean onLongClick(UItem item, View view, int position, float x, float y) {
        return false;
    }

    private void load() {
        if (!isCurrentSession() || loading || saving) return;
        loading = true;
        loadFailed = false;
        updateRows();
        backend.load(currentAccount, owner, session, loaded -> {
            loading = false;
            if (!isCurrentSession()) return;
            loadFailed = loaded == null;
            if (!loadFailed) {
                state = loaded;
            }
            updateRows();
        });
    }

    private void showEditor(int operation) {
        Context context = getContext();
        if (context == null) return;
        int heading = operation == ADD ? R.string.WgKeywordAdd : operation == EDIT ? R.string.WgKeywordEdit : R.string.WgKeywordClear;
        AlertDialog.Builder builder = new AlertDialog.Builder(context, getResourceProvider())
                .setTitle(text(heading))
                .setNegativeButton(getString(R.string.Cancel), null)
                .setPositiveButton(getString(operation == CLEAR ? R.string.Clear : R.string.Save), null);
        EditTextBoldCursor field;
        if (operation == CLEAR) {
            field = null;
            builder.setMessage(text(R.string.WgKeywordClearConfirm));
        } else {
            field = new EditTextBoldCursor(context);
            field.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_FLAG_NO_SUGGESTIONS
                    | InputType.TYPE_TEXT_FLAG_MULTI_LINE);
            field.setSingleLine(false);
            field.setTextSize(android.util.TypedValue.COMPLEX_UNIT_DIP, 16);
            field.setMinLines(4);
            field.setMaxLines(8);
            field.setGravity(Gravity.START | Gravity.TOP);
            field.setFilters(new InputFilter[]{(source, start, end, dest, dstart, dend) -> {
                if ((long) dest.length() + (end - start) - (dend - dstart) <= maxInputLength) return null;
                field.setError(text(R.string.WgKeywordTooLong));
                return dest.subSequence(dstart, dend);
            }});
            EditorDraft previous = failedDraft;
            if (previous != null && previous.operation() == operation) {
                field.setText(previous.input());
                field.setSelection(field.length());
            } else if (operation == EDIT) {
                field.setText(WegramKeywordInput.formatForEditing(state.words(), regex));
                field.setSelection(field.length());
            }
            Theme.ResourcesProvider resources = getResourceProvider();
            field.setBackground(Theme.createEditTextDrawable(context,
                    Theme.getColor(Theme.key_dialogInputField, resources),
                    Theme.getColor(Theme.key_dialogInputFieldActivated, resources)));
            ThemeBind.textColor(field, Theme.key_dialogTextBlack, resources);
            ThemeBind.hintTextColor(field, Theme.key_dialogTextHint, resources);
            ThemeBind.cursorColor(field, Theme.key_dialogTextBlack, resources);
            FrameLayout box = new FrameLayout(context);
            box.addView(field, LayoutHelper.createFrame(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT,
                    Gravity.TOP | Gravity.LEFT, 24, 0, 24, 0));
            builder.setView(box);
        }

        AlertDialog dialog = builder.create();
        if (showDialog(dialog, dismissed -> {
            if (!isPaused() && !saving && failedDraft != null && failedDraft.operation() == operation) {
                failedDraft = null;
            }
        }) == null) return;
        View confirm = dialog.getButton(AlertDialog.BUTTON_POSITIVE);
        confirm.setOnClickListener(view -> submit(operation, dialog, field));
        if (operation == CLEAR) {
            dialog.makeRed(AlertDialog.BUTTON_POSITIVE);
        }
        if (field != null) {
            field.requestFocus();
            AndroidUtilities.runOnUIThread(() -> {
                if (isCurrentSession() && !isPaused() && isEditorVisible(dialog)) {
                    AndroidUtilities.showKeyboard(field);
                }
            }, 100);
        }
    }

    private void submit(int operation, AlertDialog dialog, EditTextBoldCursor field) {
        if (!canEdit() || !isEditorVisible(dialog)) return;
        State expected = state;
        List<String> next;
        if (operation == CLEAR) {
            next = List.of();
        } else {
            next = WegramKeywordInput.parse(field.getText(), regex, expected.words(), operation == ADD,
                    maxWords, maxInputLength);
            if (next == null) {
                showFeedback(dialog, operation, text(R.string.WgKeywordTooLong));
                return;
            }
        }

        if (next.size() > maxWords) {
            showFeedback(dialog, operation, text(R.string.WgKeywordLimit, maxWords));
        } else if (next.equals(expected.words())) {
            showFeedback(dialog, operation, text(operation == ADD ? R.string.WgKeywordNoNew : R.string.WgKeywordUnchanged));
        } else {
            showFeedback(dialog, operation, null);
            saving = true;
            EditorDraft submitted = field == null ? null : new EditorDraft(operation, field.getText().toString());
            setEditorBusy(dialog, field, true);
            updateRows();
            backend.save(currentAccount, owner, session, expected, next,
                    result -> finishSave(operation, dialog, field, expected, submitted, result));
        }
    }

    private void finishSave(int operation, AlertDialog dialog, EditTextBoldCursor field, State expected,
                            EditorDraft submitted, SaveResult result) {
        saving = false;
        if (!isCurrentSession()) {
            failedDraft = null;
            pendingNotice = null;
            return;
        }
        if (result.state() != null && (result.status() == SaveStatus.SAVED || result.status() == SaveStatus.STALE)) {
            state = result.state();
        }
        updateRows();

        boolean visible = isEditorVisible(dialog);
        if (result.status() == SaveStatus.SAVED) {
            if (submitted != null) failedDraft = null;
            if (visible) dialog.dismiss();
            int total = state.words().size();
            String feedback = switch (operation) {
                case ADD -> text(R.string.WgKeywordAdded, total - expected.words().size(), total);
                case EDIT -> text(R.string.WgKeywordUpdated, total);
                default -> text(R.string.WgKeywordCleared);
            };
            pendingNotice = new SaveNotice(true, feedback);
            showPendingNotice();
            return;
        }

        if (submitted != null) failedDraft = submitted;
        String feedback = switch (result.status()) {
            case INVALID_REGEX -> text(R.string.WgKeywordInvalidRegex);
            case INVALID_LITERAL -> text(R.string.WgKeywordInvalidLiteral);
            case LIMIT -> text(R.string.WgKeywordLimit, maxWords);
            case TOO_LONG -> text(R.string.WgKeywordTooLong);
            case UNKNOWN -> text(R.string.WgKeywordResultUnknown);
            case STALE -> text(R.string.WgKeywordStale);
            default -> text(R.string.WgKeywordSaveFailed);
        };
        int entry = result.invalidEntry() - (operation == ADD ? expected.words().size() : 0);
        if (entry > 0 && (result.status() == SaveStatus.INVALID_REGEX || result.status() == SaveStatus.INVALID_LITERAL)) {
            feedback += "\n" + text(R.string.WgKeywordCheckEntry, entry);
        }
        if (visible && !isPaused()) {
            setEditorBusy(dialog, field, false);
            showFeedback(dialog, operation, feedback);
            if (result.status() == SaveStatus.STALE && result.state() == null) {
                load();
            }
        } else {
            pendingNotice = new SaveNotice(false, feedback);
            showPendingNotice();
        }
        if (!visible && !isPaused()) {
            load();
        }
    }

    private void showPendingNotice() {
        if (pendingNotice == null || isPaused()) return;
        SaveNotice notice = pendingNotice;
        pendingNotice = null;
        if (!isCurrentSession()) return;
        BulletinFactory factory = BulletinFactory.of(this);
        if (notice.success()) {
            factory.createSimpleBulletin(R.raw.done, notice.text(), 2).show();
        } else {
            factory.createErrorBulletin(notice.text()).show();
        }
    }

    private void showFeedback(AlertDialog dialog, int operation, String feedback) {
        if (operation == CLEAR) {
            String confirm = text(R.string.WgKeywordClearConfirm);
            dialog.setMessage(feedback == null ? confirm : confirm + "\n\n" + feedback);
        } else {
            dialog.setMessage(feedback);
        }
    }

    private static void setEditorBusy(AlertDialog dialog, EditTextBoldCursor field, boolean busy) {
        dialog.getButton(AlertDialog.BUTTON_POSITIVE).setEnabled(!busy);
        dialog.getButton(AlertDialog.BUTTON_NEGATIVE).setEnabled(!busy);
        if (field != null) {
            field.setEnabled(!busy);
        }
        dialog.setCancelable(!busy);
        dialog.setCanceledOnTouchOutside(!busy);
    }

    private boolean isEditorVisible(AlertDialog dialog) {
        return getVisibleDialog() == dialog && dialog.isShowing();
    }

    private boolean isCurrentSession() {
        return !isFinished && currentAccount == UserConfig.selectedAccount && owner != 0 && session != 0
                && getUserConfig().getLocalDataSession(owner) == session;
    }

    private boolean canEdit() {
        return canSave() && state != null && !loading;
    }

    private boolean canSave() {
        return isCurrentSession() && !isPaused() && !saving && !savingAlerts;
    }

    private void toggleFollowingAlerts() {
        if (!canSave() || getVisibleDialog() != null) {
            return;
        }
        boolean enabled = !WegramNewsFollowing.areAlertsEnabled(currentAccount);
        savingAlerts = true;
        updateRows();
        WegramNewsFollowing.setAlertsEnabled(currentAccount, owner, session, enabled, persisted -> {
            savingAlerts = false;
            if (!isCurrentSession()) {
                return;
            }
            updateRows();
            if (!persisted && !isPaused()) {
                BulletinFactory.of(this).createErrorBulletin(getString(R.string.ErrorOccurred)).show();
            }
        });
    }

    private void updateRows() {
        if (listView != null && !isPaused()) listView.adapter.update(false);
    }

    private String text(@StringRes int id, Object... args) {
        return WegramStrings.contextForLanguage(getContext()).getString(id, args);
    }

    private static final class FollowingKeywordBackend implements Backend {
        @Override
        public void load(int account, long owner, long session, Utilities.Callback<State> completion) {
            WegramNewsFollowing.readWords(account, owner, session, words ->
                    completion.run(words == null ? null : new State(words, 0)));
        }

        @Override
        public void save(int account, long owner, long session, State expected, List<String> words,
                         Utilities.Callback<SaveResult> completion) {
            for (String word : words) {
                if (word.length() > WegramNewsFollowing.MAX_WORD_LENGTH) {
                    completion.run(new SaveResult(SaveStatus.TOO_LONG, null));
                    return;
                }
            }
            WegramNewsFollowing.setWords(account, owner, session, expected.words(), words, result -> {
                SaveStatus status = switch (result) {
                    case SAVED -> SaveStatus.SAVED;
                    case FAILED -> SaveStatus.FAILED;
                    case UNKNOWN -> SaveStatus.UNKNOWN;
                    case STALE -> SaveStatus.STALE;
                };
                completion.run(new SaveResult(status, status == SaveStatus.SAVED ? new State(words, 0) : null));
            });
        }
    }
}
