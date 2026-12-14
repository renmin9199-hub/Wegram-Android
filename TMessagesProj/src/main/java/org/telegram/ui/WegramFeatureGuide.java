// SPDX-License-Identifier: GPL-2.0-or-later

package org.telegram.ui;

import android.content.Context;
import android.content.res.XmlResourceParser;

import org.telegram.messenger.BuildConfig;
import org.telegram.messenger.FileLog;
import org.telegram.messenger.R;
import org.telegram.messenger.UserConfig;
import org.telegram.messenger.WegramNewsFollowing;
import org.telegram.messenger.WegramTestUpdatePackage;
import org.telegram.utils.localization.WegramStrings;
import org.xmlpull.v1.XmlPullParser;

import java.text.Normalizer;
import java.util.ArrayList;
import java.util.HashSet;
import java.util.Locale;

/** Bundled feature descriptions, with the same availability rules as their entry points. */
final class WegramFeatureGuide {
    enum Category {
        CHATS(R.string.WgGuideChats),
        MESSAGES(R.string.WgGuideMessages),
        CONTACTS(R.string.WgGuideContacts),
        SAFETY(R.string.WgGuideSafety),
        ACCOUNTS(R.string.WgGuideAccounts),
        CONTENT(R.string.WgGuideContent),
        APPEARANCE(R.string.WgGuideAppearance),
        SERVICES(R.string.WgGuideServices);

        final int title;

        Category(int title) {
            this.title = title;
        }
    }

    record Feature(String id, Category category, String title, String purpose, String entry,
                   String usage, String rules, String action, String searchIndex) {
        boolean matches(String[] terms) {
            for (String term : terms) {
                if (!searchIndex.contains(term)) {
                    return false;
                }
            }
            return true;
        }
    }

    private static final int[] CATALOGS = {
            R.xml.wegram_guide_chats, R.xml.wegram_guide_accounts, R.xml.wegram_guide_services
    };

    private WegramFeatureGuide() {}

    static ArrayList<Feature> load(Context context, int account) {
        Context language = WegramStrings.contextForLanguage(context);
        ArrayList<Feature> features = new ArrayList<>();
        HashSet<String> ids = new HashSet<>();
        for (int catalog : CATALOGS) {
            try (XmlResourceParser xml = language.getResources().getXml(catalog)) {
                while (xml.next() != XmlPullParser.END_DOCUMENT) {
                    if (xml.getEventType() != XmlPullParser.START_TAG || !"feature".equals(xml.getName())) {
                        continue;
                    }
                    try {
                        String id = xml.getAttributeValue(null, "id");
                        if (id == null || ids.contains(id) || !available(context, account, xml.getAttributeValue(null, "audience"))) {
                            continue;
                        }
                        Category category = Category.valueOf(xml.getAttributeValue(null, "category").toUpperCase(Locale.ROOT));
                        String title = text(language, xml, "title");
                        String purpose = text(language, xml, "purpose");
                        String entry = text(language, xml, "entry");
                        String usage = text(language, xml, "usage");
                        String rules = text(language, xml, "rules");
                        String aliases = text(language, xml, "aliases");
                        String index = normalize(language.getString(category.title) + " " + title + " " + purpose
                                + " " + entry + " " + usage + " " + rules + " " + aliases);
                        features.add(new Feature(id, category, title, purpose, entry, usage, rules,
                                xml.getAttributeValue(null, "action"), index));
                        ids.add(id);
                    } catch (RuntimeException e) {
                        FileLog.e(e);
                    }
                }
            } catch (Exception e) {
                FileLog.e(e);
            }
        }
        return features;
    }

    static String normalize(String text) {
        return Normalizer.normalize(text, Normalizer.Form.NFKC).toLowerCase(Locale.ROOT).trim();
    }

    private static String text(Context context, XmlResourceParser xml, String attr) {
        int resource = xml.getAttributeResourceValue(null, attr, 0);
        return resource == 0 ? "" : context.getString(resource);
    }

    private static boolean available(Context context, int account, String audience) {
        if (audience == null) {
            return true;
        }
        return switch (audience) {
            case "website" -> WegramTestUpdatePackage.isPublicBetaAvailable(context);
            case "play" -> BuildConfig.WEGRAM_PLAY_RELEASE;
            case "non_play" -> !BuildConfig.WEGRAM_PLAY_RELEASE;
            case "premium" -> UserConfig.getInstance(account).isPremium();
            case "official_news" -> WegramNewsFollowing.canUseOfficialNews(account);
            case "multiple_accounts" -> UserConfig.getActivatedAccountsCount() > 1;
            default -> false;
        };
    }
}
