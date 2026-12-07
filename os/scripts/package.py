#!/usr/bin/env python3
"""Assemble and verify a flat FAT32 boot ZIP from the pinned Buildroot output."""
import argparse
import gzip
import hashlib
import io
import json
from pathlib import Path, PurePosixPath
import re
import stat
import struct
import time
import zipfile

OS = Path(__file__).resolve().parents[1]
BUILDROOT_REVISION = 'a6758069c24166b757580af1ea30d3304d9fd5d1'
BOOT_FILES = {
    'bootcode.bin': 'rpi-firmware/bootcode.bin',
    'start.elf': 'rpi-firmware/start.elf',
    'fixup.dat': 'rpi-firmware/fixup.dat',
    'zImage': 'zImage',
    'bcm2708-rpi-zero-w.dtb': 'bcm2708-rpi-zero-w.dtb',
    'rootfs.cpio.gz': 'rootfs.cpio.gz',
}
ROOTFS_FILES = {
    'init', 'sbin/init', 'bin/busybox', 'sbin/modprobe', 'sbin/udhcpc',
    'usr/bin/python3', 'usr/sbin/wpa_supplicant',
    'usr/share/udhcpc/default.script', 'etc/init.d/S99keybow',
    'opt/keybow/supervisor.py', 'opt/keybow/configure.py',
    'opt/keybow/startup_leds.py', 'opt/keybow/diagnostics.py',
    'opt/keybow/bridge_runner.py', 'opt/keybow/pi/bridge.py',
    'opt/keybow/pi/service.py', 'opt/keybow/keybow/__init__.py',
    'opt/keybow/keybow_net/protocol.py',
    'lib/firmware/brcm/brcmfmac43430-sdio.bin',
    'lib/firmware/brcm/brcmfmac43430-sdio.raspberrypi,model-zero-w.txt',
}


class PackageError(ValueError):
    pass


def require(condition, message):
    if not condition:
        raise PackageError(message)


def fat32_name(name):
    parts = name.split('/')
    reserved = {'CON', 'PRN', 'AUX', 'NUL'} | {
        prefix + str(i) for prefix in ('COM', 'LPT') for i in range(1, 10)}
    return all(part not in ('', '.', '..') and len(part.encode('utf-16-le')) <= 510 and
               not part.endswith((' ', '.')) and
               part.split('.')[0].upper() not in reserved and
               not any(ord(c) < 32 or c in '<>:"\\|?*' for c in part) for part in parts)


def rootfs_entries(compressed):
    """Parse newc in memory, never extract paths or create device nodes."""
    with gzip.GzipFile(fileobj=io.BytesIO(compressed)) as stream:
        data = stream.read(256 * 1024 * 1024 + 1)
    require(len(data) <= 256 * 1024 * 1024, 'Rootfs exceeds 256 MiB validation limit')
    entries, offset = {}, 0
    while offset + 110 <= len(data):
        header = data[offset:offset + 110]
        require(header[:6] in (b'070701', b'070702'), 'Rootfs is not newc cpio')
        try:
            mode = int(header[14:22], 16)
            size = int(header[54:62], 16)
            name_size = int(header[94:102], 16)
        except ValueError as exc:
            raise PackageError('Invalid cpio header') from exc
        name_start = offset + 110
        require(1 <= name_size <= 4096 and name_start + name_size <= len(data),
                'Invalid cpio name length')
        require(data[name_start + name_size - 1] == 0, 'Invalid cpio name terminator')
        name = data[name_start:name_start + name_size - 1].decode('utf-8')
        start = (name_start + name_size + 3) & ~3
        require(start + size <= len(data), 'Truncated cpio payload')
        if name == 'TRAILER!!!':
            return entries
        name = name.removeprefix('./')
        require(not name.startswith('/') and '..' not in PurePosixPath(name).parts,
                'Unsafe cpio path')
        require(name not in entries, 'Duplicate cpio path: ' + name)
        entries[name] = (mode, data[start:start + size])
        offset = (start + size + 3) & ~3
    raise PackageError('Rootfs cpio trailer missing')


