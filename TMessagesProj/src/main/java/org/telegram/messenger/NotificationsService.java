/*
 * This is the source code of Telegram for Android v. 1.3.x.
 * It is licensed under GNU GPL v. 2 or later.
 * You should have received a copy of the license in this archive (see LICENSE).
 *
 * Copyright Nikolai Kudashov, 2013-2018.
 */

package org.telegram.messenger;

import android.app.Notification;
import android.app.NotificationChannel;
import android.app.NotificationManager;
import android.app.PendingIntent;
import android.app.Service;
import android.content.Intent;
import android.content.pm.ServiceInfo;
import android.os.Build;
import android.os.IBinder;

import androidx.core.app.NotificationCompat;

import org.telegram.tgnet.ConnectionsManager;
import org.telegram.ui.LaunchActivity;

public class NotificationsService extends Service {

    // Separate from account message tags and all existing media/upload/location IDs.
    private static final int NOTIFICATION_ID = 0x57474247;
    private static final String CHANNEL_ID = "wegram_background_connection_v1";
    private boolean foregroundStarted;

    @Override
    public void onCreate() {
        super.onCreate();
        // Meet startForegroundService's deadline before loading accounts/native state.
        try {
            Notification notification = buildNotification();
            if (Build.VERSION.SDK_INT >= 34) {
                startForeground(NOTIFICATION_ID, notification, ServiceInfo.FOREGROUND_SERVICE_TYPE_SPECIAL_USE);
            } else {
                startForeground(NOTIFICATION_ID, notification);
            }
            foregroundStarted = true;
        } catch (RuntimeException e) {
            FileLog.e("Unable to show background connection service", e);
            stopSelf();
            return;
        }
        if (BackgroundConnectionPolicy.shouldRunService()) {
            ApplicationLoader.postInitApplication();
        }
    }

    private Notification buildNotification() {
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.O) {
            NotificationChannel channel = new NotificationChannel(CHANNEL_ID,
                    getString(R.string.WegramBackgroundConnectionChannel), NotificationManager.IMPORTANCE_LOW);
            channel.setDescription(getString(R.string.WegramBackgroundConnectionDescription));
            channel.setSound(null, null);
            channel.enableVibration(false);
            channel.enableLights(false);
            channel.setShowBadge(false);
            ((NotificationManager) getSystemService(NOTIFICATION_SERVICE)).createNotificationChannel(channel);
        }
        Intent openApp = new Intent(this, LaunchActivity.class);
        openApp.setAction(Intent.ACTION_MAIN);
        openApp.addCategory(Intent.CATEGORY_LAUNCHER);
        openApp.addFlags(Intent.FLAG_ACTIVITY_NEW_TASK | Intent.FLAG_ACTIVITY_CLEAR_TOP);
        int pendingIntentFlags = PendingIntent.FLAG_UPDATE_CURRENT;
        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) {
            pendingIntentFlags |= PendingIntent.FLAG_IMMUTABLE;
        }
        PendingIntent contentIntent = PendingIntent.getActivity(this, NOTIFICATION_ID, openApp, pendingIntentFlags);
        return new NotificationCompat.Builder(this, CHANNEL_ID)
                .setSmallIcon(R.drawable.notification)
                .setContentTitle(getString(R.string.WegramBackgroundConnectionTitle))
                .setContentText(getString(R.string.WegramBackgroundConnectionText))
                .setContentIntent(contentIntent)
                .setCategory(NotificationCompat.CATEGORY_SERVICE)
                .setPriority(NotificationCompat.PRIORITY_LOW)
                .setVisibility(NotificationCompat.VISIBILITY_PUBLIC)
                .setOngoing(true)
                .setOnlyAlertOnce(true)
                .setShowWhen(false)
                .setDefaults(0)
                .setSound(null)
                .setVibrate(new long[0])
                .build();
    }

    @Override
    public int onStartCommand(Intent intent, int flags, int startId) {
        if (!foregroundStarted || !BackgroundConnectionPolicy.shouldRunService()) {
            stopForegroundNotification();
            stopSelf();
            return START_NOT_STICKY;
        }
        // postInitApplication is guarded against re-entry, including system restarts.
        ApplicationLoader.postInitApplication();
        for (int account = 0; account < UserConfig.MAX_ACCOUNT_COUNT; account++) {
            if (UserConfig.getInstance(account).isClientActivated()) {
                ConnectionsManager.getInstance(account).setPushConnectionEnabled(
                        BackgroundConnectionPolicy.isConnectionEnabled(account));
            }
        }
        // Android may recreate the service; no broadcast/alarm restart loop is used.
        return START_STICKY;
    }

    private void stopForegroundNotification() {
        if (foregroundStarted) {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.N) {
                stopForeground(STOP_FOREGROUND_REMOVE);
            } else {
                stopForeground(true);
            }
            foregroundStarted = false;
        }
    }

    @Override
    public IBinder onBind(Intent intent) {
        return null;
    }

    @Override
    public void onDestroy() {
        stopForegroundNotification();
        // Connection preferences are independent of keeping this process foreground.
        super.onDestroy();
    }
}
