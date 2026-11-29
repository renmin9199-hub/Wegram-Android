/* SPDX-License-Identifier: GPL-2.0-or-later */
package org.telegram.messenger;

import android.content.Context;
import android.content.pm.PackageInfo;
import android.content.pm.PackageManager;
import android.content.pm.Signature;
import android.os.Build;
import android.util.Base64;

import java.nio.charset.StandardCharsets;
import java.security.MessageDigest;
import java.util.Locale;

/** The installed app's identity for local SMS Retriever matching. */
final class SmsAppHash {
    private static volatile String cachedHash;

    private SmsAppHash() {
    }

    static String get() {
        if (cachedHash != null) {
            return cachedHash;
        }
        final Context context = ApplicationLoader.applicationContext;
        if (context == null) {
            return "";
        }
        try {
            final String packageName = context.getPackageName();
            final Signature[] signatures;
            if (Build.VERSION.SDK_INT >= 28) {
                final PackageInfo info = context.getPackageManager().getPackageInfo(packageName, PackageManager.GET_SIGNING_CERTIFICATES);
                signatures = info.signingInfo == null ? null : info.signingInfo.getApkContentsSigners();
            } else {
                final PackageInfo info = context.getPackageManager().getPackageInfo(packageName, PackageManager.GET_SIGNATURES);
                signatures = info.signatures;
            }
            if (signatures == null || signatures.length != 1) {
                return "";
            }
            // Google SMS Retriever: SHA-256(package + space + certificate hex),
            // then the first 11 Base64 characters. This is not sent to a server
            // as a claim about which verification SMS it should generate.
            // https://developers.google.com/identity/sms-retriever/verify
            final String identity = packageName + " " + signatures[0].toCharsString().toLowerCase(Locale.US);
            final byte[] digest = MessageDigest.getInstance("SHA-256").digest(identity.getBytes(StandardCharsets.UTF_8));
            cachedHash = Base64.encodeToString(digest, Base64.NO_PADDING | Base64.NO_WRAP).substring(0, 11);
            return cachedHash;
        } catch (Exception error) {
            FileLog.e(error);
            return "";
        }
    }
}
