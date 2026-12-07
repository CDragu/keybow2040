"""W1 shared-service lifecycle and mapping-boundary regressions."""
import os
import time
import unittest
from unittest.mock import patch

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication, QMessageBox

from desktop.app import MainWindow
from desktop.core import Phase
from desktop.tests.test_codex_backend import FakeTransport
from desktop.tests.test_physical_ui import FakeLink
from desktop.tests.test_spotify_ui import FakeSpotify


class WorkspaceUiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.app = QApplication.instance() or QApplication([])

    def setUp(self):
        self.spotify = FakeSpotify()
        self.debug = MainWindow(spotify=self.spotify)
        self.service = self.debug.controller
        self.debug.auto_play.setChecked(False)
        self.link = FakeLink()
        self.debug.keybow_server = self.link
        self.debug.show()
        self.app.processEvents()
        self.link.events.put(("connected", 1))
        self.link.events.put(("snapshot", 1, []))
        self.debug._poll_link()

    def tearDown(self):
        self.service.shutdown()
        for window in (self.service.workspace, self.debug):
            if window:
                window.close()
                window.deleteLater()
        self.app.processEvents()

    def key(self, index, down=True, when=None, arm=None):
        self.link.events.put(("key", 1, index, down, arm,
                              time.monotonic() if when is None else when))

    def test_repeated_switches_share_services_and_keep_turn_running(self):
        self.debug.send_button.click()
        originals = (self.service.session, self.service.backend,
                     self.service.real_backend, self.service.keybow_server,
                     self.service.spotify, tuple(self.service.timers))
        with patch.object(self.link, "close") as close, patch(
                "desktop.application.KeybowServer") as server, patch(
                "desktop.application.CodexBackend") as backend:
            for _ in range(3):
                self.assertTrue(self.service.show_workspace())
                self.app.processEvents()
                self.assertTrue(self.service.workspace.isVisible())
                self.assertFalse(self.debug.isVisible())
                self.assertEqual(self.debug.session.phase, Phase.WORKING)
                self.assertTrue(self.service.show_debug())
                self.app.processEvents()
            close.assert_not_called()
            server.assert_not_called()
            backend.assert_not_called()
        current = (self.service.session, self.service.backend,
                   self.service.real_backend, self.service.keybow_server,
                   self.service.spotify, tuple(self.service.timers))
        self.assertEqual(current, originals)
        self.assertTrue(all(timer.isActive() for timer in self.service.timers))

    def test_live_real_output_and_completion_continue_while_debug_hidden(self):
        self.debug.mode_picker.setCurrentIndex(self.debug.mode_picker.findData("real"))
        self.debug.real_backend.process_factory = FakeTransport
        self.debug.prompt_edit.setPlainText("Explain project")
        self.debug.send_button.click()
        transport = FakeTransport.instances[-1]
        self.assertTrue(self.service.show_workspace())
        for message in (
                {"id": 1, "result": {}},
                {"id": 2, "result": {"thread": {"id": "tid"}}},
                {"id": 3, "result": {"turn": {"id": "turn-1"}}},
                {"method": "item/agentMessage/delta", "params": {
                    "threadId": "tid", "turnId": "turn-1", "delta": "Streamed response"}},
                {"method": "turn/completed", "params": {
                    "threadId": "tid", "turn": {"id": "turn-1", "status": "completed"}}}):
            transport.feed(message)
            QTest.qWait(60)  # controller-owned poll timer, not a manual poll
        self.assertEqual(self.debug.session.phase, Phase.COMPLETED)
        self.assertEqual(self.service.workspace.response.toPlainText(), "Streamed response")
        self.assertIn("Completed", self.service.workspace.status.text())
        self.assertEqual(self.debug.real_backend.sandbox, "read-only")
        self.assertTrue(self.service.show_debug())
        self.assertEqual(self.debug.reply_view.toPlainText(), "Streamed response")

    def test_scrolling_history_preserves_read_position_and_follows_when_at_bottom(self):
        self.service.show_workspace()
        workspace = self.service.workspace
        self.debug.session.append_output('Earlier message\n' * 200)
        self.app.processEvents()
        bar = workspace.response.verticalScrollBar()
        self.assertGreater(bar.maximum(), 0)
        bar.setValue(0)
        self.debug.session.append_output('New streamed line\n')
        self.assertEqual(bar.value(), 0)
        bar.setValue(bar.maximum())
        self.debug.session.append_output('Latest streamed line\n')
        self.assertEqual(bar.value(), bar.maximum())
        self.assertTrue(workspace.composer.isAncestorOf(workspace.send_button))
        self.assertGreater(workspace.composer.y(), workspace.response.geometry().bottom())

    def test_pending_review_defers_switch_without_resolving_request(self):
        self.debug.send_button.click()
        self.debug.step_button.click()
        self.app.processEvents()
        request = self.debug.session.request
        self.assertFalse(self.service.show_workspace())
        self.assertIsNone(self.service.workspace)
        self.assertTrue(self.debug.isVisible())
        self.assertEqual(self.service.interface, "debug")
        self.assertIs(self.debug.session.request, request)
        self.assertIn("review", self.debug.statusBar().currentMessage())

    def test_review_arriving_in_workspace_can_be_opened_in_debug(self):
        self.debug.send_button.click()
        self.service.show_workspace()
        self.debug.advance()
        self.app.processEvents()
        self.assertEqual(self.debug.session.phase, Phase.APPROVAL)
        self.assertTrue(self.service.workspace.review_notice.isVisible())
        self.assertIsNone(self.debug.session.presented)
        self.assertIsNone(self.debug._physical_arm)
        self.assertTrue(self.service.show_debug())
        self.app.processEvents()
        self.assertTrue(self.debug.isVisible())
        self.assertEqual(self.debug.session.phase, Phase.APPROVAL)

    def test_compact_workspace_keeps_review_and_debug_action_visible(self):
        self.debug.send_button.click()
        self.service.show_workspace()
        workspace = self.service.workspace
        workspace.resize(760, 680)
        self.debug.advance()  # review arrives while the Workspace is open
        self.app.processEvents()
        self.assertTrue(workspace.review_notice.isVisible())
        self.assertTrue(workspace.debug_button.isVisible())
        root = workspace.centralWidget()
        for widget in (workspace.review_notice, workspace.debug_button, workspace.response, workspace.composer, workspace.send_button):
            position = widget.mapTo(root, widget.rect().topLeft())
            self.assertTrue(root.rect().contains(position))
            self.assertTrue(root.rect().contains(widget.mapTo(root, widget.rect().bottomRight())))
        self.assertGreaterEqual(workspace.response.viewport().height(), 60)
        self.assertTrue(workspace.response.isReadOnly())
        workspace.debug_button.click()
        self.assertTrue(self.debug.isVisible())
        self.assertEqual(self.debug.session.phase, Phase.APPROVAL)

    def test_workspace_suppresses_all_physical_actions_then_requires_fresh_edges(self):
        self.debug.send_button.click()
        self.service.show_workspace()
        self.key(3)  # legacy stop
        self.key(6)  # legacy Spotify
        self.debug._poll_link()
        self.assertEqual(self.debug.session.phase, Phase.WORKING)
        self.assertEqual(self.spotify.keys, [])
        self.service.show_debug()
        QTest.qWait(30)  # advance beyond a coarse Windows monotonic tick
        self.key(3)  # still held, duplicate
        self.key(6)
        self.debug._poll_link()
        self.assertEqual(self.debug.session.phase, Phase.WORKING)
        self.assertEqual(self.spotify.keys, [])
        self.key(3, False)
        self.key(6, False)
        self.key(6)
        self.debug._poll_link()
        self.assertEqual(self.spotify.keys, [6])
        self.key(3)
        self.debug._poll_link()
        self.assertEqual(self.debug.session.phase, Phase.CANCELLED)

    def test_queued_and_delayed_keys_cannot_cross_mapping_boundary(self):
        self.debug.send_button.click()
        self.key(3)
        self.key(6)
        self.service.show_workspace()  # drain without executing queued keys
        self.assertEqual(self.debug.session.phase, Phase.WORKING)
        self.assertEqual(self.spotify.keys, [])
        old_time = time.monotonic()
        self.service.show_debug()
        self.key(7, when=old_time)
        self.debug._poll_link()
        self.assertEqual(self.spotify.keys, [])
        QTest.qWait(30)  # fresh events must be strictly after the boundary tick
        self.key(7, False)
        self.key(7)
        self.debug._poll_link()
        self.assertEqual(self.spotify.keys, [7])

    def test_event_equal_to_switch_timestamp_is_ambiguous_and_rejected(self):
        self.service.show_workspace()
        self.service.show_debug()
        boundary = self.service._mapping_since
        self.assertFalse(self.service.physical_allowed(6, [boundary]))
        self.assertFalse(self.service.physical_allowed(6, [boundary - 0.001]))
        self.assertTrue(self.service.physical_allowed(6, [boundary + 0.001]))

    def test_virtual_gesture_defers_switch(self):
        self.debug._virtual_edge(6, True)
        self.assertFalse(self.service.show_workspace())
        self.debug._virtual_edge(6, False)
        self.assertTrue(self.service.show_workspace())

    def test_close_to_tray_keeps_services_and_explicit_quit_confirms_active_turn(self):
        self.service.show_workspace()
        # A sentinel models tray availability even on headless CI hosts.
        with patch.object(self.service, "tray") as tray:
            self.service.workspace.close()
            self.assertFalse(self.service.closed)
            self.assertTrue(all(timer.isActive() for timer in self.service.timers))
            self.service.show_debug()
            self.debug.send_button.click()
            with patch.object(QMessageBox, "question", return_value=QMessageBox.No):
                self.assertFalse(self.service.request_quit())
            self.assertFalse(self.service.closed)
            self.assertEqual(self.debug.session.phase, Phase.WORKING)
            self.service.shutdown()
            self.service.shutdown()  # idempotent cleanup
            tray.hide.assert_called_once()
        self.assertTrue(self.spotify.closed)
        self.assertFalse(self.link.running)
        self.assertTrue(all(not timer.isActive() for timer in self.service.timers))


if __name__ == "__main__":
    unittest.main()
