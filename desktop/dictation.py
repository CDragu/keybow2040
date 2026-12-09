"""W7 voice lifecycle. Transcription appends to one captured draft, never Send."""
from dataclasses import dataclass
import sqlite3
import time

from PySide6.QtCore import Qt, QEvent
from PySide6.QtWidgets import (QCheckBox, QDialog, QHBoxLayout, QLabel, QPushButton,
                               QSizePolicy, QVBoxLayout, QWidget)
from desktop.dictation_backend import LocalSpeechBackend, ERRORS, MAX_TEXT
from desktop.workspace_theme import STYLE, readable_font

MAX_HOLD = 30.0


@dataclass(frozen=True)
class VoiceTarget:
    serial: int
    runtime: object
    chat_id: str
    slot: int
    run_id: int
    generation: int
    source: str
    epoch: int
    router_epoch: int


class DictationService:
    def __init__(self, controller, backend=None, clock=time.monotonic):
        self.c, self.clock = controller, clock
        self.backend = backend or LocalSpeechBackend()
        self.target = None
        self.serial = 0
        self.state = 'idle'
        self.message = 'Voice off · enable local dictation in Voice settings.'
        self.started = 0
        self.finishing = 0
        self.last_chat = None
        self.unsaved_workspace_draft = None
        self.settings = None
        controller.changed.connect(self.check_context)

    @property
    def active(self):
        return self.target is not None

    @property
    def enabled(self):
        return self.c.history.preference('dictation_enabled','0') == '1'

    def configure(self, enabled):
        if type(enabled) is not bool:
            return False
        self.cancel('Voice settings changed; recording discarded.')
        try:
            self.c.history.set_preference('dictation_enabled','1' if enabled else '0')
            self.state = 'idle'
            self.message = ('Local Windows speech · hold Speak; release to transcribe.' if enabled
                            else 'Voice off · no microphone is open.')
            self.c.changed.emit()
            return True
        except sqlite3.Error:
            return self.fail('Could not save Voice settings. No microphone was opened.')

    def valid(self, target):
        c = self.c
        if (target is None or c.closed or c._routing_suspended or c.interface != 'workspace'
                or c.debug._session_locked or c.history_error or c.workspace_input.router.suppressed
                or c.chat_id != target.chat_id or c.selected_slot != target.slot
                or c.history.slots().get(target.slot) != target.chat_id
                or c.current_runtime is not target.runtime or c.busy
                or c.session.run_id != target.run_id or c.real_backend.generation != target.generation):
            return False
        if target.source == 'Pi' and (not c.debug._live_pi() or c.debug._physical_epoch != target.epoch
                or c.workspace_input.router.epoch != target.router_epoch or not c.keybow_server.events.empty()):
            return False
        review = c.workspace_input.review.dialog
        return not (review and review.isVisible())

    def changed(self):
        self.c.changed.emit()

    def fail(self, message):
        self.state, self.message = 'error', message
        self.c.notify('Keybow voice',message)
        self.changed()
        return None

    def start(self, runtime, source='button'):
        c = self.c
        if c.closed or self.active:
            return None
        if not self.enabled:
            return self.fail('Enable local dictation in Voice settings first. No microphone was opened.')
        if not self.backend.supported:
            return self.fail('Local dictation requires Windows and an installed speech engine. Typed input still works.')
        if runtime is None or runtime is not c.current_runtime or c.quick.blocked():
            return self.fail(c.quick.blocked() or 'The captured chat changed. Release Speak and try again.')
        if source == 'Pi' and (not c.debug._live_pi() or not c.keybow_server.events.empty()):
            return self.fail('Pi input changed. Release Speak and try again.')
        if source == 'workspace':
            c.poll_backends()  # settle idle backend teardown before capturing its generation
        else:
            dialog = c.quick.dialog
            if not dialog or not dialog.isVisible() or c.quick.sent or not c.quick.valid(c.quick.target):
                if not c.quick.open():
                    return self.fail(c.quick.status)
        signature = (c.session.identity,c.session.run_id,c.real_backend.generation)
        if source == 'Pi' and c.workspace_input.signature not in (None,signature):
            return self.fail('Backend changed while opening voice. Release Speak and try again.')
        self.serial += 1
        target = VoiceTarget(self.serial,runtime,c.chat_id,c.selected_slot,c.session.run_id,
                             c.real_backend.generation,source,c.debug._physical_epoch,c.workspace_input.router.epoch)
        if not self.valid(target):
            return self.fail('The captured chat changed. No microphone was opened.')
        if not self.backend.start(target.serial):
            return self.fail('The previous microphone session is still stopping. Release Speak and try again.')
        self.target, self.started = target, self.clock()
        self.last_chat = target.chat_id
        self.state, self.message = 'preparing', 'Preparing local speech · hold Speak until Recording appears.'
        self.changed()
        return target

    def stop(self, target):
        if target != self.target or target is None:
            return False
        if not self.valid(target):
            self.cancel('Voice target changed; recording discarded.')
            return False
        if self.state in ('preparing','recording'):
            self.finishing = self.clock()
            self.state, self.message = 'transcribing', 'Microphone stopping · finishing local transcription…'
            self.backend.stop()
            self.changed()
            return True
        return False

    def stop_pi(self, runtime):
        if self.target and self.target.source == 'Pi' and self.target.runtime is runtime:
            return self.stop(self.target)
        return False

    def cancel_pi(self, runtime):
        if self.target and self.target.source == 'Pi' and self.target.runtime is runtime:
            self.cancel('Pi gesture changed; recording discarded.')

    def cancel(self, message='Recording cancelled; your existing draft is unchanged.'):
        if self.target is None:
            return
        self.target = None  # fence late results before terminating the recognizer
        self.state, self.message = 'cancelled', message
        self.backend.cancel()
        self.changed()

    def check_context(self):
        if self.target and not self.valid(self.target):
            self.cancel('Voice target or connection changed; recording discarded.')
        elif not self.target and self.last_chat and self.last_chat != self.c.chat_id and not self.c.closed:
            self.last_chat = self.c.chat_id
            self.state = 'idle'
            self.message = 'Local Windows speech · hold Speak; release to transcribe.' if self.enabled else 'Voice off · enable local dictation in Voice settings.'

    def poll(self):
        self.check_context()
        if self.target and self.clock() - self.started >= MAX_HOLD and self.state in ('preparing','recording'):
            self.cancel(ERRORS['limit'])
        if self.target and self.state == 'transcribing' and self.clock() - self.finishing >= 22:
            self.cancel(ERRORS['timeout'])
        for serial, kind, value in self.backend.poll():
            target = self.target
            if not target or serial != target.serial or not self.valid(target):
                continue
            if kind == 'recording' and self.state == 'preparing':
                self.state, self.message = 'recording', f'● Recording locally ({value}) · release Speak to finish · 30s maximum.'
                self.changed()
            elif kind == 'error':
                self.target = None
                self.backend.cancel()
                self.fail(ERRORS.get(value,ERRORS['engine']))
            elif kind == 'stopped' and self.state == 'transcribing':
                self.message = 'Microphone off · transcribing locally…'
                self.changed()
            elif kind == 'transcript':
                # A recognizer must not publish a final draft while still held.
                if self.state != 'transcribing' or not isinstance(value,str) or len(value) > MAX_TEXT:
                    self.cancel('Unexpected speech result discarded.')
                    continue
                self.target = None
                if not value.strip():
                    self.state, self.message = 'complete', 'No speech recognized. Your existing draft is unchanged.'
                else:
                    draft = self.c.history.chat(target.chat_id)['draft']
                    combined = draft + ('\n' if draft and not draft.endswith('\n') else '') + value.strip()
                    if self.c.save_chat_draft(target.chat_id,combined):
                        self.state, self.message = 'complete', 'Transcribed locally · review/edit the draft, then explicitly Send.'
                    else:
                        self.state, self.message = 'error', 'Could not save the transcript. Copy the unsaved text before closing; Send is disabled.'
                        quick = self.c.quick
                        if target.source == 'workspace':
                            self.unsaved_workspace_draft = (target.chat_id, combined)
                        elif quick.dialog:
                            quick.save_error = self.message
                            quick.rendering = True
                            quick.dialog.prompt.setPlainText(combined)
                            quick.rendering = False
                            quick.dialog.notice.setText(self.message)
                self.changed()

    def open_settings(self):
        if self.c.closed or self.c.debug._session_locked or self.active:
            return False
        review = self.c.workspace_input.review.dialog
        if (review and review.isVisible()) or (self.c.interface == 'debug' and self.c.session.request):
            return self.fail('Finish the visible review before opening Voice settings.')
        if self.settings is None:
            self.settings = VoiceSettings(self)
        self.settings.load()
        self.settings.showNormal()
        self.settings.raise_()
        self.settings.activateWindow()
        return True

    def close(self):
        self.target = None
        self.backend.close()
        if self.settings:
            self.settings.hide()


