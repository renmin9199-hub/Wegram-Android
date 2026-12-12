#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Prepare or build an isolated x86_64 Telegram Test DC smoke APK."""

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

from telegram_test_dc_isolation_test import manifest_identity, read_apk_manifest


SOURCE = Path(__file__).resolve().parents[2]
APP_BASE = "app.wegram.android.testdc"
PACKAGE = APP_BASE + ".beta"
NATIVE_MARKER = "WEGRAM_TEST_DC_ONLY_V1"
MANIFEST_MARKER = "app.wegram.android.TEST_DC_ONLY"
PUBLIC_SIGNER = "6f8b2ec945507213ceb07e5f1adef81c53ed7cbe430f3fb4113e823a22ff86d3"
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


def apply_test_dc_overlay(source):
    native = source / "TMessagesProj/jni/tgnet"
    replace_once(native / "ConnectionsManager.h", "    bool testBackend = false;", "    bool testBackend = true;")
    cpp = native / "ConnectionsManager.cpp"
    replace_once(cpp, "#include <cassert>", "#include <cassert>\n#include <android/log.h>")
    replace_once(cpp, "            testBackend = buffer->readBool(nullptr);",
                 "            if (!buffer->readBool(nullptr)) std::abort();")
    native_source = cpp.read_text(encoding="utf-8")
    switch_backend = re.search(r"(?ms)^void ConnectionsManager::switchBackend\(bool restart\) \{.*?^\}", native_source)
    need(switch_backend, "Could not isolate the native backend switch")
    replace_once(cpp, switch_backend[0], "void ConnectionsManager::switchBackend(bool) {}")
    replace_once(cpp, "    initEngine();\n    loadConfig();",
                 "    initEngine();\n    loadConfig();\n"
                 "    if (!testBackend) std::abort();\n"
                 f'    __android_log_write(ANDROID_LOG_INFO, "WegramTestDC", "{NATIVE_MARKER}");')
    need(not re.search(r"\btestBackend\s*=(?!=)", cpp.read_text(encoding="utf-8")),
         "Unexpected native write to the locked Test DC mode")

    ui = source / "TMessagesProj/src/main/java/org/telegram/ui"
    replace_once(ui / "LoginActivity.java", "private boolean testBackend = false;", "private boolean testBackend = true;")
    replace_once(ui / "LoginActivity.java", "testBackendCheckBox.setOnClickListener(v -> {",
                 "testBackendCheckBox.setEnabled(false);\n                testBackendCheckBox.setOnClickListener(v -> {")
    replace_once(ui / "ProfileActivity.java", "if (BuildVars.DEBUG_VERSION) {\n                    switchBackendRow = rowCount++;",
                 "if (false) {\n                    switchBackendRow = rowCount++;")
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
        wegramOfficialRelease || wegramPlayRelease || rootProject.wegramFirebase) {
    throw new GradleException('This source is isolated to the non-Firebase Test DC debug build.')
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
    productFlavors.afat.ndk.abiFilters.add('x86_64')
}
""")


def read_private_api(path):
    hosted = any(os.environ.get(flag, "").lower() not in {"", "0", "false"} for flag in ("CI", "GITHUB_ACTIONS"))
    need(not hosted, "Private Telegram API input is disabled in CI")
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


def isolated_environment(scratch, jdk, sdk, api=None):
    stripped = {"GRADLE_OPTS", "JAVA_OPTS", "JAVA_TOOL_OPTIONS", "JDK_JAVA_OPTIONS", "_JAVA_OPTIONS",
                "CLASSPATH", "ANDROID_SDK_HOME", "ANDROID_AVD_HOME", "GH_TOKEN", "GITHUB_TOKEN",
                "SSH_AUTH_SOCK", "GOOGLE_APPLICATION_CREDENTIALS", "ACTIONS_RUNTIME_TOKEN",
                "ACTIONS_ID_TOKEN_REQUEST_TOKEN", "ACTIONS_ID_TOKEN_REQUEST_URL"}
    env = {key: value for key, value in os.environ.items()
           if key.upper() not in stripped and not key.upper().startswith(("ORG_GRADLE_PROJECT_", "WEGRAM_"))}
    env.update(JAVA_HOME=str(jdk), ANDROID_HOME=str(sdk), ANDROID_SDK_ROOT=str(sdk),
               ANDROID_USER_HOME=str(scratch / "android-home"), GRADLE_USER_HOME=str(scratch / "gradle-home"),
               CMAKE_BUILD_PARALLEL_LEVEL="2",
               ORG_GRADLE_PROJECT_WEGRAM_API_ID=api[0] if api else "0",
               ORG_GRADLE_PROJECT_WEGRAM_API_HASH=api[1] if api else "")
    return env


def verify_apk(apk, sdk, java, expected_signer):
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
        libraries = [name for name in archive.namelist() if name.startswith("lib/") and name.endswith(".so")]
        need({name.split("/")[1] for name in libraries} == {"x86_64"}, "Expected x86_64-only native libs")
        tgnet = archive.read("lib/x86_64/libtmessages.49.so")
        need(NATIVE_MARKER.encode() + b"\0" in tgnet, "Native Test DC lock marker missing")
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


def build(scratch, source, output, args, api):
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
        "-Pandroid.injected.build.abi=x86_64", "-Pandroid.injected.testOnly=true",
    ]
    if api is None:
        task += ["-PWEGRAM_ALLOW_UNCONFIGURED_API=true"]
    if not args.allow_dependency_downloads:
        task += ["--offline"]
    run_gradle(task, source, isolated_environment(scratch, args.jdk, args.sdk, api), args.allow_dependency_downloads)
    module = source / "TMessagesProj_App/build"
    matches = sorted((module / "outputs/apk/afat/debug").glob("*.apk"))
    if not matches:
        matches = sorted((module / "intermediates/apk/afat/debug").glob("*.apk"))
    need(len(matches) == 1, "Expected one standalone x86_64 debug APK")
    signer = verify_apk(matches[0], args.sdk, java, expected_signer)
    apk = output / "Wegram-testdc-x86_64.apk"
    shutil.copyfile(matches[0], apk)
    with apk.open("rb") as file:
        digest = hashlib.file_digest(file, "sha256").hexdigest()
    result = {"package": PACKAGE, "apk": apk.name, "abi": "x86_64", "sha256": digest,
              "signerSha256": signer, "apiConfigured": api is not None, "liveTestDc": "NOT_TESTED"}
    (output / "testdc-build.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    print(f"PASS APK preflight: {apk}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output-root", required=True, type=Path, help="A fresh directory outside the source checkout")
    parser.add_argument("--jdk", type=Path, help="JDK 21 root, required for --build")
    parser.add_argument("--sdk", type=Path, help="Android SDK root, required for --build")
    parser.add_argument("--build", action="store_true", help="Compile a debug APK (install-only without private API input)")
    parser.add_argument("--api-config", type=Path, help="Private local-only JSON containing Telegram apiId and apiHash")
    parser.add_argument("--allow-dependency-downloads", action="store_true", help="Allow Gradle to fetch build inputs")
    parser.add_argument("--gradle-cache-seed", type=Path, help="Copy only wrapper distributions and module caches")
    parser.add_argument("--discard-build-tree", action="store_true", help="Remove generated build/cache/signing trees after success")
    args = parser.parse_args()
    if args.build and not (args.jdk and args.sdk):
        parser.error("--build requires --jdk and --sdk")
    if args.discard_build_tree and not args.build:
        parser.error("--discard-build-tree requires --build")
    if args.api_config and not args.build:
        parser.error("--api-config requires --build")

    try:
        api = read_private_api(args.api_config) if args.api_config else None
        if args.build:
            validate_build_tools(args)
        output = args.output_root.resolve()
        need(not output.is_relative_to(SOURCE), "Use an output directory outside the source checkout")
        output.mkdir(parents=True, exist_ok=False)
        scratch = output / "scratch"
        source = scratch / "source"
        stage_source(source)
        apply_test_dc_overlay(source)
        print(f"PASS scratch source: {source}")
        if args.build:
            build(scratch, source, output, args, api)
        if args.discard_build_tree:
            need(scratch.resolve().parent == output, "Unexpected scratch path")
            shutil.rmtree(native_path(scratch))
    except (BadZipFile, OSError, ValueError, subprocess.SubprocessError) as error:
        print(f"FAIL Test DC build: {error}", file=sys.stderr)
        return 1
    print("PARTIAL live Test DC: login and message operations require a separately authorized test environment")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
