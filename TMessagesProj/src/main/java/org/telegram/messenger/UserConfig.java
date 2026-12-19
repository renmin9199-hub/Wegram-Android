/*
 * This is the source code of Telegram for Android v. 5.x.x.
 * It is licensed under GNU GPL v. 2 or later.
 * You should have received a copy of the license in this archive (see LICENSE).
 *
 * Copyright Nikolai Kudashov, 2013-2018.
 *
 * Wegram changes recorded through 2026-12-10: account capacity and selected-account integration.
 * See COPYRIGHT.md in the repository root for the development record.
 */

package org.telegram.messenger;

import android.content.Context;
import android.content.SharedPreferences;
import android.os.SystemClock;
import android.util.Base64;
import android.util.LongSparseArray;

import org.telegram.tgnet.ConnectionsManager;
import org.telegram.tgnet.SerializedData;
import org.telegram.tgnet.TLRPC;
import org.telegram.tgnet.tl.TL_account;

import java.util.ArrayList;
import java.util.Arrays;

public class UserConfig extends BaseController {

    public static volatile int selectedAccount;
    // Client-side account slots; this does not change server-side Premium features.
    public final static int MAX_ACCOUNT_COUNT = 30;
    public final static int MAX_ACCOUNT_DEFAULT_COUNT = MAX_ACCOUNT_COUNT;

    private final Object sync = new Object();
    private final Object localSettingsLock = new Object();
    private String notificationSessionId;
    private volatile long localDataSession = 1;
    private volatile boolean configLoaded;
    private boolean accountStartupPending;
    private TLRPC.User currentUser;
    public boolean registeredForPush;
    public int lastSendMessageId = -210000;
    public int lastBroadcastId = -1;
    public int contactsSavedCount;
    public long clientUserId;
    public int lastContactsSyncTime;
    public int lastHintsSyncTime;
    public boolean draftsLoaded;
    public boolean unreadDialogsLoaded = true;
    public volatile TL_account.tmpPassword tmpPassword;
    private boolean freshLogin;
    public int ratingLoadTime;
    public int botRatingLoadTime;
    public int botGuestRatingLoadTime;
    public int webappRatingLoadTime;
    public boolean contactsReimported;
    public boolean hasValidDialogLoadIds;
    public int migrateOffsetId = -1;
    public int migrateOffsetDate = -1;
    public long migrateOffsetUserId = -1;
    public long migrateOffsetChatId = -1;
    public long migrateOffsetChannelId = -1;
    public long migrateOffsetAccess = -1;
    public boolean filtersLoaded;

    public int sharingMyLocationUntil;
    public int lastMyLocationShareTime;

    public boolean notificationsSettingsLoaded;
    public boolean notificationsSignUpSettingsLoaded;
    public boolean syncContacts = !BuildConfig.WEGRAM_PLAY_RELEASE;
    public boolean suggestContacts = true;
    public boolean showCallsTab;
    public boolean hasSecureData;
    public int loginTime;
    public TLRPC.TL_help_termsOfService unacceptedTermsOfService;
    public long autoDownloadConfigLoadTime;

    public String premiumGiftsStickerPack;
    public String premiumTonStickerPack;
    public String genericAnimationsStickerPack;
    public String defaultTopicIcons;
    public long lastUpdatedPremiumGiftsStickerPack;
    public long lastUpdatedTonGiftsStickerPack;
    public long lastUpdatedGenericAnimations;
    public long lastUpdatedDefaultTopicIcons;

    public volatile byte[] savedPasswordHash;
    public volatile byte[] savedSaltedPassword;
    public volatile long savedPasswordTime;
    LongSparseArray<SaveToGallerySettingsHelper.DialogException> userSaveGalleryExceptions;
    LongSparseArray<SaveToGallerySettingsHelper.DialogException> chanelSaveGalleryExceptions;
    LongSparseArray<SaveToGallerySettingsHelper.DialogException> groupsSaveGalleryExceptions;


    private static volatile UserConfig[] Instance = new UserConfig[UserConfig.MAX_ACCOUNT_COUNT];
    private static final Object activatedAccountsLock = new Object();
    private static volatile int activatedAccountsMask = -1;
    public static UserConfig getInstance(int num) {
        UserConfig localInstance = Instance[num];
        if (localInstance == null) {
            synchronized (UserConfig.class) {
                localInstance = Instance[num];
                if (localInstance == null) {
                    Instance[num] = localInstance = new UserConfig(num);
                }
            }
        }
        return localInstance;
    }

    public static int getActivatedAccountsCount() {
        return Integer.bitCount(getActivatedAccountMask());
    }

    public static boolean isAccountActivated(int account) {
        return account >= 0 && account < MAX_ACCOUNT_COUNT
                && (getActivatedAccountMask() & (1 << account)) != 0;
    }

    static int getActivatedAccountMask() {
        if (ApplicationLoader.applicationContext == null) {
            return 0;
        }
        int mask = activatedAccountsMask;
        if (mask != -1) {
            return mask;
        }
        synchronized (activatedAccountsLock) {
            if (activatedAccountsMask == -1) {
                mask = 0;
                for (int account = 0; account < MAX_ACCOUNT_COUNT; account++) {
                    if (getPreferences(account).contains("user")) {
                        mask |= 1 << account;
                    }
                }
                activatedAccountsMask = mask;
            }
            return activatedAccountsMask;
        }
    }