def validate_rootfs(compressed, *, check_startup=True):
    entries = rootfs_entries(compressed)
    missing = ROOTFS_FILES - entries.keys()
    require(not missing, 'Missing rootfs files: ' + ', '.join(sorted(missing)))
    # Firmware entries are often relative symlinks into cypress/.
    def resolve(name, seen=None):
        seen = set() if seen is None else seen
        require(name not in seen and name in entries, 'Broken/cyclic rootfs link: ' + name)
        seen.add(name)
        mode, content = entries[name]
        if stat.S_ISLNK(mode):
            target = content.decode('utf-8')
            import posixpath
            target = posixpath.normpath(target.lstrip('/') if target.startswith('/') else
                                       posixpath.join(posixpath.dirname(name), target))
            return resolve(target, seen)
        require(stat.S_ISREG(mode) and bool(content), 'Empty/non-file rootfs entry: ' + name)
        return content
    for name in ROOTFS_FILES:
        resolve(name)
    for pattern, label in (
        (r'(^|/)RPi/_GPIO[^/]*\.so$', 'RPi.GPIO'),
        (r'(^|/)spidev[^/]*\.so$', 'Python spidev'),
        (r'(^|/)fcntl[^/]*\.so$', 'Python fcntl'),
        (r'/spi-bcm2835\.ko(?:\.(?:xz|gz|zst))?$', 'SPI controller driver'),
        (r'/spidev\.ko(?:\.(?:xz|gz|zst))?$', 'SPI device driver'),
        (r'/brcmfmac\.ko(?:\.(?:xz|gz|zst))?$', 'Wi-Fi driver'),
    ):
        require(any(re.search(pattern, name) for name in entries), 'Missing ' + label)
    require(b'devtmpfs' in resolve('init'), 'Init wrapper must mount devtmpfs')
    for name in ('init', 'etc/init.d/S99keybow', 'usr/share/udhcpc/default.script'):
        require(entries[name][0] & 0o111, 'Rootfs script is not executable: ' + name)
    if check_startup:
        service = resolve('etc/init.d/S99keybow')
        for module in (b'spi-bcm2835', b'spidev', b'brcmfmac'):
            require(module in service and b'modprobe' in service,
                    'Startup does not load hardware modules')
    require(not any(name in entries for name in ('opt/keybow/pi.json', 'boot/wifi.conf',
                                                'boot/pi-pairing.json', 'run/keybow/pi.json',
                                                'run/keybow/wpa.conf')),
            'Credentials found in rootfs')


def collect_boot(images, *, check_startup=True):
    files = {}
    for dest, source in BOOT_FILES.items():
        path = images / source
        require(path.is_file() and path.stat().st_size > 0, 'Missing/empty boot file: ' + source)
        files[dest] = path.read_bytes()
    require(files['zImage'][36:40] == struct.pack('<I', 0x016f2818),
            'Kernel is not an ARM zImage')
    dtb = files['bcm2708-rpi-zero-w.dtb']
    require(len(dtb) >= 40 and dtb[:4] == b'\xd0\x0d\xfe\xed' and
            int.from_bytes(dtb[4:8], 'big') == len(dtb) and
            b'raspberrypi,model-zero-w\0' in dtb, 'Incorrect Pi Zero W device tree')
    validate_rootfs(files['rootfs.cpio.gz'], check_startup=check_startup)
    for name in ('config.txt', 'cmdline.txt', 'wifi.conf.example', 'README.txt'):
        files[name] = (OS / 'boot' / name).read_bytes().replace(b'\r\n', b'\n')
    config = files['config.txt'].decode()
    for setting in ('kernel=zImage', 'device_tree=bcm2708-rpi-zero-w.dtb',
                    'initramfs rootfs.cpio.gz followkernel', 'dtparam=spi=on',
                    'start_file=start.elf', 'fixup_file=fixup.dat', 'gpu_mem=32'):
        require(setting in config.splitlines(), 'Incorrect boot setting: ' + setting)
    cmdline = files['cmdline.txt'].decode().splitlines()
    require(len(cmdline) == 1 and 'rdinit=/init' in cmdline[0].split() and
            'root=' not in cmdline[0], 'Kernel must use the devtmpfs init wrapper and RAM root')
    return files


def collect_licenses(legal):
    files = {}
    for name in ('manifest.csv', 'README'):
        path = legal / name
        require(path.is_file() and path.stat().st_size, 'Missing Buildroot legal-info/' + name)
        files['LICENSES/' + name] = path.read_bytes()
    licenses = legal / 'licenses'
    require(licenses.is_dir(), 'Missing target license notices')
    for path in sorted(licenses.rglob('*')):
        if path.is_file():
            files['LICENSES/target/' + path.relative_to(licenses).as_posix()] = path.read_bytes()
    require(len(files) > 2, 'No target license notices collected')
    files['LICENSES/keybow-python/LICENSE'] = (OS / 'vendor/keybow/LICENSE').read_bytes()
    return files


