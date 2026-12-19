import copy
import hashlib
import json
import os
from pathlib import Path
import subprocess
import tempfile
import unittest
from unittest.mock import patch
from zipfile import BadZipFile, ZipFile

from apk_release import inspect_apk, inspect_archive
from generate_release import evidence_manifest
from release_common import ABI, APK_ABIS, PACKAGE, SIGNER, architecture_apk_name, git, sha256, write_json
from source_release import committed_source, prepare_source, snapshot


class LocalGateTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.root = Path(cls.temp.name).resolve()
        cls.repo = cls.root / 'src'
        cls.repo.mkdir()
        cls.git = os.environ.get('WEGRAM_TEST_GIT', 'git')
        for args in (('init', '-q'), ('config', 'user.name', 'Fixture'), ('config', 'user.email', 'fixture@example.invalid'),
                     ('config', 'core.autocrlf', 'false'), ('config', 'commit.gpgsign', 'false')):
            git(cls.repo, cls.git, *args)
        for name, content in {
            'CHANGELOG.md': '# Changelog\n\n## 13.2.2 (73209) Public Beta\n\nOriginal historical notes.\n',
            'gradle.properties': 'APP_VERSION_CODE=7390\nAPP_VERSION_NAME=13.2.2\nAPP_PACKAGE=app.wegram.android\n',
            'gradle/wrapper/gradle-wrapper.properties': 'distributionUrl=https://example.org/gradle-8.13-bin.zip\n',
            'TMessagesProj_App/build.gradle': '''compileSdkVersion 36
buildToolsVersion '36.0.0'
minSdkVersion 23
targetSdkVersion 36
ndkVersion '27.2.12479018'
cmake { version '3.22.1' }
afat { abiVersionCode = 9 }
defaultConfig.versionCode * 10 + variant.productFlavors.get(0).abiVersionCode
''',
        }.items():
            path = cls.repo / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding='utf-8', newline='\n')
        git(cls.repo, cls.git, 'add', '.')
        prepare_source(cls.repo, cls.git, dict(en='- Fixture release.', zh='- 示例版本。'))
        git(cls.repo, cls.git, 'add', '.')
        git(cls.repo, cls.git, 'commit', '-qm', 'Fixture source lock')
        cls.commit = git(cls.repo, cls.git, 'rev-parse', 'HEAD').decode().strip()
        before = snapshot(cls.repo, cls.git, cls.commit)
        after = snapshot(cls.repo, cls.git, cls.commit)
        before['checkedAt'], after['checkedAt'] = '2030-01-01T00:00:00Z', '2030-01-01T00:06:00Z'
        cls.apk = cls.root / 'Wegram-13.2.2-73909-arm64.apk'
        cls.apk.write_bytes(b'fixture APK bytes')
        cls.facts = dict(apkFileName=cls.apk.name, apkSize=cls.apk.stat().st_size, apkSha256=sha256(cls.apk),
                         signingCertificateSha256=SIGNER, packageName=PACKAGE, versionCode=73909, versionName='13.2.2',
                         minSdk=23, targetSdk=36, abi=ABI, buildType='release', diagnosticEnabled=False)
        cls.log = cls.root / 'gradle.log'
        cls.log.write_text('BUILD SUCCESSFUL in 4m\n', encoding='utf-8')
        cls.evidence = dict(schemaVersion=1, gitCommit=cls.commit, gitTree=before['gitTree'],
                            sourceManifestSha256=before['sourceManifestSha256'], sourceBefore=before, sourceAfter=after,
                            buildType='release', diagnosticEnabled=False,
                            gradleArguments=[':TMessagesProj_App:assembleAfatRelease', '-PwegramPublicBeta=true',
                                             '-Pandroid.injected.build.abi=arm64-v8a', '-Pandroid.injected.testOnly=false'],
                            toolchain=dict(jdk='21.0.9', gradle='8.13', androidBuildTools='36.0.0', compileSdk=36,
                                           ndk='27.2.12479018', cmake='3.22.1'),
                            startedAt='2030-01-01T00:01:00Z', completedAt='2030-01-01T00:05:00Z',
                            buildLog=dict(file=cls.log.name, sha256=sha256(cls.log)),
                            apk=dict(fileName=cls.facts['apkFileName'], size=cls.facts['apkSize'], sha256=cls.facts['apkSha256']))
        cls.receipt = cls.root / 'evidence.json'

    def build(self, *, facts=None, evidence=None):
        write_json(self.receipt, self.evidence if evidence is None else evidence)
        return evidence_manifest(self.repo, self.git, self.receipt, self.facts if facts is None else facts, 'public-beta')

    def test_normal_metadata_and_local_gate(self):
        from verify_release import check_release
        from argparse import Namespace

        manifest = self.build()
        self.assertIn(self.commit, manifest['sourceUrl'])
        self.assertIsNone(manifest['releaseTime'])
        self.assertIn('Original historical notes.', (self.repo / 'CHANGELOG.md').read_text(encoding='utf-8'))
        path = self.root / 'release-manifest.json'
        write_json(path, manifest)
        args = Namespace(mode='local', apk=self.apk, manifest=path, evidence=self.receipt, repo=self.repo,
                         git=self.git, build_tools=self.root, java=None)
        report = {'checks': {}}
        with patch('verify_release.inspect_apk', return_value=self.facts):
            check_release(args, report)
        self.assertEqual(report['checks']['buildEvidence'], 'PASS')

    def test_matrix_manifest_exposes_only_runtime_verified_alternates(self):
        evidence = copy.deepcopy(self.evidence)
        evidence['gradleArguments'].remove(f'-Pandroid.injected.build.abi={ABI}')
        evidence['gradleArguments'] += ['-PwegramOfficialRelease=true', '-PwegramWebsiteApkMatrix=true']
        libraries = {abi: {'libtmessages.49.so': {'size': 100}} for abi in APK_ABIS['universal']}
        artifacts = [
            dict(self.facts, abi=abi, abis=list(abis), payloadSha256='0' * 64,
                 apkFileName=architecture_apk_name('13.2.2', 73909, abi),
                 apkSha256=self.facts['apkSha256'] if abi == ABI else str(index) * 64,
                 nativeLibraries={key: libraries[key] for key in abis})
            for index, (abi, abis) in enumerate(APK_ABIS.items())
        ]
        report_path = self.root / 'architecture-report.json'
        write_json(report_path, dict(schemaVersion=1, staticStatus='PASS', gitCommit=self.commit, artifacts=artifacts))
        evidence['architectureReportSha256'] = sha256(report_path)
        write_json(self.receipt, evidence)
        runtime_path = self.root / 'abi-runtime.json'
        write_json(runtime_path, dict(schemaVersion=1, runs=[
            dict(apkSha256=artifacts[1]['apkSha256'], processAbi='armeabi-v7a', evidence='QA run',
                 checks=dict(installAndLaunch='PASS', upgradePreservesAccountData='PASS',
                             networkAndDatabase='PASS', mediaAndCalls='PASS', lowMemoryMultiAccount='PASS')),
        ]))
        manifest = evidence_manifest(self.repo, self.git, self.receipt, self.facts, 'public-beta', abi_runtime=runtime_path)
        self.assertEqual([item['abi'] for item in manifest['architectureDownloads']], ['armeabi-v7a'])
        self.assertEqual(manifest['abi'], ABI)
        self.assertEqual(manifest['architectureRuntimeSha256'], sha256(runtime_path))

    def test_preflight_requires_forwarding_regression_on_locked_checkout(self):
        from verify_release import CONFIG, check_release
        from argparse import Namespace

        path = self.root / 'release-manifest.json'
        write_json(path, self.build())
        args = Namespace(mode='preflight', apk=self.apk, manifest=path, evidence=self.receipt, repo=self.repo,
                         git=self.git, build_tools=self.root, java=None, public_config=CONFIG)
        with (patch('verify_release.inspect_apk', return_value=self.facts),
              patch('verify_release.apk_xml'), patch('verify_release.check_website_manifest'),
              patch('verify_release.verify_preflight', return_value={'githubMainCommit': self.commit}),
              patch('verify_release.run_forwarding_regression') as regression):
            report = {'checks': {}}
            check_release(args, report)
            regression.assert_called_once_with(self.repo, None)
            self.assertEqual(report['checks']['forwardingHostRegression'], 'PASS')
            regression.side_effect = subprocess.CalledProcessError(1, 'forwarding suite')
            report = {'checks': {}}
            with self.assertRaises(subprocess.CalledProcessError):
                check_release(args, report)
            self.assertNotIn('forwardingHostRegression', report['checks'])
            dirty = self.repo / 'untracked.java'
            try:
                dirty.touch()
                with self.assertRaisesRegex(ValueError, 'clean locked build checkout'):
                    check_release(args, {'checks': {}})
            finally:
                dirty.unlink()

    def test_direct_firebase_matches_approved_client_and_private_service(self):
        from xml.etree import ElementTree as ET
        from verify_release import check_direct_firebase
        xml = f"""<manifest package="{PACKAGE}" xmlns:android="http://schemas.android.com/apk/res/android">
          <application>
            <service android:name="org.telegram.messenger.GcmPushListenerService" android:exported="false">
              <intent-filter><action android:name="com.google.firebase.MESSAGING_EVENT"/></intent-filter>
            </service>
            <provider android:authorities="{PACKAGE}.firebaseinitprovider" android:exported="false"/>
            <meta-data android:name="firebase_analytics_collection_deactivated" android:value="true"/>
            <meta-data android:name="google_analytics_adid_collection_enabled" android:value="false"/>
          </application></manifest>"""
        fields = {'project_id': 'sample', 'gcm_defaultSenderId': '123', 'google_app_id': '1:123:android:decaf',
                  'google_api_key': 'test-only'}
        dump = ''.join(f'    resource 0x7f12000{i} string/{k}\n        () "{v}"\n'
                       for i, (k, v) in enumerate(fields.items()))
        fingerprint = hashlib.sha256('\n'.join([PACKAGE, *list(fields.values())[:3]]).encode()).hexdigest()
        with patch('verify_release.DIRECT_FIREBASE_IDENTITY', fingerprint):
            check_direct_firebase(ET.fromstring(xml), dump)
            for value in fields.values():
                with self.assertRaises(ValueError):
                    check_direct_firebase(ET.fromstring(xml), dump.replace(f'"{value}"', '""'))
            for change in [dump.replace('123', '124'), dump.replace('sample', 'other'), dump + dump]:
                with self.assertRaises(ValueError):
                    check_direct_firebase(ET.fromstring(xml), change)
            for change in [xml.replace(PACKAGE, 'wrong'), xml.replace('exported="false"', 'exported="true"'),
                           xml.replace('MESSAGING_EVENT', 'bad'), xml.replace('firebaseinitprovider', 'bad'),
                           xml.replace('value="true"', 'value="false"')]:
                with self.assertRaises(ValueError):
                    check_direct_firebase(ET.fromstring(change), dump)

    def test_signed_website_manifest_requires_installer_private_push_and_maps(self):
        from xml.etree import ElementTree as ET
        from verify_release import check_website_manifest

        template = '''<manifest xmlns:android="http://schemas.android.com/apk/res/android">
          <queries><intent><action android:name="android.intent.action.INSTALL_PACKAGE" />
          <data android:scheme="content" android:mimeType="application/vnd.android.package-archive" /></intent></queries>
          <application>
            <service android:name="org.telegram.messenger.GcmPushListenerService" android:exported="false" />
            <meta-data android:name="com.google.android.maps.v2.API_KEY" android:value="fixture-key" />
            <meta-data android:name="app.wegram.maps.MODE" android:value="embedded" />
          </application>
        </manifest>'''
        check_website_manifest(ET.fromstring(template))
        external = template.replace('embedded', 'external')
        check_website_manifest(ET.fromstring(external.replace('fixture-key', '')))
        for invalid in (external, template.replace('fixture-key', ''), template.replace('embedded', 'unknown')):
            with self.assertRaisesRegex(ValueError, 'Maps'):
                check_website_manifest(ET.fromstring(invalid))
        for field, current, replacement in (
            ('installer', 'android.intent.action.INSTALL_PACKAGE', 'android.intent.action.VIEW'),
            ('push', 'android:exported="false"', 'android:exported="true"'),
            ('Maps', 'fixture-key', '${wegramMapsKey}'),
        ):
            with self.subTest(field=field), self.assertRaisesRegex(ValueError, field):
                check_website_manifest(ET.fromstring(template.replace(current, replacement)))

    def test_stale_source_manifest_version(self):
        path = self.repo / 'WEGRAM_SOURCE_MANIFEST.json'
        source = json.loads(path.read_bytes())
        source['versionCode'] = 73209
        try:
            write_json(path, source)
            git(self.repo, self.git, 'add', path.name)
            git(self.repo, self.git, 'commit', '-qm', 'Deliberately stale source version')
            head = git(self.repo, self.git, 'rev-parse', 'HEAD').decode().strip()
            with self.assertRaisesRegex(ValueError, 'source catalog schema or version is stale|Source catalog schema or version is stale'):
                committed_source(self.repo, self.git, head)
        finally:
            git(self.repo, self.git, 'reset', '--hard', self.commit)

    def test_binary_version_differs_from_filename(self):
        with self.assertRaisesRegex(ValueError, 'Gradle/source versions differ'):
            self.build(facts=self.facts | {'versionCode': 73899})

    def test_modified_binary(self):
        with self.assertRaisesRegex(ValueError, 'differs from the signed build evidence'):
            self.build(facts=self.facts | {'apkSha256': hashlib.sha256(b'other').hexdigest()})

    def test_truncated_zip(self):
        path = self.root / 'truncated.apk'
        with ZipFile(path, 'w') as archive:
            archive.writestr('classes.dex', b'fixture')
        path.write_bytes(path.read_bytes()[:-12])
        with self.assertRaises(BadZipFile):
            inspect_archive(path)

    def test_wrong_certificate(self):
        verifier_output = ('Signer #1 certificate SHA-256 digest: ' + 'a' * 64 + '\r\n').encode()
        with patch('apk_release.run', return_value=verifier_output), self.assertRaisesRegex(ValueError, 'signing certificate'):
            inspect_apk(self.apk, self.root)

    def test_changed_tracked_file_after_source_lock(self):
        path = self.repo / 'gradle.properties'
        original = path.read_bytes()
        try:
            path.write_bytes(original + b'\nignoredByGit=false\n')
            with self.assertRaisesRegex(ValueError, 'Raw source differs'):
                snapshot(self.repo, self.git, self.commit)
        finally:
            path.write_bytes(original)

    def test_diagnostic_build_refused_for_public(self):
        evidence = copy.deepcopy(self.evidence)
        evidence['diagnosticEnabled'] = True
        evidence['gradleArguments'].append('-PwegramGlassDiagnostics=true')
        diag = 'Wegram-13.2.2-73909-arm64-diagnostics.apk'
        evidence['apk']['fileName'] = diag
        with self.assertRaisesRegex(ValueError, 'Only a standard Release'):
            self.build(facts=self.facts | {'diagnosticEnabled': True, 'apkFileName': diag}, evidence=evidence)

    def test_source_snapshot_missing_in_evidence(self):
        absent = copy.deepcopy(self.evidence)
        del absent['sourceBefore']
        with self.assertRaisesRegex(KeyError, 'sourceBefore'):
            self.build(evidence=absent)

    def test_changed_source_snapshot_after_build(self):
        evidence = copy.deepcopy(self.evidence)
        evidence['sourceAfter']['inventorySha256'] = '0' * 64
        with self.assertRaisesRegex(ValueError, 'Before/after build source snapshots differ'):
            self.build(evidence=evidence)

    def test_wrong_variant_filename(self):
        evidence = copy.deepcopy(self.evidence)
        filename = 'Wegram-13.2.2-73899-arm64.apk'
        evidence['apk']['fileName'] = filename
        with self.assertRaisesRegex(ValueError, 'APK filename differs'):
            self.build(facts=self.facts | {'apkFileName': filename}, evidence=evidence)

    def test_local_cli_missing_input_is_nonzero(self):
        import sys
        reply = self.root / 'failure.json'
        result = subprocess.run([sys.executable, '-B', str(Path(__file__).with_name('verify_release.py')), 'local',
                                 '--manifest', str(self.root / 'missing.json'), '--build-tools', str(self.root),
                                 '--json-out', str(reply)], capture_output=True)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(json.loads(reply.read_bytes())['status'], 'FAIL')


if __name__ == '__main__':
    unittest.main()
