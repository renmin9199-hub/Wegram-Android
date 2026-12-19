"""Gate a local build or verify public delivery without publishing anything."""

import argparse
import hashlib
import re
import os
from pathlib import Path
import shutil
import subprocess
import sys
from zipfile import BadZipFile

# The existing Windows build uses embedded Python without the script directory on sys.path.
if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from apk_release import inspect_apk
from architecture_release import inspect_matrix, runtime_acceptance
from generate_release import evidence_manifest
from public_release import verify_github, verify_preflight, verify_public
from release_common import ABI, APK_ABIS, PACKAGE, REPOSITORY, check_manifest, git, now, read_json, require, sha256, write_json
from verify_aab import ANDROID, FALSE_VALUES, apk_xml, resource_values, tool_text

CONFIG = Path(__file__).with_name('public-config.json')


def run_forwarding_regression(repo, java):
    executable = shutil.which(java or 'java')
    require(executable, "A local JDK is required for forwarding regression.")
    jdk = Path(executable).resolve(strict=True).parent.parent
    subprocess.run([sys.executable, '-B', str(repo / 'Tools/tests/run_forwarding_regressions.py'), '--jdk', str(jdk)],
                   cwd=repo, check=True)


# SHA-256 of the approved Direct Android package, project, sender and Firebase application ID.
DIRECT_FIREBASE_IDENTITY = '64873fb71d5028cfaf60f0d7ecd6c8fc7d50fcf46ac1fe2638daf1f65a9360b7'


def check_direct_firebase(xml, dump):
    package = xml.get("package")
    require(package == PACKAGE, "Incorrect website Firebase package.")
    values = []
    resources = re.findall(r'^ +resource 0x[0-9a-fA-F]+ string/(\w+)\b', dump, re.M)
    for key in ("project_id", "gcm_defaultSenderId", "google_app_id", "google_api_key"):
        require(resources.count(key) == 1, f"Missing or duplicate Direct Firebase resource {key}.")
        rows = resource_values(dump, 'string/' + key)
        parsed = re.fullmatch(r'\(\) "([^"]+)"', rows[0].strip()) if len(rows) == 1 else None
        require(parsed, f"Missing or ambiguous Firebase resource {key}.")
        values.append(parsed[1])
    project, sender, app, api = values
    digest = hashlib.sha256('\n'.join((package, project, sender, app)).encode()).hexdigest()
    require(digest == DIRECT_FIREBASE_IDENTITY and api.strip(), "Unexpected Direct Firebase client or sender.")
    app_node = xml.find("application")
    require(app_node is not None, "Missing application.")
    service = [s for s in app_node.findall("service")
               if s.get(ANDROID + "name") == "org.telegram.messenger.GcmPushListenerService"]
    require(len(service) == 1 and service[0].get(ANDROID + "exported") in FALSE_VALUES
            and service[0].get(ANDROID + "enabled") not in FALSE_VALUES
            and any(act.get(ANDROID + "name") == "com.google.firebase.MESSAGING_EVENT"
                    for act in service[0].findall("intent-filter/action")),
            "Website Firebase messaging service missing, disabled or exported.")
    require(any(p.get(ANDROID + "authorities") == package + ".firebaseinitprovider"
                and p.get(ANDROID + "enabled") not in FALSE_VALUES and p.get(ANDROID + "exported") in FALSE_VALUES
                for p in app_node.findall("provider")), "Direct Firebase initialization provider unavailable.")
    flags = {e.get(ANDROID + "name"): e.get(ANDROID + "value") for e in app_node.findall("meta-data")}
    require(flags.get("firebase_analytics_collection_deactivated") in {"true", "1", "0xffffffff", "(type 0x12)0xffffffff"}
            and flags.get("google_analytics_adid_collection_enabled") in FALSE_VALUES,
            "Direct Firebase must keep analytics and advertising ID collection disabled.")


