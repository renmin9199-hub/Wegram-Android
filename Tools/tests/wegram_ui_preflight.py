#!/usr/bin/env python3
"""Read-only Android UI-test environment checks. Python 3.10+, stdlib only.

Exit codes: 0 = selected-device prerequisites ready; 2 = needs setup;
3 = unknown/incomplete; 4 = report could not be written. None means app PASS.
The script never installs an APK, starts an emulator, or reads app data.
"""

from __future__ import annotations

import argparse
import ctypes
from dataclasses import asdict, dataclass
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import platform
import re
import shutil
import struct
import subprocess
import sys
import time
from typing import Callable, Mapping
import zipfile


READY = "READY"
NEEDS_SETUP = "NEEDS_SETUP"
UNKNOWN = "UNKNOWN"
MAX_OUTPUT_CHARS = 8192
MAX_CENTRAL_DIRECTORY = 64 * 1024 * 1024
KNOWN_ABIS = {"arm64-v8a", "armeabi-v7a", "armeabi", "x86_64", "x86", "mips", "mips64"}


def clipped(value: str | bytes | None) -> str:
    if isinstance(value, bytes):
        value = value.decode("utf-8", errors="replace")
    value = value or ""
    return value[:MAX_OUTPUT_CHARS] + ("\n[output truncated]" if len(value) > MAX_OUTPUT_CHARS else "")


@dataclass
class CommandResult:
    argv: list[str]
    status: str
    returncode: int | None = None
    stdout: str = ""
    stderr: str = ""
    elapsed_seconds: float = 0.0


def run_command(argv: list[str], timeout: float) -> CommandResult:
    """Run a bounded probe with no shell. Batch wrappers are never accepted."""
    if Path(argv[0]).suffix.lower() in {".bat", ".cmd"}:
        return CommandResult(argv, "ERROR", stderr="Batch wrappers are not supported; select the actual executable.")
    started = time.monotonic()
    try:
        result = subprocess.run(
            argv, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            timeout=timeout, shell=False,
        )
        return CommandResult(argv, "COMPLETED", result.returncode, clipped(result.stdout),
                             clipped(result.stderr), round(time.monotonic() - started, 3))
    except subprocess.TimeoutExpired as error:
        return CommandResult(argv, "TIMEOUT", stdout=clipped(error.stdout), stderr=clipped(error.stderr),
                             elapsed_seconds=round(time.monotonic() - started, 3))
    except OSError as error:
        return CommandResult(argv, "ERROR", stderr=str(error),
                             elapsed_seconds=round(time.monotonic() - started, 3))


Runner = Callable[[list[str], float], CommandResult]


def inspect_host(timeout: float, runner: Runner = run_command) -> dict:
    system = platform.system()
    raw_arch = platform.machine()
    architecture = {"amd64": "x86_64", "x64": "x86_64", "aarch64": "arm64"}.get(raw_arch.lower(), raw_arch.lower())
    total = available = None
    memory_source = None
    memory_error = None
    try:
        if system == "Windows":
            class MemoryStatus(ctypes.Structure):
                _fields_ = [("length", ctypes.c_ulong), ("load", ctypes.c_ulong)] + [
                    (name, ctypes.c_ulonglong) for name in
                    ("total_phys", "avail_phys", "total_page", "avail_page", "total_virtual", "avail_virtual", "extended")]
            data = MemoryStatus()
            data.length = ctypes.sizeof(data)
            kernel = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel.GlobalMemoryStatusEx.argtypes = [ctypes.POINTER(MemoryStatus)]
            kernel.GlobalMemoryStatusEx.restype = ctypes.c_int
            if not kernel.GlobalMemoryStatusEx(ctypes.byref(data)):
                raise OSError(ctypes.get_last_error(), "GlobalMemoryStatusEx failed")
            total, available, memory_source = data.total_phys, data.avail_phys, "GlobalMemoryStatusEx"
        elif system == "Linux":
            values = {}
            for line in Path("/proc/meminfo").read_text(encoding="ascii").splitlines():
                match = re.fullmatch(r"(MemTotal|MemAvailable):\s+(\d+)\s+kB", line)
                if match:
                    values[match[1]] = int(match[2]) * 1024
            total, available, memory_source = values.get("MemTotal"), values.get("MemAvailable"), "/proc/meminfo"
        elif system == "Darwin":
            probe = runner(["/usr/sbin/sysctl", "-n", "hw.memsize"], timeout)
            if probe.status == "COMPLETED" and probe.returncode == 0:
                total, memory_source = int(probe.stdout.strip()), "sysctl hw.memsize"
            else:
                memory_error = "Memory probe failed or timed out."
    except (OSError, ValueError, AttributeError) as error:
        memory_error = str(error)
    result = {
        "os": system, "os_release": platform.release(), "architecture": architecture,
        "architecture_reported": raw_arch, "python_version": platform.python_version(),
        "logical_cpu_count": os.cpu_count(),
        "memory": {"total_bytes": total, "available_bytes": available, "source": memory_source,
                   "status": "OBSERVED" if total else UNKNOWN, "error": memory_error,
                   "note": "Host-reported memory; container/VM limits and emulator capacity are not validated."},
    }
    if system == "Linux":
        result["kvm"] = {"device_exists": Path("/dev/kvm").exists(),
                         "read_write_access": os.access("/dev/kvm", os.R_OK | os.W_OK),
                         "note": "Supplementary observation; emulator -accel-check is reported separately."}
    return result


