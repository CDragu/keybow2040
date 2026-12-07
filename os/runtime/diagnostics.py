"""Bounded, structured failure reports. Never record config or raw stderr."""
import json
import logging
import os
from pathlib import Path
import re
import subprocess
import time
import traceback

BRIDGE_REPORT = Path('/run/keybow/bridge-report.json')
MAX_BYTES = 65536
STAGES = {'starting', 'hardware', 'associating', 'dhcp', 'online', 'connected',
          'desktop_connecting', 'boot', 'wifi_config', 'pair_config', 'driver',
          'wifi_auth', 'association_timeout', 'dhcp_timeout', 'desktop',
          'desktop_auth', 'bridge', 'bridge_crash', 'child_exit', 'child_spawn'}
REASONS = {'gpio_edge_detection_failed', 'gpio_access_failed', 'missing_module',
           'os_error', 'exception', 'nonzero_exit'}
LOG = logging.getLogger('keybow.diagnostics')


def identifier(value, fallback='unknown'):
    return value if isinstance(value, str) and re.fullmatch(r'[A-Za-z0-9_.-]{1,96}', value) else fallback


def safe_event(stage, component='bridge', error_code=None, detail=None):
    event = {'stage': stage if stage in STAGES else 'unknown',
             'component': component if component in ('bridge', 'wifi', 'dhcp', 'startup') else 'unknown'}
    if type(error_code) is int and 1 <= error_code <= 10:
        event['error_code'] = error_code
    if isinstance(detail, dict):
        clean = {}
        for name in ('exception_type', 'missing_module'):
            if name in detail:
                clean[name] = identifier(detail[name])
        if detail.get('reason') in REASONS:
            clean['reason'] = detail['reason']
        for name in ('exit_code', 'errno'):
            if type(detail.get(name)) is int:
                clean[name] = detail[name]
        frames = []
        for frame in detail.get('frames', [])[-12:]:
            if isinstance(frame, dict) and type(frame.get('line')) is int:
                frames.append({'file': identifier(frame.get('file')),
                               'function': identifier(frame.get('function')),
                               'line': frame['line']})
        if frames:
            clean['frames'] = frames
        if clean:
            event['detail'] = clean
    return event


def exception_detail(exc):
    # Messages, locals and source lines can contain secrets. Use classifications
    # and stack locations instead; errno/missing-module names identify failures.
    detail = {'exception_type': type(exc).__name__, 'reason': 'exception',
              'frames': [{'file': Path(frame.filename).name, 'function': frame.name,
                          'line': frame.lineno}
                         for frame in traceback.extract_tb(exc.__traceback__)[-12:]]}
    message = str(exc)
    if isinstance(exc, ModuleNotFoundError):
        detail.update(reason='missing_module', missing_module=exc.name or 'unknown')
    elif 'Failed to add edge detection' in message:
        detail['reason'] = 'gpio_edge_detection_failed'
    elif '/dev/mem' in message or '/dev/gpiomem' in message:
        detail['reason'] = 'gpio_access_failed'
    elif isinstance(exc, OSError):
        detail.update(reason='os_error', errno=exc.errno)
    return detail


def atomic_json(path, report):
    data = (json.dumps(report, indent=2, sort_keys=True) + '\n').encode()
    if len(data) > MAX_BYTES:
        raise ValueError('Diagnostic report exceeds limit')
    temporary = path.with_name(path.name + '.tmp')
    try:
        fd = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, 'wb') as stream:
            stream.write(data)
            stream.flush()
            os.fsync(stream.fileno())
        os.replace(temporary, path)
    finally:
        temporary.unlink(missing_ok=True)


def bridge_event(stage, error_code=None, detail=None, path=BRIDGE_REPORT):
    try:
        atomic_json(path, safe_event(stage, error_code=error_code, detail=detail))
    except (OSError, ValueError):
        LOG.warning('Could not record bridge diagnostic in RAM')


