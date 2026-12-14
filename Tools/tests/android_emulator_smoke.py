#!/usr/bin/env python3
"""Run Wegram smoke checks only on an explicitly selected local Android Emulator."""

import argparse
from collections import Counter
from datetime import datetime, timezone
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
from uuid import uuid4
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile


SERIAL = re.compile(r"emulator-[0-9]{4,5}")
PACKAGE = re.compile(r"[a-zA-Z][a-zA-Z0-9_]*(?:\.[a-zA-Z][a-zA-Z0-9_]*)+")
ADB_ENV = {key: value for key, value in os.environ.items() if key.upper() not in {
    "ADB_SERVER_SOCKET", "ADB_SERVER_HOST", "ADB_SERVER_PORT", "ANDROID_ADB_SERVER_PORT",
    "ANDROID_ADB_SERVER_ADDRESS", "ANDROID_SERIAL",
}}
NATIVE_ARCH = {"arm64-v8a": "aarch64", "armeabi-v7a": "armv7l", "x86_64": "x86_64", "x86": "i686"}
TEST_DC_PACKAGE = "app.wegram.android.testdc.beta"


class Unavailable(Exception):
    pass


class Failed(Exception):
    pass


def run(*command, timeout=30, check=True):
    result = subprocess.run([str(item) for item in command], env=ADB_ENV, capture_output=True, timeout=timeout)
    if check and result.returncode:
        detail = (result.stdout + result.stderr).decode(errors="replace").strip()
        raise Failed(f"{Path(command[0]).name} {command[1]} failed\n{detail}")
    return result


def output(result):
    return result.stdout.decode("utf-8", errors="replace").strip()


class Emulator:
    def __init__(self, adb, serial):
        if not SERIAL.fullmatch(serial):
            raise Failed("Use an explicit Android Emulator serial, such as emulator-5554.")
        self.adb = [adb, "-H", "127.0.0.1", "-P", "5037"]
        self.serial = serial

    def call(self, *command, **kwargs):
        return run(*self.adb, "-s", self.serial, *command, **kwargs)

    def text(self, *command, **kwargs):
        return output(self.call(*command, **kwargs))

    def prop(self, name):
        return self.text("shell", "getprop", name)

    def verify(self):
        devices = output(run(*self.adb, "devices"))
        if not re.search(rf"^{re.escape(self.serial)}[ \t]+device(?:[ \t]|$)", devices, re.M):
            raise Unavailable(f"{self.serial} is unavailable on the local ADB server.")
        if self.prop("ro.kernel.qemu") != "1" and self.prop("ro.boot.qemu") != "1":
            raise Failed("ADB target did not identify itself as an Android emulator.")
        console = self.text("emu", "avd", "name")
        if not console.endswith("\nOK"):
            raise Unavailable("Could not validate the local Android Emulator console.")
        if self.prop("sys.boot_completed") != "1":
            raise Unavailable("The Android Emulator has not finished booting.")
        page_size = self.text("shell", "getconf", "PAGE_SIZE", check=False)
        return {
            "serial": self.serial,
            "avd": console.splitlines()[0],
            "api": self.prop("ro.build.version.sdk"),
            "kernelArch": self.text("shell", "uname", "-m"),
            "primaryAbi": self.prop("ro.product.cpu.abi"),
            "supportedAbis": self.prop("ro.product.cpu.abilist").split(","),
            "nativeBridge": self.prop("ro.dalvik.vm.native.bridge"),
            "pageSize": int(page_size) if page_size.isdecimal() else None,
            "linkerPageCompat": self.prop("bionic.linker.16kb.app_compat.enabled"),
            "packageManagerPageCompatDisabled": self.prop("pm.16kb.app_compat.disabled"),
        }

    def version(self, package):
        data = self.text("shell", "dumpsys", "package", package)
        version = re.search(r"(?m)^\s*versionCode=(\d+)\b", data)
        if not version and self.text("shell", "pm", "path", package, check=False).startswith("package:"):
            raise Failed("Installed version could not be verified.")
        return int(version[1]) if version else None

    def install(self, apk, upgrade=False, allow_test_only=False):
        command = ["install", "--no-streaming"]
        if upgrade:
            command.append("-r")
        if allow_test_only:
            command.append("-t")
        if "Success" not in self.text(*command, apk, timeout=180):
            raise Failed("ADB did not confirm installation.")

    def launch(self, package):
        resolve = self.text("shell", "cmd", "package", "resolve-activity", "--brief",
                            "-a", "android.intent.action.MAIN", "-c", "android.intent.category.LAUNCHER", package)
        component = resolve.splitlines()[-1] if resolve else ""
        if not re.fullmatch(re.escape(package) + r"/[a-zA-Z0-9_$\.]+", component):
            raise Failed("Could not resolve the installed package's active launcher component.")
        result = self.text("shell", "am", "start", "-W", "-n", component, timeout=45)
        if "Status: ok" not in result or re.search(r"^Error", result, re.M):
            raise Failed(f"Android did not confirm launch\n{result}")
        return result

    def screenshot(self, path):
        png = self.call("exec-out", "screencap", "-p").stdout
        if not png.startswith(b"\x89PNG\r\n\x1a\n"):
            raise Failed("Android did not provide a PNG screenshot.")
        path.write_bytes(png)

    def window(self):
        remote = f"/data/local/tmp/wegram-emulator-smoke-{uuid4().hex}.xml"
        try:
            self.call("shell", "uiautomator", "dump", remote)
            return ElementTree.fromstring(self.call("exec-out", "cat", remote).stdout)
        finally:
            self.call("shell", "rm", "-f", remote, check=False)

    def crash_log(self):
        return self.text("logcat", "-b", "crash", "-d", "-t", "500", "-v", "epoch")