    private void markActivated(boolean active) {
        synchronized (activatedAccountsLock) {
            int mask = getActivatedAccountMask();
            int slot = 1 << currentAccount;
            activatedAccountsMask = active ? mask | slot : mask & ~slot;
        }
    }

    public static int[] getActivatedAccounts() {
        int mask = getActivatedAccountMask();
        int[] slots = new int[Integer.bitCount(mask)];
        for (int i = 0; mask != 0; i++) {
            slots[i] = Integer.numberOfTrailingZeros(mask);
            mask &= mask - 1;
        }
        return slots;
    }

    public static int getFirstAvailableAccount() {
        for (int account = 0; account < MAX_ACCOUNT_COUNT; account++) {
            if (!isAccountActivated(account)) {
                return account;
            }
        }
        return -1;
    }

    public static UserConfig getAccountForDisplay(int account) {
        UserConfig config = getInstance(account);
        config.loadConfig(false);
        return config;
    }

    public UserConfig(int instance) {
        super(instance);
    }

    public static boolean hasPremiumOnAccounts() {
        for (int account : getActivatedAccounts()) {
            if (getAccountForDisplay(account).isPremium()) {
                return true;
            }
        }
        return false;
    }

    public static int getMaxAccountCount() {
        return MAX_ACCOUNT_COUNT;
    }

    public static void setSelectedAccount(int account) {
        if (account < 0 || account >= MAX_ACCOUNT_COUNT) {
            throw new IllegalArgumentException("Invalid account slot: " + account);
        }
        UserConfig primary = getInstance(0);
        primary.loadConfig(false);
        final boolean changed;
        synchronized (primary.sync) {
            changed = selectedAccount != account;
            selectedAccount = account;
            // Do not defer the selected slot behind NotificationCenter animation callbacks.
            primary.getPreferences().edit().putInt("selectedAccount", account).commit();
        }
        BackgroundConnectionPolicy.onSelectedAccountChanged();
        WegramPrivateChatProtection.onForegroundAccountChanged();
        if (changed && !AccountNotificationScope.isAllAccounts()) {
            NotificationsController.refreshAccountNotificationScope();
        }
    }

    public int getNewMessageId() {
        int id;
        synchronized (sync) {
            id = lastSendMessageId;
            lastSendMessageId--;
        }
        return id;
    }

    public void saveConfig(boolean withFile) {
        NotificationCenter.getInstance(currentAccount).doOnIdle(() -> {
            if (!configLoaded) {
                return;
            }
            synchronized (sync) {
                try {
                    SharedPreferences.Editor editor = getPreferences().edit();
                    if (currentAccount == 0) {
                        editor.putInt("selectedAccount", selectedAccount);
                    }
                    editor.putBoolean("registeredForPush", registeredForPush);
                    editor.putInt("lastSendMessageId", lastSendMessageId);
                    editor.putInt("contactsSavedCount", contactsSavedCount);
                    editor.putInt("lastBroadcastId", lastBroadcastId);
                    editor.putInt("lastContactsSyncTime", lastContactsSyncTime);
                    editor.putInt("lastHintsSyncTime", lastHintsSyncTime);
                    editor.putBoolean("draftsLoaded", draftsLoaded);
                    editor.putBoolean("unreadDialogsLoaded", unreadDialogsLoaded);
                    editor.putInt("ratingLoadTime", ratingLoadTime);
                    editor.putInt("botRatingLoadTime", botRatingLoadTime);
                    editor.putInt("botGuestRatingLoadTime", botGuestRatingLoadTime);
                    editor.putInt("webappRatingLoadTime", webappRatingLoadTime);
                    editor.putBoolean("contactsReimported", contactsReimported);
                    editor.putInt("loginTime", loginTime);
                    editor.putBoolean("syncContacts", syncContacts);
                    editor.putBoolean("showCallsTab", showCallsTab);
                    editor.putBoolean("suggestContacts", suggestContacts);
                    editor.putBoolean("hasSecureData", hasSecureData);
                    editor.putBoolean("notificationsSettingsLoaded4", notificationsSettingsLoaded);
                    editor.putBoolean("notificationsSignUpSettingsLoaded", notificationsSignUpSettingsLoaded);
                    editor.putLong("autoDownloadConfigLoadTime", autoDownloadConfigLoadTime);
                    editor.putBoolean("hasValidDialogLoadIds", hasValidDialogLoadIds);
                    editor.putInt("sharingMyLocationUntil", sharingMyLocationUntil);
                    editor.putInt("lastMyLocationShareTime", lastMyLocationShareTime);
                    editor.putBoolean("filtersLoaded", filtersLoaded);
                    editor.putString("premiumGiftsStickerPack", premiumGiftsStickerPack);
                    editor.putLong("lastUpdatedPremiumGiftsStickerPack", lastUpdatedPremiumGiftsStickerPack);

                    editor.putString("genericAnimationsStickerPack", genericAnimationsStickerPack);
                    editor.putLong("lastUpdatedGenericAnimations", lastUpdatedGenericAnimations);

                    editor.putInt("6migrateOffsetId", migrateOffsetId);
                    if (migrateOffsetId != -1) {
                        editor.putInt("6migrateOffsetDate", migrateOffsetDate);
                        editor.putLong("6migrateOffsetUserId", migrateOffsetUserId);
                        editor.putLong("6migrateOffsetChatId", migrateOffsetChatId);
                        editor.putLong("6migrateOffsetChannelId", migrateOffsetChannelId);
                        editor.putLong("6migrateOffsetAccess", migrateOffsetAccess);
                    }

                    if (unacceptedTermsOfService != null) {
                        try {
                            SerializedData data = new SerializedData(unacceptedTermsOfService.getObjectSize());
                            unacceptedTermsOfService.serializeToStream(data);
                            editor.putString("terms", Base64.encodeToString(data.toByteArray(), Base64.DEFAULT));
                            data.cleanup();
                        } catch (Exception ignore) {

                        }
                    } else {
                        editor.remove("terms");
                    }

                    SharedConfig.saveConfig();

                    if (tmpPassword != null && currentUser != null) {
                        editor.putLong("paymentOwner", currentUser.id);
                        SerializedData data = new SerializedData();
                        tmpPassword.serializeToStream(data);
                        String string = Base64.encodeToString(data.toByteArray(), Base64.DEFAULT);
                        editor.putString("tmpPassword", string);
                        data.cleanup();
                    } else {
                        editor.remove("tmpPassword").remove("paymentOwner");
                    }

                    if (currentUser != null) {
                        editor.putBoolean("freshLoginV1", freshLogin);
                        if (withFile) {
                            SerializedData data = new SerializedData();
                            currentUser.serializeToStream(data);
                            String string = Base64.encodeToString(data.toByteArray(), Base64.DEFAULT);
                            editor.putString("user", string);
                            data.cleanup();
                        }
                    } else {
                        editor.remove("user");
                    }

                    editor.apply();
                } catch (Exception e) {
                    FileLog.e(e);
                }
            }
        });
    }

