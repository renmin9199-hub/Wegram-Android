"""Independent binary checks based on the existing public-beta and diagnostic checks."""

import os
import re
import struct
from pathlib import Path
from zipfile import ZipFile

from release_common import ABI, PACKAGE, SIGNER, require, run, sha256

MARKERS = (b"WG.Glass.Mode", b"Legacy host-driven capture", b"Legacy dock fade", b"WG.Glass.Dialogs.capture")
PRIVATE_ENTRY = re.compile(r"(?:wegram\.local\.properties|google-services\.json|id_rsa|id_ed25519|.+\.(?:jks|keystore|p12|pfx|session|log))\Z", re.I)
PAGE = 16384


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


def inspect_archive(apk):
    with ZipFile(apk) as archive:
        names = archive.namelist()
        require(len(set(names)) == len(names), "Duplicate APK ZIP entries.")
        require(all(not name.startswith('/') and '\\' not in name and '..' not in name.split('/') for name in names),
                "Unsafe APK ZIP entry path.")
        require(not any(PRIVATE_ENTRY.fullmatch(name.rsplit('/', 1)[-1]) for name in names), "Unexpected private APK entry.")
        bad = archive.testzip()
        require(bad is None, f"APK ZIP CRC failure: {bad}")
        libraries = [name for name in names if name.startswith('lib/') and name.endswith('.so')]
        require(libraries and all(len(name.split('/')) == 3 and name.split('/')[1] == ABI for name in libraries),
                "Unexpected ZIP native library architecture.")
        for name in libraries:
            native_library(archive.read(name), name)
        dexes = [name for name in names if re.fullmatch(r'classes\d*\.dex', name)]
        require(dexes, "No DEX entries in APK.")
        found = set()
        for name in dexes:
            data = archive.read(name)
            require(b'login token to check ' not in data and b'saveLogInToken ' not in data, "Private login logging in DEX.")
            found.update(marker for marker in MARKERS if marker in data)
        require(not found or found == set(MARKERS), "Inconsistent diagnostic markers in DEX.")
        return bool(found)


def inspect_apk(apk, build_tools, java=None):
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
    abi = re.search(r"^native-code:\s*'([^']+)'\s*$", badging, re.M)
    require(identity and identity[1] == PACKAGE and min_sdk and target_sdk and abi and abi[1] == ABI,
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
    diagnostic = inspect_archive(apk)
    digest = sha256(apk)
    after = apk.stat()
    require((before.st_size, before.st_mtime_ns, before.st_ino) == (after.st_size, after.st_mtime_ns, after.st_ino),
            "APK changed while verifying it.")
    return {
        'apkFileName': apk.name, 'apkSize': before.st_size, 'apkSha256': digest,
        'signingCertificateSha256': certs[0], 'packageName': identity[1], 'versionCode': int(identity[2]),
        'versionName': identity[3], 'minSdk': int(min_sdk[1]), 'targetSdk': int(target_sdk[1]), 'abi': abi[1],
        'buildType': 'wegramDev' if developer_flags else 'release', 'diagnosticEnabled': diagnostic,
    }
