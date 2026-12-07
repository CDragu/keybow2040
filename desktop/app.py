"""Keybow Codex desktop: offline simulator or real local Codex App Server.

Run from repository root: python -m desktop
"""
from ipaddress import IPv4Address
import queue
import secrets
import sys
import time
from pathlib import Path

from PySide6.QtCore import QEvent, QTimer, QUrl, Qt
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QFileDialog, QFrame,
    QGridLayout, QHBoxLayout, QInputDialog, QLabel, QListWidget, QMainWindow,
    QMessageBox, QPlainTextEdit, QPushButton, QVBoxLayout,
    QScrollArea, QWidget,
)

from desktop.audit import ApprovalAudit
from desktop.codex_cli import find_codex, start_login
from desktop.settings import SETTINGS_FILE, pair_device
from desktop.application import ApplicationController
from desktop.instance import DesktopInstance
from desktop.windows_session import (
    SESSION_LOCKED, SESSION_UNLOCKED, WM_WTSSESSION_CHANGE, WindowsSession,
)
from desktop.core import KEY_LABELS, TERMINAL, Phase
from desktop.simulator import SCENARIOS
from desktop.spotify import SPOTIFY_KEYS, windows_control
from keybow_net.pairing import CONFIG_DIR


APPROVAL_KEYS = {0: "once", 1: "session", 2: "decline"}

STYLE = """
QWidget { background: #0B1220; color: #E7EFFA; font-family: 'Segoe UI', Arial; font-size: 13px; }
QFrame#card { background: #151F31; border: 1px solid #2B3B53; border-radius: 12px; }
QLabel#brand { font-size: 23px; font-weight: 750; letter-spacing: 1px; }
QLabel#section { font-size: 15px; font-weight: 650; }
QLabel#muted { color: #96A8C1; }
QLabel#status { color: #B3DAFF; font-size: 16px; font-weight: 650; }
QLabel#badge { color: #E6BD69; background: #3B3021; border-radius: 6px; padding: 6px 10px; }
QPlainTextEdit, QListWidget, QComboBox {
    background: #0C1627; border: 1px solid #344660; border-radius: 8px;
    padding: 8px; selection-background-color: #245B76;
}
QPlainTextEdit:focus, QComboBox:focus { border-color: #43BCD2; }
QPushButton {
    background: #263952; border: 1px solid #3C5472;
    border-radius: 8px; padding: 9px 13px; font-weight: 600;
}
QPushButton:hover { background: #355376; }
QPushButton:disabled { color: #657B97; background: #1A283B; border-color: #26384E; }
QPushButton#primary { background: #087D9C; color: white; border-color: #0E9CBA; }
QPushButton#primary:hover { background: #0A99B9; }
QPushButton#danger { background: #542735; color: #FFDCE1; border-color: #88414D; }
QPushButton#danger:hover { background: #71303F; }
QCheckBox { spacing: 7px; color: #B8C9DE; }
QScrollBar:vertical { width: 10px; background: #0C1627; }
QScrollBar::handle:vertical { background: #39516C; border-radius: 5px; }
"""


def card():
    panel = QFrame()
    panel.setObjectName("card")
    layout = QVBoxLayout(panel)
    layout.setContentsMargins(19, 17, 19, 17)
    layout.setSpacing(12)
    return panel, layout


def label(text, object_name=None):
    item = QLabel(text)
    item.setTextFormat(Qt.PlainText)
    if object_name:
        item.setObjectName(object_name)
    item.setWordWrap(True)
    return item


def button(text, style=None):
    item = QPushButton(text)
    if style:
        item.setObjectName(style)
    item.setCursor(Qt.PointingHandCursor)
    return item


