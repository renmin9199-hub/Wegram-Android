package org.telegram.messenger;

import android.content.Context;
import android.content.SharedPreferences;
import android.text.TextUtils;



import org.telegram.tgnet.SerializedData;
import org.telegram.tgnet.TLRPC;

import java.util.ArrayList;

public class AuthTokensHelper {

    public static synchronized ArrayList<TLRPC.TL_auth_loggedOut> getSavedLogOutTokens() {
        SharedPreferences preferences = ApplicationLoader.applicationContext.getSharedPreferences("saved_tokens", Context.MODE_PRIVATE);
        int count = preferences.getInt("count", 0);

        if (count == 0) {
            return null;
        }

        ArrayList<TLRPC.TL_auth_loggedOut> tokens = new ArrayList<>();
        for (int i = 0; i < count; i++) {
            String value = preferences.getString("log_out_token_" + i, "");
            if (TextUtils.isEmpty(value)) continue;
            SerializedData serializedData = null;
            try {
                serializedData = new SerializedData(Utilities.hexToBytes(value));
                TLRPC.TL_auth_loggedOut token = TLRPC.TL_auth_loggedOut.TLdeserialize(serializedData, serializedData.readInt32(true), true);
                if (token != null) {
                    tokens.add(token);
                }
            } catch (RuntimeException e) {
                FileLog.e("Could not decode a saved logout token");
            } finally {
                if (serializedData != null) serializedData.cleanup();
            }
        }

        return tokens;
    }

    public static synchronized void saveLogOutTokens(ArrayList<TLRPC.TL_auth_loggedOut> tokens) {
        SharedPreferences preferences = ApplicationLoader.applicationContext.getSharedPreferences("saved_tokens", Context.MODE_PRIVATE);
        ArrayList<TLRPC.TL_auth_loggedOut> activeTokens = new ArrayList<>();
        preferences.edit().clear().apply();
        int date = (int) (System.currentTimeMillis() / 1000L);
        for (int i = 0; i < Math.min(20, tokens.size()); i++) {
            activeTokens.add(tokens.get(i));
        }
        if (activeTokens.size() > 0) {
            SharedPreferences.Editor editor = preferences.edit();
            editor.putInt("count", activeTokens.size());
            for (int i = 0; i < activeTokens.size(); i++) {
                SerializedData data = new SerializedData(activeTokens.get(i).getObjectSize());
                activeTokens.get(i).serializeToStream(data);
                editor.putString("log_out_token_" + i, Utilities.bytesToHex(data.toByteArray()));
            }
            editor.apply();
            //   BackupAgent.requestBackup(ApplicationLoader.applicationContext);
        }
    }

    public static synchronized ArrayList<TLRPC.TL_auth_authorization> getSavedLogInTokens() {
        SharedPreferences preferences = ApplicationLoader.applicationContext.getSharedPreferences("saved_tokens_login", Context.MODE_PRIVATE);
        int count = preferences.getInt("count", 0);

        if (count == 0) {
            return null;
        }

        ArrayList<TLRPC.TL_auth_authorization> tokens = new ArrayList<>();
        for (int i = 0; i < count; i++) {
            String value = preferences.getString("log_in_token_" + i, "");
            TLRPC.TL_auth_authorization token = decodeLogInToken(value);
            if (token != null) tokens.add(token);
        }

        return tokens;
    }

    private static TLRPC.TL_auth_authorization decodeLogInToken(String value) {
        SerializedData data = null;
        try {
            data = new SerializedData(Utilities.hexToBytes(value));
            TLRPC.auth_Authorization token = TLRPC.auth_Authorization.TLdeserialize(data, data.readInt32(true), true);
            return token instanceof TLRPC.TL_auth_authorization ? (TLRPC.TL_auth_authorization) token : null;
        } catch (RuntimeException e) {
            FileLog.e("Could not decode a saved login authorization");
            return null;
        } finally {
            if (data != null) data.cleanup();
        }
    }

