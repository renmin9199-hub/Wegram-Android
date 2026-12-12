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

public class OpenAttachedMenuBotReceiver extends Activity {
    public static final String ACTION = "com.tmessages.openshortcutbot";
    private static final String LEGACY_PROOF = "wegram_legacy_attached_bot_shortcut_proof";

    public static boolean isShortcutAction(Intent intent) {
        return intent != null && intent.getAction() != null && intent.getAction().startsWith(ACTION);
    }

    public static long getShortcutBotId(Intent intent) {
        if (intent == null) {
            return 0;
        }
        long botId = intent.getLongExtra("botId", 0);
        return botId > 0 && (ACTION + botId).equals(intent.getAction()) ? botId : 0;
    }

    static boolean attachLegacyShortcutProof(Intent intent, int account) {
        long botId = getShortcutBotId(intent);
        UserConfig config = UserConfig.getInstance(account);
        if (botId == 0 || !config.isClientActivated()) {
            return false;
        }
        byte[] proof = legacyProof(config, account, botId);
        if (proof == null) {
            return false;
        }
        intent.putExtra(LEGACY_PROOF, proof);
        return true;
    }

    private static byte[] legacyProof(UserConfig config, int account, long botId) {
        try {
            Mac mac = Mac.getInstance("HmacSHA256");
            mac.init(new SecretKeySpec(config.getNotificationSessionId().getBytes(StandardCharsets.UTF_8), "HmacSHA256"));
            String target = "legacy-attached-bot-shortcut:" + account + ":" + config.getClientUserId() + ":" + botId;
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
            if (!isShortcutAction(intent)) {
                return;
            }
            long botId = getShortcutBotId(intent);
            if (botId == 0) {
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
            if (Build.VERSION.SDK_INT < Build.VERSION_CODES.O && !NotificationAccountIdentity.isCurrent(intent, account)) {
                byte[] proof = intent.getByteArrayExtra(LEGACY_PROOF);
                byte[] expected = proof == null ? null : legacyProof(config, account, botId);
                if (expected == null || !MessageDigest.isEqual(expected, proof)) {
                    return;
                }
            }
            ApplicationLoader.postInitApplication();
            Intent launch = new Intent(this, LaunchActivity.class);
            launch.setAction(ACTION + botId);
            launch.putExtra("botId", botId);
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
