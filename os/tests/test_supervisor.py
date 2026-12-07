"""Hardware-free tests for the boot supervisor and independent retries."""
import importlib.util
import pathlib
import sys
import tempfile
import unittest

RUNTIME = pathlib.Path(__file__).resolve().parents[1] / 'runtime'
sys.path.insert(0, str(RUNTIME))
import supervisor


class Display:
    def __init__(self):
        self.events = []

    def release(self):
        self.events.append('release')

    def show(self, stage, now):
        self.events.append(stage)


class Process:
    def __init__(self, argv):
        self.argv = argv
        self.code = None
        self.terminated = False

    def poll(self):
        return self.code

    def terminate(self):
        self.terminated = True
        self.code = 0

    def wait(self, timeout=None):
        return self.code

    def kill(self):
        self.code = -9


class SupervisorTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        root = pathlib.Path(self.tmp.name)
        self.boot = root / 'boot'
        self.runtime = root / 'run'
        self.boot.mkdir()
        self.runtime.mkdir()
        self.started = []
        self.start_options = []

        def spawn(argv, **kwargs):
            self.start_options.append(kwargs)
            if 'bridge_runner' in argv:
                self.assertEqual(self.display.events[-1], 'release')
            p = Process(argv)
            self.started.append(p)
            return p
        self.display = Display()
        self.supervisor = supervisor.Supervisor(self.boot, self.runtime, spawn, self.display)
        self.addCleanup(self.tmp.cleanup)

    def write_wifi(self):
        (self.boot / 'wifi.conf').write_text('[network]\nssid=home\npassword=secret123\ncountry=GB\n')

    def write_pair(self):
        (self.boot / 'pi-pairing.json').write_text('{"host":"192.168.1.4","port":8765,"key":"' + 'ab' * 32 + '"}')

    def test_network_and_bridge_start_and_restart_independently(self):
        self.write_wifi()
        self.write_pair()
        self.supervisor.tick(0)
        self.assertEqual(len(self.started), 3)
        wifi, dhcp, bridge = self.started
        self.assertEqual((self.runtime / 'pi.json').stat().st_mode & 0o777, 0o600)
        self.assertNotIn('secret123', ' '.join(wifi.argv))
        wifi.code = 1
        self.supervisor.tick(1)
        self.assertTrue(dhcp.terminated)
        self.assertFalse(bridge.terminated)
        self.supervisor.tick(10)
        self.assertEqual(len(self.started), 3)
        self.supervisor.tick(11)
        self.assertEqual(len(self.started), 5)
        self.assertFalse(bridge.terminated)
        self.supervisor.stop()
        self.assertTrue(bridge.terminated)

    def test_missing_wifi_does_not_block_paired_bridge(self):
        self.write_pair()
        self.supervisor.tick(0)
        self.assertEqual(len(self.started), 1)
        self.assertIn('bridge_runner', self.started[0].argv)
        self.write_wifi()
        self.supervisor.tick(9)
        self.assertEqual(len(self.started), 1)
        self.supervisor.tick(10)
        self.assertEqual(len(self.started), 3)

    def test_bad_pair_does_not_start_bridge_and_wifi_is_independent(self):
        self.write_wifi()
        (self.boot / 'pi-pairing.json').write_text('{"key":"wrong"}')
        self.supervisor.tick(0)
        self.assertEqual(len(self.started), 2)
        self.assertFalse((self.runtime / 'pi.json').exists())
        self.assertFalse(any('bridge_runner' in p.argv for p in self.started))

    def test_child_crash_waits_before_restart(self):
        self.write_pair()
        self.supervisor.tick(0)
        self.started[0].code = 1
        self.supervisor.tick(1)
        self.assertEqual(self.display.events[-1], 'wifi_config')
        self.supervisor.tick(10)
        self.assertEqual(len(self.started), 1)
        self.supervisor.tick(11)
        self.assertEqual(len(self.started), 2)
        self.assertEqual(self.display.events[-1], 'release')

    def test_configuration_failures_are_visible(self):
        self.supervisor.tick(0)
        self.assertEqual(self.display.events[-1], 'wifi_config')
        self.write_wifi()
        self.supervisor.tick(10)
        self.assertEqual(self.display.events[-1], 'pair_config')

    def test_supervisor_does_not_paint_over_running_bridge(self):
        self.write_pair()
        self.supervisor.tick(0)
        self.supervisor.tick(1)
        self.assertEqual(self.display.events, ['release', 'release'])
        self.assertIn('--startup-diagnostics', self.started[0].argv)

    def test_bridge_errors_reach_console_and_exit_status_is_reported(self):
        self.write_pair()
        self.supervisor.tick(0)
        self.assertIsNone(self.start_options[0]['stderr'])
        self.started[0].code = 1
        with self.assertLogs(supervisor.LOG, level='WARNING') as captured:
            self.supervisor.tick(1)
        self.assertTrue(any('bridge stopped with exit code 1' in line for line in captured.output))


if __name__ == '__main__':
    unittest.main()
