/*
 * This is the source code of Telegram for Android v. 5.x.x.
 * It is licensed under GNU GPL v. 2 or later.
 * You should have received a copy of the license in this archive (see LICENSE).
 *
 * Copyright Nikolai Kudashov, 2013-2018.
 */

package org.telegram.messenger;

import android.appwidget.AppWidgetManager;
import android.content.BroadcastReceiver;
import android.content.ComponentName;
import android.content.Context;
import android.content.Intent;

import org.telegram.ui.LauncherIconController;

public class AppStartReceiver extends BroadcastReceiver {

    @Override
    public void onReceive(Context context, Intent intent) {
        if (intent == null) {
            return;
        }
        if (Intent.ACTION_MY_PACKAGE_REPLACED.equals(intent.getAction())) {
            LauncherIconController.tryFixLauncherIconIfNeeded(context);
            ApplicationLoader.onBackgroundServiceStartOpportunity();
            // Existing RemoteViews can retain the old, unscoped click template across an upgrade.
            refreshWidgetClicks(context, ChatsWidgetProvider.class);
            refreshWidgetClicks(context, ContactsWidgetProvider.class);
        } else if (Intent.ACTION_BOOT_COMPLETED.equals(intent.getAction())) {
            AndroidUtilities.runOnUIThread(() -> {
                SharedConfig.loadConfig();
                if (SharedConfig.passcodeHash.length() > 0) {
                    SharedConfig.appLocked = true;
                    SharedConfig.saveConfig();
                }
                ApplicationLoader.onBackgroundServiceStartOpportunity();
            });
        }
    }

    private static void refreshWidgetClicks(Context context, Class<? extends BroadcastReceiver> provider) {
        AppWidgetManager widgets = AppWidgetManager.getInstance(context);
        if (widgets == null) {
            return;
        }
        int[] ids = widgets.getAppWidgetIds(new ComponentName(context, provider));
        if (ids.length != 0) {
            Intent refresh = new Intent(context, provider).setAction(AppWidgetManager.ACTION_APPWIDGET_UPDATE);
            refresh.putExtra(AppWidgetManager.EXTRA_APPWIDGET_IDS, ids);
            context.sendBroadcast(refresh);
        }
    }
}
