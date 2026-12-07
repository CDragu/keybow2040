"""Test the Buildroot target installer without Pi hardware or Buildroot."""
import pathlib
import os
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

    def test_installed_runtime_keeps_diagnostics_and_supports_fixed_review_keys(self):
        with tempfile.TemporaryDirectory() as target:
            subprocess.run([str(OS / 'scripts/install-app.sh'), target], check=True)
            # Import only the installed runtime, outside the source checkout.
            check = '''
from unittest.mock import Mock, patch
from pi.bridge import PiBridge, PiClient
from pi.service import MockHardware
from keybow_net.effects import LightEngine
client = PiClient('unused', 1234, b'x' * 32)
channel = Mock()
channel.send.side_effect = lambda *args: client.stop.set()
client.set_held({7})
with patch('pi.bridge.socket.create_connection'), patch('pi.bridge.client_handshake', return_value=channel):
    client._run()
channel.send.assert_called_once_with('snapshot', {'held': [7], 'capabilities': ['approval_keys_v2', 'workspace_leds_v2']})
status = Mock()
status.frame.return_value = ((4, 5, 6),) * 12
hardware = MockHardware()
bridge = PiBridge(hardware, client, startup_status=status)
bridge.paint()
status.frame.assert_called_once()
assert hardware.leds == [(4, 5, 6)] * 12
bridge.close()
status.close.assert_called_once()
PiClient._validate_state({'phase': 'approval', 'arm': 'w4',
    'approval_keys': [7, 8], 'cue': None, 'cue_id': 0})
effects = LightEngine()
effects.approval_keys = (7, 8)
effects.set_phase('approval', 0)
frame = effects.frame(.2)
assert frame[7][0] > 100 and frame[8][0] > 100
assert frame[0] == (23, 9, 17)
'''
            subprocess.run(['python3', '-c', check], cwd=target, check=True,
                           env={**os.environ, 'PYTHONPATH': str(pathlib.Path(target) / 'opt/keybow')})

    def test_missing_target_is_rejected(self):
        result = subprocess.run([str(OS / 'scripts/install-app.sh')], capture_output=True)
        self.assertNotEqual(result.returncode, 0)


if __name__ == '__main__':
    unittest.main()
