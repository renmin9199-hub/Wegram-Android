package org.telegram.ui.web;

import android.webkit.CookieManager;
import android.webkit.WebView;

import androidx.webkit.Profile;
import androidx.webkit.ProfileStore;
import androidx.webkit.WebStorageCompat;
import androidx.webkit.WebViewCompat;
import androidx.webkit.WebViewFeature;

import org.telegram.messenger.LocalAccountSession;
import org.telegram.messenger.UserConfig;

import java.nio.charset.StandardCharsets;
import java.util.HashSet;
import java.util.UUID;

/** UI-thread only. One WebView profile for a login, shared by its browser and Mini Apps. */
public final class AccountWebViewProfile {
    private AccountWebViewProfile() {}

    private static final String PREFIX = "wegram_login_v1_";
    private static final HashSet<String> opened = new HashSet<>();
    private static boolean sweptLoggedOutSlots;

    public static boolean supported() {
        try {
            return WebViewFeature.isFeatureSupported(WebViewFeature.MULTI_PROFILE);
        } catch (RuntimeException | LinkageError unavailable) {
            return false;
        }
    }

    public static boolean canClearNetworkCache() {
        try {
            return supported() && WebViewFeature.isFeatureSupported(WebViewFeature.DELETE_BROWSING_DATA);
        } catch (RuntimeException | LinkageError unavailable) {
            return false;
        }
    }

    private static String name(LocalAccountSession login) {
        if (!login.isCurrent()) return null;
        String token = UserConfig.getInstance(login.account()).getNotificationSessionId();
        if (!login.isCurrent() || token == null || token.isEmpty()) return null;
        String key = login.owner() + "/" + token;
        return PREFIX + login.account() + "_" + UUID.nameUUIDFromBytes(key.getBytes(StandardCharsets.UTF_8));
    }

    static boolean signedOut(int account) {
        return account >= 0 && account < UserConfig.MAX_ACCOUNT_COUNT
                && !UserConfig.isAccountActivated(account) && LocalAccountSession.capture(account).owner() == 0;
    }

    /** Invoke before settings or navigation. Never load or hand off a view after a failed binding. */
    static boolean attach(WebView view, LocalAccountSession login) {
        try {
            int account = login.account();
            boolean preLogin = login.owner() == 0;
            if (preLogin ? !signedOut(account) : !login.isCurrent()) return false;
            // Only an explicit unsupported result allows the legacy single-profile path.
            if (!WebViewFeature.isFeatureSupported(WebViewFeature.MULTI_PROFILE)) return true;
            sweepLoggedOutSlots(account);
            if (preLogin) return signedOut(account);
            String profile = name(login);
            if (profile == null || !bind(view, profile) || !login.isCurrent()) return false;
            if (opened.add(profile)) retireProfiles(account, profile);
            return login.isCurrent();
        } catch (RuntimeException | LinkageError unavailable) {
            return false;
        }
    }

    private static boolean bind(WebView view, String profile) {
        WebViewCompat.setProfile(view, profile);
        return profile.equals(WebViewCompat.getProfile(view).getName());
    }

    // Profiles that could not be deleted while loaded are retried once per process, as soon as
    // WebView is initialized anyway, including slots that stay signed out and never open a page.
    private static void sweepLoggedOutSlots(int account) {
        if (sweptLoggedOutSlots) return;
        sweptLoggedOutSlots = true;
        for (int slot = 0; slot < UserConfig.MAX_ACCOUNT_COUNT; slot++) {
            if (slot == account) continue;
            try {
                // A dormant account can have a persisted login without an in-memory user.
                if (signedOut(slot)) retireProfiles(slot, null);
            } catch (RuntimeException | LinkageError unavailable) {
                // Leave this slot for its own next attach() or logout.
            }
        }
    }

    static boolean attachChild(WebView child, WebView parent) {
        try {
            if (!WebViewFeature.isFeatureSupported(WebViewFeature.MULTI_PROFILE)) return true;
            String profile = WebViewCompat.getProfile(parent).getName();
            return profile.startsWith(PREFIX) && bind(child, profile);
        } catch (RuntimeException | LinkageError unavailable) {
            return false;
        }
    }

    /** Never switch to the shared cookie jar if an independent profile is unavailable. */
    static CookieManager cookies(WebView view) {
        try {
            if (!WebViewFeature.isFeatureSupported(WebViewFeature.MULTI_PROFILE)) return CookieManager.getInstance();
            return WebViewCompat.getProfile(view).getCookieManager();
        } catch (RuntimeException | LinkageError unavailable) {
            return null;
        }
    }

    /** Persists this view's profile cookies; silently skips a destroyed view. */
    public static void flushCookies(WebView view) {
        try {
            CookieManager manager = cookies(view);
            if (manager != null) manager.flush();
        } catch (RuntimeException | LinkageError destroyed) {
            // Nothing to persist for a destroyed view.
        }
    }

    public enum Clear { COOKIES, STORAGE, SITE_DATA }

    /** Never use the process-global CookieManager or WebStorage for an account-scoped delete. */
    public static boolean clear(LocalAccountSession login, Clear kind) {
        if (login == null || !supported() || !login.isCurrent() || login.account() != UserConfig.selectedAccount) return false;
        try {
            String profileName = name(login);
            if (profileName == null) return false;
            Profile profile = ProfileStore.getInstance().getProfile(profileName);
            if (profile == null) return true;
            if (!login.isCurrent() || !profileName.equals(profile.getName())) return false;
            if (kind == Clear.COOKIES) {
                CookieManager manager = profile.getCookieManager();
                manager.removeAllCookies(ignored -> manager.flush());
            } else if (kind == Clear.STORAGE) {
                profile.getWebStorage().deleteAllData();
            } else {
                if (!canClearNetworkCache()) return false;
                WebStorageCompat.deleteBrowsingData(profile.getWebStorage(), () -> {});
            }
            return true;
        } catch (RuntimeException unavailable) {
            return false;
        }
    }

    public static void onLogout(int account) {
        if (!supported()) return;
        LocalAccountSession current = LocalAccountSession.capture(account);
        String keep = name(current);
        if (keep == null && !signedOut(account)) return;
        retireProfiles(account, keep);
    }

    private static void retireProfiles(int account, String keep) {
        String prefix = PREFIX + account + "_";
        try {
            ProfileStore store = ProfileStore.getInstance();
            for (String candidate : store.getAllProfileNames()) {
                if (!candidate.startsWith(prefix) || candidate.equals(keep)) continue;
                String suffix = candidate.substring(prefix.length());
                if (!suffix.matches("[a-f0-9]{8}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{4}-[a-f0-9]{12}")) continue;
                opened.remove(candidate);
                try {
                    store.deleteProfile(candidate);
                } catch (IllegalStateException inUse) {
                    // A loaded profile cannot be deleted in this process. Retire its contents now and
                    // retry profile deletion when this slot first opens a WebView in the next process.
                    Profile profile = store.getProfile(candidate);
                    if (profile == null || !candidate.equals(profile.getName())) continue;
                    if (canClearNetworkCache()) {
                        WebStorageCompat.deleteBrowsingData(profile.getWebStorage(), () -> {});
                    } else {
                        CookieManager manager = profile.getCookieManager();
                        manager.removeAllCookies(ignored -> manager.flush());
                        profile.getWebStorage().deleteAllData();
                    }
                }
            }
        } catch (RuntimeException | LinkageError unavailable) {
            // A different login always gets a different profile even if retirement is delayed.
        }
    }
}
