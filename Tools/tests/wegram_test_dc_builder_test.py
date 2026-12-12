#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Check the Test DC builder's offline input, overlay and signature gates."""

import hashlib
import json
import io
import os
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import MagicMock, patch
from zipfile import ZipFile

sys.path.insert(0, str(Path(__file__).resolve().parent))

import build_telegram_test_dc as builder


OVERLAY_FILES = (
    "TMessagesProj/jni/tgnet/ConnectionsManager.h",
    "TMessagesProj/jni/tgnet/ConnectionsManager.cpp",
    "TMessagesProj/src/main/java/org/telegram/ui/LoginActivity.java",
    "TMessagesProj/src/main/java/org/telegram/ui/ProfileActivity.java",
    "TMessagesProj/config/debug/AndroidManifest_SDK23.xml",
    "TMessagesProj_App/build.gradle",
    "TMessagesProj/src/main/java/org/telegram/messenger/BuildVars.java",
    "TMessagesProj/src/main/java/org/telegram/messenger/ApplicationLoader.java",
)


def stage_overlay_inputs(scratch, inputs):
    for file, content in inputs.items():
        destination = scratch / file
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(content)


class TestDcBuilderTest(unittest.TestCase):
    def test_cloud_rejects_private_input_before_reading(self):
        with patch.dict(os.environ, {"GITHUB_ACTIONS": "true"}, clear=True):
            with self.assertRaisesRegex(ValueError, "disabled in CI"):
                builder.read_private_api(Path("file-is-not-read.json"))

    def test_private_fixture_must_be_outside_the_checkout(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaisesRegex(ValueError, "outside"):
                builder.read_private_api(builder.SOURCE / "file-is-not-read.json")
            with TemporaryDirectory() as folder:
                config = Path(folder) / "test-api.json"
                config.write_text(json.dumps({"apiId": 123, "apiHash": "0" * 32}), encoding="utf-8")
                self.assertEqual(builder.read_private_api(config), ("123", "0" * 32))
                config.write_text('{"apiId":true,"apiHash":"invalid"}', encoding="utf-8")
                with self.assertRaisesRegex(ValueError, "Invalid private Telegram API"):
                    builder.read_private_api(config)

    def test_child_configuration_does_not_reuse_credentials(self):
        inherited = {
            "PATH": "/example/bin", "WEGRAM_API_HASH": "inherited", "ORG_GRADLE_PROJECT_WEGRAM_STORE_PASSWORD": "inherited",
            "JAVA_TOOL_OPTIONS": "inherited", "GITHUB_TOKEN": "inherited", "SSH_AUTH_SOCK": "inherited",
        }
        with patch.dict(os.environ, inherited, clear=True):
            environment = builder.isolated_environment(Path("isolated"), Path("jdk"), Path("sdk"))
        self.assertEqual(environment["PATH"], inherited["PATH"])
        self.assertEqual(environment["ORG_GRADLE_PROJECT_WEGRAM_API_ID"], "0")
        self.assertEqual(environment["ORG_GRADLE_PROJECT_WEGRAM_API_HASH"], "")
        for external in inherited.keys() - {"PATH"}:
            self.assertNotIn(external, environment)

    def test_overlay_marks_only_disposable_sources(self):
        inputs = OVERLAY_FILES
        with TemporaryDirectory() as folder:
            scratch = Path(folder)
            before = {file: (builder.SOURCE / file).read_bytes() for file in inputs}
            stage_overlay_inputs(scratch, before)
            builder.apply_test_dc_overlay(scratch, "arm64-v8a")
            native = (scratch / inputs[1]).read_text(encoding="utf-8")
            manifest = (scratch / inputs[4]).read_text(encoding="utf-8")
            header = (scratch / inputs[0]).read_text(encoding="utf-8")
            if b"static constexpr bool testBackend" in before[inputs[0]]:
                self.assertIn('static constexpr bool testBackend = true;', header)
                self.assertIn('static_assert(testBackend,', native)
                self.assertLess(native.index('storedTestBackend != testBackend'), native.index(builder.NATIVE_MARKER))
                self.assertLess(native.index(builder.NATIVE_MARKER), native.index('initEngine();'))
            else:
                self.assertIn('const bool testBackend = true;', header)
                self.assertIn('if (!buffer->readBool(nullptr)) std::abort();', native)
                self.assertIn('void ConnectionsManager::switchBackend(bool) {}', native)
                self.assertLess(native.index('config->hasUnverifiedAccountBackend()'), native.index(builder.NATIVE_MARKER))
            self.assertIn(builder.NATIVE_MARKER, native)
            self.assertIn(builder.MANIFEST_MARKER, manifest)
            self.assertIn('android:testOnly="true"', manifest)
            self.assertIn("abiFilters.add('arm64-v8a')", (scratch / inputs[5]).read_text(encoding="utf-8"))
            self.assertIn("rootProject.wegramApiId != 0", (scratch / inputs[5]).read_text(encoding="utf-8"))
            self.assertIn(builder.API_FILENAME, (scratch / inputs[6]).read_text(encoding="utf-8"))
            loader = (scratch / inputs[7]).read_text(encoding="utf-8")
            private_init = loader.index("BuildVars.loadPrivateTestDcApi(applicationContext);")
            self.assertLess(loader.index("WidgetEngineService.isEngineProcess()"), private_init)
            self.assertLess(private_init, loader.index("AndroidUtilities.getHelloWorld();"))
            self.assertEqual({file: (builder.SOURCE / file).read_bytes() for file in inputs}, before)
            for file in (inputs[1], inputs[4]):
                self.assertNotIn(builder.NATIVE_MARKER, (builder.SOURCE / file).read_text(encoding="utf-8"))
                self.assertNotIn(builder.MANIFEST_MARKER, (builder.SOURCE / file).read_text(encoding="utf-8"))

    def test_legacy_overlay_locks_backend_and_uses_default_abi(self):
        inputs = {file: (builder.SOURCE / file).read_bytes() for file in OVERLAY_FILES}
        header, native = OVERLAY_FILES[:2]
        inputs[header] = b"    bool testBackend = false;\n"
        inputs[native] = (b"#include <cassert>\n"
                          b"            testBackend = buffer->readBool(nullptr);\n"
                          b"void ConnectionsManager::switchBackend(bool restart) {\n"
                          b"    testBackend = !testBackend;\n}\n"
                          b"    initEngine();\n    loadConfig();\n")
        with TemporaryDirectory() as folder:
            scratch = Path(folder)
            stage_overlay_inputs(scratch, inputs)
            builder.apply_test_dc_overlay(scratch)
            code = (scratch / native).read_text(encoding="utf-8")
            self.assertIn("    const bool testBackend = true;", (scratch / header).read_text(encoding="utf-8"))
            self.assertIn("void ConnectionsManager::switchBackend(bool) {}", code)
            self.assertLess(code.index("config->hasUnverifiedAccountBackend()"), code.index(builder.NATIVE_MARKER))
            self.assertIn("abiFilters.add('x86_64')", (scratch / OVERLAY_FILES[5]).read_text(encoding="utf-8"))

    def test_http_429_reuses_the_same_gradle_workspace(self):
        def attempt(code, *lines):
            wrapper = MagicMock()
            process = wrapper.__enter__.return_value
            process.stdout = iter(lines)
            process.wait.return_value = code
            return wrapper

        console = io.TextIOWrapper(io.BytesIO(), encoding="utf-8")
        requests = [attempt(1, b"Received status code 429 from server: Too Many Requests\n"), attempt(0)]
        with patch.object(builder.sys, "stdout", console), patch.object(builder.time, "sleep") as sleep:
            with patch.object(builder.subprocess, "Popen", side_effect=requests) as popen:
                builder.run_gradle(["gradle"], Path("sandbox"), {}, True)
        sleep.assert_called_once_with(30)
        self.assertEqual(popen.call_args_list[0], popen.call_args_list[1])

    def test_snapshot_excludes_private_and_release_inputs(self):
        public = "TMessagesProj/src/main/java/Example.java"
        excluded_names = ("wegram.local.properties", "telegram-api-config.json", "testdc-api.json", builder.API_FILENAME,
                          "google-services.json", "production.keystore", "account.session", "product.apk")
        paths = (public, *(f"TMessagesProj/{name}" for name in excluded_names))
        with TemporaryDirectory() as temp:
            root = (Path(temp) / "checkout").resolve()
            target = (Path(temp) / "stage").resolve()
            for name in paths:
                file = root / name
                file.parent.mkdir(parents=True, exist_ok=True)
                file.write_text("host fixture", encoding="ascii")
            with patch.object(builder, "SOURCE", root), \
                    patch.object(subprocess, "check_output", return_value="\0".join(paths).encode()) as git:
                builder.stage_source(target)
                self.assertIn("--exclude-standard", git.call_args.args[0])
            self.assertEqual([path.relative_to(target).as_posix() for path in target.rglob("*") if path.is_file()], [public])

    def test_artifact_verifies_selected_native_abi_and_signer(self):
        manifest = [
            ("manifest", {"package": builder.PACKAGE}),
            ("application", {"android:debuggable": "true", "android:testOnly": "true", "android:allowBackup": "false"}),
            ("meta-data", {"android:name": builder.MANIFEST_MARKER, "android:value": "true"}),
        ]
        signer = "55" * 32
        certificate = subprocess.CompletedProcess([], 0, stdout=f"Signer #1 certificate SHA-256 digest: {signer}\n")

        def elf(machine):
            return b"\x7fELF\x02\x01" + bytes(12) + machine.to_bytes(2, "little")

        with TemporaryDirectory() as temp:
            apk = Path(temp) / "fixture.apk"

            def make_archive(abi, machine, *, marker=True, mixed=False, invalid_secondary=False, runtime=True):
                with ZipFile(apk, "w") as archive:
                    lock = builder.NATIVE_MARKER.encode() + b"\0" if marker else b""
                    archive.writestr(f"lib/{abi}/libtmessages.49.so", elf(machine) + lock + b"native_switchBackend\0")
                    archive.writestr("classes.dex", builder.API_FILENAME.encode() + b"\0" if runtime else b"host fixture only")
                    if mixed:
                        archive.writestr("lib/x86/libother.so", b"mixed ABI")
                    if invalid_secondary:
                        archive.writestr(f"lib/{abi}/libother.so", elf(40))

            with patch.object(builder, "read_apk_manifest", return_value=manifest), \
                    patch.object(builder, "run", return_value=certificate):
                for abi, machine in (("x86_64", 62), ("arm64-v8a", 183)):
                    with self.subTest(abi=abi):
                        make_archive(abi, machine)
                        self.assertEqual(builder.verify_apk(apk, Path("sdk"), Path("java"), signer, abi), signer)
                        with self.assertRaisesRegex(ValueError, "newly generated key"):
                            builder.verify_apk(apk, Path("sdk"), Path("java"), "66" * 32, abi)
                        make_archive(abi, 40)
                        with self.assertRaisesRegex(ValueError, "Wrong .* ELF ABI"):
                            builder.verify_apk(apk, Path("sdk"), Path("java"), signer, abi)
                        make_archive(abi, machine, invalid_secondary=True)
                        with self.assertRaisesRegex(ValueError, "Wrong .* ELF ABI"):
                            builder.verify_apk(apk, Path("sdk"), Path("java"), signer, abi)
                        make_archive(abi, machine, mixed=True)
                        with self.assertRaisesRegex(ValueError, "only native libs"):
                            builder.verify_apk(apk, Path("sdk"), Path("java"), signer, abi)
                        make_archive(abi, machine, marker=False)
                        with self.assertRaisesRegex(ValueError, "lock marker missing"):
                            builder.verify_apk(apk, Path("sdk"), Path("java"), signer, abi)
                        make_archive(abi, machine, runtime=False)
                        with self.assertRaisesRegex(ValueError, "runtime configuration reader"):
                            builder.verify_apk(apk, Path("sdk"), Path("java"), signer, abi)
                manifest[0][1]["package"] = "app.wegram.android.beta"
                with self.assertRaisesRegex(ValueError, "Unexpected Test DC package"):
                    builder.verify_apk(apk, Path("sdk"), Path("java"), signer)

    def test_provision_checks_installed_digest_then_pipes_json_privately(self):
        with TemporaryDirectory() as folder:
            output = Path(folder) / "output"
            output.mkdir()
            apk = output / "Wegram-testdc-x86_64.apk"
            apk.write_bytes(b"host test artifact")
            digest = hashlib.sha256(apk.read_bytes()).hexdigest()
            receipt = output / "testdc-build.json"
            receipt.write_text(json.dumps({
                "package": builder.PACKAGE, "abi": "x86_64", "apk": apk.name, "apiConfigured": False,
                "apiProvisioning": "private-runtime-only", "signerSha256": "a1" * 32, "sha256": digest,
            }), encoding="utf-8")
            config = Path(folder) / "external-fixture.json"
            fake_id, fake_hash = 2004203, "a2" * 16
            config.write_text(json.dumps({"apiId": fake_id, "apiHash": fake_hash}), encoding="utf-8")
            remote_path = "/data/app/~~Test/app.wegram.android.testdc.beta-Example==/base.apk"
            device = MagicMock()
            device.adb = ["adb", "-H", "127.0.0.1", "-P", "5037"]
            device.serial = "emulator-5554"
            device.verify.return_value = {"primaryAbi": "x86_64", "kernelArch": "x86_64"}
            device.text.side_effect = [f"package:{remote_path}", f"{'0' * 64}  {remote_path}"]
            with patch.dict(os.environ, {}, clear=True), patch.object(builder, "Emulator", return_value=device), \
                    patch.object(builder, "verify_apk"), patch.object(subprocess, "run") as adb:
                with self.assertRaisesRegex(ValueError, "outside the build output"):
                    builder.provision_api(output, Path("jdk"), Path("sdk"), "x86_64", device.serial, output / config.name)
                with self.assertRaisesRegex(ValueError, "Installed Test DC APK differs"):
                    builder.provision_api(output, Path("jdk"), Path("sdk"), "x86_64", device.serial, config)
                device.call.assert_not_called()
                adb.assert_not_called()
                device.text.side_effect = [f"package:{remote_path}", f"{digest}  {remote_path}"]
                adb.return_value = subprocess.CompletedProcess([], 0, stdout=b"", stderr=b"")
                with patch.object(builder, "ADB_ENV", {"ADB_TRACE": "all"}), patch("builtins.print") as console:
                    builder.provision_api(output, Path("jdk"), Path("sdk"), "x86_64", device.serial, config)
                device.call.assert_called_once_with("shell", "am", "force-stop", "--user", "0", builder.PACKAGE)
                command = adb.call_args.args[0]
                self.assertEqual(command[:-1], [*device.adb, "-s", device.serial, "shell", "-T"])
                self.assertIn(f"run-as {builder.PACKAGE} ", command[-1])
                self.assertIn("umask 077", command[-1])
                self.assertIn("no_backup/" + builder.API_FILENAME, command[-1])
                self.assertNotIn(fake_hash, command[-1])
                self.assertNotIn(str(fake_id), command[-1])
                self.assertNotIn("ADB_TRACE", adb.call_args.kwargs["env"])
                self.assertEqual(json.loads(adb.call_args.kwargs["input"]), {"apiId": fake_id, "apiHash": fake_hash})
                self.assertNotIn(fake_hash, repr(console.call_args))
                self.assertNotIn(fake_hash, receipt.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
