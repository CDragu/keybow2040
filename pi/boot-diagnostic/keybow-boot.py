#!/usr/bin/env python3
"""Offline 12-key Keybow boot diagnostic, using only Python's standard library."""
import array
import fcntl
import json
import math
import os
from pathlib import Path
import shutil
import socket
import subprocess
import time

COUNT = 12
COLORS = {'searching': (0, 60, 220), 'waiting-ip': (220, 95, 0),
          'ssh-unavailable': (0, 190, 190), 'ready': (0, 190, 35),
          'timeout': (220, 0, 0), 'no-interface': (130, 0, 220)}


def frame(pixels):
    if len(pixels) != COUNT:
        raise ValueError('expected 12 pixels')
    return b'\0' * 4 + b''.join(bytes((0xe8, b, g, r)) for r, g, b in pixels) + b'\xff' * 4


def run(*args):
    try:
        return subprocess.run(args, capture_output=True, text=True, timeout=2, check=False).stdout.strip()
    except (OSError, subprocess.TimeoutExpired):
        return ''


def json_run(*args):
    try:
        return json.loads(run(*args)) or []
    except ValueError:
        return []


def interface():
    wireless = sorted(p.name for p in Path('/sys/class/net').glob('*') if (p / 'wireless').exists() or (p / 'phy80211').exists())
    return 'wlan0' if 'wlan0' in wireless else next(iter(wireless), None)


def associated(dev):
    output = run('iw', 'dev', dev, 'link') if shutil.which('iw') else ''
    if output.startswith('Connected to '):
        return True
    if output.startswith('Not connected'):
        return False
    try:
        return (Path('/sys/class/net') / dev / 'carrier').read_text().strip() == '1'
    except OSError:
        return False


def ssh_responds(address):
    try:
        with socket.create_connection((address, 22), timeout=0.5) as s:
            s.settimeout(0.5)
            return s.recv(256).startswith(b'SSH-')
    except OSError:
        return False


def classify(dev, linked, address, ssh, elapsed):
    if not dev:
        return 'no-interface'
    if not linked:
        return 'timeout' if elapsed >= 45 else 'searching'
    if not address:
        return 'waiting-ip'
    return 'ready' if ssh else 'ssh-unavailable'


def snapshot():
    dev = interface()
    linked = associated(dev) if dev else False
    address = ''
    gateway = ''
    if dev:
        for item in json_run('ip', '-j', '-4', 'addr', 'show', 'dev', dev):
            for info in item.get('addr_info', []):
                candidate = info.get('local', '')
                if info.get('scope') == 'global' and candidate and not candidate.startswith('169.254.'):
                    address = candidate
                    break
            if address:
                break
        routes = json_run('ip', '-j', '-4', 'route', 'show', 'default', 'dev', dev)
        gateway = next((r.get('gateway', '') for r in routes if r.get('gateway')), '')
    ssh = bool(linked and address and ssh_responds(address))
    nm = run('nmcli', '-t', '-f', 'GENERAL.STATE,GENERAL.REASON', 'device', 'show', dev) if dev and shutil.which('nmcli') else ''
    return dev, linked, address, gateway, ssh, nm


class LEDs:
    def __init__(self):
        self.fd = None
        self.error = ''
        self.path = Path('/dev/spidev0.0')
        self.next_attempt = 0

    def show(self, pixels):
        try:
            if self.fd is None:
                if time.monotonic() < self.next_attempt:
                    return
                self.next_attempt = time.monotonic() + 2
                self.fd = os.open(self.path, os.O_WRONLY)
                # SPI mode 0, eight bits per word, 1 MHz; Linux spidev ioctls.
                fcntl.ioctl(self.fd, 0x40016b01, bytes((0,)))
                fcntl.ioctl(self.fd, 0x40016b03, bytes((8,)))
                fcntl.ioctl(self.fd, 0x40046b04, array.array('I', [1000000]))
            payload = frame(pixels)
            if os.write(self.fd, payload) != len(payload):
                raise OSError('short SPI write')
            self.error = ''
        except OSError as exc:
            self.error = str(exc)
            if self.fd is not None:
                os.close(self.fd)
                self.fd = None


def boot_dir():
    for path in (Path('/boot/firmware'), Path('/boot')):
        if (path / 'keybow-diagnostic.enabled').is_file():
            return path
    raise RuntimeError('SD diagnostic marker not found')


def persist(path, message):
    tmp = path.with_suffix('.tmp')
    with tmp.open('w', encoding='utf-8') as out:
        out.write(message)
        out.flush()
        os.fsync(out.fileno())
    tmp.replace(path)


def report(boot, message):
    print(message, flush=True)
    try:
        persist(boot / 'keybow-status.txt', message + '\n')
        log = boot / 'keybow-boot.log'
        if log.exists() and log.stat().st_size > 128 * 1024:
            log.replace(boot / 'keybow-boot.previous.log')
        with log.open('a', encoding='utf-8') as out:
            out.write(message + '\n---\n')
            out.flush()
            os.fsync(out.fileno())
    except OSError as exc:
        print('SD log failed:', exc, flush=True)


def main():
    boot = boot_dir()
    leds = LEDs()
    started = time.monotonic()
    report(boot, 'Diagnostic started; hostname=' + socket.gethostname())
    for i in range(COUNT):
        leds.show([(120, 120, 120) if j <= i else (0, 0, 0) for j in range(COUNT)])
        time.sleep(0.065)
    last = None
    next_poll = 0
    disconnected_at = started
    previous_link = False
    state = 'searching'
    data = (None, False, '', '', False, '')
    while True:
        now = time.monotonic()
        if now >= next_poll:
            data = snapshot()
            dev, linked, address, gateway, ssh, nm = data
            if previous_link and not linked:
                disconnected_at = now
            previous_link = linked
            state = classify(dev, linked, address, ssh, now - disconnected_at)
            next_poll = now + 2
        color = COLORS[state]
        scale = (0.25 + 0.75 * (1 + math.sin(now * 4)) / 2) if state == 'searching' else (1 if int(now * 3) % 2 else 0.08) if state == 'timeout' else 1
        leds.show([tuple(int(c * scale) for c in color)] * COUNT)
        current = (state, data, leds.error)
        if current != last:
            dev, linked, address, gateway, ssh, nm = data
            report(boot, '\n'.join((f'uptime_seconds={int(now-started)}', f'state={state}',
                f'hostname={socket.gethostname()}', f'interface={dev or "none"}',
                f'wifi_associated={linked}', f'ipv4={address or "none"}', f'gateway={gateway or "none"}',
                f'local_ssh_banner={ssh}', f'led_error={leds.error or "none"}', nm)))
            last = current
        time.sleep(0.12)


if __name__ == '__main__':
    main()
