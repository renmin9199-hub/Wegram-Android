#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Prepare or build an isolated Telegram Test DC smoke APK."""

import argparse
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import subprocess
import sys
import time
from zipfile import BadZipFile, ZipFile

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from android_emulator_smoke import ADB_ENV, Emulator, Failed, NATIVE_ARCH, Unavailable
from telegram_test_dc_isolation_test import manifest_identity, read_apk_manifest


SOURCE = Path(__file__).resolve().parents[2]
APP_BASE = "app.wegram.android.testdc"
PACKAGE = APP_BASE + ".beta"
NATIVE_MARKER = "WEGRAM_TEST_DC_ONLY_V1"
MANIFEST_MARKER = "app.wegram.android.TEST_DC_ONLY"
API_FILENAME = "wegram_test_dc_api.json"
API_DIRECTORY = "no_backup"
PUBLIC_SIGNER = "6f8b2ec945507213ceb07e5f1adef81c53ed7cbe430f3fb4113e823a22ff86d3"
DEFAULT_ABI = "x86_64"
ELF_MACHINE = {"x86_64": 62, "arm64-v8a": 183}
FALSE = {"false", "0", "(type 0x12)0x0"}
TRUE = {"true", "1", "(type 0x12)0xffffffff", "(type 0x12)0x1"}
BUILD_FILES = (
    "build.gradle", "settings.gradle", "gradle.properties", "gradle/", "buildSrc/",
    "TMessagesProj/", "TMessagesProj_App/", "TMessagesProj_Modules/",
    "TMessagesProj_AppHuawei/build.gradle", "TMessagesProj_AppHockeyApp/build.gradle",
    "TMessagesProj_AppStandalone/build.gradle", "TMessagesProj_AppTests/build.gradle",
)
PRIVATE_NAME = re.compile(
    r"(?i)(?:local\.properties|wegram\.local\.properties|google-services\.json|agconnect-services\.json|"
    r"(?:wegram[_-]?)?(?:telegram|test[_-]?dc)[_-]?api(?:[_-]?config)?\.(?:json|properties)|"
    r"id_(?:rsa|ed25519)(?:\.pub)?|.*\.(?:jks|keystore|p12|pfx|pem|key|session|log|apk|aab))\Z"
)


def run(*command, **kwargs):
    return subprocess.run(command, check=True, **kwargs)


def need(condition, detail):
    if not condition:
        raise ValueError(detail)


def replace_once(path, old, new):
    source = path.read_text(encoding="utf-8")
    need(source.count(old) == 1, f"Staged source drifted at {path.name}; expected one matching anchor")
    path.write_text(source.replace(old, new), encoding="utf-8", newline="\n")


def native_path(path):
    if os.name != "nt":
        return path
    value = str(path)
    if value.startswith("\\\\"):
        return Path("\\\\?\\UNC\\" + value[2:])
    return Path("\\\\?\\" + value)


def stage_source(destination):
    files = subprocess.check_output(
        ["git", "ls-files", "-z", "--cached", "--others", "--exclude-standard", "--", *BUILD_FILES], cwd=SOURCE
    ).decode("utf-8")
    for name in sorted(set(files.split("\0")) - {""}):
        relative = PurePosixPath(name)
        need(not relative.is_absolute() and ".." not in relative.parts, "Unsafe build input path")
        if PRIVATE_NAME.fullmatch(relative.name) or relative.name == "libgsaverification-client.aar":
            continue
        original = native_path(SOURCE / relative)
        if not original.exists():
            continue  # Preserve source files removed in the working tree.
        need(original.is_file() and original.resolve().is_relative_to(native_path(SOURCE)), f"Unresolved build source: {name}")
        target = native_path(destination / relative)
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(original, target)


