#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Check Test DC and host-fixture isolation offline. Does not connect, build or install."""

import argparse
from dataclasses import dataclass, field
from pathlib import Path, PurePosixPath
import re
import subprocess
import sys
import tempfile
from xml.etree import ElementTree
from zipfile import BadZipFile, ZipFile


ROOT = Path(__file__).resolve().parents[2]
APP = "app.wegram.android"
TEST_APP = APP + ".testdc.beta"
ANDROID = "{http://schemas.android.com/apk/res/android}"
DEX_NAME = re.compile(r"classes(?:[0-9]+)?\.dex\Z")
HOST_NAMES = (
    "ProtectionScanTest", "ProtectionStoreHarness", "WegramNewsFollowingAlbumFixture",
    "OutgoingProofFixture", "DeletedDialogCleanupFixture",
)
RELEASE_MARKERS = (
    *HOST_NAMES, "Landroidx/test/runner/AndroidJUnitRunner;", "Landroidx/test/core/app/InstrumentationActivityInvoker;",
    "app.wegram.android.DEVELOPER_TOOLS", "com.google.android.voicesearch.SEND_MESSAGE_TO_CONTACTS",
    "app.wegram.android.TEST_DC_ONLY", "WEGRAM_TEST_DC_ONLY_V1",
    "wegram_test_dc_api.json", "loadPrivateTestDcApi",
)
NATIVE_SWITCH = b"native_switchBackend\x00"
PRODUCTION_GUARD = b"WEGRAM_PRODUCTION_BACKEND_ONLY_V1\x00"
TEST_DC_GUARD = b"WEGRAM_TEST_DC_ONLY_V1\x00"
DEX_METHOD = re.compile(rb"\|\[[0-9a-f]+\]\s+(\S+)")
SWITCH_TARGET = re.compile(
    rb"\binvoke-[a-z/-]+\s+.*?,\s+Lorg/telegram/tgnet/ConnectionsManager;\."
    rb"(native_switchBackend:\(IZ\)V|switchBackend:\(Z\)V)\b"
)
SWITCH_LITERAL = re.compile(rb'\bconst-string(?:/jumbo)?\s+[^,]+,\s+"(?:native_switchBackend|switchBackend)"')
FALSE = {"false", "0", "0x0", "(type 0x12)0x0"}
TRUE = {"true", "1", "0x1", "(type 0x12)0x1", "(type 0x12)0xffffffff"}


def require(condition, failure):
    if not condition:
        raise ValueError(failure)


