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
UNVERIFIED = "UNVERIFIED"
RUNTIME_CHECKS = ("installAndLaunch", "onboarding", "crashBuffer", "telegramLogin", "accountSwitch",
                  "upgradePreservesAccountData", "networkAndDatabase", "mediaAndCalls", "lowMemoryMultiAccount")


def onboarding_steps():
    # The isolated emulator starts in en-US. Do not press Start Messaging or provision an account.
    steps = [{"op": "wait", "seconds": 2}]
    titles = ("Get What Matters Faster", "Manage Contacts & Chats", "Faster Actions & Replies", "Your Tools. Your Style.")
    for page, title in enumerate(titles, 1):
        steps.extend([{"op": "assert", "by": "content-desc", "value": f"Page {page} of 4"},
                      {"op": "assert", "by": "text", "value": title}, {"op": "screenshot"}])
        if page != len(titles):
            steps.extend([{"op": "tap", "by": "text", "value": "Next"}, {"op": "wait", "seconds": 1}])
    return steps + [{"op": "assert", "by": "text", "value": "Start Messaging"}]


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
            "fingerprint": self.prop("ro.build.fingerprint"),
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


def native_abis(apk):
    with ZipFile(apk) as archive:
        return sorted({entry.split("/")[1] for entry in archive.namelist()
                       if re.fullmatch(r"lib/[^/]+/[^/]+\.so", entry)})


def apk_info(apk, args):
    if getattr(args, "lane", None) == "candidate":
        # wegramDev shares the website certificate and application ID. Use the
        # same production checks as release tooling, including the manifest and ELF.
        sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "release"))
        from apk_release import inspect_apk
        facts = inspect_apk(apk, args.build_tools, args.java, expected_abis=native_abis(apk))
        if (facts["buildType"] != "release" or facts["diagnosticEnabled"]
                or facts["packageName"] != args.package):
            raise Failed("Use a signed website release without developer or diagnostic tools.")
        return {"name": apk.name, "package": facts["packageName"], "versionCode": facts["versionCode"],
                "versionName": facts["versionName"], "nativeAbis": facts["abis"], "sha256": facts["apkSha256"],
                "signerSha256": [facts["signingCertificateSha256"]], "buildType": facts["buildType"],
                "zipalign16KiB": facts["zipalign16KiB"]}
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
    abis = native_abis(apk)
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
        evidence["pageSize"] != 16384 or evidence["linkerPageCompat"] not in (
            {"false", "fatal"} if int(evidence.get("api") or 0) >= 37 else {"false"})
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


def inspect_lane(args, candidate):
    if args.lane == "candidate":
        from release_common import PACKAGE as website_package, SIGNER
        if candidate["package"] != website_package or candidate["signerSha256"] != [SIGNER]:
            raise Failed("Expected the signed website APK and its release certificate.")
        if candidate["sha256"] != args.expected_sha256.lower():
            raise Failed("APK SHA-256 differs from the supplied release digest.")
    if args.require_native_abi not in candidate["nativeAbis"]:
        raise Unavailable("APK lacks the native libraries for this lane. No translated execution is accepted.")


def verify_installed_digest(device, package, digest):
    installed = device.text("shell", "pm", "path", "--user", "0", package)
    path = re.fullmatch(r"package:(/data/app/[a-zA-Z0-9._+/~=-]+/base\.apk)", installed)
    if not path or ".." in path[1].split("/"):
        raise Unavailable("Could not identify exactly one installed base APK.")
    values = device.text("shell", "sha256sum", path[1], timeout=90).split()
    if not values or values[0] != digest:
        raise Failed("Installed APK differs from the inspected signed candidate.")
    return values[0]


def policy_default(table, rules):
    # netd's policy ends in a catch-all unreachable rule. Without evidence
    # of that boundary we cannot exclude a fallback to another route table.
    for rule in rules.splitlines():
        rule = " ".join(rule.split())
        if re.fullmatch(r"\d+: from all unreachable", rule):
            return "policy-only"
        if not re.search(rf"\b(?:lookup|table) {re.escape(table)}(?: |$)", rule):
            continue
        if " not " in rule:
            return "unknown"
        # Interface-bound or already network-selected sockets are not the
        # default path. fwmark 0x0/MASK *does* match an unbound socket.
        if " oif " in rule or re.search(r"\biif (?!lo\b)", rule):
            continue
        mark = re.search(r"\bfwmark (0x[\da-fA-F]+|\d+)(?:/(0x[\da-fA-F]+|\d+))?(?: |$)", rule)
        if mark and int(mark[1], 0) & int(mark[2] or "0xffffffff", 0) & 0x1ffff:
            continue
        return "default"
    return "unknown"


