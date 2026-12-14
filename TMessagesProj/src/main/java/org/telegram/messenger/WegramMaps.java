/* SPDX-License-Identifier: GPL-2.0-or-later */
package org.telegram.messenger;

import android.app.Activity;
import android.content.Context;
import android.content.Intent;
import android.net.Uri;
import android.widget.Toast;

import org.telegram.tgnet.TLRPC;
import org.telegram.ui.ActionBar.AlertDialog;
import org.telegram.ui.ActionBar.BaseFragment;
import org.telegram.ui.LaunchActivity;
import org.telegram.utils.localization.WegramStrings;

/** Website builds without a Maps key never initialize the embedded Google map. */
public final class WegramMaps {
    private WegramMaps() {}

    public static boolean canPick(Context context) {
        if (!BuildConfig.WEGRAM_EXTERNAL_MAPS) return true;
        showNotice(context, R.string.WgMapPickerUnavailable);
        return false;
    }

    private static void showNotice(Context context, int id) {
        Context app = ApplicationLoader.applicationContext;
        Toast.makeText(app, WegramStrings.getString(context, id), Toast.LENGTH_LONG).show();
    }

    public static boolean handleExternally(TLRPC.GeoPoint point) {
        if (!BuildConfig.WEGRAM_EXTERNAL_MAPS) return false;
        BaseFragment host = LaunchActivity.getSafeLastFragment();
        Activity activity = host != null ? host.getParentActivity() : LaunchActivity.instance;
        if (activity == null || activity.isFinishing() || activity.isDestroyed()) return true;
        if (point == null || point instanceof TLRPC.TL_geoPointEmpty
                || !(Math.abs(point.lat) <= 90 && Math.abs(point._long) <= 180)) {
            showNotice(activity, R.string.WgMapPickerUnavailable);
            return true;
        }
        String coordinates = point.lat + "," + point._long;
        new AlertDialog.Builder(activity)
                .setTitle(LocaleController.getString(R.string.OpenInMaps))
                .setMessage(WegramStrings.getString(activity, R.string.WgMapOpenExternal))
                .setPositiveButton(LocaleController.getString(R.string.OpenInMaps), (dialog, which) -> {
                    if (activity.isFinishing() || activity.isDestroyed()) return;
                    try {
                        activity.startActivity(new Intent(Intent.ACTION_VIEW, Uri.parse("geo:" + coordinates + "?q=" + coordinates)));
                    } catch (android.content.ActivityNotFoundException | SecurityException unavailable) {
                        showNotice(activity, R.string.WgMapNoHandler);
                    }
                })
                .setNegativeButton(LocaleController.getString(R.string.Cancel), null)
                .show();
        return true;
    }
}
