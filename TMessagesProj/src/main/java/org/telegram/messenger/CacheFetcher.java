package org.telegram.messenger;

import android.os.Looper;
import android.util.Pair;

import java.util.ArrayList;
import java.util.HashMap;

public abstract class CacheFetcher<Args, R> {

    protected void getRemote(int currentAccount, Args arguments, long hash, Utilities.Callback4<Boolean, R, Long, Boolean> onResult) {
        // Implement this function
    }

    // Not specifying getLocal and setLocal would mean that data is cached only in RAM
    protected void getLocal(int currentAccount, Args arguments, Utilities.Callback2<Long, R> onResult) {
        // Implement this function
        onResult.run(0L, null);
    }

    protected void setLocal(int currentAccount, Args arguments, R data, long hash) {
        // Implement this function
    }

    public CacheFetcher() {
        this(4 * 60 * 1000);
    }

    public CacheFetcher(int timeout) {
        requestRemotelyTimeout = timeout;
    }

    protected boolean useCache(Args arguments) {
        return true;
    }

    protected boolean emitLocal(Args arguments) {
        return false;
    }

    protected boolean saveLastTimeRequested() {
        return false;
    }

    protected long getSavedLastTimeRequested(int hashCode) { return 0; }

    protected void setSavedLastTimeRequested(int hashCode, long time) {}

    private final long requestRemotelyTimeout;
    private final long[] generations = new long[UserConfig.MAX_ACCOUNT_COUNT];

    private static boolean current(int account, long generation) {
        return UserConfig.getInstance(account).getSessionGeneration() == generation;
    }

    // A cancelled request may never complete. Forget only the reused slot, including
    // callbacks registered before the first login and entries for a previous login.
    private void prepare(int account, long generation) {
        if (generations[account] == generation) return;
        generations[account] = generation;
        if (loadingCallbacks != null) loadingCallbacks.keySet().removeIf(key -> key.first == account);
        if (cachedResults != null) cachedResults.keySet().removeIf(key -> key.first == account);
        if (lastRequestedRemotely != null) lastRequestedRemotely.keySet().removeIf(key -> key.first == account);
    }

    private HashMap<Pair<Integer, Args>, R> cachedResults;
    private HashMap<Pair<Integer, Args>, ArrayList<Utilities.Callback<R>>> loadingCallbacks;
    private HashMap<Pair<Integer, Args>, Long> lastRequestedRemotely;

    public void fetch(int currentAccount, Args arguments, Utilities.Callback<R> onResult) {
        long generation = UserConfig.getInstance(currentAccount).getSessionGeneration();
        if (Looper.myLooper() != Looper.getMainLooper()) {
            AndroidUtilities.runOnUIThread(() -> {
                if (current(currentAccount, generation)) fetch(currentAccount, arguments, onResult);
            });
            return;
        }
        prepare(currentAccount, generation);
        final Pair<Integer, Args> key = new Pair<>(currentAccount, arguments);

        if (isLoading(key)) {
            saveCallback(key, onResult);
            return;
        }

        R cached = getCachedResult(key);
        if (cached != null && !shouldRequest(key)) {
            if (onResult != null) {
                onResult.run(cached);
            }
            return;
        }

        saveCallback(key, onResult);
        getLocal(currentAccount, arguments, (hash, data) -> AndroidUtilities.runOnUIThread(() -> {
            if (!current(currentAccount, generation)) return;
            if (data == null || shouldRequest(key)) {
                if (data != null && emitLocal(arguments)) {
                    cacheResult(key, data);
                    callCallbacks(key, data, false, generation);
                }
                if (!current(currentAccount, generation)) return;
                getRemote(currentAccount, arguments, hash, (notModified, remoteData, newHash, requestSuccess) -> AndroidUtilities.runOnUIThread(() -> {
                    if (!current(currentAccount, generation)) return;
                    if (requestSuccess) {
                        saveLastRequested(key);
                    }
                    if (notModified) {
                        cacheResult(key, data);
                        callCallbacks(key, data, true, generation);
                    } else {
                        if (remoteData != null) {
                            setLocal(currentAccount, arguments, remoteData, newHash);
                            cacheResult(key, remoteData);
                        }
                        callCallbacks(key, remoteData, true, generation);
                    }
                }));
            } else {
                cacheResult(key, data);
                callCallbacks(key, data, true, generation);
            }
        }));
    }

    private R getCachedResult(Pair<Integer, Args> key) {
        if (cachedResults == null) {
            return null;
        }
        return cachedResults.get(key);
    }

    private void cacheResult(Pair<Integer, Args> key, R result) {
        if (!useCache(key.second)) {
            return;
        }
        if (cachedResults == null) {
            cachedResults = new HashMap<>();
        }
        cachedResults.put(key, result);
    }

    private void saveLastRequested(Pair<Integer, Args> key) {
        if (lastRequestedRemotely == null) {
            lastRequestedRemotely = new HashMap<>();
        }
        final long now = System.currentTimeMillis();
        lastRequestedRemotely.put(key, now);
        if (saveLastTimeRequested()) {
            setSavedLastTimeRequested(key.hashCode(), now);
        }
    }

    private boolean shouldRequest(Pair<Integer, Args> key) {
        Long lastRequested = lastRequestedRemotely != null ? lastRequestedRemotely.get(key) : null;
        if (saveLastTimeRequested() && lastRequested == null) {
            lastRequested = getSavedLastTimeRequested(key.hashCode());
        }
        return lastRequested == null || System.currentTimeMillis() - lastRequested >= requestRemotelyTimeout;
    }

    public void forceRequest(int currentAccount, Args args) {
        long generation = UserConfig.getInstance(currentAccount).getSessionGeneration();
        if (Looper.myLooper() != Looper.getMainLooper()) {
            AndroidUtilities.runOnUIThread(() -> {
                if (current(currentAccount, generation)) forceRequest(currentAccount, args);
            });
            return;
        }
        prepare(currentAccount, generation);
        Pair<Integer, Args> key = new Pair<>(currentAccount, args);
        if (lastRequestedRemotely != null) lastRequestedRemotely.remove(key);
        if (saveLastTimeRequested()) {
            setSavedLastTimeRequested(key.hashCode(), 0);
        }
    }

    private boolean isLoading(Pair<Integer, Args> key) {
        return loadingCallbacks != null && loadingCallbacks.get(key) != null;
    }

    private void saveCallback(Pair<Integer, Args> key, Utilities.Callback<R> callback) {
        if (loadingCallbacks == null) loadingCallbacks = new HashMap<>();
        ArrayList<Utilities.Callback<R>> callbacks = loadingCallbacks.computeIfAbsent(key, ignored -> new ArrayList<>());
        if (callback != null) callbacks.add(callback);
    }

    private void callCallbacks(Pair<Integer, Args> key, R result, boolean remove, long generation) {
        if (loadingCallbacks == null) return;
        ArrayList<Utilities.Callback<R>> callbacks = remove ? loadingCallbacks.remove(key) : loadingCallbacks.get(key);
        if (callbacks == null) return;
        for (Utilities.Callback<R> callback : remove ? callbacks : new ArrayList<>(callbacks)) {
            if (!current(key.first, generation)) return;
            callback.run(result);
        }
    }
}
