// SPDX-License-Identifier: GPL-2.0-or-later
package org.telegram.ui;

import android.app.Activity;
import android.content.Context;
import android.content.Intent;
import android.graphics.Bitmap;
import android.graphics.Canvas;
import android.net.Uri;
import android.view.Gravity;
import android.view.View;
import android.widget.LinearLayout;

import org.telegram.messenger.AndroidUtilities;
import org.telegram.messenger.LocalAccountSession;
import org.telegram.messenger.LocaleController;
import org.telegram.messenger.R;
import org.telegram.messenger.UserConfig;
import org.telegram.messenger.WegramListBackgrounds;
import org.telegram.messenger.WegramListPhoto;
import org.telegram.ui.ActionBar.AlertDialog;
import org.telegram.ui.ActionBar.Theme;
import org.telegram.ui.Components.BulletinFactory;

import java.io.IOException;
import java.lang.ref.WeakReference;
import java.util.ArrayList;
import java.util.concurrent.RejectedExecutionException;
import java.util.concurrent.SynchronousQueue;
import java.util.concurrent.ThreadPoolExecutor;
import java.util.concurrent.TimeUnit;

import static org.telegram.messenger.AndroidUtilities.dp;

/** Scoped to the Appearance fragment which opened the system picker. */
final class WegramListBackgroundPicker {
    private static final int REQUEST_IMAGE = 8042;
    // A remote document provider can stall. Never queue it ahead of normal theme decoding.
    private static final ThreadPoolExecutor IMPORT = new ThreadPoolExecutor(0, 1, 15, TimeUnit.SECONDS,
            new SynchronousQueue<>(), task -> new Thread(task, "WegramListPhoto"));
    private final ThemeActivity host;
    private LocalAccountSession session;
    private Theme.ThemeInfo theme;
    private boolean picking;
    private boolean busy;
    private Object loading;
    private AlertDialog progress;

    WegramListBackgroundPicker(ThemeActivity host) {
        this.host = host;
    }

    private String text(int id) {
        return WegramUi.text(host.getContext(), id);
    }

    private boolean active() {
        return !host.isFinished && host.getParentActivity() != null && host.isLastFragment()
                && session != null && session.isCurrent() && session.account() == UserConfig.selectedAccount
                && theme == Theme.getActiveTheme();
    }

    void show() {
        if (picking || busy) return;
        session = LocalAccountSession.capture(host.getCurrentAccount());
        theme = Theme.getActiveTheme();
        if (theme == null || !active()) return;
        boolean canReset = WegramListBackgrounds.hasOverride(theme);
        CharSequence[] options = new CharSequence[canReset ? 3 : 2];
        options[0] = text(R.string.WgListBackgroundPhoto);
        options[1] = text(R.string.WgListBackgroundPreset);
        if (canReset) options[2] = text(R.string.WgListBackgroundReset);
        host.showDialog(new AlertDialog.Builder(host.getContext(), host.getResourceProvider())
                .setTitle(text(R.string.WgListBackground))
                .setMessage(text(R.string.WgListBackgroundInfo))
                .setItems(options, (dialog, index) -> {
                    if (!active()) return;
                    if (index == 0) pickPhoto();
                    else if (index == 1) presets();
                    else if (index == 2 && canReset) save(null, null);
                })
                .setNegativeButton(LocaleController.getString(R.string.Cancel), null).create());
    }

    private void presets() {
        ArrayList<Theme.ThemeInfo> presets = new ArrayList<>();
        for (Theme.ThemeInfo item : Theme.getWegramBuiltInThemes()) {
            // The current theme's own image is restored only through the explicit Reset action.
            if (item != theme && Theme.getBuiltInPageBackground(item) != null && item.isDark() == theme.isDark()) {
                presets.add(item);
            }
        }
        String current = Theme.getWegramDialogsHeaderAsset();
        CharSequence[] labels = new CharSequence[presets.size()];
        for (int i = 0; i < labels.length; i++) {
            Theme.ThemeInfo item = presets.get(i);
            Theme.WegramPageBackground background = Theme.getBuiltInPageBackground(item);
            labels[i] = item.getName() + (background != null && background.asset().equals(current) ? "  ✓" : "");
        }
        host.showDialog(new AlertDialog.Builder(host.getContext(), host.getResourceProvider())
                .setTitle(text(R.string.WgListBackgroundPreset))
                .setItems(labels, (dialog, index) -> save(presets.get(index), null))
                .setNegativeButton(LocaleController.getString(R.string.Cancel), null).create());
    }

    private void pickPhoto() {
        Intent intent = new Intent(Intent.ACTION_OPEN_DOCUMENT).addCategory(Intent.CATEGORY_OPENABLE)
                .setType("image/*");
        try {
            picking = true;
            host.startActivityForResult(intent, REQUEST_IMAGE);
        } catch (RuntimeException error) {
            picking = false;
            failed();
        }
    }

