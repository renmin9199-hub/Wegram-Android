package org.telegram.ui;

import android.app.Activity;
import android.app.Dialog;
import android.content.ClipData;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.content.pm.ApplicationInfo;
import android.content.pm.PackageManager;
import android.content.pm.ResolveInfo;
import android.net.Uri;
import android.os.Build;
import android.text.InputType;
import android.view.View;
import android.widget.LinearLayout;

import org.telegram.messenger.AndroidUtilities;
import org.telegram.messenger.ApplicationLoader;
import org.telegram.messenger.LocaleController;
import org.telegram.messenger.R;
import org.telegram.messenger.WegramDeveloperTools;
import org.telegram.messenger.WegramPublicUpdateCheck;
import org.telegram.messenger.WegramTestUpdatePackage;
import org.telegram.messenger.WegramTestUpdatePackage.Failure;
import org.telegram.messenger.WegramTestUpdatePackage.Operation;
import org.telegram.messenger.WegramTestUpdatePackage.Problem;
import org.telegram.messenger.WegramTestUpdatePackage.Release;
import org.telegram.messenger.WegramTestUpdatePackage.Verified;
import org.telegram.ui.ActionBar.AlertDialog;
import org.telegram.ui.ActionBar.Theme;
import org.telegram.ui.ActionBar.ThemeBind;
import org.telegram.ui.Components.AlertsCreator;
import org.telegram.ui.Components.EditTextBoldCursor;
import org.telegram.ui.Components.LayoutHelper;
import org.telegram.ui.Components.RecyclerListView;
import org.telegram.ui.Components.UItem;
import org.telegram.ui.Components.UniversalAdapter;
import org.telegram.ui.Components.UniversalFragment;

import java.util.ArrayList;
import java.util.function.Consumer;

public final class WegramTestingUpdatesActivity extends UniversalFragment {
    private static final String PREFS = "wegram_test_updates";
    private static final String FEED = "https_feed";
    private static final int CHECK = 1;
    private static final int CONFIGURE = 2;
    private static final int IMPORT = 3;
    private static final int INSTALL = 4;
    private static final int DOWNLOAD = 5;
    private static final int PICK_APK_REQUEST = 19746;
    private static final int INSTALL_APK_REQUEST = 19747;

    private final boolean publicBeta;
    private final Consumer<WegramPublicUpdateCheck.Result> publicCheckListener = this::onPublicCheckResult;
    private boolean checkWhenVisible;
    private boolean publicChecking;
    private WegramPublicUpdateCheck.Result publicResult;
    private boolean showInstallerFailure;
    private AlertDialog progress;
    private Operation operation;
    private Runnable pendingResult;
    private Verified prepared;
    private Verified installing;
    private boolean pickerOpen;

    public WegramTestingUpdatesActivity(int account) {
        this(account, false);
    }

    WegramTestingUpdatesActivity(int account, boolean publicBeta) {
        setCurrentAccount(account);
        this.publicBeta = publicBeta;
        checkWhenVisible = publicBeta;
    }

    @Override
    public boolean onFragmentCreate() {
        return isChannelEnabled(ApplicationLoader.applicationContext) && super.onFragmentCreate();
    }

