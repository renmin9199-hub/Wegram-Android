package org.telegram.ui;

import android.content.Context;
import android.text.TextUtils;
import android.view.Gravity;
import android.widget.LinearLayout;
import android.widget.ScrollView;
import android.widget.TextView;

import org.telegram.messenger.AndroidUtilities;
import org.telegram.messenger.ForwardReceipt;
import org.telegram.messenger.ForwardingOptions;
import org.telegram.messenger.LocaleController;
import org.telegram.messenger.MessagesStorage.TopicKey;
import org.telegram.messenger.R;
import org.telegram.ui.ActionBar.AlertDialog;
import org.telegram.ui.ActionBar.BottomSheet;
import org.telegram.ui.ActionBar.Theme;
import org.telegram.ui.ActionBar.ThemeBind;
import org.telegram.ui.Cells.CheckBoxCell;
import org.telegram.ui.Cells.HeaderCell;
import org.telegram.ui.Components.AlertsCreator;
import org.telegram.ui.Components.BottomSheetLayouted;
import org.telegram.ui.Components.BulletinFactory;

import java.util.ArrayList;
import java.util.Collections;
import java.util.HashSet;
import java.util.List;
import java.util.Map;
import java.util.Set;
import java.util.function.IntConsumer;

public final class ForwardGroups {
    private final DialogsActivity picker;
    private final int account;
    private final ForwardGroupStore store;
    private final ForwardGroupTargets application;
    private final Set<TopicKey> groupAdded = new HashSet<>();

    ForwardGroups(DialogsActivity picker) {
        this.picker = picker;
        account = picker.getCurrentAccount();
        store = new ForwardGroupStore(account);
        application = new ForwardGroupTargets(new ForwardGroupTargets.Picker() {
            @Override public int account() { return account; }
            @Override public boolean active() { return ForwardGroups.this.active(); }
            @Override public boolean selected(TopicKey target) { return picker.isGroupTargetSelected(target); }
            @Override public int error(TopicKey target) {
                if (target.topicId == 0 ? picker.hasSelectedGroupTopics(target.dialogId)
                        : picker.isGroupTargetSelected(TopicKey.of(target.dialogId, 0))) {
                    return R.string.WgTargetGroupTopicConflict;
                }
                return picker.groupTargetError(target);
            }
            @Override public void select(TopicKey target) {
                picker.addGroupTarget(target);
                groupAdded.add(target);
            }
            @Override public void refresh() { picker.refreshGroupSelection(); }
            @Override public void report(List<String> errors) { ForwardGroups.this.report(errors); }
            @Override public String label(int res) { return reason(res); }
        });
    }

    boolean active() { return !picker.isFinished && store.isActive(); }
    private String str(int res){return WegramUi.text(picker.getContext(),res);}
    private String s(int res){return LocaleController.getString(res);}
    private String reason(int res) { return res == R.string.Slowmode ? s(res) : str(res); }

