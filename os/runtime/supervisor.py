#!/usr/bin/env python3
"""Experimental RAM-root startup supervisor for the original Keybow.

Configuration is read only from the FAT boot partition. Children never get
credentials as command-line arguments. This service does not make approvals.
"""
import logging
import os
from pathlib import Path
import signal
import subprocess
import time

import configure
import startup_leds
import diagnostics

LOG = logging.getLogger('keybow.startup')
BOOT = Path('/boot')
RUNTIME = Path('/run/keybow')
RETRY_SECONDS = 10


class Child:
    def __init__(self, name, argv, spawn=subprocess.Popen, stderr=subprocess.DEVNULL,
                 on_failure=None):
        self.name, self.argv, self.spawn = name, argv, spawn
        self.stderr = stderr
        self.on_failure = on_failure
        self.process = None
        self.retry_at = 0

    def tick(self, now):
        if self.process is not None and self.process.poll() is None:
            return True
        if self.process is not None:
            LOG.warning('%s stopped with exit code %s; retrying', self.name, self.process.poll())
            if self.on_failure:
                self.on_failure(self.name, exit_code=self.process.poll())
            self.process = None
            self.retry_at = now + RETRY_SECONDS
        if now < self.retry_at:
            return False
        try:
            self.process = self.spawn(self.argv, cwd='/opt/keybow',
                                      stdin=subprocess.DEVNULL,
                                      stdout=subprocess.DEVNULL,
                                      stderr=self.stderr)
            return True
        except OSError as exc:
            LOG.warning('%s could not start; retrying', self.name)
            if self.on_failure:
                self.on_failure(self.name, errno=exc.errno)
            self.retry_at = now + RETRY_SECONDS
            return False

    def stop(self):
        if self.process is not None and self.process.poll() is None:
            self.process.terminate()
            try:
                self.process.wait(timeout=3)
            except subprocess.TimeoutExpired:
                self.process.kill()
                self.process.wait()
        self.process = None


def prepare_file(source, dest, parse):
    """Keep an already imported credential; no SD writes or secret logging."""
    if dest.exists():
        return True
    try:
        parsed = parse(configure.read_bounded(source))
        configure.write_private(dest, parsed)
        return True
    except (OSError, configure.ConfigError):
        return False


def mount_boot():
    BOOT.mkdir(mode=0o755, exist_ok=True)
    # Avoid using a possibly writable pre-existing mount.
    if os.path.ismount(BOOT):
        return subprocess.run(['mount', '-o', 'remount,ro', str(BOOT)],
                              stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL).returncode == 0
    return subprocess.run(['mount', '-t', 'vfat', '-o', 'ro,nosuid,nodev,noexec',
                           '/dev/mmcblk0p1', str(BOOT)], stdout=subprocess.DEVNULL,
                          stderr=subprocess.DEVNULL).returncode == 0


class Supervisor:
    def __init__(self, boot=BOOT, runtime=RUNTIME, spawn=subprocess.Popen,
                 display=None, failure_log=None):
        self.boot, self.runtime = boot, runtime
        self.display = display if display is not None else startup_leds.Display()
        self.failure_log = failure_log
        on_failure = failure_log.child_failed if failure_log is not None else None
        self.wifi = Child('wifi', ['/usr/sbin/wpa_supplicant', '-i', 'wlan0',
                                   '-c', str(runtime / 'wpa.conf')], spawn, on_failure=on_failure)
        self.dhcp = Child('dhcp', ['/sbin/udhcpc', '-f', '-i', 'wlan0',
                                   '-s', '/usr/share/udhcpc/default.script'], spawn, on_failure=on_failure)
        self.bridge = Child('bridge', ['/usr/bin/python3', '-m', 'bridge_runner',
                                       '--config', str(runtime / 'pi.json'),
                                       '--startup-diagnostics'], spawn, stderr=None, on_failure=on_failure)
        self.next_config_check = 0
        self.wifi_ready = self.pair_ready = False

    def tick(self, now):
        if now >= self.next_config_check:
            self.next_config_check = now + RETRY_SECONDS
            if not self.wifi_ready:
                self.wifi_ready = prepare_file(self.boot / 'wifi.conf',
                                               self.runtime / 'wpa.conf', configure.wifi_config)
                if not self.wifi_ready:
                    LOG.warning('Wi-Fi configuration unavailable or invalid')
            if not self.pair_ready:
                self.pair_ready = prepare_file(self.boot / 'pi-pairing.json',
                                               self.runtime / 'pi.json', configure.pairing_config)
                if not self.pair_ready:
                    LOG.warning('Pairing configuration unavailable or invalid')
        if self.wifi_ready and self.wifi.tick(now):
            self.dhcp.tick(now)
        else:
            self.dhcp.stop()
        if self.pair_ready:
            # Close SPI before every start/restart. The bridge owns all LEDs
            # while alive, including network diagnostics and offline recovery.
            self.display.release()
            bridge_running = self.bridge.tick(now)
        else:
            bridge_running = False
        if not bridge_running:
            stage = ('wifi_config' if not self.wifi_ready else
                     'pair_config' if not self.pair_ready else 'bridge')
            self.display.show(stage, now)
            if self.failure_log:
                self.failure_log.record(stage, error_code=startup_leds.ERRORS[stage])
        if self.failure_log:
            if not self.wifi_ready:
                self.failure_log.record('wifi_config', error_code=2)
            if not self.pair_ready:
                self.failure_log.record('pair_config', error_code=3)
            self.failure_log.tick(now)

    def stop(self):
        for child in (self.bridge, self.dhcp, self.wifi):
            child.stop()
        self.display.release()


def main():
    logging.basicConfig(level=logging.INFO, format='%(relativeCreated)dms %(message)s')
    os.umask(0o077)
    RUNTIME.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(RUNTIME, 0o700)
    for path in ('wpa.conf', 'pi.json', 'bridge-report.json', 'bridge-report.json.tmp'):
        (RUNTIME / path).unlink(missing_ok=True)
    stopping = False

    def stop(_sig, _frame):
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    display = startup_leds.Display()
    started = time.monotonic()
    try:
        display.show('starting', started)
        while not stopping:
            now = time.monotonic()
            pixels = startup_leds.self_test_frame(now - started)
            if pixels is None:
                break
            display.show('led_test', now, pixels)
            time.sleep(0.05)
        next_mount = 0
        mounted = False
        while not stopping and not mounted:
            now = time.monotonic()
            if now >= next_mount:
                mounted = mount_boot()
                next_mount = now + RETRY_SECONDS
                if not mounted:
                    LOG.warning('Read-only boot partition unavailable; retrying')
            if not mounted:
                display.show('boot', now)
                time.sleep(0.05)
    finally:
        display.release()
    if stopping:
        return
    failure_log = diagnostics.FailureLog(BOOT, RUNTIME)
    failure_log.record('starting')
    supervisor = Supervisor(failure_log=failure_log)
    try:
        while not stopping:
            supervisor.tick(time.monotonic())
            time.sleep(0.05)
    finally:
        supervisor.stop()


if __name__ == '__main__':
    main()