class VoiceBar(QWidget):
    def __init__(self, service):
        super().__init__()
        self.service, self.captured = service, None
        self.starting = False
        self.shown_message = None
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0,0,0,0)
        self.hold = QPushButton('Hold Speak')
        self.hold.setAutoDefault(False)
        self.hold.installEventFilter(self)
        self.hold.pressed.connect(self.start)
        self.hold.released.connect(self.stop)
        self.cancel = QPushButton('Cancel voice')
        self.cancel.setAutoDefault(False)
        self.cancel.clicked.connect(lambda: service.cancel())
        self.settings = QPushButton('Voice…')
        self.settings.setAutoDefault(False)
        self.settings.clicked.connect(service.open_settings)
        self.status = QLabel()
        self.status.setWordWrap(True)
        self.status.setTextFormat(Qt.PlainText)
        self.status.setSizePolicy(QSizePolicy.Ignored,QSizePolicy.Preferred)
        for widget in (self.hold,self.cancel,self.settings,self.status):
            layout.addWidget(widget)
        layout.setStretch(3,1)
        service.c.changed.connect(self.render)
        self.render()

    def start(self):
        self.starting = True
        try:
            self.captured = self.service.start(self.service.c.current_runtime)
        finally:
            self.starting = False
        self.render()

    def stop(self):
        captured, self.captured = self.captured, None
        self.service.stop(captured)

    def render(self):
        short = {'idle': 'Local voice', 'preparing': 'Preparing… hold Speak', 'recording': '● Recording locally',
                 'transcribing': 'Finishing locally…', 'complete': 'Review the draft', 'cancelled': 'Voice cancelled',
                 'error': 'Voice error · see below'}[self.service.state]
        self.status.setText(short)
        self.status.setToolTip(self.service.message)
        quick = self.service.c.quick
        if (self.shown_message != self.service.message and self.service.state != 'idle'
                and quick.dialog and not quick.save_error):
            quick.dialog.notice.setText(self.service.message)
        self.shown_message = self.service.message
        self.status.setStyleSheet('color: #B3263D; font-weight: 650;' if self.service.state == 'recording' else '')
        # Keep a held button enabled until its release is delivered.
        self.hold.setEnabled(self.starting or self.captured is not None or not self.service.active)
        self.cancel.setVisible(self.service.active)
        self.settings.setEnabled(not self.service.active)

    def event(self, event):
        if event.type() in (QEvent.Hide,QEvent.WindowDeactivate,QEvent.UngrabMouse) and getattr(self,'captured',None):
            self.service.cancel('Speak control lost focus; recording discarded.')
            self.captured = None
        return super().event(event)

    def eventFilter(self, watched, event):
        if watched is self.hold and event.type() == QEvent.FocusOut and self.captured:
            self.service.cancel('Speak control lost focus; recording discarded.')
            self.captured = None
        return super().eventFilter(watched,event)


