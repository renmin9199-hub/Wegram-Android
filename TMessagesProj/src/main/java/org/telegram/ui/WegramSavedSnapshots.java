/* SPDX-License-Identifier: GPL-2.0-or-later */
package org.telegram.ui;

import org.telegram.messenger.AndroidUtilities;
import org.telegram.messenger.ApplicationLoader;
import org.telegram.messenger.FileLoader;
import org.telegram.messenger.MessagesController;
import org.telegram.messenger.NotificationCenter;
import org.telegram.messenger.UserConfig;
import org.telegram.messenger.Utilities;
import org.telegram.messenger.WegramSnapshotFile;
import org.telegram.tgnet.ConnectionsManager;
import org.telegram.tgnet.TLRPC;

import java.io.File;
import java.io.IOException;
import java.util.ArrayList;

/** One operation, bound to the login that opened the page. All callbacks run on the UI thread. */
final class WegramSavedSnapshots implements NotificationCenter.NotificationCenterDelegate {
    static final String MARKER = "WegramSettingsSnapshot";
    private static final String NAME = "WegramSettings.wgsnap";
    private static final String PREFIX = "WegramSettings-";
    private static final String SUFFIX = ".wgsnap";
    private int sections;

    // Display hint only. The parsed, owner-checked snapshot determines what can be restored.
    static int sectionHint(TLRPC.Message message) {
        String name = FileLoader.getDocumentFileName(message.media.document);
        if (name == null || !name.startsWith(PREFIX) || !name.endsWith(SUFFIX)) return 0;
        String token = name.substring(PREFIX.length(), name.length() - SUFFIX.length());
        if (token.isEmpty() || token.length() > 2) return 0;
        try {
            int mask = Integer.parseInt(token);
            return mask > 0 && mask < 64 && token.equals(Integer.toString(mask)) ? mask : 0;
        } catch (NumberFormatException invalid) {
            return 0;
        }
    }
    private final int account;
    private final long owner, session;
    private final Runnable failure;
    private final Runnable timeout = this::fail;
    private File staged;
    private Runnable closeDownload;
    private String transfer;
    private boolean stopped;
    private int rpc;
    private Runnable uploaded;
    private Utilities.Callback<String> downloaded;

    WegramSavedSnapshots(int account, long owner, long session, Runnable failure) {
        this.account = account;
        this.owner = owner;
        this.session = session;
        this.failure = failure;
        AndroidUtilities.runOnUIThread(timeout, 5 * 60_000L);
    }

    private boolean current() {
        return UserConfig.selectedAccount == account && owner > 0 && session != 0
                && UserConfig.getInstance(account).getLocalDataSession(owner) == session;
    }

    private boolean active() {
        if (!stopped && !current()) fail();
        return !stopped;
    }

    private void fail() {
        if (stopped) return;
        close();
        failure.run();
    }

    void close() {
        if (stopped) return;
        stopped = true;
        AndroidUtilities.cancelRunOnUIThread(timeout);
        if (rpc != 0) ConnectionsManager.getInstance(account).cancelRequest(rpc, true);
        NotificationCenter bus = NotificationCenter.getInstance(account);
        bus.removeObserver(this, NotificationCenter.fileUploaded);
        bus.removeObserver(this, NotificationCenter.fileUploadFailed);
        bus.removeObserver(this, NotificationCenter.fileLoaded);
        bus.removeObserver(this, NotificationCenter.fileLoadFailed);
        if (closeDownload != null) {
            closeDownload.run();
            closeDownload = null;
        }
        if (staged != null) {
            if (transfer != null) FileLoader.getInstance(account).cancelFileUpload(transfer, false);
            staged.delete();
            staged = null;
        }
        transfer = null;
        uploaded = null;
        downloaded = null;
    }

    void save(String payload, int included, Runnable done) {
        if (!active()) return;
        if (included < 1 || included > 63) {
            fail();
            return;
        }
        sections = included;
        uploaded = done;
        Utilities.globalQueue.postRunnable(() -> {
            File tmp = null;
            try {
                tmp = WegramSnapshotFile.createStagingFile(ApplicationLoader.applicationContext.getCacheDir());
                WegramSnapshotFile.write(tmp, owner, payload);
                final File file = tmp;
                AndroidUtilities.runOnUIThread(() -> {
                    if (!active()) {
                        file.delete();
                        return;
                    }
                    staged = file;
                    transfer = file.getAbsolutePath();
                    NotificationCenter bus = NotificationCenter.getInstance(account);
                    bus.addObserver(this, NotificationCenter.fileUploaded);
                    bus.addObserver(this, NotificationCenter.fileUploadFailed);
                    FileLoader.getInstance(account).uploadFile(transfer, false, false, ConnectionsManager.FileTypeFile);
                });
            } catch (IOException | RuntimeException | OutOfMemoryError error) {
                if (tmp != null) tmp.delete();
                AndroidUtilities.runOnUIThread(this::fail);
            }
        });
    }