    public static boolean isValidAccount(int num) {
        return isAccountActivated(num) && getAccountForDisplay(num).isClientActivated();
    }

    public boolean isClientActivated() {
        synchronized (sync) {
            return currentUser != null;
        }
    }

    public long getClientUserId() {
        synchronized (sync) {
            return currentUser != null ? currentUser.id : 0;
        }
    }

    /** Includes the signed-out phase. Network callbacks must not take sync under the logout lock. */
    public long getSessionGeneration() {
        return localDataSession;
    }

    /** Returns the in-process login generation for this owner, or zero if the slot belongs to someone else. */
    public long getLocalDataSession(long owner) {
        synchronized (sync) {
            return currentUser != null && currentUser.id == owner ? localDataSession : 0;
        }
    }

    boolean runForLocalDataSession(long owner, long session, java.util.function.BooleanSupplier write) {
        synchronized (localSettingsLock) {
            return session != 0 && getLocalDataSession(owner) == session && write.getAsBoolean();
        }
    }

    BackgroundConnectionPolicy.ChangeResult setBackgroundConnectionForSession(long owner, long session, boolean enabled) {
        synchronized (localSettingsLock) {
            if (session == 0 || getLocalDataSession(owner) != session) {
                return null;
            }
            return BackgroundConnectionPolicy.setConnectionEnabled(currentAccount, enabled);
        }
    }

    public String getClientPhone() {
        synchronized (sync) {
            return currentUser != null && currentUser.phone != null ? currentUser.phone : "";
        }
    }

    public TLRPC.User getCurrentUser() {
        synchronized (sync) {
            return currentUser;
        }
    }

    public void setCurrentUser(TLRPC.User user) {
        boolean identityChanged;
        boolean replaced;
        synchronized (localSettingsLock) {
            synchronized (sync) {
                TLRPC.User oldUser = currentUser;
                identityChanged = oldUser == null || oldUser.id != user.id;
                replaced = oldUser != null && identityChanged;
                if (identityChanged) {
                    localDataSession++;
                    resetSessionState();
                    if (replaced) {
                        notificationSessionId = null;
                        getPreferences().edit().remove("chelpNotificationSession").apply();
                    }
                }
                currentUser = user;
                clientUserId = user.id;
                markActivated(true);
                checkPremiumSelf(accountStartupPending ? null : oldUser, user);
                accountStartupPending = false;
            }
        }
        if (identityChanged) {
            ApplicationLoader.resetAccountInitialization(currentAccount);
            if (replaced) {
                BackgroundConnectionPolicy.onAccountRetired(currentAccount);
                WegramPrivateChatProtectionStore.invalidate(currentAccount);
            }
            AndroidUtilities.runOnUIThread(BackgroundConnectionPolicy::onAccountStateChanged);
        }
    }

