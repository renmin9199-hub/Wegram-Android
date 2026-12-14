package org.telegram.messenger;

import android.content.Context;
import android.content.SharedPreferences;

public class SharedPrefsHelper {
    private static String webViewKey(LocalAccountSession login, long botId) {
        return "confirm_shown_" + login.account() + "_" + login.owner() + "_" + botId;
    }

    private static SharedPreferences webViewBotsPrefs;

    public static void init(Context ctx) {
        webViewBotsPrefs = ctx.getSharedPreferences("webview_bots", Context.MODE_PRIVATE);
    }

    public static boolean isWebViewConfirmShown(int currentAccount, long botId) {
        LocalAccountSession login = LocalAccountSession.capture(currentAccount);
        return login.isCurrent() && webViewBotsPrefs.getBoolean(webViewKey(login, botId), false);
    }

    public static void setWebViewConfirmShown(int currentAccount, long botId, boolean shown) {
        LocalAccountSession login = LocalAccountSession.capture(currentAccount);
        if (login.isCurrent()) webViewBotsPrefs.edit().putBoolean(webViewKey(login, botId), shown).apply();
    }

    public static void cleanupAccount(int account) {
        if (webViewBotsPrefs != null) {
            SharedPreferences.Editor editor = webViewBotsPrefs.edit();
            for (String key : webViewBotsPrefs.getAll().keySet()) {
                if (key.startsWith("confirm_shown_" + account + "_")) {
                    editor.remove(key);
                }
            }
            editor.apply();
        }
    }

    public static SharedPreferences getWebViewBotsPrefs() {
        return webViewBotsPrefs;
    }
}