class MainWindow(QMainWindow):
    def __init__(self, *, audit=None, settings_file=None, spotify=None, controller=None):
        super().__init__()
        self._window_session = None
        self._session_locked = False
        self.controller = controller if controller is not None else ApplicationController(
            audit=audit, settings_file=settings_file, spotify=spotify)
        self._approval_paint_pending = None
        self._pressed_approvals = {}
        self._pressed_stops = {}
        self._pressed_submission = None
        self.settings = self.controller.settings
        self._settings_file = self.controller.settings_file
        self._physical_epoch = 0
        self._physical_snapshot = False
        self._physical_held = set()
        self._pending_physical = None
        self._ambiguous_chord = False
        self._virtual_held = set()
        self._physical_arm = None
        self._physical_arm_identity = None
        self._cue = None
        self._cue_id = 0
        self._last_link_error = ""
        self._shown_key = None
        self._last_history_count = 0
        self.setWindowTitle("Keybow Codex • Simulator / Real Codex")
        self.setMinimumSize(1000, 670)
        self.resize(1240, 810)
        self.setStyleSheet(STYLE)
        self._build()
        self._make_menu()
        self._window_session = WindowsSession(self.winId())
        if sys.platform == "win32" and not self._window_session.registered:
            self.session._emit("Windows session monitoring unavailable. Approval controls are disabled.")
        if self.controller.settings_error:
            self.session._emit(self.controller.settings_error)
        self.render()
        self.controller.attach_debug(self)

    # Compatibility properties preserve the original Debug test/UI contracts.
    @property
    def session(self):
        return self.controller.session

    @property
    def backend(self):
        return self.controller.backend

    @property
    def real_backend(self):
        return self.controller.real_backend

    @property
    def spotify(self):
        return self.controller.spotify

    @property
    def lights(self):
        return self.controller.lights

    @property
    def keybow_server(self):
        return self.controller.keybow_server

    @keybow_server.setter
    def keybow_server(self, value):
        self.controller.keybow_server = value

    @property
    def mode(self):
        return self.controller.mode

    @mode.setter
    def mode(self, value):
        self.controller.mode = value

    def _build(self):
        root = QWidget()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.NoFrame)
        scroll.setWidget(root)
        self.setCentralWidget(scroll)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(22, 20, 22, 20)
        outer.setSpacing(16)

        header = QHBoxLayout()
        brand = QVBoxLayout()
        brand.addWidget(label("KEYBOW  /  CODEX", "brand"))
        brand.addWidget(label("Windows companion • local Codex or offline simulator", "muted"))
        header.addLayout(brand, 1)
        self.mode_badge = label("SIMULATOR — NO COMMANDS RUN", "badge")
        header.addWidget(self.mode_badge)
        outer.addLayout(header)

        project_card, project_row = card()
        project_row.addWidget(label("ACTIVE PROJECT", "section"))
        picker = QHBoxLayout()
        self.project_label = label("", "muted")
        self.project_label.setTextInteractionFlags(Qt.TextSelectableByMouse)
        picker.addWidget(self.project_label, 1)
        self.pick_project = button("Choose folder…")
        self.pick_project.clicked.connect(self.choose_project)
        picker.addWidget(self.pick_project)
        project_row.addLayout(picker)
        outer.addWidget(project_card)

        body = QHBoxLayout()
        body.setSpacing(16)
        outer.addLayout(body, 1)

        left = QVBoxLayout()
        left.setSpacing(16)
        body.addLayout(left, 3)
        right = QVBoxLayout()
        right.setSpacing(16)
        body.addLayout(right, 2)

        prompt_card, prompt_layout = card()
        prompt_layout.addWidget(label("TASK PROMPT", "section"))
        self.prompt_edit = QPlainTextEdit()
        self.prompt_edit.setPlaceholderText(
            "Describe a task. Real Codex can read and potentially modify your selected project."
        )
        if self.mode == "simulator":
            self.prompt_edit.setPlainText("Refactor the parser and run the unit tests")
        self.prompt_edit.setMaximumHeight(112)
        prompt_layout.addWidget(self.prompt_edit)
        mode_line = QHBoxLayout()
        mode_line.addWidget(label("Backend", "muted"))
        self.mode_picker = QComboBox()
        self.mode_picker.addItem("Simulator (offline)", userData="simulator")
        self.mode_picker.addItem("Real Codex (local)", userData="real")
        self.mode_picker.setCurrentIndex(self.mode_picker.findData(self.mode))
        mode_line.addWidget(self.mode_picker, 1)
        self.sandbox_picker = QComboBox()
        self.sandbox_picker.addItem("Read-only (recommended)", userData="read-only")
        self.sandbox_picker.addItem("Workspace write", userData="workspace-write")
        mode_line.addWidget(self.sandbox_picker, 1)
        prompt_layout.addLayout(mode_line)
        scenario_line = QHBoxLayout()
        scenario_line.addWidget(label("Scenario", "muted"))
        self.scenario_picker = QComboBox()
        for key, name in SCENARIOS.items():
            self.scenario_picker.addItem(name, userData=key)
        scenario_line.addWidget(self.scenario_picker, 1)
        self.auto_play = QCheckBox("Auto-advance")
        self.auto_play.setChecked(True)
        scenario_line.addWidget(self.auto_play)
        prompt_layout.addLayout(scenario_line)
        action_line = QHBoxLayout()
        self.send_button = button("▶  Simulate turn", "primary")
        self.send_button.pressed.connect(self._capture_submission)
        self.send_button.clicked.connect(self.send_prompt)
        self.cancel_button = button("Stop turn", "danger")
        self.bind_stop(self.cancel_button)
        self.step_button = button("Next simulated event")
        self.step_button.clicked.connect(self.advance)
        action_line.addWidget(self.send_button)
        action_line.addWidget(self.cancel_button)
        action_line.addWidget(self.step_button)
        prompt_layout.addLayout(action_line)
        left.addWidget(prompt_card)

        status_card, status_layout = card()
        status_layout.addWidget(label("SESSION", "section"))
        self.status_label = label("", "status")
        status_layout.addWidget(self.status_label)
        self.status_detail = label("", "muted")
        status_layout.addWidget(self.status_detail)
        self.ack_button = button("Acknowledge and reset")
        self.ack_button.clicked.connect(self.acknowledge)
        status_layout.addWidget(self.ack_button)
        left.addWidget(status_card)

        reply_card, reply_layout = card()
        reply_layout.addWidget(label("CODEX RESPONSE", "section"))
        self.reply_view = QPlainTextEdit()
        self.reply_view.setReadOnly(True)
        self.reply_view.setPlaceholderText("Codex response text appears here. In simulator mode no real response is generated.")
        self.reply_view.setMinimumHeight(105)
        self.reply_view.setMaximumHeight(190)
        reply_layout.addWidget(self.reply_view)
        left.addWidget(reply_card)

        self.approval_card, approval_layout = card()
        self.approval_card.installEventFilter(self)
        approval_layout.addWidget(label("⚠  APPROVAL REQUIRED", "section"))
        self.approval_kind = label("")
        approval_layout.addWidget(self.approval_kind)
        self.approval_description = QPlainTextEdit()
        self.approval_description.setReadOnly(True)
        self.approval_description.setFixedHeight(92)
        approval_layout.addWidget(self.approval_description)
        self.approval_command = QPlainTextEdit()
        self.approval_command.setReadOnly(True)
        self.approval_command.setFixedHeight(58)
        self.approval_command.setAccessibleName("Command preview")
        approval_layout.addWidget(self.approval_command)
        self.approval_cwd = label("", "muted")
        self.approval_cwd.setTextInteractionFlags(Qt.TextSelectableByMouse)
        approval_layout.addWidget(self.approval_cwd)
        self.approval_reason = label("", "muted")
        approval_layout.addWidget(self.approval_reason)
        choices = QHBoxLayout()
        self.once_button = button("Approve once", "primary")
        self._bind_decision(self.once_button, "once")
        self.session_button = button("Approve for session")
        self._bind_decision(self.session_button, "session")
        self.decline_button = button("Decline", "danger")
        self._bind_decision(self.decline_button, "decline")
        for item in (self.once_button, self.session_button, self.decline_button):
            choices.addWidget(item)
        approval_layout.addLayout(choices)
        left.insertWidget(0, self.approval_card)
        self.approval_card.hide()

        log_card, log_layout = card()
        log_layout.addWidget(label("ACTIVITY LOG", "section"))
        self.history = QListWidget()
        self.history.setMinimumHeight(120)
        log_layout.addWidget(self.history)
        left.addWidget(log_card, 1)

        device_card, device_layout = card()
        device_layout.addWidget(label("VIRTUAL KEYBOW", "section"))
        device_layout.addWidget(
            label("12-key Pi Zero layout • click the simulated physical keys", "muted"))
        keys = QGridLayout()
        keys.setSpacing(9)
        self.virtual_buttons = {}
        arrangement = ((9, 10, 11), (6, 7, 8), (3, 4, 5), (0, 1, 2))
        for row, indices in enumerate(arrangement):
            for col, index in enumerate(indices):
                key_name = KEY_LABELS.get(index, "Reserved")
                key = QPushButton(f"●  {index:02d}\n{key_name}")
                key.setMinimumHeight(82)
                key.setToolTip(f"Virtual Keybow key {index}: {key_name}")
                if index in APPROVAL_KEYS:
                    self._bind_decision(key, APPROVAL_KEYS[index], "virtual key")
                else:
                    key.clicked.connect(lambda _checked=False, n=index: self.press_virtual(n))
                key.pressed.connect(lambda n=index: self._virtual_edge(n, True))
                key.released.connect(lambda n=index: self._virtual_edge(n, False))
                keys.addWidget(key, row, col)
                self.virtual_buttons[index] = key
        device_layout.addLayout(keys)
        self.device_status = label("Virtual device: ready • no Pi connected", "muted")
        device_layout.addWidget(self.device_status)
        self.link_button = button("Enable physical Pi link")
        self.link_button.setToolTip("Set up a Pi from the Settings menu before enabling the link.")
        self.link_button.clicked.connect(self.toggle_pi_link)
        device_layout.addWidget(self.link_button)
        right.addWidget(device_card)

        spotify_card, spotify_layout = card()
        spotify_layout.addWidget(label("SPOTIFY", "section"))
        spotify_layout.addWidget(label(
            "Keys 5–7: previous / play-pause / next\n"
            "Keys 8–10: volume − / volume + / mute\n"
            "Key 11: open Spotify", "muted"))
        self.spotify_status = label(
            "Live controls in both Codex modes, including while Keybow is in the background."
            if self.spotify.supported else "Spotify controls require Windows.", "muted")
        spotify_layout.addWidget(self.spotify_status)
        right.addWidget(spotify_card)

        guide_card, guide_layout = card()
        guide_layout.addWidget(label("HOW TO TEST", "section"))
        self.guide_text = label("", "muted")
        guide_layout.addWidget(self.guide_text)
        right.addWidget(guide_card)
        right.addStretch(1)
        self.mode_picker.currentIndexChanged.connect(self.on_mode_changed)
        self.prompt_edit.textChanged.connect(self.render)
        self.prompt_edit.textChanged.connect(lambda: self.controller.save_draft(self.prompt_edit.toPlainText()))

    def on_mode_changed(self):
        if self.controller.chat_id:
            self.mode_picker.blockSignals(True)
            self.mode_picker.setCurrentIndex(self.mode_picker.findData(self.mode))
            self.mode_picker.blockSignals(False)
            return
        if self.session.phase != Phase.IDLE:
            return
        next_mode = self.mode_picker.currentData()
        if self.mode != next_mode and next_mode != "real":
            self.real_backend.close()
        self.mode = next_mode
        self.settings.backend = next_mode
        self._save_settings()
        self.render()

    def _make_menu(self):
        view = self.menuBar().addMenu("View")
        view.addAction("Open Workspace", self.controller.show_workspace)
        view.addAction('Quick Command', self.controller.show_quick_command)
        self.statusBar().showMessage("Debug Mode · Legacy physical mapping (0–4 Codex, 5–11 Spotify)")
        settings = self.menuBar().addMenu("Settings")
        self._cli_action = settings.addAction("Choose Codex CLI…", self._choose_codex)
        if sys.platform == "win32":
            settings.addAction("Sign in to Codex…", self._login)
        settings.addAction("Set up Pi pairing…", self._pair_pi)
        settings.addAction("Open data folder", self._open_data_folder)
        settings.addAction('Quick Command settings…', lambda: self.controller.quick.open_settings())
        settings.addAction('Voice settings…', lambda: self.controller.dictation.open_settings())
        help_menu = self.menuBar().addMenu("Help")
        help_menu.addAction("Install and troubleshoot", lambda: QDesktopServices.openUrl(
            QUrl("https://github.com/CDragu/keybow2040/blob/main/desktop/README.md")))

    def _save_settings(self):
        if self._settings_file is not None:
            try:
                self.settings.save(self._settings_file)
            except OSError as exc:
                self.session._emit(f"Could not save desktop preferences: {exc}")

    def _configure_codex(self):
        path = self.settings.codex_path
        self.controller.configure_codex([path, "app-server"] if path else None)

    def _choose_codex(self):
        path, _ = QFileDialog.getOpenFileName(
            self, "Choose Codex CLI", self.settings.codex_path,
            "Codex executable or npm launcher (*.exe *.cmd)" if sys.platform == "win32" else "")
        if path:
            self.real_backend.close()
            self.settings.codex_path = path
            self._configure_codex()
            self._save_settings()

    def _login(self):
        binary = self.settings.codex_path or find_codex()
        if not binary:
            QMessageBox.information(
                self, "Codex CLI", "Install Codex CLI, then use Settings → Sign in to Codex."
                "\n\nSee Help → Install and troubleshoot.")
            return
        try:
            start_login(binary)
        except OSError as exc:
            QMessageBox.warning(self, "Codex sign-in", str(exc))

    def _pair_pi(self):
        if self.keybow_server.running:
            QMessageBox.information(self, "Keybow pairing", "Disable the Pi link before pairing.")
            return
        ip, ok = QInputDialog.getText(self, "Keybow pairing", "Windows private LAN IPv4 address")
        if not ok:
            return
        try:
            address = IPv4Address(ip.strip())
            if (address.is_unspecified or address.is_loopback or address.is_multicast
                    or address.is_reserved or address.is_link_local):
                raise ValueError("Enter the IPv4 address of your Windows LAN adapter.")
        except ValueError as exc:
            QMessageBox.warning(self, "Keybow pairing", str(exc))
            return
        port, ok = QInputDialog.getInt(self, "Keybow pairing", "TCP port", 8765, 1, 65535)
        if not ok:
            return
        filename, _ = QFileDialog.getSaveFileName(
            self, "Save the Pi pairing file", str(CONFIG_DIR / "pi-pairing.json"),
            "JSON files (*.json)")
        if not filename:
            return
        try:
            path = pair_device(str(address), filename, port, self.keybow_server.config)
        except (OSError, ValueError) as exc:
            QMessageBox.warning(self, "Keybow pairing", str(exc))
            return
        QMessageBox.information(
            self, "Keybow pairing",
            f"Transfer {path} securely to ~/.keybow2040/pi.json on the Pi, then delete "
            "the export from Windows. Start the Pi bridge and enable the Pi link. "
            "See Help for the Windows Firewall rule.")

    def _open_data_folder(self):
        try:
            CONFIG_DIR.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            QMessageBox.warning(self, "Keybow data folder", str(exc))
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(CONFIG_DIR)))

    def _show_from_tray(self):
        self.controller.show_debug()

    def choose_project(self):
        directory = QFileDialog.getExistingDirectory(
            self, "Select project folder", self.session.project)
        if self.controller.chat_id:
            self.controller._workspace_failure("Create a new chat to use a different project.")
            return
        if directory and self.session.set_project(directory):
            self.settings.project = directory
            self._save_settings()

    def _submission(self):
        return (self.session.identity, self.prompt_edit.toPlainText(), self.sandbox_picker.currentData(),
                self.mode, self.session.project)

    def _capture_submission(self):
        self._pressed_submission = self._submission()

    def send_prompt(self):
        captured, self._pressed_submission = self._pressed_submission, None
        if captured is not None and captured != self._submission():
            self.controller._workspace_failure('The chat or request changed. Review it and press Send again.')
            return
        if self.controller.chat_id:
            self.controller.submit_chat(self.prompt_edit.toPlainText(), self.sandbox_picker.currentData())
            return
        if self.controller.any_busy:
            self.controller._workspace_failure("Finish or stop active chats before starting an unsaved Debug session.")
            return
        if self.mode == "real":
            self.real_backend.start(self.prompt_edit.toPlainText(),
                                    self.sandbox_picker.currentData())
        elif self.backend.start(self.prompt_edit.toPlainText(),
                                self.scenario_picker.currentData()):
            self._schedule_auto()

    def _schedule_auto(self):
        if (self.mode != "simulator" or not self.auto_play.isChecked()
                or self.session.phase != Phase.WORKING):
            return
        runtime = self.controller.current_runtime
        run_id = runtime.session.run_id
        QTimer.singleShot(850, lambda: self._auto_advance(runtime, run_id))

    def _auto_advance(self, runtime, run_id):
        if (not self.controller.closed and runtime in self.controller.all_runtimes()
                and runtime.session.run_id == run_id and runtime.session.phase == Phase.WORKING):
            runtime.simulator.advance()

    def advance(self):
        if self.mode == "simulator":
            self.backend.advance()

    def _current_token(self):
        return self._shown_key

    def _bind_decision(self, widget, choice, source="desktop"):
        widget.pressed.connect(lambda: self._pressed_approvals.__setitem__(
            widget, self._current_token()))
        widget.clicked.connect(lambda: self.approve(
            choice, self._pressed_approvals.pop(widget, None), source))

    def _review_visible(self):
        return (self.controller.interface == "debug" and not self._session_locked
                and self.isVisible() and not self.isMinimized()
                and self.isActiveWindow() and self.approval_card.isVisible()
                and not self.approval_card.visibleRegion().isEmpty()
                and self._window_session is not None and self._window_session.is_foreground())

    def _mark_painted(self, key):
        if self._approval_paint_pending == key:
            self._approval_paint_pending = None
        if (key == self._shown_key and self.session.presented != key
                and self._review_visible()):
            self.session.mark_presented(*key)

    def eventFilter(self, watched, event):
        if watched is getattr(self, "approval_card", None) and event.type() == QEvent.Paint:
            key = self._shown_key
            if key and self.session.presented != key and self._approval_paint_pending != key:
                self._approval_paint_pending = key
                QTimer.singleShot(0, self, lambda: self._mark_painted(key))
        return super().eventFilter(watched, event)

    def changeEvent(self, event):
        super().changeEvent(event)
        if hasattr(self, "approval_card") and event.type() in (
                QEvent.ActivationChange, QEvent.WindowStateChange):
            if not self._review_visible():
                self._forget_presentation()
            self.approval_card.update()

    def hideEvent(self, event):
        super().hideEvent(event)
        if hasattr(self, "approval_card"):
            self._forget_presentation()

    def _forget_presentation(self):
        self._pressed_approvals.clear()
        self.session.presented = None
        self._pending_physical = None
        self._sync_link()

    def nativeEvent(self, event_type, message):
        if sys.platform == "win32":
            from ctypes.wintypes import MSG
            native = MSG.from_address(int(message))
            if native.message == WM_WTSSESSION_CHANGE and hasattr(self, "approval_card"):
                if native.wParam in SESSION_LOCKED:
                    self._set_session_locked(True)
                elif native.wParam in SESSION_UNLOCKED:
                    self._set_session_locked(False)
        return super().nativeEvent(event_type, message)

    def _set_session_locked(self, locked):
        self._session_locked = locked
        if locked:
            self._forget_presentation()
        self.controller.set_session_locked(locked)
        self.approval_card.update()
        self.render()

    def approve(self, choice, token, source="desktop", input_guard=None):
        def still_visible():
            return (token == self._shown_key and self._review_visible()
                    and (input_guard is None or input_guard()))

        if not token or not still_visible():
            return
        changed = (self.real_backend.decide(choice, *token, source=source, guard=still_visible)
                   if self.mode == "real" else self.session.decide(choice, *token))
        if changed:
            self._cue_event("declined" if choice == "decline" else "accepted")
            self._schedule_auto()

    def press_virtual(self, index, source="virtual key"):
        if self.controller.interface != "debug" or self.controller.closed:
            return
        if index in SPOTIFY_KEYS:
            if not self._session_locked and self.spotify.submit(index):
                self.spotify_status.setText(f"Sending: {SPOTIFY_KEYS[index][1]}…")
        elif index in APPROVAL_KEYS:
            self.approve(APPROVAL_KEYS[index], self._current_token(), source)
        elif index == 3:
            self.cancel_turn(source)
        elif index == 4:
            self.acknowledge()

    def bind_stop(self, widget):
        widget.pressed.connect(lambda: self._pressed_stops.__setitem__(
            widget, self.controller.capture_turn_target()))
        widget.clicked.connect(lambda: self.controller.cancel_target(
            self._pressed_stops.pop(widget, None)))

    def cancel_turn(self, source="desktop"):
        return self.controller.cancel_target(self.controller.capture_turn_target(), source)

    def acknowledge(self):
        if self.controller.chat_id:
            self.controller.acknowledge_result()
        else:
            self.session.acknowledge()

    def render(self):
        phase = self.session.phase
        saved_chat = self.controller.current_chat
        chat_editable = (not saved_chat or not (saved_chat['archived'] or
                         saved_chat['readonly_reason'] or self.controller.history_error))
        chat_assigned = (not saved_chat or saved_chat['id'] in self.controller.history.slots().values())
        self.project_label.setText(self.session.project)
        self.status_label.setText(phase.value)
        detail = self.session.outcome or (
            (f"Codex turn #{self.session.run_id} running locally." if self.mode == "real"
             else f"Simulated turn #{self.session.run_id} — no real Codex process.")
            if phase != Phase.IDLE else "Select a project and submit a prompt.")
        self.mode_badge.setText(
            "REAL CODEX — LOCAL PROJECT ACCESS" if self.mode == "real"
            else "SIMULATOR — NO COMMANDS RUN")
        self.send_button.setText(
            "▶  Send to Codex" if self.mode == "real" else "▶  Simulate turn")
        self.mode_picker.setEnabled(phase == Phase.IDLE and not self.controller.chat_id)
        if hasattr(self, "_cli_action"):
            self._cli_action.setEnabled(not self.controller.any_busy)
        self.scenario_picker.setEnabled(self.mode == "simulator" and phase == Phase.IDLE)
        self.auto_play.setEnabled(self.mode == "simulator")
        self.sandbox_picker.setEnabled(self.mode == "real" and phase == Phase.IDLE)
        self.step_button.setVisible(self.mode == "simulator")
        self.guide_text.setText(
            "Real mode runs the installed Codex CLI against the selected folder. "
            "Read-only is the safest starting point. Workspace-write can edit files "
            "within your project under Codex sandbox and approval rules. "
            "Review every approval before clicking a virtual key. "
            "Stop sends a turn interruption."
            if self.mode == "real" else
            "1. Choose a scenario and simulate a turn.\n\n"
            "2. When approval appears, inspect command, folder and reason.\n\n"
            "3. Use the virtual red keys or the approval buttons.\n\n"
            "4. Test decline, cancel, failure and two approvals.\n\n"
            "5. Acknowledge the result to start again.")
        if self.reply_view.toPlainText() != self.session.output:
            self.reply_view.setPlainText(self.session.output)
            sb = self.reply_view.verticalScrollBar()
            sb.setValue(sb.maximum())
        self.status_detail.setText(detail)
        self.pick_project.setEnabled(phase == Phase.IDLE and not self.controller.chat_id)
        self.prompt_edit.setEnabled(phase == Phase.IDLE and chat_editable)
        self.send_button.setEnabled(phase == Phase.IDLE and chat_editable and chat_assigned and
                                    bool(self.prompt_edit.toPlainText().strip()))
        self.cancel_button.setEnabled(phase in (Phase.WORKING, Phase.APPROVAL))
        self.step_button.setEnabled(self.mode == "simulator" and phase == Phase.WORKING)
        self.ack_button.setEnabled(phase in TERMINAL)

        request = self.session.request if phase == Phase.APPROVAL else None
        self.approval_card.setVisible(request is not None)
        if request:
            key = (self.session.run_id, request.request_id)
            self.approval_kind.setText(f"{request.kind}    ·    ID: {request.request_id}")
            if self.approval_description.toPlainText() != request.description:
                self.approval_description.setPlainText(request.description)
            command_preview = f"Command: {request.command}" if request.command else ""
            if self.approval_command.toPlainText() != command_preview:
                self.approval_command.setPlainText(command_preview)
            self.approval_command.setVisible(bool(request.command))
            self.approval_cwd.setText(f"Working directory: {request.cwd}")
            self.approval_reason.setText(f"Reason: {request.reason}")
            if self._shown_key != key:
                self._shown_key = key
                self._pressed_approvals.clear()
                self.approval_card.update()
            actionable = self.session.presented == key and self._review_visible()
            self.once_button.setEnabled(actionable and "once" in request.allowed)
            self.session_button.setEnabled(actionable and "session" in request.allowed)
            self.decline_button.setEnabled(actionable and "decline" in request.allowed)
        else:
            self._shown_key = None
            self._pressed_approvals.clear()

        for i, key in self.virtual_buttons.items():
            if i in (0, 1, 2):
                names = {0: "once", 1: "session", 2: "decline"}
                enabled = bool(
                    request and actionable
                    and names[i] in request.allowed
                )
            elif i == 3:
                enabled = phase in (Phase.WORKING, Phase.APPROVAL)
            elif i == 4:
                enabled = phase in TERMINAL
            elif i in SPOTIFY_KEYS:
                enabled = self.spotify.supported and not self._session_locked
            else:
                enabled = False
            key.setEnabled(enabled)

        if self._last_history_count > len(self.session.history):
            self.history.clear()
            self._last_history_count = 0
        for message in self.session.history[self._last_history_count:]:
            self.history.addItem(message)
        self._last_history_count = len(self.session.history)
        self.history.scrollToBottom()
        self._sync_link()
        self.paint_leds()


    # The network worker never touches Qt or Codex. All authenticated key
    # events are dispatched here on the main/UI thread.
    def _phase_name(self):
        return {
            Phase.IDLE: "idle", Phase.WORKING: "working",
            Phase.APPROVAL: "approval", Phase.COMPLETED: "completed",
            Phase.FAILED: "failed", Phase.CANCELLED: "cancelled",
        }[self.session.phase]

    def _cue_event(self, cue):
        self._cue = cue
        self._cue_id += 1
        self.lights.trigger(cue, time.monotonic())
        self._sync_link()

    def _update_visual_holds(self):
        now = time.monotonic()
        both = self._physical_held | self._virtual_held
        for index in range(12):
            self.lights.key(index, index in both, now)

    def _virtual_edge(self, index, pressed):
        if pressed:
            self._virtual_held.add(index)
        else:
            self._virtual_held.discard(index)
        self._update_visual_holds()

    def toggle_pi_link(self):
        if self.keybow_server.running:
            self.keybow_server.close()
            self.controller.workspace_input.capabilities = frozenset()
            self.controller.workspace_input.reset(hide_review=True)
            self._physical_epoch = 0
            self._physical_snapshot = False
            self._physical_held.clear()
            self._pending_physical = None
            self._ambiguous_chord = False
            self._physical_arm = None
            self._physical_arm_identity = None
            self._update_visual_holds()
            self.render()
            return
        try:
            self.keybow_server.start()
        except (OSError, ValueError, FileNotFoundError) as exc:
            QMessageBox.warning(
                self, "Keybow Pi pairing",
                f"Cannot start Pi link: {exc}\n\n"
                "Use Settings → Set up Pi pairing. See Help for setup and troubleshooting.")
            return
        self._last_link_error = ""
        self.render()

    def _poll_link(self):
        for message in self.spotify.poll():
            self.spotify_status.setText(message)
            self.controller.workspace_input.media_status = message
        for _ in range(256):
            try:
                event = self.keybow_server.events.get_nowait()
            except queue.Empty:
                break
            kind = event[0]
            if kind == "connected" and self.keybow_server.running:
                self._physical_epoch = event[1]
                self._physical_snapshot = False
                self._physical_held.clear()
                self._pending_physical = None
                self._ambiguous_chord = False
                self._physical_arm = None
                self._physical_arm_identity = None
                self._update_visual_holds()
                self.controller.workspace_input.capabilities = frozenset()
                self.controller.workspace_input.reset(self._physical_held)
                self._cue_event("connected")
            elif kind == "disconnected" and event[1] == self._physical_epoch:
                self._physical_epoch = 0
                self._physical_snapshot = False
                self._physical_held.clear()
                self._pending_physical = None
                self._ambiguous_chord = False
                self._physical_arm = None
                self._physical_arm_identity = None
                self._update_visual_holds()
                self.controller.workspace_input.capabilities = frozenset()
                self.controller.workspace_input.reset(self._physical_held)
            elif kind == "error":
                self._last_link_error = event[1]
            elif kind == "snapshot" and event[1] == self._physical_epoch:
                self._physical_held = set(event[2])
                self._physical_snapshot = True
                self.controller.workspace_input.capabilities = frozenset(event[3]) if len(event) > 3 else frozenset()
                self.controller.workspace_input.reset(self._physical_held)
                self._pending_physical = None
                self._update_visual_holds()
            elif kind == "key" and self._physical_snapshot and event[1] == self._physical_epoch:
                _, _, index, pressed, arm, *received = event
                fresh = not received or time.monotonic() - received[0] <= 0.75
                if (index in self._physical_held) == pressed:
                    continue  # duplicate/repeated edge, never another decision
                if pressed:
                    self._physical_held.add(index)
                else:
                    self._physical_held.discard(index)
                self._update_visual_holds()
                if self.controller.interface == 'workspace':
                    self.controller.workspace_input.observe_context()
                    if not self.controller._routing_suspended and (received or not pressed):
                        self.controller.workspace_input.router.edge(index, pressed, arm, received[0] if received else None)
                    continue
                if not pressed:
                    self.controller._blocked_keys.discard(index)
                    if (index in (0, 1, 2) and self._ambiguous_chord
                            and not (self._physical_held & {0, 1, 2})):
                        self._ambiguous_chord = False
                    continue
                if not self.controller.physical_allowed(index, received):
                    continue
                if index in (0, 1, 2):
                    identity = self._physical_arm_identity
                    valid = (
                        fresh and self._live_pi() and identity is not None
                        and arm is not None and arm == self._physical_arm
                        and identity[:2] == self._shown_key
                        and identity[2] == self._physical_epoch
                        and self.session.presented == self._shown_key
                        and self._review_visible()
                    )
                    if (self._pending_physical is not None or
                            len(self._physical_held & {0, 1, 2}) > 1):
                        # Ambiguous chord: never let arrival order select the
                        # approval. Release all approval keys and try again.
                        self._pending_physical = None
                        self._ambiguous_chord = True
                    elif valid and not self._ambiguous_chord:
                        self._pending_physical = (
                            index, arm, identity, time.monotonic())
                elif index == 3 and fresh and self._live_pi() and not self._session_locked:
                    self._pending_physical = None  # cancel takes precedence
                    self.press_virtual(index, source="Pi")
                elif index == 4 and fresh and self._live_pi() and not self._session_locked:
                    self.press_virtual(index, source="Pi")
                elif index in SPOTIFY_KEYS and fresh and self._live_pi() and not self._session_locked:
                    self.press_virtual(index, source="Pi")
        if self.controller.interface == 'workspace':
            if self.keybow_server.events.empty():
                self.controller.workspace_input.tick()
            else:
                self.controller.workspace_input.reset(self._physical_held)
        if self.keybow_server.events.empty() and self.controller.interface == 'debug':
            self._commit_physical_pending()
        elif self._pending_physical is not None:
            self._pending_physical = None
        if self.controller.interface == "debug" and self._shown_key and self.session.presented and not self._review_visible():
            self._forget_presentation()
        self._sync_link()
        if hasattr(self, "device_status"):
            if not self.keybow_server.running:
                text = "Physical Pi: disabled • virtual keys work offline"
            elif self._physical_epoch:
                held = ", ".join(str(i) for i in sorted(self._physical_held)) or "none"
                text = f"Physical Pi: connected • held: {held}"
            else:
                text = "Physical Pi: listening for paired Pi"
                if self._last_link_error:
                    text += f" • {self._last_link_error[:90]}"
            self.device_status.setText(text)
            self.link_button.setText(
                "Disable physical Pi link" if self.keybow_server.running
                else "Enable physical Pi link")


    def _live_pi(self):
        return (self._physical_snapshot and self.keybow_server.connected
                and self.keybow_server.connection_epoch == self._physical_epoch)

    def _commit_physical_pending(self):
        candidate = self._pending_physical
        if candidate is None or time.monotonic() - candidate[3] < 0.09:
            return
        self._pending_physical = None
        index, arm, identity, started = candidate

        def still_armed():
            return (not self._ambiguous_chord and time.monotonic() - started <= 0.75
                    and self._live_pi() and self.keybow_server.events.empty()
                    and identity == self._physical_arm_identity and arm == self._physical_arm
                    and self.session.presented == self._shown_key
                    and len(self._physical_held & APPROVAL_KEYS.keys()) <= 1)

        self.approve(APPROVAL_KEYS[index], identity[:2], source="Pi", input_guard=still_armed)

    def _sync_link(self):
        if self.controller.interface == 'workspace' and hasattr(self.controller, 'workspace_input'):
            self._pending_physical = None
            self._physical_arm = self._physical_arm_identity = None
            self.controller.workspace_input.sync_link()
            return
        if not self.keybow_server.running:
            return
        # Hardware approval is only armed after a foreground review card is
        # both visible and marked presented. Blur/minimize/disconnect disarms.
        identity = None
        if (self._live_pi()
                and self.session.phase == Phase.APPROVAL
                and self._shown_key is not None
                and self.session.presented == self._shown_key
                and self._review_visible()):
            identity = (*self._shown_key, self._physical_epoch)
        if identity != self._physical_arm_identity:
            self._pending_physical = None
            self._ambiguous_chord = False
            self._physical_arm_identity = identity
            self._physical_arm = secrets.token_hex(16) if identity else None
        phase = self._phase_name()
        if phase == "approval" and self._physical_arm is None:
            phase = "working"
        self.keybow_server.publish(
            phase, arm=self._physical_arm,
            cue=self._cue, cue_id=self._cue_id)

    def paint_leds(self):
        now = time.monotonic()
        self.lights.set_phase(self._phase_name(), now)
        for index, color in enumerate(self.lights.frame(now)):
            rgb = "#{:02x}{:02x}{:02x}".format(*color)
            self.virtual_buttons[index].setStyleSheet(
                "QPushButton {"
                f"background-color: {rgb}; border: 1px solid #536781;"
                "border-radius: 11px; color: #FFFFFF; font-weight: 650;"
                "padding: 7px; text-align: center;"
                "}"
                "QPushButton:hover {border: 2px solid #D5F6FF;}"
                "QPushButton:disabled {color: #D4DFEF;}"
            )

    def closeEvent(self, event):
        self.controller.window_close(self, event)