def guest_defaults(device, family, routes):
    rules = None
    for row in routes.splitlines():
        route = re.match(r"^\s*(?:(\w+)\s+)?(?:default|0\.0\.0\.0/0|::/0)(?:\s|$)", row)
        if not route:
            continue
        table = re.search(r"\btable\s+(\S+)", row)
        table = table[1] if table else "main"
        iface = re.search(r"\bdev\s+(\S+)", row)
        iface = iface[1] if iface else None
        if route[1] in ("unreachable", "blackhole", "prohibit", "throw"):
            state = "discard"
        elif route[1] not in (None, "unicast") or not iface:
            state = "unknown"
        elif iface in ("lo", "dummy0"):
            # RouteController::configureDummyNetwork installs both default
            # routes on Android's dummy interface even in airplane mode.
            state = "sink"
        elif table in ("main", "254"):
            state = "default"
        else:
            if rules is None:
                rules = device.text("shell", "ip", family, "rule", "show")
            state = policy_default(table, rules)
        yield {"family": family[-1], "table": table, "interface": iface, "state": state}


def verify_offline(device, report):
    # Wait out asynchronous radio transitions. Do not send external probes.
    for attempt in range(10):
        if attempt:
            time.sleep(1)
        airplane = device.text("shell", "cmd", "connectivity", "airplane-mode")
        connectivity = device.text("shell", "dumpsys", "connectivity")
        matches = re.findall(r"(?im)^[ \t]*Active default network:[ \t]*(.*)$", connectivity)
        active = matches[0].strip().lower() if len(matches) == 1 else None
        routes = {f: device.text("shell", "ip", f, "route", "show", "table", "all") for f in ("-4", "-6")}
        defaults = [entry for f, rows in routes.items() for entry in guest_defaults(device, f, rows)]
        loopback = bool(re.search(r"\bdev lo\b", routes["-4"]))
        default = any(row["state"] in ("default", "unknown") for row in defaults)
        report["offline"] = {"airplaneMode": airplane in ("enabled", "1"), "activeDefaultNetwork": active,
                             "defaultRoute": default, "routes": defaults, "routingTableObserved": loopback,
                             "attempt": attempt + 1}
        if report["offline"]["airplaneMode"] and active in ("none", "null", "-1") and loopback and not default:
            return
    raise Unavailable("Offline mode could not be confirmed from radio and default network state.")


def verify_lane(device, args, report, *, installed=False):
    evidence = report["emulator"]
    if evidence["avd"] != args.expected_avd or evidence["api"] != args.image.split(";")[1].split("-")[1]:
        raise Unavailable("Unexpected AVD name or API level.")
    verify_offline(device, report)
    if installed:
        state = installed_runtime(device.text("shell", "dumpsys", "package", args.package), args.package)
        report["installedPackage"] = state
        if state["processAbi"] != args.require_native_abi:
            raise Unavailable("Installed package primaryCpuAbi does not match the requested native ABI.")
        if args.require_no_16kb_compat and int(evidence["api"]) >= 36:
            if state["pageSizeCompat"] in {"UNALIGNED", "ENABLED"}:
                raise Failed("The installed package requires 16 KB backcompat or has unaligned native files.")
            if state["pageSizeCompat"] != "DISABLED":
                raise Unavailable("Could not confirm the package's page size compatibility state.")
            report["compatMode"] = "DISABLED"


