"""Offline release orchestration with real candidate validation and publication timestamping."""

from contextlib import redirect_stderr, redirect_stdout
from io import StringIO
from pathlib import Path
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import generate_release
import publish
from release_common import SIGNER, read_json, release_identity, sha256, write_json
from test_public_release import ASSET, COMMIT, NAME, TIME, manifest


class PublicationTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name).resolve()
        self.bundle = self.root / 'candidate'
        self.bundle.mkdir()
        (self.bundle / NAME).write_bytes(ASSET)
        self.original = self.bundle / 'release-manifest.json'
        self.m = dict(manifest(None), schemaVersion=1, buildEvidenceSha256='1' * 64,
                      signingCertificateSha256=SIGNER)
        self.m.update(release_identity('public-beta', self.m['versionName'], self.m['versionCode'], COMMIT))
        write_json(self.original, self.m)
        self.digest = sha256(self.original)
        self.state = self.root / 'state' / f"{self.m['versionCode']}-{self.digest[:16]}"
        self.final = self.state / 'published-site-bundle' / self.original.name
        self.events = []
        self.failure = None
        self.head = COMMIT
        self.tag = False

    def tool(self, script, action, *args):
        flags = dict(zip(args[::2], args[1::2]))
        if script == 'generate_release.py':
            self.assertEqual(action, 'record-publication')
            self.assertEqual(flags['--manifest'], self.original)
            self.assertNotEqual(flags['--out'], self.original)
            self.events.append(action)
            with patch.object(sys, 'argv', [script, action, *map(str, args)]):
                self.assertEqual(generate_release.main(), 0)
            return
        self.assertEqual(script, 'verify_release.py')
        file = flags['--manifest']
        step = flags.get('--public-phase', action)
        if step == 'github' and file != self.original:
            step = 'final-github'
        self.events.append(step)
        if step == self.failure:
            raise ValueError('simulated failure')
        checks = dict(manifest='PASS', buildEvidence='PASS', signedWebsiteManifest='PASS',
                      forwardingHostRegression='PASS', github=dict(publishedAt=TIME),
                      preflight=dict(githubMainCommit=COMMIT, githubSourceVerified=True,
                                     targetTagAvailable=True, priorPublicVersionCode=1))
        write_json(flags['--json-out'], dict(mode=action, publicPhase=flags.get('--public-phase'),
                   versionCode=self.m['versionCode'], releaseChannel='public-beta', checks=checks,
                   status='PASS', manifestSha256=sha256(file)))

    def github(self, *, run_preflight, resume_preflight, **kwargs):
        if self.tag:
            resume_preflight()
            self.events.append('resume')
        else:
            self.events.append('sync')
            run_preflight()
            self.tag = True
            self.events.append('release')

    def stage(self, target, receipt, audit):
        self.assertEqual(sha256(self.original), self.digest)
        self.assertEqual(read_json(target), dict(self.m, releaseTime=TIME))
        self.assertEqual(read_json(receipt)['manifestSha256'], sha256(target))
        self.events.append('stage')
        return audit / 'dist'

    def cli(self, *options, expected=0):
        self.events.clear()
        site = SimpleNamespace(check_source=lambda *_: self.events.append('site-source'),
                               stage=self.stage, verify_live=lambda *_: self.events.append('live'),
                               publish=lambda *args: (self.events.append('deploy'), args[-1]()))
        flags = {'bundle': self.bundle, 'state-root': self.root / 'state', 'repo': self.bundle,
                 'site-project': self.bundle, 'gh': self.original, 'gh-config': self.root,
                 'pages-runtime': self.root, 'git': 'git', 'java': 'java', 'build-tools': self.root}
        argv = ['publish.py', *options, *(s for k, v in flags.items() for s in ('--' + k, str(v)))]
        log = StringIO()
        with patch.object(sys, 'argv', argv), patch.object(sys, 'path', sys.path.copy()), \
                patch.dict(sys.modules, publish_site=site), redirect_stdout(log), redirect_stderr(log), \
                patch.object(publish, 'git', side_effect=[self.head.encode(), b'']), \
                patch.object(publish, 'apk_xml'), patch.object(publish, 'check_website_manifest'), \
                patch.object(publish, 'publish_github', self.github), \
                patch.object(publish.Publication, 'tool', self.tool), \
                patch('subprocess.run', side_effect=AssertionError('unexpected process')):
            result = publish.main()
        self.assertEqual(result, expected, log.getvalue())
        return log.getvalue()

    def test_default_is_offline(self):
        self.cli()
        self.assertEqual(self.events, ['local', 'site-source'])
        self.assertFalse(self.final.exists())

    def test_wrong_checkout_and_internal_candidate_stop_before_github(self):
        self.head = 'b' * 40
        self.assertIn('clean build checkout', self.cli('--apply', expected=1))
        self.head = COMMIT
        internal = dict(self.m, releaseChannel='test')
        internal.update(release_identity('test', self.m['versionName'], self.m['versionCode'], COMMIT))
        write_json(self.original, internal)
        self.assertIn('public-beta', self.cli('--apply', expected=1))
        self.assertEqual(self.events, [])

    def test_order_and_read_only_recovery(self):
        self.cli('--apply')
        self.assertEqual(self.events, ['local', 'site-source', 'sync', 'preflight', 'release', 'github',
                         'record-publication', 'final-github', 'stage', 'deploy', 'all', 'live'])
        original_final = sha256(self.final)
        self.cli('--verify-only')
        self.assertEqual(self.events, ['local', 'site-source', 'github', 'record-publication',
                                       'final-github', 'stage', 'all', 'live'])
        self.cli('--replay', str(self.final.parent))
        self.assertEqual(self.events, ['local', 'site-source', 'record-publication', 'stage'])
        self.assertEqual(sha256(self.final), original_final)

    def test_failed_readback_resumes_only_with_matching_preflight(self):
        self.failure = 'github'
        self.cli('--apply', expected=1)
        self.assertNotIn('stage', self.events)
        original = self.state / 'preflight-verification.json'
        proof = read_json(original)
        write_json(original, dict(proof, manifestSha256='0' * 64))
        self.failure = None
        self.assertIn('preflight', self.cli('--apply', expected=1))
        self.assertNotIn('github', self.events)
        write_json(original, proof)
        self.failure = 'final-github'
        self.cli('--apply', expected=1)
        self.assertNotIn('stage', self.events)
        self.failure = None
        self.cli('--apply')
        self.assertEqual(self.events, ['local', 'site-source', 'resume', 'github', 'record-publication',
                                       'final-github', 'stage', 'deploy', 'all', 'live'])


if __name__ == '__main__':
    unittest.main()