    private void checkPremiumSelf(TLRPC.User oldUser, TLRPC.User newUser) {
        if (oldUser != null && newUser != null && oldUser.premium != newUser.premium) {
            AndroidUtilities.runOnUIThread(() -> {
                getMessagesController().updatePremium(newUser.premium);
                NotificationCenter.getInstance(currentAccount).postNotificationName(NotificationCenter.currentUserPremiumStatusChanged);
                NotificationCenter.getGlobalInstance().postNotificationName(NotificationCenter.premiumStatusChangedGlobal);

                getMediaDataController().loadPremiumPromo(false);
                getMediaDataController().loadReactions(false, null);
                getMessagesController().getStoriesController().invalidateStoryLimit();
            });
        } else if (oldUser == null) {
            AndroidUtilities.runOnUIThread(() -> {
                getMessagesController().updatePremium(newUser.premium);
                NotificationCenter.getInstance(currentAccount).postNotificationName(NotificationCenter.currentUserPremiumStatusChanged);
                getMediaDataController().loadPremiumPromo(true);
            });
        }
    }

    public void loadConfig() {
        loadConfig(true);
    }

    private void loadConfig(boolean startAccount) {
        synchronized (sync) {
            if (configLoaded) {
                if (startAccount) {
                    startAccountIfPending();
                }
                return;
            }
            SharedPreferences preferences = getPreferences();
            if (currentAccount == 0) {
                int stored = preferences.getInt("selectedAccount", 0);
                selectedAccount = stored >= 0 && stored < MAX_ACCOUNT_COUNT ? stored : 0;
            }
            registeredForPush = preferences.getBoolean("registeredForPush", false);
            lastSendMessageId = preferences.getInt("lastSendMessageId", -210000);
            contactsSavedCount = preferences.getInt("contactsSavedCount", 0);
            lastBroadcastId = preferences.getInt("lastBroadcastId", -1);
            lastContactsSyncTime = preferences.getInt("lastContactsSyncTime", (int) (System.currentTimeMillis() / 1000) - 23 * 60 * 60);
            lastHintsSyncTime = preferences.getInt("lastHintsSyncTime", (int) (System.currentTimeMillis() / 1000) - 25 * 60 * 60);
            draftsLoaded = preferences.getBoolean("draftsLoaded", false);
            unreadDialogsLoaded = preferences.getBoolean("unreadDialogsLoaded", false);
            contactsReimported = preferences.getBoolean("contactsReimported", false);
            ratingLoadTime = preferences.getInt("ratingLoadTime", 0);
            botRatingLoadTime = preferences.getInt("botRatingLoadTime", 0);
            botGuestRatingLoadTime = preferences.getInt("botGuestRatingLoadTime", 0);
            webappRatingLoadTime = preferences.getInt("webappRatingLoadTime", 0);
            loginTime = preferences.getInt("loginTime", currentAccount);
            syncContacts = preferences.getBoolean("syncContacts", !BuildConfig.WEGRAM_PLAY_RELEASE);
            showCallsTab = preferences.getBoolean("showCallsTab", false);
            suggestContacts = preferences.getBoolean("suggestContacts", true);
            hasSecureData = preferences.getBoolean("hasSecureData", false);
            notificationsSettingsLoaded = preferences.getBoolean("notificationsSettingsLoaded4", false);
            notificationsSignUpSettingsLoaded = preferences.getBoolean("notificationsSignUpSettingsLoaded", false);
            autoDownloadConfigLoadTime = preferences.getLong("autoDownloadConfigLoadTime", 0);
            hasValidDialogLoadIds = preferences.contains("2dialogsLoadOffsetId") || preferences.getBoolean("hasValidDialogLoadIds", false);
            sharingMyLocationUntil = preferences.getInt("sharingMyLocationUntil", 0);
            lastMyLocationShareTime = preferences.getInt("lastMyLocationShareTime", 0);
            filtersLoaded = preferences.getBoolean("filtersLoaded", false);
            premiumGiftsStickerPack = preferences.getString("premiumGiftsStickerPack", null);
            lastUpdatedPremiumGiftsStickerPack = preferences.getLong("lastUpdatedPremiumGiftsStickerPack", 0);

            genericAnimationsStickerPack = preferences.getString("genericAnimationsStickerPack", null);
            lastUpdatedGenericAnimations = preferences.getLong("lastUpdatedGenericAnimations", 0);


            try {
                String terms = preferences.getString("terms", null);
                if (terms != null) {
                    byte[] arr = Base64.decode(terms, Base64.DEFAULT);
                    if (arr != null) {
                        SerializedData data = new SerializedData(arr);
                        unacceptedTermsOfService = TLRPC.TL_help_termsOfService.TLdeserialize(data, data.readInt32(false), false);
                        data.cleanup();
                    }
                }
            } catch (Exception e) {
                FileLog.e(e);
            }

            migrateOffsetId = preferences.getInt("6migrateOffsetId", 0);
            if (migrateOffsetId != -1) {
                migrateOffsetDate = preferences.getInt("6migrateOffsetDate", 0);
                migrateOffsetUserId = AndroidUtilities.getPrefIntOrLong(preferences, "6migrateOffsetUserId", 0);
                migrateOffsetChatId = AndroidUtilities.getPrefIntOrLong(preferences, "6migrateOffsetChatId", 0);
                migrateOffsetChannelId = AndroidUtilities.getPrefIntOrLong(preferences, "6migrateOffsetChannelId", 0);
                migrateOffsetAccess = preferences.getLong("6migrateOffsetAccess", 0);
            }

            String string = preferences.getString("user", null);
            if (string != null) {
                byte[] bytes = Base64.decode(string, Base64.DEFAULT);
                if (bytes != null) {
                    SerializedData data = new SerializedData(bytes);
                    currentUser = TLRPC.User.TLdeserialize(data, data.readInt32(false), false);
                    data.cleanup();
                }
            }
            if (currentUser != null) {
                clientUserId = currentUser.id;
                freshLogin = preferences.getBoolean("freshLoginV1", false);
                // Unbound credentials from earlier releases may have survived a slot change.
                if (preferences.getLong("paymentOwner", 0) == clientUserId) {
                    String payment = preferences.getString("tmpPassword", null);
                    if (payment != null) {
                        SerializedData data = new SerializedData(Base64.decode(payment, Base64.DEFAULT));
                        tmpPassword = TL_account.tmpPassword.TLdeserialize(data, data.readInt32(false), false);
                        data.cleanup();
                    }
                } else if (preferences.contains("tmpPassword")) {
                    preferences.edit().remove("tmpPassword").remove("paymentOwner").apply();
                }
                accountStartupPending = true;
            }
            markActivated(currentUser != null);
            configLoaded = true;
            if (startAccount) {
                startAccountIfPending();
            }
        }
    }

