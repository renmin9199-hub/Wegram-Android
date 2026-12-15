package org.telegram.ui.bots;

import android.util.Pair;

import org.json.JSONObject;
import org.telegram.messenger.AndroidUtilities;
import org.telegram.messenger.LocalAccountSession;

import java.util.ArrayDeque;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.List;
import java.util.concurrent.Executor;
import java.util.concurrent.LinkedBlockingQueue;
import java.util.concurrent.ThreadPoolExecutor;
import java.util.concurrent.TimeUnit;
import java.util.function.Consumer;

/** UI-owned request ordering. All mini-app files share one worker and one secure index. */
public final class BotStorageQueue {
    public interface Client {
        boolean isCurrent();
        void reply(String event, String json);
        void choose(List<BotStorage.StorageConfig> entries, Consumer<String> chosen);
    }

    private static final class Holder {
        static final BotStorageQueue INSTANCE = new BotStorageQueue(newWorker(), AndroidUtilities::runOnUIThread);

        static Executor newWorker() {
            ThreadPoolExecutor executor = new ThreadPoolExecutor(1, 1, 30, TimeUnit.SECONDS,
                    new LinkedBlockingQueue<>(MAX_REQUESTS), r -> new Thread(r, "BotStorage"));
            executor.allowCoreThreadTimeOut(true);
            return executor;
        }
    }

    public static BotStorageQueue shared() { return Holder.INSTANCE; }

    // A suspended restore must not retain an unbounded number of web messages.
    private static final int MAX_REQUESTS = 128;
    private static final int MAX_CHARS = 4 * 1024 * 1024;
    private record Key(LocalAccountSession login, long bot, boolean secure) {}

    private final Executor worker, ui;
    private final HashMap<Key, ArrayDeque<Request>> queues = new HashMap<>();
    private int count, chars;

    public BotStorageQueue(Executor worker, Executor ui) {
        this.worker = worker;
        this.ui = ui;
    }

    public void submit(Client client, LocalAccountSession login, BotStorage storage, String type, String data) {
        if (!login.isCurrent() || storage.account != login.account() || storage.user_id != login.owner()
                || storage.bot_id <= 0 || !client.isCurrent() || data == null) return;
        Key key = new Key(login, storage.bot_id, storage.secured);
        Request request = new Request(client, key, storage, type, data);
        if (count >= MAX_REQUESTS || data.length() > MAX_CHARS - chars) {
            // No disk IO, and never execute a rejected storage job on the caller thread.
            try {
                request.id = new JSONObject(data).getString("req_id");
                client.reply(request.prefix + "failed", request.error("QUOTA_EXCEEDED"));
            } catch (Exception ignored) {}
            return;
        }
        ArrayDeque<Request> queue = queues.computeIfAbsent(key, unused -> new ArrayDeque<>());
        queue.addLast(request);
        count++;
        chars += data.length();
        if (queue.size() == 1) request.start(null);
    }

    public void cancel(Client client) {
        // Cancel all of this document's requests before advancing any shared queue.
        List<Request> affected = new ArrayList<>();
        for (ArrayDeque<Request> queue : queues.values()) {
            for (Request request : queue) {
                if (request.client == client) {
                    request.cancelled = true;
                    affected.add(request);
                }
            }
        }
        // Unlink the tail first so advancing the head cannot recursively start cancelled requests.
        for (int i = affected.size() - 1; i >= 0; --i) affected.get(i).finish();
    }

    private final class Request {
        Client client;
        final Key key;
        final BotStorage storage;
        final String type, prefix;
        volatile String data;
        volatile boolean cancelled;
        boolean choosing;
        String id, name;

        Request(Client client, Key key, BotStorage storage, String type, String data) {
            this.client = client;
            this.key = key;
            this.storage = storage;
            this.type = type;
            this.data = data;
            prefix = key.secure ? "secure_storage_" : "device_storage_";
        }

        boolean current() {
            return !cancelled && key.login.isCurrent() && client.isCurrent();
        }