def main():
    smoke_test = sys.argv[1:] == ["--smoke-test"]
    if smoke_test and sys.platform == 'win32':
        from desktop.dictation_backend import smoke_helper
        smoke_helper()  # compile/ABI check only; never creates a microphone
    if smoke_test and sys.platform == "win32":
        # Also check the frozen package's WinRT/COM imports; never send a control.
        from concurrent.futures import ThreadPoolExecutor
        with ThreadPoolExecutor(max_workers=1) as worker:
            worker.submit(windows_control, "check").result(timeout=8)
    app = QApplication(sys.argv[:1] if smoke_test else sys.argv)
    app.setApplicationName("Keybow Codex Desktop")
    instance = None
    if not smoke_test:
        try:
            instance = DesktopInstance()
            if not instance.acquire():
                return 0
        except (OSError, RuntimeError) as exc:
            QMessageBox.warning(None, "Keybow startup", str(exc))
            return 1
    window = MainWindow(
        audit=None if smoke_test else ApprovalAudit(),
        settings_file=None if smoke_test else SETTINGS_FILE)
    controller = window.controller
    controller.managed = True
    app.aboutToQuit.connect(controller.shutdown)
    controller.show_workspace()
    if not smoke_test:
        controller.quick.start_shortcut()
    if instance:
        instance.activated.connect(lambda: controller.show_debug()
                                   if controller.session.phase == Phase.APPROVAL
                                   else controller.show_workspace())
    if smoke_test:
        # Exercise both packaged views and shared lifecycle without external I/O.
        from desktop.quick_command import QuickDialog, QuickSettings
        # Construct frozen imports and the native handle without registering a
        # user's global shortcut, taking a microphone, or starting a real turn.
        controller.quick.ensure_dialog()
        controller.quick.settings_dialog = QuickSettings(controller.quick)
        # Rich views construct from an in-memory simulated chat; no file picker,
        # screenshot, upload, real backend, or microphone is invoked by smoke.
        controller.create_chat(Path.cwd(),'Installed rich composer smoke','simulator')
        controller.assign_slot(1)
        controller.rich.open_context().hide()
        controller.rich.open_activity().hide()
        controller.show_debug()
        controller.show_workspace()
        controller.backend.start('Offline installed-package review smoke', 'command')
        controller.backend.advance()
        controller.workspace_input.review.open()
        def finish_smoke():
            # A simulated pending review must not trigger the interactive
            # active-task quit confirmation during an unattended package check.
            controller.shutdown()
            app.quit()
        QTimer.singleShot(0, finish_smoke)
    try:
        return app.exec()
    finally:
        controller.shutdown()
        if instance:
            instance.close()


if __name__ == "__main__":
    raise SystemExit(main())
