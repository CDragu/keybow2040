"""Test the Buildroot target installer without Pi hardware or Buildroot."""
import pathlib
import subprocess
import tempfile
import unittest

OS = pathlib.Path(__file__).resolve().parents[1]


class InstallAppTests(unittest.TestCase):
    def test_installs_application_without_tests_or_credentials(self):
        with tempfile.TemporaryDirectory() as target:
            subprocess.run([str(OS / 'scripts/install-app.sh'), target], check=True)
            root = pathlib.Path(target)
            files = {str(p.relative_to(root)) for p in root.rglob('*') if p.is_file()}
            self.assertEqual(files, {
                'opt/keybow/diagnostics.py', 'opt/keybow/bridge_runner.py',
                'opt/keybow/startup_leds.py', 'opt/keybow/configure.py', 'opt/keybow/supervisor.py', 'etc/init.d/S99keybow', 'opt/keybow/pi/__init__.py', 'opt/keybow/pi/bridge.py',
                'opt/keybow/pi/service.py', 'opt/keybow/keybow_net/__init__.py',
                'opt/keybow/keybow_net/effects.py', 'opt/keybow/keybow_net/pairing.py',
                'opt/keybow/keybow_net/protocol.py', 'opt/keybow/keybow/__init__.py',
                'usr/share/licenses/keybow-python/LICENSE',
            })

    def test_missing_target_is_rejected(self):
        result = subprocess.run([str(OS / 'scripts/install-app.sh')], capture_output=True)
        self.assertNotEqual(result.returncode, 0)


if __name__ == '__main__':
    unittest.main()