def installed_runtime(dump, package):
    """Read the installed package block, excluding hidden system copies and other packages."""
    result = {"processAbi": None, "pageSizeCompatFlags": None, "pageSizeCompat": "UNKNOWN"}
    lines = [line.expandtabs() for line in dump.splitlines() if line.strip()]
    start = next((n for n, line in enumerate(lines) if line.strip() == "Packages:"), None)
    if start is not None:
        section = len(lines[start]) - len(lines[start].lstrip())
        lines = lines[start + 1:]
        lines = lines[:next((n for n, line in enumerate(lines) if len(line) - len(line.lstrip()) <= section), len(lines))]
    elif not lines or not lines[0].lstrip().startswith("Package ["):
        return result

    header = re.compile(r"Package \[" + re.escape(package) + r"\](?:\s+\([^)]*\))?:")
    blocks = [n for n, line in enumerate(lines) if header.fullmatch(line.strip())]
    if len(blocks) != 1:
        return result
    start = blocks[0]
    indent = len(lines[start]) - len(lines[start].lstrip())
    fields = {"primaryCpuAbi": [], "pageSizeCompat": []}
    for line in lines[start + 1:]:
        width = len(line) - len(line.lstrip())
        if width <= indent:
            break
        key, sep, value = line.strip().partition("=")
        if width == indent + 2 and sep and key.strip() in fields:
            fields[key.strip()].append(value.strip())

    abi, values = fields["primaryCpuAbi"], fields["pageSizeCompat"]
    if len(abi) == 1 and abi[0] not in {"", "null", "unknown"}:
        result["processAbi"] = abi[0]
    if len(values) != 1 or not re.fullmatch(r"-?[0-9]{1,10}", values[0]):
        return result
    flags = result["pageSizeCompatFlags"] = int(values[0])
    # Android 16 Settings.dumpPackageLPr prints even 0. ApplicationInfo defines
    # the bitmask; PackageSetting.isPageSizeAppCompatEnabled checks overrides.
    if flags < 0 or flags & ~0x7E or flags & 0x18 == 0x18 or flags & 0x60 == 0x60:
        return result
    if flags & 0x06:  # APK or ELF alignment failure, even if fallback was disabled.
        result["pageSizeCompat"] = "UNALIGNED"
    elif flags & 0x50 or not flags:  # Explicitly disabled, or no compatibility flags set.
        result["pageSizeCompat"] = "DISABLED"
    else:
        result["pageSizeCompat"] = "ENABLED"
    return result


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
    lane = getattr(args, "lane", None)
    checks = report.setdefault("checks", {name: UNVERIFIED for name in RUNTIME_CHECKS})
    if lane:
        report.update(lane=lane, requestedAbi=args.require_native_abi, requestedPageSize=args.require_page_size,
                      systemImage=args.image, compatMode="UNKNOWN", login="No credentials supplied. Offline smoke only.")
        with args.apk.open("rb") as artifact:
            report["apkSha256"] = hashlib.file_digest(artifact, "sha256").hexdigest()
        if lane == "candidate" and report["apkSha256"] != args.expected_sha256.lower():
            raise Failed("APK SHA-256 differs from the supplied release digest.")
    candidate = apk_info(args.apk, args)
    report["candidate"] = candidate
    if lane:
        if report["apkSha256"] != candidate["sha256"]:
            raise Failed("APK changed during inspection.")
        inspect_lane(args, candidate)
        report["preflight"] = "PASS"
        if args.inspect_only:
            raise Unavailable("APK preflight complete. Emulator runtime not executed.")
    baseline = apk_info(args.base_apk, args) if args.base_apk else None
    if baseline:
        report["baseline"] = baseline
        if baseline["versionCode"] >= candidate["versionCode"] or baseline["signerSha256"] != candidate["signerSha256"]:
            raise Failed("The baseline must be older and use the same signing certificate.")
    before_steps, after_steps = read_steps(args.before_steps), read_steps(args.steps)
    if lane:
        after_steps = onboarding_steps()
    evidence = device.verify()
    report["emulator"] = evidence
    require_target(evidence, candidate, args)
    if lane:
        verify_lane(device, args, report)
        if not args.require_no_16kb_compat or int(evidence["api"]) < 36:
            report["compatMode"] = "NOT_APPLICABLE"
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
        if lane == "candidate":
            report["installedSha256"] = verify_installed_digest(device, args.package, candidate["sha256"])
        if lane:
            verify_lane(device, args, report, installed=True)
        report["candidateLaunch"] = device.launch(args.package)
        ui_steps(device, after_steps, args.package, args.output, "candidate", report["ui"])
        device.screenshot(args.output / "candidate.png")
        pid = device.text("shell", "pidof", args.package)
        if not re.fullmatch(r"[1-9][0-9]*", pid):
            raise Failed("The installed candidate process is no longer running.")
        checks["installAndLaunch"] = "PASS"
        if lane:
            checks["onboarding"] = "PASS"
            report["pid"] = pid
            final = device.verify()
            report["afterLaunch"] = final
            require_target(final, candidate, args)
            if final != evidence:
                raise Unavailable("Emulator identity or page compatibility settings changed during the run.")
            verify_lane(device, args, report, installed=True)
            if lane == "testdc":
                marker = device.text("logcat", "-d", "--pid=" + pid, "-s", "WegramTestDC:I")
                forced = "WEGRAM_TEST_DC_ONLY_V1" in marker
                report["nativeTestDcStartupMarker"] = forced
                (args.output.parent / "testdc-runtime-marker.txt").write_text(
                    "WEGRAM_TEST_DC_ONLY_V1\n" if forced else "", encoding="utf-8")
                if not forced:
                    raise Failed("Test DC startup marker was absent from the app process log.")
    except Exception as error:
        if isinstance(error, Failed):
            if lane and "candidateLaunch" in report and "pid" not in report:
                checks["onboarding"] = "FAIL"
            if "candidateLaunch" not in report or report.get("installedAfter") is None:
                checks["installAndLaunch"] = "FAIL"
        if lane:
            try:
                device.screenshot(args.output / "failure.png")
            except (OSError, Failed, subprocess.TimeoutExpired):
                report["failureScreenshot"] = UNVERIFIED
        raise
    finally:
        try:
            log = [line for line in device.crash_log().splitlines() if not consume(original_crash_log, line)]
            (args.output / "new-crash-buffer.txt").write_text("\n".join(log) + ("\n" if log else ""), encoding="utf-8")
            package = re.escape(args.package)
            if re.search(rf"(?:Process: {package}(?=,|:)|>>>\s+{package}(?=\s|:))", "\n".join(log)):
                report["appCrash"] = True
                checks["installAndLaunch"] = "FAIL"
            checks["crashBuffer"] = "FAIL" if report.get("appCrash") else "PASS"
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


