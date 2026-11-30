package org.telegram.ui;

import android.text.TextUtils;
import android.view.View;
import android.widget.HorizontalScrollView;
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
import org.telegram.ui.Components.BulletinFactory;

import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.UUID;

final class ForwardGroups {
    private final DialogsActivity picker;
    private final int account;
    private final ForwardGroupStore store;
    private final ForwardGroupTargets application;

    ForwardGroups(DialogsActivity picker) {
        this.picker = picker;
        account = picker.getCurrentAccount();
        store = new ForwardGroupStore(account);
        application = new ForwardGroupTargets(new ForwardGroupTargets.Picker() {
            @Override public int account() { return account; }
            @Override public boolean active() { return ForwardGroups.this.active() && picker.isLastFragment(); }
            @Override public int error(TopicKey target) { return picker.groupTargetError(target); }
            @Override public void select(TopicKey target) { picker.addGroupTarget(target); }
            @Override public void refresh() { picker.refreshGroupSelection(); }
            @Override public void report(List<String> errors) { ForwardGroups.this.report(errors); }
            @Override public String label(int res) { return reason(res); }
        });
    }

    boolean active() { return !picker.isFinished && store.isActive(); }
    private String str(int res){return WegramUi.text(picker.getContext(),res);}
    private String s(int res){return LocaleController.getString(res);}
    private String reason(int res) { return res == R.string.Slowmode ? s(res) : str(res); }
    private LinearLayout chips;
    View strip(TextView menu) {
        HorizontalScrollView scroll = new HorizontalScrollView(picker.getContext());
        scroll.setHorizontalScrollBarEnabled(false);
        chips = new LinearLayout(picker.getContext());
        chips.addView(menu, AndroidUtilities.dp(105), -1);
        scroll.addView(chips);
        refreshChips();
        return scroll;
    }
    void refreshChips() {
        if (chips == null) return;
        while (chips.getChildCount() > 1) chips.removeViewAt(1);
        for (ForwardGroupStore.Group group : store.list()) {
            TextView chip = WegramUi.button(picker, R.string.WgMyTargetGroups);
            chip.setSingleLine(true);
            chip.setText(group.name);
            int pad = AndroidUtilities.dp(8);
            chip.setPadding(pad, 0, pad, 0);
            chips.addView(chip, -2, -1);
            chip.setOnClickListener(v -> apply(group.id));
            chip.setOnLongClickListener(v -> { manage(group.id); return true; });
        }
    }
    void show(){
        if(!active()) return;
        ScrollView scroll=new ScrollView(picker.getContext());
        LinearLayout rows=new LinearLayout(picker.getContext()); rows.setOrientation(LinearLayout.VERTICAL);scroll.addView(rows);
        AlertDialog dialog = new AlertDialog.Builder(picker.getContext(), picker.getResourceProvider())
                .setTitle(str(R.string.WgMyTargetGroups)).setView(scroll).create();
        List<ForwardGroupStore.Group> groups = store.list();
        for (ForwardGroupStore.Group group : groups) {
            TextView row = WegramUi.button(picker, R.string.WgMyTargetGroups);
            row.setText(group.name + "  ·  " + group.targets.size());
            rows.addView(row, -1, AndroidUtilities.dp(48));
            row.setOnClickListener(v -> { dialog.dismiss(); apply(group.id); });
            row.setOnLongClickListener(v -> { dialog.dismiss(); manage(group.id); return true; });
        }
        TextView create = WegramUi.button(picker, R.string.WgNewTargetGroup);
        rows.addView(create, -1, AndroidUtilities.dp(48));
        create.setOnClickListener(v -> { dialog.dismiss(); create(); });
        if (!groups.isEmpty()) {
            TextView settings = WegramUi.button(picker, R.string.WgTargetGroupManagement);
            rows.addView(settings, -1, AndroidUtilities.dp(48));
            settings.setOnClickListener(v -> { dialog.dismiss(); manage(null); });
        }
        ForwardReceipt receipt = ForwardReceipt.latest(account);
        if (receipt != null) {
            TextView detail = WegramUi.button(picker, R.string.WgReceipt);
            rows.addView(detail, -1, AndroidUtilities.dp(48));
            detail.setOnClickListener(v -> {
                dialog.dismiss();
                receipt.sync(() -> { if (active()) showReceipt(receipt); });
            });
        }
        picker.showDialog(dialog);
    }

    private void create() {
        if (!active()) {
            return;
        }
        List<TopicKey> selection = picker.groupSelection();
        String id = UUID.randomUUID().toString();
        int hint = selection.isEmpty() ? R.string.WgTargetGroupSelectionHint : 0;
        WegramUi.input(picker, R.string.WgGroupName, hint, "", false, name -> {
            if (!active()) {
                return true;
            }
            for (ForwardGroupStore.Group group : store.list()) {
                if (group.name.equalsIgnoreCase(name)) {
                    return false;
                }
            }
            if (selection.isEmpty()) {
                AndroidUtilities.runOnUIThread(() -> DialogsActivity.editGroupTargets(picker, selection,
                        chosen -> save(id, name, chosen)));
            } else {
                save(id, name, selection);
            }
            return true;
        });
    }