def find_sdk(explicit: str | None, environ: Mapping[str, str]) -> dict:
    candidates: list[tuple[str, str]] = []
    if explicit:
        candidates.append((explicit, "--sdk"))
    else:
        for name in ("ANDROID_SDK_ROOT", "ANDROID_HOME"):
            if environ.get(name):
                candidates.append((environ[name], name))
        home = Path.home()
        if environ.get("LOCALAPPDATA"):
            candidates.append((str(Path(environ["LOCALAPPDATA"]) / "Android" / "Sdk"), "default location"))
        candidates += [(str(home / suffix), "default location") for suffix in
                       ("AppData/Local/Android/Sdk", "Library/Android/sdk", "Android/Sdk", "Android/sdk")]
    unrecognized = None
    for value, source in candidates:
        path = Path(value).expanduser().absolute()
        if path.is_dir():
            recognized = any((path / item).is_dir() for item in ("platform-tools", "emulator", "platforms", "cmdline-tools", "build-tools"))
            candidate = {"status": READY if recognized else NEEDS_SETUP, "path": str(path), "source": source,
                         "reason": "SDK directory found." if recognized else "Directory exists but expected SDK subdirectories were not found."}
            if recognized or explicit:
                return candidate
            if unrecognized is None:
                unrecognized = candidate
        if explicit:
            return {"status": NEEDS_SETUP, "path": str(path), "source": source, "reason": "Specified SDK directory does not exist."}
    return unrecognized or {"status": NEEDS_SETUP, "path": None, "source": None, "reason": "Android SDK was not found; pass --sdk or configure ANDROID_SDK_ROOT."}


def find_tool(name: str, explicit: str | None, sdk: dict, environ: Mapping[str, str]) -> dict:
    candidates: list[tuple[str, str]] = []
    executable = name + (".exe" if os.name == "nt" else "")
    if explicit:
        resolved = shutil.which(explicit, path=environ.get("PATH", ""))
        candidates.append((resolved or explicit, "--" + name))
    else:
        if sdk.get("path"):
            directory = "platform-tools" if name == "adb" else "emulator"
            candidates.append((str(Path(sdk["path"]) / directory / executable), "SDK"))
        resolved = shutil.which(executable, path=environ.get("PATH", ""))
        if resolved:
            candidates.append((resolved, "PATH"))
    for value, source in candidates:
        path = Path(value).expanduser().absolute()
        if path.suffix.lower() in {".bat", ".cmd"}:
            return {"status": NEEDS_SETUP, "path": None, "source": source, "reason": "Select the actual executable, not a .bat/.cmd wrapper."}
        if path.is_file() and (os.name == "nt" or os.access(path, os.X_OK)):
            return {"status": "FOUND", "path": str(path), "source": source}
        if explicit:
            break
    return {"status": NEEDS_SETUP, "path": None, "source": None, "reason": name + " executable was not found or is not executable."}