        void start(String selected) {
            if (!current()) {
                finish();
                return;
            }
            try {
                worker.execute(() -> run(selected));
            } catch (java.util.concurrent.RejectedExecutionException unavailable) {
                if (id == null) {
                    try { id = new JSONObject(data).getString("req_id"); } catch (Exception ignored) {}
                }
                deliver("failed", error("STORAGE_UNAVAILABLE"));
            }
        }

        // Only the worker reads the storage files or calls AndroidKeyStore. No View access here.
        void run(String selected) {
            if (cancelled || !key.login.isCurrent()) {
                ui.execute(this::finish);
                return;
            }
            try {
                JSONObject input = selected == null ? new JSONObject(data) : null;
                if (input != null) {
                    id = input.getString("req_id");
                    name = input.optString("key");
                }
                JSONObject output = new JSONObject().put("req_id", id);
                String event;
                if (cancelled || !key.login.isCurrent()) {
                    ui.execute(this::finish);
                    return;
                }
                switch (type) {
                    case "web_app_device_storage_save_key":
                    case "web_app_secure_storage_save_key":
                        storage.setKey(name, input.optString("value"));
                        event = "key_saved";
                        break;
                    case "web_app_device_storage_get_key":
                    case "web_app_secure_storage_get_key":
                        Pair<String, Boolean> pair = storage.getKey(name);
                        output.put("value", pair.first);
                        if (key.secure && pair.first == null) output.put("can_restore", pair.second);
                        event = "key_received";
                        break;
                    case "web_app_device_storage_clear":
                    case "web_app_secure_storage_clear":
                        storage.clear();
                        event = "cleared";
                        break;
                    case "web_app_secure_storage_restore_key":
                        if (selected == null) {
                            List<BotStorage.StorageConfig> entries = storage.getStoragesWithKey(name);
                            if (entries.isEmpty()) throw new IllegalStateException("RESTORE_UNAVAILABLE");
                            ui.execute(() -> prompt(entries));
                            return;
                        }
                        storage.restoreFrom(selected);
                        output.put("value", storage.getKey(name).first);
                        event = "key_restored";
                        break;
                    default:
                        throw new IllegalArgumentException("UNKNOWN_ERROR");
                }
                String json = output.toString();
                ui.execute(() -> deliver(event, json));
            } catch (Exception failure) {
                String json = error(failure.getMessage());
                ui.execute(() -> deliver("failed", json));
            }
        }

        String error(String reason) {
            if (id == null) return null;
            try {
                // Do not expose exception details or private file paths to a web page.
                String code = switch (reason == null ? "" : reason) {
                    case "KEY_INVALID", "VALUE_INVALID", "QUOTA_EXCEEDED", "UNSUPPORTED", "STORAGE_UNAVAILABLE",
                         "STORAGE_NOT_EMPTY", "STORAGE_NOT_FOUND", "RESTORE_CANCELLED", "RESTORE_UNAVAILABLE" -> reason;
                    default -> "UNKNOWN_ERROR";
                };
                return new JSONObject().put("req_id", id).put("error", code).toString();
            } catch (Exception ignored) {
                return null;
            }
        }

        // Keep this request at the front while the user chooses. Other bots and
        // other accounts can continue, and restoreFrom revalidates the selection.
        void prompt(List<BotStorage.StorageConfig> entries) {
            if (!current()) {
                finish();
                return;
            }
            choosing = true;
            try {
                client.choose(entries, selected -> {
                    if (!choosing || cancelled) return;
                    choosing = false;
                    if (selected == null) deliver("failed", error("RESTORE_CANCELLED"));
                    else start(selected);
                });
            } catch (RuntimeException unavailable) {
                if (!choosing) return;
                choosing = false;
                deliver("failed", error("RESTORE_UNAVAILABLE"));
            }
        }

        void deliver(String event, String data) {
            try {
                if (data != null && current()) client.reply(prefix + event, data);
            } finally {
                finish();
            }
        }

        void finish() {
            ArrayDeque<Request> queue = queues.get(key);
            if (queue == null) return;
            boolean head = queue.peekFirst() == this;
            if (!queue.remove(this)) return;
            cancelled = true;
            count--;
            chars -= data.length();
            data = null;
            client = null;
            if (queue.isEmpty()) queues.remove(key);
            else if (head) queue.peekFirst().start(null);
        }
    }
}
