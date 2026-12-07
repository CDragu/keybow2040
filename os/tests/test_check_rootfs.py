"""Exercise rootfs path validation with simulated cpio listings."""
import gzip
import os
from pathlib import Path
import subprocess
import tempfile
import unittest

OS = Path(__file__).resolve().parents[1]
FILES = ['etc/init.d/S99keybow', 'opt/keybow/supervisor.py', 'opt/keybow/configure.py', 'opt/keybow/startup_leds.py',
         'opt/keybow/diagnostics.py', 'opt/keybow/bridge_runner.py',
         'opt/keybow/pi/bridge.py', 'opt/keybow/pi/service.py',
         'opt/keybow/keybow_net/protocol.py', 'opt/keybow/keybow/__init__.py',
         'usr/share/licenses/keybow-python/LICENSE',
         'usr/lib/python3.12/site-packages/RPi/_GPIO.cpython-312-arm-linux-gnueabihf.so',
         'usr/lib/python3.12/site-packages/spidev.cpython-312-arm-linux-gnueabihf.so']


class RootfsChecks(unittest.TestCase):
    def run_check(self, paths):
        with tempfile.TemporaryDirectory() as tmp:
            d = Path(tmp)
            fake = d / 'cpio'
            fake.write_text('#!/bin/sh\ncat\n')
            fake.chmod(0o755)
            img = d / 'rootfs.cpio.gz'
            with gzip.open(img, 'wt') as f:
                f.write('\n'.join('./' + p for p in paths) + '\n')
            return subprocess.run([str(OS / 'scripts/check-rootfs.sh'), str(img)],
                                  env={**os.environ, 'PATH': str(d) + ':' + os.environ['PATH']},
                                  capture_output=True, text=True)

    def test_accepts_real_rpi_gpio_extension_name(self):
        result = self.run_check(FILES)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_rejects_missing_compiled_module(self):
        result = self.run_check([x for x in FILES if '/_GPIO.' not in x])
        self.assertNotEqual(result.returncode, 0)
        self.assertIn('Missing compiled RPi.GPIO module', result.stderr)
