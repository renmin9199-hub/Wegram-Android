/* SPDX-License-Identifier: GPL-2.0-or-later */
package org.telegram.ui;

import android.content.Context;
import android.view.View;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;
import org.telegram.messenger.AndroidUtilities;
import org.telegram.messenger.LocaleController;
import org.telegram.messenger.R;
import org.telegram.messenger.UserConfig;
import org.telegram.messenger.UserObject;
import org.telegram.messenger.Utilities;
import org.telegram.messenger.WegramSyncRules;
import org.telegram.tgnet.TLRPC;
import org.telegram.tgnet.tl.TL_account;
import org.telegram.ui.ActionBar.AlertDialog;
import org.telegram.ui.Cells.TextCheckCell;
import org.telegram.ui.Components.RecyclerListView;
import org.telegram.ui.Components.UItem;
import org.telegram.ui.Components.UniversalAdapter;
import org.telegram.ui.Components.UniversalFragment;

import java.text.DateFormat;
import java.util.ArrayList;
import java.util.Date;

/** Manual, account-bound snapshots. Never run a transfer or restore from a background event. */
public final class WegramSyncActivity extends UniversalFragment {
    private static final int SAVE = 20, RESTORE = 21;
    private static final int[] TITLES = {R.string.WgSyncContacts, R.string.WgSyncNotes, R.string.WgSyncTargets,
            R.string.WgSyncReplies, R.string.WgSyncProtection, R.string.WgSyncNews};
    private static final int CORE = 15, PROTECTION = 16, NEWS = 32;
    private int selected;
    private int status;
    private long owner, session;
    private WegramSyncData data;
    private WegramSavedSnapshots transfer;
    private Runnable verifiedAction;
    private boolean checkingPassword;
    private boolean busy;
    private int passwordRequest;
    private final Runnable passwordTimeout = () -> {
        if (passwordRequest == 0) return;
        getConnectionsManager().cancelRequest(passwordRequest, true);
        passwordRequest = 0;
        finishOperation(R.string.WgSyncVerifyFailed);
    };

    public WegramSyncActivity(int account) {
        setCurrentAccount(account);
    }

    @Override
    public boolean onFragmentCreate() {
        if (!super.onFragmentCreate()) return false;
        data = WegramSyncData.capture(currentAccount);
        if (data == null) return false;
        owner = data.owner();
        session = getUserConfig().getLocalDataSession(owner);
        return active();
    }

    private boolean active() {
        return !isFinished && data != null && data.isActive() && currentAccount == UserConfig.selectedAccount
                && session != 0 && getUserConfig().getLocalDataSession(owner) == session;
    }

    private boolean visible() {
        return active() && !isPaused() && getParentActivity() != null && getParentLayout() != null
                && getParentLayout().getLastFragment() == this;
    }

    @Override
    public void onFragmentDestroy() {
        AndroidUtilities.cancelRunOnUIThread(passwordTimeout);
        passwordRequest = 0;
        if (transfer != null) transfer.close();
        transfer = null;
        verifiedAction = null;
        super.onFragmentDestroy();
    }

    @Override
    public void onBecomeFullyVisible() {
        super.onBecomeFullyVisible();
        if (checkingPassword) {
            checkingPassword = false;
            Runnable next = verifiedAction;
            verifiedAction = null;
            if (next != null && visible()) next.run();
            else finishOperation(0);
        }
    }

    @Override protected boolean useSimpleActionBar() { return true; }
    @Override public boolean isSupportEdgeToEdge() { return true; }
    @Override protected RecyclerListView getListViewForSimpleGlass() { return listView; }

    @Override
    public View createView(Context context) {
        setHasOwnBackground(true);
        View view = super.createView(context);
        listView.adapter.setApplyBackground(false);
        listView.setSections();
        listView.setSectionsDrawBackground(true);
        return view;
    }

    private String t(int id) { return WegramUi.text(getContext(), id); }
    @Override protected CharSequence getTitle() { return t(R.string.WgSyncTitle); }