    private void save(String id, String name, List<TopicKey> selection) {
        if (!active()) {
            return;
        }
        if (store.save(id, name, selection)) {
            refreshChips();
        } else {
            BulletinFactory.of(picker).createErrorBulletin(str(R.string.WgTargetGroupSaveError)).show();
        }
    }

    private void showReceipt(ForwardReceipt receipt) {
        if (!active() || ForwardReceipt.latest(account) != receipt) return;
        ScrollView scroll = new ScrollView(picker.getContext());
        LinearLayout rows = new LinearLayout(picker.getContext());
        rows.setOrientation(LinearLayout.VERTICAL);
        scroll.addView(rows);
        AlertDialog dialog = new AlertDialog.Builder(picker.getContext(), picker.getResourceProvider())
            .setTitle(str(R.string.WgReceipt)).setView(scroll).setPositiveButton(s(R.string.OK), null)
            .setNeutralButton(str(R.string.WgSync), (d,i) -> receipt.sync(() -> showReceipt(receipt))).create();
        for (Map.Entry<TopicKey,List<ForwardReceipt.Entry>> result : receipt.targets.entrySet()) {
            int sent = 0, failed = 0;
            for (ForwardReceipt.Entry e : result.getValue()) {
                if (e.sent()) sent++;
                else if (e.canRetry()) failed++;
            }
            TextView label = WegramUi.button(picker, R.string.WgReceipt);
            int pending = Math.max(receipt.expected, result.getValue().size()) - sent - failed;
            label.setText(title(result.getKey()) + "\n" + str(R.string.WgSentCount) + " " + sent + "   " +
                str(R.string.WgRejected) + " " + failed + "   " + str(R.string.WgPending) + " " + pending);
            rows.addView(label,-1,AndroidUtilities.dp(64));
            int index = 0;
            for (ForwardReceipt.Entry e : result.getValue()) {
                index++;
                if (!e.canRetry()) continue;
                TextView retry = WegramUi.button(picker, R.string.WgRetry);
                retry.setText(str(R.string.WgRetry) + " #" + index + " · " + e.rejection);
                rows.addView(retry,-1,AndroidUtilities.dp(48));
                retry.setOnClickListener(v -> {
                    retry.setEnabled(false);
                    receipt.sync(() -> {
                        if (!active() || !dialog.isShowing()) return;
                        receipt.retry(e);
                        dialog.dismiss();
                        showReceipt(receipt);
                    });
                });
            }
        }
        picker.showDialog(dialog);
    }
    void editorTargets() {
        if (!active()) return;
        ScrollView scroll = new ScrollView(picker.getContext());
        LinearLayout rows = new LinearLayout(picker.getContext());
        rows.setOrientation(LinearLayout.VERTICAL);
        scroll.addView(rows);
        for (TopicKey t : picker.groupSelection()) {
            TextView row = WegramUi.button(picker,R.string.WgSavedTargets);
            row.setText("☑  " + title(t));
            rows.addView(row,-1,AndroidUtilities.dp(48));
            row.setOnClickListener(v -> {
                if (!active()) return;
                if (picker.groupSelection().contains(t)) { picker.removeGroupTarget(t); row.setText("☐  " + title(t)); }
                else { picker.addGroupTarget(t); picker.refreshGroupSelection(); row.setText("☑  " + title(t)); }
            });
        }
        picker.showDialog(new AlertDialog.Builder(picker.getContext(),picker.getResourceProvider())
            .setTitle(str(R.string.WgSavedTargets)).setView(scroll).setPositiveButton(s(R.string.OK),null).create());
    }
    private String title(TopicKey target) {
        return ForwardGroupStore.title(account, target);
    }

    private void manage(String id) {
        if (active()) {
            picker.presentFragment(new WegramForwardGroupsActivity(account, id));
        }
    }

    private boolean used;

    private void apply(String id) {
        if (!active()) {
            return;
        }
        ForwardGroupStore.Group group = store.get(id);
        if (group != null) {
            used = true;
            application.apply(group.targets);
        }
    }

    ForwardingOptions.Snapshot checkTargets(ForwardingOptions.Snapshot input) {
        if (!used || input == null || !active() || !input.isSessionValid()) {
            return input;
        }
        ArrayList<TopicKey> allowed = new ArrayList<>();
        ArrayList<String> errors = new ArrayList<>();
        for (TopicKey target : input.copyTargets()) {
            int error = picker.groupTargetError(target);
            if (error == 0) {
                allowed.add(target);
            } else {
                errors.add(title(target) + " · " + reason(error));
            }
        }
        if (errors.isEmpty()) {
            return input;
        }
        if (allowed.isEmpty()) {
            report(errors);
        } else {
            BulletinFactory.of(picker).createErrorBulletin(TextUtils.join("\n", errors)).show();
        }
        return input.withTargets(allowed, input.comment);
    }

    void manualChange(long dialogId) {
        application.manualChange(dialogId);
    }

    private void report(List<String> errors) {
        if (!errors.isEmpty() && active()) {
            picker.showDialog(new AlertDialog.Builder(picker.getContext(), picker.getResourceProvider())
                    .setTitle(str(R.string.WgMyTargetGroups)).setMessage(TextUtils.join("\n", errors))
                    .setPositiveButton(s(R.string.OK), null).create());
        }
    }
}