def apply_test_dc_overlay(source, abi=DEFAULT_ABI):
    need(abi in ELF_MACHINE, f"Unsupported Test DC ABI: {abi}")
    native = source / "TMessagesProj/jni/tgnet"
    header = native / "ConnectionsManager.h"
    cpp = native / "ConnectionsManager.cpp"
    replace_once(cpp, "#include <cassert>", "#include <cassert>\n#include <android/log.h>")
    marker = f'    __android_log_write(ANDROID_LOG_INFO, "WegramTestDC", "{NATIVE_MARKER}");'
    fixed_mode = "    static constexpr bool testBackend = false;"
    if fixed_mode in header.read_text(encoding="utf-8"):
        replace_once(header, fixed_mode, "    static constexpr bool testBackend = true;")
        ready_to_initialize = "    initEngine();\n\n    if (buffer != nullptr) {"
        replace_once(cpp, ready_to_initialize,
                     '    static_assert(testBackend, "A Test DC marker requires the test backend");\n'
                     f"{marker}\n{ready_to_initialize}")
    else:
        # The immediately preceding debug workflow used mutable upstream state.
        replace_once(header, "    bool testBackend = false;", "    const bool testBackend = true;")
        replace_once(cpp, "            testBackend = buffer->readBool(nullptr);",
                     "            if (!buffer->readBool(nullptr)) std::abort();")
        switch_backend = re.search(r"(?ms)^void ConnectionsManager::switchBackend\(bool restart\) \{.*?^\}",
                                   cpp.read_text(encoding="utf-8"))
        need(switch_backend, "Could not isolate the native backend switch")
        replace_once(cpp, switch_backend[0], "void ConnectionsManager::switchBackend(bool) {}")
        replace_once(cpp, "    initEngine();\n    loadConfig();",
                     "    if (!testBackend) std::abort();\n    initEngine();\n    loadConfig();\n"
                     "    if (config == nullptr || config->hasUnverifiedAccountBackend()) return;\n"
                     f"{marker}")

    ui = source / "TMessagesProj/src/main/java/org/telegram/ui"
    replace_once(ui / "LoginActivity.java", "private boolean testBackend = false;", "private boolean testBackend = true;")
    replace_once(ui / "LoginActivity.java", "testBackendCheckBox.setOnClickListener(v -> {",
                 "testBackendCheckBox.setEnabled(false);\n                testBackendCheckBox.setOnClickListener(v -> {")
    replace_once(ui / "ProfileActivity.java", "if (BuildVars.DEBUG_VERSION) {\n                    switchBackendRow = rowCount++;",
                 "if (false) {\n                    switchBackendRow = rowCount++;")
    messenger = source / "TMessagesProj/src/main/java/org/telegram/messenger"
    replace_once(messenger / "BuildVars.java", "    public static boolean allowExternalDigitalPayments() {",
                 PRIVATE_API_READER.replace("@test_dc_file@", API_FILENAME).replace("@test_dc_package@", PACKAGE)
                 + "    public static boolean allowExternalDigitalPayments() {")
    replace_once(messenger / "ApplicationLoader.java", "        // AndroidUtilities must be initialized before FileLog",
                 "        BuildVars.loadPrivateTestDcApi(applicationContext);\n\n"
                 "        // AndroidUtilities must be initialized before FileLog")
    manifest = source / "TMessagesProj/config/debug/AndroidManifest_SDK23.xml"
    replace_once(manifest, 'android:label="@string/AppNameBeta"',
                 'android:label="Wegram Test DC"\n        android:testOnly="true"')
    replace_once(manifest, '        <meta-data android:name="com.google.android.maps.v2.API_KEY"',
                 f'        <meta-data android:name="{MANIFEST_MARKER}" android:value="true" />\n'
                 '        <meta-data android:name="com.google.android.maps.v2.API_KEY"')

    # This Gradle guard and debug signer exist only in the new scratch source.
    gradle = source / "TMessagesProj_App/build.gradle"
    with gradle.open("a", encoding="utf-8", newline="\n") as file:
        file.write("""

if (APP_PACKAGE != 'app.wegram.android.testdc' || wegramPublicBeta || wegramDev ||
        wegramOfficialRelease || wegramPlayRelease || rootProject.wegramFirebase ||
        rootProject.wegramApiId != 0 || !rootProject.wegramApiHash.isEmpty()) {
    throw new GradleException('This scratch source requires an unconfigured, non-Firebase Test DC debug build.')
}
gradle.taskGraph.whenReady { graph ->
    if (!graph.hasTask(':TMessagesProj_App:assembleAfatDebug') ||
            graph.allTasks.any { task ->
                task.project.path == ':TMessagesProj_App' && task.name =~ /(?i)release|standalone/
            }) {
        throw new GradleException('This scratch source may only assemble the Test DC debug APK.')
    }
}
android {
    signingConfigs.debug {
        storeFile rootProject.file('../android-home/debug.p12')
        storeType 'PKCS12'
        storePassword 'android'
        keyAlias 'androiddebugkey'
        keyPassword 'android'
    }
    productFlavors.afat.ndk.abiFilters.clear()
    productFlavors.afat.ndk.abiFilters.add('@test_dc_abi@')
}
""".replace("@test_dc_abi@", abi))


