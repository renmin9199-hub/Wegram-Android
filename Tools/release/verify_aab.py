"""Verify a signed Wegram App Bundle and its four device-targeted APK sets locally."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import hashlib
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
from xml.etree import ElementTree as ET
from zipfile import BadZipFile, ZipFile

if __name__ == '__main__':
    sys.path.insert(0, str(Path(__file__).resolve().parent))

from apk_release import ABIS, MARKERS, PRIVATE_ENTRY, inspect_apk, native_inventory, validate_native_inventory
from architecture_release import runtime_acceptance
from release_common import PACKAGE, SIGNER, SHA256, now, read_json, require, run, sha256, write_json

ANDROID = '{http://schemas.android.com/apk/res/android}'
DOMAINS = {'root', 'file', 'database', 'sharedpref', 'external', 'device_root', 'device_file',
           'device_database', 'device_sharedpref'}
DEX = re.compile(r'classes(?:\d+)?\.dex\Z')
RELEASE_BLOCK_MARKERS = (*MARKERS, b'login token to check ', b'saveLogInToken ',
                         b'app.wegram.android.DEVELOPER_TOOLS', b'wegram_test_updates',
                         b'GoogleVoiceClientActivity', b'GoogleVoiceClientService',
                         b'com.google.android.voicesearch.SEND_MESSAGE_TO_CONTACTS', b'Landroidx/test/runner/AndroidJUnitRunner;')
REQUIRED_AUTHORITY_SUFFIXES = {'.provider', '.notification_image_provider', '.call_sound_provider'}
FALSE_VALUES = {'false', '0', '0x0', '(type 0x12)0x0'}
XML_RESOURCE = re.compile(r'@(?:0x)?[0-9a-fA-F]{8}|@(?:[\w.]+:)?xml/[\w.]+')
# AOSP assigns the explicitly disabled application override the value 64.
PAGE_COMPAT_DISABLED = {None, 'disabled', '64', '0x40', '0x00000040'}
PLAY_PACKAGE = 'app.wegram.android'
PLAY_BLOCKED_PERMISSIONS = {
    'android.permission.REQUEST_INSTALL_PACKAGES',
    'android.permission.READ_CALL_LOG',
    'android.permission.CALL_PHONE',
    'android.permission.READ_PHONE_NUMBERS',
    'android.permission.READ_PROFILE',
    'android.permission.SCHEDULE_EXACT_ALARM',
    'android.permission.READ_CLIPBOARD',
    'android.permission.FOREGROUND_SERVICE_SPECIAL_USE',
}


def tool_text(*args):
    return run(*args).decode('utf-8', errors='replace')


def apk_xml(aapt, apk, filename='AndroidManifest.xml'):
    """Decode aapt2's indentation tree, including wrapped manifest attribute names."""
    listing = tool_text(aapt, 'dump', 'xmltree', '--file', filename, apk)
    result = None
    stack = []
    for line in listing.splitlines():
        entry = re.match(r'^(\s*)E: ([\w.:-]+)', line)
        if entry:
            depth = len(entry[1])
            while stack and stack[-1][0] >= depth:
                stack.pop()
            node = ET.Element(entry[2])
            if stack:
                stack[-1][1].append(node)
            else:
                require(result is None, f'Multiple XML roots in {filename}')
                result = node
            stack.append((depth, node))
        elif line.lstrip().startswith('A: '):
            attribute = re.match(r'^\s*A: ([^=(]+)(?:\(0x[0-9a-fA-F]+\))?=(.*)$', line)
            require(stack and attribute, f'Invalid aapt2 XML attribute in {filename}')
            name = attribute[1].strip().replace('http://schemas.android.com/apk/res/android:', ANDROID)
            quoted = re.match(r'"((?:[^"\\]|\\.)*)"', attribute[2])
            value = quoted[1] if quoted else attribute[2].strip()
            require(name not in stack[-1][1].attrib, f'Duplicate XML attribute {name} in {filename}')
            stack[-1][1].set(name, value)
    require(result is not None, f'aapt2 did not read {filename} from {apk.name}')
    return result


