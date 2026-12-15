"""Offline contract tests for explicitly selected, potentially logged-in QA phones."""

from hashlib import sha256
import json
from pathlib import Path
from subprocess import CompletedProcess, TimeoutExpired
import sys
from tempfile import TemporaryDirectory
from unittest import TestCase, main
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import wegram_qa_clients as qa


PACKAGE = qa.PACKAGE
SERIAL = "QA_TRANSPORT_01"
HARDWARE = "QA_HARDWARE_01"
BOOT = "ba388b49-83c7-43df-8d21-782945d10858"
BASE = f"/data/app/~~Qx-8D==/{PACKAGE}-xk_W8==/base.apk"
DIGEST = sha256(b"candidate").hexdigest()
INFO = dict(packageName=PACKAGE, versionCode=74409, minSdk=23, abi="arm64-v8a", apkSha256=DIGEST,
            signingCertificateSha256=qa.SIGNER, buildType="release", diagnosticEnabled=False)


class ClientTests(TestCase):
    def setUp(self):
        self.folder = TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.apk = Path(self.folder.name) / "candidate.apk"
        self.apk.write_bytes(b"candidate")
        self.client = qa.Client(Path("adb"), 15037, SERIAL)
        self.props = {"ro.serialno": HARDWARE, "sys.boot_completed": "1", "ro.build.version.sdk": "36",
                      "ro.product.cpu.abi": "arm64-v8a", "ro.product.cpu.abilist": "arm64-v8a,armeabi-v7a",
                      "bionic.linker.16kb.app_compat.enabled": "false", "pm.16kb.app_compat.disabled": "true"}
        self.responses = {"get-state": "device", "shell am get-current-user": "0",
                          "shell uname -m": "aarch64", "shell getconf PAGE_SIZE": "16384",
                          "shell cat /proc/sys/kernel/random/boot_id": BOOT}
        self.version = INFO["versionCode"]
        self.payload = b"candidate"
        self.signer = qa.SIGNER
        self.commands = []
        self.pulled = None
        self.mock = patch.object(qa.smoke, "run", side_effect=self.dispatch).start()
        self.addCleanup(patch.stopall)

    def dispatch(self, *argv, **kwargs):
        if argv[0] == Path("java"):
            self.assertEqual(argv[1:], ("-jar", Path("tools/lib/apksigner.jar"), "verify", "--print-certs", self.pulled))
            self.assertTrue(self.pulled.exists())
            return CompletedProcess([], 0, f"Signer #1 certificate SHA-256 digest: {self.signer}\n".encode())
        self.assertEqual(argv[:7], (Path("adb"), "-H", "127.0.0.1", "-P", "15037", "-s", SERIAL))
        args = argv[7:]
        self.commands.append(args)
        cmd = " ".join(map(str, args))
        if cmd in self.responses:
            result = self.responses[cmd]
        elif cmd.startswith("shell getprop "):
            result = self.props[args[2]]
        elif cmd == f"shell pm list packages -u --user 0 {PACKAGE}":
            result = "package:" + PACKAGE if self.version else ""
        elif cmd == "shell pm path --user 0 " + PACKAGE:
            if not self.version:
                return CompletedProcess([], 1, b"", b"")
            result = "package:" + BASE
        elif cmd == "shell dumpsys package " + PACKAGE:
            result = (f"Packages:\n  Package [{PACKAGE}] (aa32):\n    versionCode={self.version} minSdk=23\n"
                      "    primaryCpuAbi=arm64-v8a\n    pageSizeCompat=0")
        elif cmd == "shell sha256sum " + BASE:
            result = sha256(self.payload).hexdigest() + "  " + BASE
        elif args[0] == "pull":
            self.assertEqual(args[1], BASE)
            self.pulled = args[2]
            self.pulled.write_bytes(self.payload)
            result = ""
        elif args[0] == "install":
            self.assertEqual(args[-1], self.apk)
            self.version, self.payload = INFO["versionCode"], self.apk.read_bytes()
            result = "Performing Push Install\nSuccess"
        elif cmd.startswith("shell cmd package resolve-activity "):
            result = PACKAGE + "/.Launcher"
        elif cmd == "shell am start -W -n " + PACKAGE + "/.Launcher":
            result = "Status: ok"
        else:
            self.fail(f"Unexpected command {cmd}")
        return CompletedProcess([], 0, result.encode())

    def prepare(self, install=False, info=INFO):
        return self.client.prepare(self.apk, info, Path("tools"), Path("java"), install=install)

    def assert_read_only(self):
        for command in self.commands:
            self.assertNotEqual(command[0], "install")
            self.assertNotEqual(command[:3], ("shell", "am", "start"))

    def test_explicit_local_target_only(self):
        for port, serial in [(5038, SERIAL), ("15037", SERIAL), (5037, ""), (5037, "-d"), (5037, "x\n-y")]:
            with self.subTest(port=port, serial=serial), self.assertRaises(qa.smoke.Failed):
                qa.Client(Path("adb"), port, serial)
        for command in ["devices", "forward", "connect", "kill-server", "uninstall", "-s"]:
            with self.assertRaises(qa.smoke.Failed):
                self.client.call(command)
        self.mock.assert_not_called()
        self.mock.side_effect = None
        qa.Client(Path("adb"), 5037, "127.0.0.1:5555").call("get-state")
        self.mock.assert_called_once_with(Path("adb"), "-H", "127.0.0.1", "-P", "5037", "-s", "127.0.0.1:5555", "get-state")

    def test_identity_is_private_and_shared_transport_detected(self):
        facts = self.client.probe()
        self.assertEqual((facts["api"], facts["pageSize"], facts["linkerPageCompat"]), ("36", 16384, "false"))
        other = qa.Client(Path("adb"), 15037, SERIAL)
        self.props["ro.serialno"] = "ANOTHER_DEVICE"
        other.probe()
        self.assertFalse(self.client.identity.isdisjoint(other.identity))  # same boot
        with self.assertRaises(qa.smoke.Unavailable):
            self.client.probe()
        self.responses["shell cat /proc/sys/kernel/random/boot_id"] = "ba388b49-83c7-43df-8d21-782945d19859"
        third = qa.Client(Path("adb"), 15037, SERIAL)
        third.probe()
        self.assertTrue(self.client.identity.isdisjoint(third.identity))
        for value in (HARDWARE, SERIAL, BOOT):
            self.assertNotIn(value, json.dumps(facts))

    def test_no_unverified_or_translated_target(self):
        for key, value in [("get-state", "unauthorized"), ("get-state", "offline"),
                           ("shell am get-current-user", "10"), ("shell uname -m", "x86_64"),
                           ("shell getconf PAGE_SIZE", "?")]:
            with patch.dict(self.responses, {key: value}), self.assertRaises(qa.smoke.Unavailable):
                self.prepare(True)
        with patch.dict(self.props, {"ro.serialno": "unknown"}), \
                patch.dict(self.responses, {"shell cat /proc/sys/kernel/random/boot_id": ""}), \
                self.assertRaises(qa.smoke.Unavailable):
            self.prepare(True)
        self.assert_read_only()

    def test_verify_exact_bytes_does_not_launch_or_pull(self):
        report = self.prepare()
        self.assertEqual(report, {"status": "VERIFIED", "versionCode": 74409, "apkSha256": DIGEST,
                                  "processAbi": "arm64-v8a", "pageSizeCompatFlags": 0,
                                  "pageSizeCompat": "DISABLED", "launched": False})
        self.assert_read_only()
        self.assertIsNone(self.pulled)

    def test_reuse_installed_copy_on_retry(self):
        self.assertTrue(self.prepare(True)["launched"])
        self.assertFalse(any(command[0] == "install" for command in self.commands))

    def test_clean_install_or_approved_upgrade_only(self):
        for version, status in [(None, "INSTALLED"), (74399, "UPGRADED")]:
            self.commands.clear()
            self.version, self.payload = version, b"old"
            with self.assertRaises(qa.smoke.Unavailable):
                self.prepare()
            self.assert_read_only()
            result = self.prepare(True)
            self.assertEqual((result["status"], result["apkSha256"], result["launched"]), (status, DIGEST, True))
            installs = [c for c in self.commands if c[0] == "install"]
            self.assertEqual(installs, [("install", "--no-streaming", "--user", "0", *(("-r",) if version else ()), self.apk)])
            if version:
                self.assertFalse(self.pulled.exists())
            else:
                self.assertIsNone(self.pulled)

    def test_untrusted_apk_or_changed_candidate(self):
        for change in [dict(abi="x86_64"), dict(packageName="other.app"), dict(buildType="wegramDev"),
                       dict(diagnosticEnabled=True), dict(signingCertificateSha256="0"*64), dict(apkSha256="0"*64)]:
            with self.assertRaises(qa.smoke.Failed):
                self.prepare(True, INFO | change)
        self.mock.assert_not_called()

    def test_wrong_signer_downgrade_and_same_version_conflict(self):
        self.signer, self.payload = "b"*64, b"old"
        for self.version in (74419, 74409, 74399):
            with self.assertRaises(qa.smoke.Failed):
                self.prepare(True)
        self.assertFalse(self.pulled.exists())
        self.assert_read_only()

    def test_archived_prior_apk_needs_no_device_pull(self):
        self.version, self.payload = 74399, b"old"
        prior = Path(self.folder.name) / "old.apk"
        prior.write_bytes(b"other")
        def upgrade():
            return self.client.prepare(self.apk, INFO, Path("tools"), Path("java"),
                                       install=True, known_apks=[prior])
        with self.assertRaises(qa.smoke.Failed):
            upgrade()
        self.assert_read_only()
        prior.write_bytes(self.payload)
        self.pulled = prior
        self.assertEqual(upgrade()["status"], "UPGRADED")
        self.assertFalse(any(c[0] == "pull" for c in self.commands))
        self.assertEqual(prior.read_bytes(), b"old")

    def test_ambiguous_or_unsafe_package_rejected(self):
        for cmd, output in [
            ("shell pm list packages -u --user 0 " + PACKAGE, "Permission denied"),
            ("shell pm list packages -u --user 0 " + PACKAGE, ""),
            ("shell pm path --user 0 " + PACKAGE, "package:" + BASE + "\npackage:split.apk"),
            ("shell pm path --user 0 " + PACKAGE, "package:/data/user/0/" + PACKAGE + "/base.apk"),
            ("shell dumpsys package " + PACKAGE, "versionCode=74309"),
            ("shell sha256sum " + BASE, "unknown"),
        ]:
            with patch.dict(self.responses, {cmd: output}), self.assertRaises(qa.smoke.Failed):
                self.prepare(True)
        self.assert_read_only()

    def test_upgrades_recheck_candidate_and_installed_bytes_before_mutation(self):
        self.version, self.payload = 74399, b"old"
        def replace_current(*args):
            self.payload = b"unexpected"

        def replace_candidate(*args):
            self.apk.write_bytes(b"unexpected")

        for swap in (replace_current, replace_candidate):
            with patch.object(self.client, "_check_upgrade_signer", side_effect=swap), self.assertRaises(qa.smoke.Failed):
                self.prepare(True)
        self.assert_read_only()

    def test_failure_redacts_output_and_skips_launch_on_bad_readback(self):
        self.version = None
        self.responses["shell sha256sum " + BASE] = "0"*64 + "  " + BASE
        with self.assertRaises(qa.smoke.Failed):
            self.prepare(True)
        self.assertFalse(any(c[:3] == ("shell", "am", "start") for c in self.commands))
        for failure in (qa.smoke.Failed(SERIAL), TimeoutExpired([SERIAL], 1), OSError(SERIAL)):
            self.mock.side_effect = failure
            with self.assertRaises(qa.smoke.Unavailable) as exc:
                self.client.probe()
            self.assertNotIn(SERIAL, str(exc.exception))


if __name__ == "__main__":
    main()
