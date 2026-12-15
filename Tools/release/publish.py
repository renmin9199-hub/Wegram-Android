"""Manual website release of a signed candidate. The default is entirely offline."""
import argparse
from contextlib import contextmanager
import os
from pathlib import Path
import subprocess
import sys
from uuid import uuid4

TOOLS = Path(__file__).resolve().parent
if __name__ == '__main__':
    sys.path.insert(0, str(TOOLS))

from github_publish import candidate_assets, publish_github
from release_common import ABI, check_manifest, git, read_json, require, sha256, write_json
from verify_release import apk_xml, check_website_manifest


@contextmanager
def exclusive(path):
    # Advisory OS lock, released even if the process is killed. All versions share it.
    with path.open('a+b') as stream:
        try:
            if os.name == 'nt':
                import msvcrt
                stream.seek(0)
                msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as exc:
            raise ValueError('Another Wegram publication is running or the release lock is unavailable.') from exc
        yield


def require_preflight(path, manifest, digest):
    # A second preflight must refuse an existing tag. Only reuse the original PASS.
    receipt = read_json(path)
    checks = receipt['checks']
    proof = checks['preflight']
    require(receipt['mode'] == 'preflight' and receipt['status'] == 'PASS'
            and receipt['manifestSha256'] == digest and receipt['versionCode'] == manifest['versionCode']
            and receipt['releaseChannel'] == manifest['releaseChannel']
            and checks['manifest'] == checks['buildEvidence'] == checks['signedWebsiteManifest']
            == checks['forwardingHostRegression'] == 'PASS'
            and proof['githubMainCommit'] == manifest['gitCommit']
            and proof['githubSourceVerified'] is True and proof['targetTagAvailable'] is True
            and proof['priorPublicVersionCode'] < manifest['versionCode'],
            'Missing original successful preflight for this exact manifest.')


