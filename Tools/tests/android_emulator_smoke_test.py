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


class LaneTest(TestCase):
    offline = ["enabled", "Active default network: none", "local 127.0.0.1 dev lo table local", ""]

    def test_wait_for_guest_network_to_go_offline(self):
        online = ["enabled", "Active default network: 103", "default via 10.0.2.2 dev wlan0", ""]
        device = Mock()
        report = {}
        device.text.side_effect = online + self.offline
        with patch.object(smoke.time, "sleep"):
            smoke.verify_offline(device, report)
            self.assertEqual(report["offline"]["attempt"], 2)
            for state in (online, ["enabled", "", "", ""], self.offline[:3] + ["default dev eth0"],
                          ["enabled", ""] + self.offline[2:], self.offline[:2] + ["", ""],
                          ["enabled", "Active default network: none\nActive default network: 100"] + self.offline[2:],
                          ["disabled"]+self.offline[1:], ["enabled", "Active default network: 104", "", ""]):
                device.text.side_effect = state * 10
                with self.assertRaises(smoke.Unavailable):
                    smoke.verify_offline(device, report)

    def test_netd_dummy_and_discard_routes_are_not_connectivity(self):
        device, report = Mock(), {}
        device.text.side_effect = self.offline[:2] + [
            self.offline[2] + "\ndefault dev dummy0 table dummy0 proto static scope link\nblackhole default",
            "unicast ::/0 dev dummy0 table 1003 proto static\nunreachable default dev lo table unspec"]
        smoke.verify_offline(device, report)
        self.assertFalse(report["offline"]["defaultRoute"])
        self.assertEqual([r["state"] for r in report["offline"]["routes"]], ["sink", "discard"] * 2)

    def test_named_table_requires_evidence_of_policy_isolation(self):
        device, report = Mock(), {}
        state = self.offline[:3] + ["default via fe80::1 dev wlan0 table wlan0 proto ra"]
        marked = ("0: from all lookup local\n"
                  "12000: from all fwmark 0x10066/0x1ffff iif lo lookup wlan0\n"
                  "13000: from all iif lo oif wlan0 lookup wlan0\n"
                  "15000: from all fwmark 0x66/0x1ffff iif lo lookup wlan0\n")
        end = "32000: from all unreachable"
        device.text.side_effect = state + [marked + end]
        smoke.verify_offline(device, report)
        device.text.assert_called_with("shell", "ip", "-6", "rule", "show")
        self.assertEqual(report["offline"]["routes"][0]["state"], "policy-only")
        with patch.object(smoke.time, "sleep"):
            for rules in ("", marked, marked + "31000: from all fwmark 0x0/0xffff iif lo lookup wlan0\n" + end,
                          "1000: from all lookup wlan0\n" + end, "900: not from all fwmark 0x66 lookup wlan0\n" + end):
                device.text.side_effect = (state + [rules]) * 10
                with self.subTest(rules=rules), self.assertRaises(smoke.Unavailable):
                    smoke.verify_offline(device, report)
                self.assertTrue(report["offline"]["defaultRoute"])

    def candidate(self):
        return options(lane="candidate", image="system-images;android-36;google_apis_ps16k;arm64-v8a",
                       expected_avd="wegram-candidate", expected_sha256="a"*64)

    def test_release_digest_signer_and_abi(self):
        args = self.candidate()
        import sys
        with patch.dict(sys.modules, release_common=Namespace(PACKAGE=args.package, SIGNER="d"*64)):
            candidate = CANDIDATE | {"sha256": "a"*64, "signerSha256": ["d"*64]}
            smoke.inspect_lane(args, candidate)
            for changed in ({"sha256": "b"*64}, {"signerSha256": ["c"*64]}, {"package": smoke.TEST_DC_PACKAGE}):
                with self.assertRaises(smoke.Failed):
                    smoke.inspect_lane(args, candidate | changed)
            with self.assertRaises(smoke.Unavailable):
                smoke.inspect_lane(args, candidate | {"nativeAbis": ["x86_64"]})

    def test_native_only_with_both_global_and_package_compatibility_checked(self):
        args = self.candidate()
        guest = ARM_16K | {"avd": args.expected_avd, "api": "36"}
        translated = guest | {"primaryAbi": "x86_64", "kernelArch": "x86_64", "supportedAbis": ["x86_64","arm64-v8a"]}
        for env in (translated, guest | {"pageSize": 4096}, guest | {"pageSize": None},
                    guest | {"linkerPageCompat": "fatal"}, guest | {"packageManagerPageCompatDisabled": ""}):
            with self.assertRaises(smoke.Unavailable):
                smoke.require_target(env, CANDIDATE, args)
        for abi, flags, expected in (("arm64-v8a", "0", None), ("arm64-v8a", "8", smoke.Failed),
                                     ("arm64-v8a", "", smoke.Unavailable), ("x86_64", "0", smoke.Unavailable)):
            device = Mock()
            device.text.side_effect = self.offline + [f"Packages:\n  Package [{args.package}] (01):\n    primaryCpuAbi={abi}\n    pageSizeCompat={flags}"]
            report = {"emulator": guest}
            if expected:
                with self.assertRaises(expected):
                    smoke.verify_lane(device, args, report, installed=True)
            else:
                smoke.verify_lane(device, args, report, installed=True)
                self.assertEqual(report["compatMode"], "DISABLED")

    def test_candidate_rejects_developer_build_and_diagnostics(self):
        import sys
        info = {"packageName": CANDIDATE["package"], "buildType": "release", "diagnosticEnabled": False}
        args = self.candidate()
        args.build_tools, args.java = Path("tools"), Path("java")
        for fields in ({"buildType": "wegramDev"}, {"diagnosticEnabled": True}):
            with patch.dict(sys.modules, apk_release=Namespace(inspect_apk=Mock(return_value=info | fields))), \
                    patch.object(smoke, "native_abis", return_value=["arm64-v8a"]), self.assertRaises(smoke.Failed):
                smoke.apk_info(args.apk, args)

    def test_installed_bytes_must_match_even_for_same_version(self):
        device = Mock()
        path = "/data/app/~~example/app.wegram.android.beta-a/base.apk"
        device.text.side_effect = ["package:"+path, "c"*64+"  "+path, "package:"+path, "d"*64+"  "+path,
                                   "package:"+path+"\npackage:"+path]
        self.assertEqual(smoke.verify_installed_digest(device, CANDIDATE["package"], "c"*64), "c"*64)
        with self.assertRaises(smoke.Failed):
            smoke.verify_installed_digest(device, CANDIDATE["package"], "c"*64)
        with self.assertRaises(smoke.Unavailable):
            smoke.verify_installed_digest(device, CANDIDATE["package"], "c"*64)

    def test_offline_checks_never_approve_account_or_other_builds(self):
        report = {"lane": "candidate", "status": "PASS", "candidate": {"sha256": "b"*64},
                  "emulator": ARM_16K, "installedPackage": {"processAbi": "arm64-v8a"}, "compatMode": "DISABLED",
                  "checks": {k: "PASS" if k == "installAndLaunch" else smoke.UNVERIFIED for k in smoke.RUNTIME_CHECKS}}
        run, = smoke.runtime_acceptance(report)["runs"]
        self.assertEqual(run["pageSizeBytes"], 16384)
        self.assertEqual(run["checks"]["upgradePreservesAccountData"], "UNVERIFIED")
        for changed in ({"lane": "testdc"}, {"status": "PARTIAL"}, {"status": "FAIL"}):
            self.assertFalse(smoke.runtime_acceptance(report | changed)["runs"])

    def test_current_four_pages_remain_offline(self):
        steps = smoke.onboarding_steps()
        self.assertEqual([s["value"] for s in steps if s["op"] == "tap"], ["Next"]*3)
        self.assertEqual([s["value"] for s in steps if s.get("by") == "content-desc"],
                         [f"Page {i} of 4" for i in range(1,5)])
        self.assertEqual(sum(s["op"] == "screenshot" for s in steps), 4)

    def test_complete_candidate_chain_and_failed_launch(self):
        import sys
        for pid in ("1234", "not a PID"):
            with self.subTest(pid=pid), TemporaryDirectory() as folder:
                device = mock_device()
                args = self.candidate()
                args.output = Path(folder)
                args.apk = args.output / "fixture.apk"
                args.apk.write_bytes(b"unit test only")
                args.expected_sha256 = smoke.hashlib.sha256(args.apk.read_bytes()).hexdigest()
                args.inspect_only = False
                apk = CANDIDATE | {"sha256": args.expected_sha256, "signerSha256": ["d"*64]}
                device.verify.return_value = ARM_16K | {"avd": args.expected_avd, "api": "36"}
                dump = f"Packages:\n  Package [{args.package}] (01):\n    primaryCpuAbi=arm64-v8a\n    pageSizeCompat=0"
                device.text.side_effect = (self.offline + ["package:/data/app/test/base.apk", args.expected_sha256]
                                           + self.offline + [dump, pid] + self.offline + [dump])
                report = {"ui": []}
                with patch.dict(sys.modules, release_common=Namespace(PACKAGE=args.package, SIGNER="d"*64)), \
                        patch.object(smoke, "apk_info", return_value=apk), patch.object(smoke, "ui_steps"), \
                        patch.object(smoke, "Emulator", return_value=device):
                    if pid.isdecimal():
                        smoke.smoke(args, report)
                        self.assertEqual(report["installedSha256"], args.expected_sha256)
                        self.assertEqual(report["checks"]["installAndLaunch"], "PASS")
                        self.assertEqual(report["checks"]["telegramLogin"], "UNVERIFIED")
                        self.assertEqual(device.verify.call_count, 2)
                    else:
                        with self.assertRaises(smoke.Failed):
                            smoke.smoke(args, report)
                        device.screenshot.assert_called_with(args.output / "failure.png")
                        self.assertNotEqual(report["checks"]["installAndLaunch"], "PASS")
                    self.assertTrue((args.output / "new-crash-buffer.txt").exists())


