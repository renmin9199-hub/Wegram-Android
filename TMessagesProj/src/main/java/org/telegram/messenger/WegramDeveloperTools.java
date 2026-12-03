package org.telegram.messenger;

import android.content.Context;
import android.content.pm.ApplicationInfo;
import android.content.pm.PackageManager;

public final class WegramDeveloperTools {
    private static final String FLAG = "app.wegram.android.DEVELOPER_TOOLS";
    private static volatile Boolean enabled;

    private WegramDeveloperTools() {
    }

    public static boolean isEnabled(Context context) {
        if (context == null) {
            return false;
        }
        String packageName = context.getPackageName();
        if (!packageName.equals("app.wegram.android") && !packageName.startsWith("app.wegram.android.")) {
            return false;
        }
        Boolean cached = enabled;
        if (cached != null) {
            return cached;
        }
        try {
            ApplicationInfo app = context.getPackageManager().getApplicationInfo(packageName, PackageManager.GET_META_DATA);
            boolean activated = app.metaData != null && Boolean.TRUE.equals(app.metaData.get(FLAG));
            enabled = activated;
            return activated;
        } catch (PackageManager.NameNotFoundException e) {
            return false;
        }
    }
}
