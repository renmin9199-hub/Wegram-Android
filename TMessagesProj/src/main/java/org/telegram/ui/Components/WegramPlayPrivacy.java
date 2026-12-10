package org.telegram.ui.Components;

import android.app.Activity;
import android.text.TextUtils;

import org.telegram.messenger.BuildConfig;
import org.telegram.messenger.LocaleController;
import org.telegram.messenger.R;
import org.telegram.ui.ActionBar.AlertDialog;
import org.telegram.ui.ActionBar.Theme;
import org.telegram.utils.localization.WegramStrings;

public final class WegramPlayPrivacy {
    private WegramPlayPrivacy() {
    }

    public static AlertDialog contactSyncDisclosure(Activity activity, Theme.ResourcesProvider resourcesProvider, Runnable onConsent) {
        return disclosure(activity, resourcesProvider, R.string.WgPlayContactSyncTitle, R.string.WgPlayContactSyncDisclosure, onConsent);
    }

    public static AlertDialog locationDisclosure(Activity activity, Theme.ResourcesProvider resourcesProvider, boolean includePhotoLocation, Runnable onConsent) {
        return disclosure(activity, resourcesProvider, R.string.WgPlayLocationTitle,
                includePhotoLocation ? R.string.WgPlayLocationAndPhotoDisclosure : R.string.WgPlayLocationDisclosure, onConsent);
    }

    public static CharSequence withLiveLocationDisclosure(Activity activity, CharSequence text) {
        if (!BuildConfig.WEGRAM_PLAY_RELEASE) {
            return text;
        }
        return TextUtils.concat(text, "\n\n", WegramStrings.getString(activity, R.string.WgPlayLiveLocationDisclosure));
    }

    public static AlertDialog disclosure(Activity activity, Theme.ResourcesProvider resourcesProvider, int title, int message, Runnable onConsent) {
        return new AlertDialog.Builder(activity, resourcesProvider)
                .setTitle(WegramStrings.getString(activity, title))
                .setMessage(WegramStrings.getString(activity, message))
                .setNegativeButton(LocaleController.getString(R.string.ContactsPermissionAlertNotNow), null)
                .setPositiveButton(LocaleController.getString(R.string.ContactsPermissionAlertContinue), (dialog, which) -> {
                    if (!activity.isFinishing() && !activity.isDestroyed()) {
                        onConsent.run();
                    }
                })
                .create();
    }
}
