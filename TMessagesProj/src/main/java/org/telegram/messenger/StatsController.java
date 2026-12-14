/*
 * This is the source code of Telegram for Android v. 5.x.x.
 * It is licensed under GNU GPL v. 2 or later.
 * You should have received a copy of the license in this archive (see LICENSE).
 *
 * Copyright Nikolai Kudashov, 2013-2018.
 */

package org.telegram.messenger;

import android.content.SharedPreferences;

public class StatsController extends BaseController {

    public static final int TYPE_MOBILE = 0;
    public static final int TYPE_WIFI = 1;
    public static final int TYPE_ROAMING = 2;

    public static final int TYPE_CALLS = 0;
    public static final int TYPE_MESSAGES = 1;
    public static final int TYPE_VIDEOS = 2;
    public static final int TYPE_AUDIOS = 3;
    public static final int TYPE_PHOTOS = 4;
    public static final int TYPE_FILES = 5;
    public static final int TYPE_TOTAL = 6;
    public static final int TYPE_MUSIC = 7;
    private static final int OLD_TYPES_COUNT = 7;
    private static final int TYPES_COUNT = 8;


    private long lastInternalStatsSaveTime;
    private long[][] sentBytes = new long[3][TYPES_COUNT];
    private long[][] receivedBytes = new long[3][TYPES_COUNT];
    private int[][] sentItems = new int[3][TYPES_COUNT];
    private int[][] receivedItems = new int[3][TYPES_COUNT];
    private long[] resetStatsDate = new long[3];
    private int[] callsTotalTime = new int[3];
    private final SharedPreferences counters;
    private static DispatchQueue2 statsSaveQueue = new DispatchQueue2("statsSaveQueue");

    private final ThreadLocal<Long> lastStatsSaveTime = new ThreadLocal<Long>() {
        @Override
        protected Long initialValue() {
            return System.currentTimeMillis() - 1000;
        }
    };

    private final Runnable saveRunnable = new Runnable() {
        @Override
        public void run() {
            if (!login.isCurrent()) return;
            long newTime = System.currentTimeMillis();
            if (Math.abs(newTime - lastInternalStatsSaveTime) < 2000) return;
            lastInternalStatsSaveTime = newTime;
            SharedPreferences.Editor edit = counters.edit();
            for (int a = 0; a < 3; a++) {
                edit.putInt("callsTotalTime" + a, callsTotalTime[a]);
                edit.putLong("resetStatsDate" + a, resetStatsDate[a]);
                for (int b = 0; b < TYPES_COUNT; b++) {
                    edit.putLong("sentBytes" + a + "_" + b, sentBytes[a][b]);
                    edit.putLong("receivedBytes" + a + "_" + b, receivedBytes[a][b]);
                    edit.putInt("sentItems" + a + "_" + b, sentItems[a][b]);
                    edit.putInt("receivedItems" + a + "_" + b, receivedItems[a][b]);
                }
            }
            getUserConfig().runForLocalDataSession(login.owner(), login.generation(), () -> {
                edit.apply();
                return true;
            });
        }
    };

    private static volatile StatsController[] Instance = new StatsController[UserConfig.MAX_ACCOUNT_COUNT];

    private final LocalAccountSession login;

    public static void retire(int account) {
        synchronized (StatsController.class) {
            Instance[account] = null;
        }
    }

    public static StatsController getInstance(int num) {
        LocalAccountSession current = LocalAccountSession.capture(num);
        StatsController localInstance = Instance[num];
        if (localInstance == null || !localInstance.login.equals(current)) {
            synchronized (StatsController.class) {
                localInstance = Instance[num];
                if (localInstance == null || !localInstance.login.equals(current)) {
                    Instance[num] = localInstance = new StatsController(num);
                }
            }
        }
        return localInstance;
    }