    private void startAccountIfPending() {
        if (accountStartupPending) {
            accountStartupPending = false;
            checkPremiumSelf(null, currentUser);
        }
    }

    public boolean isConfigLoaded() {
        return configLoaded;
    }

    public void savePassword(byte[] hash, byte[] salted) {
        savedPasswordTime = SystemClock.elapsedRealtime();
        savedPasswordHash = hash;
        savedSaltedPassword = salted;
    }

    public void checkSavedPassword() {
        if (savedSaltedPassword == null && savedPasswordHash == null || Math.abs(SystemClock.elapsedRealtime() - savedPasswordTime) < 30 * 60 * 1000) {
            return;
        }
        resetSavedPassword();
    }

    public void resetSavedPassword() {
        savedPasswordTime = 0;
        if (savedPasswordHash != null) {
            Arrays.fill(savedPasswordHash, (byte) 0);
            savedPasswordHash = null;
        }
        if (savedSaltedPassword != null) {
            Arrays.fill(savedSaltedPassword, (byte) 0);
            savedSaltedPassword = null;
        }
    }

    public SharedPreferences getPreferences() {
        return getPreferences(currentAccount);
    }

    private static SharedPreferences getPreferences(int account) {
        return ApplicationLoader.applicationContext.getSharedPreferences(
                account == 0 ? "userconfing" : "userconfig" + account, Context.MODE_PRIVATE);
    }

    private void resetSessionState() {
        tmpPassword = null;
        autoDownloadConfigLoadTime = 0;
        freshLogin = true;
        userSaveGalleryExceptions = null;
        groupsSaveGalleryExceptions = null;
        chanelSaveGalleryExceptions = null;
        resetSavedPassword();
        globalTtl = 0;
        ttlIsLoading = false;
        lastLoadingTime = 0;
    }

    public boolean setTemporaryPaymentPassword(long owner, long session, TL_account.tmpPassword value) {
        synchronized (sync) {
            if (session == 0 || getLocalDataSession(owner) != session) return false;
            tmpPassword = value;
            return true;
        }
    }

    /** Only an uninterrupted login can carry legacy slot preferences to an owner. */
    void migratePresentationSettings(long owner, long session, SharedPreferences settings) {
        synchronized (sync) {
            if (session == 0 || getLocalDataSession(owner) != session || freshLogin
                    || settings.contains("presentation_migrated_v1")) return;
            SharedPreferences old = ApplicationLoader.applicationContext.getSharedPreferences(
                    currentAccount == 0 ? "mainconfig" : "mainconfig" + currentAccount, Context.MODE_PRIVATE);
            SharedPreferences.Editor editor = settings.edit();
            for (String key : new String[]{"story_privacy2", "story_period", "translate_button", "translate_chat_button"}) {
                if (settings.contains(key) || !old.contains(key)) continue;
                try {
                    if ("story_privacy2".equals(key)) {
                        String privacy = old.getString(key, null);
                        if (privacy != null && !privacy.isEmpty()) editor.putString(key, privacy);
                    } else if ("story_period".equals(key)) {
                        // Older recorders wrote account zero's duration globally.
                        if (currentAccount != 0 || getActivatedAccountsCount() == 1) {
                            editor.putInt(key, old.getInt(key, 86400));
                        }
                    } else {
                        editor.putBoolean(key, old.getBoolean(key, false));
                    }
                } catch (ClassCastException malformed) {
                    // A damaged setting must not discard the other preferences.
                }
            }
            editor.putBoolean("presentation_migrated_v1", true).apply();
        }
    }