def check_source():
    app_gradle = (ROOT / "TMessagesProj_App/build.gradle").read_text(encoding="utf-8")
    library_gradle = (ROOT / "TMessagesProj/build.gradle").read_text(encoding="utf-8")
    java = ROOT / "TMessagesProj/src/main/java/org/telegram"
    login = (java / "ui/LoginActivity.java").read_text(encoding="utf-8")
    profile = (java / "ui/ProfileActivity.java").read_text(encoding="utf-8")
    flags = (java / "messenger/BuildVars.java").read_text(encoding="utf-8")

    require(not re.search(r"(?i)Tools[/\\]+tests|project\(['\"]:TMessagesProj_AppTests", app_gradle + library_gradle),
            "Product Gradle refers to a host fixture directory or test app module")
    require("if (wegramDev || hasDevelopmentConfig || injectedTestOnly)" in app_gradle
            and "if (wegramOfficialRelease || wegramPlayRelease || wegramWebsiteApkMatrix)" in app_gradle,
            "Explicit official/Play developer-input guard changed; review release build flags")
    require(re.search(r"WEGRAM_PUBLIC_BETA['\"].*?wegramPublicBeta.*?wegramOfficialRelease.*?wegramPlayRelease",
                      library_gradle, re.S),
            "Main-module public-build gate should include website, official, and Play flags")
    require("final boolean allowTestBackend = !BuildConfig.WEGRAM_PUBLIC_BETA" in login
            and "if (allowTestBackend && activityMode == MODE_LOGIN)" in login,
            "Login test-backend UI no longer matches the audited public-build guard")
    require(re.search(r"if\s*\(BuildVars\.DEBUG_VERSION\)\s*\{\s*switchBackendRow\s*=\s*rowCount\+\+", profile)
            and "DEBUG_VERSION = !BuildConfig.WEGRAM_PUBLIC_BETA && BuildConfig.DEBUG_VERSION" in flags,
            "Profile test-backend UI no longer matches the audited debug-build guard")
    developer = re.search(r"create\('wegramDev'\)\s*\{([^{}]+)\}", app_gradle)
    require("if (wegramDev && !wegramPublicBeta)" in app_gradle and developer
            and 'applicationIdSuffix ".beta"' in developer[1]
            and "signingConfig signingConfigs.release" in developer[1],
            "Developer variant channel gating changed; re-audit package identity before installing")

    website_manifest = (ROOT / "TMessagesProj_App/src/websiteRelease/AndroidManifest.xml").read_text(encoding="utf-8")
    play_manifest = (ROOT / "TMessagesProj_App/src/playRelease/AndroidManifest.xml").read_text(encoding="utf-8")
    require('src/websiteRelease/AndroidManifest.xml' in app_gradle
            and 'android.intent.action.INSTALL_PACKAGE' in website_manifest
            and 'application/vnd.android.package-archive' in website_manifest
            and 'android.intent.action.INSTALL_PACKAGE' not in play_manifest,
            "Installer discovery must be scoped to website builds")
    for config in (ROOT / "TMessagesProj/config/release").glob("AndroidManifest*.xml"):
        manifest = config.read_text(encoding="utf-8")
        require('android:name="com.google.android.maps.v2.API_KEY" android:value="${wegramMapsKey}"' in manifest,
                f"Missing channel-configured Maps key in {config.name}")
        require(re.search(r'android:name="org\.telegram\.messenger\.GcmPushListenerService"\s+android:exported="false"', manifest),
                f"Push service export changed in {config.name}")

    # Test sources should stay under Tools/tests or the separately built test app.
    for app in ("TMessagesProj", "TMessagesProj_App"):
        for tree in ("src/main", "src/release", "src/directDistribution", "src/playDistribution"):
            source = ROOT / app / tree
            if source.is_dir():
                for name in HOST_NAMES:
                    require(not any(source.rglob(name + ".*")), f"Host fixture {name} in {app}/{tree}")
    print("PASS [source] public login/profile UI guards, release flags, separate host fixture paths")
    print("BLOCKED [existing wegramDev] shares the public Beta package/signer and disables Test Backend UI")


def read_apk_manifest(apk, aapt2):
    result = subprocess.run([str(aapt2.resolve()), "dump", "xmltree", "--file", "AndroidManifest.xml", str(apk.resolve())],
                            capture_output=True, text=True, encoding="utf-8", errors="replace", check=True, timeout=30)
    nodes = []
    for line in result.stdout.replace("http://schemas.android.com/apk/res/android:", "android:").splitlines():
        element = re.match(r"\s*E:\s+([^\s(]+)", line)
        if element:
            nodes.append((element[1], {}))
            continue
        attr = re.match(r"\s*A:\s+([^=(\s]+)(?:\([^)]*\))?=(.*)$", line)
        if attr and nodes:
            value = re.match(r'"([^"]*)"', attr[2])
            nodes[-1][1][attr[1]] = value[1] if value else attr[2].strip()
    return nodes


def read_merged_manifest(path):
    return [(node.tag, {key.replace(ANDROID, "android:"): value for key, value in node.attrib.items()})
            for node in ElementTree.parse(path).getroot().iter()]


def manifest_identity(nodes):
    roots = [attrs for element, attrs in nodes if element == "manifest"]
    apps = [attrs for element, attrs in nodes if element == "application"]
    require(len(roots) == len(apps) == 1, "Expected one manifest and one application")
    return roots[0].get("package"), apps[0]