def bundle_manifest(bundletool, java, aab, module):
    raw = run(java, '-jar', bundletool, 'dump', 'manifest', f'--bundle={aab}', f'--module={module}')
    return ET.fromstring(raw)


def version(root):
    require(root.tag == 'manifest', 'Expected merged Android manifest')
    require(root.get(ANDROID + 'versionCodeMajor', '0') in {'0', '0x0'}, 'Unsupported Android versionCodeMajor')
    return int(root.get(ANDROID + 'versionCode', '0'), 0)


def assert_identity(root, package, version_code, version_name, *, split=False):
    require(root.get('package') == package and version(root) == version_code, 'Manifest package or versionCode differs')
    recorded_name = root.get(ANDROID + 'versionName')
    require(recorded_name == version_name or (split and recorded_name is None), 'Manifest versionName differs')


def confirm_component_isolation(root):
    require(not list(root.iter('instrumentation')), 'Release contains instrumentation')
    for node in root.iter():
        name = node.get(ANDROID + 'name', '')
        require(name != 'app.wegram.android.DEVELOPER_TOOLS', 'Release exposes the Wegram developer flag')
        require(not any(word in name for word in ('GoogleVoiceClientActivity', 'GoogleVoiceClientService',
                                                  'com.google.android.voicesearch.SEND_MESSAGE_TO_CONTACTS',
                                                  'AndroidJUnitRunner', 'androidx.test.core.app.')),
                f'Release contains blocked component: {name}')
        if node.tag in {'property', 'meta-data'} and re.search(r'(?:^|[.:])(?:pageSizeCompat|PROPERTY_PAGE_SIZE_COMPAT_MODE)$', name, re.I):
            value = node.get(ANDROID + 'value')
            require(value is not None and value in PAGE_COMPAT_DISABLED | FALSE_VALUES,
                    'Release opts in to page-size compatibility mode')
        if node.tag == 'application':
            for name in ('debuggable', 'jniDebuggable', 'testOnly'):
                require(node.get(ANDROID + name, 'false') in FALSE_VALUES, f'Release has android:{name} enabled')
            require(node.get(ANDROID + 'pageSizeCompat') in PAGE_COMPAT_DISABLED,
                    'Release opts in to page-size compatibility mode')


def confirm_play_manifest(root, *, base):
    if root.get('package') != PLAY_PACKAGE:
        return
    permissions = {node.get(ANDROID + 'name') for node in root if node.tag.startswith('uses-permission')}
    forbidden = sorted(permissions & PLAY_BLOCKED_PERMISSIONS)
    require(not forbidden, f'Google Play manifest declares excluded permissions: {", ".join(forbidden)}')
    require(not any(node.get(ANDROID + 'scheme') == 'ton' for node in root.findall('./queries/intent/data')),
            'Google Play manifest exposes TON wallet app discovery')
    require(not any(node.get(ANDROID + 'name', '').endswith('.NotificationsService')
                    for node in root.findall('./application/service')), 'Google Play manifest exposes the legacy push service')
    for node in root.findall('./application/provider'):
        require(not any(authority.startswith(PACKAGE + '.') for authority in node.get(ANDROID + 'authorities', '').split(';')),
                'Google Play manifest uses a website Beta provider authority')
    if base:
        app = root.find('application')
        require(app is not None, 'Google Play manifest lacks a base application')
        for attribute in ('largeHeap', 'usesCleartextTraffic'):
            require(app.get(ANDROID + attribute) in FALSE_VALUES, f'Google Play manifest must set android:{attribute}=false')
        require(XML_RESOURCE.fullmatch(app.get(ANDROID + 'networkSecurityConfig', '')),
                'Google Play manifest lacks a network security XML reference')
        maps = [node for node in root.findall('./application/meta-data') if node.get(ANDROID + 'name') in
                {'com.google.android.maps.v2.API_KEY', 'com.google.android.geo.API_KEY'}]
        require(len(maps) == 1, 'Google Play manifest must contain one Maps API key entry')
        value = maps[0].get(ANDROID + 'value', '').strip()
        require(value and not value.startswith(('${', '@')), 'Google Play manifest lacks a resolved Maps API key')