    void onResult(int request, int result, Intent data) {
        if (!picking || request != REQUEST_IMAGE) return;
        picking = false;
        if (result != Activity.RESULT_OK || data == null || !active()) return;
        Uri uri = data.getData();
        if (uri == null) {
            failed();
            return;
        }
        load(uri);
    }

    private void load(Uri uri) {
        busy = true;
        Object token = loading = new Object();
        final float aspect = WegramListPhoto.screenAspect(host.getFragmentView());
        final int backgroundColor = Theme.getColor(Theme.key_windowBackgroundWhite);
        AndroidUtilities.runOnUIThread(() -> {
            if (loading != token || !active()) return;
            progress = new AlertDialog(host.getContext(), AlertDialog.ALERT_TYPE_SPINNER, host.getResourceProvider());
            host.showDialog(progress, dismissed -> {
                if (loading == token) {
                    loading = null;
                    progress = null;
                    busy = false;
                }
            });
        }, 300);
        WeakReference<WegramListBackgroundPicker> receiver = new WeakReference<>(this);
        try {
            IMPORT.execute(() -> {
                Bitmap loaded = null;
                Bitmap preview = null;
                try {
                    loaded = WegramListPhoto.read(uri, backgroundColor);
                    preview = WegramListPhoto.preview(loaded, aspect);
                } catch (IOException | RuntimeException | OutOfMemoryError ignored) {
                    if (loaded != null) loaded.recycle();
                    loaded = null;
                }
                final Bitmap photo = loaded, thumbnail = preview;
                AndroidUtilities.runOnUIThread(() -> {
                    WegramListBackgroundPicker picker = receiver.get();
                    if (picker == null || picker.loading != token) {
                        if (photo != null) photo.recycle();
                        if (thumbnail != null) thumbnail.recycle();
                        return;
                    }
                    picker.loading = null;
                    picker.busy = false;
                    if (picker.progress != null) {
                        picker.progress.dismiss();
                        picker.progress = null;
                    }
                    if (!picker.active()) {
                        if (photo != null) photo.recycle();
                        if (thumbnail != null) thumbnail.recycle();
                        return;
                    }
                    if (photo == null) picker.failed();
                    else picker.preview(photo, thumbnail, aspect);
                });
            });
        } catch (RejectedExecutionException error) {
            loading = null;
            busy = false;
            failed();
        }
    }

    private final class PreviewImage extends View {
        private Bitmap pending;
        private Bitmap thumbnail;

        PreviewImage(Context context, Bitmap photo, Bitmap thumbnail) {
            super(context);
            this.pending = photo;
            this.thumbnail = thumbnail;
        }

        @Override protected void onDraw(Canvas canvas) {
            if (thumbnail != null) {
                WegramDialogsHeader.drawArtwork(canvas, thumbnail, getWidth(), 0, getHeight(), 1f, true);
            }
        }

        void apply() {
            Bitmap photo = pending;
            pending = null;
            if (photo != null) save(null, photo);
        }

        @Override protected void onDetachedFromWindow() {
            super.onDetachedFromWindow();
            // The dialog still draws the image during its exit animation.
            release();
        }

        void release() {
            if (thumbnail != null) thumbnail.recycle();
            if (pending != null) pending.recycle();
            thumbnail = pending = null;
        }
    }

    private void preview(Bitmap photo, Bitmap thumbnail, float aspect) {
        Context context = host.getContext();
        LinearLayout panel = new LinearLayout(context);
        panel.setOrientation(LinearLayout.VERTICAL);
        panel.setGravity(Gravity.CENTER_HORIZONTAL);
        panel.setPadding(dp(20), 0, dp(20), 0);
        PreviewImage image = new PreviewImage(context, photo, thumbnail);
        int maxHeight = Math.min(dp(320), AndroidUtilities.displaySize.y / 2);
        int w = Math.min(dp(240), Math.round(maxHeight / aspect));
        int h = Math.round(w * aspect);
        panel.addView(image, new LinearLayout.LayoutParams(w, h));
        AlertDialog dialog = new AlertDialog.Builder(context, host.getResourceProvider())
                .setTitle(text(R.string.WgListBackground))
                .setView(panel)
                .setPositiveButton(text(R.string.WgListBackgroundApply), (d, which) -> image.apply())
                .setNegativeButton(LocaleController.getString(R.string.Cancel), null).create();
        if (host.showDialog(dialog) == null) image.release();
    }

    private void save(Theme.ThemeInfo preset, Bitmap photo) {
        if (busy || !active()) {
            if (photo != null) photo.recycle();
            return;
        }
        busy = true;
        WegramListBackgrounds.save(session, theme, preset, photo, success -> {
            busy = false;
            if (!active()) return;
            if (success) {
                BulletinFactory.of(host).createSimpleBulletin(R.raw.done, text(R.string.WgListBackgroundSaved)).show();
            } else failed();
        });
    }

    private void failed() {
        if (active()) BulletinFactory.of(host).createErrorBulletin(text(R.string.WgListBackgroundError)).show();
    }
}
