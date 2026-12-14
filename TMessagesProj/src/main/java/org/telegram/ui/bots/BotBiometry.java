package org.telegram.ui.bots;

import org.telegram.messenger.LocalAccountSession;
import org.telegram.messenger.WegramLocal;

import android.app.Activity;
import android.content.Context;
import android.content.SharedPreferences;
import android.os.Build;
import android.security.keystore.KeyGenParameterSpec;
import android.security.keystore.KeyProperties;
import android.text.TextUtils;
import android.util.Log;
import android.util.LongSparseArray;
import android.util.Pair;

import androidx.annotation.NonNull;
import androidx.annotation.Nullable;
import androidx.annotation.RequiresApi;
import androidx.appcompat.view.WindowCallbackWrapper;
import androidx.biometric.BiometricManager;
import androidx.biometric.BiometricPrompt;
import androidx.core.content.ContextCompat;
import androidx.fragment.app.Fragment;
import androidx.fragment.app.FragmentActivity;
import androidx.fragment.app.FragmentManager;
import androidx.lifecycle.Lifecycle;
import androidx.lifecycle.LifecycleRegistry;

import org.json.JSONException;
import org.json.JSONObject;
import org.telegram.messenger.AndroidUtilities;
import org.telegram.messenger.ApplicationLoader;
import org.telegram.messenger.FileLog;
import org.telegram.messenger.LocaleController;
import org.telegram.messenger.MessagesController;
import org.telegram.messenger.MessagesStorage;
import org.telegram.messenger.R;
import org.telegram.messenger.SRPHelper;
import org.telegram.messenger.UserConfig;
import org.telegram.messenger.UserObject;
import org.telegram.messenger.Utilities;
import org.telegram.tgnet.TLRPC;
import org.telegram.ui.Components.Text;
import org.telegram.ui.LaunchActivity;

import java.nio.charset.StandardCharsets;
import java.security.KeyPairGenerator;
import java.security.KeyStore;
import java.security.NoSuchAlgorithmException;
import java.security.NoSuchProviderException;
import java.security.SecureRandom;
import java.util.ArrayList;
import java.util.HashMap;
import java.util.Map;
import java.util.WeakHashMap;
import java.util.concurrent.Executor;

import javax.crypto.Cipher;
import javax.crypto.KeyGenerator;
import javax.crypto.SecretKey;
import javax.crypto.spec.IvParameterSpec;

public class BotBiometry {

    public static final String PREF = "bot_biometry";
    private final LocalAccountSession login;

    static void forgetRetired(int account) {
        instances.values().removeIf(value -> value.currentAccount == account && !value.login.isCurrent());
    }

    public final Context context;
    public final int currentAccount;
    public final long botId;

    public boolean disabled;
    public boolean access_granted;
    public boolean access_requested;

    private String encrypted_token;
    private String iv;

    private final static WeakHashMap<Pair<Integer, Long>, BotBiometry> instances = new WeakHashMap<>();

    public static BotBiometry get(Context context, int currentAccount, long botId) {
        final Pair<Integer, Long> key = new Pair<>(currentAccount, botId);
        BotBiometry instance = instances.get(key);
        if (instance == null || !instance.login.isCurrent()) {
            instances.put(key, instance = new BotBiometry(context, currentAccount, botId));
        }
        return instance;
    }

    private BotBiometry(Context context, int currentAccount, long botId) {
        this.context = context;
        this.currentAccount = currentAccount;
        this.login = LocalAccountSession.capture(currentAccount);
        this.botId = botId;
        load();
    }

    public void load() {
        if (!login.isCurrent()) return;
        SharedPreferences prefs = WegramLocal.settings(PREF, login.owner());
        this.encrypted_token = prefs.getString(String.valueOf(botId), null);
        this.iv = prefs.getString(String.valueOf(botId)+"_iv", null);
        this.access_granted = this.encrypted_token != null;
        this.access_requested = this.access_granted || prefs.getBoolean(botId + "_requested", false);
        this.disabled = prefs.getBoolean(botId + "_disabled", false);
    }

    public boolean asked() {
        return login.isCurrent() && access_requested;
    }

    public boolean granted() {
        return login.isCurrent() && access_granted;
    }

