"""Gate a local build or verify public delivery without publishing anything."""

import argparse
from pathlib import Path
import shutil
import subprocess
import sys
from zipfile import BadZipFile

# The existing Windows build uses embedded Python without the script directory on sys.path.
if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from apk_release import inspect_apk
from generate_release import evidence_manifest
from public_release import verify_github, verify_preflight, verify_public
from release_common import REPOSITORY, check_manifest, git, now, read_json, require, sha256, write_json

CONFIG = Path(__file__).with_name('public-config.json')


def run_forwarding_regression(repo, java):
    executable = shutil.which(java or 'java')
    require(executable, "A local JDK is required for forwarding regression.")
    jdk = Path(executable).resolve(strict=True).parent.parent
    subprocess.run([sys.executable, '-B', str(repo / 'Tools/tests/run_forwarding_regressions.py'), '--jdk', str(jdk)],
                   cwd=repo, check=True)


def check_release(args, report):
    m = read_json(args.manifest)
    report['manifestSha256'] = sha256(args.manifest)
    check_manifest(m)
    report['versionCode'] = m['versionCode']
    report['releaseChannel'] = m['releaseChannel']
    report['checks']['manifest'] = 'PASS'

    def inspect(apk):
        return inspect_apk(apk, args.build_tools, args.java)

    if args.mode != 'public':
        require(args.apk and args.repo and args.evidence, "Local/preflight verification requires APK, source repo and build evidence.")
        repo = args.repo.resolve(strict=True)
        facts = inspect(args.apk)
        report['checks']['binary'] = facts
        derived = evidence_manifest(repo, args.git, args.evidence, facts, m['releaseChannel'])
        require(m == derived, "Manifest differs from the independently verified APK, source and build evidence.")
        report['checks']['buildEvidence'] = 'PASS'
        if args.mode == 'local':
            return
        if tag := m['releaseTag']:
            require(not git(repo, args.git, 'tag', '--list', tag).strip(), "Preflight refuses an existing local release tag.")

    config = read_json(args.public_config)
    required = read_json(CONFIG)
    require(config['repository'] == REPOSITORY and set(required['websitePages']) <= set(config['websitePages']),
            "The configured release repository or public website inventory is incomplete.")
    if args.mode == 'public' and args.public_phase == 'all':
        require(config.get('updateFeed') == required['updateFeed'],
                "The public release gate must verify the configured application update feed.")
    if args.mode == 'preflight':
        report['checks']['preflight'] = verify_preflight(m, config=config)
        require(git(repo, args.git, 'rev-parse', 'HEAD').decode().strip() == m['gitCommit']
                and not git(repo, args.git, 'status', '--porcelain').strip(),
                "Forwarding regression requires the clean locked build checkout.")
        run_forwarding_regression(repo, args.java)
        report['checks']['forwardingHostRegression'] = 'PASS'
    elif args.public_phase == 'github':
        report['checks']['github'] = verify_github(m, config=config, inspect_apk=inspect)
    else:
        report['checks']['public'] = verify_public(m, config=config, inspect_apk=inspect)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('mode', choices=('local', 'preflight', 'public'))
    parser.add_argument('--manifest', type=Path, required=True)
    parser.add_argument('--repo', type=Path)
    parser.add_argument('--git', default='git')
    parser.add_argument('--apk', type=Path)
    parser.add_argument('--evidence', type=Path)
    parser.add_argument('--build-tools', type=Path, required=True)
    parser.add_argument('--java')
    parser.add_argument('--json-out', type=Path, required=True)
    parser.add_argument('--public-config', type=Path, default=CONFIG)
    parser.add_argument('--public-phase', choices=('github', 'all'), default='all')
    args = parser.parse_args()
    report = dict(schemaVersion=1, mode=args.mode, publicPhase=args.public_phase if args.mode == 'public' else None,
                  status='FAIL', checkedAt=now(), checks={})
    try:
        check_release(args, report)
        report['status'] = 'PASS'
    except (ValueError, OSError, KeyError, TypeError, IndexError, subprocess.SubprocessError, BadZipFile) as error:
        report['error'] = str(error)
    write_json(args.json_out, report)
    if report['status'] != 'PASS':
        print(f"FAIL: {report['error']}", file=sys.stderr)
        return 1
    print(f"PASS: {args.mode} Wegram {report['versionCode']}")
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
