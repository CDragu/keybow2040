import runpy
import unittest
from pathlib import Path

boot = runpy.run_path(str(Path(__file__).with_name('keybow-boot.py')))
classify = boot['classify']
frame = boot['frame']


class BootTests(unittest.TestCase):
    def test_missing_interface(self):
        self.assertEqual(classify(None, False, '', False, 0), 'no-interface')

    def test_searching(self):
        self.assertEqual(classify('wlan0', False, '', False, 44), 'searching')

    def test_timeout(self):
        self.assertEqual(classify('wlan0', False, '', False, 45), 'timeout')

    def test_waiting_for_ip(self):
        self.assertEqual(classify('wlan0', True, '', False, 50), 'waiting-ip')

    def test_ssh_unavailable(self):
        self.assertEqual(classify('wlan0', True, '192.168.1.2', False, 0), 'ssh-unavailable')

    def test_ready(self):
        self.assertEqual(classify('wlan0', True, '192.168.1.2', True, 0), 'ready')

    def test_frame(self):
        self.assertEqual(frame([(1, 2, 3)] * 12), b'\0' * 4 + bytes([0xe8, 3, 2, 1]) * 12 + b'\xff' * 4)

    def test_invalid_frame_size(self):
        with self.assertRaises(ValueError):
            frame([])


if __name__ == '__main__':
    unittest.main()
