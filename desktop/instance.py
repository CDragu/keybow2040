"""Per-user single-instance guard and local activation, before services start."""
import hashlib
from pathlib import Path

from PySide6.QtCore import QLockFile, QObject, Signal
from PySide6.QtNetwork import QLocalServer, QLocalSocket

from keybow_net.pairing import CONFIG_DIR


class DesktopInstance(QObject):
    activated = Signal()

    def __init__(self, directory=CONFIG_DIR):
        super().__init__()
        directory = Path(directory).resolve()
        directory.mkdir(parents=True, exist_ok=True)
        digest = hashlib.sha256(str(directory).encode("utf-8")).hexdigest()[:24]
        self.name = f"keybow-desktop-{digest}"
        self.lock = QLockFile(str(directory / "desktop.lock"))
        self.server = QLocalServer(self)
        self.server.setSocketOptions(QLocalServer.UserAccessOption)
        self.server.newConnection.connect(self._activate)
        self.primary = False

    def acquire(self):
        if not self.lock.tryLock(0):
            client = QLocalSocket()
            client.connectToServer(self.name)
            if not client.waitForConnected(1000):
                raise RuntimeError("Keybow is already starting or its instance lock is unavailable. Try again shortly.")
            client.disconnectFromServer()
            return False
        # Only the lock owner can remove a leftover socket from a crashed run.
        QLocalServer.removeServer(self.name)
        if not self.server.listen(self.name):
            self.lock.unlock()
            raise RuntimeError(f"Cannot start Keybow activation service: {self.server.errorString()}")
        self.primary = True
        return True

    def _activate(self):
        while self.server.hasPendingConnections():
            socket = self.server.nextPendingConnection()
            socket.close()
            socket.deleteLater()
            self.activated.emit()

    def close(self):
        if self.primary:
            self.server.close()
            self.lock.unlock()
            self.primary = False
