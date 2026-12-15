"""Private evidence for an explicitly selected, already signed-in Wegram test device.

The caller supplies a dedicated device client and a private local directory. Neither
the hierarchy nor the recordings belong in CI artifacts or the summary report.
"""

from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import re
import time
from xml.etree import ElementTree as ET


class CaptureBlocked(RuntimeError):
    """Cannot establish a safe capture or gesture. Never include device output."""


_AUTH = re.compile(
    r"\b(?:log[ -]?in|sign[ -]?in|start messaging|your phone number|phone verification|"
    r"country code|your email|enter (?:the |your )?code|verification code|confirmation code|"
    r"security code|one[- ]time code|passcode|password|otp)\b|"
    r"登录|登入|开始使用|開始使用|验证码|驗證碼|短信代码|簡訊代碼|密码|密碼|解锁|解鎖|"
    r"你的手机号码|您的手机号码|你的電話號碼|您的電話號碼", re.I)
_AUTH_CONTROL = re.compile(r"login|passcode|password|verificationcode|otpfield|codefield", re.I)
_CONTACTS = {"Contacts", "联系人", "聯絡人", "聯繫人"}
_START_DELAY = 1.0


def _foreground(client, package, popup=False):
    if client.text("shell", "am", "get-current-user", timeout=5).strip() != "0":
        raise CaptureBlocked("The primary Android user must be active.")
    state = client.text("shell", "dumpsys", "window", timeout=8)
    focus = re.findall(r"(?m)^\s*mCurrentFocus=Window\{[^{}\s]+ u0 ([^}\r\n]+)\}", state)
    if len(focus) != 1 or re.search(r"\b(?:mShowingLockscreen|mKeyguardShowing)=true\b", state):
        raise CaptureBlocked("No unique unlocked foreground window.")
    app = re.escape(package) + r"/(?:org\.telegram\.ui\.LaunchActivity|\.LaunchActivity)"
    # On actual devices Android can report the selected launcher alias and,
    # on some vendor builds, append the window type. Bind it to the activity.
    alias = re.escape(package) + r"/org\.telegram\.messenger\.(?:Default|Water|ChineseRed|Luxury|Aqua|Turbo|SpringGreen|WarmOrange|Premium|Nox|Vintage)Icon"
    component = re.sub(r" type=1$", "", focus[0])
    if re.fullmatch(app, component):
        return
    if re.fullmatch(alias, component) and re.search(
            r"(?m)^\s*mFocusedApp=ActivityRecord\{[^{}\s]+ u0 " + re.escape(component) + r"(?:\s|\})", state):
        return
    # Android names a popup by its token, without an owning package. Require the
    # underlying activity as well as the popup hierarchy to belong to Wegram.
    if popup and focus[0].startswith("PopupWindow:") and re.search(
            r"(?m)^\s*mFocusedApp=ActivityRecord\{[^{}\s]+ u0 (?:" + app + "|" + alias + r")(?:\s|\})", state):
        return
    raise CaptureBlocked("Unexpected foreground activity or dialog.")


def _hierarchy(client, package, popup=False):
    _foreground(client, package, popup)
    # Force a PTY for /dev/tty. UIAutomator appends a status line after the XML.
    raw = client.call("shell", "-tt", "uiautomator", "dump", "/dev/tty", timeout=15).stdout
    start, end = raw.find(b"<hierarchy"), raw.find(b"</hierarchy>")
    if start < 0 or end < start or raw.count(b"<hierarchy") != 1:
        raise CaptureBlocked("No complete UI hierarchy.")
    xml = raw[start:end + len(b"</hierarchy>")]
    root = ET.fromstring(xml)
    if root.tag != "hierarchy" or len(root) != 1 or root[0].tag != "node":
        raise CaptureBlocked("Unexpected window hierarchy.")
    editable = 0
    for node in root.iter("node"):
        if node.get("package") != package:
            raise CaptureBlocked("Another package is visible.")
        kind = node.get("class", "")
        if not popup and kind.endswith(("Dialog", "PopupWindow")):
            raise CaptureBlocked("Dismiss the dialog before capturing.")
        if kind.endswith("EditText"):
            editable += 1
        if (node.get("password") == "true" or _AUTH_CONTROL.search(kind + " " + node.get("resource-id", ""))
                or any(_AUTH.search(node.get(key, "")) for key in ("text", "content-desc", "hint"))):
            raise CaptureBlocked("Authentication or protected content is visible.")
    # LoginActivity uses separate country-code and phone fields, and multiple
    # one-character controls for a verification code, even in other locales.
    if editable > 1:
        raise CaptureBlocked("Unexpected input form. Complete login privately.")
    _foreground(client, package, popup)
    return xml, root


