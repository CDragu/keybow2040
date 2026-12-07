"""Native API contract and conflict recovery without installing a real shortcut."""
import unittest
from unittest.mock import Mock, patch
from desktop.windows_hotkey import (WindowsDesktop, HotkeyRegistration, SHORTCUTS,
                                    DEFAULT_SHORTCUT, MOD_NOREPEAT)


class FakeDesktop:
    supported = True
    def __init__(self):
        self.bindings = {}
        self.fail = set()
        self.current = 999
        self.owned = set()
        self.activations = []
        self.allow_activation = True
        self.dead = set()
    def register(self, hwnd, identity, modifiers, key):
        chord = (modifiers, key)
        if chord in self.fail or chord in self.bindings.values():
            return False
        self.bindings[(hwnd,identity)] = chord
        return True
    def unregister(self, hwnd, identity): self.bindings.pop((hwnd,identity), None)
    def foreground(self): return self.current
    def exists(self, hwnd): return bool(hwnd and hwnd not in self.dead)
    def owns(self, hwnd): return hwnd in self.owned
    def activate(self, hwnd):
        self.activations.append(hwnd)
        if self.allow_activation and self.exists(hwnd):
            self.current = hwnd
            return True
        return False


class HotkeyTests(unittest.TestCase):
    def test_conflicting_replacement_keeps_old_registration_and_dispatch_binding(self):
        api = FakeDesktop()
        reg = HotkeyRegistration(api, 10)
        self.assertTrue(reg.configure(True, DEFAULT_SHORTCUT)[0])
        identity = reg.identity
        api.fail.add(SHORTCUTS['Ctrl+Alt+K'])
        self.assertFalse(reg.configure(True, 'Ctrl+Alt+K')[0])
        self.assertEqual(reg.identity, identity)
        self.assertEqual(reg.chord, DEFAULT_SHORTCUT)
        self.assertTrue(reg.matches(identity, (0x20 << 16) | 3))
        self.assertFalse(reg.matches(identity + 1, (0x20 << 16) | 3))
        self.assertFalse(reg.matches(identity, (0x4B << 16) | 3))
        self.assertFalse(reg.matches(identity, (0x20 << 16) | 6))

    def test_success_replaces_old_chord_and_disable_cleans_up(self):
        api = FakeDesktop()
        reg = HotkeyRegistration(api, 10)
        reg.configure(True, DEFAULT_SHORTCUT)
        old = reg.identity
        self.assertTrue(reg.configure(True, 'Ctrl+Alt+K')[0])
        self.assertNotEqual(reg.identity, old)
        self.assertEqual(list(api.bindings.values()), [SHORTCUTS['Ctrl+Alt+K']])
        self.assertTrue(reg.configure(False, 'Ctrl+Alt+K')[0])
        self.assertEqual(api.bindings, {})
        self.assertFalse(reg.matches(old, (0x20 << 16) | 3))
        reg.close()

    def test_invalid_preferences_and_other_platform_do_not_register(self):
        api = FakeDesktop()
        reg = HotkeyRegistration(api, 10)
        self.assertFalse(reg.configure(1, DEFAULT_SHORTCUT)[0])
        self.assertFalse(reg.configure(True, 'F12')[0])
        api.supported = False
        ok, message = reg.configure(True, DEFAULT_SHORTCUT)
        self.assertTrue(ok)
        self.assertIn('Windows', message)
        self.assertEqual(api.bindings, {})

    def test_win32_signatures_no_repeat_and_foreground_failure(self):
        dll = Mock()
        dll.RegisterHotKey.return_value = 1
        dll.IsWindow.return_value = 1
        dll.GetForegroundWindow.return_value = 55
        dll.SetForegroundWindow.return_value = 0
        with patch('desktop.windows_hotkey.sys.platform', 'win32'), patch(
                'desktop.windows_hotkey.ctypes.WinDLL', return_value=dll, create=True):
            api = WindowsDesktop()
        self.assertTrue(api.register(10, 20, 3, 0x20))
        dll.RegisterHotKey.assert_called_once_with(10, 20, 3 | MOD_NOREPEAT, 0x20)
        self.assertEqual(api.foreground(), 55)
        self.assertFalse(api.activate(10))
        self.assertEqual(len(dll.GetWindowThreadProcessId.argtypes), 2)
        api.unregister(10, 20)
        dll.UnregisterHotKey.assert_called_once_with(10, 20)


if __name__ == '__main__':
    unittest.main()
