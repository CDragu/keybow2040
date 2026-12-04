"""Keybow OS userspace diagnostics. No key events or approval decisions.

The supervisor uses SPI only, then closes it before starting the GPIO bridge.
The bridge reuses the pure renderer through its own hardware adapter.
"""
import ipaddress
import logging
import math
from pathlib import Path
import socket
import struct
import time

OFF = (0, 0, 0)
RED, GREEN, BLUE = (60, 0, 0), (0, 60, 0), (0, 0, 60)
AMBER, PURPLE, CYAN = (45, 22, 0), (32, 0, 45), (0, 40, 45)
ERRORS = {'boot': 1, 'wifi_config': 2, 'pair_config': 3, 'driver': 4,
          'wifi_auth': 5, 'association_timeout': 6, 'dhcp_timeout': 7,
          'desktop': 8, 'desktop_auth': 9, 'bridge': 10}


def frame(stage, now):
    """Bounded RGB frames; error N steadily lights logical keys 0 through N-1."""
    if stage in ERRORS:
        count = ERRORS[stage]
        return (RED,) * count + (OFF,) * (12 - count)
    if stage == 'starting':
        return (AMBER,) * 2 + (OFF,) * 10
    if stage == 'hardware':
        return (PURPLE,) * 4 + (OFF,) * 8
    if stage == 'online':
        return (GREEN,) * 12
    if stage == 'connected':
        return (CYAN,) * 12
    if stage == 'associating':
        return tuple(BLUE if i == int(now * 8) % 6 else OFF for i in range(12))
    if stage == 'dhcp':
        return (BLUE,) * 6 + tuple(BLUE if i == int(now * 8) % 6 else OFF
                                  for i in range(6))
    strength = 0.25 + 0.75 * (1 + math.sin(now * 3)) / 2
    return (tuple(int(c * strength) for c in AMBER),) * 12


def self_test_frame(age):
    """RGB channels followed by a walk through all 12 logical key positions."""
    if age < 0.9:
        return ((RED, GREEN, BLUE)[min(2, int(age / 0.3))],) * 12
    index = int((age - 0.9) / 0.1)
    if index < 12:
        return tuple(CYAN if i == index else OFF for i in range(12))
    return None


class SpiPixels:
    """SPI-only startup owner: deliberately never initializes GPIO callbacks."""
    def __init__(self):
        from spidev import SpiDev
        self.spi = SpiDev()
        try:
            self.spi.open(0, 0)
            self.spi.max_speed_hz = 1000000
        except Exception:
            self.spi.close()
            raise

    def show(self, pixels):
        # Original Pimoroni FULL mapping, logical key -> physical APA102 index.
        mapping = (3, 7, 11, 2, 6, 10, 1, 5, 9, 0, 4, 8)
        ordered = [OFF] * 12
        for index, color in enumerate(pixels):
            ordered[mapping[index]] = color
        data = [0] * 8
        for r, g, b in ordered:
            data.extend((0xff, b, g, r))
        self.spi.xfer2(data + [0xff] * 4)

    def close(self):
        # No clear on handoff: never write after another process takes control.
        self.spi.close()


class Display:
    def __init__(self, factory=SpiPixels):
        self.factory, self.device = factory, None
        self.retry_at = 0
        self.last_stage = None

    def show(self, stage, now, pixels=None):
        if stage != self.last_stage:
            logging.getLogger('keybow.startup').info('LED stage: %s', stage)
            self.last_stage = stage
        if self.device is None and now < self.retry_at:
            return
        try:
            if self.device is None:
                self.device = self.factory()
            self.device.show(pixels if pixels is not None else frame(stage, now))
        except (ImportError, OSError, RuntimeError):
            self.release()
            self.retry_at = now + 10
            logging.getLogger('keybow.startup').warning('Startup SPI LEDs unavailable; retrying')

    def release(self):
        if self.device is not None:
            try:
                self.device.close()
            except OSError:
                pass
            self.device = None