    private void send(TLRPC.InputFile file) {
        if (!active()) return;
        TLRPC.TL_documentAttributeFilename name = new TLRPC.TL_documentAttributeFilename();
        name.file_name = PREFIX + sections + SUFFIX;
        TLRPC.TL_inputMediaUploadedDocument media = new TLRPC.TL_inputMediaUploadedDocument();
        media.file = file;
        media.force_file = true;
        media.mime_type = "application/octet-stream";
        media.attributes.add(name);
        TLRPC.TL_messages_sendMedia req = new TLRPC.TL_messages_sendMedia();
        req.peer = new TLRPC.TL_inputPeerSelf();
        req.silent = true;
        req.message = MARKER;
        req.random_id = Utilities.random.nextLong();
        req.media = media;
        rpc = ConnectionsManager.getInstance(account).sendRequest(req, (response, error) -> {
            if (error == null && response instanceof TLRPC.Updates && current()) {
                MessagesController.getInstance(account).processUpdates((TLRPC.Updates) response, false);
            }
            AndroidUtilities.runOnUIThread(() -> {
                rpc = 0;
                if (!active()) return;
                if (error != null || !(response instanceof TLRPC.Updates)) {
                    fail();
                    return;
                }
                Runnable done = uploaded;
                close();
                done.run();
            });
        });
    }

    private boolean eligible(TLRPC.Message m) {
        if (m == null || m.peer_id == null || m.peer_id.user_id != owner || m.fwd_from != null
                || m.from_id != null && m.from_id.user_id != owner || !MARKER.equals(m.message)
                || !(m.media instanceof TLRPC.TL_messageMediaDocument)) return false;
        TLRPC.Document file = m.media.document;
        return file != null && file.size > 0 && file.size <= WegramSnapshotFile.MAX_BYTES
                && (NAME.equals(FileLoader.getDocumentFileName(file)) || sectionHint(m) != 0);
    }

    void list(Utilities.Callback<ArrayList<TLRPC.Message>> done) {
        if (!active()) return;
        TLRPC.TL_messages_search req = new TLRPC.TL_messages_search();
        req.peer = new TLRPC.TL_inputPeerSelf();
        req.filter = new TLRPC.TL_inputMessagesFilterDocument();
        req.q = MARKER;
        req.limit = 30;
        rpc = ConnectionsManager.getInstance(account).sendRequest(req, (response, error) ->
            AndroidUtilities.runOnUIThread(() -> {
                rpc = 0;
                if (!active()) return;
                if (error != null || !(response instanceof TLRPC.messages_Messages)) {
                    fail();
                    return;
                }
                ArrayList<TLRPC.Message> files = new ArrayList<>();
                for (TLRPC.Message message : ((TLRPC.messages_Messages) response).messages) {
                    if (eligible(message)) files.add(message);
                }
                close();
                done.run(files);
            }));
    }

    void fetch(TLRPC.Message message, Utilities.Callback<String> done) {
        if (!active()) return;
        if (!eligible(message)) {
            fail();
            return;
        }
        downloaded = done;
        TLRPC.Document doc = message.media.document;
        FileLoader loader = FileLoader.getInstance(account);
        File local = loader.getPathToAttach(doc, true);
        if (local.isFile() && local.length() == doc.size) {
            read(local, message);
            return;
        }
        // Attach to a user-initiated download without taking ownership or cancelling it.
        String key = FileLoader.getAttachFileName(doc);
        if (loader.isLoadingFile(key)) {
            transfer = key;
            NotificationCenter bus = NotificationCenter.getInstance(account);
            bus.addObserver(this, NotificationCenter.fileLoaded);
            bus.addObserver(this, NotificationCenter.fileLoadFailed);
        } else {
            fetchPrivate(message);
        }
    }

    private void fetchPrivate(TLRPC.Message message) {
        closeDownload = FileLoader.getInstance(account).loadSnapshot(message, file -> {
            if (!active()) return;
            if (file == null) fail();
            else read(file, null);
        });
    }

    private void read(File file, TLRPC.Message cached) {
        Utilities.globalQueue.postRunnable(() -> {
            try {
                String data = WegramSnapshotFile.read(file, owner);
                AndroidUtilities.runOnUIThread(() -> {
                    if (!active()) return;
                    Utilities.Callback<String> done = downloaded;
                    close();
                    done.run(data);
                });
            } catch (WegramSnapshotFile.DamagedPayload e) {
                // Retry once into a separate directory, leaving the user's existing copy untouched.
                AndroidUtilities.runOnUIThread(() -> {
                    if (!active()) return;
                    if (cached != null) fetchPrivate(cached);
                    else fail();
                });
            } catch (IOException | RuntimeException | OutOfMemoryError e) {
                AndroidUtilities.runOnUIThread(this::fail);
            }
        });
    }

    @Override
    public void didReceivedNotification(int id, int slot, Object... args) {
        if (slot != account || transfer == null || args.length == 0 || !transfer.equals(args[0]) || !active()) return;
        transfer = null;
        if (id == NotificationCenter.fileUploaded && args.length > 1 && args[1] instanceof TLRPC.InputFile) {
            send((TLRPC.InputFile) args[1]);
        } else if (id == NotificationCenter.fileLoaded && args.length > 1 && args[1] instanceof File) {
            read((File) args[1], null);
        } else {
            fail();
        }
    }
}
