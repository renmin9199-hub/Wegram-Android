import hashlib
import struct
import tempfile
import unittest
from argparse import Namespace
from pathlib import Path
from zipfile import ZIP_DEFLATED, ZIP_STORED, ZipFile

from apk_release import ABIS, CORE_NATIVE_LIBRARIES, ELF64_ABIS, inspect_archive
from verify_aab import PLAY_PACKAGE, binary_inventory, verify


def library(abi, alignment_override=None):
    elf64 = abi in ELF64_ABIS
    header_size, entry_size = (64, 56) if elf64 else (52, 32)
    data = bytearray(header_size + entry_size)
    data[:7] = b'\x7fELF' + bytes([2 if elf64 else 1, 1, 1])
    struct.pack_into('<HH', data, 16, 3, ABIS[abi])
    if elf64:
        struct.pack_into('<Q', data, 32, header_size)
        struct.pack_into('<HH', data, 54, entry_size, 1)
        struct.pack_into('<IIQQQQQQ', data, header_size, 1, 5, 0, 0, 0, len(data), len(data),
                         alignment_override or 16384)
    else:
        struct.pack_into('<I', data, 28, header_size)
        struct.pack_into('<HH', data, 42, entry_size, 1)
        struct.pack_into('<IIIIIIII', data, header_size, 1, 0, 0, 0, len(data), len(data), 5,
                         alignment_override or 4096)
    return data


class NativeArtifactTest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)

    def apk(self, filename, abis, *, changed=None, signature=b'signing bytes', dex=b'dex payload'):
        apk = self.root / filename
        with ZipFile(apk, 'w') as archive:
            archive.writestr('AndroidManifest.xml', b'manifest')
            archive.writestr('classes.dex', dex)
            archive.writestr('META-INF/WEGRAM.RSA', signature)
            for abi in abis:
                for lib in sorted(CORE_NATIVE_LIBRARIES | {'libtmessages.49.so'}):
                    data = library(abi)
                    method = ZIP_STORED
                    if changed and (abi, lib) == changed[:2]:
                        data, method = changed[2:]
                    if data is not None:
                        archive.writestr(f'lib/{abi}/{lib}', data, compress_type=method)
        return apk

    def test_universal_and_single_share_payload_and_report_native_bytes(self):
        universal = inspect_archive(self.apk('universal.apk', ABIS), expected_abis=ABIS)
        self.assertEqual(set(universal['nativeLibraries']), set(ABIS))
        for abi in ABIS:
            with self.subTest(abi=abi):
                single = inspect_archive(self.apk('single.apk', [abi], signature=b'another signature'), expected_abis=[abi])
                data = library(abi)
                self.assertEqual(universal['payloadSha256'], single['payloadSha256'])
                self.assertEqual(universal['nativeLibraries'][abi], single['nativeLibraries'][abi])
                self.assertEqual(single['nativeLibraries'][abi]['libtmessages.49.so'],
                                 {'size': len(data), 'sha256': hashlib.sha256(data).hexdigest()})
        changed = inspect_archive(self.apk('changed.apk', ['x86'], dex=b'changed dex'), expected_abis=['x86'])
        self.assertNotEqual(universal['payloadSha256'], changed['payloadSha256'])

    def test_rejects_missing_architecture_and_core_library(self):
        apk = self.apk('single.apk', ['x86'])
        with self.assertRaisesRegex(ValueError, 'Expected native ABIs'):
            inspect_archive(apk, expected_abis=ABIS)
        apk = self.apk('missing.apk', ABIS, changed=('x86', 'libtwidget.so', None, ZIP_STORED))
        with self.assertRaisesRegex(ValueError, 'x86 native libraries missing: libtwidget.so'):
            inspect_archive(apk, expected_abis=ABIS)

    def test_play_cannot_ship_a_32_bit_architecture_without_its_64_bit_companion(self):
        for abi in ('armeabi-v7a', 'x86'):
            with self.subTest(abi=abi), self.assertRaisesRegex(ValueError, 'requires its 64-bit companion'):
                verify(Namespace(expected_package=PLAY_PACKAGE, expected_abis=abi), {})

    def test_rejects_wrong_elf_and_insufficient_64_bit_alignment(self):
        apk = self.apk('wrong.apk', ['x86'], changed=('x86', 'libtwidget.so', library('armeabi-v7a'), ZIP_STORED))
        with self.assertRaisesRegex(ValueError, 'Wrong 32-bit native artifact'):
            inspect_archive(apk, expected_abis=['x86'])
        apk = self.apk('misaligned.apk', ['x86_64'],
                       changed=('x86_64', 'libtwidget.so', library('x86_64', 4096), ZIP_STORED))
        with self.assertRaisesRegex(ValueError, 'Invalid 16 KB ELF LOAD'):
            inspect_archive(apk, expected_abis=['x86_64'])

    def test_release_apk_requires_stored_entries_bundle_may_compress(self):
        apk = self.apk('compressed.apk', ['x86'], changed=('x86', 'libtwidget.so', library('x86'), ZIP_DEFLATED))
        with self.assertRaisesRegex(ValueError, 'Native APK entry is compressed'):
            inspect_archive(apk, expected_abis=['x86'])
        bundle = self.root / 'bundle.aab'
        data = library('x86')
        with ZipFile(bundle, 'w', ZIP_DEFLATED) as archive:
            archive.writestr('base/lib/x86/libtwidget.so', data)
        with ZipFile(bundle) as archive:
            inventory, _ = binary_inventory(archive, archive.namelist(), bundle=True)
            self.assertEqual(inventory['x86']['base/libtwidget.so'], hashlib.sha256(data).hexdigest())


if __name__ == '__main__':
    unittest.main()