    private boolean isChannelEnabled(Context context) {
        return publicBeta ? WegramTestUpdatePackage.isPublicBetaAvailable(context) : WegramDeveloperTools.isEnabled(context);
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
    protected CharSequence getTitle() {
        return text(publicBeta ? R.string.WgPublicUpdatesCheck : R.string.WgTestUpdatesTitle);
    }

    @Override
    protected void fillItems(ArrayList<UItem> items, UniversalAdapter adapter) {
        if (!isChannelEnabled(getContext())) {
            return;
        }
        items.add(WegramSettingsRows.action(CHECK, text(publicBeta ? R.string.WgPublicUpdatesCheck : R.string.WgTestUpdatesCheck), null)
                .setEnabled(!publicChecking));
        boolean hasTrailingShadow = false;
        if (publicBeta) {
            if (publicChecking) {
                items.add(UItem.asShadow(text(R.string.WgPublicUpdatesChecking)));
                hasTrailingShadow = true;
            } else if (publicResult != null) {
                Release release = publicResult.release();
                if (release != null) {
                    items.add(UItem.asShadow(text(R.string.WgPublicUpdatesAvailable)));
                    hasTrailingShadow = true;
                    if (prepared == null && installing == null) {
                        items.add(WegramSettingsRows.action(DOWNLOAD, text(R.string.WgTestUpdatesDownload),
                                format(R.string.WgTestUpdatesNamedBuild, release.versionName, release.versionCode)));
                        hasTrailingShadow = false;
                    }
                } else if (publicResult.problem() != Problem.CANCELLED) {
                    items.add(UItem.asShadow(text(error(publicResult.problem()))));
                    hasTrailingShadow = true;
                }
            }
        } else {
            items.add(WegramSettingsRows.action(CONFIGURE, text(R.string.WgTestUpdatesConfigure),
                    text(feed().isEmpty() ? R.string.WgTestUpdatesFeedUnset : R.string.WgTestUpdatesFeedSet)));
            items.add(WegramSettingsRows.action(IMPORT, text(R.string.WgTestUpdatesPick), text(R.string.WgTestUpdatesPickInfo)));
        }
        if (prepared != null && !publicChecking) {
            if (!hasTrailingShadow) {
                items.add(UItem.asShadow(null));
            }
            items.add(WegramSettingsRows.action(INSTALL, text(installTitle()), version(prepared)));
            hasTrailingShadow = false;
        }
        if (!hasTrailingShadow) {
            items.add(UItem.asShadow(null));
        }
    }

    @Override
    protected void onClick(UItem item, View view, int position, float x, float y) {
        if (!isForeground() || publicChecking || operation != null || pickerOpen || installing != null) {
            return;
        }
        switch (item.id) {
            case CHECK: {
                if (publicBeta) {
                    checkPublicUpdate();
                    break;
                }
                String address = feed();
                if (address.isEmpty()) {
                    configure();
                } else {
                    check((context, active) -> WegramTestUpdatePackage.check(context, address, active));
                }
                break;
            }
            case CONFIGURE:
                if (!publicBeta) {
                    configure();
                }
                break;
            case IMPORT:
                if (!publicBeta) {
                    pickApk();
                }
                break;
            case INSTALL:
                if (prepared != null) {
                    askToInstall(prepared);
                }
                break;
            case DOWNLOAD:
                if (publicBeta && publicResult != null && publicResult.release() != null) {
                    askToDownload(publicResult.release());
                }
                break;
        }
    }

    @Override
    protected boolean onLongClick(UItem item, View view, int position, float x, float y) {
        return false;
    }

    @Override
    public void onBecomeFullyVisible() {
        super.onBecomeFullyVisible();
        if (recoverExternalResult()) refresh();
        deliverPendingResult();
        if (checkWhenVisible) {
            checkPublicUpdate();
        }
        showInstallerFailureIfReady();
    }

    @Override
    public void onResume() {
        super.onResume();
        boolean recovered = recoverExternalResult();
        deliverPendingResult();
        if (publicBeta || recovered) {
            refresh();
        }
        showInstallerFailureIfReady();
    }

    @Override
    public boolean dismissDialogOnPause(Dialog dialog) {
        return dialog != progress && super.dismissDialogOnPause(dialog);
    }

    @Override
    public void onFragmentDestroy() {
        if (publicBeta) {
            WegramPublicUpdateCheck.removeListener(publicCheckListener);
        }
        cancelOperation();
        if (prepared != null) {
            prepared.discardUnused();
            prepared = null;
        }
        // The platform installer may still be reading its granted APK URI after this fragment closes.
        super.onFragmentDestroy();
    }

    @Override
    public void onActivityResultFragment(int requestCode, int resultCode, Intent data) {
        super.onActivityResultFragment(requestCode, resultCode, data);
        if (!publicBeta && requestCode == PICK_APK_REQUEST && pickerOpen) {
            pickerOpen = false;
            if (resultCode == Activity.RESULT_OK && data != null && data.getData() != null && getParentActivity() != null) {
                Uri source = data.getData();
                AndroidUtilities.runOnUIThread(() -> {
                    if (isForeground()) {
                        stage((context, active) -> WegramTestUpdatePackage.importFile(context, source, active));
                    }
                });
            }
        } else if (requestCode == INSTALL_APK_REQUEST && installing != null) {
            // Some OEMs dispatch a cancellation while their installer is still reading.
            if (resultCode != Activity.RESULT_OK && installing.file.isFile()) {
                prepared = installing;
            }
            installing = null;
            refresh();
            // Android's installer returns RESULT_FIRST_USER on failure and RESULT_CANCELED on dismiss.
            if (publicBeta && resultCode == Activity.RESULT_FIRST_USER) {
                showInstallerFailure = true;
                showInstallerFailureIfReady();
            }
        }
    }

    private void showInstallerFailureIfReady() {
        if (showInstallerFailure && isForeground()) {
            showInstallerFailure = false;
            message(R.string.WgPublicUpdatesInstallFailed);
        }
    }

    private String text(int resource) {
        return WegramUi.text(getContext(), resource);
    }

    private String feed() {
        return prefs().getString(FEED, "");
    }

    private SharedPreferences prefs() {
        return ApplicationLoader.applicationContext.getSharedPreferences(PREFS, Context.MODE_PRIVATE);
    }

    private boolean isForeground() {
        Activity activity = getParentActivity();
        return !isFinished && !isPaused() && activity != null && !activity.isFinishing() && !activity.isDestroyed()
                && getParentLayout() != null && getParentLayout().getLastFragment() == this
                && isChannelEnabled(activity);
    }

    private void refresh() {
        if (listView != null) {
            listView.adapter.update(false);
        }
    }

    private void configure() {
        Activity activity = getParentActivity();
        if (activity == null) {
            return;
        }
        Theme.ResourcesProvider resources = getResourceProvider();
        EditTextBoldCursor address = new EditTextBoldCursor(activity);
        address.setSingleLine(true);
        address.setTextSize(android.util.TypedValue.COMPLEX_UNIT_DIP, 16);
        address.setInputType(InputType.TYPE_CLASS_TEXT | InputType.TYPE_TEXT_VARIATION_URI);
        address.setBackground(Theme.createEditTextDrawable(activity,
                Theme.getColor(Theme.key_dialogInputField, resources),
                Theme.getColor(Theme.key_dialogInputFieldActivated, resources)));
        ThemeBind.textColor(address, Theme.key_dialogTextBlack, resources);
        ThemeBind.hintTextColor(address, Theme.key_dialogTextHint, resources);
        ThemeBind.cursorColor(address, Theme.key_dialogTextBlack, resources);
        address.setHint("https://");
        address.setText(feed());
        address.setSelection(address.length());
        LinearLayout content = new LinearLayout(activity);
        content.setPadding(AndroidUtilities.dp(22), 0, AndroidUtilities.dp(22), 0);
        content.addView(address, LayoutHelper.createLinear(LayoutHelper.MATCH_PARENT, LayoutHelper.WRAP_CONTENT));
        AlertDialog dialog = new AlertDialog.Builder(activity, getResourceProvider())
                .setTitle(text(R.string.WgTestUpdatesConfigure))
                .setMessage(text(R.string.WgTestUpdatesFeedHelp))
                .setView(content)
                .setPositiveButton(LocaleController.getString(R.string.Save), (unused, which) -> {
                    if (!isForeground()) {
                        return;
                    }
                    try {
                        String value = address.getText().toString().trim();
                        prefs().edit().putString(FEED, value.isEmpty() ? "" : WegramTestUpdatePackage.normalizeFeedUrl(value)).apply();
                        refresh();
                    } catch (Failure failure) {
                        message(error(failure.problem));
                    }
                })
                .setNegativeButton(LocaleController.getString(R.string.Cancel), null)
                .create();
        if (dialog.getWindow() != null) {
            dialog.getWindow().setSoftInputMode(android.view.WindowManager.LayoutParams.SOFT_INPUT_STATE_VISIBLE);
        }
        address.requestFocus();
        showDialog(dialog);
    }

    private void pickApk() {
        Intent picker = new Intent(Intent.ACTION_OPEN_DOCUMENT);
        picker.addCategory(Intent.CATEGORY_OPENABLE);
        picker.setType("*/*");
        picker.putExtra(Intent.EXTRA_MIME_TYPES, new String[] {
                WegramTestUpdatePackage.APK_MIME, "application/octet-stream", "application/zip"
        });
        try {
            pickerOpen = true;
            startActivityForResult(picker, PICK_APK_REQUEST);
        } catch (RuntimeException e) {
            pickerOpen = false;
            message(R.string.WgTestUpdatesPickerUnavailable);
        }
    }

    private void checkPublicUpdate() {
        if (publicChecking || !isForeground()) {
            return;
        }
        checkWhenVisible = false;
        publicChecking = true;
        publicResult = null;
        refresh();
        WegramPublicUpdateCheck.request(getParentActivity(), publicCheckListener);
    }

    private void onPublicCheckResult(WegramPublicUpdateCheck.Result result) {
        if (isFinished) {
            return;
        }
        publicChecking = false;
        publicResult = result;
        // A failed check leaves the last verified download available for retry.
        if (prepared != null && (result.problem() == Problem.NO_UPDATE
                || result.release() != null && !prepared.matchesPublicRelease(result.release()))) {
            prepared.discardUnused();
            prepared = null;
        }
        if (!isPaused()) {
            refresh();
        }
    }

    private void check(Job<Release> job) {
        perform(false, job, this::askToDownload);
    }

    private void askToDownload(Release release) {
        showDialog(new AlertDialog.Builder(getParentActivity(), getResourceProvider())
                .setTitle(text(publicBeta ? R.string.WgPublicUpdatesAvailable : R.string.WgTestUpdatesAvailable))
                .setMessage(publicBeta ? format(R.string.WgTestUpdatesNamedBuild, release.versionName, release.versionCode)
                        : format(R.string.WgTestUpdatesBuild, release.versionCode))
                .setPositiveButton(text(R.string.WgTestUpdatesDownload), (dialog, which) -> {
                    if (isForeground() && canInstall(getParentActivity())) {
                        stage((context, active) -> WegramTestUpdatePackage.download(context, release, active));
                    }
                })
                .setNegativeButton(LocaleController.getString(R.string.Cancel), null)
                .create());
    }

    private void stage(Job<Verified> job) {
        perform(true, job, result -> {
            if (prepared != null) {
                prepared.discardUnused();
            }
            prepared = result;
            refresh();
            askToInstall(result);
        });
    }

    private String version(Verified candidate) {
        return candidate.versionName == null || candidate.versionName.length() > 64
                ? format(R.string.WgTestUpdatesBuild, candidate.versionCode)
                : format(R.string.WgTestUpdatesNamedBuild, candidate.versionName, candidate.versionCode);
    }

    private String format(int resource, Object... args) {
        return LocaleController.formatStringSimple(text(resource), args);
    }

    private int installTitle() {
        return publicBeta ? R.string.WgPublicUpdatesInstall : R.string.WgTestUpdatesInstall;
    }

    private boolean canInstall(Activity activity) {
        try {
            if (Build.VERSION.SDK_INT < 26 || activity.getPackageManager().canRequestPackageInstalls()) return true;
            showDialog(AlertsCreator.createApkRestrictedDialog(activity, getResourceProvider()));
        } catch (RuntimeException unavailable) {
            installerUnavailable();
        }
        return false;
    }

    private void installerUnavailable() {
        message(publicBeta ? R.string.WgPublicUpdatesInstallerUnavailable : R.string.WgTestUpdatesInstallerUnavailable);
    }

    private void askToInstall(Verified candidate) {
        if (!isForeground() || prepared != candidate) {
            return;
        }
        showDialog(new AlertDialog.Builder(getParentActivity(), getResourceProvider())
                .setTitle(text(installTitle()))
                .setMessage(version(candidate) + "\n\n" + text(R.string.WgTestUpdatesInstallInfo))
                .setPositiveButton(text(R.string.WgTestUpdatesInstallButton), (dialog, which) -> launchInstaller(candidate))
                .setNegativeButton(LocaleController.getString(R.string.Cancel), null)
                .create());
    }

    @SuppressWarnings("deprecation")
    private void launchInstaller(Verified candidate) {
        if (!isForeground() || prepared != candidate) {
            return;
        }
        Activity activity = getParentActivity();
        try {
            if (!candidate.file.isFile()) {
                prepared = null;
                refresh();
                message(error(Problem.IO));
                return;
            }
            if (candidate.versionCode <= WegramTestUpdatePackage.installedVersion(activity)) {
                prepared.discardUnused();
                prepared = null;
                refresh();
                message(error(Problem.VERSION));
                return;
            }
        } catch (Failure failure) {
            message(error(failure.problem));
            return;
        } catch (RuntimeException unavailable) {
            installerUnavailable();
            return;
        }
        if (!canInstall(activity)) return;
        try {
            Uri source = WegramTestUpdatePackage.installerUri(activity, candidate.file);
            candidate.file.setLastModified(System.currentTimeMillis());
            if (tryInstaller(activity, source, Intent.ACTION_INSTALL_PACKAGE)
                    || tryInstaller(activity, source, Intent.ACTION_VIEW)) {
                candidate.markHandedToInstaller();
                installing = candidate;
                prepared = null;
                refresh();
                return;
            }
        } catch (RuntimeException ignored) {
        }
        installerUnavailable();
    }

    private static boolean tryInstaller(Activity activity, Uri source, String action) {
        PackageManager pm = activity.getPackageManager();
        Intent install = new Intent(action).setDataAndType(source, WegramTestUpdatePackage.APK_MIME);
        install.setClipData(ClipData.newRawUri("Wegram update", source));
        install.addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION);
        install.putExtra(Intent.EXTRA_RETURN_RESULT, true);
        java.util.List<ResolveInfo> matches;
        try {
            matches = pm.queryIntentActivities(install, PackageManager.MATCH_DEFAULT_ONLY);
        } catch (RuntimeException unavailable) {
            return false;
        }
        if (matches == null) return false;
        for (ResolveInfo match : matches) {
            if (match == null || match.activityInfo == null) continue;
            android.content.pm.ActivityInfo info = match.activityInfo;
            ApplicationInfo app = info.applicationInfo;
            if (!info.exported || !info.enabled || app == null || !app.enabled
                    || (app.flags & (ApplicationInfo.FLAG_SYSTEM | ApplicationInfo.FLAG_UPDATED_SYSTEM_APP)) == 0) continue;
            try {
                if (info.permission != null && !info.permission.isEmpty()
                        && activity.checkSelfPermission(info.permission) != PackageManager.PERMISSION_GRANTED) continue;
                // A generic VIEW handler could be an archive browser. Only trust an OS installer.
                if (Intent.ACTION_VIEW.equals(action) && pm.checkPermission(android.Manifest.permission.INSTALL_PACKAGES,
                        info.packageName) != PackageManager.PERMISSION_GRANTED) continue;
                install.setComponent(new ComponentName(info.packageName, info.name));
                activity.startActivityForResult(install, INSTALL_APK_REQUEST);
                return true;
            } catch (RuntimeException unavailable) {
                // Continue to the next explicit system component.
            }
        }
        return false;
    }