class InstalledRuntimeTest(TestCase):
    def parse(self, fields):
        return smoke.installed_runtime(
            "Packages:\n  Package [app.wegram] (7bc):\n    primaryCpuAbi=arm64-v8a\n"
            + "".join("    " + value + "\n" for value in fields)
            + "  Package [app.wegram.other] (2):\n    pageSizeCompat=8\n"
              "Hidden system packages:\n  Package [app.wegram] (ab):\n    pageSizeCompat=64\n",
            "app.wegram")

    def test_android16_package_states(self):
        for state, cases in (("DISABLED", (0, 16, 64, 80, 72, 48)), ("ENABLED", (8, 32, 40)),
                             ("UNALIGNED", (2, 4, 6, 12, 18, 68)), ("UNKNOWN", (-1, 1, 24, 96, 128))):
            for flags in cases:
                with self.subTest(flags=flags):
                    self.assertEqual(self.parse([f"pageSizeCompat={flags}"]),
                                     {"processAbi": "arm64-v8a", "pageSizeCompatFlags": flags,
                                      "pageSizeCompat": state})

    def test_unknown_is_not_disabled(self):
        for fields in ([], ["pageSizeCompat=false"], ["pageSizeCompat=0", "pageSizeCompat=8"],
                       ["user data:", "  pageSizeCompat=0"]):
            self.assertEqual(self.parse(fields), {"processAbi": "arm64-v8a", "pageSizeCompatFlags": None,
                                                  "pageSizeCompat": "UNKNOWN"})
        for dump in ("", "Permission Denial", "Packages:\n  Package [appXwegram] (0):\n    pageSizeCompat=0",
                     "Hidden system packages:\n  Package [app.wegram] (1):\n    pageSizeCompat=0",
                     "Packages:\n  Package [app.wegram] (1):\n    primaryCpuAbi=null\n    secondaryCpuAbi=x86"):
            self.assertEqual(smoke.installed_runtime(dump, "app.wegram"),
                             {"processAbi": None, "pageSizeCompatFlags": None, "pageSizeCompat": "UNKNOWN"})


if __name__ == "__main__":
    main()

