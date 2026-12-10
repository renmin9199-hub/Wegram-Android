package org.telegram.messenger;

import android.content.Context;
import android.content.SharedPreferences;
import android.os.Build;

import java.io.File;
import java.util.HashSet;
import java.util.regex.Matcher;
import java.util.regex.Pattern;

/** Retires the local sidecar previously used to gate Telegram's outgoing retry. */
final class LegacyForwardErrors {
    private static final String DONE = "retired_forward_errors_v1";
    private static final Pattern FILE_NAME = Pattern.compile("(wegram_forward_errors_-?[0-9]{1,19})\\.xml(?:\\.bak)?");

    private LegacyForwardErrors() {}

    static void cleanup(Context context) {
        try {
            SharedPreferences migrations = WegramLocal.settings("migrations", 0);
            if (migrations.getBoolean(DONE, false)) {
                return;
            }
            // Look up the retired preference files by name so logged-out owners are included.
            File directory = new File(context.getApplicationInfo().dataDir, "shared_prefs");
            String[] files = directory.list();
            if (files == null && directory.exists()) {
                return;
            }
            HashSet<String> retired = new HashSet<>();
            if (files != null) {
                for (String file : files) {
                    Matcher matcher = FILE_NAME.matcher(file);
                    if (matcher.matches()) {
                        retired.add(matcher.group(1));
                    }
                }
            }
            boolean cleared = true;
            for (String name : retired) {
                if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.N) {
                    cleared &= context.deleteSharedPreferences(name);
                } else {
                    SharedPreferences preferences = context.getSharedPreferences(name, Context.MODE_PRIVATE);
                    cleared &= WegramLocal.commitDeletion(preferences, preferences.edit().clear());
                }
            }
            if (cleared) {
                migrations.edit().putBoolean(DONE, true).apply();
            }
        } catch (RuntimeException e) {
            FileLog.e("Could not clean legacy forward error records");
        }
    }
}