    private StatsController(int account) {
        super(account);
        login = LocalAccountSession.capture(account);
        // Neither stats2.dat nor the old stats preferences identify the account that produced them.
        counters = NativeAccountCache.get(account).preferences("traffic");
        if (login.isCurrent()) {
            SharedPreferences sharedPreferences = counters;
            boolean save = false;
            for (int a = 0; a < 3; a++) {
                callsTotalTime[a] = sharedPreferences.getInt("callsTotalTime" + a, 0);
                resetStatsDate[a] = sharedPreferences.getLong("resetStatsDate" + a, 0);
                for (int b = 0; b < TYPES_COUNT; b++) {
                    sentBytes[a][b] = sharedPreferences.getLong("sentBytes" + a + "_" + b, 0);
                    receivedBytes[a][b] = sharedPreferences.getLong("receivedBytes" + a + "_" + b, 0);
                    sentItems[a][b] = sharedPreferences.getInt("sentItems" + a + "_" + b, 0);
                    receivedItems[a][b] = sharedPreferences.getInt("receivedItems" + a + "_" + b, 0);
                }
                if (resetStatsDate[a] == 0) {
                    save = true;
                    resetStatsDate[a] = System.currentTimeMillis();
                }
            }
            if (save) {
                saveStats();
            }
        }
    }

    public void incrementReceivedItemsCount(int networkType, int dataType, int value) {
        receivedItems[networkType][dataType] += value;
        saveStats();
    }

    public void incrementSentItemsCount(int networkType, int dataType, int value) {
        sentItems[networkType][dataType] += value;
        saveStats();
    }

    public void incrementReceivedBytesCount(int networkType, int dataType, long value) {
        receivedBytes[networkType][dataType] += value;
        saveStats();
    }

    public void incrementSentBytesCount(int networkType, int dataType, long value) {
        sentBytes[networkType][dataType] += value;
        saveStats();
    }

    public void incrementTotalCallsTime(int networkType, int value) {
        callsTotalTime[networkType] += value;
        saveStats();
    }

    public int getRecivedItemsCount(int networkType, int dataType) {
        return receivedItems[networkType][dataType];
    }

    public int getSentItemsCount(int networkType, int dataType) {
        return sentItems[networkType][dataType];
    }

    public long getSentBytesCount(int networkType, int dataType) {
        if (dataType == TYPE_MESSAGES) {
            return sentBytes[networkType][TYPE_TOTAL] - sentBytes[networkType][TYPE_FILES] - sentBytes[networkType][TYPE_AUDIOS] - sentBytes[networkType][TYPE_VIDEOS] - sentBytes[networkType][TYPE_PHOTOS] - sentBytes[networkType][TYPE_MUSIC];
        }
        return sentBytes[networkType][dataType];
    }

    public long getReceivedBytesCount(int networkType, int dataType) {
        if (dataType == TYPE_MESSAGES) {
            return receivedBytes[networkType][TYPE_TOTAL] - receivedBytes[networkType][TYPE_FILES] - receivedBytes[networkType][TYPE_AUDIOS] - receivedBytes[networkType][TYPE_VIDEOS] - receivedBytes[networkType][TYPE_PHOTOS] - receivedBytes[networkType][TYPE_MUSIC];
        }
        return receivedBytes[networkType][dataType];
    }

    public int getCallsTotalTime(int networkType) {
        return callsTotalTime[networkType];
    }

    public long getResetStatsDate(int networkType) {
        return resetStatsDate[networkType];
    }

    public void resetStats(int networkType) {
        resetStatsDate[networkType] = System.currentTimeMillis();
        for (int a = 0; a < TYPES_COUNT; a++) {
            sentBytes[networkType][a] = 0;
            receivedBytes[networkType][a] = 0;
            sentItems[networkType][a] = 0;
            receivedItems[networkType][a] = 0;
        }
        callsTotalTime[networkType] = 0;
        saveStats();
    }

    private void saveStats() {
        long newTime = System.currentTimeMillis();
        if (Math.abs(newTime - lastStatsSaveTime.get()) >= 2000) {
            lastStatsSaveTime.set(newTime);
            statsSaveQueue.cancelRunnable(saveRunnable);
            statsSaveQueue.postRunnable(saveRunnable);
        }
    }
}