    public int getSecretWebpagePreview() {
        synchronized (sync) {
            if (currentUser == null) return 2;
            SharedPreferences settings = WegramLocal.settings("native_settings", currentUser.id);
            if (!freshLogin && !settings.contains("secretWebpage2")) {
                // Legacy opt-in may have been written by another account into slot zero.
                SharedPreferences old = ApplicationLoader.applicationContext.getSharedPreferences(
                        currentAccount == 0 ? "mainconfig" : "mainconfig" + currentAccount, Context.MODE_PRIVATE);
                int value = old.getInt("secretWebpage2", 2) == 0 ? 0 : 2;
                settings.edit().putInt("secretWebpage2", value).apply();
            }
            return settings.getInt("secretWebpage2", 2);
        }
    }

    public boolean setSecretWebpagePreview(long owner, long session, int value) {
        return runForLocalDataSession(owner, session, () -> {
            WegramLocal.settings("native_settings", owner).edit().putInt("secretWebpage2", value).apply();
            getMessagesController().secretWebpagePreview = value;
            return true;
        });
    }

    private LongSparseArray<SaveToGallerySettingsHelper.DialogException> loadGalleryExceptions(
            String section, String legacy) {
        SharedPreferences preferences = WegramLocal.settings(section, currentUser.id);
        if (!freshLogin && !preferences.contains("count")) {
            SharedPreferences old = ApplicationLoader.applicationContext.getSharedPreferences(
                    legacy + "_" + currentAccount, Context.MODE_PRIVATE);
            LongSparseArray<SaveToGallerySettingsHelper.DialogException> items =
                    SaveToGallerySettingsHelper.loadExceptions(old);
            SaveToGallerySettingsHelper.saveExceptions(preferences, items);
            return items;
        }
        return SaveToGallerySettingsHelper.loadExceptions(preferences);
    }

    public LongSparseArray<SaveToGallerySettingsHelper.DialogException> getSaveGalleryExceptions(int type) {
        synchronized (sync) {
            if (currentUser == null) return new LongSparseArray<>();
            if (type == SharedConfig.SAVE_TO_GALLERY_FLAG_PEER) {
                if (userSaveGalleryExceptions == null) {
                    userSaveGalleryExceptions = loadGalleryExceptions("gallery_users", SaveToGallerySettingsHelper.USERS_PREF_NAME);
                }
                return userSaveGalleryExceptions;
            } else if (type == SharedConfig.SAVE_TO_GALLERY_FLAG_GROUP) {
                if (groupsSaveGalleryExceptions == null) {
                    groupsSaveGalleryExceptions = loadGalleryExceptions("gallery_groups", SaveToGallerySettingsHelper.GROUPS_PREF_NAME);
                }
                return groupsSaveGalleryExceptions;
            } else if (type == SharedConfig.SAVE_TO_GALLERY_FLAG_CHANNELS) {
                if (chanelSaveGalleryExceptions == null) {
                    chanelSaveGalleryExceptions = loadGalleryExceptions("gallery_channels", SaveToGallerySettingsHelper.CHANNELS_PREF_NAME);
                }
                return chanelSaveGalleryExceptions;
            }
            return null;
        }
    }

    public void updateSaveGalleryExceptions(int type, LongSparseArray<SaveToGallerySettingsHelper.DialogException> exceptions) {
        synchronized (sync) {
            if (currentUser == null || exceptions == null || exceptions != getSaveGalleryExceptions(type)) return;
            String section = type == SharedConfig.SAVE_TO_GALLERY_FLAG_PEER ? "gallery_users" :
                    type == SharedConfig.SAVE_TO_GALLERY_FLAG_GROUP ? "gallery_groups" : "gallery_channels";
            SaveToGallerySettingsHelper.saveExceptions(WegramLocal.settings(section, currentUser.id), exceptions);
        }
    }

    public String getNotificationSessionId() {
        synchronized (sync) {
            if (notificationSessionId == null) {
                notificationSessionId = getPreferences().getString("chelpNotificationSession", null);
                if (notificationSessionId == null) {
                    notificationSessionId = java.util.UUID.randomUUID().toString();
                    getPreferences().edit().putString("chelpNotificationSession", notificationSessionId).commit();
                }
            }
            return notificationSessionId;
        }
    }

    public boolean matchesLoginSession(long owner, String session) {
        synchronized (sync) {
            return currentUser != null && currentUser.id == owner && session != null
                    && session.equals(getNotificationSessionId());
        }
    }

    public void clearConfig() {
        // Push revocation can clear the slot before MessagesController sees the logout.
        // Confirmed account deletion uses its own path and must not recreate owner settings.
        long owner = getClientUserId();
        if (owner > 0) {
            ConnectionsManager connection = ConnectionsManager.getInstanceIfCreated(currentAccount);
            int now = connection == null ? 0 : connection.getCurrentTime();
            WegramUnrepliedStore.noteLogout(owner, now > 0 ? now : (int) (System.currentTimeMillis() / 1000));
        }
        clearConfig(true, 0, null);
    }

    boolean clearConfigForConfirmedDeletion(long owner, String session) {
        return clearConfig(false, owner, session);
    }

