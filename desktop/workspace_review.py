"""One foreground, painted Workspace review authority for all conversation slots."""
from dataclasses import dataclass
import secrets

from PySide6.QtCore import QEvent, QTimer, Qt
from PySide6.QtWidgets import QDialog, QHBoxLayout, QPlainTextEdit, QPushButton, QVBoxLayout

from desktop.core import Phase
from desktop.windows_session import WindowsSession


@dataclass(frozen=True)
class ReviewTarget:
    runtime: object
    run_id: int
    request: object
    binding: object
    generation: int


@dataclass(frozen=True)
class ReviewPress:
    target: ReviewTarget
    choice: str
    arm: str
    epoch: int


class WorkspaceReview:
    def __init__(self, controller):
        self.controller = controller
        self.dialog = None
        self.presented = None
        self.arm_identity = None
        self.arm_token = None

    def target(self):
        c = self.controller
        if c.session.phase != Phase.APPROVAL or c.session.request is None:
            return None
        return ReviewTarget(c.current_runtime, c.session.run_id, c.session.request,
                            c.real_backend.active_approval if c.mode == 'real' else None,
                            c.real_backend.generation)

    def invalidate(self, *, hide=False):
        old = self.presented
        self.presented = None
        self.arm_identity = self.arm_token = None
        if old is not None:
            old.runtime.session.presented = None
        if self.dialog:
            self.dialog.pressed.clear()
            if hide:
                self.dialog.hide()
            elif self.dialog.isVisible():
                self.dialog.update_buttons()
                self.dialog.update()

    def visible(self):
        c = self.controller
        d = self.dialog
        return (c.interface == 'workspace' and not c._routing_suspended and not c.closed and not c.debug._session_locked
                and not c.workspace_input.router.suppressed and d is not None
                and d.isVisible() and not d.isMinimized() and d.isActiveWindow()
                and not d.visibleRegion().isEmpty() and d.windows.is_foreground())

    def valid(self, target, choice):
        c = self.controller
        if (target is None or target != self.target() or self.presented != target or not self.visible()
                or not target.runtime.session.can_decide(choice, target.run_id, target.request.request_id)):
            return False
        if target.runtime.mode == 'real':
            binding = target.runtime.real.active_approval
            if (binding is None or binding != target.binding or binding.generation != target.generation
                    or target.runtime.real.clock() >= binding.expires_at):
                return False
        return True

    def open(self):
        target = self.target()
        if target is None:
            return self.controller._workspace_failure('Select a chat with a pending review first.')
        if self.dialog is None:
            self.dialog = ReviewDialog(self)
        self.invalidate()
        self.dialog.render(target)
        self.dialog.showNormal()
        self.dialog.raise_()
        self.dialog.activateWindow()
        self.dialog.description.setFocus()
        self.dialog.update()
        return True

    def refresh(self):
        target = self.target()
        if self.dialog and self.dialog.isVisible():
            if target != self.dialog.shown:
                self.invalidate(hide=True)
            elif not self.visible() and (self.presented is not None or self.arm_token is not None):
                self.invalidate()
            self.dialog.update_buttons()

    def painted(self, target):
        if target == self.target() and self.visible():
            self.presented = target
            target.runtime.session.mark_presented(target.run_id, target.request.request_id)
            if self.dialog:
                self.dialog.update_buttons()

    def hardware_arm(self):
        c = self.controller
        target = self.target()
        router = c.workspace_input.router
        supported = 'approval_keys_v2' in c.workspace_input.capabilities
        controls_held = bool(router.held & {0,1,2,3,6,9,10,11})
        controls_pending = any(p[0] != 'review' for p in router.pending)
        if (not supported or not c.chat_id or c.history.slots().get(c.selected_slot) != c.chat_id
                or controls_held or controls_pending or router.downs or not c.debug._live_pi() or target is None
                or not self.valid(target, 'decline')):
            self.arm_identity = self.arm_token = None
            return None
        identity = (target, c.debug._physical_epoch)
        if identity != self.arm_identity:
            self.arm_identity, self.arm_token = identity, None
        if self.arm_token is None and not (c.workspace_input.router.held & {7,8}):
            self.arm_token = secrets.token_hex(16)
        return self.arm_token

    def hardware_target(self, choice, arm):
        token = self.hardware_arm()
        target = self.target()
        if token and token == arm and self.valid(target, choice):
            return ReviewPress(target, choice, token, self.controller.debug._physical_epoch)
        return None

    def decide(self, target, choice, *, source='desktop', input_guard=None):
        def guard():
            return self.valid(target, choice) and (input_guard is None or input_guard())
        if not guard():
            return False
        runtime = target.runtime
        changed = (runtime.real.decide(choice, target.run_id, target.request.request_id,
                    source=source, guard=guard) if runtime.mode == 'real'
                   else runtime.session.decide(choice, target.run_id, target.request.request_id))
        if changed:
            self.invalidate(hide=True)
            self.controller.debug._cue_event('declined' if choice == 'decline' else 'accepted')
            self.controller.debug._schedule_auto()
        return changed

    def close(self):
        self.invalidate(hide=True)
        if self.dialog:
            self.dialog.windows.close()


