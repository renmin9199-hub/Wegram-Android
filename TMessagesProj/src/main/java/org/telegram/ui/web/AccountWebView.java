package org.telegram.ui.web;

import android.content.Context;
import android.webkit.CookieManager;
import android.webkit.ValueCallback;
import android.webkit.WebView;
import android.widget.Toast;

import org.telegram.messenger.LocalAccountSession;
import org.telegram.messenger.LocaleController;
import org.telegram.messenger.R;

import java.util.Map;

/** Bind before the first navigation, including embedded media, games and payment pages. */
public class AccountWebView extends WebView {
    final LocalAccountSession webLogin;
    private final boolean profileReady;
    private boolean destroyed;
    private boolean reportedFailure;

    public AccountWebView(Context context, int account) {
        super(context);
        webLogin = LocalAccountSession.capture(account);
        profileReady = AccountWebViewProfile.attach(this, webLogin);
    }

    public final boolean canLoad() {
        return profileReady && !destroyed && (webLogin.isCurrent()
                || webLogin.owner() == 0 && AccountWebViewProfile.signedOut(webLogin.account()));
    }

    public final void enableThirdPartyCookies(boolean browser) {
        if (!canLoad()) return;
        CookieManager manager = AccountWebViewProfile.cookies(this);
        if (manager == null) return;
        if (browser) manager.setAcceptCookie(true);
        manager.setAcceptThirdPartyCookies(this, true);
        if (browser) manager.flush();
    }

    private boolean allowNavigation() {
        if (canLoad()) return true;
        if (!destroyed && !profileReady && !reportedFailure) {
            reportedFailure = true;
            Toast.makeText(getContext(), LocaleController.getString(R.string.WebErrorInfo), Toast.LENGTH_SHORT).show();
        }
        return false;
    }

    @Override
    public void loadUrl(String url) {
        if (allowNavigation()) super.loadUrl(url);
    }

    @Override
    public void loadUrl(String url, Map<String, String> headers) {
        if (allowNavigation()) super.loadUrl(url, headers);
    }

    @Override
    public void postUrl(String url, byte[] postData) {
        if (allowNavigation()) super.postUrl(url, postData);
    }

    @Override
    public void loadData(String data, String mimeType, String encoding) {
        if (allowNavigation()) super.loadData(data, mimeType, encoding);
    }

    @Override
    public void loadDataWithBaseURL(String baseUrl, String data, String mimeType, String encoding, String historyUrl) {
        if (allowNavigation()) super.loadDataWithBaseURL(baseUrl, data, mimeType, encoding, historyUrl);
    }

    @Override
    public void reload() {
        if (allowNavigation()) super.reload();
    }

    @Override
    public void evaluateJavascript(String script, ValueCallback<String> callback) {
        if (canLoad()) {
            super.evaluateJavascript(script, callback);
        } else if (callback != null) {
            callback.onReceiveValue("null");
        }
    }

    @Override
    public void destroy() {
        destroyed = true;
        super.destroy();
    }
}
