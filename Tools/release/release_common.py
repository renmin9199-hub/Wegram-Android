"""Shared release identities and fail-closed validation primitives."""

import hashlib
import json
import os
import re
import subprocess
import tempfile
from datetime import datetime, timezone
from pathlib import Path

REPOSITORY = "renmin9199-hub/Wegram-Android"
GITHUB = f"https://github.com/{REPOSITORY}"
PACKAGE = "app.wegram.android.beta"
# Independently confirmed on the signed, publicly released 73209 APK.
SIGNER = "6f8b2ec945507213ceb07e5f1adef81c53ed7cbe430f3fb4113e823a22ff86d3"
ABI = "arm64-v8a"
APK_ABIS = {
    ABI: (ABI,),
    "armeabi-v7a": ("armeabi-v7a",),
    "x86_64": ("x86_64",),
    "x86": ("x86",),
    "universal": (ABI, "armeabi-v7a", "x86_64", "x86"),
}
SOURCE_MANIFEST = "WEGRAM_SOURCE_MANIFEST.json"
SHA256 = re.compile(r"[0-9a-f]{64}\Z")
GIT_ID = re.compile(r"[0-9a-f]{40}\Z")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def read_json(path):
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))


def write_json(path, value, *, compact=False):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", newline="\n", dir=path.parent, delete=False) as out:
        temp = Path(out.name)
    try:
        with temp.open("w", encoding="utf-8", newline="\n") as out:
            json.dump(value, out, ensure_ascii=False, indent=None if compact else 2, separators=(",", ":") if compact else None)
            out.write("\n")
        os.replace(temp, path)
    finally:
        temp.unlink(missing_ok=True)


def sha256(path):
    with Path(path).open("rb") as source:
        return hashlib.file_digest(source, "sha256").hexdigest()


def read_time(value):
    require(isinstance(value, str), "Missing timestamp.")
    time = datetime.fromisoformat(value.replace("Z", "+00:00"))
    require(time.tzinfo is not None, "Timestamp must include a timezone.")
    return time


def now():
    return datetime.now(timezone.utc).isoformat()


def run(*args):
    output = subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=180)
    if output.returncode:
        message = output.stderr.decode("utf-8", errors="replace").splitlines()
        detail = message[0] if message else f"exit {output.returncode}"
        raise ValueError(f"{Path(args[0]).name} {args[1]} failed: {detail}")
    return output.stdout


def git(repo, executable, *args):
    return run(executable, "-c", f"safe.directory={repo.as_posix()}", "-c", "core.longpaths=true",
               "--no-optional-locks", "-C", repo, *args)


def package_name(version, code, build_type='release', diagnostic=False):
    suffix = '-diagnostics' if diagnostic else '-developer' if build_type == 'wegramDev' else ''
    return f"Wegram-{version}-{code}-arm64{suffix}.apk"


def architecture_apk_name(version, code, abi):
    if abi == ABI:
        return package_name(version, code)
    suffix = {'armeabi-v7a': 'arm32', 'x86_64': 'x86_64', 'x86': 'x86', 'universal': 'universal'}[abi]
    return f"Wegram-{version}-{code}-{suffix}.apk"


def check_architecture_downloads(manifest):
    downloads = manifest.get('architectureDownloads', [])
    require(isinstance(downloads, list), "Invalid architecture download list.")
    if not downloads:
        return
    require(manifest['releaseChannel'] == 'public-beta', "Only public releases may declare architecture download URLs.")
    seen = set()
    for artifact in downloads:
        require(isinstance(artifact, dict) and set(artifact) == {'abi', 'apkFileName', 'apkSize', 'apkSha256', 'downloadUrl'},
                "Invalid architecture download entry.")
        abi = artifact['abi']
        require(abi in APK_ABIS and abi != ABI and abi not in seen, "Unknown or duplicate alternate ABI.")
        seen.add(abi)
        basename = architecture_apk_name(manifest['versionName'], manifest['versionCode'], abi)
        require(artifact['apkFileName'] == basename and
                artifact['downloadUrl'] == f"{GITHUB}/releases/download/{manifest['releaseTag']}/{basename}" and
                type(artifact['apkSize']) is int and artifact['apkSize'] > 0 and
                SHA256.fullmatch(artifact['apkSha256']), "Alternate APK identity, digest or URL differs from the release.")