    private interface Job<T> {
        T run(Context context, Operation operation) throws Failure;
    }

    private interface Result<T> {
        void accept(T value);
    }

    private <T> void perform(boolean apk, Job<T> job, Result<T> receive) {
        Activity activity = getParentActivity();
        if (activity == null || !isChannelEnabled(activity) || operation != null) {
            return;
        }
        Context app = activity.getApplicationContext();
        Operation active = new Operation(apk);
        operation = active;
        progress = new AlertDialog.Builder(activity, getResourceProvider())
                .setMessage(text(apk ? R.string.WgTestUpdatesPreparing
                        : publicBeta ? R.string.WgPublicUpdatesChecking : R.string.WgTestUpdatesChecking))
                .setNegativeButton(LocaleController.getString(R.string.Cancel), (dialog, which) -> cancelOperation())
                .create();
        if (showDialog(progress, true, dialog -> {
            if (operation == active) cancelOperation();
        }) == null) {
            cancelOperation();
            return;
        }
        // BaseFragment.showDialog sets this to true as part of showing the dialog.
        progress.setCanceledOnTouchOutside(false);
        new Thread(() -> {
            try {
                T value = job.run(app, active);
                AndroidUtilities.runOnUIThread(() -> finishOperation(active, value, () -> receive.accept(value)));
            } catch (Failure failure) {
                AndroidUtilities.runOnUIThread(() -> finishOperation(active, null, () -> {
                    if (failure.problem == Problem.STORAGE) {
                        showDialog(new AlertDialog.Builder(getParentActivity(), getResourceProvider())
                                .setMessage(LocaleController.getString(R.string.LowDiskSpaceMessage2))
                                .setPositiveButton(LocaleController.getString(R.string.OK), null).create());
                    } else if (failure.problem != Problem.CANCELLED) message(error(failure.problem));
                }));
            } catch (RuntimeException unavailable) {
                AndroidUtilities.runOnUIThread(() -> finishOperation(active, null, () -> message(error(Problem.IO))));
            }
        }, "WegramTestUpdate").start();
    }

