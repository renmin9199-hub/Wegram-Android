package org.telegram.messenger;

import android.content.Context;
import android.content.pm.ApplicationInfo;
import android.content.pm.PackageInfo;
import android.content.pm.PackageManager;
import android.os.Process;

import com.google.android.gms.common.GoogleSignatureVerifier;

import java.util.HashSet;
import java.util.Set;

/**
 * Validates which callers are allowed to use the MediaBrowserService.
 * System media clients may carry OEM signatures. Other allowlisted clients
 * need a verified Google signature or an existing privileged media permission.
 */
public final class PackageValidator {

    private PackageValidator() {}

    private static final Set<String> KNOWN_PACKAGES = new HashSet<>();

    static {
        // Android Auto (projection mode)
        KNOWN_PACKAGES.add("com.google.android.projection.gearhead");
        // Android Automotive OS embedded media client
        KNOWN_PACKAGES.add("com.android.car.media");
        KNOWN_PACKAGES.add("com.android.car.carlauncher");
        // Wear OS
        KNOWN_PACKAGES.add("com.google.android.wearable.app");
        KNOWN_PACKAGES.add("com.google.android.wearable.media.sessions");
        // Google Assistant
        KNOWN_PACKAGES.add("com.google.android.googlequicksearchbox");
        KNOWN_PACKAGES.add("com.google.android.apps.gsa.staticplugins");
        // Bluetooth media browser
        KNOWN_PACKAGES.add("com.google.android.bluetooth");
    }

    public static boolean isKnownCaller(Context context, String callerPackageName, int callerUid) {
        if (callerPackageName == null) return false;
        if (callerUid == Process.SYSTEM_UID || callerUid == Process.myUid()) return true;
        PackageManager pm = context.getPackageManager();
        try {
            PackageInfo info = pm.getPackageInfo(callerPackageName, PackageManager.GET_SIGNATURES);
            if (info.applicationInfo == null || info.applicationInfo.uid != callerUid) return false;
            if (pm.checkPermission("android.permission.MEDIA_CONTENT_CONTROL", callerPackageName) == PackageManager.PERMISSION_GRANTED
                    || pm.checkPermission("android.permission.BIND_NOTIFICATION_LISTENER_SERVICE", callerPackageName) == PackageManager.PERMISSION_GRANTED) {
                return true;
            }
            if (!KNOWN_PACKAGES.contains(callerPackageName)) return false;
            if ((info.applicationInfo.flags & (ApplicationInfo.FLAG_SYSTEM | ApplicationInfo.FLAG_UPDATED_SYSTEM_APP)) != 0) return true;
            // Verify the installed signer locally, without a network or Play services request in onGetRoot.
            return callerPackageName.startsWith("com.google.android.")
                    && GoogleSignatureVerifier.getInstance(context).isGooglePublicSignedPackage(info);
        } catch (PackageManager.NameNotFoundException | RuntimeException | LinkageError unavailable) {
            return false;
        }
    }
}