def validate_zip(path):
    with zipfile.ZipFile(path) as archive:
        names = archive.namelist()
        require(len(names) == len(set(n.casefold() for n in names)), 'Duplicate/case-colliding ZIP names')
        for info in archive.infolist():
            name = info.filename
            require(fat32_name(name) and
                    not stat.S_ISLNK(info.external_attr >> 16), 'Unsafe ZIP entry')
        required = set(BOOT_FILES) | {'config.txt', 'cmdline.txt', 'wifi.conf.example',
                                    'README.txt', 'VERSION.json', 'SHA256SUMS'}
        require(required <= set(names), 'Boot files must be at ZIP root')
        require(not {'wifi.conf', 'pi-pairing.json'} & set(names), 'ZIP contains user credentials')
        sums = {}
        for line in archive.read('SHA256SUMS').decode().splitlines():
            digest, name = line.split('  ', 1)
            require(name not in sums, 'Duplicate checksum entry')
            sums[name] = digest
        require(set(sums) == set(names) - {'SHA256SUMS'}, 'Incomplete checksum manifest')
        for name, digest in sums.items():
            require(hashlib.sha256(archive.read(name)).hexdigest() == digest,
                    'Checksum mismatch: ' + name)


def package(images, legal, output, revision, epoch):
    require(re.fullmatch(r'[a-f0-9]{40}', revision) is not None, 'Expected full application commit SHA')
    files = collect_boot(images)
    files.update(collect_licenses(legal))
    files['VERSION.json'] = (json.dumps({
        'name': 'Keybow AI OS', 'status': 'experimental-unverified-on-hardware',
        'target': 'original-12-key-keybow-pi-zero-w', 'application_commit': revision,
        'buildroot_tag': '2025.02.9', 'buildroot_commit': BUILDROOT_REVISION,
        'source_date_epoch': epoch,
    }, indent=2, sort_keys=True) + '\n').encode()
    files['SHA256SUMS'] = ''.join(hashlib.sha256(data).hexdigest() + '  ' + name + '\n'
                                   for name, data in sorted(files.items())).encode()
    require(all(fat32_name(name) for name in files), 'Filename is not compatible with FAT32')
    require(len(files) == len({name.casefold() for name in files}), 'FAT32 filename collision')
    output.mkdir(parents=True, exist_ok=True)
    destination = output / 'keybow-ai-os.zip'
    date = time.gmtime(max(315532800, epoch))[:6]  # ZIP cannot represent pre-1980 dates.
    with zipfile.ZipFile(destination, 'w', compression=zipfile.ZIP_DEFLATED, compresslevel=9) as archive:
        for name, data in sorted(files.items()):
            require(len(data) < 0xffffffff, 'File exceeds FAT32 size limit: ' + name)
            info = zipfile.ZipInfo(name, date_time=date)
            info.create_system = 3
            info.external_attr = (stat.S_IFREG | 0o644) << 16
            info.compress_type = zipfile.ZIP_DEFLATED
            archive.writestr(info, data)
    validate_zip(destination)
    digest = hashlib.sha256(destination.read_bytes()).hexdigest()
    (output / 'keybow-ai-os.zip.sha256').write_text(digest + '  keybow-ai-os.zip\n', encoding='ascii')
    return destination


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--images', type=Path)
    parser.add_argument('--legal-info', type=Path)
    parser.add_argument('--output', type=Path)
    parser.add_argument('--revision')
    parser.add_argument('--epoch', type=int, default=315532800)
    parser.add_argument('--verify', type=Path, help='verify an assembled ZIP and its internal checksums')
    args = parser.parse_args()
    try:
        if args.verify:
            validate_zip(args.verify)
            print('ZIP layout and checksums verified')
        else:
            if not all((args.images, args.legal_info, args.output, args.revision)):
                parser.error('--images, --legal-info, --output and --revision are required')
            print(package(args.images, args.legal_info, args.output, args.revision, args.epoch))
    except (OSError, ValueError, zipfile.BadZipFile) as exc:
        parser.exit(1, 'Packaging failed: ' + str(exc) + '\n')


if __name__ == '__main__':
    main()