def runtime_acceptance(report):
    """Never promote a Test DC run or a preflight to signed release evidence."""
    runs = []
    if report.get("lane") == "candidate" and report["status"] == "PASS":
        runs.append({"apkSha256": report["candidate"]["sha256"],
                     "processAbi": report["installedPackage"]["processAbi"],
                     "pageSizeBytes": report["emulator"]["pageSize"],
                     "pageSizeCompatDisabled": report["compatMode"] == "DISABLED",
                     "evidence": "report.json", "checks": report["checks"]})
    return {"schemaVersion": 1, "runs": runs}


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
    parser.add_argument("--lane", choices=("candidate", "testdc"), help="Strict fresh-AVD offline acceptance.")
    parser.add_argument("--expected-sha256", help="Exact SHA-256 for an already signed candidate.")
    parser.add_argument("--image", help="SDK system image package used for the fresh AVD.")
    parser.add_argument("--expected-avd")
    parser.add_argument("--inspect-only", action="store_true", help="Inspect a lane APK without connecting to ADB.")
    parser.add_argument("--dry-run", action="store_true", help="Read APK and emulator evidence without installing or launching.")
    parser.add_argument("--output", type=Path, required=True, help="New directory for local evidence.")
    args = parser.parse_args()
    if not SERIAL.fullmatch(args.serial) or not PACKAGE.fullmatch(args.package):
        parser.error("An explicit emulator-NNNN serial and valid package name are required.")
    if args.allow_test_only and args.package != TEST_DC_PACKAGE:
        parser.error("--allow-test-only is restricted to app.wegram.android.testdc.beta.")
    if args.before_steps and args.base_apk is None and args.upgrade_from is None:
        parser.error("--before-steps requires an explicit baseline or installed upgrade version.")
    if args.lane:
        if any((args.base_apk, args.upgrade_from is not None, args.steps, args.before_steps, not args.expected_avd)):
            parser.error("An offline lane requires an explicit fresh AVD and built-in offline checks.")
        if args.lane == "candidate":
            if (args.allow_test_only or not re.fullmatch(r"[a-fA-F0-9]{64}", args.expected_sha256 or "")
                    or args.require_native_abi not in ("arm64-v8a", "x86_64")
                    or args.require_page_size != 16384 or not args.require_no_16kb_compat):
                parser.error("Candidates require SHA-256, native arm64-v8a or x86_64 and strict 16 KB mode.")
            image = f"system-images;android-36;google_apis_ps16k;{args.require_native_abi}"
        else:
            if (not args.allow_test_only or args.require_native_abi != "x86_64" or not args.require_page_size
                    or args.require_no_16kb_compat != (args.require_page_size == 16384)):
                parser.error("Test DC requires the isolated x86_64 test package and a specified page size.")
            tag = "google_apis_ps16k" if args.require_page_size == 16384 else "google_apis"
            image = f"system-images;android-35;{tag};x86_64"
        if image != args.image:
            parser.error("Unexpected SDK image for this lane.")
    elif args.inspect_only or args.expected_sha256 or args.image or args.expected_avd:
        parser.error("Specify a lane for APK preflight, digest or image selection.")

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
    if report.get("appCrash"):
        report["status"] = "FAIL"
    report["finishedUtc"] = datetime.now(timezone.utc).isoformat()
    if args.lane:
        report["screenshots"] = sorted(p.name for p in args.output.glob("*.png"))
        report["crashEvidence"] = "new-crash-buffer.txt" if (args.output / "new-crash-buffer.txt").is_file() else UNVERIFIED
        (args.output / "runtime-acceptance.json").write_text(
            json.dumps(runtime_acceptance(report), indent=2) + "\n", encoding="utf-8")
    (args.output / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{report['status']} {args.output / 'report.json'}")
    if args.inspect_only and report.get("preflight") == "PASS":
        return 0  # success of APK inspection only; report remains PARTIAL
    return {"PASS": 0, "FAIL": 1, "PARTIAL": 2}[report["status"]]


if __name__ == "__main__":
    sys.exit(main())