    @Override
    protected void fillItems(ArrayList<UItem> items, UniversalAdapter adapter) {
        if (!active()) return;
        items.add(WegramSettingsRows.header(t(R.string.WgSyncChoose)));
        for (int i = 0; i < TITLES.length; i++) {
            items.add(WegramSettingsRows.toggle(i + 1, t(TITLES[i]), (selected & (1 << i)) != 0).setEnabled(!busy));
        }
        items.add(UItem.asShadow(t(R.string.WgSyncDetails)));
        items.add(WegramSettingsRows.action(SAVE, t(R.string.WgSyncSave), null).setEnabled(!busy));
        items.add(WegramSettingsRows.action(RESTORE, t(R.string.WgSyncRestore), null).setEnabled(!busy));
        items.add(UItem.asShadow(t(status != 0 ? status : R.string.WgSyncVisibility)));
        items.add(WegramSettingsRows.header(t(R.string.WgSyncCloud)));
        items.add(WegramSettingsRows.hint(t(R.string.WgSyncCloudInfo)));
        items.add(UItem.asShadow(null));
        items.add(WegramSettingsRows.header(t(R.string.WgSyncDevice)));
        items.add(WegramSettingsRows.hint(t(R.string.WgSyncDeviceInfo)));
        items.add(UItem.asShadow(null));
    }

    @Override
    protected void onClick(UItem item, View view, int position, float x, float y) {
        if (!visible() || busy || !Integer.valueOf(item.id).equals(view.getTag())) return;
        if (item.id >= 1 && item.id <= TITLES.length && view instanceof TextCheckCell) {
            int bit = 1 << (item.id - 1);
            selected ^= bit;
            item.checked = (selected & bit) != 0;
            ((TextCheckCell) view).setChecked(item.checked);
            return;
        }
        if (item.id != SAVE && item.id != RESTORE) return;
        if (selected == 0) {
            finishOperation(R.string.WgSyncNone);
            return;
        }
        busy = true;
        status = R.string.WgSyncWorking;
        refresh();
        final boolean save = item.id == SAVE;
        final int[] request = new int[1];
        passwordRequest = request[0] = getConnectionsManager().sendRequest(new TL_account.getPassword(), (answer, error) ->
                AndroidUtilities.runOnUIThread(() -> {
                    if (passwordRequest == 0 || request[0] != passwordRequest) return;
                    AndroidUtilities.cancelRunOnUIThread(passwordTimeout);
                    passwordRequest = 0;
                    if (!visible()) {
                        finishOperation(R.string.WgSyncInterrupted);
                        return;
                    }
                    if (error != null || !(answer instanceof TL_account.Password password)) {
                        finishOperation(R.string.WgSyncVerifyFailed);
                        return;
                    }
                    confirmAction(save, password);
                }));
        getConnectionsManager().bindRequestToGuid(passwordRequest, classGuid);
        AndroidUtilities.runOnUIThread(passwordTimeout, 30_000L);
    }

    private String list(int mask) {
        StringBuilder result = new StringBuilder();
        for (int i = 0; i < TITLES.length; i++) {
            if ((mask & (1 << i)) != 0) result.append("\n• ").append(t(TITLES[i]));
        }
        return result.toString();
    }

    private void confirmAction(boolean save, TL_account.Password password) {
        int title = save ? R.string.WgSyncSave : R.string.WgSyncRestore;
        String account = UserObject.getUserName(getUserConfig().getCurrentUser()) + " · " + owner;
        String prompt = account + "\n" + list(selected) + "\n\n" + t(R.string.WgSyncVisibility)
                + "\n\n" + t(password.has_password ? R.string.WgSyncVerify : R.string.WgSyncNoPassword);
        confirm(title, prompt, R.string.WgSyncContinue, () -> {
            Runnable proceed = save ? this::exportSelected : this::listSnapshots;
            if (!password.has_password) {
                proceed.run();
                return;
            }
            if (!TwoStepVerificationActivity.canHandleCurrentPassword(password, false)) {
                finishOperation(R.string.WgSyncVerifyFailed);
                return;
            }
            TwoStepVerificationActivity gate = new TwoStepVerificationActivity(currentAccount);
            gate.verifyForSync(password, owner, session, () -> {
                if (active() && checkingPassword) verifiedAction = proceed;
            });
            checkingPassword = true;
            if (!presentFragment(gate)) {
                checkingPassword = false;
                finishOperation(R.string.WgSyncVerifyFailed);
            }
        });
    }

