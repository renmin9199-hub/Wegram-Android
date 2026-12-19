"""Build and audit private website APK or Google Play AAB candidates from a locked checkout."""

import argparse
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from release_common import ABI, APK_ABIS, PACKAGE, SHA256, architecture_apk_name, git, now, read_json, require, sha256, write_json
from source_release import committed_source, snapshot

ABIS = APK_ABIS["universal"]
APP_BUILD = Path("TMessagesProj_App/build")


def apk_outputs(metadata, version_name, version_code):
    require(metadata["artifactType"]["type"] == "APK" and metadata["applicationId"] == PACKAGE
            and metadata["variantName"] == "afatRelease", "Unexpected Gradle APK variant or application ID.")
    outputs = {}
    for row in metadata["elements"]:
        require(row["versionName"] == version_name and type(row["versionCode"]) is int
                and row["versionCode"] == version_code, "Gradle APK version differs from the locked checkout.")
        filters = row["filters"]
        if filters:
            require(len(filters) == 1 and filters[0]["filterType"] == "ABI", "Expected one ABI filter per standalone APK.")
            abi = filters[0]["value"]
            require(abi in ABIS, f"Unexpected Gradle APK ABI: {abi}")
        else:
            abi = "universal"
        name = row["outputFile"]
        require(re.fullmatch(r"[A-Za-z0-9_.-]+\.apk", name)
                and abi not in outputs and name.casefold() not in {n.casefold() for n in outputs.values()},
                "Duplicate or unsafe Gradle APK output name or ABI.")
        outputs[abi] = name
    require(set(outputs) == {*ABIS, "universal"}, "Gradle output is missing standalone ABI or Universal APKs.")
    return outputs


def copy_website_outputs(repo, out, version_name, version_code):
    app = repo / APP_BUILD
    # Some AGP versions expose the APK artifact directly in the intermediate directory.
    for base in (app / "outputs", app / "intermediates"):
        folder = base / "apk" / "afat" / "release"
        metadata = folder / "output-metadata.json"
        if metadata.is_file():
            break
    else:
        raise ValueError("Gradle did not produce afatRelease APK metadata.")
    outputs = apk_outputs(read_json(metadata), version_name, version_code)
    for abi, name in outputs.items():
        apk = folder / name
        require(apk.is_file() and not apk.is_symlink(), f"Gradle output APK is unavailable: {name}")
        shutil.copyfile(apk, out / architecture_apk_name(version_name, version_code, abi))


def toolchain(repo, commit, git_tool, java):
    wrapper = git(repo, git_tool, "show", f"{commit}:gradle/wrapper/gradle-wrapper.properties").decode("utf-8")
    app = git(repo, git_tool, "show", f"{commit}:TMessagesProj_App/build.gradle").decode("utf-8")
    version = subprocess.check_output([java, "-version"], stderr=subprocess.STDOUT, encoding="utf-8", timeout=30)
    fields = (
        ("jdk", version, r'\bversion "([^"]+)"'),
        ("gradle", wrapper, r"gradle-([\d.]+)-(?:bin|all)\.zip"),
        ("androidBuildTools", app, r"""\bbuildToolsVersion\s*['"]([\d.]+)['"]"""),
        ("compileSdk", app, r"\bcompileSdk\s+(\d+)"),
        ("ndk", app, r"""\bndkVersion\s*['"]([\d.]+)['"]"""),
        ("cmake", app, r"""\bcmake\s*\{\s*version\s*['"]([\d.]+)['"]"""),
    )
    versions = {}
    for key, source, pattern in fields:
        match = re.search(pattern, source)
        require(match, f"Could not read the locked {key} version.")
        versions[key] = match[1]
    return versions


def play_abis(value):
    abis = value.split(",")
    require(len(set(abis)) == len(abis) and all(abi in ABIS for abi in abis), "Select explicit and unique Play ABIs.")
    require(("armeabi-v7a" not in abis or "arm64-v8a" in abis) and
            ("x86" not in abis or "x86_64" in abis), "Each 32-bit ABI requires its 64-bit counterpart.")
    return abis


