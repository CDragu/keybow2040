"""Persistent failure reports: privacy, bounds, throttling and mount recovery."""
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'runtime'))
import diagnostics
import bridge_runner
import startup_leds


class FailureLogTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.boot = Path(self.tmp.name) / 'boot'
        self.runtime = Path(self.tmp.name) / 'run'
        self.boot.mkdir()
        self.runtime.mkdir()
        (self.boot / 'VERSION.json').write_text(json.dumps({'application_commit': 'a' * 40}))
        self.mounts = []
        self.log = diagnostics.FailureLog(self.boot, self.runtime, self.mount)

    def mount(self, boot, writable):
        self.mounts.append(writable)
        return True

    def report(self):
        return json.loads((self.boot / 'KEYBOW-LOG.json').read_text())

    def test_bridge_crash_is_exported_with_exit_code_and_no_exception_secrets(self):
        secret = 'WIFI-PASSWORD-AND-PAIRING-KEY'
        try:
            raise RuntimeError('Failed to add edge detection ' + secret)
        except RuntimeError as exc:
            detail = diagnostics.exception_detail(exc)
        diagnostics.bridge_event('bridge_crash', 10, detail, self.runtime / 'bridge-report.json')
        self.log.child_failed('bridge', exit_code=1)
        self.log.tick(0)
        data = (self.boot / 'KEYBOW-LOG.json').read_text()
        self.assertNotIn(secret, data)
        self.assertNotIn('message', data)
        self.assertIn('gpio_edge_detection_failed', data)
        self.assertIn('exit_code', data)
        self.assertEqual(self.mounts, [True, False])
        self.assertEqual(self.report()['application_commit'], 'a' * 40)

    def test_no_card_write_when_healthy_or_logging_disabled(self):
        self.log.record('connected')
        self.log.tick(0)
        self.assertEqual(self.mounts, [])
        (self.boot / 'disable-sd-logging').touch()
        self.log.record('wifi_auth', error_code=5)
        self.log.tick(1)
        self.assertEqual(self.mounts, [])

    def test_snapshot_throttles_and_later_records_recovery(self):
        self.log.record('desktop', error_code=8)
        self.log.tick(0)
        self.log.record('connected', component='bridge')
        self.log.tick(1)
        self.assertEqual(len(self.mounts), 2)
        self.log.tick(60)
        self.assertEqual(self.mounts, [True, False, True, False])
        self.assertEqual(self.report()['events'][-1]['stage'], 'connected')
        self.log.tick(120)
        self.assertEqual(len(self.mounts), 4)

    def test_rw_failure_still_restores_ro_and_does_not_stop_supervision(self):
        def fail_rw(boot, writable):
            self.mounts.append(writable)
            return not writable
        self.log.mount = fail_rw
        self.log.child_failed('bridge', errno=2)
        self.log.tick(0)
        self.assertEqual(self.mounts, [True, False])
        self.assertTrue(self.log.pending)
        self.assertFalse(self.log.restore_needed)

    def test_write_exception_restores_ro_and_retries_later(self):
        self.log.record('bridge', error_code=10)
        with patch.object(diagnostics, 'atomic_json', side_effect=OSError('card removed')):
            self.log.tick(0)
        self.assertEqual(self.mounts, [True, False])
        self.assertTrue(self.log.pending)
        self.log.tick(60)
        self.assertEqual(self.mounts, [True, False, True, False])
        self.assertFalse(self.log.pending)

    def test_failed_ro_restoration_is_retried_without_another_write(self):
        outcomes = iter((True, False, True))
        self.log.mount = lambda boot, writable: self.mounts.append(writable) or next(outcomes)
        self.log.record('bridge', error_code=10)
        self.log.tick(0)
        self.assertTrue(self.log.restore_needed)
        self.log.tick(60)
        self.assertEqual(self.mounts, [True, False, False])
        self.assertFalse(self.log.restore_needed)

    def test_event_count_and_file_size_are_bounded(self):
        frames = [{'file': 'x' * 96, 'function': 'f' * 96, 'line': i} for i in range(12)]
        for index in range(100):
            self.log.record('bridge_crash', error_code=10,
                            detail={'exception_type': 'RuntimeError', 'exit_code': index, 'frames': frames})
        self.log.tick(0)
        self.assertLessEqual(len(self.log.events), 32)
        self.assertLessEqual((self.boot / 'KEYBOW-LOG.json').stat().st_size, diagnostics.MAX_BYTES)
        self.assertEqual(self.report()['events'][-1]['detail']['exit_code'], 99)

    def test_unknown_fields_and_raw_message_are_not_persisted(self):
        path = self.runtime / 'bridge-report.json'
        path.write_text(json.dumps({'stage': 'bridge_crash', 'error_code': 10,
                                    'password': 'private-password',
                                    'detail': {'message': 'private-key', 'reason': 'exception'}}))
        self.log.tick(0)
        self.assertNotIn('private', (self.boot / 'KEYBOW-LOG.json').read_text())
        path.write_text('not JSON')
        self.log.tick(1)

    def test_crash_wrapper_captures_import_errors_but_not_clean_exit(self):
        captured = []
        def report(stage, **kwargs):
            captured.append((stage, kwargs))
        def missing(*args, **kwargs):
            raise ModuleNotFoundError('sensitive arbitrary message', name='spidev')
        with self.assertRaises(ModuleNotFoundError):
            bridge_runner.main(missing, report)
        self.assertEqual(captured[-1][0], 'bridge_crash')
        self.assertEqual(captured[-1][1]['detail']['missing_module'], 'spidev')
        self.assertNotIn('sensitive', json.dumps(captured))
        captured.clear()
        def clean(*args, **kwargs):
            raise SystemExit(0)
        with self.assertRaises(SystemExit):
            bridge_runner.main(clean, report)
        self.assertEqual([stage for stage, _ in captured], ['starting'])

    def test_network_reports_on_stage_changes_not_every_animation_frame(self):
        events = []
        status = startup_leds.BridgeStatus(startup_leds.NetworkStatus(lambda: 'wifi_auth'),
                                          report=lambda stage, **kwargs: events.append((stage, kwargs)))
        status.frame(0, False)
        status.frame(0.5, False)
        status.frame(1, False)
        status.frame(2, True)
        self.assertEqual([stage for stage, _ in events], ['hardware', 'wifi_auth', 'connected'])
        self.assertEqual(events[1][1]['error_code'], 5)


if __name__ == '__main__':
    unittest.main()
