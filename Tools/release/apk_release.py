"""Independent binary checks based on the existing public-beta and diagnostic checks."""

import hashlib
import os
import re
import struct
from pathlib import Path
from zipfile import ZIP_STORED, ZipFile

from release_common import ABI, PACKAGE, SIGNER, require, run, sha256

MARKERS = (b"WG.Glass.Mode", b"Legacy host-driven capture", b"Legacy dock fade", b"WG.Glass.Dialogs.capture")
PRIVATE_ENTRY = re.compile(r"(?:wegram\.local\.properties|google-services\.json|id_rsa|id_ed25519|.+\.(?:jks|keystore|p12|pfx|session|log))\Z", re.I)
PAGE = 16384
ABIS = {'arm64-v8a': 183, 'armeabi-v7a': 40, 'x86_64': 62, 'x86': 3}
ELF64_ABIS = {'arm64-v8a', 'x86_64'}
CORE_NATIVE_LIBRARIES = {'libdatastore_shared_counter.so', 'liblanguage_id_l2c_jni.so', 'libtwidget.so'}
APK_SIGNATURE_ENTRY = re.compile(r'META-INF/(?:MANIFEST\.MF|[^/]+\.(?:SF|RSA|DSA|EC)|SIG-[^/]+)\Z', re.I)


def native_library(data, name, *, machine=183):
    require(len(data) >= 64 and data[:6] == b"\x7fELF\x02\x01" and struct.unpack_from("<HH", data, 16) == (3, machine),
            f"Not an ELF64 shared library for machine {machine}: {name}")
    phoff = struct.unpack_from("<Q", data, 32)[0]
    entry_size, count = struct.unpack_from("<HH", data, 54)
    require(entry_size >= 56 and phoff + entry_size * count <= len(data), f"Invalid ELF headers: {name}")
    headers = [struct.unpack_from("<IIQQQQQQ", data, phoff + index * entry_size) for index in range(count)]
    loads = [header for header in headers if header[0] == 1]
    require(loads, f"Missing ELF LOAD segment: {name}")
    for _, _, offset, address, _, file_size, memory_size, alignment in loads:
        require(alignment >= PAGE and not alignment & (alignment - 1) and offset % PAGE == address % PAGE
                and file_size <= memory_size and offset + file_size <= len(data), f"Invalid 16 KB ELF LOAD: {name}")
    for header in headers:
        if header[0] != 0x6474e552:  # PT_GNU_RELRO
            continue
        start, end = header[3], header[3] + header[6]
        page_start, page_end = start // PAGE * PAGE, (end + PAGE - 1) // PAGE * PAGE
        for load in loads:
            if load[1] & 2:
                writable_start = max(page_start, load[3])
                writable_end = min(page_end, load[3] + load[6])
                require(writable_end <= writable_start or start <= writable_start <= writable_end <= end,
                        f"16 KB ELF RELRO overlaps writable data: {name}")


def native_inventory(archive, names, *, bundle=False, require_stored=True):
    prefix = r'([^/]+)/' if bundle else r'()'
    pattern = re.compile(prefix + r'lib/([^/]+)/([^/]+\.so)\Z')
    inventory = {abi: {} for abi in ABIS}
    for name in names:
        if not name.endswith('.so'):
            continue
        match = pattern.fullmatch(name)
        require(match and match[2] in ABIS, f'Native library outside an expected architecture: {name}')
        module, abi, filename = match.groups()
        data = archive.read(name)
        if abi in ELF64_ABIS:
            native_library(data, name, machine=ABIS[abi])
        else:
            native_library_32(data, name, machine=ABIS[abi])
        if not bundle and require_stored:
            require(archive.getinfo(name).compress_type == ZIP_STORED, f'Native APK entry is compressed: {name}')
        key = f'{module}/{filename}' if module else filename
        inventory[abi][key] = {'size': len(data), 'sha256': hashlib.sha256(data).hexdigest()}
    return inventory