def inspect_tool(name: str, found: dict, timeout: float, runner: Runner) -> dict:
    result = dict(found)
    if not found.get("path"):
        return result
    probe = runner([found["path"], "version" if name == "adb" else "-version"], timeout)
    result["version_probe"] = asdict(probe)
    expected = "android debug bridge version" if name == "adb" else "android emulator version"
    output = (probe.stdout + "\n" + probe.stderr).lower()
    result["status"] = READY if probe.status == "COMPLETED" and probe.returncode == 0 and expected in output else UNKNOWN
    if result["status"] != READY:
        result["reason"] = "Version probe failed, timed out, or returned unrecognized output."
    return result


def inspect_acceleration(emulator: dict, timeout: float, runner: Runner) -> dict:
    if emulator["status"] != READY:
        return {"status": emulator["status"], "reason": "A working emulator executable is required for this probe."}
    probe = runner([emulator["path"], "-accel-check"], timeout)
    match = re.search(r"(?im)^\s*accel\s*:\s*(-?\d+)\b", probe.stdout + "\n" + probe.stderr)
    if probe.status != "COMPLETED":
        status = UNKNOWN
    elif probe.returncode != 0 or (match and int(match[1]) != 0):
        status = NEEDS_SETUP
    elif match and int(match[1]) == 0:
        status = READY
    else:
        status = UNKNOWN
    return {"status": status, "probe": asdict(probe),
            "reason": "This checks host acceleration only; no AVD image was inspected or booted."}


def check_zip_directory_bound(path: Path) -> None:
    """Check ZIP end metadata before zipfile loads the central directory into memory."""
    with path.open("rb") as handle:
        handle.seek(0, os.SEEK_END)
        size = handle.tell()
        # Include a possible 20-byte ZIP64 locator before the largest EOCD.
        handle.seek(max(0, size - 65577))
        tail = handle.read(65577)
    position = tail.rfind(b"PK\x05\x06")
    if position < 0 or position + 22 > len(tail):
        raise ValueError("A supported ZIP end record was not found.")
    fields = struct.unpack_from("<4s4H2LH", tail, position)
    if position + 22 + fields[7] != len(tail):
        raise ValueError("ZIP end record is incomplete, ambiguous, or has unsupported trailing data.")
    if fields[1] or fields[2] or fields[3] != fields[4]:
        raise ValueError("Multi-disk ZIP is not supported.")
    locator = position >= 20 and tail[position - 20:position - 16] == b"PK\x06\x07"
    if locator or fields[4] == 0xFFFF or fields[5] == 0xFFFFFFFF or fields[6] == 0xFFFFFFFF:
        raise ValueError("ZIP64 metadata is not supported by this small preflight.")
    if fields[5] > MAX_CENTRAL_DIRECTORY:
        raise ValueError("ZIP central directory exceeds the 64 MiB inspection limit.")


def inspect_apk(value: str | None) -> dict:
    result = {"status": "NOT_PROVIDED", "path": None, "native_abis": [], "native_library_count": 0,
              "inspection": "ZIP central-directory metadata only; no extraction, installation, ELF/alignment/signature check, or execution.",
              "runtime_abi_compatibility": "NOT_VERIFIED", "compatibility_16kb": "NOT_VERIFIED"}
    if not value:
        return result
    path = Path(value).expanduser().absolute()
    result["path"] = str(path)
    try:
        if not path.is_file():
            raise ValueError("APK file does not exist or is not a regular file.")
        result["size_bytes"] = path.stat().st_size
        check_zip_directory_bound(path)
        with zipfile.ZipFile(path) as archive:
            entries = archive.infolist()
            result["entry_count"] = len(entries)
            result["has_android_manifest_entry"] = any(item.filename == "AndroidManifest.xml" for item in entries)
            abis = []
            for item in entries:
                match = re.fullmatch(r"lib/([A-Za-z0-9_-]+)/[^/]+\.so", item.filename)
                if match and not item.is_dir():
                    abis.append(match[1])
            result["native_abis"] = sorted(set(abis))
            result["native_library_count"] = len(abis)
            result["unrecognized_native_abis"] = sorted(set(abis) - KNOWN_ABIS)
        if not result["has_android_manifest_entry"]:
            raise ValueError("ZIP has no AndroidManifest.xml entry; it is not recognized as an APK.")
        result["status"] = "METADATA_READ"
        if not abis:
            result["note"] = "No standard lib/<abi>/*.so entries found. This does not establish ABI independence; split/dynamic modules were not inspected."
    except (OSError, ValueError, zipfile.BadZipFile, NotImplementedError) as error:
        result["status"] = NEEDS_SETUP
        result["reason"] = str(error)
    return result


