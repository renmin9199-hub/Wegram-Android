package org.telegram.ui.web;

import android.content.Context;
import android.content.SharedPreferences;
import android.util.AtomicFile;
import android.util.LongSparseArray;

import org.telegram.messenger.AndroidUtilities;
import org.telegram.messenger.ApplicationLoader;
import org.telegram.messenger.LocalAccountSession;
import org.telegram.messenger.UserConfig;
import org.telegram.messenger.FileLog;
import org.telegram.messenger.Utilities;
import org.telegram.tgnet.InputSerializedData;
import org.telegram.tgnet.OutputSerializedData;
import org.telegram.tgnet.SerializedData;
import org.telegram.tgnet.TLObject;

import java.io.File;
import java.io.DataInputStream;
import java.io.FileOutputStream;
import java.util.ArrayList;

public class BrowserHistory {

    public static class Entry extends TLObject {
        private int epoch = -1;
        public long id;
        public long time;
        public String url;
        public WebMetadataCache.WebMetadata meta;

        @Override
        public void serializeToStream(OutputSerializedData stream) {
            stream.writeInt64(id);
            stream.writeInt64(time);
            stream.writeString(url == null ? "" : url);
            meta.serializeToStream(stream);
        }

        @Override
        public void readParams(InputSerializedData stream, boolean exception) {
            id = stream.readInt64(exception);
            time = stream.readInt64(exception);
            url = stream.readString(exception);
            meta = new WebMetadataCache.WebMetadata();
            meta.readParams(stream, exception);
        }
    }

    // Never adopt unowned legacy webhistory.dat or webhistory/web_recent_search preferences.
    private static final BrowserHistory[] stores = new BrowserHistory[UserConfig.MAX_ACCOUNT_COUNT];
    private static final int MAX_ENTRIES = 250;
    private static final int MAX_BYTES = 2 * 1024 * 1024;
    private static final int MAX_QUERY_CHARS = 64 * 1024;

    private final LocalAccountSession login;
    private final String token;
    private final ArrayList<Entry> entries = new ArrayList<>();
    private final LongSparseArray<Entry> byId = new LongSparseArray<>();
    private final ArrayList<Utilities.Callback<ArrayList<Entry>>> callbacks = new ArrayList<>();
    private final Runnable save = this::saveHistory;
    private boolean loading, loaded, dirty, saving;
    private volatile boolean retired;
    private volatile int epoch;

    private BrowserHistory(LocalAccountSession login) {
        this.login = login;
        token = login.isCurrent() ? UserConfig.getInstance(login.account()).getNotificationSessionId() : "";
    }

    public static synchronized BrowserHistory forAccount(int account) {
        LocalAccountSession login = LocalAccountSession.capture(account);
        if (!login.isCurrent()) return new BrowserHistory(login);
        BrowserHistory history = stores[account];
        if (history == null || !history.login.equals(login)) {
            if (history != null) retire(account);
            stores[account] = history = new BrowserHistory(login);
        }
        return history;
    }

    private static SharedPreferences searches(int account) {
        return ApplicationLoader.applicationContext.getSharedPreferences("wegram_browser_search_" + account, Context.MODE_PRIVATE);
    }

    private static AtomicFile file(int account) {
        return new AtomicFile(new File(ApplicationLoader.applicationContext.getCacheDir(), "wegram_history_" + account + ".dat"));
    }

    public static synchronized void retire(int account) {
        BrowserHistory history = stores[account];
        stores[account] = null;
        if (history != null) {
            history.retired = true;
            history.reset();
        }
        searches(account).edit().clear().apply();
        Utilities.globalQueue.postRunnable(() -> file(account).delete());
    }

    public boolean isCurrent() {
        return !retired && login.isCurrent();
    }

    public int account() {
        return login.account();
    }

    public String readSearches(boolean images) {
        if (!isCurrent()) return null;
        SharedPreferences preferences = searches(account());
        if (!token.equals(preferences.getString("login", null))) return null;
        return preferences.getString(images ? "images" : "address", null);
    }

    public void writeSearches(boolean images, String json) {
        synchronized (BrowserHistory.class) {
            if (!isCurrent() || json != null && json.length() > MAX_QUERY_CHARS) return;
            SharedPreferences preferences = searches(account());
            SharedPreferences.Editor editor = preferences.edit();
            if (!token.equals(preferences.getString("login", null))) editor.clear();
            editor.putString("login", token).putString(images ? "images" : "address", json).apply();
        }
    }