def apk_info(apk, args):
    suffix = ".exe" if os.name == "nt" else ""
    badging = output(run(args.build_tools / ("aapt2" + suffix), "dump", "badging", apk))
    package = re.search(r"(?m)^package: name='([^']+)' versionCode='(\d+)' versionName='([^']*)'", badging)
    if package is None or package[1] != args.package or " split='" in badging[package.start():].splitlines()[0]:
        raise Failed("APK package identity does not match the requested standalone application.")
    if args.allow_test_only:
        manifest = output(run(args.build_tools / ("aapt2" + suffix), "dump", "xmltree",
                              "--file", "AndroidManifest.xml", apk))
        if args.package != TEST_DC_PACKAGE or not re.search(
            r"(?im)^\s*A:\s+[^=\r\n]*\btestOnly\b[^=\r\n]*=(?:true|\(type 0x12\)0x(?:1|ffffffff))\s*$", manifest
        ):
            raise Failed("Test-only installation requires the isolated Test DC package and testOnly manifest flag.")
    with ZipFile(apk) as archive:
        abis = sorted({entry.split("/")[1] for entry in archive.namelist()
                       if re.fullmatch(r"lib/[^/]+/[^/]+\.so", entry)})
    signatures = output(run(args.java, "-jar", args.build_tools / "lib/apksigner.jar",
                            "verify", "--print-certs", apk, timeout=90))
    certs = sorted(re.findall(r"(?im)^Signer #\d+ certificate SHA-256 digest:\s*([a-f0-9]{64})\s*$", signatures))
    if not certs:
        raise Failed("No verified signer certificate SHA-256 was found.")
    with apk.open("rb") as artifact:
        digest = hashlib.file_digest(artifact, "sha256").hexdigest()
    return {"name": apk.name, "package": package[1], "versionCode": int(package[2]), "versionName": package[3],
            "nativeAbis": abis, "sha256": digest, "signerSha256": certs}


def require_target(evidence, info, args):
    if args.require_page_size and evidence["pageSize"] != args.require_page_size:
        raise Unavailable(f"Requested kernel page size was not verified ({evidence['pageSize']}).")
    if args.require_no_16kb_compat and (
        evidence["pageSize"] != 16384 or evidence["linkerPageCompat"] not in {"false", "fatal"}
        or evidence["packageManagerPageCompatDisabled"] != "true"
    ):
        raise Unavailable("The 16 KiB runtime and disabled compatibility settings were not verified.")
    if args.require_native_abi and (
        evidence["primaryAbi"] != args.require_native_abi
        or evidence["kernelArch"] != NATIVE_ARCH[args.require_native_abi]
        or args.require_native_abi not in info["nativeAbis"]
    ):
        raise Unavailable("Requested native ABI was not verified in both the APK and emulator.")
    if info["nativeAbis"] and not set(info["nativeAbis"]).intersection(evidence["supportedAbis"]):
        raise Unavailable("APK native libraries have no matching ABI on the selected emulator.")