def inspect_device(adb: dict, serial: str, apk: dict, timeout: float, runner: Runner = run_command) -> dict:
    result = {"serial": serial, "status": UNKNOWN, "state": None, "abis": [], "android_release": None,
              "android_api_level": None, "page_size_bytes": None, "page_size_16kb_observed": None,
              "apk_abi_metadata_match": "UNKNOWN", "matching_abis": [], "probes": {},
              "application_test": "NOT_RUN", "compatibility_16kb": "NOT_VERIFIED"}
    if adb["status"] != READY:
        result.update(status=adb["status"], reason="A working adb executable is required to query the selected device.")
        return result
    prefix = [adb["path"], "-s", serial]
    state = runner(prefix + ["get-state"], timeout)
    result["probes"]["state"] = asdict(state)
    result["state"] = state.stdout.strip() or None
    if state.status != "COMPLETED":
        result["reason"] = "Device state query failed or timed out; device readiness is unknown."
        return result
    if state.returncode != 0 or result["state"] != "device":
        result.update(status=NEEDS_SETUP, reason="Selected device is not connected, authorized, and online. No device-property queries were attempted.")
        return result
    fields = {
        "abis": ["shell", "getprop", "ro.product.cpu.abilist"],
        "android_release": ["shell", "getprop", "ro.build.version.release"],
        "android_api_level": ["shell", "getprop", "ro.build.version.sdk"],
        "page_size_bytes": ["shell", "getconf", "PAGE_SIZE"],
    }
    for key, arguments in fields.items():
        probe = runner(prefix + arguments, timeout)
        result["probes"][key] = asdict(probe)
        if probe.status != "COMPLETED" or probe.returncode != 0:
            continue
        value = probe.stdout.strip()
        if key == "abis":
            result[key] = list(dict.fromkeys(item.strip() for item in value.split(",") if item.strip()))
        elif key in {"android_api_level", "page_size_bytes"}:
            result[key] = int(value) if value.isdigit() and int(value) > 0 else None
        else:
            result[key] = value or None
    if not result["abis"]:
        probe = runner(prefix + ["shell", "getprop", "ro.product.cpu.abi"], timeout)
        result["probes"]["abi_fallback"] = asdict(probe)
        if probe.status == "COMPLETED" and probe.returncode == 0 and probe.stdout.strip():
            result["abis"] = [probe.stdout.strip()]
    if result["page_size_bytes"] is not None:
        result["page_size_16kb_observed"] = result["page_size_bytes"] == 16384
    if apk["status"] == "METADATA_READ" and apk["native_abis"] and result["abis"]:
        result["matching_abis"] = sorted(set(apk["native_abis"]) & set(result["abis"]))
        result["apk_abi_metadata_match"] = "MATCH" if result["matching_abis"] else "NO_MATCH"
    complete = all(result[key] for key in fields)
    result["status"] = READY if complete else UNKNOWN
    result["reason"] = ("Requested device properties were observed; no application was run."
                        if complete else "One or more device properties could not be established.")
    return result


