"""Check the Test DC builder's private inputs and the actual scratch overlay."""

import json
import io
import os
from pathlib import Path
import shutil
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import MagicMock, patch

sys.path.insert(0, str(Path(__file__).resolve().parent))

import build_telegram_test_dc as builder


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
        inputs = (
            "TMessagesProj/jni/tgnet/ConnectionsManager.h",
            "TMessagesProj/jni/tgnet/ConnectionsManager.cpp",
            "TMessagesProj/src/main/java/org/telegram/ui/LoginActivity.java",
            "TMessagesProj/src/main/java/org/telegram/ui/ProfileActivity.java",
            "TMessagesProj/config/debug/AndroidManifest_SDK23.xml",
            "TMessagesProj_App/build.gradle",
        )
        with TemporaryDirectory() as folder:
            scratch = Path(folder)
            for file in inputs:
                destination = scratch / file
                destination.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(builder.SOURCE / file, destination)
            builder.apply_test_dc_overlay(scratch)
            native = (scratch / inputs[1]).read_text(encoding="utf-8")
            manifest = (scratch / inputs[4]).read_text(encoding="utf-8")
            self.assertIn('bool testBackend = true;', (scratch / inputs[0]).read_text(encoding="utf-8"))
            self.assertIn('if (!buffer->readBool(nullptr)) std::abort();', native)
            self.assertIn('void ConnectionsManager::switchBackend(bool) {}', native)
            self.assertIn(builder.NATIVE_MARKER, native)
            self.assertIn(builder.MANIFEST_MARKER, manifest)
            self.assertIn('android:testOnly="true"', manifest)
            for file in (inputs[1], inputs[4]):
                self.assertNotIn(builder.NATIVE_MARKER, (builder.SOURCE / file).read_text(encoding="utf-8"))
                self.assertNotIn(builder.MANIFEST_MARKER, (builder.SOURCE / file).read_text(encoding="utf-8"))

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


if __name__ == "__main__":
    unittest.main()
