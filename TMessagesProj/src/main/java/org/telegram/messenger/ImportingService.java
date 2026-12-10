/*
 * This is the source code of Telegram for Android v. 5.x.x.
 * It is licensed under GNU GPL v. 2 or later.
 * You should have received a copy of the license in this archive (see LICENSE).
 *
 * Copyright Nikolai Kudashov, 2013-2018.
 */

package org.telegram.messenger;

import android.app.Service;
import android.content.Intent;
import android.os.IBinder;

import androidx.core.app.NotificationCompat;
import androidx.core.app.NotificationManagerCompat;

public class ImportingService extends Service implements NotificationCenter.NotificationCenterDelegate {

    private NotificationCompat.Builder builder;
    private int observedAccounts;

    public IBinder onBind(Intent arg2) {
        return null;
    }

    public void onDestroy() {
        super.onDestroy();
        try {
            stopForeground(true);
        } catch (Throwable ignore) {

        }
        NotificationManagerCompat.from(ApplicationLoader.applicationContext).cancel(5);
        for (int mask = observedAccounts; mask != 0; mask &= mask - 1) {
            NotificationCenter center = NotificationCenter.getInstance(Integer.numberOfTrailingZeros(mask));
            center.removeObserver(this, NotificationCenter.historyImportProgressChanged);
            center.removeObserver(this, NotificationCenter.stickersImportProgressChanged);
        }
        if (BuildVars.LOGS_ENABLED) {
            FileLog.d("destroy import service");
        }
    }

    @Override
    public void didReceivedNotification(int id, int account, Object... args) {
        if (id == NotificationCenter.historyImportProgressChanged || id == NotificationCenter.stickersImportProgressChanged) {
            if ((getImportingAccounts(false) | getImportingAccounts(true)) == 0) {
                stopSelf();
            }
        }
    }

    private static int getImportingAccounts(boolean history) {
        int result = 0;
        for (int account : UserConfig.getActivatedAccounts()) {
            SendMessagesHelper helper = SendMessagesHelper.getInstanceIfCreated(account);
            if (helper != null && (history ? helper.isImportingHistory() : helper.isImportingStickers())) {
                result |= 1 << account;
            }
        }
        return result;
    }

    public int onStartCommand(Intent intent, int flags, int startId) {
        final int history = getImportingAccounts(true);
        final int importing = history | getImportingAccounts(false);
        if (importing == 0) {
            stopSelf();
            return Service.START_NOT_STICKY;
        }
        for (int mask = importing & ~observedAccounts; mask != 0; mask &= mask - 1) {
            NotificationCenter center = NotificationCenter.getInstance(Integer.numberOfTrailingZeros(mask));
            center.addObserver(this, NotificationCenter.historyImportProgressChanged);
            center.addObserver(this, NotificationCenter.stickersImportProgressChanged);
        }
        observedAccounts |= importing;
        if (BuildVars.LOGS_ENABLED) {
            FileLog.d("start import service");
        }
        if (builder == null) {
            NotificationsController.checkOtherNotificationsChannel();
            builder = new NotificationCompat.Builder(ApplicationLoader.applicationContext);
            builder.setSmallIcon(android.R.drawable.stat_sys_upload);
            builder.setWhen(System.currentTimeMillis());
            builder.setChannelId(NotificationsController.OTHER_NOTIFICATIONS_CHANNEL);
            builder.setContentTitle(LocaleController.getString(R.string.AppName));
            if (history != 0) {
                builder.setTicker(LocaleController.getString(R.string.ImporImportingService));
                builder.setContentText(LocaleController.getString(R.string.ImporImportingService));
            } else {
                builder.setTicker(LocaleController.getString(R.string.ImporImportingStickersService));
                builder.setContentText(LocaleController.getString(R.string.ImporImportingStickersService));
            }
        }
        builder.setProgress(100, 0, true);
        try {
            startForeground(5, builder.build());
        } catch (Throwable e) {
            // ForegroundServiceStartNotAllowedException, e.g. when the dataSync time limit is exhausted
            FileLog.e(e);
        }
        NotificationManagerCompat.from(ApplicationLoader.applicationContext).notify(5, builder.build());
        return Service.START_NOT_STICKY;
    }

    @Override
    public void onTimeout(int startId, int fgsType) {
        // dataSync time limit is exhausted (6 hours a day in background since Android 15), the service must stop now
        FileLog.d("ImportingService timeout, type = " + fgsType);
        try {
            stopForeground(true);
        } catch (Throwable ignore) {}
        stopSelf();
    }
}
