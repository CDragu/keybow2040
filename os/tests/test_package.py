"""FAT32 ZIP assembly, real-format cpio fixtures, and failure cases."""
import gzip
import importlib.util
import json
from pathlib import Path
import stat
import struct
import tempfile
import unittest
from unittest.mock import patch
import zipfile

OS = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location('keybow_package', OS / 'scripts/package.py')
pkg = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pkg)


def cpio(entries):
    result = bytearray()
    for index, (name, (mode, content)) in enumerate(list(entries.items()) +
                                                  [('TRAILER!!!', (0, b''))]):
        encoded = name.encode() + b'\0'
        fields = [index, mode, 0, 0, 1, 0, len(content), 0, 0, 0, 0, len(encoded), 0]
        result += b'070701' + ''.join(f'{n:08x}' for n in fields).encode() + encoded
        result += b'\0' * (-len(result) % 4)
        result += content
        result += b'\0' * (-len(result) % 4)
    return gzip.compress(result, mtime=0)


class PackageTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        root = Path(self.tmp.name)
        self.images, self.legal, self.out = root / 'images', root / 'legal', root / 'out'
        self.entries = {name: (stat.S_IFREG | 0o755, b'file') for name in pkg.ROOTFS_FILES}
        self.entries['init'] = (stat.S_IFREG | 0o755, b'#!/bin/sh\nmount -t devtmpfs devtmpfs /dev\nexec /sbin/init\n')
        self.entries['etc/init.d/S99keybow'] = (stat.S_IFREG | 0o755, (OS / 'init/S99keybow').read_bytes())
        for name in ('RPi/_GPIO.so', 'spidev.so', 'fcntl.so'):
            self.entries['usr/lib/python3.12/lib-dynload/' + name] = (stat.S_IFREG | 0o755, b'extension')
        for name in ('spi-bcm2835', 'spidev', 'brcmfmac'):
            self.entries['lib/modules/6.6.28/kernel/' + name + '.ko.xz'] = (stat.S_IFREG | 0o644, b'module')
        # Check that symlinked firmware resolves to a packaged target.
        self.entries['lib/firmware/cypress/cyfmac43430-sdio.bin'] = (stat.S_IFREG | 0o644, b'firmware')
        self.entries['lib/firmware/brcm/brcmfmac43430-sdio.bin'] = (
            stat.S_IFLNK | 0o777, b'../cypress/cyfmac43430-sdio.bin')
        for name in pkg.BOOT_FILES.values():
            path = self.images / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b'boot firmware')
        kernel = bytearray(64)
        struct.pack_into('<I', kernel, 36, 0x016f2818)
        (self.images / 'zImage').write_bytes(kernel)
        dtb = bytearray(40) + b'raspberrypi,model-zero-w\0'
        struct.pack_into('>II', dtb, 0, 0xd00dfeed, len(dtb))
        (self.images / 'bcm2708-rpi-zero-w.dtb').write_bytes(dtb)
        self.write_rootfs()
        (self.legal / 'licenses/linux').mkdir(parents=True)
        (self.legal / 'licenses/linux/COPYING').write_text('license fixture')
        (self.legal / 'manifest.csv').write_text('PACKAGE,VERSION,LICENSE\nlinux,6.6.28,GPL-2.0\n')
        (self.legal / 'README').write_text('legal-info fixture')

    def write_rootfs(self):
        (self.images / 'rootfs.cpio.gz').write_bytes(cpio(self.entries))

    def build(self):
        return pkg.package(self.images, self.legal, self.out, 'a' * 40, 1796160000)

    def test_flat_zip_is_complete_and_has_no_credentials_or_unrelated_build_files(self):
        (self.images / 'wifi.conf').write_text('private input must not be copied')
        (self.images / 'pi-pairing.json').write_text('private input must not be copied')
        (self.images / 'rootfs.cpio').write_text('uncompressed duplicate')
        path = self.build()
        pkg.validate_zip(path)
        with zipfile.ZipFile(path) as archive:
            names = set(archive.namelist())
            self.assertTrue(set(pkg.BOOT_FILES) <= names)
            self.assertFalse({'wifi.conf', 'pi-pairing.json', 'rootfs.cpio'} & names)
            metadata = json.loads(archive.read('VERSION.json'))
            self.assertEqual(metadata['application_commit'], 'a' * 40)
            self.assertIn('LICENSES/target/linux/COPYING', names)
            self.assertIn('LICENSES/keybow-python/LICENSE', names)
        self.assertTrue((self.out / 'keybow-ai-os.zip.sha256').exists())

    def test_identical_inputs_produce_identical_zip(self):
        first = self.build().read_bytes()
        second = self.build().read_bytes()
        self.assertEqual(first, second)

    def test_missing_firmware_fails_before_output(self):
        (self.images / 'rpi-firmware/start.elf').unlink()
        with self.assertRaisesRegex(pkg.PackageError, 'start.elf'):
            self.build()
        self.assertFalse(self.out.exists())

    def test_incorrect_kernel_or_board_is_rejected(self):
        kernel = self.images / 'zImage'
        original = kernel.read_bytes()
        kernel.write_bytes(b'wrong architecture')
        with self.assertRaisesRegex(pkg.PackageError, 'ARM zImage'):
            self.build()
        kernel.write_bytes(original)
        (self.images / 'bcm2708-rpi-zero-w.dtb').write_bytes(b'other board')
        with self.assertRaisesRegex(pkg.PackageError, 'device tree'):
            self.build()

    def test_missing_init_driver_dhcp_or_wifi_firmware_fails(self):
        for name in ('init', 'usr/share/udhcpc/default.script',
                     'lib/modules/6.6.28/kernel/brcmfmac.ko.xz',
                     'lib/firmware/brcm/brcmfmac43430-sdio.raspberrypi,model-zero-w.txt'):
            with self.subTest(name=name):
                saved = self.entries.pop(name)
                self.write_rootfs()
                with self.assertRaises(pkg.PackageError):
                    self.build()
                self.entries[name] = saved

    def test_broken_firmware_symlink_fails(self):
        del self.entries['lib/firmware/cypress/cyfmac43430-sdio.bin']
        self.write_rootfs()
        with self.assertRaisesRegex(pkg.PackageError, 'Broken/cyclic'):
            self.build()

    def test_init_wrapper_and_module_loading_are_required(self):
        for name, bad in (('init', b'exec /sbin/init'),
                          ('etc/init.d/S99keybow', b'exec python3 /opt/keybow/supervisor.py')):
            with self.subTest(name=name):
                saved = self.entries[name]
                self.entries[name] = (stat.S_IFREG | 0o755, bad)
                self.write_rootfs()
                with self.assertRaises(pkg.PackageError):
                    self.build()
                self.entries[name] = saved

    def test_rootfs_credentials_are_rejected(self):
        self.entries['run/keybow/pi.json'] = (stat.S_IFREG | 0o600, b'private')
        self.write_rootfs()
        with self.assertRaisesRegex(pkg.PackageError, 'Credentials'):
            self.build()

    def test_missing_legal_notices_prevents_packaging(self):
        (self.legal / 'manifest.csv').unlink()
        with self.assertRaisesRegex(pkg.PackageError, 'legal-info'):
            self.build()

    def test_truncated_rootfs_and_unsafe_paths_are_rejected(self):
        with self.assertRaises(pkg.PackageError):
            pkg.rootfs_entries(gzip.compress(b'070701'))
        with self.assertRaisesRegex(pkg.PackageError, 'Unsafe'):
            pkg.rootfs_entries(cpio({'../escape': (stat.S_IFREG | 0o644, b'x')}))

    def test_modified_zip_payload_fails_checksum(self):
        original = self.build()
        corrupt = self.out / 'corrupt.zip'
        with zipfile.ZipFile(original) as source, zipfile.ZipFile(corrupt, 'w') as target:
            for info in source.infolist():
                target.writestr(info, b'tampered' if info.filename == 'config.txt' else source.read(info))
        with self.assertRaisesRegex(pkg.PackageError, 'Checksum mismatch'):
            pkg.validate_zip(corrupt)

    def test_wrapper_directory_is_not_a_boot_zip(self):
        path = self.out / 'wrapped.zip'
        self.out.mkdir()
        with zipfile.ZipFile(path, 'w') as archive:
            archive.writestr('folder/config.txt', b'example')
        with self.assertRaisesRegex(pkg.PackageError, 'ZIP root'):
            pkg.validate_zip(path)

    def test_fat32_incompatible_names_and_case_collisions_fail(self):
        for name in ('../escape', '/absolute', 'dir\\file', 'AUX.txt',
                     'file:stream', 'file.', 'file ', 'x' * 256):
            self.assertFalse(pkg.fat32_name(name), name)
        licenses = pkg.collect_licenses(self.legal)
        licenses['LICENSES/target/linux/copying'] = b'case collision'
        with patch.object(pkg, 'collect_licenses', return_value=licenses):
            with self.assertRaisesRegex(pkg.PackageError, 'collision'):
                self.build()


if __name__ == '__main__':
    unittest.main()
