package org.telegram.ui.bots;

import android.os.Looper;

import org.telegram.messenger.AndroidUtilities;
import org.telegram.ui.ActionBar.BottomSheetTabs;
import org.telegram.ui.web.AccountWebViewProfile;

/** Called after UserConfig retires the login. All owners are checked again on the UI thread. */
public final class BotAccountState {
    private BotAccountState() {}

    /** Called by the durable account-deletion queue. Never invoked for ordinary logout. */
    public static boolean clearDeletedOwner(long owner) {
        return BotStorage.clearDeletedOwner(owner) & BotBiometry.clearDeletedOwner(owner);
    }

    public static void onLogout(int account) {
        if (Looper.myLooper() != Looper.getMainLooper()) {
            AndroidUtilities.runOnUIThread(() -> onLogout(account));
            return;
        }
        BotLocation.forgetRetired(account);
        BotBiometry.forgetRetired(account);
        BotDownloads.forgetRetired(account);
        BottomSheetTabs.forgetRetired(account);
        AccountWebViewProfile.onLogout(account);
    }
}
