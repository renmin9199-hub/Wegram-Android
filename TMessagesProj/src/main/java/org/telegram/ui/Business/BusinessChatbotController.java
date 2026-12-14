package org.telegram.ui.Business;

import org.telegram.messenger.AndroidUtilities;
import org.telegram.messenger.MessagesController;
import org.telegram.messenger.NotificationCenter;
import org.telegram.messenger.UserConfig;
import org.telegram.messenger.LocalAccountSession;
import org.telegram.messenger.Utilities;
import org.telegram.tgnet.ConnectionsManager;
import org.telegram.tgnet.tl.TL_account;

import java.util.ArrayList;

public class BusinessChatbotController {

    private static volatile BusinessChatbotController[] Instance = new BusinessChatbotController[UserConfig.MAX_ACCOUNT_COUNT];
    private static final Object[] lockObjects = new Object[UserConfig.MAX_ACCOUNT_COUNT];
    static {
        for (int i = 0; i < UserConfig.MAX_ACCOUNT_COUNT; i++) {
            lockObjects[i] = new Object();
        }
    }
    private final LocalAccountSession accountLogin;

    public static void retire(int account) {
        synchronized (lockObjects[account]) {
            BusinessChatbotController old = Instance[account];
            Instance[account] = null;
            if (old == null) return;
            old.value = null;
            old.callbacks.clear();
        }
    }

    public static BusinessChatbotController getInstance(int num) {
        final LocalAccountSession login = LocalAccountSession.capture(num);
        BusinessChatbotController localInstance = Instance[num];
        if (localInstance == null || !localInstance.accountLogin.equals(login)) {
            synchronized (lockObjects[num]) {
                localInstance = Instance[num];
                if (localInstance == null || !localInstance.accountLogin.equals(login)) {
                    Instance[num] = localInstance = new BusinessChatbotController(num);
                }
            }
        }
        return localInstance;
    }

    private final int currentAccount;
    private BusinessChatbotController(int account) {
        this.currentAccount = account;
        accountLogin = LocalAccountSession.capture(account);
    }

    private long lastTime;
    private TL_account.connectedBots value;
    private ArrayList<Utilities.Callback<TL_account.connectedBots>> callbacks = new ArrayList<>();
    private boolean loading, loaded;

    public TL_account.connectedBots getValue() {
        return value;
    }

    public void load(Utilities.Callback<TL_account.connectedBots> callback) {
        if (!accountLogin.isCurrent()) return;
        if (callback != null) callbacks.add(callback);
        if (loading) return;
        if (System.currentTimeMillis() - lastTime > 1000 * 60 || !loaded) {
            loading = true;
            ConnectionsManager.getInstance(currentAccount).sendRequest(new TL_account.getConnectedBots(), (res, err) -> AndroidUtilities.runOnUIThread(() -> {
                if (!accountLogin.isCurrent()) return;
                loading = false;
                value = res instanceof TL_account.connectedBots ? (TL_account.connectedBots) res : null;
                if (value != null) {
                    MessagesController.getInstance(currentAccount).putUsers(value.users, false);
                }
                lastTime = System.currentTimeMillis();
                loaded = true;

                notifyUpdate();
            }));
        } else if (loaded) {
            notifyUpdate();
        }
    }

    public void notifyUpdate() {
        if (!accountLogin.isCurrent()) return;
        for (int i = 0; i < callbacks.size(); ++i) {
            if (callbacks.get(i) != null) {
                callbacks.get(i).run(value);
            }
        }
        callbacks.clear();

        NotificationCenter.getInstance(currentAccount).postNotificationName(NotificationCenter.updatedChatbot);
    }

    public void invalidate(boolean reload) {
        if (!accountLogin.isCurrent()) return;
        loaded = false;
        if (reload) {
            load(null);
        }
    }
}