    static synchronized boolean clearDeletedLogInTokens(long userId) {
        if (userId <= 0) return false;
        SharedPreferences preferences = ApplicationLoader.applicationContext.getSharedPreferences("saved_tokens_login", Context.MODE_PRIVATE);
        SharedPreferences.Editor editor = preferences.edit();
        int count = preferences.getInt("count", 0);
        int retained = 0;
        for (int i = 0; i < count; i++) {
            String value = preferences.getString("log_in_token_" + i, null);
            if (value == null) continue;
            TLRPC.TL_auth_authorization token = decodeLogInToken(value);
            if (token != null && token.user != null && token.user.id == userId) continue;
            // Keep unknown records too because their owner cannot be established.
            editor.putString("log_in_token_" + retained++, value);
        }
        for (int i = retained; i < count; i++) editor.remove("log_in_token_" + i);
        return WegramLocal.commitDeletion(preferences, editor.putInt("count", retained));
    }

    public static synchronized void saveLogInToken(TLRPC.TL_auth_authorization token) {
        ArrayList<TLRPC.TL_auth_authorization> tokens = getSavedLogInTokens();
        if (tokens == null) {
            tokens = new ArrayList<>();
        }
        tokens.add(0, token);
        saveLogInTokens(tokens);
    }

    private static void saveLogInTokens(ArrayList<TLRPC.TL_auth_authorization> tokens) {
        SharedPreferences preferences = ApplicationLoader.applicationContext.getSharedPreferences("saved_tokens_login", Context.MODE_PRIVATE);
        ArrayList<TLRPC.TL_auth_authorization> activeTokens = new ArrayList<>();
        preferences.edit().clear().apply();
        for (int i = 0; i < Math.min(20, tokens.size()); i++) {
            activeTokens.add(tokens.get(i));
        }
        if (activeTokens.size() > 0) {
            SharedPreferences.Editor editor = preferences.edit();
            editor.putInt("count", activeTokens.size());
            for (int i = 0; i < activeTokens.size(); i++) {
                SerializedData data = new SerializedData(activeTokens.get(i).getObjectSize());
                activeTokens.get(i).serializeToStream(data);
                editor.putString("log_in_token_" + i, Utilities.bytesToHex(data.toByteArray()));
            }
            editor.apply();
            BackupAgent.requestBackup();
        }
    }

    public static synchronized void addLogOutToken(TLRPC.TL_auth_loggedOut response) {
        SharedPreferences preferences = ApplicationLoader.applicationContext.getSharedPreferences("saved_tokens", Context.MODE_PRIVATE);
        int count = preferences.getInt("count", 0);
        SerializedData data = new SerializedData(response.getObjectSize());
        response.serializeToStream(data);
        SharedPreferences.Editor editor = preferences.edit();
        if (count >= 20) {
            // Keep the 19 newest non-empty tokens so a missing slot never becomes an undecodable entry.
            ArrayList<String> kept = new ArrayList<>();
            for (int i = count - 1; i >= 0 && kept.size() < 19; i--) {
                String value = preferences.getString("log_out_token_" + i, null);
                if (!TextUtils.isEmpty(value)) kept.add(0, value);
            }
            editor.clear();
            for (int i = 0; i < kept.size(); i++) {
                editor.putString("log_out_token_" + i, kept.get(i));
            }
            count = kept.size();
        }
        editor.putString("log_out_token_" + count, Utilities.bytesToHex(data.toByteArray())).putInt("count", count + 1).apply();
        data.cleanup();
        BackupAgent.requestBackup();
    }

    public static synchronized void clearLogInTokens() {
        ApplicationLoader.applicationContext.getSharedPreferences("saved_tokens_login", Context.MODE_PRIVATE).edit().clear().apply();
        ApplicationLoader.applicationContext.getSharedPreferences("saved_tokens", Context.MODE_PRIVATE).edit().clear().apply();
    }
}