def native_library_32(data, name, *, machine):
    require(len(data) >= 52 and data[:6] == b'\x7fELF\x01\x01' and
            struct.unpack_from('<HH', data, 16) == (3, machine), f'Wrong 32-bit native artifact: {name}')
    phoff = struct.unpack_from('<I', data, 28)[0]
    entry_size, count = struct.unpack_from('<HH', data, 42)
    require(phoff >= 52 and entry_size >= 32 and phoff + entry_size * count <= len(data), f'Invalid ELF headers: {name}')
    headers = [struct.unpack_from('<IIIIIIII', data, phoff + index * entry_size) for index in range(count)]
    loads = [header for header in headers if header[0] == 1]
    require(loads, f'Missing ELF LOAD segment: {name}')
    for _, offset, address, _, file_size, memory_size, _, alignment in loads:
        require(alignment >= 4096 and not alignment & (alignment - 1) and offset % 4096 == address % 4096
                and file_size <= memory_size and offset + file_size <= len(data), f'Invalid 4 KB ELF LOAD: {name}')


def validate_native_inventory(inventory, expected_abis):
    present = {abi: files for abi, files in inventory.items() if files}
    require(present.keys() == set(expected_abis),
            f'Expected native ABIs {sorted(expected_abis)}, found {sorted(present)}')
    for abi, files in present.items():
        names = {name.rsplit('/', 1)[-1] for name in files}
        missing = CORE_NATIVE_LIBRARIES - names
        require(not missing, f'{abi} native libraries missing: {", ".join(sorted(missing))}')
        engines = [name for name in names if re.fullmatch(r'libtmessages\.\d+\.so', name)]
        require(len(engines) == 1, f'{abi} requires one libtmessages native engine')
    require(len({frozenset(files) for files in present.values()}) == 1, 'Native library filenames differ between ABIs')
    return present


def payload_sha256(archive, names):
    # Compare identical app payloads independently of ZIP order, compression and signing metadata.
    digest = hashlib.sha256()
    for name in sorted(names):
        if name.endswith('/') or APK_SIGNATURE_ENTRY.fullmatch(name) or re.fullmatch(r'lib/[^/]+/[^/]+\.so', name):
            continue
        encoded = name.encode('utf-8')
        digest.update(len(encoded).to_bytes(4, 'big'))
        digest.update(encoded)
        with archive.open(name) as member:
            digest.update(hashlib.file_digest(member, 'sha256').digest())
    return digest.hexdigest()


def inspect_archive(apk, *, expected_abis=None):
    with ZipFile(apk) as archive:
        names = archive.namelist()
        require(len(set(names)) == len(names), "Duplicate APK ZIP entries.")
        require(all(not name.startswith('/') and '\\' not in name and '..' not in name.split('/') for name in names),
                "Unsafe APK ZIP entry path.")
        require(not any(PRIVATE_ENTRY.fullmatch(name.rsplit('/', 1)[-1]) for name in names), "Unexpected private APK entry.")
        bad = archive.testzip()
        require(bad is None, f"APK ZIP CRC failure: {bad}")
        if expected_abis is None:
            libraries = [name for name in names if name.startswith('lib/') and name.endswith('.so')]
            require(libraries and all(len(name.split('/')) == 3 and name.split('/')[1] == ABI for name in libraries),
                    "Unexpected ZIP native library architecture.")
            for name in libraries:
                native_library(archive.read(name), name)
        else:
            inventory = validate_native_inventory(native_inventory(archive, names), expected_abis)
        dexes = [name for name in names if re.fullmatch(r'classes\d*\.dex', name)]
        require(dexes, "No DEX entries in APK.")
        found = set()
        for name in dexes:
            data = archive.read(name)
            require(b'login token to check ' not in data and b'saveLogInToken ' not in data, "Private login logging in DEX.")
            found.update(marker for marker in MARKERS if marker in data)
        require(not found or found == set(MARKERS), "Inconsistent diagnostic markers in DEX.")
        if expected_abis is None:
            return bool(found)
        return {'diagnosticEnabled': bool(found), 'nativeLibraries': inventory,
                'payloadSha256': payload_sha256(archive, names)}