def make_report(args: argparse.Namespace, environ: Mapping[str, str] | None = None,
                runner: Runner = run_command) -> dict:
    environ = os.environ if environ is None else environ
    sdk = find_sdk(args.sdk, environ)
    adb = inspect_tool("adb", find_tool("adb", args.adb, sdk, environ), args.timeout, runner)
    emulator = inspect_tool("emulator", find_tool("emulator", args.emulator, sdk, environ), args.timeout, runner)
    acceleration = inspect_acceleration(emulator, args.timeout, runner)
    apk = inspect_apk(args.apk)
    devices = [inspect_device(adb, serial, apk, args.timeout, runner) for serial in dict.fromkeys(args.serial)]
    emulator_checks = [sdk["status"], adb["status"], emulator["status"], acceleration["status"]]
    emulator_status = NEEDS_SETUP if NEEDS_SETUP in emulator_checks else (READY if all(x == READY for x in emulator_checks) else UNKNOWN)
    if devices:
        statuses = [device["status"] for device in devices]
        if apk["status"] == NEEDS_SETUP or any(device["apk_abi_metadata_match"] == "NO_MATCH" for device in devices):
            statuses.append(NEEDS_SETUP)
        status = NEEDS_SETUP if NEEDS_SETUP in statuses else (READY if all(x == READY for x in statuses) else UNKNOWN)
        scope = "explicitly_selected_devices"
        reason = "Only selected-device prerequisites and optional APK ABI metadata are assessed. Host emulator acceleration does not gate an attached device."
    else:
        status = NEEDS_SETUP if emulator_status == NEEDS_SETUP or apk["status"] == NEEDS_SETUP else UNKNOWN
        scope = "host_only_no_device_selected"
        reason = "No --serial was supplied. No connected device, AVD image, running ABI, or page size was checked."
    return {
        "schema_version": 1, "generated_at_utc": datetime.now(timezone.utc).isoformat(),
        "environment": {"status": status, "scope": scope, "reason": reason,
                        "emulator_host_status": emulator_status, "avd_image_validation": "NOT_RUN"},
        "application_test": {"status": "NOT_RUN", "compatibility_16kb": "NOT_VERIFIED",
                             "reason": "No APK was installed or launched. Metadata matches and a 16384-byte device page size are not application test results."},
        "host": inspect_host(args.timeout, runner), "sdk": sdk, "tools": {"adb": adb, "emulator": emulator},
        "emulator_acceleration": acceleration, "apk": apk, "devices": devices,
        "safety": {
            "no_install_uninstall_data_clear_build_download_or_device_start": True,
            "app_account_and_session_data_accessed": False,
            "device_selection": "Only explicit --serial values are queried; adb devices is not called.",
            "adb_server_note": "Normal adb queries may start the host-side adb server. The script does not start devices or stop an existing server.",
        },
    }


def positive_timeout(value: str) -> float:
    number = float(value)
    if not 0.05 <= number <= 120:
        raise argparse.ArgumentTypeError("--timeout must be between 0.05 and 120 seconds per command")
    return number


def parser() -> argparse.ArgumentParser:
    result = argparse.ArgumentParser(description=__doc__)
    result.add_argument("--sdk", help="Android SDK directory (optional auto-discovery otherwise).")
    result.add_argument("--adb", help="Actual adb executable; .bat/.cmd wrappers are rejected.")
    result.add_argument("--emulator", help="Actual Android emulator executable.")
    result.add_argument("--apk", help="Existing APK to inspect as ZIP metadata; never installed.")
    result.add_argument("--serial", action="append", default=[], help="Explicit already-running/connected device; repeat for multiple devices.")
    result.add_argument("--output", help="New JSON report path; its parent must exist. Existing paths are never overwritten.")
    result.add_argument("--timeout", type=positive_timeout, default=10.0, help="Timeout per external command, in seconds (default: 10).")
    return result


def main(argv: list[str] | None = None) -> int:
    arguments = parser().parse_args(argv)
    if any(not serial.strip() or any(char in serial for char in "\x00\r\n") for serial in arguments.serial):
        parser().error("--serial must be nonempty and contain no NUL or newline")
    output = None
    if arguments.output:
        try:
            # Exclusive creation also rejects existing and dangling symlinks.
            output = Path(arguments.output).expanduser().open("x", encoding="utf-8", newline="\n")
        except OSError as error:
            print("Report was not written; output path must be new and its parent must exist: " + str(error), file=sys.stderr)
            return 4
    try:
        report = make_report(arguments)
        encoded = json.dumps(report, indent=2, ensure_ascii=True) + "\n"
        if output is not None:
            output.write(encoded)
            output.flush()
        else:
            sys.stdout.write(encoded)
    except OSError as error:
        print("Preflight/report error: " + str(error), file=sys.stderr)
        return 4
    finally:
        if output is not None:
            output.close()
    return {READY: 0, NEEDS_SETUP: 2, UNKNOWN: 3}[report["environment"]["status"]]


if __name__ == "__main__":
    raise SystemExit(main())
