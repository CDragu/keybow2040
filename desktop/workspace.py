"""Durable Aero Workspace with scrolling conversation and bottom composer."""
from pathlib import Path
import sqlite3

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QFrame, QHBoxLayout, QInputDialog,
    QLabel, QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QMessageBox,
    QPlainTextEdit, QPushButton, QRadioButton, QButtonGroup, QVBoxLayout, QWidget,
)
from desktop.core import Phase
from desktop.workspace_theme import AeroBackground, SpringMark, STYLE, readable_font
from keybow_net.effects import workspace_frame, WORKSPACE_SLOT_KEYS
from desktop.chat_view import ChatView


def label(text, name=None):
    widget = QLabel(text)
    widget.setTextFormat(Qt.PlainText)
    widget.setWordWrap(True)
    if name:
        widget.setObjectName(name)
    return widget


def panel():
    frame = QFrame()
    frame.setObjectName("glass")
    layout = QVBoxLayout(frame)
    layout.setContentsMargins(20, 14, 20, 16)
    layout.setSpacing(10)
    return frame, layout


class WorkspaceWindow(QMainWindow):
    def __init__(self, controller):
        super().__init__()
        self.controller = controller
        self._sidebar_revision = None
        self._rendering = False
        self._pressed_message = None
        self.setWindowTitle("Keybow Codex • Workspace")
        self.resize(1280, 860)
        self.setMinimumSize(980, 720)
        self.setFont(readable_font())
        self.setStyleSheet(STYLE)
        root = AeroBackground()
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(28, 20, 28, 18)
        layout.setSpacing(12)
        header = QHBoxLayout()
        header.setSpacing(16)
        header.addWidget(SpringMark())
        title = QVBoxLayout()
        title.setSpacing(2)
        title.addWidget(label("KEYBOW / YOUR WORKSPACE", "eyebrow"))
        title.addWidget(label("A little space to bloom.", "brand"))
        header.addLayout(title, 1)
        self.debug_button = QPushButton("Open Debug Mode")
        self.debug_button.setCursor(Qt.PointingHandCursor)
        self.debug_button.clicked.connect(controller.show_debug)
        self.chats_button = QPushButton("Chats")
        self.chats_button.clicked.connect(lambda: self.sidebar.setVisible(not self.sidebar.isVisible()))
        header.addWidget(self.chats_button)
        self.quick_button = QPushButton('Quick Command')
        self.quick_button.clicked.connect(controller.show_quick_command)
        header.addWidget(self.quick_button)
        self.link_button = QPushButton('Enable Pi link')
        self.link_button.clicked.connect(controller.debug.toggle_pi_link)
        header.addWidget(self.link_button)
        header.addWidget(self.debug_button)
        layout.addLayout(header)
        body = QHBoxLayout()
        body.setSpacing(16)
        layout.addLayout(body, 1)
        self.sidebar, side = panel()
        self.sidebar.setFixedWidth(244)
        body.addWidget(self.sidebar)
        side.addWidget(label("PROJECTS & CHATS", "section"))
        self.project_picker = QComboBox()
        side.addWidget(self.project_picker)
        self.add_project_button = QPushButton("Add project…")
        self.add_project_button.clicked.connect(self.add_project)
        side.addWidget(self.add_project_button)
        self.backend_picker = QComboBox()
        self.backend_picker.addItem("Real Codex (local)", "real")
        self.backend_picker.addItem("Simulator (offline)", "simulator")
        side.addWidget(self.backend_picker)
        self.new_chat_button = QPushButton("New chat")
        self.new_chat_button.clicked.connect(self.new_chat)
        side.addWidget(self.new_chat_button)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search chats and messages")
        self.search.setAccessibleName("Search saved conversations")
        side.addWidget(self.search)
        self.archived = QCheckBox("Archived chats")
        side.addWidget(self.archived)
        self.chat_list = QListWidget()
        self.chat_list.setAccessibleName("Saved conversations")
        side.addWidget(self.chat_list, 1)
        self.chat_list.currentItemChanged.connect(self.select_chat)
        self.project_picker.currentIndexChanged.connect(self.refresh_sidebar)
        self.search.textChanged.connect(self.refresh_sidebar)
        self.archived.toggled.connect(self.refresh_sidebar)
        assign = QHBoxLayout()
        self.slot_picker = QComboBox()
        for n in range(1, 5):
            self.slot_picker.addItem(f"Slot {n:02d}", n)
        assign.addWidget(self.slot_picker)
        self.assign_button = QPushButton("Assign")
        self.assign_button.clicked.connect(self.assign_slot)
        assign.addWidget(self.assign_button)
        side.addLayout(assign)
        actions = QHBoxLayout()
        self.pin_button = QPushButton("Pin")
        self.pin_button.clicked.connect(lambda: self.change_metadata('pinned'))
        self.archive_button = QPushButton("Archive")
        self.archive_button.clicked.connect(lambda: self.change_metadata('archived'))
        actions.addWidget(self.pin_button)
        actions.addWidget(self.archive_button)
        side.addLayout(actions)
        self.export_button = QPushButton("Export Markdown…")
        self.export_button.clicked.connect(self.export_chat)
        side.addWidget(self.export_button)
        self.delete_button = QPushButton("Delete chat…")
        self.delete_button.clicked.connect(self.delete_chat)
        side.addWidget(self.delete_button)
        detail = QWidget()
        body.addWidget(detail, 1)
        layout = QVBoxLayout(detail)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        slots = QHBoxLayout()
        self.slot_buttons = {}
        for n in range(1, 5):
            btn = QPushButton(f"{n:02d} · Empty")
            btn.setCheckable(True)
            btn.clicked.connect(lambda _checked=False, slot=n: controller.select_slot(slot))
            self.slot_buttons[n] = btn
            slots.addWidget(btn)
        layout.addLayout(slots)
        self.music_status = label('', 'muted')
        layout.addWidget(self.music_status)
        self.voice_status = label('', 'muted')
        self.voice_settings = QPushButton('Voice settings…')
        self.voice_settings.clicked.connect(controller.dictation.open_settings)
        voice_row = QHBoxLayout()
        voice_row.addWidget(self.voice_settings)
        voice_row.addWidget(self.voice_status,1)
        layout.addLayout(voice_row)

        project_panel, project_layout = panel()
        project_layout.addWidget(label("CURRENT PROJECT", "section"))
        self.project = label("")
        self.project.setTextInteractionFlags(Qt.TextSelectableByMouse)
        project_layout.addWidget(self.project)
        self.status = label("", "status")
        project_layout.addWidget(self.status)
        self.review_button = QPushButton('Review selected request…')
        self.review_button.clicked.connect(lambda: controller.workspace_input.review.open())
        project_layout.addWidget(self.review_button)
        self.ack_result_button = QPushButton('Mark result read')
        self.ack_result_button.clicked.connect(controller.acknowledge_result)
        project_layout.addWidget(self.ack_result_button)
        project_layout.addWidget(label(
            "Choose a saved chat or create one. Open a pending request to review its exact action.", "muted"))
        layout.addWidget(project_panel)
        self.review_notice = label(
            "Approval pending for the Debug session. Open Debug Mode to review it.", "badge")
        layout.addWidget(self.review_notice)

        conversation_panel, conversation_layout = panel()
        conversation_header = QHBoxLayout()
        conversation_header.addWidget(label('CONVERSATION','section'),1)
        self.context_button = QPushButton('Context…')
        self.context_button.clicked.connect(controller.rich.open_context)
        self.activity_button = QPushButton('Activity & diff…')
        self.activity_button.clicked.connect(controller.rich.open_activity)
        conversation_header.addWidget(self.context_button)
        conversation_header.addWidget(self.activity_button)
        conversation_layout.addLayout(conversation_header)
        self.response = ChatView()
        self.response.setReadOnly(True)
        self.response.setMinimumHeight(108)
        self.response.setAccessibleName("Conversation history")
        self.response.setPlaceholderText("Your conversation will grow here.")
        conversation_layout.addWidget(self.response, 1)

        self.composer = QFrame()
        self.composer.setObjectName("composer")
        composer_layout = QVBoxLayout(self.composer)
        composer_layout.setContentsMargins(12, 8, 12, 10)
        composer_layout.setSpacing(6)
        self.prompt = QPlainTextEdit()
        self.prompt.setObjectName("composerInput")
        self.prompt.setReadOnly(True)
        self.prompt.setFixedHeight(76)
        self.prompt.setAccessibleName("Message draft")
        self.prompt.setPlaceholderText("Write your next request…")
        self.prompt.textChanged.connect(self.save_draft)
        composer_layout.addWidget(self.prompt)
        commands = QHBoxLayout()
        commands.setSpacing(12)
        self.read_only_radio = QRadioButton("Read-only")
        self.write_radio = QRadioButton("Workspace write")
        self.read_only_radio.setToolTip("Read project files without granting workspace writes.")
        self.write_radio.setToolTip("Allow sandboxed project edits; some edits may occur without a separate approval.")
        self.policy_group = QButtonGroup(self)
        self.policy_group.addButton(self.read_only_radio)
        self.policy_group.addButton(self.write_radio)
        self.read_only_radio.setChecked(True)
        commands.addWidget(self.read_only_radio)
        commands.addWidget(self.write_radio)
        commands.addStretch(1)
        self.stop_button = QPushButton("Stop")
        self.stop_button.setAccessibleName("Stop current turn")
        controller.debug.bind_stop(self.stop_button)
        commands.addWidget(self.stop_button)
        self.send_button = QPushButton("Send")
        self.send_button.setObjectName("sendMessage")
        self.send_button.pressed.connect(self.capture_message)
        self.send_button.clicked.connect(self.send)
        commands.addWidget(self.send_button)
        composer_layout.addLayout(commands)
        conversation_layout.addWidget(self.composer)
        layout.addWidget(conversation_panel, 1)
        self.workspace_notice = label("", "badge")
        layout.addWidget(self.workspace_notice)
        self.connection = label("", "muted")
        layout.addWidget(self.connection)
        controller.changed.connect(self.render)
        self.render()

    def add_project(self):
        directory = QFileDialog.getExistingDirectory(self, "Add project folder")
        if directory:
            try:
                project = self.controller.history.project(directory)
                self.controller.history_revision += 1
                self.refresh_sidebar()
                self.project_picker.setCurrentIndex(self.project_picker.findData(project['id']))
            except (OSError, ValueError, sqlite3.Error) as exc:
                self.controller._workspace_failure(exc)

    def new_chat(self):
        identity = self.project_picker.currentData()
        if not identity:
            self.add_project()
            identity = self.project_picker.currentData()
        if not identity:
            return
        project = next(p for p in self.controller.history.projects() if p['id'] == identity)
        title, ok = QInputDialog.getText(self, "New chat", "Chat title")
        if ok and title.strip():
            self.controller.create_chat(project['directory'], title, self.backend_picker.currentData())

    def select_chat(self, current, previous):
        if current:
            self.controller.select_chat(current.data(Qt.UserRole))
            self.reset_sandbox()

    def assign_slot(self):
        service = self.controller
        slot = self.slot_picker.currentData()
        old = service.history.slots()[slot]
        replace = False
        if old and old != service.chat_id:
            replace = QMessageBox.question(self, "Reassign slot?", "Replace this slot's current chat?",
                                          QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes
            if not replace:
                return
        service.assign_slot(slot, replace=replace)

    def change_metadata(self, field):
        chat = self.controller.current_chat
        if not chat:
            return
        if field == 'archived' and not chat['archived']:
            if QMessageBox.question(self, "Archive chat?", "Archive this chat and clear its slot assignment?",
                                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
                return
        self.controller.update_current_chat(**{field: int(not chat[field])})

    def delete_chat(self):
        if self.controller.chat_id and QMessageBox.question(
                self, "Delete local chat?", "Delete local messages and drafts? This does not delete upstream Codex data.",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes:
            self.controller.delete_current_chat()

    def export_chat(self):
        if not self.controller.chat_id:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Export chat", "conversation.md", "Markdown (*.md)")
        if path:
            try:
                self.controller.flush_history()
                Path(path).write_text(self.controller.history.export_markdown(self.controller.chat_id), encoding='utf-8')
            except (OSError, sqlite3.Error) as exc:
                self.controller._workspace_failure(exc)

    def save_draft(self):
        if not self._rendering:
            self.controller.save_draft(self.prompt.toPlainText())

    def selected_sandbox(self):
        return 'workspace-write' if self.write_radio.isChecked() else 'read-only'

    def reset_sandbox(self):
        self.read_only_radio.setChecked(True)

    def message_target(self):
        return (self.controller.session.identity, self.prompt.toPlainText(), self.selected_sandbox(), self.controller.attachment_signature())

    def capture_message(self):
        self._pressed_message = self.message_target()

    def send(self):
        captured, self._pressed_message = self._pressed_message, None
        if captured is not None and captured != self.message_target():
            self.controller._workspace_failure('The chat or draft changed. Review it and press Send again.')
            return
        self.controller.submit_chat(self.prompt.toPlainText(), self.selected_sandbox(), self.controller.attachment_signature())

    def refresh_sidebar(self):
        service = self.controller
        project_id = self.project_picker.currentData()
        self.project_picker.blockSignals(True)
        self.project_picker.clear()
        self.project_picker.addItem("All projects", None)
        for project in service.history.projects():
            self.project_picker.addItem(project['title'], project['id'])
        self.project_picker.setCurrentIndex(max(0, self.project_picker.findData(project_id)))
        self.project_picker.blockSignals(False)
        self.chat_list.blockSignals(True)
        self.chat_list.clear()
        for chat in service.history.chats(self.search.text(), archived=self.archived.isChecked(),
                                          project_id=self.project_picker.currentData()):
            item = QListWidgetItem(('★ ' if chat['pinned'] else '') + chat['title'])
            item.setData(Qt.UserRole, chat['id'])
            item.setToolTip(chat['directory'] + ' · ' + chat['backend'] + ' · ' + service.chat_status(chat['id']))
            self.chat_list.addItem(item)
            if chat['id'] == service.chat_id:
                self.chat_list.setCurrentItem(item)
        self.chat_list.blockSignals(False)
        self._sidebar_revision = service.history_revision

    def render(self):
        service = self.controller
        session = service.session
        backend = "Real Codex (local)" if service.mode == "real" else "Simulator (offline)"
        if self._sidebar_revision != service.history_revision:
            self.refresh_sidebar()
        chat = service.current_chat
        self.project.setText(session.project)
        display = service.workspace_input.led_state()
        colors = workspace_frame(display, 0)
        for slot, identity in service.history.slots().items():
            title = service.history.chat(identity)['title'] if identity else 'Empty'
            short = title if len(title) <= 14 else title[:13] + '…'
            state = display['slots'][slot - 1]
            text = {'empty': 'Empty', 'idle': 'Idle', 'working': 'Working', 'approval': 'Needs review',
                    'completed': 'Completed · unread', 'failed': 'Error · unread'}[state]
            self.slot_buttons[slot].setText(f"{slot:02d} · {short}\n{text}" if identity else f"{slot:02d} · Empty")
            rgb = ','.join(str(v) for v in colors[WORKSPACE_SLOT_KEYS[slot - 1]])
            self.slot_buttons[slot].setStyleSheet(f'QPushButton {{ border-bottom: 4px solid rgb({rgb}); }}')
            self.slot_buttons[slot].setChecked(bool(identity and identity == service.chat_id))
            self.slot_buttons[slot].setToolTip(title + ' · ' + service.chat_status(identity))
            self.slot_buttons[slot].setEnabled(not service.history_error or identity in service.runtimes)
        self.chat_list.setEnabled(True)
        for widget in (self.new_chat_button, self.add_project_button):
            widget.setEnabled(not service.history_error)
        for widget in (self.assign_button, self.pin_button, self.archive_button, self.delete_button):
            widget.setEnabled(not service.busy and not service.history_error)
        self.assign_button.setEnabled(bool(chat) and not service.busy and not service.history_error)
        self.export_button.setEnabled(bool(chat))
        if chat:
            self.pin_button.setText('Unpin' if chat['pinned'] else 'Pin')
            self.archive_button.setText('Restore' if chat['archived'] else 'Archive')
        editable = bool(chat and not chat['archived'] and not chat['readonly_reason'] and not service.history_error)
        self.prompt.setReadOnly(not editable)
        self.prompt.setPlaceholderText('Write your next request…' if chat else 'Create or select a chat to begin.')
        assigned = bool(chat and chat['id'] in service.history.slots().values())
        self.send_button.setEnabled(editable and assigned and not service.busy and not service.debug._session_locked)
        if service.dictation.active:
            self.send_button.setEnabled(False)
        self.voice_status.setText(service.dictation.message)
        count = len(service.attachment_signature())
        self.context_button.setText(f'Context · {count}…' if count else 'Context…')
        self.context_button.setEnabled(editable and not service.busy and not service.dictation.active)
        self.activity_button.setEnabled(bool(chat))
        self.stop_button.setEnabled(service.busy)
        self.read_only_radio.setEnabled(editable and not service.busy)
        self.write_radio.setEnabled(editable and not service.busy)
        notice = service.history_error or service.workspace_error
        if chat:
            notice = notice or chat['readonly_reason'] or ('Archived chat. Restore it to continue.' if chat['archived'] else '')
            notice = notice or ('Assign this chat to a slot to send requests.' if not assigned else '')
            notice = notice or (session.outcome if 'interrupted' in session.outcome.lower() else '')
        self.workspace_notice.setText(notice)
        self.workspace_notice.setVisible(bool(notice))
        self.status.setText(f"{chat['title'] if chat else 'Debug session'} · {backend} · {session.phase.value} · {service.active_count}/4 active · {service.pending_count} review(s)")
        self.link_button.setText('Disable Pi link' if service.keybow_server.running else 'Enable Pi link')
        self.review_button.setVisible(session.phase == Phase.APPROVAL)
        self.ack_result_button.setVisible(bool(chat) and service.slot_led_status(service.chat_id) in ('completed', 'failed'))
        self.ack_result_button.setEnabled(not service.busy and not service.history_error)
        self.music_status.setText(
            ('♫ Music held · 9 Previous · 10 Play/pause · 11 Next · 6 Vol− · 4 Vol+ · 5 Mute · 0 Open Spotify · '
             if display['music'] else 'LEDs: blue working · amber review · green unread · red error · ')
            + service.workspace_input.media_status)
        self.review_notice.setVisible(bool(service.pending_count))
        self.review_notice.setText(
            'Approval pending for this chat. Open Review selected request before deciding.' if session.phase == Phase.APPROVAL
            else f'{service.pending_count} other chat(s) need review. Select their slot, then open its review.')
        draft = chat['draft'] if chat else session.prompt
        entries = []
        if chat:
            entries = service.history.turns(chat['id'])
            if entries and service._active_turn and service._active_turn[0] == chat['id']:
                entries[-1]['output'] = session.output
            for turn in entries:
                turn['attachments'] = service.history.attachment_rows(chat['id'],turn['id'])
        switched_chat = getattr(self, '_rendered_chat_id', object()) != service.chat_id
        self._rendered_chat_id = service.chat_id
        self._rendering = True
        if self.prompt.toPlainText() != draft:
            self.prompt.setPlainText(draft)
        self.response.render_chat(entries,key=service.chat_id,fallback=session.output,switched=switched_chat)
        self._rendering = False
        link = service.keybow_server
        pi = "connected" if link.connected else "listening" if link.running else "disabled"
        sandbox = service.real_backend.sandbox if service.mode == "real" else "simulation"
        self.connection.setText(
            f"Pi: {pi} · Policy: {sandbox} · Keys: Workspace · " +
            ('Approve 7 / Decline 8 require a foreground review.' if 'approval_keys_v2' in service.workspace_input.capabilities
             else 'Fixed hardware approvals need the updated bridge; use the review buttons.') +
            ('' if 'workspace_leds_v2' in service.workspace_input.capabilities
             else ' Per-slot LEDs need the W5 bridge.'))

    def hideEvent(self, event):
        super().hideEvent(event)
        if hasattr(self.controller, 'workspace_input'):
            self.controller.workspace_input.review.invalidate(hide=True)

    def closeEvent(self, event):
        self.controller.window_close(self, event)
