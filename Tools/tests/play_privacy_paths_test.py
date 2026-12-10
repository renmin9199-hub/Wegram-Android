import unittest
from pathlib import Path
from xml.etree import ElementTree

ROOT = Path(__file__).resolve().parents[2] / "TMessagesProj/src/main"
JAVA = ROOT / "java/org/telegram"


def source(path):
    return (JAVA / path).read_text(encoding="utf-8")


class PlayPrivacyPathsTest(unittest.TestCase):
    def test_sync_starts_disabled_and_launch_does_not_request_it(self):
        account = source("messenger/UserConfig.java")
        login = source("ui/LoginActivity.java")
        dialogs = source("ui/DialogsActivity.java")
        self.assertIn('preferences.getBoolean("syncContacts", !BuildConfig.WEGRAM_PLAY_RELEASE)', account)
        self.assertIn("private boolean syncContacts = !BuildConfig.WEGRAM_PLAY_RELEASE;", login)
        self.assertIn("BuildConfig.WEGRAM_PLAY_RELEASE && !syncContacts", login)
        self.assertIn("!BuildConfig.WEGRAM_PLAY_RELEASE && getUserConfig().syncContacts", dialogs)

    def test_permission_prompt_comes_after_consent(self):
        disclosure = source("ui/Components/WegramPlayPrivacy.java")
        settings = source("ui/PrivacySettingsActivity.java")
        contacts = source("ui/ContactsActivity.java")
        self.assertIn("ContactsPermissionAlertNotNow), null)", disclosure)
        self.assertLess(disclosure.index(".setPositiveButton("), disclosure.index("onConsent.run()"))
        self.assertIn("WegramPlayPrivacy.contactSyncDisclosure(activity, getResourceProvider(), () -> askForPermissons(false))", contacts)
        self.assertIn("requestCode != REQUEST_PLAY_CONTACT_SYNC || !awaitingPlayContactPermission", settings)
        self.assertIn("grantResults[0] == PackageManager.PERMISSION_GRANTED", settings)

    def test_location_prompts_and_localizations(self):
        self.assertIn("WegramPlayPrivacy.locationDisclosure(", source("ui/LocationActivity.java"))
        self.assertIn("R.string.WgPlayPhotoLocationDisclosure", source("ui/Components/ChatAttachAlertLocationLayout.java"))
        self.assertIn("R.string.WgPlayLiveLocationDisclosure", source("ui/Components/WegramPlayPrivacy.java"))
        self.assertIn("WegramPlayPrivacy.withLiveLocationDisclosure(", source("ui/Components/AlertsCreator.java"))
        self.assertIn("WegramPlayPrivacy.withLiveLocationDisclosure(", source("ui/LocationActivity.java"))
        expected_names = {
            "WgPlayContactSyncTitle", "WgPlayContactSyncDisclosure", "WgPlayLocationTitle", "WgPlayLocationDisclosure",
            "WgPlayLocationAndPhotoDisclosure", "WgPlayPhotoLocationDisclosure", "WgPlayThemeLocationDisclosure",
            "WgPlayLiveLocationDisclosure",
        }
        for locale in ("values", "values-zh", "values-zh-rCN", "values-zh-rTW"):
            with self.subTest(locale=locale):
                strings = ElementTree.parse(ROOT / "res" / locale / "wegram_play_privacy.xml").findall("string")
                self.assertEqual({item.get("name") for item in strings}, expected_names)
                self.assertTrue(all(item.text.strip() for item in strings))


if __name__ == "__main__":
    unittest.main()
