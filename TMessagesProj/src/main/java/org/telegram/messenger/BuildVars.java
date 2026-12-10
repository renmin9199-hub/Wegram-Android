/*
 * This is the source code of Telegram for Android v. 7.x.x.
 * It is licensed under GNU GPL v. 2 or later.
 * You should have received a copy of the license in this archive (see LICENSE).
 *
 * Copyright Nikolai Kudashov, 2013-2020.
 */

package org.telegram.messenger;

import android.content.Context;
import android.content.SharedPreferences;
import android.os.Build;

import com.android.billingclient.api.ProductDetails;

import java.util.Objects;

public class BuildVars {

    public static boolean DEBUG_VERSION = !BuildConfig.WEGRAM_PUBLIC_BETA && BuildConfig.DEBUG_VERSION;
    public static boolean LOGS_ENABLED = DEBUG_VERSION;
    public static boolean DEBUG_PRIVATE_VERSION = !BuildConfig.WEGRAM_PUBLIC_BETA && BuildConfig.DEBUG_PRIVATE_VERSION;
    public static boolean USE_CLOUD_STRINGS = true;
    public static boolean CHECK_UPDATES = false;
    public static boolean NO_SCOPED_STORAGE = Build.VERSION.SDK_INT <= 29;
    public static String BUILD_VERSION_STRING = BuildConfig.BUILD_VERSION_STRING;

    public static int APP_ID = BuildConfig.WEGRAM_API_ID;
    public static String APP_HASH = BuildConfig.WEGRAM_API_HASH;

    // SafetyNet key for Google Identity SDK, set it to empty to disable
    public static String SAFETYNET_KEY = "";
    public static final String WEGRAM_DOWNLOAD_URL = WegramLinks.DOWNLOAD;
    public static String PLAYSTORE_APP_URL = "https://play.google.com/store/apps/details?id=app.wegram.android";
    public static String HUAWEI_STORE_URL = WEGRAM_DOWNLOAD_URL;
    public static String GOOGLE_AUTH_CLIENT_ID = "";

    public static String HUAWEI_APP_ID = "101184875";

    // You can use this flag to disable Google Play Billing (If you're making fork and want it to be in Google Play)
    public static boolean IS_BILLING_UNAVAILABLE = false;

    // works only on official app ids, disable on your forks
    public static boolean SUPPORTS_PASSKEYS = false;

    // Wegram allocates its second tab to Contacts.
    public static boolean SUPPORTS_FPNV = false;

    static {
        if (!BuildConfig.WEGRAM_PUBLIC_BETA && ApplicationLoader.applicationContext != null) {
            SharedPreferences sharedPreferences = ApplicationLoader.applicationContext.getSharedPreferences("systemConfig", Context.MODE_PRIVATE);
            LOGS_ENABLED = DEBUG_VERSION || sharedPreferences.getBoolean("logsEnabled", DEBUG_VERSION);
            if (LOGS_ENABLED) {
                final Thread.UncaughtExceptionHandler pastHandler = Thread.getDefaultUncaughtExceptionHandler();
                Thread.setDefaultUncaughtExceptionHandler((thread, exception) -> {
                    FileLog.fatal(exception, false);
                    if (pastHandler != null) {
                        pastHandler.uncaughtException(thread, exception);
                    }
                });
            }
        }
    }

    public static boolean allowExternalDigitalPayments() {
        return !BuildConfig.WEGRAM_PLAY_RELEASE;
    }

    public static boolean canPurchaseInApp() {
        return !BuildConfig.WEGRAM_PLAY_RELEASE;
    }

    public static boolean allowNativeWallet() {
        return !BuildConfig.WEGRAM_PLAY_RELEASE;
    }

    public static boolean allowExternalRevenuePayouts() {
        return !BuildConfig.WEGRAM_PLAY_RELEASE;
    }

    public static boolean useInvoiceBilling() {
        return allowExternalDigitalPayments() && (BillingController.billingClientEmpty || DEBUG_VERSION && false
                || ApplicationLoader.isStandaloneBuild() || isBetaApp() && false || isHuaweiStoreApp() || hasDirectCurrency());
    }

    private static boolean hasDirectCurrency() {
        if (!BillingController.getInstance().isReady() || BillingController.PREMIUM_PRODUCT_DETAILS == null) {
            return false;
        }
        for (ProductDetails.SubscriptionOfferDetails offerDetails : BillingController.PREMIUM_PRODUCT_DETAILS.getSubscriptionOfferDetails()) {
            for (ProductDetails.PricingPhase phase : offerDetails.getPricingPhases().getPricingPhaseList()) {
                for (String cur : MessagesController.getInstance(UserConfig.selectedAccount).config.directPaymentsCurrency.get()) {
                    if (Objects.equals(phase.getPriceCurrencyCode(), cur)) {
                        return true;
                    }
                }
            }
        }
        return false;
    }

    private static Boolean betaApp;
    public static boolean isBetaApp() {
        if (betaApp == null) {
            betaApp = ApplicationLoader.applicationContext != null && "org.telegram.messenger.beta".equals(ApplicationLoader.applicationContext.getPackageName());
        }
        return betaApp;
    }


    public static boolean isHuaweiStoreApp() {
        return ApplicationLoader.isHuaweiStoreBuild();
    }

    public static boolean isWegramBuild() {
        final Context context = ApplicationLoader.applicationContext;
        if (context == null) {
            return false;
        }
        final String packageName = context.getPackageName();
        return "app.wegram.android".equals(packageName) || packageName.startsWith("app.wegram.android.");
    }

    public static String getSmsHash() {
        return SmsAppHash.get();
    }
}