    public static BottomSheet createPickerSheet(Context context, Theme.ResourcesProvider resourcesProvider,
                                                CharSequence title, CharSequence[] labels, int[] icons,
                                                IntConsumer onSelect) {
        final int[] selection = {-1};
        BottomSheetLayouted sheet = new BottomSheetLayouted(context, resourcesProvider) {
            @Override
            public void dismissInternal() {
                super.dismissInternal();
                final int index = selection[0];
                selection[0] = -1;
                if (index >= 0) {
                    AndroidUtilities.runOnUIThread(() -> onSelect.accept(index));
                }
            }
        };
        ThemeBind.backgroundColor(sheet.actionBar, Theme.key_dialogBackground, resourcesProvider);
        sheet.setTitle(title);
        HeaderCell header = new HeaderCell(context, resourcesProvider);
        header.setText(title);
        sheet.layout.addView(header, LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        for (int i = 0; i < labels.length; i++) {
            final int index = i;
            BottomSheet.BottomSheetCell cell = new BottomSheet.BottomSheetCell(context, 0, resourcesProvider);
            cell.setTextAndIcon(labels[index], icons[index]);
            cell.setOnClickListener(v -> {
                if (!sheet.isDismissed()) {
                    selection[0] = index;
                    sheet.dismiss();
                }
            });
            sheet.layout.addView(cell, LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
        }
        return sheet;
    }

    void show() {
        if (!active() || !picker.isLastFragment()) return;
        List<ForwardGroupStore.Group> groups = store.list();
        ArrayList<CharSequence> rows = new ArrayList<>();
        ArrayList<Integer> icons = new ArrayList<>();
        ArrayList<Runnable> actions = new ArrayList<>();
        for (ForwardGroupStore.Group group : groups) {
            rows.add(group.name + "  ·  " + group.targets.size());
            icons.add(R.drawable.msg_folders);
            actions.add(() -> apply(group.id));
        }
        rows.add(str(R.string.WgNewTargetGroup));
        icons.add(R.drawable.msg_addfolder);
        actions.add(this::create);
        if (!groups.isEmpty()) {
            rows.add(str(R.string.WgTargetGroupManagement));
            icons.add(R.drawable.msg_settings_old);
            actions.add(() -> picker.presentFragment(new WegramForwardGroupsActivity(account)));
        }
        ForwardReceipt receipt = ForwardReceipt.latest(account);
        if (receipt != null) {
            rows.add(str(R.string.WgReceipt));
            icons.add(R.drawable.msg_folders_read);
            actions.add(() -> showReceipt(receipt));
        }
        int[] rowIcons = new int[icons.size()];
        for (int i = 0; i < icons.size(); i++) {
            rowIcons[i] = icons.get(i);
        }
        picker.showDialog(createPickerSheet(picker.getContext(), picker.getResourceProvider(), str(R.string.WgMyTargetGroups),
                rows.toArray(new CharSequence[0]), rowIcons, index -> {
                    if (active() && picker.isLastFragment()) {
                        actions.get(index).run();
                    }
                }));
    }

    private void create() {
        if (active()) {
            picker.presentFragment(new WegramForwardGroupEditActivity(account, null, picker.groupSelection()));
        }
    }

    private void showReceipt(ForwardReceipt receipt) {
        showReceipt(picker.getContext(), picker.getResourceProvider(), account, receipt, this::active, picker);
    }

    // A ShareAlert owns its dialog directly. Calling the underlying fragment's showDialog would dismiss the share sheet.
    public static AlertDialog showReceipt(Context context, Theme.ResourcesProvider resources, int account,
            ForwardReceipt receipt, java.util.function.BooleanSupplier active, DialogsActivity picker) {
        if (receipt == null || !active.getAsBoolean() || ForwardReceipt.latest(account) != receipt) return null;
        ScrollView scroll = new ScrollView(context);
        LinearLayout rows = new LinearLayout(context);
        rows.setOrientation(LinearLayout.VERTICAL);
        scroll.addView(rows);
        AlertDialog dialog = new AlertDialog.Builder(context, resources)
            .setTitle(WegramUi.text(context, R.string.WgReceipt)).setView(scroll).setPositiveButton(LocaleController.getString(R.string.OK), (d, i) -> d.dismiss())
            .setNeutralButton(WegramUi.text(context, R.string.WgSync), (d, i) -> {
                if (active.getAsBoolean() && ForwardReceipt.latest(account) == receipt) receipt.sync();
            }).create();
        dialog.setDismissDialogByButtons(false);
        Runnable updateRows = () -> {
            if (active.getAsBoolean() && dialog.isShowing() && ForwardReceipt.latest(account) == receipt) {
                fillReceiptRows(account, receipt, rows, dialog, resources, active);
            }
        };
        fillReceiptRows(account, receipt, rows, dialog, resources, active);
        android.content.DialogInterface.OnDismissListener dismissed = d -> receipt.removeListener(updateRows);
        if (picker != null) {
            if (picker.showDialog(dialog, dismissed) == null) return null;
        } else {
            dialog.setOnDismissListener(dismissed);
            dialog.show();
        }
        receipt.setListener(updateRows);
        receipt.sync();
        return dialog;
    }

    private static void fillReceiptRows(int account, ForwardReceipt receipt, LinearLayout rows, AlertDialog dialog,
            Theme.ResourcesProvider resources, java.util.function.BooleanSupplier active) {
        rows.removeAllViews();
        Context context = rows.getContext();
        for (Map.Entry<TopicKey,List<ForwardReceipt.Entry>> result : receipt.targets.entrySet()) {
            int sent = 0, failed = 0;
            for (ForwardReceipt.Entry e : result.getValue()) {
                if (e.sent()) sent++;
                else if (e.rejection() != null) failed++;
            }
            failed += receipt.localRejectionCount(result.getKey());
            TextView label = new TextView(context);
            int pending = Math.max(receipt.expected, result.getValue().size()) - sent - failed;
            label.setText(ForwardGroupStore.title(account, result.getKey()) + "\n" + WegramUi.text(context, R.string.WgSentCount) + " " + sent + "   " +
                WegramUi.text(context, R.string.WgRejected) + " " + failed + "   " + WegramUi.text(context, R.string.WgPending) + " " + pending);
            label.setTextSize(14);
            label.setGravity(Gravity.START | Gravity.CENTER_VERTICAL);
            label.setPadding(AndroidUtilities.dp(24), AndroidUtilities.dp(10), AndroidUtilities.dp(24), AndroidUtilities.dp(10));
            ThemeBind.textColor(label, Theme.key_dialogTextBlack, resources);
            rows.addView(label, LinearLayout.LayoutParams.MATCH_PARENT, LinearLayout.LayoutParams.WRAP_CONTENT);
            int index = 0;
            for (ForwardReceipt.Entry e : result.getValue()) {
                index++;
                if (!e.canRetry()) continue;
                TextView retry = new TextView(context);
                retry.setText(WegramUi.text(context, R.string.WgRetry) + " #" + index + " · " + e.rejection());
                retry.setTextSize(14);
                retry.setGravity(Gravity.START | Gravity.CENTER_VERTICAL);
                retry.setPadding(AndroidUtilities.dp(24), AndroidUtilities.dp(10), AndroidUtilities.dp(24), AndroidUtilities.dp(10));
                ThemeBind.textColor(retry, Theme.key_dialogButton, resources);
                ThemeBind.selectorBackground(retry, Theme.createSelectorDrawable(Theme.getColor(Theme.key_dialogButtonSelector, resources), 2),
                        null, ThemeBind.of(Theme.key_dialogButtonSelector), resources);
                rows.addView(retry, LinearLayout.LayoutParams.MATCH_PARENT, AndroidUtilities.dp(48));
                retry.setOnClickListener(v -> {
                    if (!active.getAsBoolean() || !dialog.isShowing() || ForwardReceipt.latest(account) != receipt || !e.canRetry()) return;
                    AlertsCreator.ensurePaidMessageConfirmation(account, result.getKey().dialogId, 1, payStars -> {
                        if (active.getAsBoolean() && dialog.isShowing() && ForwardReceipt.latest(account) == receipt) receipt.retry(e, payStars);
                    });
                });
            }
        }
    }
    void editorTargets() {
        if (!active()) return;
        Context context = picker.getContext();
        Theme.ResourcesProvider resources = picker.getResourceProvider();
        ScrollView scroll = new ScrollView(context);
        LinearLayout rows = new LinearLayout(context);
        rows.setOrientation(LinearLayout.VERTICAL);
        scroll.addView(rows);
        List<TopicKey> selected = picker.groupSelection();
        for (int i = 0; i < selected.size(); i++) {
            TopicKey t = selected.get(i);
            CheckBoxCell row = new CheckBoxCell(context, CheckBoxCell.TYPE_CHECK_BOX_DEFAULT, 21, resources);
            ThemeBind.selectorBackground(row, Theme.createSelectorDrawable(Theme.getColor(Theme.key_dialogButtonSelector, resources), 2),
                    null, ThemeBind.of(Theme.key_dialogButtonSelector), resources);
            row.setText(title(t), "", true, i + 1 < selected.size());
            rows.addView(row, LinearLayout.LayoutParams.MATCH_PARENT, AndroidUtilities.dp(48));
            row.setOnClickListener(v -> {
                if (!active()) return;
                manualChange(t);
                if (picker.groupSelection().contains(t)) {
                    picker.removeGroupTarget(t);
                    row.setChecked(false, true);
                } else {
                    picker.addGroupTarget(t);
                    picker.refreshGroupSelection();
                    row.setChecked(true, true);
                }
            });
        }
        picker.showDialog(new AlertDialog.Builder(context, resources)
            .setTitle(str(R.string.WgSavedTargets)).setView(scroll).setPositiveButton(s(R.string.OK), null).create());
    }
    private String title(TopicKey target) {
        return ForwardGroupStore.title(account, target);
    }

    private void apply(String id) {
        if (!active()) {
            return;
        }
        ForwardGroupStore.Group group = store.get(id);
        if (group != null) {
            application.apply(group.targets);
        }
    }

    ForwardingOptions.Snapshot checkTargets(ForwardingOptions.Snapshot input) {
        if (input == null || !active() || !input.isSessionValid()) {
            return input;
        }
        if (!readyToSend()) return input.withTargets(Collections.emptyList());
        if (groupAdded.isEmpty()) return input;
        ArrayList<TopicKey> unavailable = new ArrayList<>();
        ArrayList<String> errors = new ArrayList<>();
        for (TopicKey target : input.copyTargets()) {
            int error = groupAdded.contains(target)
                    ? picker.groupTargetError(target, !TextUtils.isEmpty(input.comment), input.hideSource) : 0;
            if (error != 0) {
                unavailable.add(target);
                errors.add(title(target) + " · " + reason(error));
            }
        }
        if (errors.isEmpty()) {
            return input;
        }
        groupAdded.removeAll(unavailable);
        picker.removeGroupTargets(unavailable);
        report(errors);
        // Keep the picker open. A later send can explicitly confirm the surviving selection.
        return input.withTargets(Collections.emptyList());
    }

    boolean readyToSend() {
        if (!application.isApplying()) return true;
        BulletinFactory.of(picker).createSimpleBulletin(R.raw.chats_infotip, s(R.string.Loading)).show();
        return false;
    }

    void manualChange(long dialogId) {
        groupAdded.removeIf(target -> target.dialogId == dialogId);
        application.manualChange(dialogId);
    }

    void manualChange(TopicKey target) {
        if (target.topicId == 0) {
            manualChange(target.dialogId);
        } else {
            groupAdded.remove(target);
            application.manualChange(target);
        }
    }

    private void report(List<String> errors) {
        if (!errors.isEmpty() && active() && picker.isLastFragment()) {
            picker.showDialog(new AlertDialog.Builder(picker.getContext(), picker.getResourceProvider())
                    .setTitle(str(R.string.WgMyTargetGroups)).setMessage(TextUtils.join("\n", errors))
                    .setPositiveButton(s(R.string.OK), null).create());
        }
    }
}