def release_identity(channel, version, code, commit):
    public = channel == "public-beta"
    tag = f"v{version}-beta.{code}" if public else None
    return {
        "releaseTag": tag,
        "releaseTitle": f"Wegram {version} ({code}) Public Beta" if public else None,
        "downloadUrl": f"{GITHUB}/releases/download/{tag}/{package_name(version, code)}" if public else None,
        "sourceUrl": f"{GITHUB}/tree/{commit}",
    }


def check_notes(notes):
    require(isinstance(notes, dict) and set(notes) == {"en", "zh"}, "Bilingual release notes are required.")
    require(all(isinstance(value, str) and value and value.strip() == value and "<!--" not in value
                for value in notes.values()), "Release notes must be nonempty and may not contain HTML comments.")


def format_release_notes(manifest):
    m = manifest
    alternate_assets = ''.join(
        f"{item['abi']}: {item['apkFileName']} ({item['apkSize']} bytes)\nSHA-256: {item['apkSha256']}\n"
        for item in m.get('architectureDownloads', [])
    )
    return (f"Version: {m['versionName']} ({m['versionCode']})\n"
            f"APK: {m['apkFileName']} ({m['apkSize']} bytes)\n"
            f"SHA-256: {m['apkSha256']}\n"
            f"{alternate_assets}"
            f"Signing certificate SHA-256: {m['signingCertificateSha256']}\n"
            f"Source: {m['sourceUrl']}\n\n"
            f"## English\n{m['releaseNotes']['en']}\n\n## 中文\n{m['releaseNotes']['zh']}\n")


def check_manifest(m):
    require(m['schemaVersion'] == 1 and m['releaseChannel'] in ('test', 'public-beta'), "Invalid manifest schema or channel.")
    require(GIT_ID.fullmatch(m['gitCommit']) and GIT_ID.fullmatch(m['gitTree']), "Invalid locked Git identity.")
    for key in ('sourceManifestSha256', 'buildEvidenceSha256', 'apkSha256', 'signingCertificateSha256'):
        require(SHA256.fullmatch(m[key]), f"Invalid {key}.")
    for key in ('architectureReportSha256', 'architectureRuntimeSha256'):
        if key in m:
            require(SHA256.fullmatch(m[key]), f"Invalid {key}.")
    if 'architectureDownloads' in m:
        require('architectureReportSha256' in m and 'architectureRuntimeSha256' in m,
                "Architecture downloads require signed build and runtime evidence.")
    require(re.fullmatch(r"\d+\.\d+\.\d+", m['versionName']) and type(m['versionCode']) is int
            and 0 < m['versionCode'] <= 2100000000, "Invalid Android version.")
    require(type(m['apkSize']) is int and m['apkSize'] > 0, "Invalid APK size.")
    require(m['packageName'] == PACKAGE and m['signingCertificateSha256'] == SIGNER and m['abi'] == ABI,
            "Unexpected production package, signing identity or ABI.")
    require(type(m['minSdk']) is int and type(m['targetSdk']) is int and 0 < m['minSdk'] <= m['targetSdk'], "Invalid SDK range.")
    require(type(m['diagnosticEnabled']) is bool and m['buildType'] in ('release', 'wegramDev'), "Invalid build variant metadata.")
    require(m['apkFileName'] == package_name(m['versionName'], m['versionCode'], m['buildType'], m['diagnosticEnabled']),
            "APK filename differs from Android version or variant.")
    require(all(m[key] == value for key, value in release_identity(m['releaseChannel'], m['versionName'],
            m['versionCode'], m['gitCommit']).items()), "Release title, tag or source/download URL differs from the canonical identity.")
    check_architecture_downloads(m)
    check_notes(m['releaseNotes'])
    build_time = read_time(m['buildTime'])
    if m['releaseChannel'] == 'public-beta':
        require(m['buildType'] == 'release' and not m['diagnosticEnabled'], "Only a standard Release build can be public.")
        if m['releaseTime'] is not None:
            require(read_time(m['releaseTime']) >= build_time, "Release time precedes build completion.")
    else:
        require(m['releaseTime'] is None, "An internal candidate cannot have a public release time.")