def inspect_apk(apk, build_tools, java=None, *, expected_abis=None):
    apk, build_tools = Path(apk), Path(build_tools)
    before = apk.stat()
    exe = '.exe' if os.name == 'nt' else ''
    aapt = build_tools / ('aapt2' + exe)
    signer = ([java or 'java', '-jar', build_tools / 'lib/apksigner.jar'] if java or os.name == 'nt'
              else [build_tools / 'apksigner'])
    signed = run(*signer, 'verify', '--verbose', '--print-certs', apk).decode('utf-8', errors='replace').replace('\r\n', '\n')
    certs = re.findall(r'^Signer #\d+ certificate SHA-256 digest:\s*([a-f0-9]{64})\s*$', signed, re.M | re.I)
    require(certs == [SIGNER], "APK does not use the established Wegram signing certificate.")
    require(all(re.search(rf'^Verified using {scheme} scheme[^\r\n]+:\s*true\s*$', signed, re.M)
                for scheme in ('v1', 'v2')), "Required APK signature schemes did not verify.")

    badging = run(aapt, 'dump', 'badging', apk).decode('utf-8', errors='replace').replace('\r\n', '\n')
    identity = re.search(r"^package: name='([^']+)' versionCode='(\d+)' versionName='([^']+)'", badging, re.M)
    min_sdk = re.search(r"^(?:minSdkVersion|sdkVersion):'(\d+)'$", badging, re.M)
    target_sdk = re.search(r"^targetSdkVersion:'(\d+)'$", badging, re.M)
    native_code = re.search(r"^native-code:[ \t]*((?:'[^']+'[ \t]*)+)$", badging, re.M)
    abis = re.findall(r"'([^']+)'", native_code[1]) if native_code else []
    expected = tuple(expected_abis) if expected_abis is not None else (ABI,)
    require(expected and len(expected) == len(set(expected)) and all(abi in ABIS for abi in expected), "Invalid expected APK ABI set.")
    require(identity and identity[1] == PACKAGE and min_sdk and target_sdk
            and len(abis) == len(expected) and set(abis) == set(expected),
            "Unexpected APK manifest identity, SDK or ABI.")
    manifest = run(aapt, 'dump', 'xmltree', '--file', 'AndroidManifest.xml', apk).decode('utf-8', errors='replace')
    manifest = manifest.replace('http://schemas.android.com/apk/res/android:', 'android:').replace('\r\n', '\n')
    for attribute in ('debuggable', 'testOnly', 'jniDebuggable'):
        flags = re.findall(rf'^\s*A: android:{attribute}\([^\r\n]+$', manifest, re.M)
        require(len(flags) <= 1 and all(re.search(r'(?:=false|\(type 0x12\)0x0)\s*$', flag) for flag in flags),
                f"Unexpected APK manifest flag: {attribute}")
    require(not re.search(r'^\s*(?:E: (?:uses-split|instrumentation)\b|A: (?:split=|android:isSplitRequired\())', manifest, re.M),
            "Unexpected split APK or instrumentation.")
    developer_flags = re.findall(r'^\s*A: android:name\([^\r\n]+="app\.wegram\.android\.DEVELOPER_TOOLS"[^\r\n]*\r?\n([^\r\n]+)', manifest, re.M)
    developer_flag_count = len(re.findall(r'^\s*A: android:name\([^\r\n]+="app\.wegram\.android\.DEVELOPER_TOOLS"', manifest, re.M))
    require(developer_flag_count == len(developer_flags) <= 1 and all(
        re.search(r'(?:=true|\(type 0x12\)0x(?:1|ffffffff))\s*$', flag) for flag in developer_flags),
        "Invalid developer-tools manifest flag.")
    run(build_tools / ('zipalign' + exe), '-c', '-P', '16', '4', apk)
    if expected_abis is None:
        archive_facts = {'diagnosticEnabled': inspect_archive(apk)}
    else:
        archive_facts = inspect_archive(apk, expected_abis=expected)
        archive_facts['abis'] = list(expected)
        archive_facts['zipalign16KiB'] = 'PASS'
    digest = sha256(apk)
    after = apk.stat()
    require((before.st_size, before.st_mtime_ns, before.st_ino) == (after.st_size, after.st_mtime_ns, after.st_ino),
            "APK changed while verifying it.")
    return {
        'apkFileName': apk.name, 'apkSize': before.st_size, 'apkSha256': digest,
        'signingCertificateSha256': certs[0], 'packageName': identity[1], 'versionCode': int(identity[2]),
        'versionName': identity[3], 'minSdk': int(min_sdk[1]), 'targetSdk': int(target_sdk[1]),
        'abi': expected[0] if len(expected) == 1 else 'universal',
        'buildType': 'wegramDev' if developer_flags else 'release', **archive_facts,
    }
