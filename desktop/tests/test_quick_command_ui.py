"""W6 target/draft/policy/focus/lifecycle tests; no Pi or Codex account needed."""
import os
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import Mock, MagicMock, patch

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')
from PySide6.QtCore import Qt, QRect
from PySide6.QtTest import QTest
from PySide6.QtWidgets import QApplication
from desktop.application import ApplicationController
from desktop.app import MainWindow
from desktop.core import Phase
from desktop.windows_hotkey import HotkeyRegistration, SHORTCUTS
from desktop.tests.test_windows_hotkey import FakeDesktop
from desktop.tests.test_spotify_ui import FakeSpotify


class QuickCommandTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.app = QApplication.instance() or QApplication([])
    def setUp(self):
        self.folder = TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.path = Path(self.folder.name)
        self.c = ApplicationController(history_file=self.path/'history.sqlite3', spotify=FakeSpotify())
        self.w = MainWindow(controller=self.c)
        self.w.auto_play.setChecked(False)
        self.c.show_workspace()
        self.ids = []
        for slot in (1,2):
            self.ids.append(self.c.create_chat(self.path, f'Chat {slot}', 'simulator'))
            self.c.assign_slot(slot)
        self.c.select_slot(1)
        self.q = self.c.quick
        self.native = FakeDesktop()
        self.q.native = self.native
        self.d = self.q.ensure_dialog()
        self.native.owned.add(int(self.d.winId()))
        for obj, name in ((self.d,'isActiveWindow'), (self.d.windows,'is_foreground')):
            p = patch.object(obj,name,return_value=True)
            p.start()
            self.addCleanup(p.stop)
    def tearDown(self):
        self.c.shutdown()
        for window in (self.d, self.q.settings_dialog, self.c.workspace, self.w):
            if window:
                window.hide()
                window.deleteLater()
        self.app.processEvents()
    def open(self):
        self.assertTrue(self.q.open(), self.q.status)
        self.app.processEvents()
        self.assertTrue(self.d.isVisible())
    def test_no_pi_open_escape_and_shared_draft_survive_restart(self):
        self.assertFalse(self.c.keybow_server.connected)
        self.c.save_draft('Existing draft')
        self.c.workspace.hide()
        self.open()
        self.assertFalse(self.c.workspace.isVisible())
        self.assertEqual(self.d.prompt.toPlainText(), 'Existing draft')
        self.d.prompt.setPlainText('Saved from Quick')
        self.assertEqual(self.c.history.chat(self.ids[0])['draft'], 'Saved from Quick')
        QTest.keyClick(self.d.prompt, Qt.Key_Escape)
        self.assertFalse(self.d.isVisible())
        self.assertEqual(self.native.current, 999)
        self.c.shutdown()
        fresh = ApplicationController(history_file=self.path/'history.sqlite3', spotify=FakeSpotify())
        try:
            self.assertEqual(fresh.history.chat(self.ids[0])['draft'], 'Saved from Quick')
        finally:
            fresh.history.close()
            fresh.spotify.close()
            fresh.default_runtime.real.close()

    def test_enter_sends_once_shift_enter_newline_and_policy_defaults_on_reopen(self):
        self.open()
        self.d.prompt.setPlainText('First')
        self.d.prompt.moveCursor(self.d.prompt.textCursor().MoveOperation.End)
        QTest.keyClick(self.d.prompt, Qt.Key_Return, Qt.ShiftModifier)
        self.assertIn('\n', self.d.prompt.toPlainText())
        self.d.write.setChecked(True)
        QTest.keyClick(self.d.prompt, Qt.Key_Return)
        self.assertFalse(self.d.isVisible())
        self.assertEqual(self.c.current_runtime.sandbox, 'workspace-write')
        self.assertEqual(len(self.c.history.turns(self.ids[0])), 1)
        self.assertFalse(self.q.submit())
        self.c.backend.scenario = 'success'
        self.c.backend.advance()
        self.open()
        self.assertTrue(self.d.read_only.isChecked())
        self.assertFalse(self.d.write.isChecked())

    def test_selection_or_assignment_transition_keeps_old_draft_and_rejects_stale_click(self):
        self.open()
        self.d.prompt.setPlainText('Only chat one')
        captured = self.d.capture()
        self.c.select_slot(2)
        self.assertFalse(self.d.isVisible())
        self.assertFalse(self.q.submit(captured))
        self.assertEqual(self.c.history.chat(self.ids[0])['draft'], 'Only chat one')
        self.assertEqual(self.c.history.chat(self.ids[1])['draft'], '')
        self.assertEqual(self.c.history.turns(self.ids[1]), [])

    def test_busy_empty_slot_lock_and_visible_review_do_not_take_focus(self):
        self.c.select_slot(4)
        self.assertFalse(self.q.open())
        self.assertIn('Assign', self.q.status)
        self.c.select_slot(1)
        self.c.submit_chat('Busy')
        self.assertFalse(self.q.open())
        self.c.backend.advance()
        self.assertEqual(self.c.session.phase, Phase.APPROVAL)
        self.assertFalse(self.q.open())
        self.c.workspace_input.review.open()
        self.c.select_slot(2)  # selection hides the old review; explicitly show it for the fence fixture
        review = self.c.workspace_input.review.dialog
        review.show()
        self.assertFalse(self.q.open())
        self.assertIn('review', self.q.status)
        review.hide()
        self.w._set_session_locked(True)
        self.assertFalse(self.q.open())
        self.assertFalse(self.d.isVisible())

    def test_escape_and_reopen_invalidate_old_send_even_for_same_chat_and_draft(self):
        self.open()
        self.d.prompt.setPlainText('Same saved draft')
        captured = self.d.capture()
        self.d.send.pressed.emit()
        self.q.hide()
        self.assertFalse(self.q.submit(captured))
        self.open()
        self.d.send.clicked.emit()
        self.assertFalse(self.q.submit(captured))
        self.assertEqual(self.c.history.turns(self.ids[0]),[])

    def test_external_start_or_lock_hides_without_rewriting_sent_draft(self):
        self.open()
        self.d.prompt.setPlainText('A saved request')
        self.assertTrue(self.c.submit_chat('Sent from Workspace'))
        self.q.refresh()
        self.assertFalse(self.d.isVisible())
        self.assertEqual(self.c.history.chat(self.ids[0])['draft'], '')
        self.c.select_slot(2)
        self.open()
        self.d.prompt.setPlainText('Keep on lock')
        self.w._set_session_locked(True)
        self.assertFalse(self.d.isVisible())
        self.assertEqual(self.c.history.chat(self.ids[1])['draft'], 'Keep on lock')

    def test_denied_activation_notifies_and_no_restore_after_user_changes_window(self):
        self.c.tray = Mock()
        self.native.allow_activation = False
        self.open()
        self.assertIn('denied', self.q.status)
        self.c.tray.showMessage.assert_called()
        self.native.current = 777
        before = list(self.native.activations)
        self.q.hide()
        self.assertEqual(self.native.activations, before)

    def test_shortcut_conflict_and_preferences_survive_restart(self):
        self.assertTrue(self.q.configure(True,'Ctrl+Alt+Space',False))
        old = self.q.registration.identity
        self.native.fail.add(SHORTCUTS['Ctrl+Alt+K'])
        self.assertFalse(self.q.configure(True,'Ctrl+Alt+K',True))
        self.assertEqual(self.q.registration.identity,old)
        self.assertEqual(self.q.preferences(),(True,'Ctrl+Alt+Space',False))
        self.assertTrue(self.q.configure(True,'Ctrl+Shift+Space',True))
        self.c.shutdown()
        fresh = ApplicationController(history_file=self.path/'history.sqlite3',spotify=FakeSpotify())
        try:
            self.assertEqual(fresh.history.preference('quick_shortcut'),'Ctrl+Shift+Space')
            self.assertEqual(fresh.history.preference('quick_hide_on_send'),'1')
        finally:
            fresh.history.close()
            fresh.spotify.close()
            fresh.default_runtime.real.close()
        self.assertEqual(self.native.bindings,{})

    def test_save_failure_preserves_text_and_blocks_send_and_escape_loss(self):
        self.open()
        with patch.object(self.c.history,'update_chat',side_effect=sqlite3.OperationalError('disk full')):
            self.d.prompt.setPlainText('Do not lose me')
        self.assertEqual(self.d.prompt.toPlainText(),'Do not lose me')
        self.assertFalse(self.d.send.isEnabled())
        self.assertFalse(self.q.submit())
        self.assertFalse(self.q.hide())
        self.assertTrue(self.d.isVisible())

    def test_keep_open_after_send_and_changed_draft_press_is_rejected(self):
        self.q.configure(False,'Ctrl+Alt+Space',False)
        self.open()
        self.d.prompt.setPlainText('First draft')
        captured = self.d.capture()
        self.d.prompt.setPlainText('Newer draft')
        self.assertFalse(self.q.submit(captured))
        self.assertTrue(self.q.submit())
        self.assertTrue(self.d.isVisible())
        self.assertFalse(self.d.send.isEnabled())
        self.assertTrue(self.d.prompt.isReadOnly())
        self.assertEqual(self.c.history.turns(self.ids[0])[0]['prompt'],'Newer draft')

    def test_shortcut_save_failure_restores_previous_native_binding(self):
        self.assertTrue(self.q.configure(True,'Ctrl+Alt+Space',True))
        db = MagicMock()
        db.__enter__.side_effect = sqlite3.OperationalError('read-only database')
        with patch.object(self.q,'preferences',return_value=(True,'Ctrl+Alt+Space',True)), patch.object(self.c.history,'db',db):
            self.assertFalse(self.q.configure(True,'Ctrl+Alt+K',False))
        self.assertEqual(self.q.registration.chord,'Ctrl+Alt+Space')
        self.assertEqual(list(self.native.bindings.values()),[SHORTCUTS['Ctrl+Alt+Space']])
        self.assertIn('Could not save',self.q.status)

    def test_background_notifications_are_deduplicated_and_never_execute(self):
        self.c.tray = Mock()
        self.c.submit_chat('Background task')
        runtime = self.c.current_runtime
        self.c.select_slot(2)
        self.c.tray.showMessage.reset_mock()
        runtime.simulator.advance()
        runtime.session._notify()
        self.assertEqual(self.c.tray.showMessage.call_count,1)
        self.assertEqual(runtime.session.phase,Phase.APPROVAL)
        self.assertEqual(self.c.session.phase,Phase.IDLE)

    def test_monitor_bounds_and_settings_available_without_pi(self):
        screen = Mock()
        screen.availableGeometry.return_value = QRect(-800, 30, 640, 320)
        with patch('desktop.quick_command.QGuiApplication.screenAt',return_value=screen):
            self.open()
        self.assertGreaterEqual(self.d.x(),-800)
        self.assertLessEqual(self.d.x()+self.d.width(),-160)
        self.assertGreaterEqual(self.d.y(),30)
        self.assertLessEqual(self.d.y()+self.d.height(),350)
        self.assertGreater(self.d.context.y(),self.d.write.y())
        for control in (self.d.read_only,self.d.write,self.d.context,self.d.send):
            self.assertTrue(self.d.rect().contains(control.geometry()))
        self.assertTrue(self.q.open_settings())
        self.assertTrue(self.q.settings_dialog.isVisible())

    @unittest.skipUnless(sys.platform == 'win32' and os.environ.get('QT_QPA_PLATFORM') != 'offscreen',
                         'Native hotkey check runs separately with the Windows Qt backend')
    def test_native_hotkey_conflict_uses_real_windows_registration(self):
        import ctypes
        from ctypes import wintypes
        from desktop.windows_hotkey import WindowsDesktop, WM_HOTKEY
        api = WindowsDesktop()
        first = HotkeyRegistration(api,self.d.winId())
        other = self.c.workspace
        second = HotkeyRegistration(api,other.winId())
        try:
            if not first.configure(True,'Ctrl+Alt+Q')[0]:
                self.skipTest('Shortcut is reserved by this Windows runner.')
            self.assertFalse(second.configure(True,'Ctrl+Alt+Q')[0])
            self.assertIsNotNone(first.identity)
            self.q.registration = first
            post = ctypes.WinDLL('user32').PostMessageW
            post.argtypes = (wintypes.HWND,wintypes.UINT,wintypes.WPARAM,wintypes.LPARAM)
            post.restype = wintypes.BOOL
            modifiers, key = SHORTCUTS['Ctrl+Alt+Q']
            self.assertTrue(post(self.d.winId(),WM_HOTKEY,first.identity,(key << 16) | modifiers))
            QTest.qWait(80)
            self.assertTrue(self.d.isVisible())
            self.assertEqual(self.c.history.turns(self.ids[0]),[])
        finally:
            first.close()
            second.close()


if __name__ == '__main__':
    unittest.main()