def _snapshot(client, package, popup=False):
    xml, before = _hierarchy(client, package, popup)
    png = client.call("exec-out", "screencap", "-p", timeout=45).stdout
    if not png.startswith(b"\x89PNG\r\n\x1a\n") or not png.endswith(b"IEND\xaeB\x60\x82"):
        raise CaptureBlocked("Incomplete screenshot.")
    _, after = _hierarchy(client, package, popup)
    if before.get("rotation") != after.get("rotation"):
        raise CaptureBlocked("Screen rotated during capture.")
    return xml, png, before, after


def _bounds(node):
    match = re.fullmatch(r"\[(\d+),(\d+)]\[(\d+),(\d+)]", node.get("bounds", ""))
    if not match:
        raise CaptureBlocked("No usable target bounds.")
    return tuple(map(int, match.groups()))


def _target(root, by, value):
    nodes = list(root.iter("node"))
    if not any(n.get(k) in _CONTACTS for n in nodes for k in ("text", "content-desc")):
        raise CaptureBlocked("Open the Contacts page before recording.")
    matches = [n for n in nodes if n.get(by) == value]
    if len(matches) != 1 or matches[0].get("enabled") != "true" or matches[0].get("visible-to-user") == "false":
        raise CaptureBlocked("A unique, visible and enabled folder is required.")
    left, top, right, bottom = _bounds(root[0])
    x1, y1, x2, y2 = _bounds(matches[0])
    if not (left <= x1 < x2 <= right and top <= y1 < y2 <= bottom):
        raise CaptureBlocked("Invalid or offscreen target.")
    return (x1 + x2) // 2, (y1 + y2) // 2


def _record(client, package, point):
    # A single stationary swipe is a long press. No taps follow it, even if a
    # menu opens. Stream to memory so a rejected attempt leaves no video behind.
    with ThreadPoolExecutor(max_workers=1) as pool:
        stream = pool.submit(client.call, "exec-out", "screenrecord", "--output-format=h264",
                             "--bit-rate", "4000000", "--time-limit", "5", "-", timeout=12)
        time.sleep(_START_DELAY)
        _foreground(client, package)
        if stream.done():
            raise CaptureBlocked("Screen recording stopped before the gesture.")
        x, y = map(str, point)
        client.call("shell", "input", "swipe", x, y, x, y, "850", timeout=5)
        _foreground(client, package, popup=True)
        video = stream.result().stdout
    # Annex B NAL types 1 and 5 are coded slices. This is a transport check,
    # not a verdict on flicker, frame timing or the resulting screen.
    if sum(video[m.end()] & 31 in (1, 5) for m in re.finditer(b"\x00\x00\x01(?=.)", video, re.S)) < 2:
        raise CaptureBlocked("No usable recording. Review screenrecord support.")
    return video


def _collect(client, package, folder, label, selector=None):
    if (not isinstance(package, str) or not re.fullmatch(r"app\.wegram\.android(?:\.beta|\.web)?", package)
            or not isinstance(label, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_-]{0,63}", label)
            or re.fullmatch(r"CON|PRN|AUX|NUL|COM[1-9]|LPT[1-9]", label, re.I)):
        raise CaptureBlocked("Invalid candidate package or evidence label.")
    names = {"hierarchy": label + ".xml", "screenshot": label + ".png"}
    if selector:
        by, value = selector
        if by not in ("text", "content-desc", "resource-id") or not isinstance(value, str) or not value.strip():
            raise CaptureBlocked("An exact selector from the observed hierarchy is required.")
        names.update(recording=label + ".h264", after_hierarchy=label + "-after.xml",
                     after_screenshot=label + "-after.png")
    saved = []
    try:
        folder = Path(folder)
        folder.mkdir(mode=0o700, parents=True, exist_ok=True)
        if any(os.path.lexists(folder / name) for name in names.values()):
            raise CaptureBlocked("Evidence already exists. Use a new label.")
        xml, png, before, after = _snapshot(client, package)
        data = {"hierarchy": xml, "screenshot": png}
        if selector:
            point = _target(before, by, value)
            if _target(after, by, value) != point:
                raise CaptureBlocked("Folder moved during capture.")
            data["recording"] = _record(client, package, point)
            data["after_hierarchy"], data["after_screenshot"], _, _ = _snapshot(client, package, popup=True)
        for key, name in names.items():
            path = folder / name
            with open(path, "xb", opener=lambda filename, flags: os.open(filename, flags, 0o600)) as handle:
                saved.append(path)
                handle.write(data[key])
        return names
    except Exception as exc:
        for path in saved:
            try:
                path.unlink(missing_ok=True)
            except OSError:
                pass
        if isinstance(exc, CaptureBlocked):
            raise
        raise CaptureBlocked("Device capture or private evidence storage unavailable.") from None


def capture(client, package: str, folder: Path, label: str) -> dict:
    """Capture a stable, signed-in page. Only relative file names leave the helper."""
    return _collect(client, package, folder, label)


def record_long_press(client, package: str, folder: Path, label: str, by: str, value: str) -> dict:
    """Record one verified contact-folder long press. The caller reviews the clip."""
    return _collect(client, package, folder, label, (by, value))