PRIVATE_API_READER = r"""
    static void loadPrivateTestDcApi(Context context) {
        if (context == null || !BuildConfig.DEBUG_VERSION || BuildConfig.WEGRAM_PUBLIC_BETA
                || !"@test_dc_package@".equals(context.getPackageName())
                || (context.getApplicationInfo().flags & android.content.pm.ApplicationInfo.FLAG_DEBUGGABLE) == 0) {
            return;
        }
        final java.io.File directory = context.getNoBackupFilesDir();
        if (directory == null) return;
        final java.io.File file = new java.io.File(directory, "@test_dc_file@");
        try (java.io.FileInputStream input = new java.io.FileInputStream(file)) {
            byte[] buffer = new byte[256];
            int size = 0;
            while (size < buffer.length) {
                int count = input.read(buffer, size, buffer.length - size);
                if (count <= 0) break;
                size += count;
            }
            if (size == 0 || size == buffer.length) return;
            org.json.JSONObject config = new org.json.JSONObject(
                    new String(buffer, 0, size, java.nio.charset.StandardCharsets.UTF_8));
            Object id = config.opt("apiId");
            Object hash = config.opt("apiHash");
            if (config.length() == 2 && id instanceof Integer && (Integer) id > 0
                    && hash instanceof String && ((String) hash).matches("[0-9a-fA-F]{32}")) {
                APP_ID = (Integer) id;
                APP_HASH = (String) hash;
                LOGS_ENABLED = false;
            }
        } catch (java.io.IOException | org.json.JSONException | SecurityException ignored) {
            // No test credentials configured. Keep the existing login guard and never log input.
        }
    }

"""


def require_private_host():
    hosted = any(os.environ.get(flag, "").lower() not in {"", "0", "false"} for flag in ("CI", "GITHUB_ACTIONS"))
    need(not hosted, "Private Telegram API input is disabled in CI")


def read_private_api(path):
    require_private_host()
    need(not path.resolve().is_relative_to(SOURCE), "Keep Telegram API input outside the source checkout")
    try:
        config = json.loads(path.read_text(encoding="utf-8-sig"))
    except (OSError, ValueError):
        raise ValueError("Could not read the private Telegram API JSON") from None
    need(isinstance(config, dict) and set(config) == {"apiId", "apiHash"},
         "Private Telegram API JSON must specify apiId and apiHash")
    api_id, api_hash = config["apiId"], config["apiHash"]
    need(type(api_id) is int and 0 < api_id <= 2_147_483_647
         and isinstance(api_hash, str) and re.fullmatch(r"[0-9a-fA-F]{32}", api_hash),
         "Invalid private Telegram API ID or hash")
    return str(api_id), api_hash


def isolated_environment(scratch, jdk, sdk):
    stripped = {"GRADLE_OPTS", "JAVA_OPTS", "JAVA_TOOL_OPTIONS", "JDK_JAVA_OPTIONS", "_JAVA_OPTIONS",
                "CLASSPATH", "ANDROID_SDK_HOME", "ANDROID_AVD_HOME", "GH_TOKEN", "GITHUB_TOKEN",
                "SSH_AUTH_SOCK", "GOOGLE_APPLICATION_CREDENTIALS", "ACTIONS_RUNTIME_TOKEN",
                "ACTIONS_ID_TOKEN_REQUEST_TOKEN", "ACTIONS_ID_TOKEN_REQUEST_URL"}
    env = {key: value for key, value in os.environ.items()
           if key.upper() not in stripped and not key.upper().startswith(("ORG_GRADLE_PROJECT_", "WEGRAM_"))}
    env.update(JAVA_HOME=str(jdk), ANDROID_HOME=str(sdk), ANDROID_SDK_ROOT=str(sdk),
               ANDROID_USER_HOME=str(scratch / "android-home"), GRADLE_USER_HOME=str(scratch / "gradle-home"),
               CMAKE_BUILD_PARALLEL_LEVEL="2",
               ORG_GRADLE_PROJECT_WEGRAM_API_ID="0", ORG_GRADLE_PROJECT_WEGRAM_API_HASH="")
    return env


