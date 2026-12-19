"""Check native theme generation without writing to the application checkout."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
import hashlib
import json
import shutil
import sys
import unittest
import xml.etree.ElementTree as ET

REPO = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(REPO / "Tools/themes"))
import create_theme as builder
from palette import BASES, render


class ThemeRecipe(unittest.TestCase):
    def setUp(self):
        work = TemporaryDirectory()
        self.addCleanup(work.cleanup)
        self.repo = repo = Path(work.name).resolve()
        main = Path("TMessagesProj/src/main")
        assets = main / "assets"
        self.assets = repo / assets
        ui = main / "java/org/telegram/ui"
        files = [ui / filename for filename in ("ActionBar/Theme.java", "Components/FragmentSearchField.java",
                                                "WegramDialogsHeader.java", "ProfileActivity.java")]
        files += [Path("docs/WEGRAM_FEATURE_GUIDE.md"), builder.INDEX, main / "res/xml/wegram_guide_services.xml"]
        for pat in ("values*/wegram_theme.xml", "values*/wegram_guide_services.xml"):
            files.extend(p.relative_to(REPO) for p in (REPO/main/"res").glob(pat))
        for base in BASES:
            files.extend(builder.asset_paths(assets, base))
        for entry in builder.read_json(REPO / builder.INDEX):
            files.extend(builder.asset_paths(assets, entry["id"]))
        for file in files:
            (repo / file).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(REPO / file, repo / file)
        self.originals = self.original_sha()
        self.recipe = repo / "sample.json"
        self.source = builder.read_json(REPO / "Tools/themes/example.json")
        self.source.update(id="fixture_ocean_test", page=str(self.assets / "wegram_root_bg_amber_sky.jpg"),
                           names={"en":"Ocean QA","zh":"试海甲","zh-TW":"試海甲"})

    def original_sha(self):
        return [hashlib.sha256(p.read_bytes()).digest() for b in BASES for p in builder.asset_paths(self.assets, b)]

    def plan(self):
        self.recipe.write_text(json.dumps(self.source), encoding="utf-8")
        return builder.plan(self.repo, self.recipe)

    def test_templates_and_strict_palette(self):
        current = [builder.check_record(t, n) for n, t in enumerate(builder.catalogue(self.repo, self.assets), 12)]
        self.assertFalse(builder.registry.native_files(self.repo, current, current))
        brightness = {t["id"]: t["pageBrightness"] for t in current}
        self.assertEqual(brightness["starry_reverie"], 78)
        self.assertEqual(brightness["dragon_rider"], 100)
        self.source.pop("footer", None)  # Test each native footer, not the example's light one.
        for base in BASES:
            src = (self.assets / (base + ".attheme")).read_bytes()
            self.assertEqual(render(self.assets, base, {})[0], src)
            out, colors = render(self.assets, base, {"inline":"#ADCBDDDD", "inlineText":"#111111"})
            self.assertEqual(colors["chat_inlineBotButtonBackground"], "#ADCBDDDD")
            self.assertEqual(out.partition(b"\nWPS\n")[2], src.partition(b"\nWPS\n")[2])
            if "--artwork" in sys.argv:
                self.source.update(base=base, colors={}, page=str(self.assets/f"wegram_root_bg_{base}.jpg"))
                self.assertEqual(self.plan()[1]["searchAlpha"], builder.STYLES[base][1])
        for patch_value in ({"accent":"red"}, {"unexpected":"#333333"}, {"overrides":{"bogus":"#111111"}}):
            with self.assertRaises(ValueError):
                render(self.assets, BASES[0], patch_value)
        for key in ("amber_sky","frosted_glacier","../bad","NotSafe"):
            self.source["id"]=key
            with self.assertRaises(ValueError):
                self.plan()

    def test_page_brightness_and_shade(self):
        with patch.object(builder.artwork, "check", return_value={"searchAlpha": 204}):
            self.source["footer"] = "#AbCcEf"
            changes, report = self.plan()
            self.assertEqual(report["pageBrightness"], 100)
            self.assertEqual(report["shade"], "#ABCCEF")
            header = next(p for p in changes if p.name == "WegramDialogsHeader.java")
            self.assertIn(b"EXTRA_FIXTURE_OCEAN_TEST(0xABCCEF, 100),", changes[header])
            self.assertIn(b'case "wegram_root_bg_fixture_ocean_test.jpg" -> Palette.EXTRA_FIXTURE_OCEAN_TEST;',
                          changes[header])
            builder.install(changes)
            self.assertEqual(self.plan()[0], {})

            for brightness in (1, 85, 100):
                self.source.update(pageBrightness=brightness, shade="#112244")
                changes, report = self.plan()
                self.assertEqual(set(changes), {header, self.repo / builder.INDEX})
                self.assertIn(f"EXTRA_FIXTURE_OCEAN_TEST(0x112244, {brightness}),".encode(), changes[header])
                builder.install(changes)
                del self.source["pageBrightness"], self.source["shade"]
                changes, report = self.plan()
                self.assertEqual(changes, {})
                self.assertEqual(report["pageBrightness"], brightness)
                self.assertEqual(report["shade"], "#112244")
            self.assertEqual(self.original_sha(), self.originals)

    def test_invalid_page_brightness(self):
        record = builder.catalogue(self.repo, self.assets)[0]
        for value in (None, False, True, 0, 101, -1, 85.0, "85"):
            with self.subTest(value=value):
                self.source["pageBrightness"] = value
                with self.assertRaisesRegex(ValueError, "pageBrightness"):
                    self.plan()
                with self.assertRaisesRegex(ValueError, "pageBrightness"):
                    builder.check_record(dict(record, pageBrightness=value), record["order"])

    def test_invalid_artwork_and_low_contrast(self):
        if "--artwork" not in sys.argv:
            self.skipTest("real JPEG checks use --artwork")
        self.source["colors"] = {"inline":"#112233", "inlineText":"#112233"}
        with self.assertRaises(ValueError):
            self.plan()
        self.source["colors"] = {}
        bad = self.repo / "incomplete.jpg"
        bad.write_bytes(b"\xff\xd8\xff\x00\xff\xd9")
        self.source["page"] = str(bad)
        with self.assertRaises(ValueError):
            self.plan()
        self.assertEqual(self.original_sha(), self.originals)

    @unittest.skipUnless("--artwork" in sys.argv, "real JPEG checks use --artwork")
    def test_saved_and_builtin_bubble_contrast(self):
        # Isolate ordinary message text on a black wallpaper with opaque white bubbles.
        self.source["colors"] = {
            "inline": "#FFFFFF", "inlineText": "#000000",
            "incoming": "#FFFFFF", "outgoing": "#FFFFFF",
            "overrides": {key: "#000000" for key in builder.artwork._GRADIENT},
        }
        overrides = self.source["colors"]["overrides"]
        for key in ("chat_outBubbleGradient", "chat_outBubbleGradient2", "chat_outBubbleGradient3"):
            overrides[key] = "#00000000"
        ratios = self.plan()[1]["ratios"]
        for direction in ("Incoming", "Outgoing"):
            self.assertEqual(ratios[direction.lower() + "Text"], 21.0)
            # White with alpha 191 over black gives #BFBFBF.
            self.assertAlmostEqual(ratios["builtIn" + direction + "Text"], 11.4199, places=4)

        for name, key in (("Incoming", "chat_inBubble"), ("Outgoing", "chat_outBubble")):
            with self.subTest(direction=name):
                # Opaque #808080 passes with black text, but becomes too dark at 75%.
                overrides[key] = "#808080"
                with self.assertRaisesRegex(ValueError, "builtIn" + name + "Text contrast"):
                    self.plan()
                # An overly transparent exported bubble must still fail its own check.
                overrides[key] = "#40FFFFFF"
                with self.assertRaisesRegex(ValueError, name.lower() + "Text contrast"):
                    self.plan()
                del overrides[key]

        for key in ("chat_outBubbleGradient", "chat_outBubbleGradient2", "chat_outBubbleGradient3"):
            with self.subTest(stop=key):
                for shade in ("#808080", "#00808080"):
                    overrides[key] = shade
                    with self.assertRaisesRegex(ValueError, "builtInOutgoingText contrast"):
                        self.plan()
                overrides[key] = "#FFFFFF"
        self.assertEqual(self.original_sha(), self.originals)

    def test_plan_apply_update_and_rollback(self):
        # The standard host interpreter is dependency-free. Exercise the real
        # decoder separately with --artwork on the image preparation machine.
        if "--artwork" not in sys.argv:
            stub = patch.object(builder.artwork, "check", return_value={"searchAlpha":204})
            stub.start()
            self.addCleanup(stub.stop)
        changes, report = self.plan()
        self.assertFalse((self.assets/"fixture_ocean_test.attheme").exists())
        snapshots = {p: p.read_bytes() if p.exists() else None for p in changes}
        real = builder._atomic
        def fail(p,data):
            if p == list(changes)[-1]:
                raise OSError("test interruption")
            real(p,data)
        with patch.object(builder, "_atomic", fail), self.assertRaises(OSError):
            builder.install(changes)
        self.assertEqual(snapshots, {p:p.read_bytes() if p.exists() else None for p in changes})
        builder.install(changes)
        self.assertEqual(self.plan()[0], {})
        self.source["names"]["zh"]="试海乙"
        builder.install(self.plan()[0])
        self.assertEqual(self.plan()[0], {})
        self.source.update(id="fixture_second_test", base="obsidian_gold", colors={},
                           names={"en":"QA Night", "zh":"试夜", "zh-TW":"試夜"})
        self.source.pop("page")
        other, report2 = self.plan()
        self.assertEqual(report2["order"], report["order"]+1)
        builder.install(other)
        self.assertEqual(self.plan()[0], {})
        self.assertEqual(self.original_sha(), self.originals)
        for p in changes:
            if p.suffix == ".xml":
                ET.parse(p)
        catalogue = builder.catalogue(self.repo,self.assets)
        self.assertEqual([r["id"] for r in catalogue[-2:]],["fixture_ocean_test","fixture_second_test"])
        java = next(p for p in changes if p.name=="Theme.java")
        source=java.read_text("utf-8")
        self.assertIn('getTheme("wegram_fixture_ocean_test")', source)
        self.assertIn('getTheme("wegram_fixture_second_test")', source)
        java.write_text(source.replace('getTheme("wegram_fixture_ocean_test")','null'), encoding="utf-8")
        with self.assertRaises(ValueError):
            self.plan()


if __name__ == "__main__":
    unittest.main(argv=[sys.argv[0]])