def gradle_arguments(mode, offline, abis=()):
    if mode == "website":
        args = [":TMessagesProj_App:assembleAfatRelease", "-PwegramPublicBeta=true",
                "-PwegramOfficialRelease=true", "-PwegramWebsiteApkMatrix=true", "-PWEGRAM_FIREBASE_ENABLED=true"]
    else:
        args = [":TMessagesProj_App:bundleAfatRelease", "-PwegramPlayRelease=true"]
        if abis:
            args.append(f"-PwegramPlayAbis={','.join(abis)}")
    args += ["-Pandroid.injected.testOnly=false", "--console=plain", "--no-daemon"]
    if offline:
        args += ["--offline"]
    return args


def run_logged(command, log, *, cwd=None, env=None):
    with log.open("wb") as stream:
        result = subprocess.run(command, cwd=cwd, env=env, stdout=stream, stderr=subprocess.STDOUT)
    require(result.returncode == 0, f"Command failed with exit code {result.returncode}. See {log.name}.")


def artifact_record(path):
    return {"fileName": path.name, "size": path.stat().st_size, "sha256": sha256(path)}


def write_checksums(out, artifacts):
    (out / "SHA256SUMS.txt").write_text(
        "".join(f'{row["sha256"]}  {row["fileName"]}\n' for row in artifacts), encoding="utf-8", newline="\n"
    )


def finish_website(args, out, version_name, version_code, build_tools, java, evidence):
    from architecture_release import inspect_matrix
    from generate_release import evidence_manifest
    from apk_release import inspect_apk

    copy_website_outputs(args.repo, out, version_name, version_code)
    report_path = out / "architecture-report.json"
    report = inspect_matrix(out, version_name, version_code, build_tools, java)
    report["gitCommit"] = evidence["gitCommit"]
    write_json(report_path, report)
    primary = out / architecture_apk_name(version_name, version_code, ABI)
    facts = inspect_apk(primary, build_tools, java)
    evidence.update(buildType="release", diagnosticEnabled=False, apk=artifact_record(primary),
                    architectureReportSha256=sha256(report_path))
    path = out / "build-evidence.json"
    write_json(path, evidence)
    manifest = evidence_manifest(args.repo, args.git, path, facts, "test", architecture_report=report_path)
    write_json(out / "release-manifest.json", manifest)
    write_checksums(out, ({"fileName": row["apkFileName"], "sha256": row["apkSha256"]} for row in report["artifacts"]))


def build_play_apk_sets(args, out, aab, java, abis, sdk_version):
    sets = out / "apk-sets"
    sets.mkdir()
    for abi in abis:
        spec = sets / f"{abi}.json"
        write_json(spec, {"supportedAbis": [abi], "supportedLocales": ["en"],
                          "screenDensity": 420, "sdkVersion": sdk_version})
        run_logged(
            [java, "-jar", args.bundletool, "build-apks", f"--bundle={aab}", f"--output={sets / (abi + '.apks')}",
             f"--device-spec={spec}", f"--ks={args.qa_keystore}", f"--ks-key-alias={args.qa_key_alias}",
             f"--ks-pass=file:{args.qa_store_pass_file}", f"--key-pass=file:{args.qa_key_pass_file}"],
            out / f"bundletool-{abi}.log",
        )
    return sets


def finish_play(args, out, version_name, version_code, build_tools, java, evidence):
    from verify_aab import PLAY_PACKAGE

    bundle_dir = args.repo / APP_BUILD / "outputs" / "bundle" / "afatRelease"
    bundles = sorted(bundle_dir.glob("*.aab"))
    require(len(bundles) == 1 and not bundles[0].is_symlink(), "Expected one afatRelease bundle from Gradle.")
    aab = out / f"Wegram-{version_name}-{version_code}-play.aab"
    shutil.copyfile(bundles[0], aab)
    sets = build_play_apk_sets(args, out, aab, java, args.abis, args.device_sdk)
    report_path = out / "play-verification.json"
    run_logged(
        [sys.executable, "-B", str(Path(__file__).with_name("verify_aab.py")), "--aab", str(aab),
         "--bundletool", str(args.bundletool), "--build-tools", str(build_tools), "--apk-sets", str(sets),
         "--json-out", str(report_path), "--java", str(java), "--expected-package", PLAY_PACKAGE,
         "--expected-version-code", str(version_code), "--expected-version-name", version_name,
         "--expected-bundle-signer", args.upload_signer, "--expected-apk-signer", args.qa_signer,
         "--device-sdk", str(args.device_sdk), "--expected-abis", ",".join(args.abis)],
        out / "play-verification.log",
    )
    report = read_json(report_path)
    report.update(gitCommit=evidence["gitCommit"], deviceSdkProfile=args.device_sdk)
    write_json(report_path, report)
    evidence.update(aab=artifact_record(aab), playVerificationSha256=sha256(report_path))
    write_json(out / "build-evidence.json", evidence)
    write_checksums(out, (evidence["aab"],))