def read_steps(path):
    if path is None:
        return []
    steps = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(steps, list) or len(steps) > 100:
        raise Failed("UI steps must be a list of at most 100 operations.")
    for step in steps:
        if not isinstance(step, dict) or step.get("op") not in ("assert", "tap", "back", "screenshot", "wait"):
            raise Failed("Unknown UI step.")
        if step["op"] in {"assert", "tap"} and (
            step.get("by") not in ("text", "content-desc", "resource-id")
            or not isinstance(step.get("value"), str) or not step["value"]
        ):
            raise Failed("UI selector must identify exact text, content-desc, or resource-id.")
        if step["op"] == "wait" and (type(step.get("seconds")) is not int or not 0 <= step["seconds"] <= 30):
            raise Failed("Wait duration must be a whole number of seconds from 0 to 30.")
    return steps


def ui_steps(device, steps, package, folder, phase, report):
    for index, step in enumerate(steps, 1):
        op = step["op"]
        if op == "wait":
            time.sleep(step["seconds"])
        elif op == "back":
            device.call("shell", "input", "keyevent", "KEYCODE_BACK")
        elif op == "screenshot":
            device.screenshot(folder / f"{phase}-step-{index:02}.png")
        else:
            nodes = [node for node in device.window().iter("node")
                     if node.get("package") == package and node.get(step["by"]) == step["value"]]
            if len(nodes) != 1:
                raise Failed(f"{phase} UI step {index} matched {len(nodes)} elements.")
            if op == "tap":
                bounds = re.fullmatch(r"\[(\d+),(\d+)]\[(\d+),(\d+)]", nodes[0].get("bounds", ""))
                if not bounds:
                    raise Failed(f"{phase} UI step {index} has no valid bounds.")
                x1, y1, x2, y2 = map(int, bounds.groups())
                device.call("shell", "input", "tap", (x1 + x2) // 2, (y1 + y2) // 2)
        report.append({"phase": phase, "step": index, "operation": op, "status": "PASS"})


def smoke(args, report):
    device = Emulator(args.adb, args.serial)
    candidate = apk_info(args.apk, args)
    report["candidate"] = candidate
    baseline = apk_info(args.base_apk, args) if args.base_apk else None
    if baseline:
        report["baseline"] = baseline
        if baseline["versionCode"] >= candidate["versionCode"] or baseline["signerSha256"] != candidate["signerSha256"]:
            raise Failed("The baseline must be older and use the same signing certificate.")
    before_steps, after_steps = read_steps(args.before_steps), read_steps(args.steps)
    evidence = device.verify()
    report["emulator"] = evidence
    require_target(evidence, candidate, args)
    if baseline:
        require_target(evidence, baseline, args)
    existing = device.version(args.package)
    report["installedBefore"] = existing
    if args.upgrade_from is not None:
        if existing != args.upgrade_from or candidate["versionCode"] <= args.upgrade_from:
            raise Failed("Installed version does not match the requested older upgrade baseline.")
    elif existing is not None:
        raise Failed("The package is already installed. Select an explicit installed upgrade version.")
    if args.dry_run:
        raise Unavailable("Dry run finished. Installation and runtime checks were not executed.")

    original_crash_log = Counter(device.crash_log().splitlines())
    try:
        if baseline:
            device.install(args.base_apk, allow_test_only=args.allow_test_only)
            if device.version(args.package) != baseline["versionCode"]:
                raise Failed("Installed baseline version differs from the inspected APK.")
        if baseline or args.upgrade_from is not None:
            report["baselineLaunch"] = device.launch(args.package)
            ui_steps(device, before_steps, args.package, args.output, "baseline", report["ui"])
            device.screenshot(args.output / "baseline.png")

        device.install(args.apk, upgrade=baseline is not None or args.upgrade_from is not None,
                       allow_test_only=args.allow_test_only)
        report["installedAfter"] = device.version(args.package)
        if report["installedAfter"] != candidate["versionCode"]:
            raise Failed("Installed candidate version differs from the inspected APK.")
        report["candidateLaunch"] = device.launch(args.package)
        ui_steps(device, after_steps, args.package, args.output, "candidate", report["ui"])
        device.screenshot(args.output / "candidate.png")
        if not device.text("shell", "pidof", args.package, check=False):
            raise Failed("The installed candidate process is no longer running.")
    finally:
        try:
            log = [line for line in device.crash_log().splitlines() if not consume(original_crash_log, line)]
            (args.output / "new-crash-buffer.txt").write_text("\n".join(log) + ("\n" if log else ""), encoding="utf-8")
            package = re.escape(args.package)
            if re.search(rf"(?:Process: {package}(?=,|:)|>>>\s+{package}(?=\s|:))", "\n".join(log)):
                report["appCrash"] = True
        except (OSError, Failed, subprocess.TimeoutExpired):
            report["crashLog"] = "Unavailable"
    if report.get("appCrash"):
        raise Failed("The Android crash buffer contains a new crash for the package.")
    if report.get("crashLog"):
        raise Unavailable("Installation and launch completed. Crash evidence could not be collected.")


def consume(counter, line):
    if counter[line] == 0:
        return False
    counter[line] -= 1
    return True


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--adb", type=Path, default=Path(shutil.which("adb") or "adb"))
    parser.add_argument("--serial", required=True, help="Explicit local emulator serial, e.g. emulator-5554")
    parser.add_argument("--apk", type=Path, required=True)
    parser.add_argument("--package", required=True)
    parser.add_argument("--build-tools", type=Path, required=True)
    parser.add_argument("--java", type=Path, default=Path(shutil.which("java") or "java"))
    upgrade = parser.add_mutually_exclusive_group()
    upgrade.add_argument("--base-apk", type=Path, help="Install an older signed APK, then upgrade it.")
    upgrade.add_argument("--upgrade-from", type=int, help="Upgrade a preconfigured app with this versionCode.")
    parser.add_argument("--allow-test-only", action="store_true",
                        help="Allow testOnly installation for the isolated Wegram Test DC package.")
    parser.add_argument("--before-steps", type=Path)
    parser.add_argument("--steps", type=Path, help="JSON steps for synthetic account/UI assertions.")
    parser.add_argument("--require-native-abi", choices=sorted(NATIVE_ARCH))
    parser.add_argument("--require-page-size", type=int, choices=(4096, 16384))
    parser.add_argument("--require-no-16kb-compat", action="store_true")
    parser.add_argument("--dry-run", action="store_true", help="Read APK and emulator evidence without installing or launching.")
    parser.add_argument("--output", type=Path, required=True, help="New directory for local evidence.")
    args = parser.parse_args()
    if not SERIAL.fullmatch(args.serial) or not PACKAGE.fullmatch(args.package):
        parser.error("An explicit emulator-NNNN serial and valid package name are required.")
    if args.allow_test_only and args.package != TEST_DC_PACKAGE:
        parser.error("--allow-test-only is restricted to app.wegram.android.testdc.beta.")
    if args.before_steps and args.base_apk is None and args.upgrade_from is None:
        parser.error("--before-steps requires an explicit baseline or installed upgrade version.")

    args.output.mkdir(parents=True, exist_ok=False)
    report = {"startedUtc": datetime.now(timezone.utc).isoformat(), "ui": []}
    try:
        smoke(args, report)
        report["status"] = "PASS"
        report["scope"] = "Emulator install and launch, supplied UI observations, new crash buffer"
    except Unavailable as error:
        report.update(status="PARTIAL", reason=str(error))
    except (BadZipFile, ElementTree.ParseError, Failed, OSError, ValueError, subprocess.TimeoutExpired) as error:
        report.update(status="FAIL", reason=str(error))
    (args.output / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{report['status']} {args.output / 'report.json'}")
    return {"PASS": 0, "FAIL": 1, "PARTIAL": 2}[report["status"]]


if __name__ == "__main__":
    sys.exit(main())