def app_protection(root, *, uncompressed):
    applications = root.findall('application')
    require(len(applications) == 1, 'Expected one base application manifest')
    app = applications[0]
    for name in ('allowBackup', 'fullBackupContent'):
        require(app.get(ANDROID + name) in FALSE_VALUES, f'Release must declare android:{name}=false')
    for name in ('backupAgent', 'restoreAnyVersion'):
        require(ANDROID + name not in app.attrib, f'Release contains android:{name}')
    rules = app.get(ANDROID + 'dataExtractionRules', '')
    require(XML_RESOURCE.fullmatch(rules), 'Release backup XML reference is absent or invalid')
    if uncompressed:
        require(app.get(ANDROID + 'extractNativeLibs') in FALSE_VALUES,
                'Generated base APK must directly map aligned native libraries')
    return rules


def authorities(root):
    providers = {}
    package = root.get('package')
    for provider in root.findall('./application/provider'):
        name = provider.get(ANDROID + 'name', '')
        if name.startswith('.'):
            name = package + name
        for authority in provider.get(ANDROID + 'authorities', '').split(';'):
            require(authority and name and authority not in providers, 'Invalid or duplicate app Provider authority')
            providers[authority] = name
    require(all(package + suffix in providers for suffix in REQUIRED_AUTHORITY_SUFFIXES),
            'Expected Wegram file, notification and call Provider authorities')
    return providers


def resource_values(dump, key):
    if key.startswith('0x'):
        starter = rf'^ +resource {re.escape(key.lower())}\b'
    else:
        starter = rf'^ +resource 0x[0-9a-f]+ {re.escape(key)}(?=\s|$)'
    rows = re.search(starter + r'[^\r\n]*\r?\n((?: {6,}\([^\r\n]*\r?\n)+)', dump, re.M | re.I)
    return rows[1].splitlines() if rows else []


def xml_resource_paths(key, dump, label):
    identifier = key.rsplit(':', 1)[-1].lstrip('@')
    if re.fullmatch(r'[0-9a-fA-F]{8}', identifier):
        identifier = '0x' + identifier
    values = resource_values(dump, identifier)
    # Validate every configuration of the actual referenced XML, including any SDK overlay.
    require(values and any(row.strip().startswith('() ') for row in values), f'Missing default packaged {label} XML')
    files = [re.search(r'\(file\) (res/[^\s]+) type=XML$', row) for row in values]
    require(all(files), f'{label.capitalize()} resource references an unexpected non-XML value')
    return sorted({match[1] for match in files})


def checked_backup_rules(aapt, apk, key, dump):
    paths = xml_resource_paths(key, dump, 'backup')
    for path in paths:
        rule = apk_xml(aapt, apk, path)
        require(rule.tag == 'data-extraction-rules' and sorted(child.tag for child in rule) == ['cloud-backup', 'device-transfer'],
                f'Incomplete cloud or device-transfer rules in {path}')
        for section in rule:
            exclusions = {entry.get('domain') for entry in section if entry.tag == 'exclude' and entry.get('path') == '.'}
            require(exclusions == DOMAINS and len(section) == len(DOMAINS),
                    f'{section.tag} does not exclude every private storage domain in {path}')
    return paths


def checked_play_network_security(aapt, apk, root, dump):
    if root.get('package') != PLAY_PACKAGE:
        return []
    app = root.find('application')
    paths = xml_resource_paths(app.get(ANDROID + 'networkSecurityConfig'), dump, 'network security')
    for path in paths:
        rule = apk_xml(aapt, apk, path)
        require(rule.tag == 'network-security-config' and len(rule) == 1 and rule[0].tag == 'base-config'
                and rule[0].get('cleartextTrafficPermitted') in FALSE_VALUES and not list(rule[0]),
                f'Google Play network security configuration does not deny all cleartext: {path}')
    return paths