def verify_apk(apk, sdk, java, expected_signer, abi=DEFAULT_ABI):
    need(abi in ELF_MACHINE, f"Unsupported Test DC ABI: {abi}")
    executable = ".exe" if os.name == "nt" else ""
    build_tools = sdk / "build-tools/36.0.0"
    nodes = read_apk_manifest(apk, build_tools / ("aapt2" + executable))
    package, application = manifest_identity(nodes)
    need(package == PACKAGE, f"Unexpected Test DC package: {package}")
    need(application.get("android:debuggable") in TRUE and application.get("android:testOnly") in TRUE,
         "ADB-only debug/testOnly manifest flags are required")
    need(application.get("android:allowBackup") in FALSE and "android:backupAgent" not in application,
         "Test DC must disable backup and omit the backup agent")
    need(any(tag == "meta-data" and attrs.get("android:name") == MANIFEST_MARKER
             and attrs.get("android:value") in TRUE for tag, attrs in nodes), "Missing Test DC manifest marker")
    with ZipFile(apk) as archive:
        libraries = [PurePosixPath(name) for name in archive.namelist()
                     if name.startswith("lib/") and name.endswith(".so")]
        need(all(len(path.parts) == 3 and path.parts[1] == abi for path in libraries),
             f"Expected {abi}-only native libs")
        tgnet_path = PurePosixPath("lib", abi, "libtmessages.49.so")
        need(tgnet_path in libraries, "Native Test DC library missing")
        for library in libraries:
            with archive.open(library.as_posix()) as native:
                header = native.read(20)
                need(header[:6] == b"\x7fELF\x02\x01" and int.from_bytes(header[18:20], "little") == ELF_MACHINE[abi],
                     f"Wrong {abi} ELF ABI in {library}")
                if library == tgnet_path:
                    need(NATIVE_MARKER.encode() + b"\0" in native.read(), "Native Test DC lock marker missing")
        dex_files = [name for name in archive.namelist() if re.fullmatch(r"classes(?:[0-9]+)?\.dex", name)]
        need(any(API_FILENAME.encode() + b"\0" in archive.read(name) for name in dex_files),
             "APK lacks the private runtime configuration reader")
    verification = run(java, "-jar", build_tools / "lib/apksigner.jar", "verify", "--print-certs", apk,
                       capture_output=True, text=True).stdout
    certs = re.findall(r"(?mi)^Signer #\d+ certificate SHA-256 digest:\s*([a-f0-9]{64})\s*$", verification)
    need(len(certs) == 1 and certs[0].lower() == expected_signer and expected_signer != PUBLIC_SIGNER,
         "APK signing certificate must match its newly generated key")
    return certs[0].lower()


def validate_build_tools(args):
    args.jdk, args.sdk = args.jdk.resolve(), args.sdk.resolve()
    executable = ".exe" if os.name == "nt" else ""
    for java_tool in ("java", "keytool"):
        need((args.jdk / "bin" / (java_tool + executable)).is_file(), f"Missing JDK 21 tool: {java_tool}")
    for sdk_path in ("platforms/android-36/android.jar", "build-tools/36.0.0/lib/apksigner.jar",
                     f"build-tools/36.0.0/aapt2{executable}", "ndk/27.2.12479018/source.properties",
                     "cmake/3.22.1/source.properties"):
        need((args.sdk / sdk_path).is_file(), f"Missing Android SDK input: {sdk_path}")
    if not args.allow_dependency_downloads:
        wrapper = (SOURCE / "gradle/wrapper/gradle-wrapper.properties").read_text(encoding="utf-8")
        distribution = re.search(r"/(gradle-[\w.]+)-bin\.zip", wrapper)
        need(distribution, "Unable to determine pinned Gradle distribution")
        gradle = distribution[1]
        need(args.gradle_cache_seed and
             any((args.gradle_cache_seed / "wrapper/dists").glob(f"{gradle}-bin/*/{gradle}/bin/gradle")),
             f"Offline build lacks {gradle} in its seeded wrapper cache")


def run_gradle(task, source, env, allow_downloads):
    for delay in (30, 60, 0) if allow_downloads else (0,):
        throttled = False
        with subprocess.Popen(task, cwd=source, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT) as process:
            for line in process.stdout:
                sys.stdout.buffer.write(line)
                sys.stdout.buffer.flush()
                throttled |= b"Received status code 429" in line
            code = process.wait()
        if code == 0:
            return
        if not (throttled and delay):
            raise subprocess.CalledProcessError(code, task)
        print(f"Dependency server returned HTTP 429. Retrying this build after {delay}s.", flush=True)
        time.sleep(delay)


