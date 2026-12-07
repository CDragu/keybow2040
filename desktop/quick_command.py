"""Bound floating composer; all execution uses the existing four-slot service."""
from dataclasses import dataclass
import sqlite3
import sys

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtGui import QCursor, QGuiApplication
from PySide6.QtWidgets import (QApplication, QCheckBox, QComboBox, QDialog, QHBoxLayout,
    QLabel, QPlainTextEdit, QPushButton, QRadioButton, QVBoxLayout, QSizePolicy)

from desktop.core import Phase
from desktop.windows_hotkey import WindowsDesktop, HotkeyRegistration, SHORTCUTS, DEFAULT_SHORTCUT, WM_HOTKEY
from desktop.windows_session import WindowsSession
from desktop.workspace_theme import STYLE, readable_font


@dataclass(frozen=True)
class QuickTarget:
    runtime: object
    chat_id: str
    slot: int
    run_id: int
    generation: int
    opening: int


class QuickCommand:
    def __init__(self, controller):
        self.c = controller
        self.native = WindowsDesktop()
        self.dialog = None
        self.registration = None
        self.target = None
        self.opening = 0
        self.previous = 0
        self.previous_qt = None
        self.submitting = False
        self.saving = False
        self.rendering = False
        self.sent = False
        self.save_error = ''
        self.status = 'Quick Command: tray, Ask or Ctrl+Alt+Space.'
        self.settings_dialog = None
        self.shortcut_started = False
        controller.changed.connect(self.refresh)

    def ensure_dialog(self):
        if self.dialog is None:
            self.dialog = QuickDialog(self)
            self.registration = HotkeyRegistration(self.native, self.dialog.winId())
        return self.dialog

    def preferences(self):
        h = self.c.history
        chord = h.preference('quick_shortcut', DEFAULT_SHORTCUT)
        enabled = h.preference('quick_shortcut_enabled', '1')
        hide = h.preference('quick_hide_on_send', '1')
        if chord not in SHORTCUTS or enabled not in ('0','1') or hide not in ('0','1'):
            raise ValueError('Quick Command preferences are invalid. Choose settings to repair them.')
        return enabled == '1', chord, hide == '1'

    def start_shortcut(self):
        if self.c.closed:
            return False
        self.shortcut_started = True
        self.ensure_dialog()
        try:
            enabled, chord, _ = self.preferences()
            ok, self.status = self.registration.configure(enabled, chord)
        except (sqlite3.Error, ValueError) as exc:
            ok, self.status = False, str(exc)
        if not ok:
            self.c.notify('Quick Command shortcut', self.status)
        return ok

    def configure(self, enabled, chord, hide):
        if type(hide) is not bool:
            return False
        self.ensure_dialog()
        try:
            previous = self.preferences()
        except (sqlite3.Error, ValueError):
            previous = (False, DEFAULT_SHORTCUT, True)
        ok, message = self.registration.configure(enabled, chord)
        self.status = message
        if not ok:
            return False
        try:
            with self.c.history.db:
                self.c.history.db.executemany(
                    'INSERT INTO preferences(key,value) VALUES(?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value',
                    [('quick_shortcut_enabled', '1' if enabled else '0'), ('quick_shortcut', chord),
                     ('quick_hide_on_send', '1' if hide else '0')])
        except sqlite3.Error as exc:
            restored, rollback = self.registration.configure(previous[0], previous[1])
            self.status = f'Could not save shortcut preferences: {exc}' + ('' if restored else ' ' + rollback)
            return False
        self.shortcut_started = True
        return True

    def blocked(self):
        c = self.c
        review = c.workspace_input.review.dialog
        if c.closed or c.debug._session_locked:
            return 'Quick Command is unavailable while Windows is locked or Keybow is closing.'
        if c.dictation.active:
            return 'Release Speak and finish or cancel dictation before sending.'
        if QApplication.activeModalWidget() is not None:
            return 'Finish the open dialog before using Quick Command.'
        if (review and review.isVisible()) or (c.interface == 'debug' and c.session.phase == Phase.APPROVAL):
            return 'Finish or close the visible approval review before opening Quick Command.'
        if c.workspace_input.router.suppressed:
            return 'Release Music before opening Quick Command.'
        if c.history_error:
            return c.history_error
        if not c.chat_id or c.history.slots().get(c.selected_slot) != c.chat_id:
            return 'Assign a chat to the selected slot in Workspace before using Quick Command.'
        if c.busy or c.default_runtime.busy:
            return 'This chat is busy. Select an idle assigned chat or stop its task first.'
        chat = c.current_chat
        if chat['archived'] or chat['readonly_reason']:
            return chat['readonly_reason'] or 'Restore the archived chat before sending.'
        return ''

    def valid(self, target):
        c = self.c
        return bool(target and not c.closed and not c.debug._session_locked
            and c.interface == 'workspace' and c.chat_id == target.chat_id
            and c.selected_slot == target.slot and c.history.slots().get(target.slot) == target.chat_id
            and c.current_runtime is target.runtime and c.session.run_id == target.run_id
            and c.real_backend.generation == target.generation)

    def fail(self, message):
        self.status = message
        self.c.workspace_error = message
        if self.dialog and self.dialog.isVisible():
            self.dialog.notice.setText(message)
        self.c.notify('Quick Command', message)
        if not self.c.closed:
            self.c.changed.emit()
        return False

    def open(self):
        reason = self.blocked()
        if reason:
            return self.fail(reason)
        c = self.c
        c.poll_backends()  # settle idle subprocess teardown before binding its generation
        reason = self.blocked()
        if reason:
            return self.fail(reason)
        d = self.ensure_dialog()
        if not d.isVisible():
            self.previous = self.native.foreground()
            self.previous_qt = QApplication.activeWindow()
        if not c._switch('workspace'):
            return self.fail('Finish the Debug gesture or review before switching to Quick Command.')
        c.managed = True
        c.debug.hide()
        if not d.isVisible() or self.sent:
            self.opening += 1
            self.target = QuickTarget(c.current_runtime, c.chat_id, c.selected_slot, c.session.run_id,
                                      c.real_backend.generation, self.opening)
            d.pressed = None
            self.sent, self.save_error = False, ''
            d.read_only.setChecked(True)
            self.rendering = True
            d.prompt.setPlainText(c.current_chat['draft'])
            self.rendering = False
            d.prompt.setReadOnly(False)
            d.notice.setText('Enter sends · Shift+Enter adds a line · Escape keeps your draft.')
        chat = c.current_chat
        d.heading.setText(f"Slot {c.selected_slot:02d} · {chat['title']}")
        d.project.setText(chat['directory'] + (' · Simulator (offline)' if c.mode == 'simulator' else ' · Real Codex'))
        screen = QGuiApplication.screenAt(QCursor.pos()) or QGuiApplication.primaryScreen()
        d.showNormal()  # native decoration dimensions are available after show
        if screen:
            area = screen.availableGeometry()
            border_w = max(0, d.frameGeometry().width() - d.width())
            border_h = max(0, d.frameGeometry().height() - d.height())
            d.resize(min(740, max(1, area.width()-border_w)), min(410, max(1, area.height()-border_h)))
            d.move(area.x() + max(0, (area.width()-d.frameGeometry().width())//2),
                   area.y() + max(0, (area.height()-d.frameGeometry().height())//2))
        d.raise_()
        d.activateWindow()
        d.prompt.setFocus()
        if self.native.supported and not self.native.activate(int(d.winId())):
            self.fail('Quick Command is open. Click its window to focus it; Windows denied foreground activation.')
        self.refresh()
        return True

    def save(self):
        if self.rendering or self.submitting or self.sent or not self.target:
            return True
        self.saving = True
        try:
            ok = self.c.save_chat_draft(self.target.chat_id, self.dialog.prompt.toPlainText())
        finally:
            self.saving = False
        self.save_error = '' if ok else self.c.history_error or 'Could not save this draft. Keep this window open and copy it.'
        if self.save_error:
            self.dialog.notice.setText(self.save_error)
        return ok

    def refresh(self):
        if not self.dialog or not self.dialog.isVisible() or self.submitting or self.saving or self.rendering:
            return
        c, d = self.c, self.dialog
        if self.save_error and not c.closed and not c.debug._session_locked:
            d.send.setEnabled(False)
            return  # keep the unsaved text available to copy; never retarget it
        # Edits save synchronously to the captured chat; a transition hides
        # without writing old widget text over a newly sent/replaced draft.
        if (c.closed or c.debug._session_locked or c.interface != 'workspace'
                or not self.target or c.chat_id != self.target.chat_id
                or c.history.slots().get(self.target.slot) != self.target.chat_id):
            self.hide(restore=False, save=False)
            return
        if not self.sent and (not self.valid(self.target) or c.busy):
            self.hide(restore=False, save=False)
            return
        if not self.sent and not self.save_error:
            draft = c.history.chat(self.target.chat_id)['draft']
            if draft != d.prompt.toPlainText():
                self.rendering = True
                d.prompt.setPlainText(draft)
                self.rendering = False
        d.send.setEnabled(not self.sent and not self.save_error and bool(d.prompt.toPlainText().strip())
                          and not c.workspace_input.router.suppressed and not c.dictation.active)
        count = len(c.attachment_signature())
        d.context.setText(f'Context · {count}' if count else 'Context…')

    def submit(self, captured=None):
        if self.submitting or self.sent or not self.dialog or not self.dialog.isVisible():
            return False
        d, c = self.dialog, self.c
        target, text, policy, attachments = captured or d.capture()
        if (not self.valid(target) or target != self.target or (captured is not None and captured != d.capture())
                or c.busy or self.blocked()
                or not d.isActiveWindow() or not d.windows.is_foreground()):
            d.notice.setText('Target or focus changed. Reopen Quick Command before sending.')
            return False
        if not self.save():
            return False
        self.submitting = True
        try:
            started = c.submit_chat(text, policy, attachments)
        finally:
            self.submitting = False
        if not started:
            d.notice.setText(c.workspace_error or 'The request was not started. Your draft is kept.')
            return False
        self.sent = True
        self.rendering = True
        d.prompt.clear()
        self.rendering = False
        d.prompt.setReadOnly(True)
        d.notice.setText('Sent to the captured chat. Reopen Quick Command for another request when it is idle.')
        try:
            hide = self.preferences()[2]
        except (sqlite3.Error, ValueError):
            hide = True
        if hide:
            self.hide(save=False)
        else:
            self.refresh()
        return True

    def hide(self, *, restore=True, save=True):
        d = self.dialog
        if not d:
            return False
        self.c.dictation.cancel('Quick Command closed; recording discarded.')
        if save and not self.save():
            return False
        owner = int(d.winId())
        was_foreground = self.native.foreground() == owner if self.native.supported else d.isActiveWindow()
        d.pressed = None
        d.hide()
        if restore and was_foreground and not self.c.debug._session_locked:
            current = self.native.foreground()
            if self.native.supported:
                if self.native.exists(self.previous) and (current in (0, owner) or self.native.owns(current)):
                    if not self.native.activate(self.previous):
                        self.fail('Draft kept. Windows did not restore the previous window; select it manually.')
            elif self.previous_qt and self.previous_qt is not d and self.previous_qt.isVisible():
                self.previous_qt.activateWindow()
        return True

    def open_settings(self):
        if self.c.closed or self.c.debug._session_locked or (self.c.workspace_input.review.dialog
                and self.c.workspace_input.review.dialog.isVisible()):
            return self.fail('Finish the review or unlock Windows before opening shortcut settings.')
        if self.c.interface == 'debug' and self.c.session.phase == Phase.APPROVAL:
            return self.fail('Finish the visible review before opening shortcut settings.')
        if self.settings_dialog is None:
            self.settings_dialog = QuickSettings(self)
        self.settings_dialog.load()
        self.settings_dialog.showNormal()
        self.settings_dialog.raise_()
        self.settings_dialog.activateWindow()
        return True

    def close(self):
        if self.registration:
            self.registration.close()
        if self.dialog:
            self.dialog.hide()
            self.dialog.windows.close()
        if self.settings_dialog:
            self.settings_dialog.hide()


class QuickInput(QPlainTextEdit):
    sendRequested = Signal()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key_Return, Qt.Key_Enter) and event.modifiers() == Qt.NoModifier:
            if not event.isAutoRepeat():
                self.sendRequested.emit()
            event.accept()
            return
        super().keyPressEvent(event)


class QuickDialog(QDialog):
    def __init__(self, service):
        super().__init__(None, Qt.Tool)
        self.service = service
        self.pressed = None
        self.setWindowTitle('Keybow · Quick Command')
        self.setFont(readable_font())
        self.setStyleSheet(STYLE)
        layout = QVBoxLayout(self)
        self.heading = QLabel()
        self.heading.setObjectName('section')
        self.heading.setWordWrap(True)
        self.project = QLabel()
        self.project.setWordWrap(True)
        for widget in (self.heading, self.project):
            # Long titles/Windows paths must not impose a minimum window width.
            widget.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
            widget.setTextFormat(Qt.PlainText)
            layout.addWidget(widget)
        self.prompt = QuickInput()
        self.prompt.setAccessibleName('Quick Command draft')
        self.prompt.setPlaceholderText('What would you like to work on?')
        self.prompt.textChanged.connect(self.edited)
        self.prompt.sendRequested.connect(lambda: service.submit())
        layout.addWidget(self.prompt, 1)
        policy = QHBoxLayout()
        self.read_only = QRadioButton('Read-only')
        self.write = QRadioButton('Workspace write')
        self.read_only.setChecked(True)
        policy.addWidget(self.read_only)
        policy.addWidget(self.write)
        policy.addStretch()
        layout.addLayout(policy)
        # Keep permission choices separate from context/actions so Windows font
        # metrics cannot force the composer beyond a small monitor's bounds.
        actions = QHBoxLayout()
        self.context = QPushButton('Context…')
        self.context.setAutoDefault(False)
        self.context.setToolTip('Preview attachments and insert saved prompts before Send.')
        self.context.clicked.connect(service.c.rich.open_context)
        actions.addWidget(self.context)
        actions.addStretch()
        self.send = QPushButton('Send')
        self.send.setAutoDefault(False)
        self.send.pressed.connect(lambda: setattr(self, 'pressed', self.capture()))
        self.send.clicked.connect(self.clicked)
        actions.addWidget(self.send)
        layout.addLayout(actions)
        from desktop.dictation import VoiceBar
        self.voice = VoiceBar(service.c.dictation)
        layout.addWidget(self.voice)
        self.notice = QLabel()
        self.notice.setWordWrap(True)
        self.notice.setTextFormat(Qt.PlainText)
        layout.addWidget(self.notice)
        self.windows = WindowsSession(self.winId())

    def capture(self):
        return (self.service.target, self.prompt.toPlainText(), 'workspace-write' if self.write.isChecked() else 'read-only',
                self.service.c.attachment_signature())

    def edited(self):
        self.service.save()
        self.service.refresh()

    def clicked(self):
        captured, self.pressed = self.pressed, None
        if captured:
            self.service.submit(captured)

    def reject(self):
        self.service.hide()

    def changeEvent(self,event):
        super().changeEvent(event)
        from PySide6.QtCore import QEvent
        service = getattr(self,'service',None)
        voice = getattr(service.c,'dictation',None) if service else None
        if (voice and voice.target and voice.target.source == 'button'
                and event.type() == QEvent.ActivationChange and not self.isActiveWindow()):
            voice.cancel('Speak control lost focus; recording discarded.')

    def closeEvent(self, event):
        event.ignore()
        self.service.hide()

    def nativeEvent(self, event_type, message):
        if sys.platform == 'win32':
            from ctypes.wintypes import MSG
            from desktop.windows_session import WM_WTSSESSION_CHANGE, SESSION_LOCKED, SESSION_UNLOCKED
            native = MSG.from_address(int(message))
            registration = self.service.registration
            if native.message == WM_HOTKEY and registration and registration.matches(native.wParam, native.lParam):
                identity, parameter = int(native.wParam), int(native.lParam)
                QTimer.singleShot(0, self, lambda: self.service.open()
                    if registration.matches(identity, parameter) else None)
                return True, 0
            if native.message == WM_WTSSESSION_CHANGE:
                if native.wParam in SESSION_LOCKED:
                    self.service.c.debug._set_session_locked(True)
                elif native.wParam in SESSION_UNLOCKED:
                    self.service.c.debug._set_session_locked(False)
        return super().nativeEvent(event_type, message)


class QuickSettings(QDialog):
    def __init__(self, service):
        super().__init__()
        self.service = service
        self.setWindowTitle('Keybow · Quick Command settings')
        self.setFont(readable_font())
        self.setStyleSheet(STYLE)
        layout = QVBoxLayout(self)
        self.enabled = QCheckBox('Enable global shortcut (Windows)')
        self.chord = QComboBox()
        self.chord.addItems(list(SHORTCUTS))
        self.hide_on_send = QCheckBox('Hide after sending and restore previous window')
        self.message = QLabel()
        self.message.setTextFormat(Qt.PlainText)
        self.message.setWordWrap(True)
        save = QPushButton('Save')
        save.clicked.connect(self.apply)
        for widget in (self.enabled, self.chord, self.hide_on_send, self.message, save):
            layout.addWidget(widget)
        self.resize(510, 210)

    def load(self):
        try:
            enabled, chord, hide = self.service.preferences()
        except (sqlite3.Error, ValueError):
            enabled, chord, hide = False, DEFAULT_SHORTCUT, True
        self.enabled.setChecked(enabled)
        self.chord.setCurrentText(chord)
        self.hide_on_send.setChecked(hide)
        self.message.setText(self.service.status)

    def apply(self):
        self.service.configure(self.enabled.isChecked(), self.chord.currentText(), self.hide_on_send.isChecked())
        self.message.setText(self.service.status)

    def reject(self):
        self.hide()

    def closeEvent(self, event):
        event.ignore()
        self.hide()  # closing this auxiliary window must not quit a tray app
