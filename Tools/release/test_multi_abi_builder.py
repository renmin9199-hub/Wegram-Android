"""Pure metadata tests for the local release runner."""

import copy
import tempfile
import unittest
from pathlib import Path

from build_multi_abi import ABIS, apk_outputs, copy_website_outputs, gradle_arguments, play_abis
from release_common import PACKAGE, architecture_apk_name, write_json

VERSION = "13.4.6"
CODE = 74379


def metadata():
    elements = []
    for abi in (*ABIS, "universal"):
        filters = [] if abi == "universal" else [{"filterType": "ABI", "value": abi}]
        elements.append({"outputFile": f"app-{abi}.apk", "versionName": VERSION, "versionCode": CODE, "filters": filters})
    return {"artifactType": {"type": "APK"}, "applicationId": PACKAGE, "variantName": "afatRelease",
            "elements": elements}


class MultiAbiBuilderTests(unittest.TestCase):
    def test_copies_each_apk_under_its_release_name(self):
        with tempfile.TemporaryDirectory() as temp:
            folder = Path(temp)
            checkout, out = folder / "checkout", folder / "evidence"
            gradle_out = checkout / "TMessagesProj_App/build/intermediates/apk/afat/release"
            gradle_out.mkdir(parents=True)
            out.mkdir()
            manifest = metadata()
            write_json(gradle_out / "output-metadata.json", manifest)
            for abi, name in apk_outputs(manifest, VERSION, CODE).items():
                (gradle_out / name).write_text(abi, encoding="utf-8")
            copy_website_outputs(checkout, out, VERSION, CODE)
            self.assertEqual({p.name: p.read_text(encoding="utf-8") for p in out.iterdir()},
                             {architecture_apk_name(VERSION, CODE, abi): abi for abi in (*ABIS, "universal")})

    def test_rejects_mixed_identity_or_malformed_abi_matrix(self):
        base = metadata()
        scenarios = {
            "missing": {**base, "elements": base["elements"][1:]},
            "wrong application": {**base, "applicationId": "app.wegram.android"},
        }
        for title, properties in (
            ("duplicate file", {"outputFile": "APP-ARMEABI-V7A.apk"}),
            ("parent path", {"outputFile": "../app.apk"}),
            ("wrong version code", {"versionCode": CODE - 10}),
            ("duplicate ABI", {"filters": [{"filterType": "ABI", "value": "armeabi-v7a"}]}),
            ("unexpected ABI", {"filters": [{"filterType": "ABI", "value": "mips"}]}),
            ("duplicate universal", {"filters": []}),
        ):
            current = copy.deepcopy(base)
            current["elements"][0].update(properties)
            scenarios[title] = current
        for title, current in scenarios.items():
            with self.subTest(title=title), self.assertRaises(ValueError):
                apk_outputs(current, VERSION, CODE)

    def test_website_and_play_keep_their_respective_build_modes(self):
        website = gradle_arguments("website", False)
        play = gradle_arguments("play", True)
        self.assertEqual(website[0], ":TMessagesProj_App:assembleAfatRelease")
        self.assertIn("-PwegramWebsiteApkMatrix=true", website)
        self.assertIn("-PwegramPublicBeta=true", website)
        self.assertIn("-PWEGRAM_FIREBASE_ENABLED=true", website)
        self.assertNotIn("-PWEGRAM_FIREBASE_ENABLED=true", play)
        self.assertNotIn("-PwegramPlayRelease=true", website)
        self.assertEqual(play[0], ":TMessagesProj_App:bundleAfatRelease")
        self.assertIn("-PwegramPlayRelease=true", play)
        self.assertIn("--offline", play)
        self.assertNotIn("-PwegramPublicBeta=true", play)
        self.assertFalse(any(arg.startswith("-Pandroid.injected.build.abi") for arg in website + play))

    def test_play_subset_retains_corresponding_64_bit_abis(self):
        abis = play_abis("arm64-v8a,armeabi-v7a")
        self.assertIn("-PwegramPlayAbis=arm64-v8a,armeabi-v7a", gradle_arguments("play", False, abis))
        for invalid in ("x86", "armeabi-v7a,x86_64", "arm64-v8a,arm64-v8a", "mips"):
            with self.subTest(abis=invalid), self.assertRaises(ValueError):
                play_abis(invalid)


if __name__ == "__main__":
    unittest.main()
