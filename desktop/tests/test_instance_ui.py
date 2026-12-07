"""Exercise real local socket activation and lock ownership with no Pi I/O."""
import os
import tempfile
import socket
import sys
import unittest

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtWidgets import QApplication
from desktop.instance import DesktopInstance


class DesktopInstanceTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        if sys.platform != "win32":
            try:
                probe = socket.socket(socket.AF_UNIX)
                probe.close()
            except PermissionError:
                self.skipTest("Local sockets are blocked by this execution environment; tested in CI")

    def test_second_launch_activates_primary_and_cannot_remove_its_lock(self):
        with tempfile.TemporaryDirectory() as directory:
            first = DesktopInstance(directory)
            second = DesktopInstance(directory)
            activations = []
            first.activated.connect(lambda: activations.append(True))
            try:
                self.assertTrue(first.acquire())
                self.assertFalse(second.acquire())
                second.close()
                self.app.processEvents()
                self.assertEqual(activations, [True])
                self.assertTrue(first.server.isListening())
                first.close()
                self.assertTrue(second.acquire())
            finally:
                second.close()
                first.close()
