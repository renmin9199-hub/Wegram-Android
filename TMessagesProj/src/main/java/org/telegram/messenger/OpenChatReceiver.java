/*
 * This is the source code of Telegram for Android v. 5.x.x.
 * It is licensed under GNU GPL v. 2 or later.
 * You should have received a copy of the license in this archive (see LICENSE).
 *
 * Copyright Nikolai Kudashov, 2013-2018.
 */

package org.telegram.messenger;

import android.app.Activity;
import android.content.Intent;
import android.os.Build;
import android.os.Bundle;

import org.telegram.ui.LaunchActivity;

import java.nio.charset.StandardCharsets;
import java.security.GeneralSecurityException;
import java.security.MessageDigest;

import javax.crypto.Mac;
import javax.crypto.spec.SecretKeySpec;

public class OpenChatReceiver extends Activity {
    private static final String ACTION_PREFIX = "com.tmessages.openchat";
    private static final String LEGACY_PROOF = "wegram_legacy_chat_shortcut_proof";

    public static boolean isOpenChatAction(Intent intent) {
        return intent != null && intent.getAction() != null && intent.getAction().startsWith(ACTION_PREFIX);
    }

    static boolean attachLegacyShortcutProof(Intent intent, int account) {
        UserConfig config = UserConfig.getInstance(account);
        if (!config.isClientActivated()) {
            return false;
        }
        byte[] proof = legacyProof(config, account, intent.getLongExtra("chatId", 0),
                intent.getLongExtra("userId", 0), intent.getIntExtra("encId", 0));
        if (proof == null) {
            return false;
        }
        intent.putExtra(LEGACY_PROOF, proof);
        return true;
    }

    private static byte[] legacyProof(UserConfig config, int account, long chatId, long userId, int encId) {
        try {
            Mac mac = Mac.getInstance("HmacSHA256");
            mac.init(new SecretKeySpec(config.getNotificationSessionId().getBytes(StandardCharsets.UTF_8), "HmacSHA256"));
            String target = "legacy-chat-shortcut:" + account + ":" + config.getClientUserId()
                    + ":" + chatId + ":" + userId + ":" + encId;
            return mac.doFinal(target.getBytes(StandardCharsets.UTF_8));
        } catch (GeneralSecurityException e) {
            FileLog.e(e);
            return null;
        }
    }

    @Override
    protected void onCreate(Bundle savedInstanceState) {
        super.onCreate(savedInstanceState);
        Intent intent = getIntent();
        try {
            if (!isOpenChatAction(intent)) {
                return;
            }
            int account = intent.getIntExtra("currentAccount", -1);
            if (!UserConfig.isValidAccount(account) || NotificationAccountIdentity.isStale(intent)) {
                return;
            }
            UserConfig config = UserConfig.getInstance(account);
            long owner = config.getClientUserId();
            long generation = config.getLocalDataSession(owner);
            if (generation == 0) {
                return;
            }
            long chatId = intent.getLongExtra("chatId", intent.getIntExtra("chatId", 0));
            long userId = intent.getLongExtra("userId", intent.getIntExtra("userId", 0));
            int encId = intent.getIntExtra("encId", 0);
            if (chatId < 0 || userId < 0 || encId < 0
                    || (chatId > 0 ? 1 : 0) + (userId > 0 ? 1 : 0) + (encId > 0 ? 1 : 0) != 1) {
                return;
            }
            if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O && !NotificationAccountIdentity.isCurrent(intent, account)) {
                byte[] proof = intent.getByteArrayExtra(LEGACY_PROOF);
                byte[] expected = proof != null ? legacyProof(config, account, chatId, userId, encId) : null;
                if (expected == null || !MessageDigest.isEqual(expected, proof)) {
                    return;
                }
            }
            ApplicationLoader.postInitApplication();
            Intent launch = new Intent(this, LaunchActivity.class);
            launch.setAction(ACTION_PREFIX + ".shortcut");
            launch.putExtra("chatId", chatId);
            launch.putExtra("userId", userId);
            launch.putExtra("encId", encId);
            NotificationAccountIdentity.attach(launch, account);
            if (config.getLocalDataSession(owner) == generation) {
                startActivity(launch);
            }
        } catch (RuntimeException e) {
            FileLog.e(e);
        } finally {
            finish();
        }
    }
}