    private boolean recoverExternalResult() {
        // LaunchActivity forwards activity results to the top fragment only. If another
        // page received ours, allow a retry without deleting or opening the APK.
        if (!isForeground() || (!pickerOpen && installing == null)) return false;
        pickerOpen = false;
        if (installing != null) {
            if (installing.file.isFile()) prepared = installing;
            installing = null;
        }
        return true;
    }

    private void deliverPendingResult() {
        if (pendingResult != null && isForeground()) {
            Runnable pending = pendingResult;
            pendingResult = null;
            pending.run();
        }
    }

    private void finishOperation(Operation active, Object value, Runnable receive) {
        if (operation != active || isFinished) {
            if (value instanceof Verified verified) verified.discardUnused();
            return;
        }
        if (!isForeground()) {
            pendingResult = () -> finishOperation(active, value, receive);
            return;
        }
        operation = null;
        if (progress != null) {
            progress.dismiss();
            progress = null;
        }
        receive.run();
    }

    private void cancelOperation() {
        Operation active = operation;
        operation = null;
        if (active != null) {
            active.cancel();
        }
        if (pendingResult != null) {
            Runnable pending = pendingResult;
            pendingResult = null;
            pending.run(); // operation is null: discard only the unshared APK.
        }
        if (progress != null) {
            progress.dismiss();
            progress = null;
        }
    }

