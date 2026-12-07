"""Shared services, four-slot workspace and background desktop lifecycle."""
from pathlib import Path
import time
import sqlite3

from PySide6.QtCore import QObject, QTimer, Qt, Signal
from PySide6.QtGui import QAction, QColor, QIcon, QPainter, QPixmap
from PySide6.QtWidgets import QApplication, QMenu, QMessageBox, QSystemTrayIcon

from desktop.core import Phase
from desktop.sessions import SessionRuntime
from desktop.history import HistoryStore
from desktop.workspace_sessions import WorkspaceSessions
from desktop.workspace_input import WorkspaceInput
from desktop.pi_server import KeybowServer
from desktop.settings import DesktopSettings
from desktop.spotify import SpotifyController
from keybow_net.effects import LightEngine


class ApplicationController(QObject, WorkspaceSessions):
    changed = Signal()

    def __init__(self, *, audit=None, settings_file=None, spotify=None, history_file=None):
        super().__init__()
        self.settings_file = settings_file
        self.settings_error = ""
        try:
            self.settings = (DesktopSettings.load(settings_file)
                             if settings_file else DesktopSettings())
        except (OSError, ValueError) as exc:
            self.settings = DesktopSettings()
            self.settings_file = None
            self.settings_error = f"Preferences could not be read. Changes will apply for this run: {exc}"
        home = str(Path.home()) if settings_file else None
        self.audit = audit
        self.chat_id = None
        self.runtimes = {}
        path = self.settings.codex_path
        self.default_runtime = SessionRuntime(None, self.settings.project or home,
            self.settings.backend, audit=audit, command=[path, 'app-server'] if path else None)
        self.spotify = spotify if spotify is not None else SpotifyController()
        self.keybow_server = KeybowServer()
        self.lights = LightEngine(time.monotonic())
        self.debug = None
        self.workspace = None
        self.interface = "debug"
        self.managed = False
        self.closed = False
        self.tray = None
        self.tray_menu = None
        self.tray_status = None
        self._notifications = {}
        self._routing_suspended = False
        self._mapping_since = 0
        self._blocked_keys = set()
        self.history_error = ''
        self.workspace_error = ''
        try:
            self.history = HistoryStore(history_file or (Path(settings_file).parent / 'workspace.sqlite3'
                                                        if settings_file else ':memory:'))
        except (sqlite3.Error, OSError, ValueError) as exc:
            self.history_error = f"History could not be opened: {exc}. Preserve the file for recovery."
            self.history = HistoryStore()
        saved_slot = self.history.preference('selected_slot', '1')
        self.selected_slot = int(saved_slot) if saved_slot in ('1','2','3','4') else 1
        self.history_revision = 0
        self.session.subscribe(lambda: self._runtime_changed(self.default_runtime))
        self.timers = []

    def attach_debug(self, window):
        if self.debug is not None:
            raise RuntimeError("Only one Debug adapter may own the shared services.")
        self.debug = window
        self.workspace_input = WorkspaceInput(self)
        from desktop.quick_command import QuickCommand
        self.quick = QuickCommand(self)
        from desktop.dictation import DictationService
        self.dictation = DictationService(self)
        from desktop.rich_context import RichContext
        self.rich = RichContext(self)
        # These callbacks deliberately use current service references, including
        # injected test transports, rather than capturing a replaced service.
        for interval, callback in (
                (80, window.paint_leds),
                (40, self.poll_backends),
                (40, self._poll_link)):
            timer = QTimer(self)
            timer.setInterval(interval)
            timer.timeout.connect(callback)
            timer.start()
            self.timers.append(timer)
        timer = QTimer(self)
        timer.setInterval(200)
        timer.timeout.connect(self.flush_history)
        timer.start()
        self.timers.append(timer)
        self._make_tray()
        selected = self.history.preference('selected_chat')
        if selected:
            self.select_chat(selected)

    def _poll_link(self):
        self.debug._poll_link()
        self.dictation.poll()
        if self.tray_status:
            pi = 'connected' if self.keybow_server.connected else 'listening' if self.keybow_server.running else 'disabled'
            self.tray_status.setText(f'Pi {pi} · {self.active_count}/4 active · {self.pending_count} review(s)')
        self.changed.emit()  # connection/status changes need not emit session events

    def notify(self, title, message):
        if self.debug:
            self.debug.statusBar().showMessage(message)
        if self.tray and not self.closed and not self.debug._session_locked:
            self.tray.showMessage(title, message, QSystemTrayIcon.Information, 5000)

    def show_quick_command(self):
        return self.quick.open()

    def physical_allowed(self, index, received):
        return (self.interface == "debug" and not self._routing_suspended and index not in self._blocked_keys
                # Windows' monotonic clock can return the same tick for an
                # earlier queued event and this switch. Equality is ambiguous.
                and (not received or received[0] > self._mapping_since))

    def _switch(self, interface):
        if self.closed:
            return False
        # Do not hide an outstanding review, or switch while a virtual gesture
        # is in progress. No request is declined or turn interrupted here.
        if interface != self.interface and (
                (self.interface == "debug" and self.session.phase == Phase.APPROVAL)
                or self.debug._virtual_held):
            self.debug.statusBar().showMessage(
                "Finish the pending review and release virtual keys before switching views.")
            return False
        if interface != self.interface:
            self.dictation.cancel('View changed; recording discarded.')
            previous_interface = self.interface
            self._routing_suspended = True
            self.interface = "workspace"  # suppress all actions while draining
            self.debug._forget_presentation()
            self.debug._poll_link()
            if not self.keybow_server.events.empty():
                self.interface = previous_interface
                self._routing_suspended = False
                self.debug.statusBar().showMessage("Pi events are still arriving. Try switching again.")
                return False
            self._blocked_keys = set(self.debug._physical_held)
            self._mapping_since = time.monotonic()
            self.workspace_input.reset(self.debug._physical_held, hide_review=True)
            self.interface = interface
            self._routing_suspended = False
        self.debug._forget_presentation()
        self.changed.emit()
        return True

    def show_workspace(self):
        if not self._switch("workspace"):
            return False
        if self.workspace is None:
            from desktop.workspace import WorkspaceWindow
            self.workspace = WorkspaceWindow(self)
        if self.quick.dialog and self.quick.dialog.isVisible():
            self.quick.hide(restore=False)
        self.managed = True
        self.debug.hide()
        self._show(self.workspace)
        return True

    def show_debug(self):
        if not self._switch("debug"):
            return False
        if self.workspace:
            self.workspace.hide()
        if self.chat_id:
            self.debug.prompt_edit.blockSignals(True)
            self.debug.prompt_edit.setPlainText(self.current_chat['draft'])
            self.debug.prompt_edit.blockSignals(False)
        self._show(self.debug)
        return True

    @staticmethod
    def _show(window):
        window.showNormal()
        window.raise_()
        window.activateWindow()

    def window_close(self, window, event):
        if self.closed:
            event.accept()
        elif self.managed and self.tray:
            window.hide()
            event.ignore()
        elif self.managed:
            if self.request_quit(window):
                event.accept()
            else:
                event.ignore()
        else:  # standalone V1 view / existing tests
            self.shutdown()
            event.accept()

    def request_quit(self, parent=None):
        if self.any_busy:
            result = QMessageBox.question(
                parent or self.debug, "Quit Keybow?",
                f"{self.active_count} turn(s) or review(s) are still active. Stop all and quit?",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if result != QMessageBox.Yes:
                return False
        self.shutdown()
        QApplication.instance().quit()
        return True

    def shutdown(self):
        if self.closed:
            return
        self.closed = True
        self.rich.close()
        self.dictation.close()
        self.quick.close()
        self.workspace_input.reset(self.debug._physical_held, hide_review=True)
        for runtime in self.all_runtimes():
            if runtime.busy and runtime.active_turn:
                runtime.dirty = True
        self.flush_history()
        for timer in self.timers:
            timer.stop()
        self.debug._forget_presentation()
        self.spotify.close()
        self.keybow_server.close()
        for runtime in self.all_runtimes():
            runtime.real.close()
        if self.debug._window_session:
            self.debug._window_session.close()
        self.workspace_input.review.close()
        self.history.close()
        if self.tray:
            self.tray.hide()
        for window in (self.debug, self.workspace):
            if window:
                window.hide()

    def _make_tray(self):
        if not QSystemTrayIcon.isSystemTrayAvailable():
            return
        pixmap = QPixmap(32, 32)
        pixmap.fill(Qt.transparent)
        painter = QPainter(pixmap)
        painter.setBrush(QColor("#11A5C2"))
        painter.setPen(Qt.NoPen)
        painter.drawRoundedRect(2, 2, 28, 28, 7, 7)
        painter.setBrush(QColor("#07111D"))
        for x in (8, 16, 24):
            for y in (8, 16, 24):
                painter.drawEllipse(x - 2, y - 2, 4, 4)
        painter.end()
        self.tray_menu = QMenu()
        self.tray_status = self.tray_menu.addAction('Pi disabled · 0/4 active · 0 reviews')
        self.tray_status.setEnabled(False)
        for name, callback in (("Open Workspace", self.show_workspace),
                               ("Quick Command", self.show_quick_command),
                               ("Quick Command settings…", self.quick.open_settings),
                               ("Voice settings…", self.dictation.open_settings),
                               ("Debug Mode", self.show_debug),
                               ("Quit", self.request_quit)):
            action = QAction(name, self)
            action.triggered.connect(lambda _checked=False, cb=callback: cb())
            self.tray_menu.addAction(action)
        self.tray = QSystemTrayIcon(QIcon(pixmap), self)
        self.tray.setToolTip("Keybow Codex Desktop")
        self.tray.setContextMenu(self.tray_menu)
        self.tray.activated.connect(
            lambda reason: self.show_workspace()
            if reason == QSystemTrayIcon.Trigger else None)
        self.tray.show()