    private void confirm(int title, String message, int button, Runnable next) {
        boolean[] accepted = {false};
        if (!visible() || showDialog(new AlertDialog.Builder(getParentActivity(), getResourceProvider())
                .setTitle(t(title)).setMessage(message)
                .setPositiveButton(t(button), (dialog, which) -> {
                    accepted[0] = true;
                    if (visible()) next.run();
                    else finishOperation(0);
                })
                .setNegativeButton(LocaleController.getString(R.string.Cancel), null)
                .create(), d -> {
                    if (!accepted[0]) finishOperation(0);
                }) == null) finishOperation(0);
    }

    private void refresh() {
        if (listView != null && !isFinished) listView.adapter.update(false);
    }

    private void finishOperation(int result) {
        if (transfer != null) transfer.close();
        transfer = null;
        busy = false;
        status = result;
        refresh();
    }

    private WegramSavedSnapshots beginTransfer() {
        return transfer = new WegramSavedSnapshots(currentAccount, owner, session,
                () -> finishOperation(R.string.WgSyncTransferFailed));
    }

    private void exportSelected() {
        if ((selected & CORE) == 0) {
            exportRules(null);
            return;
        }
        data.exportAsync(selected, json -> {
            if (!visible()) finishOperation(R.string.WgSyncInterrupted);
            else if (json == null) finishOperation(R.string.WgSyncDataError);
            else exportRules(json);
        });
    }

    private void exportRules(String core) {
        if ((selected & (PROTECTION | NEWS)) == 0) {
            prepare(core, new JSONObject(), true);
            return;
        }
        WegramSyncRules.exportRules(currentAccount, owner, session, (selected & PROTECTION) != 0, (selected & NEWS) != 0, rules -> {
            if (!visible()) finishOperation(R.string.WgSyncInterrupted);
            else if (rules == null) finishOperation(R.string.WgSyncDataError);
            else prepare(core, rules, true);
        });
    }

    private void listSnapshots() {
        beginTransfer().list(files -> {
            if (!visible()) {
                finishOperation(R.string.WgSyncInterrupted);
                return;
            }
            if (files.isEmpty()) {
                finishOperation(R.string.WgSyncMissing);
                return;
            }
            DateFormat date = DateFormat.getDateTimeInstance(DateFormat.MEDIUM, DateFormat.MEDIUM);
            android.widget.LinearLayout rows = new android.widget.LinearLayout(getParentActivity());
            rows.setOrientation(android.widget.LinearLayout.VERTICAL);
            boolean[] picked = {false};
            AlertDialog picker = new AlertDialog.Builder(getParentActivity(), getResourceProvider())
                    .setTitle(t(R.string.WgSyncSelectFile))
                    .setNegativeButton(LocaleController.getString(R.string.Cancel), null)
                    .setView(rows).create();
            for (int i = 0; i < files.size(); i++) {
                TLRPC.Message file = files.get(i);
                String label = date.format(new Date(file.date * 1000L)) + "  ·  "
                        + AndroidUtilities.formatFileSize(file.media.document.size);
                int hint = WegramSavedSnapshots.sectionHint(file);
                android.widget.TextView row = new android.widget.TextView(getParentActivity());
                row.setText(hint == 0 ? label : label + "\n" + list(hint).trim().replace("\n", " "));
                row.setTextSize(android.util.TypedValue.COMPLEX_UNIT_DIP, 16);
                row.setTextColor(getThemedColor(org.telegram.ui.ActionBar.Theme.key_dialogTextBlack));
                row.setBackground(org.telegram.ui.ActionBar.Theme.createSelectorDrawable(
                        getThemedColor(org.telegram.ui.ActionBar.Theme.key_listSelector), 2));
                int horizontal = AndroidUtilities.dp(24), vertical = AndroidUtilities.dp(14);
                row.setPadding(horizontal, vertical, horizontal, vertical);
                row.setOnClickListener(v -> {
                    if (picked[0]) return;
                    picked[0] = true;
                    picker.dismiss();
                    if (visible()) beginTransfer().fetch(file, json -> prepare(json, null, false));
                    else finishOperation(0);
                });
                rows.addView(row, android.view.ViewGroup.LayoutParams.MATCH_PARENT, android.view.ViewGroup.LayoutParams.WRAP_CONTENT);
            }
            if (showDialog(picker, d -> {
                if (!picked[0]) finishOperation(0);
            }) == null) finishOperation(0);
        });
    }

