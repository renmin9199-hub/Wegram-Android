#!/usr/bin/env python3
"""Guard rails and offline behavior of the local emulator smoke tool."""

from argparse import Namespace
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from subprocess import CompletedProcess
from tempfile import TemporaryDirectory
from unittest import TestCase, main
from unittest.mock import Mock, patch

spec = spec_from_file_location("android_emulator_smoke", Path(__file__).with_name("android_emulator_smoke.py"))
smoke = module_from_spec(spec)
spec.loader.exec_module(smoke)


CANDIDATE = {"package": "app.wegram.android.beta", "versionCode": 74309, "nativeAbis": ["arm64-v8a"]}
ARM_16K = {"kernelArch": "aarch64", "primaryAbi": "arm64-v8a", "supportedAbis": ["arm64-v8a"],
           "pageSize": 16384, "linkerPageCompat": "false", "packageManagerPageCompatDisabled": "true"}


def options(folder=None, **overrides):
    return Namespace(**({"serial": "emulator-5554", "adb": "adb", "package": CANDIDATE["package"],
                         "apk": Path("candidate.apk"), "base_apk": None, "upgrade_from": None,
                         "before_steps": None, "steps": None, "dry_run": False, "output": folder,
                         "allow_test_only": False,
                         "require_native_abi": "arm64-v8a", "require_page_size": 16384,
                         "require_no_16kb_compat": True} | overrides))


def mock_device(installed=None):
    device = Mock()
    device.verify.return_value = ARM_16K
    device.version.side_effect = [installed, CANDIDATE["versionCode"]]
    device.launch.return_value = "Status: ok"
    device.crash_log.return_value = ""
    device.text.return_value = "1125"
    return device


class SmokeTest(TestCase):
    def test_explicit_emulator_serial_only(self):
        with self.assertRaises(smoke.Failed):
            smoke.Emulator("adb", "10AF6K2QJF002CT")
        device = smoke.Emulator("adb", "emulator-5554")
        with patch.object(smoke, "run", return_value=CompletedProcess([], 0, b"List of devices attached\nPhone device\n")) as run:
            with self.assertRaises(smoke.Unavailable):
                device.verify()
            run.assert_called_once_with("adb", "-H", "127.0.0.1", "-P", "5037", "devices")

    def test_console_confirmation_precedes_mutations(self):
        device = smoke.Emulator("adb", "emulator-5554")
        with patch.object(smoke, "run", return_value=CompletedProcess([], 0, b"emulator-5554\tdevice\n")), \
                patch.object(device, "prop", return_value="1"), \
                patch.object(device, "text", return_value="console unavailable") as command:
            with self.assertRaises(smoke.Unavailable):
                device.verify()
            command.assert_called_once_with("emu", "avd", "name")

    def test_translated_arm_and_unknown_compat_never_pass_strict_gate(self):
        smoke.require_target(ARM_16K, CANDIDATE, options())
        with self.assertRaises(smoke.Unavailable):
            smoke.require_target(ARM_16K | {"kernelArch": "x86_64"}, CANDIDATE, options())
        with self.assertRaises(smoke.Unavailable):
            smoke.require_target(ARM_16K | {"linkerPageCompat": ""}, CANDIDATE, options())

    def test_32_bit_native_images_are_eligible_for_basic_smoke(self):
        for abi, kernel in (("armeabi-v7a", "armv7l"), ("x86", "i686")):
            evidence = ARM_16K | {"kernelArch": kernel, "primaryAbi": abi, "supportedAbis": [abi], "pageSize": 4096}
            info = CANDIDATE | {"nativeAbis": [abi]}
            args = options(require_native_abi=abi, require_page_size=4096, require_no_16kb_compat=False)
            smoke.require_target(evidence, info, args)
            with self.assertRaises(smoke.Unavailable):
                smoke.require_target(evidence | {"kernelArch": "x86_64"}, info, args)

    def test_dry_run_refuses_to_install_or_launch(self):
        device = mock_device()
        with patch.object(smoke, "Emulator", return_value=device), patch.object(smoke, "apk_info", return_value=CANDIDATE):
            with self.assertRaises(smoke.Unavailable):
                smoke.smoke(options(dry_run=True), {"ui": []})
        device.install.assert_not_called()
        device.launch.assert_not_called()

    def test_upgrade_requires_explicit_matching_version(self):
        for previous in (None, 74289):
            device = mock_device(74299)
            with patch.object(smoke, "Emulator", return_value=device), patch.object(smoke, "apk_info", return_value=CANDIDATE):
                with self.assertRaises(smoke.Failed):
                    smoke.smoke(options(upgrade_from=previous), {"ui": []})
            device.install.assert_not_called()

    def test_upgrade_collects_runtime_evidence(self):
        device = mock_device(74299)
        with TemporaryDirectory() as output, patch.object(smoke, "Emulator", return_value=device), \
                patch.object(smoke, "apk_info", return_value=CANDIDATE):
            report = {"ui": []}
            smoke.smoke(options(Path(output), upgrade_from=74299), report)
            self.assertEqual(report["installedAfter"], 74309)
            self.assertEqual(device.launch.call_count, 2)
            device.install.assert_called_once_with(Path("candidate.apk"), upgrade=True, allow_test_only=False)
            self.assertTrue((Path(output) / "new-crash-buffer.txt").is_file())

    def test_test_only_adb_install_is_explicit(self):
        device = smoke.Emulator("adb", "emulator-5554")
        with patch.object(device, "text", return_value="Success") as command:
            device.install(Path("candidate.apk"), allow_test_only=True)
            command.assert_called_once_with("install", "--no-streaming", "-t", Path("candidate.apk"), timeout=180)

    def test_new_candidate_crash_fails(self):
        device = mock_device()
        device.crash_log.side_effect = ["", "12.30 AndroidRuntime: Process: app.wegram.android.beta, PID: 5"]
        with TemporaryDirectory() as output, patch.object(smoke, "Emulator", return_value=device), \
                patch.object(smoke, "apk_info", return_value=CANDIDATE):
            report = {"ui": []}
            with self.assertRaises(smoke.Failed):
                smoke.smoke(options(Path(output)), report)
            self.assertTrue(report["appCrash"])


if __name__ == "__main__":
    main()

