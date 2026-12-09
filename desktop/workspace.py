"""Durable Aero Workspace with scrolling conversation and bottom composer."""
from pathlib import Path
import sqlite3

from PySide6.QtCore import QEvent, Qt
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QFileDialog, QFrame, QHBoxLayout, QInputDialog,
    QLabel, QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QMenu, QMessageBox,
    QPlainTextEdit, QPushButton, QRadioButton, QButtonGroup, QSizePolicy, QToolButton, QVBoxLayout,
)
from desktop.core import Phase
from desktop.workspace_theme import AeroBackground, STYLE, readable_font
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
        self._manager_revision = None
        self._rendering = False
        self._pressed_message = None
        self._voice_target = None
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
        self.project = label("", "brand")
        self.project.setWordWrap(False)
        self.project.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        header.addWidget(self.project, 1)
        self.debug_button = QPushButton("Open Debug Mode")
        self.debug_button.setCursor(Qt.PointingHandCursor)
        self.debug_button.clicked.connect(controller.show_debug)
        self.chats_button = QPushButton("Projects && Chats…")
        self.chats_button.clicked.connect(lambda: self.open_projects())
        header.addWidget(self.chats_button)
        self.voice_settings = QPushButton('Voice settings…')
        self.voice_settings.clicked.connect(controller.dictation.open_settings)
        header.addWidget(self.voice_settings)
        self.quick_button = QPushButton('Quick Command')
        self.quick_button.clicked.connect(controller.show_quick_command)
        header.addWidget(self.quick_button)
        self.link_button = QPushButton('Enable Pi link')
        self.link_button.clicked.connect(controller.debug.toggle_pi_link)
        header.addWidget(self.link_button)
        header.addWidget(self.debug_button)
        layout.addLayout(header)
        self.build_projects_window()
        slots = QHBoxLayout()
        self.slot_buttons = {}
        for n in range(1, 5):
            btn = QPushButton(f"{n:02d} · Empty")
            btn.setCheckable(True)
            btn.clicked.connect(lambda _checked=False, slot=n: self.select_workspace_slot(slot))
            self.slot_buttons[n] = btn
            slots.addWidget(btn, 1)
        layout.addLayout(slots)
        self.music_status = label('', 'muted')
        layout.addWidget(self.music_status)

        chat_status = QHBoxLayout()
        self.status = label("", "muted")
        chat_status.addWidget(self.status, 1)
        self.review_button = QPushButton('Review selected request…')
        self.review_button.clicked.connect(lambda: controller.workspace_input.review.open())
        chat_status.addWidget(self.review_button)
        self.ack_result_button = QPushButton('Mark result read')
        self.ack_result_button.clicked.connect(controller.acknowledge_result)
        chat_status.addWidget(self.ack_result_button)
        layout.addLayout(chat_status)
        self.review_notice = label(
            "Approval pending for the Debug session. Open Debug Mode to review it.", "badge")
        layout.addWidget(self.review_notice)

        conversation_panel, conversation_layout = panel()
        conversation_header = QHBoxLayout()
        conversation_header.addWidget(label('CONVERSATION','section'),1)
        self.context_button = QPushButton('Context…')
        self.context_button.clicked.connect(controller.rich.open_context)
        self.activity_button = QPushButton('Activity && diff…')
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
        self.mic_button = QPushButton('🎙')
        self.mic_button.setAccessibleName('Hold microphone to dictate')
        self.mic_button.setToolTip('Hold to dictate. Release to add speech to the draft.')
        self.mic_button.installEventFilter(self)
        self.mic_button.pressed.connect(self.start_voice)
        self.mic_button.released.connect(self.stop_voice)
        commands.addWidget(self.mic_button)
        commands.addWidget(self.stop_button)
        self.send_button = QPushButton("Send")
        self.send_button.setObjectName("sendMessage")
        self.send_button.pressed.connect(self.capture_message)
        self.send_button.clicked.connect(self.send)
        commands.addWidget(self.send_button)
        composer_layout.addLayout(commands)
        self.voice_status = label('', 'muted')
        composer_layout.addWidget(self.voice_status)
        conversation_layout.addWidget(self.composer)
        layout.addWidget(conversation_panel, 1)
        self.workspace_notice = label("", "badge")
        layout.addWidget(self.workspace_notice)
        self.connection = label("", "muted")
        layout.addWidget(self.connection)
        controller.changed.connect(self.render)
        self.render()

    def build_projects_window(self):
        self.projects_window = QDialog(self)
        self.projects_window.setWindowTitle("Projects & Chats")
        self.projects_window.resize(600, 500)
        side = QVBoxLayout(self.projects_window)
        side.setContentsMargins(20, 16, 20, 16)
        side.setSpacing(10)
        self.project_picker = QComboBox()
        projects = QHBoxLayout()
        self.project_picker.setAccessibleName("Project filter")
        projects.addWidget(self.project_picker, 1)
        self.add_project_button = QPushButton("Add project…")
        self.add_project_button.clicked.connect(self.add_project)
        projects.addWidget(self.add_project_button)
        side.addLayout(projects)
        self.project_path = QLineEdit()
        self.project_path.setReadOnly(True)
        self.project_path.setAccessibleName("Project folder path")
        side.addWidget(self.project_path)
        create = QHBoxLayout()
        self.backend_picker = QComboBox()
        self.backend_picker.addItem("Real Codex (local)", "real")
        self.backend_picker.addItem("Simulator (offline)", "simulator")
        self.backend_picker.setAccessibleName("New chat backend")
        create.addWidget(self.backend_picker, 1)
        self.new_chat_button = QPushButton("New chat")
        self.new_chat_button.clicked.connect(self.new_chat)
        create.addWidget(self.new_chat_button)
        side.addLayout(create)
        self.search = QLineEdit()
        self.search.setPlaceholderText("Search chats and messages")
        self.search.setAccessibleName("Search saved conversations")
        side.addWidget(self.search)
        self.archived = QCheckBox("Archived chats")
        side.addWidget(self.archived)
        self.chat_list = QListWidget()
        self.chat_list.setAccessibleName("Saved conversations")
        side.addWidget(self.chat_list, 1)
        self.chat_list.currentItemChanged.connect(self.render_manager_actions)
        self.chat_list.itemActivated.connect(self.open_saved_chat)
        self.project_picker.currentIndexChanged.connect(self.refresh_manager)
        self.search.textChanged.connect(self.refresh_manager)
        self.archived.toggled.connect(self.refresh_manager)
        assign = QHBoxLayout()
        self.slot_picker = QComboBox()
        for n in range(1, 5):
            self.slot_picker.addItem(f"Slot {n:02d}", n)
        assign.addWidget(self.slot_picker)
        self.assign_button = QPushButton("Assign to Slot")
        self.assign_button.clicked.connect(self.assign_slot)
        assign.addWidget(self.assign_button)
        assign.addStretch(1)
        self.open_chat_button = QPushButton("Open Chat")
        self.open_chat_button.clicked.connect(self.open_saved_chat)
        assign.addWidget(self.open_chat_button)
        side.addLayout(assign)
        self.chat_actions = QToolButton()
        self.chat_actions.setText("⋯")
        self.chat_actions.setAccessibleName("More chat actions")
        self.chat_actions.setPopupMode(QToolButton.InstantPopup)
        menu = QMenu(self.chat_actions)
        self.pin_action = menu.addAction("Pin", lambda: self.change_metadata('pinned'))
        self.archive_action = menu.addAction("Archive", lambda: self.change_metadata('archived'))
        self.export_action = menu.addAction("Export Markdown…", self.export_chat)
        self.delete_action = menu.addAction("Delete chat…", self.delete_chat)
        self.chat_actions.setMenu(menu)
        assign.addWidget(self.chat_actions)
        self.manager_notice = label("", "badge")
        side.addWidget(self.manager_notice)
        for button in self.projects_window.findChildren(QPushButton):
            button.setAutoDefault(False)

    def select_workspace_slot(self, slot):
        self.controller.select_slot(slot)
        if not self.controller.history.slots()[slot]:
            self.open_projects(slot)

    def open_projects(self, slot=None):
        service = self.controller
        if not self.projects_window.isVisible():
            chat = service.current_chat
            self.search.blockSignals(True)
            self.archived.blockSignals(True)
            self.search.clear()
            self.archived.setChecked(bool(chat and chat['archived']))
            self.search.blockSignals(False)
            self.archived.blockSignals(False)
            self.refresh_manager(selected_id=service.chat_id, reset_project=True)
        self.slot_picker.setCurrentIndex((slot or service.selected_slot) - 1)
        self.projects_window.show()
        self.projects_window.raise_()
        self.projects_window.activateWindow()
        (self.chat_list if slot else self.search).setFocus()

    def manager_chat_id(self):
        item = self.chat_list.currentItem()
        return item.data(Qt.UserRole) if item else None

    def open_saved_chat(self):
        identity = self.manager_chat_id()
        if identity and self.controller.select_chat(identity):
            self.projects_window.accept()
            self.response.setFocus()

    def add_project(self):
        directory = QFileDialog.getExistingDirectory(self.projects_window, "Add project folder")
        if directory:
            try:
                project = self.controller.history.project(directory)
                self.controller.history_revision += 1
                self.refresh_manager()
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
        title, ok = QInputDialog.getText(self.projects_window, "New chat", "Chat title")
        if ok and title.strip():
            identity = self.controller.create_chat(project['directory'], title, self.backend_picker.currentData())
            if identity:
                self.archived.setChecked(False)
                self.search.clear()
                self.refresh_manager(selected_id=identity)

    def assign_slot(self):
        service = self.controller
        identity = self.manager_chat_id()
        if not identity:
            return
        slot = self.slot_picker.currentData()
        old = service.history.slots()[slot]
        if old and old != identity:
            title = service.history.chat(old)['title']
            answer = QMessageBox.question(
                self.projects_window, "Reassign slot?",
                f'Replace “{title}” in slot {slot:02d}? It will still be available in chat history.',
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if answer != QMessageBox.Yes or service.history.slots()[slot] != old:
                return
        if service.select_chat(identity) and service.assign_slot(slot, replace=bool(old)):
            self.projects_window.accept()
            self.response.setFocus()

    def change_metadata(self, field):
        identity = self.manager_chat_id()
        if not identity:
            return
        chat = self.controller.history.chat(identity)
        if field == 'archived' and not chat['archived']:
            if QMessageBox.question(self.projects_window, "Archive chat?", "Archive this chat and clear its slot assignment?",
                                    QMessageBox.Yes | QMessageBox.No, QMessageBox.No) != QMessageBox.Yes:
                return
        if self.controller.select_chat(identity):
            self.controller.update_current_chat(**{field: int(not chat[field])})

    def delete_chat(self):
        identity = self.manager_chat_id()
        if identity and QMessageBox.question(
                self.projects_window, "Delete local chat?", "Delete local messages and drafts? This does not delete upstream Codex data.",
                QMessageBox.Yes | QMessageBox.No, QMessageBox.No) == QMessageBox.Yes:
            if self.controller.select_chat(identity):
                self.controller.delete_current_chat()

    def export_chat(self):
        identity = self.manager_chat_id()
        if not identity:
            return
        path, _ = QFileDialog.getSaveFileName(self.projects_window, "Export chat", "conversation.md", "Markdown (*.md)")
        if path:
            try:
                self.controller.flush_history()
                Path(path).write_text(self.controller.history.export_markdown(identity), encoding='utf-8')
            except (OSError, sqlite3.Error) as exc:
                self.controller._workspace_failure(exc)

    def start_voice(self):
        self._voice_target = self.controller.dictation.start(
            self.controller.current_runtime, source='workspace')

    def stop_voice(self):
        target, self._voice_target = self._voice_target, None
        self.controller.dictation.stop(target)

    def eventFilter(self, watched, event):
        if (watched is self.mic_button
                and event.type() in (QEvent.FocusOut, QEvent.Hide, QEvent.UngrabMouse)):
            self.cancel_held_voice()
        return super().eventFilter(watched, event)

    def cancel_held_voice(self):
        target, self._voice_target = self._voice_target, None
        if target is not None and self.controller.dictation.target is target:
            self.controller.dictation.cancel('Microphone control lost focus; recording discarded.')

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

    def refresh_manager(self, *, selected_id=None, reset_project=False):
        service = self.controller
        project_id = self.project_picker.currentData()
        if reset_project:
            chat = service.current_chat
            project_id = chat['project_id'] if chat else None
        else:
            selected_id = selected_id or self.manager_chat_id()
        projects = service.history.projects()
        self.project_picker.blockSignals(True)
        self.project_picker.clear()
        self.project_picker.addItem("All projects", None)
        for project in projects:
            self.project_picker.addItem(project['title'], project['id'])
        self.project_picker.setCurrentIndex(max(0, self.project_picker.findData(project_id)))
        self.project_picker.blockSignals(False)
        path = next((p['directory'] for p in projects if p['id'] == project_id), '')
        self.project_path.setText(path)
        self.project_path.setVisible(bool(path))
        self.chat_list.blockSignals(True)
        self.chat_list.clear()
        for chat in service.history.chats(self.search.text(), archived=self.archived.isChecked(),
                                          project_id=self.project_picker.currentData()):
            item = QListWidgetItem(('★ ' if chat['pinned'] else '') + chat['title'])
            item.setData(Qt.UserRole, chat['id'])
            item.setToolTip(chat['directory'] + ' · ' + chat['backend'] + ' · ' + service.chat_status(chat['id']))
            self.chat_list.addItem(item)
            if chat['id'] == selected_id:
                self.chat_list.setCurrentItem(item)
        self.chat_list.blockSignals(False)
        self._manager_revision = service.history_revision
        self.render_manager_actions()

    def render_manager_actions(self):
        service = self.controller
        identity = self.manager_chat_id()
        chat = service.history.chat(identity) if identity else None
        editable = bool(chat and not service.history_error and not service.runtime_busy(identity))
        self.open_chat_button.setEnabled(bool(chat))
        self.assign_button.setEnabled(editable and not chat['archived'])
        self.chat_actions.setEnabled(bool(chat))
        self.pin_action.setEnabled(editable)
        self.archive_action.setEnabled(editable)
        self.delete_action.setEnabled(editable)
        self.export_action.setEnabled(bool(chat))
        self.pin_action.setText('Unpin' if chat and chat['pinned'] else 'Pin')
        self.archive_action.setText('Restore' if chat and chat['archived'] else 'Archive')
        for widget in (self.new_chat_button, self.add_project_button):
            widget.setEnabled(not service.history_error)
        notice = service.history_error or service.workspace_error
        self.manager_notice.setText(notice)
        self.manager_notice.setVisible(bool(notice))

    def render(self):
        service = self.controller
        session = service.session
        backend = "Real Codex (local)" if service.mode == "real" else "Simulator (offline)"
        if self.projects_window.isVisible():
            if self._manager_revision != service.history_revision:
                self.refresh_manager()
            else:
                self.render_manager_actions()
        chat = service.current_chat
        name = Path(chat['directory']).name if chat else ''
        self.project.setText(name or (chat['directory'] if chat else 'Keybow Workspace'))
        self.project.setToolTip(name)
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
        editable = bool(chat and not chat['archived'] and not chat['readonly_reason'] and not service.history_error)
        self.prompt.setReadOnly(not editable)
        self.prompt.setPlaceholderText('Write your next request…' if chat else 'Create or select a chat to begin.')
        assigned = bool(chat and chat['id'] in service.history.slots().values())
        voice = service.dictation
        can_send = editable and assigned and not service.busy and not service.debug._session_locked
        self.send_button.setEnabled(can_send and not voice.active)
        self.mic_button.setVisible(voice.enabled)
        # Keep the button enabled during this gesture so Qt delivers its release.
        inline_recording = (voice.target and voice.target.source == 'workspace'
                            and voice.state in ('preparing', 'recording'))
        self.mic_button.setEnabled(bool(inline_recording or (can_send and not voice.active
                                      and service.history.slots()[service.selected_slot] == service.chat_id)))
        self.voice_settings.setEnabled(not voice.active)
        self.voice_status.setText(voice.message)
        self.voice_status.setVisible(voice.enabled and voice.state != 'idle')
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
        status = f"{chat['title'] if chat else 'Debug session'} · {backend}"
        if not assigned:
            status += f" · {session.phase.value}"
        self.status.setText(status)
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
        if voice.unsaved_workspace_draft and voice.unsaved_workspace_draft[0] == service.chat_id:
            draft = voice.unsaved_workspace_draft[1]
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
        self.cancel_held_voice()
        self.projects_window.hide()
        super().hideEvent(event)
        if hasattr(self.controller, 'workspace_input'):
            self.controller.workspace_input.review.invalidate(hide=True)

    def closeEvent(self, event):
        self.controller.window_close(self, event)