def remount(boot, writable):
    return subprocess.run(['mount', '-o', 'remount,' + ('rw' if writable else 'ro'), str(boot)],
                          stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
                          timeout=5).returncode == 0


class FailureLog:
    """Keep 32 events and export at most once a minute after a failure.

    The boot filesystem is writable only for the snapshot, then remounted RO.
    A disabled/unwritable card never stops child supervision.
    """
    def __init__(self, boot, runtime=Path('/run/keybow'), mount=remount):
        self.boot, self.runtime, self.mount = boot, runtime, mount
        self.events = []
        self.pending = self.failed = False
        self.next_write = self.next_collect = 0
        self.last_bridge = None
        self.restore_needed = False
        self.revision = 'unknown'
        try:
            metadata = json.loads((boot / 'VERSION.json').read_text())
            revision = metadata.get('application_commit', '')
            if re.fullmatch('[a-f0-9]{40}', revision):
                self.revision = revision
        except (OSError, ValueError, TypeError):
            pass
        try:
            self.boot_id = Path('/proc/sys/kernel/random/boot_id').read_text().strip()
        except OSError:
            self.boot_id = 'unavailable'

    def record(self, stage, component='startup', error_code=None, detail=None):
        event = safe_event(stage, component, error_code, detail)
        comparison = {key: value for key, value in self.events[-1].items()
                      if key != 'uptime_seconds'} if self.events else None
        if event == comparison:
            return
        event['uptime_seconds'] = round(time.monotonic(), 3)
        self.events.append(event)
        self.events = self.events[-32:]
        self.failed = self.failed or error_code is not None or stage in ('child_exit', 'child_spawn', 'bridge_crash')
        self.pending = self.failed

    def child_failed(self, name, exit_code=None, errno=None):
        self.record('child_exit' if exit_code is not None else 'child_spawn', name,
                    10 if name == 'bridge' else None,
                    {'exit_code': exit_code, 'errno': errno})

    def collect(self):
        try:
            with (self.runtime / 'bridge-report.json').open('rb') as stream:
                data = stream.read(MAX_BYTES + 1)
            if len(data) > MAX_BYTES or data == self.last_bridge:
                return
            value = json.loads(data)
            if not isinstance(value, dict):
                return
            self.record(value.get('stage'), 'bridge', value.get('error_code'), value.get('detail'))
            self.last_bridge = data
        except (OSError, ValueError, TypeError):
            pass

    def tick(self, now):
        if now < self.next_collect:
            return
        self.next_collect = now + 1
        self.collect()
        if self.restore_needed:
            if now < self.next_write:
                return
            self.next_write = now + 60
            try:
                self.restore_needed = not self.mount(self.boot, False)
            except (OSError, subprocess.SubprocessError):
                return
            if self.restore_needed:
                return
        if not self.pending or now < self.next_write:
            return
        self.next_write = now + 60
        if (self.boot / 'disable-sd-logging').exists():
            return
        report = {'schema_version': 1, 'boot_id': self.boot_id,
                  'application_commit': self.revision,
                  'kernel': os.uname().release if hasattr(os, 'uname') else 'test',
                  'time_basis': 'seconds since boot; wall clock may be unset',
                  'events': list(self.events)}
        while len(json.dumps(report, indent=2, sort_keys=True).encode()) + 1 > MAX_BYTES:
            report['events'].pop(0)
        try:
            # Even a failed RW remount is followed by an attempt to restore RO.
            try:
                self.restore_needed = True
                if not self.mount(self.boot, True):
                    return
                atomic_json(self.boot / 'KEYBOW-LOG.json', report)
                self.pending = False
            finally:
                restored = self.mount(self.boot, False)
                self.restore_needed = not restored
                if not restored:
                    LOG.error('Could not restore read-only boot mount after diagnostic export')
        except (OSError, ValueError, subprocess.SubprocessError):
            LOG.warning('Could not export SD diagnostic; retrying later')