    private boolean persistDeletedSlotPreferences() {
        try {
            SharedPreferences preferences = getPreferences();
            SharedPreferences.Editor editor = preferences.edit().clear();
            if (currentAccount == 0) {
                editor.putInt("selectedAccount", selectedAccount);
            }
            return WegramLocal.commitDeletion(preferences, editor);
        } catch (RuntimeException e) {
            FileLog.e("Wegram deleted account slot preferences could not be cleared");
            return false;
        }
    }

    private boolean clearConfig(boolean clearSharedConfigWhenLast, long deletionOwner, String deletionSession) {
        boolean wasActivated;
        synchronized (localSettingsLock) {
            synchronized (sync) {
                wasActivated = currentUser != null || getPreferences().contains("user");
                if (!clearSharedConfigWhenLast) {
                    if (!matchesLoginSession(deletionOwner, deletionSession) || !persistDeletedSlotPreferences()) {
                        return false;
                    }
                } else {
                    getPreferences().edit().clear().apply();
                }
                notificationSessionId = null;
                resetSessionState();
                localDataSession++;
                currentUser = null;
                clientUserId = 0;
                accountStartupPending = false;
                markActivated(false);
            }
        }
        if (wasActivated) {
            ApplicationLoader.resetAccountInitialization(currentAccount);
            BackgroundConnectionPolicy.onAccountRetired(currentAccount);
            WegramPrivateChatProtectionStore.invalidate(currentAccount);
        }

        sharingMyLocationUntil = 0;
        lastMyLocationShareTime = 0;
        registeredForPush = false;
        contactsSavedCount = 0;
        lastSendMessageId = -210000;
        lastBroadcastId = -1;
        notificationsSettingsLoaded = false;
        notificationsSignUpSettingsLoaded = false;
        migrateOffsetId = -1;
        migrateOffsetDate = -1;
        migrateOffsetUserId = -1;
        migrateOffsetChatId = -1;
        migrateOffsetChannelId = -1;
        migrateOffsetAccess = -1;
        ratingLoadTime = 0;
        botRatingLoadTime = 0;
        botGuestRatingLoadTime = 0;
        webappRatingLoadTime = 0;
        draftsLoaded = false;
        contactsReimported = true;
        syncContacts = !BuildConfig.WEGRAM_PLAY_RELEASE;
        showCallsTab = false;
        suggestContacts = true;
        unreadDialogsLoaded = true;
        hasValidDialogLoadIds = true;
        unacceptedTermsOfService = null;
        filtersLoaded = false;
        hasSecureData = false;
        loginTime = (int) (System.currentTimeMillis() / 1000);
        lastContactsSyncTime = (int) (System.currentTimeMillis() / 1000) - 23 * 60 * 60;
        lastHintsSyncTime = (int) (System.currentTimeMillis() / 1000) - 25 * 60 * 60;
        if (clearSharedConfigWhenLast && getActivatedAccountsCount() == 0) {
            SharedConfig.clearConfig();
        }
        saveConfig(true);
        if (wasActivated) {
            AndroidUtilities.runOnUIThread(BackgroundConnectionPolicy::onAccountStateChanged);
        }
        return true;
    }

    public boolean isPinnedDialogsLoaded(int folderId) {
        return getPreferences().getBoolean("2pinnedDialogsLoaded" + folderId, false);
    }

    public void setPinnedDialogsLoaded(int folderId, boolean loaded) {
        getPreferences().edit().putBoolean("2pinnedDialogsLoaded" + folderId, loaded).commit();
    }

    public void clearPinnedDialogsLoaded() {
        SharedPreferences.Editor editor = getPreferences().edit();
        for (String key : getPreferences().getAll().keySet()) {
            if (key.startsWith("2pinnedDialogsLoaded")) {
                editor.remove(key);
            }
        }
        editor.apply();
    }

    public static final int i_dialogsLoadOffsetId = 0;
    public static final int i_dialogsLoadOffsetDate = 1;
    public static final int i_dialogsLoadOffsetUserId = 2;
    public static final int i_dialogsLoadOffsetChatId = 3;
    public static final int i_dialogsLoadOffsetChannelId = 4;
    public static final int i_dialogsLoadOffsetAccess = 5;

    public int getTotalDialogsCount(int folderId) {
        return getPreferences().getInt("2totalDialogsLoadCount" + (folderId == 0 ? "" : folderId), 0);
    }

    public void setTotalDialogsCount(int folderId, int totalDialogsLoadCount) {
        getPreferences().edit().putInt("2totalDialogsLoadCount" + (folderId == 0 ? "" : folderId), totalDialogsLoadCount).commit();
    }

