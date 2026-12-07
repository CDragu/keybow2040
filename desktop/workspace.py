"""Workspace preview over the shared V1 session; durable chats follow in W2."""
from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QMainWindow, QPlainTextEdit, QPushButton,
    QVBoxLayout,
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
        self.setWindowTitle("Keybow Codex • Workspace")
        self.resize(1000, 800)
        self.setMinimumSize(760, 680)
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
        header.addWidget(self.debug_button)
        layout.addLayout(header)

        project_panel, project_layout = panel()
        project_layout.addWidget(label("CURRENT PROJECT", "section"))
        self.project = label("")
        self.project.setTextInteractionFlags(Qt.TextSelectableByMouse)
        project_layout.addWidget(self.project)
        self.status = label("", "status")
        project_layout.addWidget(self.status)
        project_layout.addWidget(label(
            "Follow your current session here. Open Debug Mode to send a request "
            "or review an approval.", "muted"))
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
        conversation_layout.addWidget(label("RESPONSE", "section"))
        self.response = QPlainTextEdit()
        self.response.setReadOnly(True)
        self.response.setMinimumHeight(108)
        self.response.setAccessibleName("Current Debug session response")
        self.response.setPlaceholderText("Room for your next big idea. Responses appear here as your task runs.")
        conversation_layout.addWidget(self.response, 1)
        layout.addWidget(conversation_panel, 1)
        self.connection = label("", "muted")
        layout.addWidget(self.connection)
        controller.changed.connect(self.render)
        self.render()

    def render(self):
        service = self.controller
        session = service.session
        backend = "Real Codex (local)" if service.mode == "real" else "Simulator (offline)"
        self.project.setText(session.project)
        self.status.setText(f"Debug session · {backend} · {session.phase.value}")
        self.review_notice.setVisible(session.phase == Phase.APPROVAL)
        for widget, text in ((self.prompt, session.prompt), (self.response, session.output)):
            if widget.toPlainText() != text:
                widget.setPlainText(text)
                bar = widget.verticalScrollBar()
                bar.setValue(bar.maximum())
        link = service.keybow_server
        pi = "connected" if link.connected else "listening" if link.running else "disabled"
        sandbox = service.real_backend.sandbox if service.mode == "real" else "simulation"
        self.connection.setText(
            f"Pi: {pi} · Policy: {sandbox} · Physical mapping: disabled in Workspace preview")

    def closeEvent(self, event):
        self.controller.window_close(self, event)
