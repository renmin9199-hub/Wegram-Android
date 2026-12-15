#!/usr/bin/env python3
"""Verify guide resources after shrink, stable entries, search and release conditions."""

import argparse
import csv
import json
from pathlib import Path
import re
import subprocess
import tempfile
import xml.etree.ElementTree as ET


REPO = Path(__file__).resolve().parents[2]
MAIN = REPO / "TMessagesProj/src/main"
CATEGORIES = ("chats", "messages", "contacts", "safety", "accounts", "content", "appearance", "services")
FIELDS = ("title", "purpose", "entry", "usage", "rules", "aliases")
CATALOGS = ("wegram_guide_chats", "wegram_guide_accounts", "wegram_guide_services")


def strings(*directories, release=False):
    result = {}
    for directory in directories:
        for file in sorted((MAIN / "res" / directory).glob("*.xml")):
            if release and file.name == "strings.xml":
                continue
            for node in ET.parse(file).getroot():
                if node.tag == "string" or (node.tag == "item" and node.get("type") == "string"):
                    result[node.attrib["name"]] = "".join(node.itertext()).strip()
    return result


def value(ref, resources, fallback=None):
    if not ref:
        return ""
    key = ref.removeprefix("@string/")
    assert ref == "@string/" + key
    result = resources.get(key)
    if result is None and fallback is not None:
        result = fallback.get(key)
    assert result, key
    return value(result, resources, fallback) if result.startswith("@string/") else result


def catalogs():
    return [item.attrib for catalog in CATALOGS for item in
            ET.parse(MAIN / "res/xml" / f"{catalog}.xml").getroot().findall("feature")]


def check_catalog(english, chinese, traditional_chinese, entries):
    ui = MAIN / "java/org/telegram/ui"
    page = (ui / "WegramFeatureGuideActivity.java").read_text(encoding="utf-8")
    settings = (ui / "WegramSettingsActivity.java").read_text(encoding="utf-8")
    model = (ui / "WegramFeatureGuide.java").read_text(encoding="utf-8")
    assert settings.count("new WegramFeatureGuideActivity(currentAccount)") == 1
    assert ".addItem(FEATURE_GUIDE" in settings and ".infoLink(FEATURE_GUIDE" in settings
    assert "asShadow(text(R.string.WgUnrepliedDescription))" not in settings
    assert "currentAccount != UserConfig.selectedAccount" in page
    assert "getLocalDataSession(owner) != session" in page
    assert "destination.setCurrentAccount(currentAccount)" in page
    assert "expanded = EnumSet.noneOf" in page
    assert "searching ? !collapsedInSearch.contains(category)" in page
    row = page.split("private TextCell clickableRow(", 1)[1].split("private final class CategoryCard", 1)[0]
    assert "Theme.key_settings_listSelector" in row and "ThemeBind.selectorBackground(cell," in row
    assert "Theme.createSelectorDrawable(Theme.getColor(selector, provider), Theme.RIPPLE_MASK_ALL)" in row, (
        "Guide rows must use a full-width ripple, not the default 20dp icon ripple"
    )
    card_views = page.split("private final class CategoryCard", 1)[1].split("private void openSettings", 1)[0]
    assert card_views.count("header = clickableRow(context)") == 2
    assert "link = clickableRow(getContext())" in card_views
    assert "FeatureRows extends LinearLayout implements Theme.Colorable" in card_views
    assert "link.setColors(key, key)" in card_views and "linkColorKey != key" in card_views
    assert re.search(r"Theme\.isWegramMistyCeladon\(getResourceProvider\(\)\)\s*"
                     r"\? Theme\.key_windowBackgroundWhiteBlueIcon : Theme\.key_windowBackgroundWhiteBlueText4", card_views)
    celadon = (MAIN / "assets/misty_celadon.attheme").read_bytes().splitlines()
    assert b"windowBackgroundWhiteBlueIcon=#FFB6DFD0" in celadon
    assert "link.setTextAndIcon(" in card_views and "updateColors();" in card_views.split("link.setTextAndIcon(", 1)[1]
    assert "ThemeBind.fillBackground(card," in card_views
    assert "body.setVisibility(open ? VISIBLE : GONE)" in card_views
    assert "details.setVisibility(open ? VISIBLE : GONE)" in card_views
    assert "adapter.update(" not in card_views and "setSectionsDrawBackground(" not in page
    watcher = page.split("public void onTextChanged(", 1)[1].split("public void afterTextChanged(", 1)[0]
    assert "adapter.update(true)" in watcher and "adapter.update(false)" not in watcher
    assert "searchItem = UItem.asCustomShadow(searchRow, 62)" in page
    assert "items.add(searchItem)" in page
    assert {row["category"] for row in entries} == set(CATEGORIES)
    by_id = {row["id"]: row for row in entries}
    assert len(by_id) == len(entries)
    assert all(re.fullmatch(r"[a-z][a-z0-9_]*", key) for key in by_id)
    inventory = (REPO / "docs/WEGRAM_FEATURE_GUIDE.md").read_text(encoding="utf-8")
    assert set(re.findall(r"^\| `([a-z][a-z0-9_]*)` \|", inventory, re.M)) == by_id.keys()
    assert {"unreplied", "folder_show_unread", "freeze_group_position", "composer_undo", "forward_receipt",
            "contact_folder_backup", "news_following", "private_chat_protection",
            "website_updates", "play_contacts_consent"} <= by_id.keys()
    assert not ({"channel_videos", "liquid_glass", "test_updates", "local_dialog_categories"} & by_id.keys())
    assert f"指南共收录 {len(entries)} 项" in inventory
    for locale in (english, chinese, traditional_chinese):
        assert not any(key.startswith("WgGuideLocalDialogCategories") for key in locale)
    assert by_id["website_updates"]["audience"] == "website"
    assert by_id["play_location_consent"]["audience"] == "play"
    assert not by_id["news_following"].get("audience")
    extras = json.loads((REPO / "Tools/themes/installed.json").read_text("utf-8"))
    expected = {"theme_" + name for name in ("amber_sky", "book_pavilion", "pistachio_cherry",
                                             "lavender_rose", "misty_celadon", "obsidian_gold")}
    expected.update("theme_" + row["id"] for row in extras)
    assert {key for key in by_id if key.startswith("theme_")} == expected
    assert all(row.get("action") != "we_settings" for row in entries), "Only dedicated settings pages need a shortcut"
    assert by_id["news_following"]["action"] == "news_settings"

    for row in entries:
        for field in FIELDS:
            ref = row.get(field)
            if field in FIELDS[:4]:
                assert ref, (row["id"], field)
            if ref:
                assert value(ref, english) and value(ref, chinese) and value(ref, traditional_chinese)
        if "action" in row:
            assert f'"{row["action"]}"' in page, row
        if "audience" in row:
            assert f'case "{row["audience"]}"' in model, row
    return model