    private void message(int text) {
        if (isForeground()) {
            showDialog(new AlertDialog.Builder(getParentActivity(), getResourceProvider())
                    .setTitle(getTitle())
                    .setMessage(text(text))
                    .setPositiveButton(LocaleController.getString(R.string.OK), null)
                    .create());
        }
    }

    private int error(Problem problem) {
        if (publicBeta) {
            switch (problem) {
                case FEED: return R.string.WgPublicUpdatesFeedInvalid;
                case TOO_LARGE: return R.string.WgPublicUpdatesTooLarge;
                case CHECKSUM: return R.string.WgPublicUpdatesChecksum;
                case PACKAGE: return R.string.WgPublicUpdatesWrongPackage;
                case SIGNATURE: return R.string.WgPublicUpdatesSigner;
                case VERSION: return R.string.WgPublicUpdatesVersion;
                case NO_UPDATE: return R.string.WgPublicUpdatesNoUpdate;
                case INCOMPATIBLE_DEVICE: return R.string.WgPublicUpdatesUnsupportedAbi;
                default: return R.string.WgPublicUpdatesIo;
            }
        }
        switch (problem) {
            case FEED: return R.string.WgTestUpdatesFeedInvalid;
            case TOO_LARGE: return R.string.WgTestUpdatesTooLarge;
            case CHECKSUM: return R.string.WgTestUpdatesChecksum;
            case PACKAGE: return R.string.WgTestUpdatesWrongPackage;
            case SIGNATURE: return R.string.WgTestUpdatesSigner;
            case VERSION: return R.string.WgTestUpdatesVersion;
            case NO_UPDATE: return R.string.WgTestUpdatesNoUpdate;
            default: return R.string.WgTestUpdatesIo;
        }
    }
}
