package org.telegram.messenger;



import org.telegram.tgnet.ConnectionsManager;
import org.telegram.tgnet.SerializedData;
import org.telegram.tgnet.tl.TL_aicompose;

import java.util.ArrayList;
import android.util.Base64;

public final class AiTonesController {

    public final int currentAccount;
    private final NativeAccountCache cache;

    public final ArrayList<TL_aicompose.AiComposeTone> tones = new ArrayList<>();
    public long hash;

    public boolean open;
    private boolean loadedLocal;

    public AiTonesController(int currentAccount) {
        this.currentAccount = currentAccount;
        cache = NativeAccountCache.get(currentAccount);
    }

    /** False once the slot's login changed after this controller was created (e.g. created before sign-in). */
    boolean belongsTo(LocalAccountSession login) {
        return cache.belongsTo(login);
    }

    public void retire() {
        requestId = -1;
        tones.clear();
        hash = requestedTime = 0;
        open = loadedLocal = false;
    }

    public void invalidate() {
        if (!cache.current()) return;
        requestedTime = 0;
        if (open) {
            load();
        }
    }

    private int requestId = -1;
    private long requestedTime = 0;
    public void request() {
        if (!cache.current()) return;
        if (requestId >= 0) return;
        if (System.currentTimeMillis() - requestedTime < 30 * 60 * 1000) return;
        final TL_aicompose.getTones req = new TL_aicompose.getTones();
        req.hash = hash;
        requestId = ConnectionsManager.getInstance(currentAccount).sendRequestTyped(req, AndroidUtilities::runOnUIThread, (tones, error) -> {
            if (!cache.current()) return;
            requestId = -1;
            requestedTime = System.currentTimeMillis();
            if (tones instanceof TL_aicompose.TL_tones) {
                MessagesController.getInstance(currentAccount).putUsers(tones.users, false);
                this.tones.clear();
                this.tones.addAll(((TL_aicompose.TL_tones) tones).tones);
                this.hash = ((TL_aicompose.TL_tones) tones).hash;
                save();
                notifyUpdate();
            } else if (tones instanceof TL_aicompose.TL_tonesNotModified) {

            } else {

            }
        });
    }

    public void cancel() {
        if (!cache.current()) return;
        if (requestId >= 0) {
            ConnectionsManager.getInstance(currentAccount).cancelRequest(requestId, true);
            requestId = -1;
        }
    }

    public boolean isLoading() {
        return requestId >= 0;
    }

    public void notifyUpdate() {
        if (!cache.current()) return;
        NotificationCenter.getInstance(currentAccount).postNotificationName(NotificationCenter.loadedAiComposeTones, this);
    }

    public void load() {
        if (!cache.current()) return;
        if (!loadedLocal) {
            loadedLocal = true;
            try {
                final String base64 = cache.preferences("ai_tones").getString("ai_styles", null);
                if (base64 != null) {
                    final SerializedData data = new SerializedData(Base64.decode(base64, Base64.DEFAULT));
                    final TL_aicompose.Tones tones = TL_aicompose.Tones.TLdeserialize(data, data.readInt32(true), true);
                    if (tones instanceof TL_aicompose.TL_tones) {
                        hash = ((TL_aicompose.TL_tones) tones).hash;
                        this.tones.clear();
                        this.tones.addAll(((TL_aicompose.TL_tones) tones).tones);
                    }
                }
            } catch (Exception e) {
                FileLog.e(e);
            }
        }
        request();
    }

    private void save() {
        if (!cache.current()) return;
        final TL_aicompose.TL_tones tones = new TL_aicompose.TL_tones();
        tones.hash = hash;
        tones.tones.addAll(this.tones);
        final SerializedData data = new SerializedData(tones.getObjectSize());
        tones.serializeToStream(data);
        cache.preferences("ai_tones").edit()
            .putString("ai_styles", Base64.encodeToString(data.toByteArray(), Base64.NO_WRAP))
            .apply();
    }

    public void edit(TL_aicompose.TL_aiComposeTone tone) {
        if (!cache.current()) return;
        for (int i = 0; i < tones.size(); ++i) {
            if (tones.get(i) instanceof TL_aicompose.TL_aiComposeTone && ((TL_aicompose.TL_aiComposeTone) tones.get(i)).id == tone.id) {
                tones.set(i, tone);
                notifyUpdate();
                break;
            }
        }
    }

    public int getSavedTonesCount() {
        int count = 0;
        for (int i = 0; i < tones.size(); ++i) {
            if (tones.get(i) instanceof TL_aicompose.TL_aiComposeTone) {
                count++;
            }
        }
        return count;
    }

    public void remove(TL_aicompose.AiComposeTone tone) {
        if (!cache.current()) return;
        tones.remove(tone);
        save();
        notifyUpdate();
    }

    public void unsave(TL_aicompose.AiComposeTone tone) {
        if (!cache.current()) return;
        remove(tone);

        final TL_aicompose.saveTone req = new TL_aicompose.saveTone();
        req.tone = TL_aicompose.InputAiComposeTone.from(tone);
        req.unsave = true;
        ConnectionsManager.getInstance(currentAccount).sendRequest(req, null);
    }

    public void add(TL_aicompose.AiComposeTone tone) {
        if (!cache.current()) return;
        boolean has = false;
        if (tone instanceof TL_aicompose.TL_aiComposeTone) {
            final long id = ((TL_aicompose.TL_aiComposeTone) tone).id;
            for (int i = 0; i < tones.size(); ++i) {
                if (tones.get(i) instanceof TL_aicompose.TL_aiComposeTone && ((TL_aicompose.TL_aiComposeTone) tones.get(i)).id == id) {
                    has = true;
                    break;
                }
            }
        }
        if (!has) {
            tones.add(0, tone);
            save();
            notifyUpdate();
        }
    }
}
