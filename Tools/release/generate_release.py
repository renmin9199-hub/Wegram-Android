"""Generate version records before committing, and release metadata after signing."""

import argparse
from pathlib import Path
import re
import sys
from zipfile import BadZipFile

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from apk_release import inspect_apk
from architecture_release import check_matrix, downloads_for_release, runtime_acceptance
from release_common import ABI, check_manifest, format_release_notes, git, read_json, read_time, release_identity, require, sha256, write_json
from source_release import committed_source, prepare_source, snapshot


def evidence_manifest(repo, git_tool, evidence_path, facts, channel, *, architecture_report=None, abi_runtime=None):
    evidence = read_json(evidence_path)
    require(evidence['schemaVersion'] == 1, "Unsupported build evidence schema.")
    commit = evidence['gitCommit']
    tree, catalog_sha, source = committed_source(repo, git_tool, commit)
    require(evidence['gitTree'] == tree and evidence['sourceManifestSha256'] == catalog_sha,
            "Build evidence Git tree or source catalog digest differs from the locked commit.")
    require(facts['versionName'] == source['versionName'] and facts['versionCode'] == source['versionCode'],
            "APK and committed Gradle/source versions differ.")
    start, finish = read_time(evidence['startedAt']), read_time(evidence['completedAt'])
    before, after = evidence['sourceBefore'], evidence['sourceAfter']
    snapshot_fields = ('schemaVersion', 'gitCommit', 'gitTree', 'sourceManifestSha256', 'inventorySha256', 'pathsVerified', 'bytesVerified')
    expected = (1, commit, tree, catalog_sha, catalog_sha, len(source['files']) + 1, before['bytesVerified'])
    require(tuple(before[key] for key in snapshot_fields) == tuple(after[key] for key in snapshot_fields) == expected
            and type(before['bytesVerified']) is int and before['bytesVerified'] > sum(row['bytes'] for row in source['files']),
            "Before/after build source snapshots differ, are incomplete, or do not verify the locked tree.")
    require(read_time(before['checkedAt']) <= start < finish <= read_time(after['checkedAt']),
            "Raw source snapshots do not bracket the recorded build.")

    require(evidence['buildType'] == facts['buildType'] and evidence['diagnosticEnabled'] is facts['diagnosticEnabled'],
            "Final APK diagnostics or variant differs from build evidence.")
    require(evidence['apk'] == dict(fileName=facts['apkFileName'], size=facts['apkSize'], sha256=facts['apkSha256']),
            "Final APK differs from the signed build evidence.")
    args = evidence['gradleArguments']
    task = ':TMessagesProj_App:assembleAfatRelease' if facts['buildType'] == 'release' else ':TMessagesProj_App:assembleAfatWegramDev'
    require(isinstance(args, list) and all(isinstance(arg, str) for arg in args) and args[0] == task,
            "Build evidence does not contain the complete Gradle invocation.")
    matrix = 'architectureReportSha256' in evidence
    for property_name, expected_value, allow_absent in (
        ('wegramPublicBeta', 'true', False),
        ('wegramWebsiteApkMatrix', 'true' if matrix else None, not matrix),
        ('wegramOfficialRelease', 'true', not matrix),
        ('android.injected.build.abi', None if matrix else ABI, matrix),
        ('android.injected.testOnly', 'false', False),
        ('wegramGlassDiagnostics', str(facts['diagnosticEnabled']).lower(), not facts['diagnosticEnabled']),
        ('wegramDev', str(facts['buildType'] == 'wegramDev').lower(), facts['buildType'] != 'wegramDev'),
    ):
        prefix = f'-P{property_name}='
        values = [arg[len(prefix):] for arg in args if arg.startswith(prefix)]
        require((expected_value is not None and values == [expected_value]) or (allow_absent and not values),
                f"Incorrect Gradle release property {property_name}.")
    tools = evidence['toolchain']
    tool_fields = ('jdk', 'gradle', 'androidBuildTools', 'compileSdk', 'ndk', 'cmake')
    require(all(isinstance(tools[key], (str, int)) and str(tools[key]).strip() for key in tool_fields), "Incomplete build toolchain evidence.")
    wrapper = git(repo, git_tool, 'show', f'{commit}:gradle/wrapper/gradle-wrapper.properties').decode()
    app = git(repo, git_tool, 'show', f'{commit}:TMessagesProj_App/build.gradle').decode()
    checks = ((wrapper, r'gradle-([\d.]+)-(?:bin|all)\.zip', 'gradle'),
              (app, r"\bbuildToolsVersion\b\s*(?:[=(]\s*)?[\"']([\d.]+)[\"']", 'androidBuildTools'),
              (app, r'\bcompileSdk(?:Version)?\b\s*(?:[=(]\s*)?(\d+)', 'compileSdk'),
              (app, r"\bndkVersion\b\s*(?:[=(]\s*)?[\"']([\d.]+)[\"']", 'ndk'),
              (app, r"(?s)\bcmake\s*\{.*?\bversion\b\s*(?:[=(]\s*)?[\"']([\d.]+)[\"']", 'cmake'))
    for code, pattern, key in checks:
        declared = re.search(pattern, code)
        require(declared and declared[1] == str(tools[key]), f"Observed toolchain differs from locked configuration: {key}.")
    for name in ('minSdk', 'targetSdk'):
        declared = re.search(rf'\b{name}(?:Version)?\b\s*(?:[=(]\s*)?(\d+)', app)
        require(declared and int(declared[1]) == facts[name], f"APK {name} differs from the locked Gradle configuration.")
    log_name = evidence['buildLog']['file']
    require(log_name == Path(log_name).name and '/' not in log_name and '\\' not in log_name and ':' not in log_name,
            "Build log must be a sibling of its evidence file.")
    log_path = evidence_path.parent / log_name
    require(sha256(log_path) == evidence['buildLog']['sha256'], "Gradle log digest differs from build evidence.")
    raw = log_path.read_bytes()
    log = raw.decode('utf-16' if raw.startswith((b'\xff\xfe', b'\xfe\xff')) else 'utf-8-sig', errors='replace')
    require(re.search(r'^BUILD SUCCESSFUL\b', log, re.M) and not re.search(r'^BUILD FAILED\b', log, re.M),
            "Raw Gradle log does not record a successful build.")

    manifest = dict(schemaVersion=1, releaseChannel=channel, gitCommit=commit, gitTree=tree,
                    sourceManifestSha256=catalog_sha, buildEvidenceSha256=sha256(evidence_path),
                    buildTime=evidence['completedAt'], releaseTime=None, releaseNotes=source['releaseNotes'], **facts)
    manifest.update(release_identity(channel, facts['versionName'], facts['versionCode'], commit))
    if matrix:
        require(facts['buildType'] == 'release' and not facts['diagnosticEnabled'],
                "Architecture APKs require the standard website release variant.")
        matrix_path = architecture_report or evidence_path.with_name('architecture-report.json')
        matrix_sha = sha256(matrix_path)
        require(matrix_sha == evidence['architectureReportSha256'], "Architecture report differs from build evidence.")
        report = read_json(matrix_path)
        require(report['schemaVersion'] == 1 and report['staticStatus'] == 'PASS' and report['gitCommit'] == commit,
                "Architecture report does not verify the locked commit.")
        artifacts = report['artifacts']
        check_matrix(artifacts, facts['versionName'], facts['versionCode'])
        require(all(artifacts[0].get(key) == value for key, value in facts.items()),
                "ARM64 APK differs from the architecture report.")
        manifest['architectureReportSha256'] = matrix_sha
        if abi_runtime is not None:
            require(channel == 'public-beta', "Architecture download approval is only needed for public releases.")
            manifest['architectureRuntimeSha256'] = sha256(abi_runtime)
            manifest['architectureDownloads'] = downloads_for_release(manifest, artifacts, read_json(abi_runtime))
    else:
        require(architecture_report is None and abi_runtime is None, "Architecture reports require a signed matrix build.")
    check_manifest(manifest)
    return manifest


