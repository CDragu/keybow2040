"""W1 workspace shell over the shared V1 session; durable chats follow in W2."""
from PySide6.QtWidgets import (
    QHBoxLayout, QMainWindow, QPlainTextEdit, QPushButton, QVBoxLayout, QWidget,
)
from desktop.core import Phase


class WorkspaceWindow(QMainWindow):
    def __init__(self, controller):
        super().__init__()
        # Import helpers lazily: app constructs the legacy view first.
        from desktop.app import STYLE, label
        self.controller = controller
        self.setWindowTitle("Keybow Codex • Workspace")
        self.resize(1000, 700)
        self.setStyleSheet(STYLE)
        root = QWidget()
        self.setCentralWidget(root)
        layout = QVBoxLayout(root)
        layout.setContentsMargins(24, 24, 24, 24)
        header = QHBoxLayout()
        header.addWidget(label("KEYBOW  /  WORKSPACE", "brand"), 1)
        self.debug_button = QPushButton("Open Debug Mode")
        self.debug_button.clicked.connect(controller.show_debug)
        header.addWidget(self.debug_button)
        layout.addLayout(header)
        self.project = label("")
        layout.addWidget(self.project)
        self.status = label("", "status")
        layout.addWidget(self.status)
        layout.addWidget(label(
            "W1 preview · The current Debug session is shown below. "
            "Use Debug Mode to send prompts, review approvals and control the Pi. "
            "Saved chats and four conversation slots follow in W2–W3.", "muted"))
        self.review_notice = label(
            "Approval pending for the Debug session. Open Debug Mode to review it.", "badge")
        layout.addWidget(self.review_notice)
        self.prompt = QPlainTextEdit()
        self.prompt.setReadOnly(True)
        self.prompt.setMaximumHeight(90)
        self.prompt.setAccessibleName("Current Debug session prompt")
        self.prompt.setPlaceholderText("No current task. Open Debug Mode to begin.")
        layout.addWidget(self.prompt)
        self.response = QPlainTextEdit()
        self.response.setReadOnly(True)
        self.response.setAccessibleName("Current Debug session response")
        layout.addWidget(self.response, 1)
        self.connection = label("", "muted")
        layout.addWidget(self.connection)
        controller.changed.connect(self.render)
        self.render()

    def render(self):
        service = self.controller
        session = service.session
        backend = "Real Codex (local)" if service.mode == "real" else "Simulator (offline)"
        self.project.setText(f"Project: {session.project}")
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
