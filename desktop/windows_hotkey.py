"""Small Win32 hotkey/focus adapter. No hooks, key injection or focus bypass."""
import ctypes
from ctypes import wintypes
import os
import sys

WM_HOTKEY = 0x0312
MOD_NOREPEAT = 0x4000
SHORTCUTS = {
    'Ctrl+Alt+Space': (0x0003, 0x20),
    'Ctrl+Shift+Space': (0x0006, 0x20),
    'Ctrl+Alt+K': (0x0003, 0x4B),
    'Ctrl+Alt+Q': (0x0003, 0x51),
}
DEFAULT_SHORTCUT = 'Ctrl+Alt+Space'


class WindowsDesktop:
    def __init__(self):
        self.supported = sys.platform == 'win32'
        if not self.supported:
            return
        self.api = ctypes.WinDLL('user32', use_last_error=True)
        for name, args, result in (
            ('RegisterHotKey', (wintypes.HWND, ctypes.c_int, wintypes.UINT, wintypes.UINT), wintypes.BOOL),
            ('UnregisterHotKey', (wintypes.HWND, ctypes.c_int), wintypes.BOOL),
            ('GetForegroundWindow', (), wintypes.HWND),
            ('SetForegroundWindow', (wintypes.HWND,), wintypes.BOOL),
            ('IsWindow', (wintypes.HWND,), wintypes.BOOL),
            ('GetWindowThreadProcessId', (wintypes.HWND, ctypes.POINTER(wintypes.DWORD)), wintypes.DWORD),
        ):
            fn = getattr(self.api, name)
            fn.argtypes, fn.restype = args, result

    def register(self, hwnd, identity, modifiers, key):
        return self.supported and bool(self.api.RegisterHotKey(hwnd, identity, modifiers | MOD_NOREPEAT, key))

    def unregister(self, hwnd, identity):
        if self.supported:
            self.api.UnregisterHotKey(hwnd, identity)

    def foreground(self):
        return int(self.api.GetForegroundWindow() or 0) if self.supported else 0

    def exists(self, hwnd):
        return bool(self.supported and hwnd and self.api.IsWindow(hwnd))

    def activate(self, hwnd):
        return bool(self.exists(hwnd) and self.api.SetForegroundWindow(hwnd))

    def owns(self, hwnd):
        if not self.exists(hwnd):
            return False
        pid = wintypes.DWORD()
        self.api.GetWindowThreadProcessId(hwnd, ctypes.byref(pid))
        return pid.value == os.getpid()


class HotkeyRegistration:
    """Register the replacement before releasing a working shortcut on conflict."""
    def __init__(self, api, hwnd):
        self.api, self.hwnd = api, int(hwnd)
        self.identity = None
        self.chord = None

    def configure(self, enabled, chord):
        if type(enabled) is not bool or chord not in SHORTCUTS:
            return False, 'Choose a supported shortcut.'
        if not enabled:
            self.close()
            return True, 'Global shortcut disabled; tray and Ask remain available.'
        if not self.api.supported:
            return True, 'Global shortcut requires Windows; tray and Ask remain available.'
        if self.identity is not None and self.chord == chord:
            return True, chord + ' is ready.'
        candidate = 0x4B41 if self.identity != 0x4B41 else 0x4B42
        if not self.api.register(self.hwnd, candidate, *SHORTCUTS[chord]):
            return False, 'Shortcut unavailable or already in use. Choose another; the previous shortcut is unchanged.'
        self.close()
        self.identity, self.chord = candidate, chord
        return True, chord + ' is ready.'

    def matches(self, identity, parameter):
        if self.identity is None or int(identity) != self.identity:
            return False
        modifiers, key = SHORTCUTS[self.chord]
        return (int(parameter) & 0xFFFF) == modifiers and ((int(parameter) >> 16) & 0xFFFF) == key

    def close(self):
        if self.identity is not None:
            self.api.unregister(self.hwnd, self.identity)
        self.identity = self.chord = None