    private void preloadHistory() {
        if (loading || loaded || !isCurrent()) return;
        loading = true;
        final int expected = epoch;
        Utilities.globalQueue.postRunnable(() -> {
            ArrayList<Entry> disk = new ArrayList<>();
            if (!isCurrent() || expected != epoch) return;
            try (DataInputStream input = new DataInputStream(file(account()).openRead())) {
                int length = input.available();
                if (length > 0 && length <= MAX_BYTES) {
                    byte[] bytes = new byte[length];
                    input.readFully(bytes);
                    SerializedData stream = new SerializedData(bytes);
                    try {
                        if (stream.readInt64(true) == login.owner() && token.equals(stream.readString(true))) {
                            int count = stream.readInt32(true);
                            if (count >= 0 && count <= MAX_ENTRIES) {
                                for (int i = 0; i < count; ++i) {
                                    Entry entry = new Entry();
                                    entry.readParams(stream, true);
                                    disk.add(entry);
                                }
                            }
                        }
                    } finally {
                        stream.cleanup();
                    }
                }
            } catch (java.io.FileNotFoundException ignored) {
                // First use, cleared history or cache eviction.
            } catch (Exception e) {
                disk.clear();
                FileLog.e(e);
            }
            AndroidUtilities.runOnUIThread(() -> {
                if (!isCurrent() || expected != epoch) return;
                for (int i = disk.size() - 1; i >= 0 && entries.size() < MAX_ENTRIES; i--) {
                    Entry entry = disk.get(i);
                    if (byId.get(entry.id) != null) continue;
                    byId.put(entry.id, entry);
                    entries.add(0, entry);
                }
                loaded = true;
                loading = false;
                if (dirty) scheduleHistorySave();
                ArrayList<Utilities.Callback<ArrayList<Entry>>> pending = new ArrayList<>(callbacks);
                callbacks.clear();
                for (Utilities.Callback<ArrayList<Entry>> callback : pending) {
                    if (isCurrent() && expected == epoch) callback.run(entries);
                }
            });
        });
    }

    public ArrayList<Entry> getHistory() {
        return getHistory(null);
    }

    public ArrayList<Entry> getHistory(Utilities.Callback<ArrayList<Entry>> callback) {
        if (!isCurrent()) return new ArrayList<>();
        if (!loaded && callback != null) callbacks.add(callback);
        preloadHistory();
        return !loaded && callback != null ? null : entries;
    }

    // A shared domain cache can reveal another login's last page title or favicon.
    // Reuse metadata already stored in this login's history, with the original expiration.
    WebMetadataCache.WebMetadata metadataFor(String domain) {
        if (!isCurrent() || domain == null || domain.isEmpty()) return null;
        preloadHistory();
        long cutoff = System.currentTimeMillis() - WebMetadataCache.EXPIRATION;
        for (int i = entries.size() - 1; i >= 0; i--) {
            WebMetadataCache.WebMetadata meta = entries.get(i).meta;
            if (meta != null && meta.time >= cutoff && domain.equals(meta.domain)) return meta;
        }
        return null;
    }

    public void pushHistory(Entry entry) {
        if (!isCurrent() || entry == null || entry.meta == null || entry.url == null || entry.url.length() > 16384) return;
        if (entry.epoch != -1 && entry.epoch != epoch) return;
        preloadHistory();
        Entry existing = byId.get(entry.id);
        if (existing != null) {
            existing.meta = entry.meta;
        } else {
            if (entry.epoch != -1) return; // Do not reinsert an evicted page on a late favicon update.
            entry.epoch = epoch;
            entries.add(entry);
            byId.put(entry.id, entry);
            while (entries.size() > MAX_ENTRIES) byId.remove(entries.remove(0).id);
        }
        dirty = true;
        scheduleHistorySave();
    }

    private void scheduleHistorySave() {
        if (!loaded || saving || !dirty || !isCurrent()) return;
        AndroidUtilities.cancelRunOnUIThread(save);
        AndroidUtilities.runOnUIThread(save, 1000);
    }

    private void saveHistory() {
        if (!isCurrent() || !loaded || !dirty || saving) return;
        dirty = false;
        saving = true;
        final int expected = epoch;
        // Copy the records on the UI thread. The WebView replaces metadata asynchronously.
        ArrayList<Entry> snapshot = new ArrayList<>(entries.size());
        for (Entry entry : entries) {
            Entry copy = new Entry();
            copy.id = entry.id;
            copy.time = entry.time;
            copy.url = entry.url;
            copy.meta = entry.meta;
            snapshot.add(copy);
        }
        Utilities.globalQueue.postRunnable(() -> {
            try {
                if (!isCurrent() || expected != epoch) return;
                SerializedData size = new SerializedData(true);
                size.writeInt64(login.owner());
                size.writeString(token);
                size.writeInt32(0);
                int first = snapshot.size();
                while (first > 0) {
                    snapshot.get(first - 1).serializeToStream(size);
                    if (size.length() > MAX_BYTES) break;
                    first--;
                }
                SerializedData stream = new SerializedData(Math.min(size.length(), MAX_BYTES));
                try {
                    stream.writeInt64(login.owner());
                    stream.writeString(token);
                    stream.writeInt32(snapshot.size() - first);
                    for (int i = first; i < snapshot.size(); ++i) snapshot.get(i).serializeToStream(stream);
                    if (stream.length() > MAX_BYTES || !isCurrent() || expected != epoch) return;
                    AtomicFile output = file(account());
                    FileOutputStream os = output.startWrite();
                    try {
                        os.write(stream.toByteArray());
                        if (isCurrent() && expected == epoch) output.finishWrite(os);
                        else output.failWrite(os);
                    } catch (Exception e) {
                        output.failWrite(os);
                        throw e;
                    }
                } finally {
                    stream.cleanup();
                }
            } catch (Exception e) {
                FileLog.e(e);
            } finally {
                AndroidUtilities.runOnUIThread(() -> {
                    saving = false;
                    scheduleHistorySave();
                });
            }
        });
    }

    private void reset() {
        epoch++;
        AndroidUtilities.cancelRunOnUIThread(save);
        entries.clear();
        byId.clear();
        callbacks.clear();
        loading = dirty = false;
        loaded = true;
    }

    public void clearHistory() {
        if (!isCurrent()) return;
        reset();
        Utilities.globalQueue.postRunnable(() -> file(account()).delete());
    }
}