def account_resources(dump, package):
    keys = {'WegramAccountType': package, 'WegramContactProfileMime': f'vnd.android.cursor.item/vnd.{package}.android.profile',
            'WegramContactCallMime': f'vnd.android.cursor.item/vnd.{package}.android.call',
            'WegramContactVideoMime': f'vnd.android.cursor.item/vnd.{package}.android.call.video'}
    for key, expected in keys.items():
        actual = resource_values(dump, f'string/{key}')
        require(len(actual) == 1 and actual[0].strip() == f'() "{expected}"', f'Account or Contacts identity differs: {key}')
    return keys


def confirm_play_firebase(dump, package):
    if package != PLAY_PACKAGE:
        return
    for name, pattern in (('google_app_id', r'1:\d+:android:[0-9a-fA-F]+'),
                          ('gcm_defaultSenderId', r'\d+')):
        rows = resource_values(dump, f'string/{name}')
        require(len(rows) == 1 and re.fullmatch(rf'\(\) "{pattern}"', rows[0].strip()),
                f'Google Play package lacks required Firebase configuration for {name}')


def zip_members(artifact):
    names = artifact.namelist()
    require(len(names) == len(set(names)), 'Duplicate ZIP entries')
    require(all(not name.startswith('/') and '\\' not in name and '..' not in name.split('/') for name in names),
            'Unsafe ZIP entry path')
    require(not any(PRIVATE_ENTRY.fullmatch(name.rsplit('/', 1)[-1]) for name in names), 'Unexpected private artifact entry')
    failure = artifact.testzip()
    require(failure is None, f'ZIP CRC failure in {failure}')
    return names


def binary_inventory(artifact, names, *, bundle, require_stored=True):
    module_prefix = r'([^/]+)/' if bundle else r'()'
    dex_path = re.compile(module_prefix + (r'dex/' if bundle else '') + DEX.pattern)
    native = {
        abi: {filename: facts['sha256'] for filename, facts in libraries.items()}
        for abi, libraries in native_inventory(artifact, names, bundle=bundle, require_stored=require_stored).items()
    }
    dexes = {}
    for name in names:
        if dex := dex_path.fullmatch(name):
            data = artifact.read(name)
            require(not any(marker in data for marker in RELEASE_BLOCK_MARKERS),
                    f'Sensitive login log, excluded Google Voice component, or diagnostic code in {name}')
            dexes[f'{dex[1]}/{Path(name).name}' if dex[1] else Path(name).name] = hashlib.sha256(data).hexdigest()
    return native, dexes


def apk_signer(java, sdk, apk, signer):
    output = tool_text(java, '-jar', sdk / 'lib/apksigner.jar', 'verify', '--verbose', '--print-certs', apk)
    matches = re.findall(r'^Signer #\d+ certificate SHA-256 digest:\s*([a-f0-9]{64})\s*$', output, re.M | re.I)
    require(matches == [signer], f'APK does not use the expected certificate: {apk.name}')


def compare_inventory(actual, expected, message):
    # APK-set config split filenames may not preserve their AAB module name. Bind by
    # filename and exact content while retaining a count for every member.
    require(sorted((key.rsplit('/', 1)[-1], value) for key, value in actual) ==
            sorted((key.rsplit('/', 1)[-1], value) for key, value in expected), message)