    public long[] getDialogLoadOffsets(int folderId) {
        SharedPreferences preferences = getPreferences();
        int dialogsLoadOffsetId = preferences.getInt("2dialogsLoadOffsetId" + (folderId == 0 ? "" : folderId), hasValidDialogLoadIds ? 0 : -1);
        int dialogsLoadOffsetDate = preferences.getInt("2dialogsLoadOffsetDate" + (folderId == 0 ? "" : folderId), hasValidDialogLoadIds ? 0 : -1);
        long dialogsLoadOffsetUserId = AndroidUtilities.getPrefIntOrLong(preferences, "2dialogsLoadOffsetUserId" + (folderId == 0 ? "" : folderId), hasValidDialogLoadIds ? 0 : -1);
        long dialogsLoadOffsetChatId = AndroidUtilities.getPrefIntOrLong(preferences, "2dialogsLoadOffsetChatId" + (folderId == 0 ? "" : folderId), hasValidDialogLoadIds ? 0 : -1);
        long dialogsLoadOffsetChannelId = AndroidUtilities.getPrefIntOrLong(preferences, "2dialogsLoadOffsetChannelId" + (folderId == 0 ? "" : folderId), hasValidDialogLoadIds ? 0 : -1);
        long dialogsLoadOffsetAccess = preferences.getLong("2dialogsLoadOffsetAccess" + (folderId == 0 ? "" : folderId), hasValidDialogLoadIds ? 0 : -1);
        return new long[]{dialogsLoadOffsetId, dialogsLoadOffsetDate, dialogsLoadOffsetUserId, dialogsLoadOffsetChatId, dialogsLoadOffsetChannelId, dialogsLoadOffsetAccess};
    }

    public void setDialogsLoadOffset(int folderId, int dialogsLoadOffsetId, int dialogsLoadOffsetDate, long dialogsLoadOffsetUserId, long dialogsLoadOffsetChatId, long dialogsLoadOffsetChannelId, long dialogsLoadOffsetAccess) {
        SharedPreferences.Editor editor = getPreferences().edit();
        editor.putInt("2dialogsLoadOffsetId" + (folderId == 0 ? "" : folderId), dialogsLoadOffsetId);
        editor.putInt("2dialogsLoadOffsetDate" + (folderId == 0 ? "" : folderId), dialogsLoadOffsetDate);
        editor.putLong("2dialogsLoadOffsetUserId" + (folderId == 0 ? "" : folderId), dialogsLoadOffsetUserId);
        editor.putLong("2dialogsLoadOffsetChatId" + (folderId == 0 ? "" : folderId), dialogsLoadOffsetChatId);
        editor.putLong("2dialogsLoadOffsetChannelId" + (folderId == 0 ? "" : folderId), dialogsLoadOffsetChannelId);
        editor.putLong("2dialogsLoadOffsetAccess" + (folderId == 0 ? "" : folderId), dialogsLoadOffsetAccess);
        editor.putBoolean("hasValidDialogLoadIds", true);
        editor.commit();
    }

    public void setShowCallsTab(boolean show) {
        if (showCallsTab != show) {
            showCallsTab = show;
            saveConfig(false);
        }
    }

    public boolean isPremium() {
        TLRPC.User user = currentUser;
        if (user == null) {
            return false;
        }
        return user.premium;
    }

    public Long getEmojiStatus() {
        return UserObject.getEmojiStatusDocumentId(currentUser);
    }

    public static ArrayList<Long> getLoggedInAccountIds() {
        ArrayList<Long> ids = new ArrayList<>();
        for (int account : getActivatedAccounts()) {
            long userId = getAccountForDisplay(account).getClientUserId();
            if (userId != 0) {
                ids.add(userId);
            }
        }
        return ids;
    }


    int globalTtl = 0;
    boolean ttlIsLoading = false;
    long lastLoadingTime;

    public int getGlobalTTl() {
        return globalTtl;
    }

    public void loadGlobalTTl() {
        if (ttlIsLoading || System.currentTimeMillis() - lastLoadingTime < 60 * 1000) {
            return;
        }
        final long owner = getClientUserId();
        final long session = getLocalDataSession(owner);
        if (session == 0) return;
        ttlIsLoading = true;
        TLRPC.TL_messages_getDefaultHistoryTTL getDefaultHistoryTTL = new TLRPC.TL_messages_getDefaultHistoryTTL();
        getConnectionsManager().sendRequest(getDefaultHistoryTTL, (response, error) -> AndroidUtilities.runOnUIThread(() -> {
            if (getLocalDataSession(owner) != session) return;
            ttlIsLoading = false;
            if (response != null) {
                globalTtl = ((TLRPC.TL_defaultHistoryTTL) response).period / 60;
                getNotificationCenter().postNotificationName(NotificationCenter.didUpdateGlobalAutoDeleteTimer);
                lastLoadingTime = System.currentTimeMillis();
            }
        }));

    }

    public void setGlobalTtl(int ttl) {
        globalTtl = ttl;
    }

    public void clearFilters() {
        getPreferences().edit().remove("filtersLoaded").apply();
        filtersLoaded = false;
    }

    public static int getProductionAccount() {
        int current = selectedAccount;
        int production = findProductionAccount(current);
        return production >= 0 ? production : current;
    }

    public static int findProductionAccount(int preferredAccount) {
        if (isAccountActivated(preferredAccount) && isKnownProductionAccount(preferredAccount)) {
            return preferredAccount;
        }
        for (int account : getActivatedAccounts()) {
            if (account != preferredAccount && isKnownProductionAccount(account)) {
                return account;
            }
        }
        return -1;
    }

    private static boolean isKnownProductionAccount(int account) {
        return Boolean.FALSE.equals(ConnectionsManager.getAccountTestBackend(account))
                && getAccountForDisplay(account).isClientActivated();
    }
}