def build(args):
    args.repo = args.repo.resolve(strict=True)
    out = args.out.resolve()
    require(not out.is_relative_to(args.repo), "Build evidence output must be outside the locked checkout.")
    commit = args.commit or git(args.repo, args.git, "rev-parse", "HEAD").decode().strip()
    before = snapshot(args.repo, args.git, commit)
    _, _, source = committed_source(args.repo, args.git, commit)
    java = args.jdk.resolve(strict=True) / "bin" / ("java.exe" if os.name == "nt" else "java")
    sdk = args.sdk.resolve(strict=True)
    versions = toolchain(args.repo, commit, args.git, java)
    build_tools = sdk / "build-tools" / versions["androidBuildTools"]
    require(build_tools.is_dir(), f"Missing locked Android Build Tools {versions['androidBuildTools']}.")
    out.mkdir(parents=True)
    write_json(out / "source-before.json", before)
    env = dict(os.environ, JAVA_HOME=str(java.parent.parent), ANDROID_HOME=str(sdk), ANDROID_SDK_ROOT=str(sdk))
    gradlew = args.repo / ("gradlew.bat" if os.name == "nt" else "gradlew")
    gradle_args = gradle_arguments(args.mode, args.offline, getattr(args, "abis", ()))
    started = now()
    log = out / "gradle.log"
    run_logged([gradlew, *gradle_args], log, cwd=args.repo, env=env)
    completed = now()
    after = snapshot(args.repo, args.git, commit)
    write_json(out / "source-after.json", after)
    evidence = dict(schemaVersion=1, gitCommit=commit, gitTree=before["gitTree"],
                    sourceManifestSha256=before["sourceManifestSha256"],
                    sourceBefore=before, sourceAfter=after, toolchain=versions, gradleArguments=gradle_args,
                    startedAt=started, completedAt=completed, buildLog={"file": log.name, "sha256": sha256(log)})
    finish = finish_website if args.mode == "website" else finish_play
    finish(args, out, source["versionName"], source["versionCode"], build_tools, java, evidence)
    print(f"PASS: private {args.mode} candidate and static evidence written to {out}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest="mode", required=True)
    for name in ("website", "play"):
        mode = modes.add_parser(name)
        for option in ("repo", "jdk", "sdk", "out"):
            mode.add_argument(f"--{option}", type=Path, required=True)
        mode.add_argument("--commit", help="Locked Git commit. Defaults to the checkout HEAD.")
        mode.add_argument("--git", default="git")
        mode.add_argument("--offline", action="store_true")
    play = modes.choices["play"]
    for option in ("bundletool", "qa-keystore", "qa-store-pass-file", "qa-key-pass-file"):
        play.add_argument(f"--{option}", type=Path, required=True)
    for option in ("qa-key-alias", "upload-signer", "qa-signer"):
        play.add_argument(f"--{option}", required=True)
    play.add_argument("--device-sdk", type=int, default=36, help="SDK profile of the locally generated QA splits.")
    play.add_argument("--abis", default=",".join(ABIS), help="Comma-separated ABI set for this Play candidate.")
    args = parser.parse_args()
    try:
        if args.mode == "play":
            args.abis = play_abis(args.abis)
            require(all(SHA256.fullmatch(pin) for pin in (args.upload_signer, args.qa_signer)),
                    "Expected lowercase SHA-256 certificate fingerprints for Play upload and local split APKs.")
            for name in ("bundletool", "qa_keystore", "qa_store_pass_file", "qa_key_pass_file"):
                path = getattr(args, name).resolve(strict=True)
                require(path.is_file(), f"Expected a file for {name}.")
                setattr(args, name, path)
        build(args)
    except (ValueError, OSError, KeyError, TypeError, subprocess.SubprocessError) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
