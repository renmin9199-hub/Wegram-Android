"""Focused stdlib tests. Run: python -m unittest -v test_wegram_ui_preflight.py"""

import contextlib
import io
from pathlib import Path
import struct
import sys
import tempfile
import unittest
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parent))
import wegram_ui_preflight as preflight


class PreflightTests(unittest.TestCase):
    def test_sdk_auto_discovery_skips_stale_directory_but_honors_explicit_path(self):
        with tempfile.TemporaryDirectory() as directory:
            stale = Path(directory) / "old-sdk"
            current = Path(directory) / "new-sdk"
            stale.mkdir()
            (current / "platform-tools").mkdir(parents=True)
            environ = {"ANDROID_SDK_ROOT": str(stale), "ANDROID_HOME": str(current)}
            self.assertEqual(preflight.find_sdk(None, environ)["path"], str(current))
            self.assertEqual(preflight.find_sdk(str(stale), environ)["status"], "NEEDS_SETUP")

    def test_missing_sdk_never_claims_ready_or_app_test(self):
        with tempfile.TemporaryDirectory() as directory:
            args = preflight.parser().parse_args(["--sdk", str(Path(directory) / "absent")])
            report = preflight.make_report(args, environ={"PATH": ""})
        self.assertEqual(report["environment"]["status"], "NEEDS_SETUP")
        self.assertEqual(report["application_test"]["status"], "NOT_RUN")
        self.assertEqual(report["application_test"]["compatibility_16kb"], "NOT_VERIFIED")
        self.assertEqual(report["devices"], [])

    def test_apk_abi_metadata_only_and_invalid_zip(self):
        with tempfile.TemporaryDirectory() as directory:
            apk = Path(directory) / "candidate.apk"
            with zipfile.ZipFile(apk, "w") as archive:
                archive.writestr("AndroidManifest.xml", b"test-only placeholder")
                archive.writestr("lib/arm64-v8a/libexample.so", b"not an ELF")
                archive.writestr("lib/x86_64/libexample.so", b"not an ELF")
                archive.writestr("assets/lib/x86/libignored.so", b"ignored")
            result = preflight.inspect_apk(str(apk))
            self.assertEqual(result["native_abis"], ["arm64-v8a", "x86_64"])
            self.assertEqual(result["native_library_count"], 2)
            self.assertEqual(result["status"], "METADATA_READ")
            self.assertEqual(result["runtime_abi_compatibility"], "NOT_VERIFIED")
            self.assertEqual(result["compatibility_16kb"], "NOT_VERIFIED")
            apk.write_bytes(b"not a zip")
            self.assertEqual(preflight.inspect_apk(str(apk))["status"], "NEEDS_SETUP")

    def test_zip64_locator_cannot_bypass_small_directory_limit(self):
        with tempfile.TemporaryDirectory() as directory:
            apk = Path(directory) / "candidate.apk"
            with zipfile.ZipFile(apk, "w") as archive:
                archive.writestr("AndroidManifest.xml", b"test-only placeholder")
            data = apk.read_bytes()
            position = data.rfind(b"PK\x05\x06")
            # An ordinary EOCD need not contain sentinel sizes for zipfile to
            # recognize an adjacent ZIP64 locator. This preflight rejects it.
            locator = struct.pack("<4sLQL", b"PK\x06\x07", 0, position, 1)
            apk.write_bytes(data[:position] + locator + data[position:])
            result = preflight.inspect_apk(str(apk))
            self.assertEqual(result["status"], "NEEDS_SETUP")
            self.assertIn("ZIP64", result["reason"])

    def test_timeout_is_unknown_not_success(self):
        result = preflight.run_command([sys.executable, "-c", "import time; time.sleep(5)"], 0.05)
        self.assertEqual(result.status, "TIMEOUT")
        self.assertIsNone(result.returncode)
        device = preflight.inspect_device(
            {"status": "READY", "path": "adb"}, "test-device", preflight.inspect_apk(None), 1,
            lambda argv, timeout: preflight.CommandResult(argv, "TIMEOUT"),
        )
        self.assertEqual(device["status"], "UNKNOWN")
        self.assertEqual(device["application_test"], "NOT_RUN")

    def test_unauthorized_device_stops_before_property_queries(self):
        calls = []
        def unauthorized(argv, timeout):
            calls.append(argv)
            return preflight.CommandResult(argv, "COMPLETED", 1, stderr="error: device unauthorized")
        device = preflight.inspect_device(
            {"status": "READY", "path": "adb"}, "requested-device", preflight.inspect_apk(None), 1, unauthorized)
        self.assertEqual(device["status"], "NEEDS_SETUP")
        self.assertEqual(calls, [["adb", "-s", "requested-device", "get-state"]])
        self.assertIsNone(device["page_size_16kb_observed"])

    def test_16kb_and_matching_abi_still_do_not_test_application(self):
        responses = {"get-state": "device", "ro.product.cpu.abilist": "arm64-v8a,armeabi-v7a",
                     "ro.build.version.release": "15", "ro.build.version.sdk": "35", "PAGE_SIZE": "16384"}
        def observed(argv, timeout):
            self.assertEqual(argv[:3], ["adb", "-s", "requested-device"])
            return preflight.CommandResult(argv, "COMPLETED", 0, responses[argv[-1]] + "\n")
        apk = {"status": "METADATA_READ", "native_abis": ["arm64-v8a"]}
        device = preflight.inspect_device({"status": "READY", "path": "adb"}, "requested-device", apk, 1, observed)
        self.assertEqual(device["status"], "READY")
        self.assertTrue(device["page_size_16kb_observed"])
        self.assertEqual(device["apk_abi_metadata_match"], "MATCH")
        self.assertEqual(device["application_test"], "NOT_RUN")
        self.assertEqual(device["compatibility_16kb"], "NOT_VERIFIED")
        apk["native_abis"] = ["x86_64"]
        mismatch = preflight.inspect_device({"status": "READY", "path": "adb"}, "requested-device", apk, 1, observed)
        self.assertEqual(mismatch["apk_abi_metadata_match"], "NO_MATCH")

    def test_existing_output_is_not_overwritten_or_probed(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / "report.json"
            output.write_text("keep existing evidence", encoding="utf-8")
            with contextlib.redirect_stderr(io.StringIO()):
                exit_code = preflight.main(["--output", str(output)])
            self.assertEqual(exit_code, 4)
            self.assertEqual(output.read_text(encoding="utf-8"), "keep existing evidence")


if __name__ == "__main__":
    unittest.main()
