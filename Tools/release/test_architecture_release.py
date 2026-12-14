from copy import deepcopy
import unittest

from architecture_release import check_matrix, downloads_for_release, runtime_acceptance
from release_common import ABI, APK_ABIS, PACKAGE, SIGNER, architecture_apk_name, check_architecture_downloads


def matrix_fixture():
    native = {abi: {'libtmessages.49.so': {'sha256': f'{i:064x}', 'size': 600}}
              for i, abi in enumerate(APK_ABIS['universal'], 1)}
    return [
        dict(abi=abi, abis=list(abis), versionName='13.4.6', versionCode=74379, packageName=PACKAGE,
             signingCertificateSha256=SIGNER, minSdk=23, targetSdk=36,
             apkFileName=architecture_apk_name('13.4.6', 74379, abi), apkSize=1000, apkSha256=f'{i:064x}',
             buildType='release', diagnosticEnabled=False, payloadSha256='f' * 64,
             nativeLibraries={key: native[key] for key in abis})
        for i, (abi, abis) in enumerate(APK_ABIS.items(), 1)
    ]


def runtime_run(item, abi):
    return dict(apkSha256=item['apkSha256'], processAbi=abi, pageSizeBytes=16384,
                pageSizeCompatDisabled=True, evidence='QA device record',
                checks={key: 'PASS' for key in ('installAndLaunch', 'upgradePreservesAccountData',
                                              'networkAndDatabase', 'mediaAndCalls', 'lowMemoryMultiAccount')})


class ArchitectureReleaseTests(unittest.TestCase):
    def test_matrix_requires_same_business_payload_and_native_bytes(self):
        matrix = matrix_fixture()
        check_matrix(matrix, '13.4.6', 74379)
        wrong_payload = deepcopy(matrix)
        wrong_payload[1]['payloadSha256'] = 'e' * 64
        with self.assertRaisesRegex(ValueError, 'Non-native application files differ'):
            check_matrix(wrong_payload, '13.4.6', 74379)
        wrong_native = deepcopy(matrix)
        wrong_native[3]['nativeLibraries']['x86'] = {}
        with self.assertRaisesRegex(ValueError, 'Universal native files differ'):
            check_matrix(wrong_native, '13.4.6', 74379)

    def test_runtime_gate_keeps_unapproved_architectures_off_release(self):
        matrix = matrix_fixture()
        runs = [runtime_run(item, abi) for item in matrix for abi in item['abis']]
        runs[1]['checks']['lowMemoryMultiAccount'] = 'NOT TESTED'
        runs[2]['pageSizeCompatDisabled'] = False
        runs.pop()
        runtime = dict(schemaVersion=1, runs=runs)
        self.assertEqual(runtime_acceptance(matrix, runtime), {ABI, 'x86'})
        manifest = dict(releaseChannel='public-beta', releaseTag='v13.4.6-beta.74379',
                        versionName='13.4.6', versionCode=74379)
        manifest['architectureDownloads'] = downloads_for_release(manifest, matrix, runtime)
        self.assertEqual([item['abi'] for item in manifest['architectureDownloads']], ['x86'])
        check_architecture_downloads(manifest)
        manifest['architectureDownloads'][0]['downloadUrl'] = 'https://example.com/app.apk'
        with self.assertRaisesRegex(ValueError, 'identity, digest or URL'):
            check_architecture_downloads(manifest)

    def test_runtime_receipts_must_match_the_exact_signed_apk(self):
        matrix = matrix_fixture()
        run = runtime_run(matrix[1], 'armeabi-v7a')
        run['apkSha256'] = 'a' * 64
        with self.assertRaisesRegex(ValueError, 'Stale, duplicate, or incompatible'):
            runtime_acceptance(matrix, dict(schemaVersion=1, runs=[run]))


if __name__ == '__main__':
    unittest.main()
