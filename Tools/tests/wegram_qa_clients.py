"""Private, explicitly selected QA devices. No discovery, login or emulator-lane changes."""

from hashlib import sha256
from pathlib import Path
import re
import subprocess
import sys
from tempfile import TemporaryDirectory

sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "release"))
import android_emulator_smoke as smoke
from release_common import ABI, PACKAGE, SHA256, SIGNER, sha256 as file_sha256


class Client:
    def __init__(self, adb: Path, port: int, serial: str):
        if type(port) is not int or port not in (5037, 15037):
            raise smoke.Failed("Use the local or existing forwarded ADB server.")
        if not isinstance(serial, str) or not re.fullmatch(r"[A-Za-z0-9_\[][\w.:\[\]-]{0,254}", serial, re.ASCII):
            raise smoke.Failed("An explicit device serial is required.")
        self._adb = (adb, "-H", "127.0.0.1", "-P", str(port), "-s", serial)
        self.identity = frozenset()

    def call(self, *args, **kwargs):
        if not args or args[0] not in ("get-state", "shell", "exec-out", "pull", "install"):
            raise smoke.Failed("Unsupported QA device operation.")
        try:
            return smoke.run(*self._adb, *args, **kwargs)
        except (OSError, subprocess.SubprocessError, smoke.Failed):
            # ADB errors can include the serial, shell arguments or screen contents.
            raise smoke.Unavailable("The selected device did not complete the ADB request.") from None

    def text(self, *args, **kwargs):
        return smoke.output(self.call(*args, **kwargs))

    def _check_target(self):
        if (self.text("get-state") != "device" or self.text("shell", "getprop", "sys.boot_completed") != "1"
                or self.text("shell", "am", "get-current-user") != "0"):
            raise smoke.Unavailable("An authorized, booted device with owner user 0 active is required.")
        # Compare both signals when possible. A USB serial and a TCP endpoint
        # can refer to the same phone. Never serialize these values in evidence.
        ids = set()
        serial = self.text("shell", "getprop", "ro.serialno")
        if re.fullmatch(r"[A-Za-z0-9_.-]{4,128}", serial) and serial.lower() not in (
                "unknown", "none", "null", "0123456789abcdef", "1234567890abcdef") and serial.strip("0"):
            ids.add(sha256(("serial:" + serial).encode()).digest())
        boot = self.call("shell", "cat", "/proc/sys/kernel/random/boot_id", check=False)
        uuid = smoke.output(boot).lower()
        if not boot.returncode and re.fullmatch(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}", uuid) and uuid.strip("0-"):
            ids.add(sha256(("boot:" + uuid).encode()).digest())
        if not ids or self.identity and self.identity != ids:
            raise smoke.Unavailable("The device identity is unavailable or changed.")
        self.identity = frozenset(ids)

    def probe(self):
        self._check_target()

        def prop(name):
            return self.text("shell", "getprop", name)

        def compat(name):
            value = prop(name)
            return value if value in ("", "true", "false", "fatal", "0", "1") else "unknown"

        abi, arch = prop("ro.product.cpu.abi"), self.text("shell", "uname", "-m")
        abis = prop("ro.product.cpu.abilist").split(",")
        if abi != ABI or arch != smoke.NATIVE_ARCH[ABI] or ABI not in abis:
            raise smoke.Unavailable("Native ARM64 hardware and userspace are required.")
        api = prop("ro.build.version.sdk")
        page = self.text("shell", "getconf", "PAGE_SIZE")
        if not re.fullmatch(r"[1-9][0-9]{1,2}", api) or page not in ("4096", "16384"):
            raise smoke.Unavailable("Could not verify Android API or kernel page size.")
        return {"primaryAbi": abi, "kernelArch": arch, "api": api, "pageSize": int(page),
                "supportedAbis": [name for name in abis if name in smoke.NATIVE_ARCH],
                "linkerPageCompat": compat("bionic.linker.16kb.app_compat.enabled"),
                "packageManagerPageCompatDisabled": compat("pm.16kb.app_compat.disabled")}

    def _installed(self):
        # Include retained/uninstalled packages. If one is found but is not
        # accessible to user 0, do not treat this as a clean install.
        listed = self.text("shell", "pm", "list", "packages", "-u", "--user", "0", PACKAGE).splitlines()
        if any(not re.fullmatch(r"package:[A-Za-z0-9_.]+", line) for line in listed):
            raise smoke.Failed("Package manager returned an invalid package list.")
        result = self.call("shell", "pm", "path", "--user", "0", PACKAGE, check=False)
        if "package:" + PACKAGE not in listed:
            # A failed or truncated list must never turn a replacement into
            # a first install. An absent package has no paths or diagnostics.
            if result.returncode not in (0, 1) or result.stdout.strip() or result.stderr.strip():
                raise smoke.Failed("Could not confirm that Wegram is absent.")
            return None
        path = smoke.output(result)
        match = re.fullmatch(r"package:(/data/app/(?:~~[\w+=-]+/)?" + re.escape(PACKAGE)
                             + r"-[\w+=-]+/base\.apk)", path, re.ASCII)
        if result.returncode or not match:
            raise smoke.Failed("Cannot verify a single installed Wegram base APK.")
        base = match[1]
        dump = self.text("shell", "dumpsys", "package", PACKAGE)
        versions = re.findall(r"(?m)^[ \t]*versionCode=(\d+)\b", dump)
        runtime = smoke.installed_runtime(dump, PACKAGE)
        if len(versions) != 1 or int(versions[0]) <= 0 or runtime["processAbi"] != ABI:
            raise smoke.Failed("Installed version or native ARM64 process ABI could not be verified.")
        fields = self.text("shell", "sha256sum", base, timeout=120).split()
        if len(fields) != 2 or not SHA256.fullmatch(fields[0]) or fields[1] != base:
            raise smoke.Failed("Could not verify the installed APK digest.")
        return base, {"versionCode": int(versions[0]), "apkSha256": fields[0], **runtime}

    def _check_upgrade_signer(self, base, digest, build_tools, java, known_apks):
        try:
            with TemporaryDirectory(prefix="wegram-qa-") as folder:
                # Prefer the exact archived APK. A same-version filename is not proof.
                if known_apks:
                    local = next((p for p in known_apks if file_sha256(p) == digest), None)
                    if local is None:
                        raise smoke.Failed("Installed build does not match any supplied upgrade baseline.")
                else:
                    local = Path(folder) / "base.apk"
                    self.call("pull", base, local, timeout=180)
                if file_sha256(local) != digest:
                    raise smoke.Failed("Installed APK changed during inspection.")
                certs = smoke.output(smoke.run(java, "-jar", build_tools / "lib/apksigner.jar",
                                              "verify", "--print-certs", local, timeout=90))
                if (re.findall(r"(?im)^Signer #\d+ certificate SHA-256 digest:\s*([a-f0-9]{64})\s*$", certs) != [SIGNER]
                        or file_sha256(local) != digest):
                    raise smoke.Failed("Unexpected APK signer.")
        except (OSError, subprocess.SubprocessError, smoke.Failed):
            raise smoke.Failed("Installed APK signature could not be verified. Upgrade refused.") from None

    def prepare(self, apk: Path, info: dict, build_tools: Path, java: Path, *, install: bool, known_apks=()):
        """Use inspect_apk facts from the caller. Read-only unless install is explicitly true."""
        if (type(install) is not bool or info.get("packageName") != PACKAGE or info.get("abi") != ABI
                or info.get("signingCertificateSha256") != SIGNER or info.get("buildType") != "release"
                or info.get("diagnosticEnabled") is not False or type(info.get("versionCode")) is not int
                or info["versionCode"] <= 0 or type(info.get("minSdk")) is not int):
            raise smoke.Failed("Expected an inspected, signed ARM64 website release.")
        target = info["versionCode"]
        digest = info.get("apkSha256")
        self._check_file(apk, digest)
        facts = self.probe()
        if int(facts["api"]) < info["minSdk"]:
            raise smoke.Unavailable("Android API is below the candidate minimum.")
        current = self._installed()
        status = "VERIFIED"
        if current is None:
            status = "INSTALLED"
        else:
            base, installed = current
            if installed["versionCode"] > target:
                raise smoke.Failed("Downgrade refused.")
            if installed["versionCode"] < target:
                status = "UPGRADED"
            elif installed["apkSha256"] != digest:
                raise smoke.Failed("Same version, different APK bytes. Replacement refused.")

        if status != "VERIFIED":
            if not install:
                raise smoke.Unavailable("The exact candidate is not installed. Verification is read-only.")
            if current:
                self._check_upgrade_signer(base, installed["apkSha256"], build_tools, java, known_apks)
            self._check_target()
            if self._installed() != current:
                raise smoke.Failed("Installed package changed during preparation.")
            self._check_file(apk, digest)
            args = ["install", "--no-streaming", "--user", "0"]
            if current:
                args.append("-r")
            if "Success" not in self.text(*args, apk, timeout=600).splitlines():
                raise smoke.Failed("Android did not confirm installation.")
            self._check_target()
            current = self._installed()

        # Exact byte equality also binds the installed copy to the certificate
        # verified by inspect_apk. Never pull a same-version APK or app data.
        if not current or current[1]["versionCode"] != target or current[1]["apkSha256"] != digest:
            raise smoke.Failed("The installed APK does not match the signed candidate.")
        if install:
            self._check_target()
            try:
                smoke.Emulator.launch(self, PACKAGE)
            except smoke.Failed:
                raise smoke.Failed("Could not confirm Wegram launch.") from None
        return {"status": status, **current[1], "launched": install}

    @staticmethod
    def _check_file(apk, digest):
        try:
            if file_sha256(apk) != digest:
                raise smoke.Failed("Candidate bytes changed after inspection.")
        except OSError:
            raise smoke.Failed("Cannot read the inspected APK.") from None