def build(scratch, source, output, args):
    executable = ".exe" if os.name == "nt" else ""
    java = args.jdk / "bin" / ("java" + executable)
    keytool = args.jdk / "bin" / ("keytool" + executable)
    android_home = scratch / "android-home"
    android_home.mkdir()
    env = isolated_environment(scratch, args.jdk, args.sdk)
    key = android_home / "debug.p12"
    run(keytool, "-genkeypair", "-noprompt", "-keyalg", "RSA", "-keysize", "2048", "-validity", "30",
        "-storetype", "PKCS12", "-keystore", key, "-alias", "androiddebugkey",
        "-storepass", "android", "-keypass", "android", "-dname", "CN=Wegram Disposable Test DC", env=env)
    certificate = run(keytool, "-exportcert", "-keystore", key, "-alias", "androiddebugkey",
                      "-storepass", "android", capture_output=True, env=env).stdout
    expected_signer = hashlib.sha256(certificate).hexdigest()
    if args.gradle_cache_seed:
        for cached in ("wrapper/dists", "caches/modules-2"):
            source_cache = args.gradle_cache_seed / cached
            if source_cache.is_dir():
                shutil.copytree(source_cache, scratch / "gradle-home" / cached)
    task = [
        java, "-classpath", source / "gradle/wrapper/gradle-wrapper.jar", "org.gradle.wrapper.GradleWrapperMain",
        ":TMessagesProj_App:assembleAfatDebug", "--no-daemon", "--no-build-cache", "--max-workers=2",
        "--project-cache-dir", scratch / "project-cache",
        "-Dorg.gradle.jvmargs=-Xmx4g -XX:MaxMetaspaceSize=1g -XX:ActiveProcessorCount=2 -Dfile.encoding=UTF-8",
        "-Pkotlin.compiler.execution.strategy=in-process",
        f"-PAPP_PACKAGE={APP_BASE}", "-PWEGRAM_FIREBASE_ENABLED=false", "-PWEGRAM_MAPS_KEY=",
        "-PWEGRAM_API_ID=0", "-PWEGRAM_API_HASH=", "-PWEGRAM_ALLOW_UNCONFIGURED_API=true",
        f"-Pandroid.injected.build.abi={args.abi}", "-Pandroid.injected.testOnly=true",
    ]
    if not args.allow_dependency_downloads:
        task += ["--offline"]
    run_gradle(task, source, env, args.allow_dependency_downloads)
    module = source / "TMessagesProj_App/build"
    matches = sorted((module / "outputs/apk/afat/debug").glob("*.apk"))
    if not matches:
        matches = sorted((module / "intermediates/apk/afat/debug").glob("*.apk"))
    need(len(matches) == 1, f"Expected one standalone {args.abi} debug APK")
    signer = verify_apk(matches[0], args.sdk, java, expected_signer, args.abi)
    apk = output / f"Wegram-testdc-{args.abi}.apk"
    shutil.copyfile(matches[0], apk)
    with apk.open("rb") as file:
        digest = hashlib.file_digest(file, "sha256").hexdigest()
    result = {"package": PACKAGE, "apk": apk.name, "abi": args.abi, "sha256": digest,
              "signerSha256": signer, "apiConfigured": False, "apiProvisioning": "private-runtime-only",
              "liveTestDc": "NOT_TESTED"}
    (output / "testdc-build.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(f"PASS APK preflight: {apk}")


def provision_api(output, jdk, sdk, abi, serial, config):
    require_private_host()
    output = output.resolve()
    need(not config.resolve().is_relative_to(output), "Keep Telegram API input outside the build output directory")
    executable = ".exe" if os.name == "nt" else ""
    apk = output / f"Wegram-testdc-{abi}.apk"
    receipt = json.loads((output / "testdc-build.json").read_text(encoding="utf-8"))
    need(isinstance(receipt, dict) and receipt.get("package") == PACKAGE and receipt.get("abi") == abi
         and receipt.get("apk") == apk.name and receipt.get("apiConfigured") is False
         and receipt.get("apiProvisioning") == "private-runtime-only", "Missing runtime-only Test DC build receipt")
    signer = receipt.get("signerSha256")
    need(isinstance(signer, str) and re.fullmatch(r"[0-9a-f]{64}", signer), "Invalid Test DC signer receipt")
    verify_apk(apk, sdk, jdk / "bin" / ("java" + executable), signer, abi)
    with apk.open("rb") as local:
        digest = hashlib.file_digest(local, "sha256").hexdigest()
    need(receipt.get("sha256") == digest, "Local Test DC APK differs from its receipt")

    emulator = Emulator(str(sdk / "platform-tools" / ("adb" + executable)), serial)
    identity = emulator.verify()
    need(identity["primaryAbi"] == abi and identity["kernelArch"] == NATIVE_ARCH[abi],
         f"Private Android Emulator must be native {abi}")
    installed = emulator.text("shell", "pm", "path", "--user", "0", PACKAGE)
    path = re.fullmatch(r"package:(/data/app/[a-zA-Z0-9._+/~=-]+/base\.apk)", installed)
    need(path and ".." not in PurePosixPath(path[1]).parts, "Expected one installed Test DC base APK for Android user 0")
    installed_digest = emulator.text("shell", "sha256sum", path[1]).split()
    need(installed_digest and installed_digest[0] == digest, "Installed Test DC APK differs from the verified local APK")
    api_id, api_hash = read_private_api(config)
    emulator.call("shell", "am", "force-stop", "--user", "0", PACKAGE)
    command = (
        f"run-as {PACKAGE} sh -c 'umask 077; mkdir -p {API_DIRECTORY} || exit 1; "
        f"tmp=$(mktemp {API_DIRECTORY}/.wegram-testdc-api.XXXXXX) || exit 1; "
        f'if cat > "$tmp" && mv -f "$tmp" {API_DIRECTORY}/{API_FILENAME}; then exit 0; fi; '
        'rm -f "$tmp"; exit 1\''
    )
    payload = json.dumps({"apiId": int(api_id), "apiHash": api_hash}, separators=(",", ":")).encode("ascii")
    result = subprocess.run([*emulator.adb, "-s", emulator.serial, "shell", "-T", command],
                            input=payload, env={key: value for key, value in ADB_ENV.items()
                                                if key.upper() != "ADB_TRACE"},
                            capture_output=True, timeout=30)
    need(result.returncode == 0, "Private Test DC credential provisioning could not be confirmed")
    print("PASS private Test DC runtime configuration written. The app remains stopped.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-root", required=True, type=Path, help="Isolated output directory outside the source checkout")
    parser.add_argument("--jdk", type=Path, help="JDK 21 root, required for build or provisioning")
    parser.add_argument("--sdk", type=Path, help="Android SDK root, required for build or provisioning")
    operation = parser.add_mutually_exclusive_group()
    operation.add_argument("--build", action="store_true", help="Compile a Test DC debug APK with no API credentials")
    operation.add_argument("--provision-api", action="store_true", help="Provision an already-installed APK on a private emulator")
    parser.add_argument("--abi", choices=ELF_MACHINE, default=DEFAULT_ABI,
                        help="Native target ABI (default x86_64)")
    parser.add_argument("--api-config", type=Path, help="Private local-only JSON containing Telegram apiId and apiHash")
    parser.add_argument("--serial", help="Explicit local emulator serial used for --provision-api")
    parser.add_argument("--allow-dependency-downloads", action="store_true", help="Allow Gradle to fetch build inputs")
    parser.add_argument("--gradle-cache-seed", type=Path, help="Copy only wrapper distributions and module caches")
    parser.add_argument("--discard-build-tree", action="store_true", help="Remove generated build/cache/signing trees after success")
    args = parser.parse_args()
    if (args.build or args.provision_api) and not (args.jdk and args.sdk):
        parser.error("Build and provisioning require --jdk and --sdk")
    if args.discard_build_tree and not args.build:
        parser.error("--discard-build-tree requires --build")
    if args.provision_api and not (args.api_config and args.serial):
        parser.error("--provision-api requires --api-config and an explicit emulator --serial")
    if (args.api_config or args.serial) and not args.provision_api:
        parser.error("--api-config and --serial require --provision-api")

    try:
        output = args.output_root.resolve()
        need(not output.is_relative_to(SOURCE), "Use an output directory outside the source checkout")
        if args.provision_api:
            provision_api(output, args.jdk.resolve(), args.sdk.resolve(), args.abi, args.serial, args.api_config)
            return 0
        if args.build:
            validate_build_tools(args)
        output.mkdir(parents=True, exist_ok=False)
        scratch = output / "scratch"
        source = scratch / "source"
        stage_source(source)
        apply_test_dc_overlay(source, args.abi)
        print(f"PASS scratch source: {source}")
        if args.build:
            build(scratch, source, output, args)
        if args.discard_build_tree:
            need(scratch.resolve().parent == output, "Unexpected scratch path")
            shutil.rmtree(native_path(scratch))
    except (BadZipFile, Failed, OSError, Unavailable, ValueError, subprocess.SubprocessError) as error:
        print(f"FAIL Test DC build: {error}", file=sys.stderr)
        return 1
    print("PARTIAL live Test DC: login and message operations require a separately authorized test environment")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
