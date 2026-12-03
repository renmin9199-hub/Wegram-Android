/*
 * This is the source code of Telegram for Android v. 5.x.x.
 * It is licensed under GNU GPL v. 2 or later.
 * You should have received a copy of the license in this archive (see LICENSE).
 *
 * Copyright Nikolai Kudashov, 2013-2018.
 */

package org.telegram.messenger;

import android.content.BroadcastReceiver;
import android.content.Context;
import android.content.Intent;
import android.content.SharedPreferences;
import android.os.Bundle;

import com.google.android.gms.auth.api.phone.SmsRetriever;
import com.google.android.gms.common.api.CommonStatusCodes;
import com.google.android.gms.common.api.Status;

import java.util.regex.Matcher;
import java.util.regex.Pattern;

public class SmsReceiver extends BroadcastReceiver {
    private static final int MIN_CODE_LENGTH = 3;
    private static final int MAX_CODE_LENGTH = 10;
    private static final Pattern CODE = Pattern.compile("(?<![A-Za-z0-9-])[0-9]+(?:-[0-9]+)*(?![A-Za-z0-9-])");

    @Override
    public void onReceive(Context context, Intent intent) {
        if (intent == null || !SmsRetriever.SMS_RETRIEVED_ACTION.equals(intent.getAction()) || !AndroidUtilities.isWaitingForSms()) {
            return;
        }
        try {
            Bundle extras = intent.getExtras();
            if (extras == null) return;
            Object status = extras.get(SmsRetriever.EXTRA_STATUS);
            if (!(status instanceof Status) || ((Status) status).getStatusCode() != CommonStatusCodes.SUCCESS) return;
            String code = extractCode(extras.getString(SmsRetriever.EXTRA_SMS_MESSAGE));
            if (code == null) return;

            SharedPreferences preferences = context.getSharedPreferences("mainconfig", Context.MODE_PRIVATE);
            String hash = preferences.getString("sms_hash", null);
            if (hash != null && !hash.isEmpty()) {
                preferences.edit().putString("sms_hash_code", hash + "|" + code).commit();
            }
            AndroidUtilities.runOnUIThread(() -> {
                if (AndroidUtilities.isWaitingForSms()) {
                    NotificationCenter.getGlobalInstance().postNotificationName(NotificationCenter.didReceiveSmsCode, code);
                }
            });
        } catch (RuntimeException e) {
            FileLog.e(e);
        }
    }

    static String extractCode(String message) {
        if (message == null) return null;
        Matcher matcher = CODE.matcher(message);
        if (!matcher.find()) return null;
        String code = matcher.group().replace("-", "");
        int length = code.length();
        return length >= MIN_CODE_LENGTH && length <= MAX_CODE_LENGTH ? code : null;
    }
}