class VoiceSettings(QDialog):
    def __init__(self, service):
        super().__init__()
        self.service = service
        self.setWindowTitle('Keybow · Voice settings')
        self.setFont(readable_font())
        self.setStyleSheet(STYLE)
        layout = QVBoxLayout(self)
        label = QLabel('Uses the PC default microphone and an installed local Windows speech engine.\n'
            'Keybow does not upload audio or save audio files. Recognized text is saved in the selected chat draft.\n'
            'Hold Speak until Recording appears; release to finish. Nothing is automatically sent.\n'
            'Windows desktop-microphone permission and a speech language are required.')
        label.setWordWrap(True)
        layout.addWidget(label)
        self.enabled = QCheckBox('Enable local Windows dictation')
        layout.addWidget(self.enabled)
        self.status = QLabel()
        self.status.setTextFormat(Qt.PlainText)
        self.status.setWordWrap(True)
        layout.addWidget(self.status)
        save = QPushButton('Save')
        save.clicked.connect(self.apply)
        layout.addWidget(save)
        self.resize(580,280)

    def load(self):
        self.enabled.setChecked(self.service.enabled)
        self.status.setText(self.service.message)

    def apply(self):
        self.service.configure(self.enabled.isChecked())
        self.status.setText(self.service.message)

    def reject(self): self.hide()
    def closeEvent(self,event):
        event.ignore()
        self.hide()
