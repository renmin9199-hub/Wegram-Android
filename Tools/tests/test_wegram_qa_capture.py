"""Device-free regression checks for signed-in, private evidence collection."""

from collections import deque
from pathlib import Path
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
from xml.etree import ElementTree as ET

sys.path.insert(0, str(Path(__file__).resolve().parent))
import wegram_qa_capture as qa


PACKAGE = "app.wegram.android.beta"
APP = PACKAGE + "/org.telegram.ui.LaunchActivity"
WINDOW = "mCurrentFocus=Window{abc u0 " + APP + "}"
POPUP = "mCurrentFocus=Window{abc u0 PopupWindow:abc}\nmFocusedApp=ActivityRecord{def u0 " + APP + " t1}"
PNG = b"\x89PNG\r\n\x1a\nmockIEND\xaeB\x60\x82"
CLIP = b"\0\0\0\1\x65aa\0\0\1\x41bb"


def screen(*nodes, title="Contacts"):
    root = ET.Element("hierarchy", rotation="0")
    parent = ET.SubElement(root, "node", package=PACKAGE, bounds="[0,0][400,700]")
    ET.SubElement(parent, "node", package=PACKAGE, text=title)
    for attributes in nodes:
        attrs = {"package": PACKAGE, "enabled": "true", "bounds": "[10,20][110,80]"}
        ET.SubElement(parent, "node", {**attrs, **attributes})
    return ET.tostring(root, encoding="utf-8") + b"\r\nUI hierarchy dumped to: /dev/tty\r\n"


class FakeClient:
    def __init__(self, *pages):
        self.pages = deque(pages)
        self.user, self.window = "0", WINDOW
        self.after_press = WINDOW
        self.png, self.clip = PNG, CLIP
        self.pressed = threading.Event()
        self.commands = []

    def text(self, *args, **kwargs):
        self.commands.append(args)
        if args == ("shell", "am", "get-current-user"):
            return self.user
        if args == ("shell", "dumpsys", "window"):
            return self.window
        raise AssertionError("Unexpected device query")

    def call(self, *args, **kwargs):
        self.commands.append(args)
        if args == ("shell", "-tt", "uiautomator", "dump", "/dev/tty"):
            data = self.pages.popleft() if self.pages else screen()
        elif args == ("exec-out", "screencap", "-p"):
            data = self.png
        elif args[:2] == ("exec-out", "screenrecord") and args[-1] == "-":
            if self.clip is None:
                raise RuntimeError("sensitive-device-data")
            self.pressed.wait(timeout=1)
            data = self.clip
        elif args[:3] == ("shell", "input", "swipe"):
            self.window = self.after_press
            self.pressed.set()
            data = b""
        else:
            raise AssertionError("Unexpected device command")
        return subprocess.CompletedProcess(args, 0, data, b"")


class CaptureTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.folder = Path(temp.name)
        delay = patch.object(qa, "_START_DELAY", 0.04)
        delay.start()
        self.addCleanup(delay.stop)

    def hold(self, client, by="content-desc", value="Test folder", label="WG-02-A"):
        return qa.record_long_press(client, PACKAGE, self.folder, label, by, value)

    def assert_blocked(self, client, hold=False):
        with self.assertRaises(qa.CaptureBlocked) as error:
            if hold:
                self.hold(client)
            else:
                qa.capture(client, PACKAGE, self.folder, "WG-01-A")
        self.assertNotIn("sensitive-device-data", str(error.exception))
        self.assertEqual(list(self.folder.iterdir()), [])

    def test_only_relative_file_names_returned_no_device_files_or_input(self):
        client = FakeClient(screen({"text": "sensitive-device-data"}))
        report = qa.capture(client, PACKAGE, self.folder, "WG-01-A")
        self.assertEqual(report, {"hierarchy": "WG-01-A.xml", "screenshot": "WG-01-A.png"})
        self.assertEqual((self.folder / report["screenshot"]).read_bytes(), PNG)
        xml = ET.parse(self.folder / report["hierarchy"])
        self.assertEqual(xml.find(".//node[@text='sensitive-device-data']").get("package"), PACKAGE)
        self.assertFalse(any("input" in cmd or "pull" in cmd for cmd in client.commands))

    def test_real_world_icon_alias_must_match_focused_activity(self):
        for icon, suffix in (("LuxuryIcon", " type=1"), ("WaterIcon", "")):
            alias = PACKAGE + "/org.telegram.messenger." + icon
            client = FakeClient()
            client.window = WINDOW.replace(APP, alias + suffix)
            self.assert_blocked(client)
            focus = client.window + "\nmFocusedApp=ActivityRecord{123 u0 " + alias + " t12 d0}"
            client.window = focus.replace("123 u0", "123 u10")
            self.assert_blocked(client)
            client.window = focus
            qa._foreground(client, PACKAGE)
            client.window = focus.replace(icon, "UntrustedIcon")
            self.assert_blocked(client)

    def test_focus_user_and_foreign_dialog_checked_before_screenshot(self):
        for state in ("", WINDOW.replace(PACKAGE, PACKAGE + ".other"),
                      WINDOW.replace("u0", "u10"), WINDOW + "\nmKeyguardShowing=true",
                      WINDOW + "\n" + WINDOW, POPUP):
            client = FakeClient()
            client.window = state
            self.assert_blocked(client)
            self.assertFalse(any("screencap" in cmd for cmd in client.commands))
        client = FakeClient()
        client.user = "10"
        self.assert_blocked(client)
        self.assertEqual(len(client.commands), 1)

    def test_guard_on_both_sides_of_capture(self):
        for invalid in (screen({"password": "true"}), screen({"class": "android.app.Dialog"}),
                        screen({"package": "other.app"}), screen({"text": "Phone verification"}),
                        screen({"content-desc": "输入验证码"}), screen({"hint": "Your password"}),
                        screen({"class": "android.widget.EditText"}, {"class": "android.widget.EditText"}),
                        b"bad xml", b"<hierarchy><node></hierarchy>"):
            self.assert_blocked(FakeClient(invalid))
            self.assert_blocked(FakeClient(screen(), invalid))
        client = FakeClient()
        client.png = PNG[:-3]
        self.assert_blocked(client)

    def test_label_selector_and_overwrite_guards(self):
        client = FakeClient()
        for label in ("../other", "a/b", "x:y", "", "a\\b", "CON"):
            with self.assertRaises(qa.CaptureBlocked):
                qa.capture(client, PACKAGE, self.folder, label)
        for by, value in (("xpath", "node"), ("text", ""), ("text", None)):
            with self.assertRaises(qa.CaptureBlocked):
                self.hold(client, by, value)
        original = self.folder / "WG-02-A-after.png"
        original.write_bytes(b"keep")
        with self.assertRaises(qa.CaptureBlocked):
            self.hold(client)
        self.assertEqual(original.read_bytes(), b"keep")
        self.assertEqual(client.commands, [])

    def test_only_exact_stable_visible_unique_target(self):
        target = {"content-desc": "Test folder"}
        for invalid in (screen(), screen(target, target), screen(target, title="Settings"),
                        screen({"content-desc": "Test folder extra"}), screen(dict(target, enabled="false")),
                        screen(dict(target, bounds="[10,20][10,100]")),
                        screen(dict(target, bounds="[0,10][900,200]")),
                        screen(dict(target, bounds="[30,40][140,90]"))):
            client = FakeClient(screen(target), invalid)
            self.assert_blocked(client, hold=True)
            self.assertFalse(client.pressed.is_set())
            self.assertFalse(any("screenrecord" in cmd for cmd in client.commands))

    def test_record_once_by_real_bounds_allow_owned_popup(self):
        for index, by in enumerate(("text", "content-desc", "resource-id")):
            page = screen({by: "Test folder"}, title="联系人")
            client = FakeClient(page, page, screen(title="联系人分类"), screen(title="联系人分类"))
            client.after_press = POPUP
            report = self.hold(client, by, label=f"hold-{index}")
            self.assertEqual(len(report), 5)
            self.assertNotIn("Test folder", str(report))
            self.assertEqual((self.folder / report["recording"]).read_bytes(), CLIP)
            self.assertTrue(all((self.folder / path).is_file() for path in report.values()))
            self.assertEqual([cmd for cmd in client.commands if "input" in cmd],
                             [("shell", "input", "swipe", "60", "50", "60", "50", "850")])
            self.assertEqual(sum("screenrecord" in cmd for cmd in client.commands), 1)

    def test_recording_failures_and_unsafe_result_discard_all(self):
        page = screen({"content-desc": "Test folder"})
        for clip in (None, b"", b"\0\0\1\x65aa"):
            client = FakeClient(page, page)
            client.clip = clip
            self.assert_blocked(client, hold=True)
            self.assertEqual(client.pressed.is_set(), clip is not None)
        for window in (WINDOW.replace(PACKAGE, "other.app"), POPUP.replace(PACKAGE, "other.app")):
            client = FakeClient(page, page)
            client.after_press = window
            self.assert_blocked(client, hold=True)
        self.assert_blocked(FakeClient(page, page, screen({"text": "登录"})), hold=True)


if __name__ == "__main__":
    unittest.main()