def check_release_manifest(nodes, extra_markers):
    package, application = manifest_identity(nodes)
    require(package in {APP, APP + ".beta"}, f"Unexpected release app ID {package!r}")
    for flag in ("debuggable", "testOnly", "jniDebuggable"):
        require(application.get("android:" + flag, "false").lower() in FALSE, f"Public manifest enables {flag}")
    for tag, attrs in nodes:
        require(tag != "instrumentation", "Public manifest includes instrumentation")
        name = attrs.get("android:name", "")
        require(not any(marker in name for marker in (*RELEASE_MARKERS, *extra_markers))
                and "AndroidJUnitRunner" not in name,
                "Public manifest includes a test/developer component")
    return package


@dataclass
class NativeAudit:
    switch_locations: list[str] = field(default_factory=list)
    libraries: list[str] = field(default_factory=list)
    missing_guard: list[str] = field(default_factory=list)


def check_archive(apk, *, release, extra_markers):
    audit = NativeAudit()
    dex_files = 0
    markers = tuple(marker.encode("utf-8") for marker in (*RELEASE_MARKERS, *extra_markers))
    with ZipFile(apk) as archive:
        entries = archive.infolist()
        require(len({entry.filename for entry in entries}) == len(entries), "Duplicate APK archive entries")
        for entry in entries:
            path = entry.filename
            if release:
                parts = PurePosixPath(path).parts
                require(not any(part.lower() in {"tools", "androidtest", "testfixtures"} for part in parts)
                        and not any(marker in path for marker in (*HOST_NAMES, *extra_markers)),
                        f"Test fixture path in public APK: {path}")
            is_dex = DEX_NAME.fullmatch(path) is not None
            is_tgnet = path.startswith("lib/") and re.fullmatch(r"libtmessages(?:\.\d+)?\.so",
                                                              PurePosixPath(path).name) is not None
            is_data = path.startswith(("assets/", "res/raw")) and not entry.is_dir()
            if is_dex or is_tgnet or (release and is_data):
                data = archive.read(entry)
                if release:
                    for marker in markers:
                        require(marker not in data, f"Test/developer marker {marker.decode()} in {path}")
                if (is_dex or is_tgnet) and NATIVE_SWITCH in data:
                    audit.switch_locations.append(path)
                if is_tgnet:
                    audit.libraries.append(path)
                    guard = PRODUCTION_GUARD if release else TEST_DC_GUARD
                    if guard not in data:
                        audit.missing_guard.append(path)
            dex_files += is_dex
    require(dex_files > 0, "APK contains no DEX")
    require(audit.libraries, "APK contains no Telegram native library")
    return audit


