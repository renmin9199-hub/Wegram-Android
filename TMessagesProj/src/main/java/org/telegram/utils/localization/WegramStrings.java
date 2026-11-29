/* SPDX-License-Identifier: GPL-2.0-or-later */

package org.telegram.utils.localization;

import android.content.Context;
import android.content.res.Configuration;

import androidx.annotation.Nullable;
import androidx.annotation.StringRes;

import org.telegram.messenger.ApplicationLoader;
import org.telegram.messenger.LocaleController;

import java.util.Locale;

/** Reads the fork's bundled string resources with the app's selected language. */
public final class WegramStrings {
    private WegramStrings() {
    }

    public static String getString(@Nullable Context context, @StringRes int resourceId) {
        return contextForLanguage(context).getString(resourceId);
    }

    /** Resolves bundled content in the same locale for strings and illustrated resources. */
    public static Context contextForLanguage(@Nullable Context context) {
        final LocaleController controller = LocaleController.getInstance();
        final boolean followSystem = controller.isFollowingSystemLanguage();
        final Locale nativeLocale = followSystem ? controller.getSystemDefaultLocale() : controller.getCurrentLocale();
        final LocaleController.LocaleInfo pack = followSystem
                ? null : controller.getCurrentLocaleInfo();
        final Locale locale = selectLocale(nativeLocale, pack);

        // Replace the context's locale list so that its system-language entries cannot
        // take precedence over the unqualified English resources for a missing translation.
        // Language reload can refresh a settings adapter while its fragment is detached.
        final Context baseContext = context != null ? context : ApplicationLoader.applicationContext;
        final Configuration configuration = new Configuration(baseContext.getResources().getConfiguration());
        configuration.setLocale(locale);
        return baseContext.createConfigurationContext(configuration);
    }

    private static Locale selectLocale(Locale nativeLocale, LocaleController.LocaleInfo pack) {
        final Locale selected = pack == null ? null : fromPackCode(pack.shortName);
        final Locale base = pack == null ? null : fromPackCode(pack.baseLangCode);
        final Locale candidate = selected != null ? selected : base != null ? base : nativeLocale;
        if (candidate == null) {
            return Locale.ENGLISH;
        }
        if (!"zh".equals(candidate.getLanguage())) {
            return candidate;
        }

        // The native locale can contain only the pack's plural language ("zh").
        // Prefer an explicit script or region on the pack, then its base or native locale.
        Locale chinese = chineseVariant(candidate);
        if (chinese == null) {
            chinese = chineseVariant(base);
        }
        if (chinese == null) {
            chinese = chineseVariant(nativeLocale);
        }
        return chinese != null ? chinese : Locale.SIMPLIFIED_CHINESE;
    }

    private static Locale fromPackCode(String code) {
        if (code == null || code.isEmpty()) {
            return null;
        }
        Locale locale = Locale.forLanguageTag(code.replace('_', '-'));
        int languageLength = locale.getLanguage().length();
        return languageLength == 2 || languageLength == 3 ? locale : null;
    }

    private static Locale chineseVariant(Locale locale) {
        if (locale == null || !"zh".equals(locale.getLanguage())) {
            return null;
        }
        if ("Hant".equals(locale.getScript())) {
            return Locale.TRADITIONAL_CHINESE;
        }
        if ("Hans".equals(locale.getScript())) {
            return Locale.SIMPLIFIED_CHINESE;
        }
        switch (locale.getCountry()) {
            case "TW":
            case "HK":
            case "MO":
                return Locale.TRADITIONAL_CHINESE;
            case "CN":
            case "SG":
                return Locale.SIMPLIFIED_CHINESE;
            default:
                return null;
        }
    }
}