class ReviewDialog(QDialog):
    def __init__(self, authority):
        super().__init__(authority.controller.workspace)
        from desktop.workspace import label
        from desktop.workspace_theme import STYLE, readable_font
        self.authority = authority
        self.shown = None
        self.pressed = {}
        self.setWindowTitle('Keybow · Review request')
        self.setFont(readable_font())
        self.setStyleSheet(STYLE)
        self.resize(720, 490)
        layout = QVBoxLayout(self)
        self.heading = label('', 'brand')
        self.kind = label('', 'section')
        layout.addWidget(self.heading)
        layout.addWidget(self.kind)
        self.description = QPlainTextEdit()
        self.description.setReadOnly(True)
        self.description.setAccessibleName('Requested action or file diff')
        layout.addWidget(self.description, 1)
        self.command = QPlainTextEdit()
        self.command.setReadOnly(True)
        self.command.setMaximumHeight(85)
        self.command.setAccessibleName('Exact command preview')
        layout.addWidget(self.command)
        self.cwd = label('')
        self.cwd.setTextInteractionFlags(Qt.TextSelectableByMouse)
        self.reason = label('')
        self.help = label('Bring this review to the foreground and release held keys before approving.', 'muted')
        layout.addWidget(self.cwd)
        layout.addWidget(self.reason)
        layout.addWidget(self.help)
        actions = QHBoxLayout()
        self.buttons = {}
        for choice, text in (('once','Approve once'),('session','Approve for session'),('decline','Decline')):
            btn = QPushButton(text)
            btn.setAutoDefault(False)
            btn.setDefault(False)
            btn.pressed.connect(lambda ch=choice: self.pressed.__setitem__(ch, self.shown))
            btn.clicked.connect(lambda _checked=False,ch=choice: authority.decide(self.pressed.pop(ch,None),ch))
            actions.addWidget(btn)
            self.buttons[choice] = btn
        layout.addLayout(actions)
        self.windows = WindowsSession(self.winId())

    def render(self, target):
        self.shown = target
        chat = self.authority.controller.current_chat
        self.heading.setText('Review · ' + (chat['title'] if chat else 'Debug session'))
        self.kind.setText(target.request.kind)
        self.description.setPlainText(target.request.description)
        self.command.setPlainText(target.request.command)
        self.command.setVisible(bool(target.request.command))
        self.cwd.setText('Working directory: ' + target.request.cwd)
        self.reason.setText('Reason: ' + target.request.reason)
        self.update_buttons()

    def update_buttons(self):
        for choice, btn in getattr(self,'buttons',{}).items():
            btn.setEnabled(self.authority.valid(self.shown,choice))

    def paintEvent(self, event):
        super().paintEvent(event)
        target = self.shown
        if target is not None and self.authority.presented != target:
            QTimer.singleShot(0, self, lambda: self.authority.painted(target))

    def changeEvent(self, event):
        super().changeEvent(event)
        if hasattr(self,'authority') and event.type() in (QEvent.ActivationChange,QEvent.WindowStateChange):
            if not self.authority.visible():
                self.authority.invalidate()
            self.update_buttons()
            self.update()

    def hideEvent(self, event):
        super().hideEvent(event)
        if hasattr(self,'authority'):
            self.authority.invalidate()

    def nativeEvent(self, event_type, message):
        import sys
        if sys.platform == 'win32':
            from ctypes.wintypes import MSG
            from desktop.windows_session import WM_WTSSESSION_CHANGE, SESSION_LOCKED, SESSION_UNLOCKED
            native = MSG.from_address(int(message))
            if native.message == WM_WTSSESSION_CHANGE:
                if native.wParam in SESSION_LOCKED:
                    self.authority.controller.debug._set_session_locked(True)
                elif native.wParam in SESSION_UNLOCKED:
                    self.authority.controller.debug._set_session_locked(False)
        return super().nativeEvent(event_type, message)

    def closeEvent(self, event):
        self.authority.invalidate()
        super().closeEvent(event)