class WifiProbe:
    """Read local wpa status/events without spawning commands or logging secrets."""
    def __init__(self, runtime=Path('/run/keybow')):
        self.runtime = runtime
        self.sock = None
        self.path = runtime / 'led-wpa.sock'
        self.auth_failed = False

    def _event(self, data):
        if b'WRONG_KEY' in data or b'auth_failures=' in data:
            self.auth_failed = True
        if b'CTRL-EVENT-CONNECTED' in data:
            self.auth_failed = False

    def _status(self):
        if self.sock is None:
            self.path.unlink(missing_ok=True)
            self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM)
            self.sock.settimeout(0.05)
            self.sock.bind(str(self.path))
            self.sock.connect('/run/wpa_supplicant/wlan0')
            self.sock.send(b'ATTACH')
            if self.sock.recv(4096).strip() != b'OK':
                raise OSError('wpa monitor unavailable')
        # Drain queued events before issuing STATUS; bound work under event storms.
        self.sock.setblocking(False)
        for _ in range(32):
            try:
                self._event(self.sock.recv(4096))
            except BlockingIOError:
                break
        self.sock.settimeout(0.05)
        self.sock.send(b'STATUS')
        deadline = time.monotonic() + 0.1
        while time.monotonic() < deadline:
            data = self.sock.recv(4096)
            if data.startswith(b'<'):
                self._event(data)
                continue
            return dict(line.split('=', 1) for line in data.decode('utf-8', 'replace').splitlines()
                        if '=' in line)
        raise OSError('wpa status unavailable')

    @staticmethod
    def has_address():
        import fcntl  # Linux only, imported lazily for hardware-free tests.
        with socket.socket(socket.AF_INET, socket.SOCK_DGRAM) as sock:
            result = fcntl.ioctl(sock.fileno(), 0x8915, struct.pack('256s', b'wlan0'))
        address = ipaddress.ip_address(socket.inet_ntoa(result[20:24]))
        return not (address.is_unspecified or address.is_loopback or address.is_link_local)

    def __call__(self):
        if not (self.runtime / 'wpa.conf').exists():
            return 'wifi_config'
        try:
            status = self._status()
            if status.get('wpa_state') == 'COMPLETED':
                self.auth_failed = False
                try:
                    return 'online' if self.has_address() else 'dhcp'
                except OSError:
                    return 'dhcp'
            return 'wifi_auth' if self.auth_failed else 'associating'
        except OSError:
            self.close()
            return 'driver'

    def close(self):
        if self.sock is not None:
            self.sock.close()
            self.sock = None
        self.path.unlink(missing_ok=True)


class NetworkStatus:
    """Cache the probe at 1 Hz; animations never sleep or block key scanning."""
    def __init__(self, probe=None):
        self.probe = probe if probe is not None else WifiProbe()
        self.next_probe = 0
        self.state, self.since = None, 0

    def stage(self, now):
        if now >= self.next_probe:
            self.next_probe = now + 1
            state = self.probe()
            if state != self.state:
                self.state, self.since = state, now
        if self.state == 'associating' and now - self.since >= 30:
            return 'association_timeout'
        if self.state == 'dhcp' and now - self.since >= 30:
            return 'dhcp_timeout'
        return self.state

    def close(self):
        if hasattr(self.probe, 'close'):
            self.probe.close()


class BridgeStatus:
    def __init__(self, network=None, report=None):
        self.network = network if network is not None else NetworkStatus()
        self.online_since = None
        self.started = None
        self.report = report
        self.last_reported = None

    def report_stage(self, stage):
        if self.report is not None and stage != self.last_reported:
            self.report(stage, error_code=ERRORS.get(stage))
            self.last_reported = stage

    def show(self, stage, now):
        self.report_stage(stage)
        return frame(stage, now)

    def frame(self, now, ready, error=None):
        # Initial authenticated state must have been received before giving up LEDs.
        if ready:
            self.online_since = None
            self.report_stage('connected')
            return None
        if self.started is None:
            self.started = now
        if now - self.started < 0.4:
            return self.show('hardware', now)
        stage = self.network.stage(now)
        if stage != 'online':
            self.online_since = None
            return self.show(stage, now)
        if self.online_since is None:
            self.online_since = now
        age = now - self.online_since
        if age < 1:
            return self.show('online', age)
        return self.show('desktop_auth' if error == 'auth' else
                     'desktop' if age >= 15 else 'desktop_connecting', now)

    def close(self):
        self.network.close()
