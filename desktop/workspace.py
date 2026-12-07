"""Workspace preview over the shared V1 session; durable chats follow in W2."""
from pathlib import Path
import sqlite3

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QCheckBox, QComboBox, QFileDialog, QFrame, QHBoxLayout, QInputDialog,
    QLabel, QLineEdit, QListWidget, QListWidgetItem, QMainWindow, QMessageBox,
    QPlainTextEdit, QPushButton, QVBoxLayout, QWidget,
)
from desktop.core import Phase
from desktop.workspace_theme import AeroBackground, SpringMark, STYLE, readable_font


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

        project_panel, project_layout = panel()
        project_layout.addWidget(label("CURRENT PROJECT", "section"))
        self.project = label("")
        self.project.setTextInteractionFlags(Qt.TextSelectableByMouse)
        project_layout.addWidget(self.project)
        self.status = label("", "status")
        project_layout.addWidget(self.status)
        project_layout.addWidget(label(
            "Choose a saved chat or create one. Approvals are reviewed in Debug Mode.", "muted"))
        layout.addWidget(project_panel)
        self.review_notice = label(
            "Approval pending for the Debug session. Open Debug Mode to review it.", "badge")
        layout.addWidget(self.review_notice)

        conversation_panel, conversation_layout = panel()
        conversation_layout.addWidget(label("YOUR REQUEST", "section"))
        self.prompt = QPlainTextEdit()
        self.prompt.setReadOnly(True)
        self.prompt.setFixedHeight(76)
        self.prompt.setAccessibleName("Current Debug session prompt")
        self.prompt.setPlaceholderText("Your next idea starts here. Open Debug Mode to begin.")
        conversation_layout.addWidget(self.prompt)
        self.prompt.textChanged.connect(self.save_draft)
        commands = QHBoxLayout()
        self.sandbox_picker = QComboBox()
        self.sandbox_picker.addItem("Read-only", "read-only")
        self.sandbox_picker.addItem("Workspace write", "workspace-write")
        commands.addWidget(self.sandbox_picker)
        self.send_button = QPushButton("Send")
        self.send_button.clicked.connect(self.send)
        commands.addWidget(self.send_button)
        self.stop_button = QPushButton("Stop turn")
        self.stop_button.clicked.connect(lambda: controller.debug.cancel_turn())
        commands.addWidget(self.stop_button)
        conversation_layout.addLayout(commands)
        conversation_layout.addWidget(label("RESPONSE", "section"))
        self.response = QPlainTextEdit()
        self.response.setReadOnly(True)
        self.response.setMinimumHeight(108)
        self.response.setAccessibleName("Current Debug session response")
        self.response.setPlaceholderText("Room for your next big idea. Responses appear here as your task runs.")
        conversation_layout.addWidget(self.response, 1)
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
            self.sandbox_picker.setCurrentIndex(0)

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

    def send(self):
        self.controller.submit_chat(self.prompt.toPlainText(), self.sandbox_picker.currentData())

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
            item.setToolTip(chat['directory'] + ' · ' + chat['backend'])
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
        for slot, identity in service.history.slots().items():
            title = service.history.chat(identity)['title'] if identity else 'Empty'
            short = title if len(title) <= 14 else title[:13] + '…'
            self.slot_buttons[slot].setText(f"{slot:02d} · {short}")
            self.slot_buttons[slot].setChecked(bool(identity and identity == service.chat_id))
            self.slot_buttons[slot].setToolTip(title)
            self.slot_buttons[slot].setEnabled(not service.busy)
        for widget in (self.new_chat_button, self.add_project_button, self.chat_list,
                       self.assign_button, self.pin_button, self.archive_button, self.delete_button):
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
        self.stop_button.setEnabled(service.busy)
        self.sandbox_picker.setEnabled(editable and not service.busy)
        notice = service.history_error or service.workspace_error
        if chat:
            notice = notice or chat['readonly_reason'] or ('Archived chat. Restore it to continue.' if chat['archived'] else '')
            notice = notice or ('Assign this chat to a slot to send requests.' if not assigned else '')
            notice = notice or (session.outcome if 'interrupted' in session.outcome.lower() else '')
        self.workspace_notice.setText(notice)
        self.workspace_notice.setVisible(bool(notice))
        self.status.setText(f"{chat['title'] if chat else 'Debug session'} · {backend} · {session.phase.value}")
        self.review_notice.setVisible(session.phase == Phase.APPROVAL)
        draft = chat['draft'] if chat else session.prompt
        output = session.output
        if chat:
            entries = service.history.turns(chat['id'])
            if entries and service._active_turn and service._active_turn[0] == chat['id']:
                entries[-1]['output'] = session.output
            output = '\n\n'.join(f"You\n{t['prompt']}\n\nAssistant\n{t['output']}\n\n[{t['state']}] {t['outcome']}" for t in entries)
        self._rendering = True
        for widget, text in ((self.prompt, draft), (self.response, output)):
            if widget.toPlainText() != text:
                widget.setPlainText(text)
                bar = widget.verticalScrollBar()
                bar.setValue(bar.maximum())
        self._rendering = False
        link = service.keybow_server
        pi = "connected" if link.connected else "listening" if link.running else "disabled"
        sandbox = service.real_backend.sandbox if service.mode == "real" else "simulation"
        self.connection.setText(
            f"Pi: {pi} · Policy: {sandbox} · Physical mapping: disabled in Workspace preview")

    def closeEvent(self, event):
        self.controller.window_close(self, event)