def github_asset_inventory(manifest):
    """Exactly the signed, release-approved APKs, in release order."""
    return {'releaseTag': manifest['releaseTag'], 'assets': [
        {'fileName': item['apkFileName'], 'size': item['apkSize'], 'sha256': item['apkSha256']}
        for item in [manifest, *manifest.get('architectureDownloads', [])]
    ]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_subparsers(dest='mode', required=True)
    for mode in ('source', 'snapshot', 'finalize'):
        command = modes.add_parser(mode)
        command.add_argument('--repo', type=Path, required=True)
        command.add_argument('--git', default='git')
        if mode == 'source':
            command.add_argument('--notes', type=Path, required=True)
        else:
            command.add_argument('--out', type=Path, required=True)
    modes.choices['snapshot'].add_argument('--commit')
    final = modes.choices['finalize']
    for key in ('apk', 'build-tools', 'evidence'):
        final.add_argument('--' + key, type=Path, required=True)
    final.add_argument('--java')
    final.add_argument('--channel', choices=('test', 'public-beta'), required=True)
    final.add_argument('--release-notes-out', type=Path)
    final.add_argument('--abi-runtime', type=Path, help="Runtime evidence for the signed architecture APKs")
    final.add_argument('--github-assets-out', type=Path, help="Write the exact APK attachment inventory for this public release")
    public = modes.add_parser('record-publication', help="Record GitHub's observed publication time after remote binary verification")
    for key in ('manifest', 'receipt', 'out'):
        public.add_argument('--' + key, type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.mode == 'record-publication':
            manifest, receipt = read_json(args.manifest), read_json(args.receipt)
            check_manifest(manifest)
            require(manifest['releaseChannel'] == 'public-beta' and manifest['releaseTime'] is None and
                    receipt['manifestSha256'] == sha256(args.manifest) and receipt['mode'] == 'public' and
                    receipt['publicPhase'] == 'github' and receipt['status'] == 'PASS', "Missing matching GitHub audit receipt.")
            manifest['releaseTime'] = receipt['checks']['github']['publishedAt']
            check_manifest(manifest)
            require(manifest['releaseTime'] is not None, "Missing GitHub publication timestamp.")
            write_json(args.out, manifest)
            return 0
        repo = args.repo.resolve(strict=True)
        if args.mode == 'source':
            print(prepare_source(repo, args.git, read_json(args.notes)))
        elif args.mode == 'snapshot':
            commit = args.commit or git(repo, args.git, 'rev-parse', 'HEAD').decode().strip()
            write_json(args.out, snapshot(repo, args.git, commit))
        else:
            facts = inspect_apk(args.apk, args.build_tools, args.java)
            manifest = evidence_manifest(repo, args.git, args.evidence, facts, args.channel, abi_runtime=args.abi_runtime)
            if args.release_notes_out or args.github_assets_out:
                require(args.channel == 'public-beta', "GitHub output requires the public-beta channel.")
            if args.github_assets_out and 'architectureReportSha256' in manifest:
                matrix = read_json(args.evidence.with_name('architecture-report.json'))
                require(args.abi_runtime and ABI in runtime_acceptance(matrix['artifacts'], read_json(args.abi_runtime)),
                        "GitHub assets require ARM64 runtime evidence for a website architecture matrix.")
            write_json(args.out, manifest)
            if args.release_notes_out:
                args.release_notes_out.write_text(format_release_notes(manifest), encoding='utf-8', newline='\n')
            if args.github_assets_out:
                write_json(args.github_assets_out, github_asset_inventory(manifest))
    except (ValueError, OSError, KeyError, TypeError, IndexError, BadZipFile) as error:
        print(f"FAIL: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