def inspect_official_apk(args, aapt, zipalign, prior_providers):
    apk = args.official_apk
    apk_signer(args.java, args.build_tools, apk, SIGNER)
    run(zipalign, '-c', '-P', '16', '4', apk)
    root = apk_xml(aapt, apk)
    apk_code = args.expected_official_apk_code or args.expected_version_code
    assert_identity(root, args.expected_package, apk_code, args.expected_version_name)
    require(args.expected_version_code >= apk_code, 'AAB versionCode would downgrade the companion APK')
    confirm_component_isolation(root)
    confirm_play_manifest(root, base=True)
    rules = app_protection(root, uncompressed=False)
    require(authorities(root) == prior_providers, 'Official APK Provider identities differ from previous APK')
    dump = tool_text(aapt, 'dump', 'resources', apk)
    paths = checked_backup_rules(aapt, apk, rules, dump)
    checked_play_network_security(aapt, apk, root, dump)
    account_resources(dump, args.expected_package)
    confirm_play_firebase(dump, args.expected_package)
    with ZipFile(apk) as archive:
        libraries, dexes = binary_inventory(archive, zip_members(archive), bundle=False, require_stored=False)
        require(libraries['arm64-v8a'] and dexes, 'Official APK is missing native arm64-v8a libraries or DEX')
    return {'file': apk.name, 'sha256': sha256(apk), 'size': apk.stat().st_size, 'versionCode': apk_code,
            'signerSha256': SIGNER, 'packageName': args.expected_package, 'backupRulesPaths': paths,
            'nativeAbis': sorted(key for key, value in libraries.items() if value), 'zipalign16KiB': 'PASS'}


def inspect_set(args, config, abi, expected_native, expected_dexes, before_providers):
    aapt, zipalign = config
    archive_path = args.apk_sets / f'{abi}.apks'
    seen_native = []
    seen_dexes = []
    extracted = []
    master_count = 0
    verified_rules = []
    network_security = []
    split_ids = set()
    sdk_info = {}
    with tempfile.TemporaryDirectory(prefix=f'wegram-{abi}-') as temporary, ZipFile(archive_path) as archive:
        files = zip_members(archive)
        require('toc.pb' in files, f'{abi} is missing its bundletool APK-set table')
        members = [name for name in files if name.endswith('.apk')]
        require(members, f'No APKs in {abi} install set')
        for index, name in enumerate(members):
            path = Path(temporary) / f'{index}-{Path(name).name}'
            with archive.open(name) as source, path.open('wb') as dest:
                shutil.copyfileobj(source, dest)
            apk_signer(args.java, args.build_tools, path, args.expected_apk_signer)
            run(zipalign, '-c', '-P', '16', '4', path)
            root = apk_xml(aapt, path)
            split = root.get('split')
            require(split not in split_ids, f'Duplicate base or split id in {abi}: {split}')
            split_ids.add(split)
            assert_identity(root, args.expected_package, args.expected_version_code, args.expected_version_name,
                            split=bool(split))
            confirm_component_isolation(root)
            confirm_play_manifest(root, base=split is None)
            with ZipFile(path) as apk:
                libraries, dexes = binary_inventory(apk, zip_members(apk), bundle=False)
                require(all(not value for other, value in libraries.items() if other != abi),
                        f'{abi} install set includes a library for a different ABI: {name}')
                seen_native.extend(libraries[abi].items())
                seen_dexes.extend(dexes.items())
            if split is None:
                master_count += 1
                rules = app_protection(root, uncompressed=True)
                require(authorities(root) == before_providers, f'Provider identities differ in {abi} base APK')
                sdk = root.find('uses-sdk')
                require(sdk is not None, f'Missing min/target SDK in {abi}')
                sdk_info = {'minSdk': int(sdk.get(ANDROID + 'minSdkVersion')), 'targetSdk': int(sdk.get(ANDROID + 'targetSdkVersion'))}
                dump = tool_text(aapt, 'dump', 'resources', path)
                verified_rules = checked_backup_rules(aapt, path, rules, dump)
                network_security = checked_play_network_security(aapt, path, root, dump)
                account_resources(dump, args.expected_package)
                confirm_play_firebase(dump, args.expected_package)
            extracted.append({'file': name, 'sha256': sha256(path), 'size': path.stat().st_size,
                              'splitId': split, 'nativeLibraries': sorted(libraries[abi]),
                              'signerSha256': args.expected_apk_signer, 'zipalign16KiB': 'PASS'})
    require(master_count == 1, f'{abi} requires one base APK')
    compare_inventory(seen_native, expected_native.items(), f'{abi} APK native library bytes do not match the AAB')
    compare_inventory(seen_dexes, expected_dexes.items(), f'{abi} APK DEX bytes do not match the AAB')
    evidence = {'archiveSha256': sha256(archive_path), 'apkFiles': extracted, 'backupRulesPaths': verified_rules,
                'nativeLibraries': len(seen_native), 'dexFiles': len(seen_dexes), **sdk_info}
    if args.expected_package == PLAY_PACKAGE:
        evidence['firebaseConfiguration'] = 'PASS'
        evidence['networkSecurityPaths'] = network_security
    return abi, evidence


