"""Real HWND/hotkey delivery probe, isolated from the offscreen UI fixtures."""
import os
import sys
import unittest


@unittest.skipUnless(sys.platform == 'win32' and os.environ.get('QT_QPA_PLATFORM') != 'offscreen',
                     'Requires the Windows Qt backend')
class NativeShortcutTests(unittest.TestCase):
    def test_registered_hotkey_message_opens_without_sending_and_conflict_keeps_binding(self):
        import ctypes
        from ctypes import wintypes
        from pathlib import Path
        from PySide6.QtWidgets import QApplication, QWidget
        from PySide6.QtTest import QTest
        from desktop.app import MainWindow
        from desktop.windows_hotkey import WindowsDesktop, HotkeyRegistration, SHORTCUTS, WM_HOTKEY
        app = QApplication.instance() or QApplication([])
        window = MainWindow()
        c = window.controller
        c.show_workspace()
        c.create_chat(Path.cwd(),'Native shortcut test','simulator')
        c.assign_slot(1)
        c.workspace.hide()
        dialog = c.quick.ensure_dialog()
        other = QWidget()
        api = WindowsDesktop()
        registration = c.quick.registration
        second = HotkeyRegistration(api, other.winId())
        try:
            self.assertTrue(api.exists(int(dialog.winId())), 'Qt must supply a real Windows HWND')
            accepted = next((chord for chord in SHORTCUTS if registration.configure(True,chord)[0]),None)
            self.assertIsNotNone(accepted,'No Quick Command shortcut could register on this runner')
            self.assertFalse(second.configure(True,accepted)[0])
            identity = registration.identity
            post = ctypes.WinDLL('user32').PostMessageW
            post.argtypes = (wintypes.HWND,wintypes.UINT,wintypes.WPARAM,wintypes.LPARAM)
            post.restype = wintypes.BOOL
            modifiers,key = SHORTCUTS[accepted]
            self.assertTrue(post(int(dialog.winId()),WM_HOTKEY,identity,(key << 16)|modifiers))
            for _ in range(40):
                QTest.qWait(25)
                if dialog.isVisible():
                    break
            self.assertTrue(dialog.isVisible(),'Registered native WM_HOTKEY must reach the Qt handler')
            self.assertEqual(c.history.turns(c.chat_id),[])
            self.assertEqual(registration.identity,identity)
            c.shutdown()
            self.assertIsNone(registration.identity)
        finally:
            second.close()
            c.shutdown()
            for widget in (other,dialog,c.workspace,window):
                widget.hide()
                widget.deleteLater()
            app.processEvents()


if __name__ == '__main__':
    unittest.main()
