"""Verify one signed website APK per ABI plus the Universal APK."""

from apk_release import inspect_apk
from release_common import ABI, APK_ABIS, GITHUB, architecture_apk_name, require


def check_matrix(artifacts, version_name, version_code):
    require(isinstance(artifacts, list) and [item['abi'] for item in artifacts] == list(APK_ABIS),
            "Expected the four standalone APKs and one Universal APK.")
    primary, universal = artifacts[0], artifacts[-1]
    identity_fields = ('versionName', 'versionCode', 'packageName', 'signingCertificateSha256', 'minSdk', 'targetSdk')
    for item in artifacts:
        abi = item['abi']
        require(item['versionName'] == version_name and item['versionCode'] == version_code and
                item['apkFileName'] == architecture_apk_name(version_name, version_code, abi) and
                tuple(item['abis']) == APK_ABIS[abi] and
                all(item[key] == primary[key] for key in identity_fields) and
                item['buildType'] == 'release' and item['diagnosticEnabled'] is False,
                f"APK identity, version, signing or variant mismatch: {abi}.")
        require(item['payloadSha256'] == primary['payloadSha256'],
                f"Non-native application files differ from the ARM64 APK: {abi}.")
    require(all(item['nativeLibraries'] == {item['abi']: universal['nativeLibraries'][item['abi']]}
                for item in artifacts[:-1]), "Universal native files differ from the standalone APKs.")
    libraries = [set(universal['nativeLibraries'][abi]) for abi in APK_ABIS['universal']]
    require(all(names == libraries[0] for names in libraries), "Native libraries differ by ABI.")


def inspect_matrix(directory, version_name, version_code, build_tools, java=None):
    artifacts = []
    for abi, expected in APK_ABIS.items():
        apk = directory / architecture_apk_name(version_name, version_code, abi)
        artifacts.append(inspect_apk(apk, build_tools, java, expected_abis=expected))
    check_matrix(artifacts, version_name, version_code)
    return {'schemaVersion': 1, 'staticStatus': 'PASS', 'artifacts': artifacts}


def runtime_acceptance(artifacts, runtime):
    """Return APKs with runtime evidence for each of their native architectures."""
    require(runtime['schemaVersion'] == 1 and isinstance(runtime['runs'], list), "Invalid ABI runtime report.")
    by_digest = {item['apkSha256']: tuple(item['abis']) for item in artifacts}
    accepted = set()
    seen = set()
    for run in runtime['runs']:
        digest, abi = run['apkSha256'], run['processAbi']
        key = (digest, abi)
        require(abi in by_digest.get(digest, ()) and key not in seen, "Stale, duplicate, or incompatible ABI runtime result.")
        seen.add(key)
        require(isinstance(run['evidence'], str) and run['evidence'].strip() and
                isinstance(run['checks'], dict), "Runtime results require a device evidence reference and checks.")
        common = ('installAndLaunch', 'upgradePreservesAccountData', 'networkAndDatabase', 'mediaAndCalls')
        if not all(run['checks'].get(check) == 'PASS' for check in common):
            continue
        if abi in (ABI, 'x86_64'):
            if run.get('pageSizeBytes') != 16384 or run.get('pageSizeCompatDisabled') is not True:
                continue
        elif run['checks'].get('lowMemoryMultiAccount') != 'PASS':
            continue
        accepted.add(key)
    return {item['abi'] for item in artifacts if all((item['apkSha256'], abi) in accepted for abi in item['abis'])}


def downloads_for_release(manifest, artifacts, runtime):
    approved = runtime_acceptance(artifacts, runtime)
    downloads = []
    for item in artifacts:
        abi = item['abi']
        if abi == ABI or abi not in approved:
            continue
        entry = {field: item[field] for field in ('abi', 'apkFileName', 'apkSize', 'apkSha256')}
        entry['downloadUrl'] = f"{GITHUB}/releases/download/{manifest['releaseTag']}/{item['apkFileName']}"
        downloads.append(entry)
    return downloads