def verify(args, checks):
    require(args.expected_package in {PACKAGE, PLAY_PACKAGE}, 'Unexpected Wegram distribution package')
    play_release = args.expected_package == PLAY_PACKAGE
    expected_abis = tuple(abi.strip() for abi in getattr(args, 'expected_abis', ','.join(ABIS)).split(','))
    require(len(expected_abis) == len(set(expected_abis)) and all(abi in ABIS for abi in expected_abis),
            'Specify a nonempty set of recognized, unique Android ABIs')
    require(play_release or set(expected_abis) == set(ABIS), 'Only a Play release can use a subset of the four ABIs')
    for abi32, abi64 in (('armeabi-v7a', 'arm64-v8a'), ('x86', 'x86_64')):
        require(abi32 not in expected_abis or abi64 in expected_abis, f'{abi32} requires its 64-bit companion {abi64}')
    if play_release:
        require(args.expected_bundle_signer and args.expected_apk_signer,
                'Specify both the Google Play upload signer and the signer used for the local APK sets')
    else:
        args.expected_bundle_signer = args.expected_bundle_signer or SIGNER
        args.expected_apk_signer = args.expected_apk_signer or SIGNER
        require(args.expected_apk_signer == SIGNER or args.allow_local_test_signer,
                'APK sets must use the established app signer; separate ephemeral testing requires explicit opt-in')
    for signer in (args.expected_bundle_signer, args.expected_apk_signer):
        require(SHA256.fullmatch(signer), 'Expected a lowercase SHA-256 certificate fingerprint')
    suffix = '.exe' if os.name == 'nt' else ''
    aapt = args.build_tools / ('aapt2' + suffix)
    zipalign = args.build_tools / ('zipalign' + suffix)
    prior_providers = None
    if play_release:
        require(not args.prior_apk and not args.prior_apk_sha256,
                'The website APK has a different package and cannot serve as a Google Play upgrade baseline')
        checks['websiteBetaUpgrade'] = 'NOT APPLICABLE: different Android application IDs'
    else:
        require(args.prior_apk is not None, 'The previous public APK is required for the website upgrade audit')
        prior = inspect_apk(args.prior_apk, args.build_tools, args.java)
        require(not args.prior_apk_sha256 or prior['apkSha256'] == args.prior_apk_sha256, 'Prior published APK SHA-256 differs')
        require(prior['buildType'] == 'release' and prior['diagnosticEnabled'] is False,
                'Upgrade baseline must be a non-diagnostic public APK')
        require(args.expected_version_code > prior['versionCode'], 'New AAB versionCode is not greater than the published APK')
        prior_providers = authorities(apk_xml(aapt, args.prior_apk))
        account_resources(tool_text(aapt, 'dump', 'resources', args.prior_apk), args.expected_package)
        checks['priorApk'] = prior
    require(args.expected_version_code >= args.minimum_upgrade_code,
            'New AAB versionCode is below the locally tested or distributed upgrade floor')
    checks['signingIdentity'] = {'packageName': args.expected_package,
                                 'appCertificateSha256': None if play_release else SIGNER,
                                 'aabCertificateSha256': args.expected_bundle_signer,
                                 'localApkCertificateSha256': args.expected_apk_signer,
                                 'localApkSignerMatchesPrior': None if play_release else args.expected_apk_signer == SIGNER,
                                 'googlePlayAppSigner': 'NOT TESTED'}

    aab_before = sha256(args.aab)
    with ZipFile(args.aab) as archive:
        names = zip_members(archive)
        require('BundleConfig.pb' in names and 'base/manifest/AndroidManifest.xml' in names, 'Missing AAB bundle config or base manifest')
        modules = {name.split('/')[0] for name in names if name.endswith('/manifest/AndroidManifest.xml')}
        native, dexes = binary_inventory(archive, names, bundle=True)
        require(modules == {'base'}, 'Unexpected feature modules require explicit release audit coverage')
        validate_native_inventory(native, expected_abis)
        require(dexes and all(key.startswith('base/') for key in dexes), 'AAB is missing expected base DEX')
    checks['aabNativeLibraries'] = native
    checks['expectedAbis'] = list(expected_abis)
    signed_members = tool_text(args.java, Path(__file__).with_name('VerifyAabSignature.java'), args.aab, args.expected_bundle_signer)
    require(signed_members.strip().isdigit() and int(signed_members) > 0, 'Did not verify signed AAB entries')
    checks['aabSignature'] = {'signedMembers': int(signed_members), 'certificateSha256': args.expected_bundle_signer}
    run(args.java, '-jar', args.bundletool, 'validate', f'--bundle={args.aab}')
    config = tool_text(args.java, '-jar', args.bundletool, 'dump', 'config', f'--bundle={args.aab}')
    # Bundletool releases have emitted both JSON and protobuf text here.
    alignment = re.findall(r'^\s*"?alignment"?\s*:\s*"?(PAGE_ALIGNMENT_\w+)', config, re.M)
    require(alignment == ['PAGE_ALIGNMENT_16K'], 'BundleConfig does not request PAGE_ALIGNMENT_16K')
    checks['bundletool'] = {'version': tool_text(args.java, '-jar', args.bundletool, 'version').strip(),
                            'jarSha256': sha256(args.bundletool), 'validate': 'PASS', 'nativePageAlignment': alignment[0]}

    base = bundle_manifest(args.bundletool, args.java, args.aab, 'base')
    assert_identity(base, args.expected_package, args.expected_version_code, args.expected_version_name)
    confirm_component_isolation(base)
    confirm_play_manifest(base, base=True)
    rules = app_protection(base, uncompressed=False)
    bundle_providers = authorities(base)
    if prior_providers is not None:
        require(bundle_providers == prior_providers, 'AAB app Provider authorities or classes differ from the previous APK')
    sdk = base.find('uses-sdk')
    require(sdk is not None, 'AAB is missing its platform SDK declaration')
    sdk_info = {'minSdk': int(sdk.get(ANDROID + 'minSdkVersion')), 'targetSdk': int(sdk.get(ANDROID + 'targetSdkVersion'))}
    device_sdk = getattr(args, 'device_sdk', None)
    require(device_sdk is None or device_sdk >= sdk_info['minSdk'], 'Device SDK is below the AAB minimum SDK')
    checks['aabManifest'] = {'backup': 'PASS', 'developerIsolation': 'PASS', 'packageName': args.expected_package,
                             'versionCode': args.expected_version_code, 'versionName': args.expected_version_name,
                             'appProviderAuthorities': bundle_providers, 'backupRules': rules, **sdk_info}
    if play_release:
        checks['aabManifest']['googlePlayPermissionsAndMaps'] = 'PASS'

    if args.official_apk:
        checks['officialApk'] = inspect_official_apk(args, aapt, zipalign, bundle_providers)

    with ThreadPoolExecutor(max_workers=2) as pool:
        futures = [pool.submit(inspect_set, args, (aapt, zipalign), abi, native[abi], dexes, bundle_providers)
                   for abi in expected_abis]
        apk_sets = dict(future.result() for future in futures)
    for evidence in apk_sets.values():
        # Bundletool may raise the generated base split's minimum SDK for a modern device profile.
        require(evidence['targetSdk'] == sdk_info['targetSdk'] and
                sdk_info['minSdk'] <= evidence['minSdk'] <= (device_sdk or sdk_info['minSdk']),
                'APK and AAB SDK range differs')
    checks['targetApkSets'] = apk_sets
    if device_sdk is not None:
        checks['deviceSdkProfile'] = device_sdk
    require(sha256(args.aab) == aab_before, 'AAB changed during verification')
    checks['aab'] = {'file': args.aab.name, 'sha256': aab_before, 'size': args.aab.stat().st_size}
    runtime_path = getattr(args, 'abi_runtime', None)
    accepted = set()
    if runtime_path is not None:
        artifacts = [{'abi': abi, 'abis': [abi], 'apkSha256': evidence['archiveSha256']}
                     for abi, evidence in apk_sets.items()]
        accepted = runtime_acceptance(artifacts, read_json(runtime_path))
    checks['runtimeAcceptance'] = {'scope': 'Local bundletool APK sets',
                                   'acceptedAbis': [abi for abi in expected_abis if abi in accepted],
                                   'pendingAbis': [abi for abi in expected_abis if abi not in accepted]}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ('aab', 'bundletool', 'build-tools', 'apk-sets', 'json-out'):
        parser.add_argument('--' + name, type=Path, required=True)
    parser.add_argument('--prior-apk', type=Path, help='Required for the existing website package upgrade audit.')
    parser.add_argument('--java', default='java')
    parser.add_argument('--jdk-bin', type=Path, help=argparse.SUPPRESS)
    parser.add_argument('--expected-package', default=PACKAGE)
    parser.add_argument('--expected-abis', default=','.join(ABIS),
                        help='Comma-separated ABI list for a Play release (default: all four ABIs)')
    parser.add_argument('--device-sdk', type=int, help='SDK of the bundletool device profiles used for the APK sets')
    parser.add_argument('--abi-runtime', type=Path, help='Runtime evidence tied to the signed local APK sets')
    parser.add_argument('--expected-version-code', type=int, required=True)
    parser.add_argument('--expected-version-name', required=True)
    parser.add_argument('--expected-bundle-signer', help='SHA-256 of the AAB signer (required for Google Play)')
    parser.add_argument('--expected-apk-signer', help='SHA-256 of the local split APK signer (required for Google Play)')
    parser.add_argument('--allow-local-test-signer', action='store_true')
    parser.add_argument('--prior-apk-sha256')
    parser.add_argument('--minimum-upgrade-code', type=int, default=1)
    parser.add_argument('--official-apk', type=Path)
    parser.add_argument('--expected-official-apk-code', type=int)
    args = parser.parse_args()
    if args.jdk_bin and args.java == 'java':
        args.java = args.jdk_bin / ('java.exe' if os.name == 'nt' else 'java')
    results = {'schemaVersion': 1, 'checkedAt': now(), 'staticStatus': 'FAIL', 'checks': {},
               'runtime16KiB': 'NOT TESTED', 'deviceUpgrade': 'NOT TESTED', 'releaseReady': False}
    try:
        verify(args, results['checks'])
        results['staticStatus'] = 'PASS'
        runtime = results['checks']['runtimeAcceptance']
        if args.abi_runtime is not None:
            results['runtime16KiB'] = ('INCOMPLETE' if {'arm64-v8a', 'x86_64'}.intersection(runtime['pendingAbis']) else 'PASS')
            results['deviceUpgrade'] = 'INCOMPLETE' if runtime['pendingAbis'] else 'PASS'
    except (ET.ParseError, OSError, ValueError, TypeError, KeyError, BadZipFile, subprocess.SubprocessError) as error:
        results['error'] = str(error)
    write_json(args.json_out, results)
    if results['staticStatus'] != 'PASS':
        print(f"FAIL: {results['error']}", file=sys.stderr)
        return 1
    print('PASS: signed AAB and requested APK sets passed static checks. See the report for local runtime acceptance.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