def check_website_manifest(xml):
    install_action = "android.intent.action.INSTALL_PACKAGE"
    has_query = any(
        any(action.get(ANDROID + "name") == install_action for action in intent.findall("action"))
        and any(data.get(ANDROID + "scheme") == "content"
                and data.get(ANDROID + "mimeType") == "application/vnd.android.package-archive"
                for data in intent.findall("data"))
        for intent in xml.findall("queries/intent")
    )
    require(has_query, "Signed website APK is missing its system installer query.")
    push_services = [service for service in xml.findall("application/service")
                     if service.get(ANDROID + "name") == "org.telegram.messenger.GcmPushListenerService"]
    require(len(push_services) == 1 and push_services[0].get(ANDROID + "exported") in FALSE_VALUES,
            "Signed website APK must keep its push service private.")
    maps = [node.get(ANDROID + "value", "").strip() for node in xml.findall("application/meta-data")
            if node.get(ANDROID + "name") == "com.google.android.maps.v2.API_KEY"]
    modes = [node.get(ANDROID + "value", "") for node in xml.findall("application/meta-data")
             if node.get(ANDROID + "name") == "app.wegram.maps.MODE"]
    if modes == ["external"]:
        require(maps in ([], [""]), "External Maps mode must not contain a Maps key.")
    else:
        require(modes == ["embedded"] and len(maps) == 1 and maps[0] and not maps[0].startswith(("$", "@")),
                "Signed website APK is missing its configured Maps metadata.")



def check_release(args, report):
    m = read_json(args.manifest)
    report['manifestSha256'] = sha256(args.manifest)
    check_manifest(m)
    report['versionCode'] = m['versionCode']
    report['releaseChannel'] = m['releaseChannel']
    report['checks']['manifest'] = 'PASS'

    def inspect(apk, *, abi=None):
        if abi is None:
            return inspect_apk(apk, args.build_tools, args.java)
        return inspect_apk(apk, args.build_tools, args.java, expected_abis=APK_ABIS[abi])

    if args.mode != 'public':
        require(args.apk and args.repo and args.evidence, "Local/preflight verification requires APK, source repo and build evidence.")
        repo = args.repo.resolve(strict=True)
        runtime_path = getattr(args, 'abi_runtime', None)
        facts = inspect(args.apk)
        report['checks']['binary'] = facts
        derived = evidence_manifest(repo, args.git, args.evidence, facts, m['releaseChannel'], abi_runtime=runtime_path)
        require(m == derived, "Manifest differs from the independently verified APK, source and build evidence.")
        report['checks']['buildEvidence'] = 'PASS'
        # Earlier shipped APKs predate Direct FCM. Their public readback remains valid.
        arguments = read_json(args.evidence)['gradleArguments']
        if (m['versionCode'] > 74419 and m['releaseChannel'] == 'public-beta') or '-PWEGRAM_FIREBASE_ENABLED=true' in arguments:
            flags = [arg for arg in arguments if arg.startswith('-PWEGRAM_FIREBASE_ENABLED=')]
            require(flags == ['-PWEGRAM_FIREBASE_ENABLED=true'], "Direct release requires explicit FCM enablement.")
            aapt = args.build_tools / ("aapt2.exe" if os.name == "nt" else "aapt2")
            check_direct_firebase(apk_xml(aapt, args.apk), tool_text(aapt, 'dump', 'resources', args.apk))
            report['checks']['directFirebase'] = 'PASS'
        if 'architectureReportSha256' in m:
            matrix_file = args.evidence.with_name('architecture-report.json')
            matrix = inspect_matrix(matrix_file.parent, m['versionName'], m['versionCode'], args.build_tools, args.java)
            matrix['gitCommit'] = m['gitCommit']
            require(matrix == read_json(matrix_file), "Signed APKs differ from the verified architecture report.")
            approved = runtime_acceptance(matrix['artifacts'], read_json(runtime_path)) if runtime_path else set()
            report['checks']['architectureMatrix'] = {'staticStatus': 'PASS', 'runtimeApproved': sorted(approved)}
            if args.mode == 'preflight':
                require(ABI in approved, "A public architecture release requires runtime evidence for the recommended ARM64 APK.")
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
        aapt = args.build_tools / ("aapt2.exe" if os.name == "nt" else "aapt2")
        check_website_manifest(apk_xml(aapt, args.apk))
        report['checks']['signedWebsiteManifest'] = "PASS"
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
    parser.add_argument('--abi-runtime', type=Path)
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
