package org.telegram.ui;

import android.text.TextUtils;

import org.telegram.messenger.AndroidUtilities;
import org.telegram.messenger.R;
import org.telegram.messenger.UserObject;
import org.telegram.messenger.WegramDisplayPreferences;
import org.telegram.tgnet.TLRPC;
import org.telegram.ui.ActionBar.BaseFragment;
import org.telegram.ui.Components.BulletinFactory;

final class WegramProfileUserId {
    private WegramProfileUserId() {}

    static long resolve(BaseFragment page, int account, long owner, long target, TLRPC.User user) {
        if (!WegramDisplayPreferences.showUserId() || page.isFinished
                || account != page.getCurrentAccount() || owner <= 0
                || owner != page.getUserConfig().getClientUserId()
                || target <= 0 || UserObject.isDeleted(user) || user.id != target) {
            return 0;
        }
        return target;
    }

    static void copy(BaseFragment page, long id, CharSequence displayed) {
        if (id <= 0 || !TextUtils.equals(Long.toString(id), displayed) || page.getParentActivity() == null) {
            return;
        }
        if (AndroidUtilities.addToClipboard(displayed)) {
            BulletinFactory.of(page).createCopyBulletin(
                    WegramUi.text(page.getContext(), R.string.WgProfileUserIdCopied)).show();
        }
    }
}
