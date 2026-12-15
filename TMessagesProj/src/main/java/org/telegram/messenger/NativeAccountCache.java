package org.telegram.messenger;

import android.content.Context;
import android.content.SharedPreferences;
import android.os.Build;

import java.nio.charset.StandardCharsets;
import java.util.ArrayList;
import java.util.LinkedHashSet;
import java.util.UUID;

/** App-private, disposable per-login state. A new login never opens the retired login's files. */
public final class NativeAccountCache {
    private static final NativeAccountCache[] instances = new NativeAccountCache[UserConfig.MAX_ACCOUNT_COUNT];
    private static final Object[] slotLocks = new Object[UserConfig.MAX_ACCOUNT_COUNT];
    static {
        for (int i = 0; i < slotLocks.length; i++) slotLocks[i] = new Object();
    }
    private final LocalAccountSession login;
    private final String suffix;
    private volatile boolean retired;
    static final int MAX_PROGRESS = 256;
    private final LinkedHashSet<String> positionOrder = new LinkedHashSet<>();
    private boolean positionsLoaded;
    private String latestPosition;

    private NativeAccountCache(LocalAccountSession login) {
        this.login = login;
        // The login identifier survives process death, but rotates on logout and account replacement.
        String id = login.isCurrent() ? UserConfig.getInstance(login.account()).getNotificationSessionId()
                : UUID.randomUUID().toString();
        suffix = UUID.nameUUIDFromBytes((login.owner() + ":" + id).getBytes(StandardCharsets.UTF_8)).toString();
    }

    public static NativeAccountCache get(int account) {
        // Progress writes can hold UserConfig's session lock. Never acquire it under a slot lock.
        for (;;) {
            LocalAccountSession login = LocalAccountSession.capture(account);
            if (account < 0 || account >= instances.length) return new NativeAccountCache(login);
            NativeAccountCache previous;
            synchronized (slotLocks[account]) {
                previous = instances[account];
                if (previous != null && previous.belongsTo(login)) return previous;
            }
            NativeAccountCache cache = new NativeAccountCache(login);
            if (!login.equals(LocalAccountSession.capture(account))) continue;
            synchronized (slotLocks[account]) {
                if (previous != instances[account]) continue;
                if (previous != null) previous.retired = true;
                return instances[account] = cache;
            }
        }
    }

    public static SharedPreferences ownerSettings(int account) {
        NativeAccountCache cache = get(account);
        if (!cache.current()) return cache.preferences("inactive");
        SharedPreferences settings = WegramLocal.settings("native_settings", cache.login.owner());
        UserConfig.getInstance(account).migratePresentationSettings(cache.login.owner(), cache.login.generation(), settings);
        return cache.current() ? settings : cache.preferences("inactive");
    }

    public boolean current() {
        return !retired && login.isCurrent();
    }

    /** Whether this cache was created for exactly this login, including a signed-out slot. */
    public boolean belongsTo(LocalAccountSession other) {
        return !retired && login.equals(other);
    }

    private static SharedPreferences open(String name) {
        return ApplicationLoader.applicationContext.getSharedPreferences(name, Context.MODE_PRIVATE);
    }

    private static SharedPreferences index(int account) {
        return open("wegram_media_index_" + account);
    }

    public SharedPreferences preferences(String section) {
        String name = "wegram_media_" + login.account() + "_" + suffix + "_" + section;
        if (current()) {
            synchronized (slotLocks[login.account()]) {
                if (!retired) {
                    SharedPreferences index = index(login.account());
                    if (!index.contains(name)) index.edit().putBoolean(name, true).apply();
                }
            }
        }
        return open(name);
    }

    public static void retire(int account) {
        if (account < 0 || account >= instances.length) return;
        String prefix = "wegram_media_" + account + "_";
        ArrayList<String> retiredFiles = new ArrayList<>();
        synchronized (slotLocks[account]) {
            NativeAccountCache cache = instances[account];
            if (cache != null) cache.retired = true;
            instances[account] = null;
            SharedPreferences index = index(account);
            for (String name : index.getAll().keySet()) {
                if (name.startsWith(prefix) && name.matches("[a-zA-Z0-9_-]+")) {
                    retiredFiles.add(name);
                }
            }
            index.edit().clear().apply();
        }
        // Every login uses a fresh file suffix, so a retired file is never reopened for writing.
        // Remove the emptied XML files off the caller's thread instead of leaving them behind.
        if (!retiredFiles.isEmpty()) Utilities.globalQueue.postRunnable(() -> deleteFiles(retiredFiles));
    }

    private static void deleteFiles(ArrayList<String> names) {
        for (String name : names) {
            open(name).edit().clear().commit();
            if (Build.VERSION.SDK_INT >= 24) {
                ApplicationLoader.applicationContext.deleteSharedPreferences(name);
            }
        }
    }

    public int account() {
        return login.account();
    }

    public String positionKey(String fileName) {
        return login.account() + ":" + suffix + ":" + Utilities.MD5(fileName);
    }

    public float readPosition(String key) {
        return current() ? preferences("progress").getFloat(key, -1f) : -1f;
    }

    public void savePosition(String key, float position) {
        if (key == null || !current() || Float.isNaN(position) || Float.isInfinite(position)) return;
        updateProgress(key, position <= 0 || position >= .999f ? null : Float.valueOf(position));
    }

    public void updateProgress(String key, Object value) {
        if (!current()) return;
        UserConfig.getInstance(login.account()).runForLocalDataSession(login.owner(), login.generation(), () -> {
            if (!current()) return false;
            SharedPreferences prefs = preferences("progress");
            if (!positionsLoaded) {
                for (String old : prefs.getString("order", "").split("\\n")) {
                    if (!old.isEmpty()) positionOrder.add(old);
                }
                positionsLoaded = true;
            }
            SharedPreferences.Editor edit = prefs.edit();
            boolean changedOrder;
            if (value == null) {
                changedOrder = positionOrder.remove(key);
                if (!changedOrder && !prefs.contains(key)) return true;
                edit.remove(key);
                if (key.equals(latestPosition)) latestPosition = null;
            } else {
                if (value instanceof Float) edit.putFloat(key, (Float) value);
                else if (value instanceof Boolean) edit.putBoolean(key, (Boolean) value);
                else if (value instanceof String) edit.putString(key, (String) value);
                else return false;
                changedOrder = !key.equals(latestPosition);
                if (changedOrder) {
                    positionOrder.remove(key);
                    positionOrder.add(key);
                    latestPosition = key;
                }
            }
            if (changedOrder) {
                while (positionOrder.size() > MAX_PROGRESS) {
                    String oldest = positionOrder.iterator().next();
                    positionOrder.remove(oldest);
                    edit.remove(oldest);
                }
                // Playback ticks for the same item only update its float.
                StringBuilder order = new StringBuilder();
                for (String id : positionOrder) order.append(id).append('\n');
                edit.putString("order", order.toString());
            }
            edit.apply();
            return true;
        });
    }
}
