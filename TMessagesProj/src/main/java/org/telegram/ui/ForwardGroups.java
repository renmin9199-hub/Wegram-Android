package org.telegram.ui;

import android.content.Context;
import android.graphics.Canvas;
import android.graphics.Rect;
import android.graphics.RectF;
import android.text.TextUtils;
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
import org.telegram.ui.Cells.HeaderCell;
import org.telegram.ui.Components.BottomSheetLayouted;
import org.telegram.ui.Components.BulletinFactory;
import org.telegram.ui.Components.glass.CrystalGlassSurface;

import java.util.ArrayList;
import java.util.List;
import java.util.Map;
import java.util.function.IntConsumer;

public final class ForwardGroups {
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

    public static BottomSheet createPickerSheet(Context context, Theme.ResourcesProvider resourcesProvider,
                                                CharSequence title, CharSequence[] labels, int[] icons,
                                                IntConsumer onSelect) {
        final int[] selection = {-1};
        BottomSheetLayouted sheet = new BottomSheetLayouted(context, resourcesProvider) {
            private final RectF glassBounds = new RectF();

            @Override
            protected void onPreDraw(Canvas canvas, int top, float progressToFullView) {
                if (Theme.isWegramCrystalGlass(resourcesProvider)) {
                    Rect shadowBounds = shadowDrawable.getBounds();
                    glassBounds.set(shadowBounds.left + backgroundPaddingLeft, shadowBounds.top + backgroundPaddingTop,
                            shadowBounds.right - backgroundPaddingLeft, shadowBounds.bottom);
                    CrystalGlassSurface.drawListPage(canvas, containerView, glassBounds, AndroidUtilities.dp(15), resourcesProvider);
                }
            }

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
        sheet.actionBar.setBackground(CrystalGlassSurface.revealPageBackground(resourcesProvider, Theme.key_dialogBackground));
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
            actions.add(() -> receipt.sync(() -> { if (active()) showReceipt(receipt); }));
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
            int error = picker.groupTargetError(target, !TextUtils.isEmpty(input.comment), input.hideSource);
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
        return input.withTargets(allowed);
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
