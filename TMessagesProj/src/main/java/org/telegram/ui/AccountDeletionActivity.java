package org.telegram.ui;

import static org.telegram.messenger.AndroidUtilities.dp;
import static org.telegram.messenger.LocaleController.getString;
import static org.telegram.ui.WegramUi.text;

import android.content.Context;
import android.os.Build;
import android.text.Editable;
import android.text.InputType;
import android.text.TextUtils;
import android.text.TextWatcher;
import android.util.SparseArray;
import android.view.Gravity;
import android.view.View;
import android.widget.EditText;
import android.widget.FrameLayout;
import android.widget.LinearLayout;
import android.widget.TextView;
import android.widget.Toast;

import org.telegram.PhoneFormat.PhoneFormat;
import org.telegram.messenger.AndroidUtilities;
import org.telegram.messenger.ApplicationLoader;
import org.telegram.messenger.FileLog;
import org.telegram.messenger.LocaleController;
import org.telegram.messenger.R;
import org.telegram.messenger.SRPHelper;
import org.telegram.messenger.UserConfig;
import org.telegram.messenger.UserObject;
import org.telegram.messenger.Utilities;
import org.telegram.messenger.WegramLinks;
import org.telegram.messenger.browser.Browser;
import org.telegram.tgnet.ConnectionsManager;
import org.telegram.tgnet.TLRPC;
import org.telegram.tgnet.tl.TL_account;
import org.telegram.ui.ActionBar.ActionBar;
import org.telegram.ui.ActionBar.AlertDialog;
import org.telegram.ui.ActionBar.BaseFragment;
import org.telegram.ui.ActionBar.Theme;
import org.telegram.ui.ActionBar.ThemeBind;
import org.telegram.ui.Cells.ShadowSectionCell;
import org.telegram.ui.Components.AvatarDrawable;
import org.telegram.ui.Components.BackupImageView;
import org.telegram.ui.Components.EditTextBoldCursor;
import org.telegram.ui.Components.LayoutHelper;
import org.telegram.ui.Components.RecyclerListView;
import org.telegram.ui.Components.SectionsScrollView;

import java.nio.ByteBuffer;
import java.nio.CharBuffer;
import java.nio.charset.StandardCharsets;
import java.util.Arrays;

final class AccountDeletionActivity extends BaseFragment {

    private static final int REQUEST_FLAGS = ConnectionsManager.RequestFlagFailOnServerErrors
            | ConnectionsManager.RequestFlagDoNotWaitFloodWait;
    // Main thread only. A submitted request remains tied to its original owner even if its UI is closed.
    private static final SparseArray<AccountDeletionActivity> submittedDeletions = new SparseArray<>();
    private final long userId;
    private final String sessionId;
    private SectionsScrollView scrollView;
    private TextView continueButton;
    private AlertDialog progressDialog;
    private boolean working;

    AccountDeletionActivity(int account) {
        setCurrentAccount(account);
        UserConfig config = UserConfig.getInstance(account);
        userId = config.getClientUserId();
        sessionId = config.getNotificationSessionId();
    }