    public void setGranted(boolean granted) {
        if (!login.isCurrent()) return;
        this.access_requested = true;
        this.access_granted = granted;
        save();
    }

    @Nullable
    public static String getAvailableType(Context context) {
        try {
            BiometricManager manager = BiometricManager.from(context);
            if (manager == null) return null;
            if (manager.canAuthenticate(BiometricManager.Authenticators.BIOMETRIC_STRONG) != BiometricManager.BIOMETRIC_SUCCESS) {
                return null;
            }
        } catch (Exception e) {
            FileLog.e(e);
            return null;
        }
        return "unknown";
    }

    private BiometricPrompt prompt;

    public void requestToken(String reason, Utilities.Callback2<Boolean, String> whenDecrypted) {
        if (!login.isCurrent()) return;
        prompt(reason, true, null, (success, result, cryptoObject) -> {
            if (!login.isCurrent()) return;
            String token = null;
            if (result != null) {
                try {
                    if (Build.VERSION.SDK_INT < Build.VERSION_CODES.M) {
                        token = encrypted_token;
                    } else {
                        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
                            cryptoObject = makeCryptoObject(true);
                        }
                        if (cryptoObject != null) {
                            if (!TextUtils.isEmpty(encrypted_token)) {
                                token = new String(cryptoObject.getCipher().doFinal(Utilities.hexToBytes(encrypted_token)), StandardCharsets.UTF_8);
                            } else {
                                token = encrypted_token;
                            }
                        } else {
                            if (!TextUtils.isEmpty(encrypted_token)) {
                                throw new RuntimeException("No cryptoObject found");
                            }
                        }
                    }
                } catch (Exception e) {
                    FileLog.e(e);
                    result = null;
                    success = false;
                }
            }
            whenDecrypted.run(success, token);
        });
    }

    public void updateToken(String reason, String token, Utilities.Callback<Boolean> whenDone) {
        if (!login.isCurrent()) return;
        prompt(reason, false, token, (success, result, cryptoObject) -> {
            if (!login.isCurrent()) return;
            if (result != null) {
                try {
                    if (TextUtils.isEmpty(token)) {
                        encrypted_token = null;
                        iv = null;
                    } else if (Build.VERSION.SDK_INT < Build.VERSION_CODES.M) {
                        encrypted_token = token;
                        iv = null;
                    } else {
                        if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
                            cryptoObject = makeCryptoObject(false);
                        }
                        if (cryptoObject != null) {
                            encrypted_token = Utilities.bytesToHex(cryptoObject.getCipher().doFinal(token.getBytes(StandardCharsets.UTF_8)));
                            iv = Utilities.bytesToHex(cryptoObject.getCipher().getIV());
                        } else {
                            throw new RuntimeException("No cryptoObject found");
                        }
                    }
                    save();
                } catch (Exception e) {
                    FileLog.e(e);
                    success = false;
                }
            }
            whenDone.run(success);
        });
    }

    private void initPrompt() {
        if (prompt != null) return;
        final Executor executor = ContextCompat.getMainExecutor(context);
        prompt = new BiometricPrompt(LaunchActivity.instance, executor, new BiometricPrompt.AuthenticationCallback() {
            @Override
            public void onAuthenticationError(int errorCode, @NonNull CharSequence errString) {
                FileLog.d("BotBiometry onAuthenticationError " + errorCode + " \"" + errString + "\"");
                if (callback != null) {
                    Utilities.Callback2<Boolean, BiometricPrompt.AuthenticationResult> thisCallback = callback;
                    callback = null;
                    thisCallback.run(false, null);
                }
            }

            @Override
            public void onAuthenticationSucceeded(@NonNull BiometricPrompt.AuthenticationResult result) {
                FileLog.d("BotBiometry onAuthenticationSucceeded");
                if (callback != null) {
                    Utilities.Callback2<Boolean, BiometricPrompt.AuthenticationResult> thisCallback = callback;
                    callback = null;
                    thisCallback.run(true, result);
                }
            }

            @Override
            public void onAuthenticationFailed() {
                FileLog.d("BotBiometry onAuthenticationFailed");
//                if (callback != null) {
//                    Utilities.Callback<BiometricPrompt.AuthenticationResult> thisCallback = callback;
//                    callback = null;
//                    thisCallback.run(null);
//                }
            }
        });
    }

    private BiometricPrompt.CryptoObject makeCryptoObject(boolean decrypt) {
        try {
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.M) {
                Cipher cipher = getCipher();
                SecretKey secretKey = getSecretKey();
                if (decrypt) {
                    cipher.init(Cipher.DECRYPT_MODE, secretKey, new IvParameterSpec(Utilities.hexToBytes(iv)));
                } else {
                    cipher.init(Cipher.ENCRYPT_MODE, secretKey);
                }
                return new BiometricPrompt.CryptoObject(cipher);
            }
        } catch (Exception e) {
            FileLog.e(e);
        }
        return null;
    }

    private Utilities.Callback2<Boolean, BiometricPrompt.AuthenticationResult> callback;
    private void prompt(
        String text,
        boolean decrypt,
        String token,
        Utilities.Callback3<Boolean, BiometricPrompt.AuthenticationResult, BiometricPrompt.CryptoObject> whenDone
    ) {
        this.callback = null;
        try {
            initPrompt();
        } catch (Exception e) {
            FileLog.e(e);
            whenDone.run(false, null, null);
            return;
        }
        BiometricPrompt.CryptoObject cryptoObject = makeCryptoObject(decrypt);
        final TLRPC.User bot = MessagesController.getInstance(currentAccount).getUser(botId);
        final BiometricPrompt.PromptInfo.Builder promptInfoBuilder = new BiometricPrompt.PromptInfo.Builder()
            .setTitle(UserObject.getUserName(bot))
            .setNegativeButtonText(LocaleController.getString(R.string.Back))
            .setAllowedAuthenticators(BiometricManager.Authenticators.BIOMETRIC_STRONG);
        if (!TextUtils.isEmpty(text)) {
            promptInfoBuilder.setDescription(text);
        }
        final BiometricPrompt.PromptInfo promptInfo = promptInfoBuilder.build();
        if (cryptoObject != null && !decrypt && Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
            try {
                if (TextUtils.isEmpty(token)) {
                    encrypted_token = null;
                } else if (Build.VERSION.SDK_INT < Build.VERSION_CODES.M) {
                    encrypted_token = token;
                } else {
                    encrypted_token = Utilities.bytesToHex(cryptoObject.getCipher().doFinal(token.getBytes(StandardCharsets.UTF_8)));
                    iv = Utilities.bytesToHex(cryptoObject.getCipher().getIV());
                }
                save();
                whenDone.run(true, null, null);
                return;
            } catch (Exception e) {
                FileLog.e(e);
            }
            cryptoObject = makeCryptoObject(decrypt);
        }
        final BiometricPrompt.CryptoObject capturedCryptoObject = (cryptoObject != null && Build.VERSION.SDK_INT < Build.VERSION_CODES.R) ? cryptoObject : null;
        this.callback = (success, result) -> whenDone.run(success, result, capturedCryptoObject);
        if (cryptoObject != null && Build.VERSION.SDK_INT < Build.VERSION_CODES.R) {
            prompt.authenticate(promptInfo, cryptoObject);
        } else {
            prompt.authenticate(promptInfo);
        }
    }

    private static KeyStore keyStore;

    @RequiresApi(api = Build.VERSION_CODES.M)
    private SecretKey getSecretKey() throws Exception {
        synchronized (BotBiometry.class) {
            if (!login.isCurrent()) throw new IllegalStateException("Login changed");
            return loadOrCreateKey();
        }
    }

    @RequiresApi(api = Build.VERSION_CODES.M)
    private SecretKey loadOrCreateKey() throws Exception {
        if (keyStore == null) {
            KeyStore store = KeyStore.getInstance("AndroidKeyStore");
            store.load(null);
            keyStore = store;
        }
        String alias = keyAlias(login.owner(), botId);
        if (keyStore.containsAlias(alias)) {
            return ((SecretKey) keyStore.getKey(alias, null));
        } else {
            KeyGenParameterSpec.Builder keygenBuilder = new KeyGenParameterSpec.Builder(
                    alias,
                    KeyProperties.PURPOSE_ENCRYPT | KeyProperties.PURPOSE_DECRYPT
            );
            keygenBuilder.setBlockModes(KeyProperties.BLOCK_MODE_CBC);
            keygenBuilder.setEncryptionPaddings(KeyProperties.ENCRYPTION_PADDING_PKCS7);
            keygenBuilder.setUserAuthenticationRequired(true);
            if (Build.VERSION.SDK_INT >= Build.VERSION_CODES.R) {
                keygenBuilder.setUserAuthenticationParameters(60, KeyProperties.AUTH_BIOMETRIC_STRONG);
            }
            if (Build.VERSION.SDK_INT >= 24) {
                keygenBuilder.setInvalidatedByBiometricEnrollment(true);
            }
            KeyGenerator keyGenerator = KeyGenerator.getInstance(
                    KeyProperties.KEY_ALGORITHM_AES,
                    "AndroidKeyStore"
            );
            keyGenerator.init(keygenBuilder.build());
            return keyGenerator.generateKey();
        }
    }

    private Cipher getCipher() throws Exception {
        return Cipher.getInstance(
                KeyProperties.KEY_ALGORITHM_AES + "/"
                + KeyProperties.BLOCK_MODE_CBC + "/"
                + KeyProperties.ENCRYPTION_PADDING_PKCS7
        );
    }

    public JSONObject getStatus() throws JSONException {
        JSONObject object = new JSONObject();
        if (!login.isCurrent()) return object;
        final String availableType = getAvailableType(context);
        if (availableType != null) {
            object.put("available", true);
            object.put("type", availableType);
        } else {
            object.put("available", false);
        }
        object.put("access_requested", access_requested);
        object.put("access_granted", access_granted && !disabled);
        object.put("token_saved", !TextUtils.isEmpty(encrypted_token));
        object.put("device_id", getDeviceId(context, currentAccount, botId));
        return object;
    }

    public static String getDeviceId(Context context, int currentAccount, long botId) {
        LocalAccountSession login = LocalAccountSession.capture(currentAccount);
        if (!login.isCurrent()) return "";
        final SharedPreferences prefs = WegramLocal.settings(PREF, login.owner());
        String deviceId = prefs.getString("device_id" + botId, null);
        if (deviceId == null) {
            byte[] bytes = new byte[32];
            new SecureRandom().nextBytes(bytes);
            prefs.edit().putString("device_id" + botId, deviceId = Utilities.bytesToHex(bytes)).apply();
        }
        return deviceId;
    }

    public void save() {
        if (!login.isCurrent()) return;
        final SharedPreferences prefs = WegramLocal.settings(PREF, login.owner());
        final SharedPreferences.Editor edit = prefs.edit();
        if (access_requested) {
            edit.putBoolean(botId + "_requested", true);
        } else {
            edit.remove(botId + "_requested");
        }
        if (access_granted) {
            edit.putString(String.valueOf(botId), encrypted_token == null ? "" : encrypted_token);
            edit.putString(String.valueOf(botId)+"_iv", iv == null ? "" : iv);
        } else {
            edit.remove(String.valueOf(botId));
            edit.remove(String.valueOf(botId)+"_iv");
        }
        if (disabled) {
            edit.putBoolean(botId + "_disabled", true);
        } else {
            edit.remove(botId + "_disabled");
        }
        edit.apply();
    }

    public static class Bot {
        private Bot(TLRPC.User user, boolean disabled) {
            this.user = user;
            this.disabled = disabled;
        }
        public TLRPC.User user;
        public boolean disabled;
    }

    public static void getBots(
        Context context,
        int currentAccount,
        Utilities.Callback<ArrayList<Bot>> whenDone
    ) {
        if (whenDone == null) return;

        LocalAccountSession login = LocalAccountSession.capture(currentAccount);
        if (!login.isCurrent()) {
            whenDone.run(new ArrayList<>());
            return;
        }
        final SharedPreferences prefs = WegramLocal.settings(PREF, login.owner());

        final ArrayList<Long> botIds = new ArrayList<>();
        final Map<String, ?> values = prefs.getAll();
        for (Map.Entry<String, ?> entry : values.entrySet()) {
            final String key = entry.getKey();
            if (!key.endsWith("_requested")) continue;
            long botId;
            try {
                botId = Long.parseLong(key.substring(0, key.length() - "_requested".length()));
            } catch (Exception e) {
                FileLog.e(e);
                continue;
            }
            botIds.add(botId);
        }

        final HashMap<Long, Boolean> botEnabled = new HashMap<>();
        for (long botId : botIds) {
            final BotBiometry biometry = BotBiometry.get(context, currentAccount, botId);
            if (!biometry.access_granted || !biometry.access_requested) continue;
            botEnabled.put(botId, !biometry.disabled);
        }

        if (botIds.isEmpty()) {
            whenDone.run(new ArrayList<>());
            return;
        }

        MessagesStorage.getInstance(currentAccount).getStorageQueue().postRunnable(() -> {
            if (!login.isCurrent()) return;
            ArrayList<TLRPC.User> bots = MessagesStorage.getInstance(currentAccount).getUsers(botIds);
            AndroidUtilities.runOnUIThread(() -> {
                if (!login.isCurrent()) return;
                ArrayList<Bot> result = new ArrayList<>();
                for (int i = 0; i < bots.size(); ++i) {
                    final TLRPC.User user = bots.get(i);
                    final Boolean bool = botEnabled.get(user.id);
                    result.add(new Bot(user, bool == null || !bool));
                }
                whenDone.run(result);
            });
        });
    }

    public static void toggleBotDisabled(
        Context context,
        int currentAccount,
        long botId,
        boolean disabled
    ) {
        LocalAccountSession login = LocalAccountSession.capture(currentAccount);
        if (!login.isCurrent()) return;
        final SharedPreferences prefs = WegramLocal.settings(PREF, login.owner());
        final SharedPreferences.Editor edit = prefs.edit();
        edit.putBoolean(botId + "_disabled", disabled);
        if (!disabled && prefs.getString(String.valueOf(botId), null) == null) {
            edit.putString(String.valueOf(botId), "");
        }
        edit.apply();
    }

    public static void removeBot(
        Context context,
        int currentAccount,
        long botId
    ) {
        LocalAccountSession login = LocalAccountSession.capture(currentAccount);
        if (!login.isCurrent()) return;
        final SharedPreferences prefs = WegramLocal.settings(PREF, login.owner());
        final SharedPreferences.Editor edit = prefs.edit();
        edit.remove(String.valueOf(botId)).remove(botId + "_requested").remove(botId + "_iv").remove(botId + "_disabled");
        edit.apply();
        instances.remove(new Pair<>(currentAccount, botId));

        try {
            // getSecretKey() and clearDeletedOwner() use the same lock; never expose a half-loaded store.
            synchronized (BotBiometry.class) {
                if (keyStore == null) {
                    KeyStore store = KeyStore.getInstance("AndroidKeyStore");
                    store.load(null);
                    keyStore = store;
                }
                keyStore.deleteEntry(keyAlias(login.owner(), botId));
            }
        } catch (Exception e) {
            FileLog.e(e);
        }
    }

    static String keyAlias(long owner, long botId) {
        return "wegram_biometry_" + owner + "_" + botId;
    }

    static synchronized boolean clearDeletedOwner(long owner) {
        if (owner <= 0) return false;
        if (Build.VERSION.SDK_INT < Build.VERSION_CODES.M) return true;
        try {
            KeyStore store = KeyStore.getInstance("AndroidKeyStore");
            store.load(null);
            String prefix = "wegram_biometry_" + owner + "_";
            for (String alias : java.util.Collections.list(store.aliases())) {
                if (alias.startsWith(prefix) && alias.substring(prefix.length()).matches("[1-9][0-9]{0,18}")) {
                    store.deleteEntry(alias);
                }
            }
            return true;
        } catch (Exception unavailable) {
            return false;
        }
    }

    public static void clear() {
        Context context = ApplicationLoader.applicationContext;
        if (context == null) return;
        for (long owner : UserConfig.getLoggedInAccountIds()) {
            if (owner > 0) WegramLocal.settings(PREF, owner).edit().clear().apply();
        }
        instances.clear();
    }

}