    private void prepare(String source, JSONObject localRules, boolean saving) {
        final int mask = selected;
        Utilities.globalQueue.postRunnable(() -> {
            try {
                JSONObject root = saving ? new JSONObject().put("version", 1).put("owner", Long.toString(owner))
                        .put("rules", localRules) : new JSONObject(source);
                if (saving && source != null) root.put("data", new JSONObject(source));
                if (root.getInt("version") != 1 || !Long.toString(owner).equals(root.getString("owner"))) {
                    throw new JSONException("Wrong account or format");
                }
                int found = 0;
                JSONObject core = root.optJSONObject("data");
                if (core != null) {
                    if (!Long.toString(owner).equals(core.getString("ownerId"))) throw new JSONException("Wrong owner");
                    JSONObject contacts = core.getJSONObject("contacts");
                    if ((mask & 1) == 0) contacts.put("folders", new JSONArray());
                    if ((mask & 2) == 0) core.put("notes", new JSONObject());
                    if ((mask & 4) == 0) core.put("groups", new JSONArray());
                    if ((mask & 8) == 0) core.put("replies", new JSONArray());
                    if (contacts.getJSONArray("folders").length() > 0) found |= 1;
                    if (core.getJSONObject("notes").length() > 0) found |= 2;
                    if (core.getJSONArray("groups").length() > 0) found |= 4;
                    if (core.getJSONArray("replies").length() > 0) found |= 8;
                    if (found == 0) root.remove("data");
                }
                JSONObject rules = WegramSyncRules.selected(root.getJSONObject("rules"),
                        (mask & PROTECTION) != 0, (mask & NEWS) != 0);
                if (rules == null) throw new JSONException("Invalid rules");
                root.put("rules", rules);
                if (WegramSyncRules.hasProtection(rules)) found |= PROTECTION;
                if (WegramSyncRules.hasNews(rules)) found |= NEWS;
                int included = found;
                String payload = saving ? root.toString() : (found & CORE) == 0 ? null : core.toString();
                AndroidUtilities.runOnUIThread(() -> {
                    if (!visible()) finishOperation(R.string.WgSyncInterrupted);
                    else if (included == 0) finishOperation(R.string.WgSyncEmpty);
                    else if (saving) beginTransfer().save(payload, included, () -> finishOperation(R.string.WgSyncSaved));
                    else confirmRestore(payload, rules, included);
                });
            } catch (JSONException | RuntimeException | StackOverflowError | OutOfMemoryError invalid) {
                AndroidUtilities.runOnUIThread(() -> finishOperation(R.string.WgSyncDataError));
            }
        });
    }

    private void confirmRestore(String core, JSONObject rules, int included) {
        WegramSyncRules.checkProtectionOff(currentAccount, owner, session, rules, off -> {
            if (!visible()) finishOperation(R.string.WgSyncInterrupted);
            else if (off == null) finishOperation(R.string.WgSyncDataError);
            else if (off) finishOperation(R.string.WgSyncDisable);
            else confirm(R.string.WgSyncApply, t(R.string.WgSyncMerge) + "\n" + list(included),
                        R.string.WgSyncApply, () -> {
                            if (core != null) data.restoreAsync(core, ok -> {
                                if (!Boolean.TRUE.equals(ok) || !active()) finishOperation(R.string.WgSyncPartial);
                                else restoreRules(rules);
                            });
                            else restoreRules(rules);
                        });
        });
    }

    private void restoreRules(JSONObject rules) {
        if (rules.length() == 0) {
            finishOperation(R.string.WgSyncDone);
            return;
        }
        WegramSyncRules.restore(currentAccount, owner, session, rules, ok ->
                finishOperation(Boolean.TRUE.equals(ok) ? R.string.WgSyncDone : R.string.WgSyncPartial));
    }

    @Override protected boolean onLongClick(UItem item, View v, int position, float x, float y) {
        return false;
    }
}