    @Override
    public boolean onFragmentCreate() {
        return isTargetActive() && getUserConfig().getCurrentUser() != null && super.onFragmentCreate();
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
    protected SectionsScrollView getScrollViewForSimpleGlass() {
        return scrollView;
    }

    @Override
    public View createView(Context context) {
        setHasOwnBackground(true);
        simpleActionBar.setTitle(text(context, R.string.WgDeleteAccount));
        simpleActionBar.setBackButtonImage(R.drawable.ic_ab_back);
        simpleActionBar.setActionBarMenuOnItemClick(new ActionBar.ActionBarMenuOnItemClick() {
            @Override
            public void onItemClick(int id) {
                if (id == -1) finishFragment();
            }
        });

        Theme.ResourcesProvider resources = getResourceProvider();
        FrameLayout frameLayout = new FrameLayout(context);
        ThemeBind.backgroundColor(frameLayout, Theme.key_windowBackgroundGray, resources);
        fragmentView = frameLayout;

        LinearLayout mainContainer = new SectionsScrollView.SectionsLinearLayout(context);
        mainContainer.setOrientation(LinearLayout.VERTICAL);
        scrollView = new SectionsScrollView(context, mainContainer, resources);
        scrollView.setDrawBackground(true);
        scrollView.setFillViewport(true);
        scrollView.setOverScrollMode(View.OVER_SCROLL_ALWAYS);
        scrollView.addView(mainContainer, LayoutHelper.createFrame(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT));
        frameLayout.addView(scrollView, LayoutHelper.createFrame(LayoutHelper.MATCH_PARENT, LayoutHelper.MATCH_PARENT));

        TLRPC.User user = getUserConfig().getCurrentUser();
        if (isSameSession() && user != null && user.id == userId) {
            LinearLayout header = new LinearLayout(context);
            header.setOrientation(LinearLayout.VERTICAL);
            header.setGravity(Gravity.CENTER_HORIZONTAL);
            header.setPadding(dp(24), dp(16), dp(24), dp(20));
            header.setTag(RecyclerListView.TAG_NOT_SECTION);
            AvatarDrawable avatarDrawable = new AvatarDrawable();
            avatarDrawable.setInfo(user);
            BackupImageView avatar = new BackupImageView(context);
            avatar.setRoundRadius(dp(36));
            avatar.setForUserOrChat(user, avatarDrawable);
            header.addView(avatar, LayoutHelper.createLinear(72, 72, Gravity.CENTER_HORIZONTAL, 0, 0, 0, 14));
            addText(header, UserObject.getUserName(user), 20, Theme.key_windowBackgroundWhiteBlackText, 6);
            String username = UserObject.getPublicUsername(user);
            addText(header, TextUtils.isEmpty(username) ? text(context, R.string.WgDeleteUsernameUnavailable)
                    : "@" + username, 15, Theme.key_windowBackgroundWhiteGrayText, 4);
            String phone = TextUtils.isEmpty(user.phone) ? text(context, R.string.WgDeletePhoneUnavailable)
                    : PhoneFormat.getInstance().format("+" + user.phone);
            addText(header, phone, 15, Theme.key_windowBackgroundWhiteGrayText, 0);
            mainContainer.addView(header, LayoutHelper.createLinear(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT));
        }

        FrameLayout warningCard = new FrameLayout(context);
        warningCard.setPadding(dp(20), dp(16), dp(20), dp(16));
        TextView warningView = new TextView(context);
        warningView.setText(text(context, R.string.WgDeleteWarning));
        warningView.setTextSize(15);
        ThemeBind.textColor(warningView, Theme.key_windowBackgroundWhiteBlackText, resources);
        warningView.setGravity(Gravity.CENTER_HORIZONTAL);
        warningCard.addView(warningView, LayoutHelper.createFrame(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT));
        mainContainer.addView(warningCard, LayoutHelper.createLinear(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT));

        ShadowSectionCell divider = new ShadowSectionCell(context, 12);
        mainContainer.addView(divider, LayoutHelper.createLinear(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT));

        continueButton = new TextView(context);
        continueButton.setText(text(context, R.string.WgDeleteContinue));
        continueButton.setTextSize(16);
        ThemeBind.textColor(continueButton, Theme.key_text_RedRegular, resources);
        continueButton.setMinHeight(dp(50));
        continueButton.setGravity(Gravity.CENTER);
        continueButton.setTypeface(AndroidUtilities.bold());
        ThemeBind.selectorBackground(continueButton,
                Theme.createSelectorDrawable(Theme.getColor(Theme.key_listSelector, resources), 2),
                null, ThemeBind.of(Theme.key_listSelector), resources);
        continueButton.setOnClickListener(v -> showFinalConfirmation());
        continueButton.setEnabled(isTargetActive());
        mainContainer.addView(continueButton, LayoutHelper.createLinear(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT));
        return fragmentView;
    }

    private TextView addText(LinearLayout container, CharSequence content, int size, int themeKey, int bottomMargin) {
        TextView view = new TextView(container.getContext());
        view.setText(content);
        view.setTextSize(size);
        ThemeBind.textColor(view, themeKey, getResourceProvider());
        view.setGravity(Gravity.CENTER_HORIZONTAL);
        container.addView(view, LayoutHelper.createLinear(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT,
                Gravity.CENTER_HORIZONTAL, 0, 0, 0, bottomMargin));
        return view;
    }

    private void showFinalConfirmation() {
        if (working) return;
        if (!isTargetActive()) {
            showProblem(R.string.WgDeleteAccountChanged);
            return;
        }
        Context context = getParentActivity();
        if (context == null) return;
        String keyword = text(context, R.string.WgDeleteKeyword);
        EditText input = newInput(context, keyword, false);
        AlertDialog dialog = new AlertDialog.Builder(context, getResourceProvider())
                .setTitle(text(context, R.string.WgDeleteConfirmTitle))
                .setMessage(String.format(text(context, R.string.WgDeleteConfirmMessage), keyword))
                .setView(inputContainer(input))
                .setPositiveButton(text(context, R.string.WgDeleteMyAccount), null)
                .setNegativeButton(getString(R.string.Cancel), null)
                .create();
        if (showDialog(dialog) == null) return;
        dialog.makeRed(AlertDialog.BUTTON_POSITIVE);
        TextView positive = (TextView) dialog.getButton(AlertDialog.BUTTON_POSITIVE);
        watchInput(input, positive, keyword);
        positive.setOnClickListener(v -> {
            if (!TextUtils.equals(input.getText(), keyword)) return;
            AndroidUtilities.hideKeyboard(input);
            dialog.dismiss();
            checkPasswordState();
        });
    }

    private void checkPasswordState() {
        if (!canStart()) return;
        setWorking(true);
        int token = getConnectionsManager().sendRequest(new TL_account.getPassword(),
                (response, error) -> AndroidUtilities.runOnUIThread(() -> {
                    setWorking(false);
                    if (!isUiActive()) return;
                    if (!isTargetActive()) {
                        showProblem(R.string.WgDeleteAccountChanged);
                    } else if (error != null || !(response instanceof TL_account.Password)) {
                        showRequestProblem(error);
                    } else {
                        TL_account.Password password = (TL_account.Password) response;
                        if (password.has_password) {
                            showPasswordConfirmation(password);
                        } else {
                            submitDeletion(null);
                        }
                    }
                }), REQUEST_FLAGS);
        getConnectionsManager().bindRequestToGuid(token, classGuid);
    }

    private void showPasswordConfirmation(TL_account.Password password) {
        if (!(password.current_algo instanceof TLRPC.TL_passwordKdfAlgoSHA256SHA256PBKDF2HMACSHA512iter100000SHA256ModPow)) {
            showProblem(R.string.WgDeleteUnsupportedPassword);
            return;
        }
        Context context = getParentActivity();
        if (context == null) return;
        EditText input = newInput(context, text(context, R.string.WgDeletePassword), true);
        AlertDialog dialog = new AlertDialog.Builder(context, getResourceProvider())
                .setTitle(text(context, R.string.WgDeletePassword))
                .setMessage(text(context, R.string.WgDeletePasswordRequired))
                .setView(inputContainer(input))
                .setPositiveButton(text(context, R.string.WgDeleteMyAccount), null)
                .setNegativeButton(getString(R.string.Cancel), null)
                .create();
        if (showDialog(dialog, d -> input.setText("")) == null) return;
        dialog.makeRed(AlertDialog.BUTTON_POSITIVE);
        TextView positive = (TextView) dialog.getButton(AlertDialog.BUTTON_POSITIVE);
        watchInput(input, positive, null);
        positive.setOnClickListener(v -> {
            if (input.length() == 0 || !canStart()) return;
            ByteBuffer utf8 = StandardCharsets.UTF_8.encode(CharBuffer.wrap(input.getText()));
            byte[] bytes = new byte[utf8.remaining()];
            utf8.get(bytes);
            if (utf8.hasArray()) Arrays.fill(utf8.array(), (byte) 0);
            input.setText("");
            AndroidUtilities.hideKeyboard(input);
            dialog.dismiss();
            derivePasswordProof(password, bytes);
        });
    }

    private void derivePasswordProof(TL_account.Password password, byte[] bytes) {
        setWorking(true);
        Utilities.globalQueue.postRunnable(() -> {
            TLRPC.TL_inputCheckPasswordSRP proof = null;
            byte[] hash = null;
            try {
                TLRPC.TL_passwordKdfAlgoSHA256SHA256PBKDF2HMACSHA512iter100000SHA256ModPow algo =
                        (TLRPC.TL_passwordKdfAlgoSHA256SHA256PBKDF2HMACSHA512iter100000SHA256ModPow) password.current_algo;
                hash = SRPHelper.getX(bytes, algo);
                if (hash != null) proof = SRPHelper.startCheck(hash, password.srp_id, password.srp_B, algo);
            } catch (RuntimeException error) {
                FileLog.e(error);
            } finally {
                Arrays.fill(bytes, (byte) 0);
                if (hash != null) Arrays.fill(hash, (byte) 0);
            }
            TLRPC.TL_inputCheckPasswordSRP result = proof;
            AndroidUtilities.runOnUIThread(() -> {
                setWorking(false);
                if (!isUiActive()) return;
                if (result == null) {
                    showProblem(R.string.WgDeleteUnsupportedPassword);
                } else {
                    submitDeletion(result);
                }
            });
        });
    }

    private void submitDeletion(TLRPC.TL_inputCheckPasswordSRP proof) {
        if (!canStart()) return;
        TL_account.deleteAccountAuthenticated request = new TL_account.deleteAccountAuthenticated();
        request.reason = "";
        request.password = proof;
        submittedDeletions.put(currentAccount, this);
        setWorking(true);
        getConnectionsManager().sendRequest(request, (response, error) -> AndroidUtilities.runOnUIThread(() -> {
            boolean currentRequest = submittedDeletions.get(currentAccount) == this;
            if (currentRequest) {
                submittedDeletions.remove(currentAccount);
                setWorking(false);
            }
            if (error == null && response instanceof TLRPC.TL_boolTrue) {
                getMessagesController().performConfirmedAccountDeletion(userId, sessionId, localCleared -> {
                    Context context = ApplicationLoader.applicationContext;
                    int title = localCleared ? R.string.WgDeleteSucceeded : R.string.WgDeleteCleanupPending;
                    Toast.makeText(context, text(context, title), Toast.LENGTH_LONG).show();
                });
            } else if (currentRequest && isUiActive() && isTargetActive()) {
                showRequestProblem(error);
            }
        }), REQUEST_FLAGS);
    }

    private boolean canStart() {
        if (working || !isUiActive()) return false;
        if (!isTargetActive()) {
            showProblem(R.string.WgDeleteAccountChanged);
            return false;
        }
        AccountDeletionActivity submitted = submittedDeletions.get(currentAccount);
        if (submitted != null && submitted.isSameSession()) {
            showProblem(R.string.WgDeleteInProgress);
            return false;
        }
        if (!ApplicationLoader.isNetworkOnline()) {
            showProblem(R.string.WgDeleteOffline);
            return false;
        }
        return true;
    }

    private boolean isSameSession() {
        UserConfig config = getUserConfig();
        return userId > 0 && config.isClientActivated() && config.getClientUserId() == userId
                && sessionId.equals(config.getNotificationSessionId());
    }

    private boolean isTargetActive() {
        return currentAccount == UserConfig.selectedAccount && isSameSession();
    }

    private boolean isUiActive() {
        return !isFinished && !isPaused() && getParentActivity() != null;
    }

    private void setWorking(boolean busy) {
        working = busy;
        if (continueButton != null) continueButton.setEnabled(!busy);
        if (!busy) {
            if (progressDialog != null) {
                progressDialog.dismiss();
                progressDialog = null;
            }
        } else if (getParentActivity() != null) {
            progressDialog = new AlertDialog(getParentActivity(), AlertDialog.ALERT_TYPE_SPINNER, getResourceProvider());
            progressDialog.setCanCancel(false);
            showDialog(progressDialog);
            progressDialog.setCanceledOnTouchOutside(false);
        }
    }

    private void showRequestProblem(TLRPC.TL_error error) {
        if (!isUiActive()) return;
        int message = messageFor(error);
        final int seconds = waitSeconds(error);
        if (seconds > 0 && (message == R.string.WgDeleteSecurityWait || message == R.string.WgDeleteRateLimited)) {
            Context context = getParentActivity();
            String exact = LocaleController.formatPluralString("Seconds", seconds);
            String duration = seconds < 60 ? exact : String.format(text(context, R.string.WgDeleteWaitDuration),
                    LocaleController.formatTTLString(seconds), exact);
            showProblem(String.format(text(context, message == R.string.WgDeleteSecurityWait
                    ? R.string.WgDeleteSecurityWaitTime : R.string.WgDeleteRateLimitedTime), duration));
        } else {
            showProblem(message);
        }
    }

    private static int waitSeconds(TLRPC.TL_error error) {
        if (error == null || error.text == null) return 0;
        String code = error.text;
        int separator = code.lastIndexOf('_');
        if (separator < 0 || separator == code.length() - 1) return 0;
        try {
            return Integer.parseInt(code.substring(separator + 1));
        } catch (NumberFormatException ignored) {
            return 0;
        }
    }

    private void showProblem(int id) {
        if (isUiActive()) {
            showProblem(text(getParentActivity(), id), id == R.string.WgDeleteUnsupportedPassword);
        }
    }

    private void showProblem(CharSequence message) {
        showProblem(message, false);
    }

    private void showProblem(CharSequence message, boolean offerWebDeletion) {
        if (!isUiActive()) return;
        Context context = getParentActivity();
        AlertDialog.Builder dialog = new AlertDialog.Builder(context, getResourceProvider())
                .setTitle(text(context, R.string.WgDeleteAccount))
                .setMessage(message)
                .setPositiveButton(getString(R.string.OK), null);
        if (offerWebDeletion) {
            dialog.setNegativeButton(text(context, R.string.WgDeleteOpenWebPage),
                    (ignored, which) -> Browser.openInExternalBrowser(context, WegramLinks.ACCOUNT_DELETION_FALLBACK, false));
        }
        showDialog(dialog.create());
    }

    private static int messageFor(TLRPC.TL_error error) {
        String code = error != null && error.text != null ? error.text : "";
        if (code.equals("PASSWORD_HASH_INVALID")) return R.string.WgDeletePasswordInvalid;
        if (code.equals("SRP_ID_INVALID") || code.equals("SRP_PASSWORD_CHANGED") || code.equals("PASSWORD_MISSING")) {
            return R.string.WgDeletePasswordChanged;
        }
        if (code.startsWith("2FA_CONFIRM_WAIT_") || code.equals("2FA_RECENT_CONFIRM")
                || code.startsWith("PASSWORD_TOO_FRESH_") || code.startsWith("SESSION_TOO_FRESH_")
                || code.equals("FRESH_RESET_AUTHORISATION_FORBIDDEN")) {
            return R.string.WgDeleteSecurityWait;
        }
        if (code.startsWith("FLOOD_WAIT_") || code.startsWith("FLOOD_PREMIUM_WAIT_")
                || code.startsWith("FLOOD_TEST_PHONE_WAIT_")) return R.string.WgDeleteRateLimited;
        return R.string.WgDeleteRequestFailed;
    }

    private EditTextBoldCursor newInput(Context context, String hint, boolean secret) {
        Theme.ResourcesProvider resources = getResourceProvider();
        EditTextBoldCursor field = new EditTextBoldCursor(context);
        field.setSingleLine(true);
        field.setTextSize(16);
        field.setInputType(InputType.TYPE_CLASS_TEXT | (secret ? InputType.TYPE_TEXT_VARIATION_PASSWORD : 0));
        field.setSaveEnabled(false);
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            field.setImportantForAutofill(View.IMPORTANT_FOR_AUTOFILL_NO);
        }
        field.setBackground(Theme.createEditTextDrawable(context,
                Theme.getColor(Theme.key_dialogInputField, resources),
                Theme.getColor(Theme.key_dialogInputFieldActivated, resources)));
        ThemeBind.textColor(field, Theme.key_dialogTextBlack, resources);
        ThemeBind.hintTextColor(field, Theme.key_dialogTextHint, resources);
        ThemeBind.cursorColor(field, Theme.key_dialogTextBlack, resources);
        field.setHint(hint);
        return field;
    }

    private LinearLayout inputContainer(EditText input) {
        LinearLayout layout = new LinearLayout(input.getContext());
        layout.setOrientation(LinearLayout.VERTICAL);
        layout.setPadding(dp(22), dp(8), dp(22), dp(4));
        layout.addView(input, LayoutHelper.createLinear(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT));
        return layout;
    }

    private static void watchInput(EditText input, TextView positive, String keyword) {
        positive.setEnabled(false);
        positive.setAlpha(.5f);
        input.addTextChangedListener(new TextWatcher() {
            @Override
            public void beforeTextChanged(CharSequence s, int start, int count, int after) {}

            @Override
            public void onTextChanged(CharSequence s, int start, int before, int count) {
                boolean valid = keyword == null ? s.length() != 0 : TextUtils.equals(s, keyword);
                positive.setEnabled(valid);
                positive.setAlpha(valid ? 1f : .5f);
            }

            @Override
            public void afterTextChanged(Editable s) {}
        });
    }
}