def inspect_switch_calls(apk, dexdump):
    """Report actual switch instructions separately from native declarations and name literals."""
    calls = []
    literals = []
    with ZipFile(apk) as archive, tempfile.TemporaryDirectory(prefix="wegram-test-dc-dex-") as folder:
        for name in archive.namelist():
            if not DEX_NAME.fullmatch(name):
                continue
            path = Path(folder) / name
            path.write_bytes(archive.read(name))
            method = b""
            error_path = Path(folder) / "dexdump.stderr"
            with error_path.open("wb") as stderr, subprocess.Popen(
                [str(dexdump.resolve()), "-d", "-n", str(path)], stdout=subprocess.PIPE, stderr=stderr,
            ) as process:
                for line in process.stdout:
                    if b"|[" in line and (header := DEX_METHOD.search(line)):
                        method = header[1]
                    if b"switchBackend" not in line:
                        continue
                    if target := SWITCH_TARGET.search(line):
                        calls.append((name, method.decode(errors="replace"), target[1].decode()))
                    elif SWITCH_LITERAL.search(line):
                        literals.append((name, method.decode(errors="replace")))
                status = process.wait()
            require(status == 0, f"dexdump failed for {name}: {error_path.read_text(encoding='utf-8', errors='replace')[:600]}")
            path.unlink()
    print(f"INFO [release DEX] {len(calls)} switch invoke instructions; {len(literals)} exact switch-name load instructions")
    for dex, method, target in calls:
        print(f"INFO [release DEX] {dex} {method} calls {target}")
    for dex, method in literals:
        print(f"INFO [release DEX] {dex} {method} loads a switch-name literal")
    print("PARTIAL [release DEX] instructions alone cannot establish UI, component, or stored-state reachability")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--aapt2", type=Path, help="Android SDK aapt2, required for APK checks")
    parser.add_argument("--dexdump", type=Path, help="Optional SDK dexdump for release switch instructions")
    parser.add_argument("--dev-apk", type=Path, help="Optional already-built disposable Test DC APK")
    parser.add_argument("--release-apk", type=Path, help="Optional already-built signed public APK")
    parser.add_argument("--release-manifest", type=Path, help="Optional decoded/merged release manifest XML")
    parser.add_argument("--fixture-marker", action="append", default=[], help="Additional known test marker to reject from a release APK")
    parser.add_argument("--source-only", action="store_true", help="Run only the source guard checks")
    parser.add_argument("--strict-native", action="store_true",
                        help="Require the production initialization guard marker in every shipped Telegram library")
    args = parser.parse_args()
    if args.source_only and (args.dev_apk or args.release_apk or args.release_manifest or args.strict_native or args.dexdump):
        parser.error("--source-only cannot be combined with artifact checks")
    if (args.dev_apk or args.release_apk) and not args.aapt2:
        parser.error("APK verification requires --aapt2")
    if args.strict_native and not args.release_apk:
        parser.error("--strict-native requires --release-apk")
    if args.dexdump and not args.release_apk:
        parser.error("--dexdump requires --release-apk")
    if any(not marker.strip() for marker in args.fixture_marker):
        parser.error("--fixture-marker must not be empty")

    try:
        check_source()
        if args.source_only:
            return 0
        if args.release_manifest:
            check_release_manifest(read_merged_manifest(args.release_manifest), args.fixture_marker)
            print("PASS [release manifest] supplied XML has no developer or instrumentation entry")
        if args.release_apk:
            package = check_release_manifest(read_apk_manifest(args.release_apk, args.aapt2), args.fixture_marker)
            native = check_archive(args.release_apk, release=True, extra_markers=args.fixture_marker)
            print(f"PASS [release APK] {package}, no checked test/developer manifest, DEX or asset markers")
            if args.dexdump:
                inspect_switch_calls(args.release_apk, args.dexdump)
            if native.switch_locations:
                print(f"INFO [native declarations] legacy switch symbol retained in {', '.join(native.switch_locations)}")
            if native.missing_guard:
                status = "FAIL" if args.strict_native else "PARTIAL"
                print(f"{status} [native isolation] production initialization guard missing in {', '.join(native.missing_guard)}")
            else:
                print("PASS [native artifact] production guard marker present in every shipped Telegram library")
                print("PARTIAL [native runtime] run stored production/Test DC state fixtures and candidate upgrade checks separately")
            if native.missing_guard and args.strict_native:
                return 1
        else:
            print("PARTIAL [release APK] no artifact supplied for DEX/native checks")
        if args.dev_apk:
            package, application = manifest_identity(read_apk_manifest(args.dev_apk, args.aapt2))
            require(package == TEST_APP, f"Test DC APK must use isolated {TEST_APP}, found {package!r}")
            require(application.get("android:debuggable", "false").lower() in TRUE, "Test DC APK must be debuggable")
            native = check_archive(args.dev_apk, release=False, extra_markers=())
            require(not native.missing_guard, "Missing forced Test DC guard marker in " + ", ".join(native.missing_guard))
            print(f"PASS [Test DC APK preflight] {package}, debug manifest and Test DC guard marker")
        else:
            print("PARTIAL [Test DC APK preflight] no isolated debug APK supplied")
        print("PARTIAL [device] Test DC mode, signing, login and message flows are outside this offline check")
        return 0
    except (ValueError, OSError, ElementTree.ParseError, subprocess.SubprocessError, BadZipFile) as error:
        print(f"FAIL [Test DC isolation] {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