class Publication:
    def __init__(self, args):
        self.args = args
        self.bundle = args.bundle.resolve(strict=True)
        self.repo = args.repo.resolve(strict=True)
        self.original = self.bundle / 'release-manifest.json'
        self.digest = sha256(self.original)
        self.manifest = m = read_json(self.original)
        check_manifest(m)
        require(m['releaseChannel'] == 'public-beta' and m['releaseTime'] is None,
                'Supply the original, unpublished public-beta candidate, not a test or timestamped manifest.')
        # Keep website asset paths below the Windows legacy path limit. The
        # directory prefix is for navigation only, the full digest binds state.
        self.state = args.state_root.resolve() / f"{m['versionCode']}-{self.digest[:16]}"
        for source in (self.bundle, self.repo, args.site_project.resolve()):
            require(not self.state.is_relative_to(source), 'Release state must live outside source and candidate folders.')
        self.audit = self.state / ('run-' + uuid4().hex[:16])
        self.final = self.state / 'published-site-bundle'
        self.env = os.environ.copy()
        self.env.update(JAVA_HOME=str(args.java.parent.parent), GIT_OPTIONAL_LOCKS='0',
                        PYTHONDONTWRITEBYTECODE='1', PYTHONUTF8='1',
                        PATH=os.pathsep.join([str(args.java.parent), str(args.git.parent), self.env['PATH']]))

    def unchanged(self):
        require(sha256(self.original) == self.digest, 'Candidate manifest changed during publication.')

    def tool(self, script, *args):
        self.unchanged()
        subprocess.run([sys.executable, '-B', str(TOOLS / script), *map(str, args)],
                       env=self.env, check=True, timeout=1800, cwd=self.audit)

    def gate(self, stage, manifest=None, output=None):
        public = stage.startswith('public-')
        result = output or self.audit / (stage + '-verification.json')
        file = manifest or self.original
        flags = ['--manifest', file, '--git', self.args.git, '--java', self.args.java,
                 '--build-tools', self.args.build_tools, '--json-out', result]
        if public:
            flags += ['--public-phase', stage.removeprefix('public-')]
        else:
            flags += ['--repo', self.repo, '--evidence', self.bundle / 'build-evidence.json',
                      '--apk', self.bundle / self.manifest['apkFileName']]
            if 'architectureRuntimeSha256' in self.manifest:
                flags += ['--abi-runtime', self.bundle / 'abi-runtime.json']
        self.tool('verify_release.py', 'public' if public else stage, *flags)
        data = read_json(result)
        require(data['status'] == 'PASS' and data['manifestSha256'] == sha256(file),
                'Verification receipt does not match its input.')
        return result

    def local(self):
        self.audit.mkdir(parents=True)
        identity = self.state / 'candidate.json'
        if identity.exists():
            require(read_json(identity)['manifestSha256'] == self.digest, 'Conflicting candidate identity.')
        else:
            write_json(identity, dict(manifestSha256=self.digest, commit=self.manifest['gitCommit']))
        m = self.manifest
        print(f"Candidate {m['versionCode']}  {m['gitCommit']}\nEvidence: {self.audit}", flush=True)
        require(git(self.repo, self.args.git, 'rev-parse', 'HEAD').decode().strip() == m['gitCommit']
                and not git(self.repo, self.args.git, 'status', '--porcelain', '--untracked-files=all').strip(),
                'Use the clean build checkout at the exact candidate commit. Do not commit the current worktree.')
        self.gate('local')
        aapt = self.args.build_tools / ('aapt2.exe' if os.name == 'nt' else 'aapt2')
        check_website_manifest(apk_xml(aapt, self.bundle / m['apkFileName']))
        if 'architectureReportSha256' in m:
            approved = read_json(self.audit / 'local-verification.json')['checks']['architectureMatrix']['runtimeApproved']
            require(ABI in approved, 'The architecture matrix requires ARM64 runtime acceptance before publishing.')
        print('Attachments:', ', '.join(candidate_assets(self.bundle, m)), flush=True)
        self.unchanged()

    def preflight(self):
        receipt = self.gate('preflight')
        require_preflight(receipt, self.manifest, self.digest)
        write_json(self.state / 'preflight-verification.json', read_json(receipt))

    def resume_preflight(self):
        self.unchanged()
        receipt = self.state / 'preflight-verification.json'
        if not receipt.is_file():
            receipt = self.bundle / receipt.name
        require_preflight(receipt, self.manifest, self.digest)
        print('Reusing the original pre-tag preflight.', flush=True)

    def handoff(self):
        # The source manifest must keep releaseTime=null. Timestamp a separate copy
        # using the observed GitHub time and bind a new receipt to those exact bytes.
        replay = self.args.replay
        if replay:
            first = replay / 'initial-github-verification.json'
            if not first.is_file():
                first = self.bundle / 'public-github-verification.json'
        else:
            first = self.gate('public-github')
        observed = self.audit / 'observed-manifest.json'
        self.tool('generate_release.py', 'record-publication', '--manifest', self.original,
                  '--receipt', first, '--out', observed)
        parent = replay or self.final
        target = parent / 'release-manifest.json'
        if not replay and not target.exists():
            parent.mkdir(parents=True, exist_ok=True)
            observed.replace(target)
        else:
            require(sha256(observed) == sha256(target), 'Published manifest differs. Refusing to overwrite it.')
        receipt = parent / 'public-github-verification.json'
        if not replay:
            proof = self.gate('public-github', target, self.audit / 'timestamped-github-verification.json')
            write_json(parent / 'initial-github-verification.json', read_json(first))
            write_json(receipt, read_json(proof))
        return target, receipt

    def execute(self):
        self.local()
        args = self.args
        sys.path.insert(0, str(args.site_project.resolve(strict=True)))
        import publish_site as website
        website.check_source(self.repo, self.manifest)
        if not (args.apply or args.verify_only or args.replay):
            print('PASS offline. No push, tag, upload or deployment. Use -Apply only after device acceptance.')
            return
        if args.apply:
            require(args.gh and args.gh.is_file() and args.gh_config and args.gh_config.is_dir()
                    and args.pages_runtime and args.pages_runtime.is_dir(),
                    'Publishing requires the existing GitHub CLI and Pages runtime.')
            self.env['GH_CONFIG_DIR'] = str(args.gh_config.resolve())
            self.unchanged()
            publish_github(repo=self.repo, bundle=self.bundle, manifest=self.manifest, git=args.git,
                           gh=args.gh, env=self.env, state_dir=self.state, run_preflight=self.preflight,
                           resume_preflight=self.resume_preflight)
        target, receipt = self.handoff()
        final_hash = sha256(target)
        dist = website.stage(target, receipt, self.audit)
        if args.replay:
            print('PASS offline replay:', dist)
            return

        def verify():
            require(sha256(target) == final_hash, 'Final release metadata changed.')
            self.gate('public-all', target)
            website.verify_live(dist, read_json(target))

        if args.apply:
            website.publish(dist, target, final_hash, self.state, args.pages_runtime, verify)
        else:
            verify()
        print('PASS GitHub, public downloads, site and app update feed:', target)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for arg in ('bundle', 'repo', 'site-project', 'state-root', 'git', 'java', 'build-tools'):
        parser.add_argument('--' + arg, type=Path, required=True)
    parser.add_argument('--pages-runtime', type=Path)
    parser.add_argument('--gh', type=Path)
    parser.add_argument('--gh-config', type=Path)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument('--apply', action='store_true', help='Publish the accepted candidate to GitHub and the production website.')
    mode.add_argument('--verify-only', action='store_true', help='Anonymous public readback only, no uploads.')
    mode.add_argument('--replay', type=Path, help='Offline rehearsal using the timestamped manifest and archived receipts.')
    args = parser.parse_args()
    try:
        task = Publication(args)
        args.state_root.mkdir(parents=True, exist_ok=True)
        with exclusive(args.state_root / 'publish.lock'):
            task.execute()
    except (ValueError, OSError, KeyError, TypeError, IndexError, subprocess.SubprocessError, ImportError) as error:
        print('STOP:', error, file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