def check_search_and_audience(args, model, english, chinese, traditional_chinese, entries):
    record = model.split("    record Feature(", 1)[1].split("    private static final int[] CATALOGS", 1)[0]
    load = model.split("    static ArrayList<Feature> load(", 1)[1].split("    private static boolean available(", 1)[0]
    audience = model.split("    private static boolean available(", 1)[1].rsplit("\n}", 1)[0]
    script = """import java.nio.file.*;
import java.text.Normalizer;
import java.util.*;

class FeatureGuideCheck {
    enum Category { CHATS; final int title = 1; }
    static final int[] CATALOGS = { 1 };
    interface XmlPullParser { int END_DOCUMENT = 1; int START_TAG = 2; }
    static class XmlResourceParser implements AutoCloseable {
        int position = -1;
        int next() { return ++position == 5 ? XmlPullParser.END_DOCUMENT : XmlPullParser.START_TAG; }
        int getEventType() { return XmlPullParser.START_TAG; }
        String getName() { return "feature"; }
        String getAttributeValue(String ns, String key) {
            if (key.equals("id")) return "entry" + (position > 0 && position < 4 ? 1 : position);
            if (key.equals("category")) return "chats";
            return null;
        }
        int getAttributeResourceValue(String ns, String key, int fallback) {
            return key.equals("title") && position == 1 ? 2 : 1;
        }
        public void close() {}
    }
    static class Context {
        Context getResources() { return this; }
        XmlResourceParser getXml(int id) { return new XmlResourceParser(); }
        String getString(int id) {
            if (id == 2) throw new IllegalStateException("Unavailable string");
            return "Surviving label";
        }
    }
    static class FileLog { static void e(Exception e) {} }
    static class WegramStrings { static Context contextForLanguage(Context context) { return context; } }
    static class BuildConfig { static boolean WEGRAM_PLAY_RELEASE; }
    static class WegramTestUpdatePackage {
        static boolean isPublicBetaAvailable(Context context) { return !BuildConfig.WEGRAM_PLAY_RELEASE; }
    }
    static class UserConfig {
        static int getActivatedAccountsCount() { return 2; }
        static UserConfig getInstance(int account) { return new UserConfig(); }
        boolean isPremium() { return false; }
    }
    static class WegramNewsFollowing { static boolean canUseOfficialNews(int account) { return account == 1; } }
    static void check(boolean value, String message) {
        if (!value) throw new AssertionError(message);
    }
""" + "record Feature(" + record + "static ArrayList<Feature> load(" + load + (
        "static boolean available(" + audience
    ) + """
    public static void main(String[] args) throws Exception {
        var surviving = load(new Context(), 0);
        check(surviving.stream().map(Feature::id).toList().equals(List.of("entry0", "entry1", "entry4")),
                "one broken entry must leave its siblings available and allow a valid entry with the same ID");
        for (String line : Files.readAllLines(Path.of(args[0]))) {
            String[] parts = line.split("\\t", 4);
            Feature feature = new Feature(parts[0], Category.CHATS, "", "", "", "", "", null, normalize(parts[3]));
            check(feature.matches(normalize(parts[2]).split("\\s+")) == Boolean.parseBoolean(parts[1]), parts[0] + ": " + parts[2]);
        }
        check(available(null, 0, "website") && !available(null, 0, "play"), "website filtering");
        BuildConfig.WEGRAM_PLAY_RELEASE = true;
        check(!available(null, 0, "website") && !available(null, 0, "non_play") && available(null, 0, "play"), "Play filtering");
        check(available(null, 0, null) && !available(null, 0, "developer"), "public guide only");
        check(available(null, 0, "multiple_accounts"), "account-scope entry");
        check(!available(null, 0, "official_news") && available(null, 1, "official_news"), "official News entitlement");
    }
}
"""
    by_id = {row["id"]: row for row in entries}
    scenarios = [
        ("unreplied", True, "ＮＯ ＲＥＰＬＹ", english),
        ("unreplied", True, "未回复", chinese),
        ("unreplied", True, "未接来电", chinese),
        ("unreplied", True, "missed video call", english),
        ("unreplied", True, "未接視訊", traditional_chinese),
        ("folder_show_unread", True, "文件夹 只看未读", chinese),
        ("contact_folder_backup", True, "backup restore", english),
        ("news_following", True, "关注", chinese),
        ("launcher_icons", True, "水色 奢华 幽紫 中国红", chinese),
        ("launcher_icons", True, "水色 奢華 幽紫 中國紅", traditional_chinese),
        ("unreplied", True, "待回覆", traditional_chinese),
        ("unreplied", False, "desktop icon", english),
    ]
    with tempfile.TemporaryDirectory(prefix="wegram-guide-") as scratch:
        root = Path(scratch)
        data = root / "cases.tsv"
        with data.open("w", encoding="utf-8", newline="") as file:
            writer = csv.writer(file, delimiter="\t", lineterminator="\n")
            for feature_id, match, query, language in scenarios:
                index = " ".join(" ".join(value(by_id[feature_id].get(field), language).split()) for field in FIELDS)
                writer.writerow((feature_id, str(match).lower(), query, index.replace('"', "")))
        source = root / "FeatureGuideCheck.java"
        source.write_text(script, encoding="utf-8")
        subprocess.run([args.javac, "-encoding", "UTF-8", "-d", str(root), str(source)], check=True)
        subprocess.run([args.java, "-cp", str(root), "FeatureGuideCheck", str(data)], check=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--javac", default="javac")
    parser.add_argument("--java", default="java")
    args = parser.parse_args()
    english = strings("values", release=True)
    chinese = strings("values-zh", "values-zh-rCN", release=True)
    traditional_chinese = strings("values-zh-rTW", release=True)
    entries = catalogs()
    model = check_catalog(english, chinese, traditional_chinese, entries)
    check_search_and_audience(args, model, english, chinese, traditional_chinese, entries)
    print(f"PASS {len(entries)} guide entries in English and both Chinese variants, resilient parsing, search and release filtering")


if __name__ == "__main__":
    main()
