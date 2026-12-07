"""
One process per project. A second start of the same project (double
click in the launcher, a shortcut) doesn't open a second window — it
tells the running one to come to the front and exits.

Implemented with a named local socket (QLocalServer = a named pipe on
Windows): if someone is listening on the project's name, we're second.
Other projects use other names, so several projects can be open at once.
"""

import re

from PyQt6.QtCore import QObject, pyqtSignal
from PyQt6.QtNetwork import QLocalServer, QLocalSocket

PREFIX = "WATPro.Project."
CONNECT_TIMEOUT_MS = 500


def server_name(project_id: str) -> str:
    return PREFIX + re.sub(r"[^A-Za-z0-9_.-]", "_", project_id or "default")


class SingleInstance(QObject):
    activationRequested = pyqtSignal()

    def __init__(self, project_id: str, parent=None):
        super().__init__(parent)
        self.name = server_name(project_id)
        self.server = None

    def notify_running_instance(self) -> bool:
        """True if another process already has this project open (and was asked
        to show itself)."""
        sock = QLocalSocket()
        sock.connectToServer(self.name)
        if not sock.waitForConnected(CONNECT_TIMEOUT_MS):
            return False
        sock.write(b"activate\n")
        sock.flush()
        sock.waitForBytesWritten(CONNECT_TIMEOUT_MS)
        sock.disconnectFromServer()
        return True

    def listen(self) -> bool:
        # a crashed process can leave a stale socket file on Unix; harmless on Windows
        QLocalServer.removeServer(self.name)
        self.server = QLocalServer(self)
        self.server.newConnection.connect(self._on_connection)
        return self.server.listen(self.name)

    def _on_connection(self):
        while self.server.hasPendingConnections():
            conn = self.server.nextPendingConnection()
            conn.readyRead.connect(lambda c=conn: self._on_ready(c))
            if conn.bytesAvailable():  # arrived with the connection: no readyRead for it
                self._on_ready(conn)

    def _on_ready(self, conn):
        if b"activate" in bytes(conn.readAll()):
            self.activationRequested.emit()
        conn.disconnectFromServer()


def bring_to_front(window):
    if window.isMinimized():
        window.showNormal()
    window.show()
    window.raise_()
    window.activateWindow()


# ---------------- "the program is running" marker ----------------
# The launcher must not replace app/ while any program process runs from it.
# Every program process listens on this name (several can on Windows, where
# it's a named pipe; elsewhere the first one wins — good enough as a hint,
# the swap itself also fails while app/ is in use on Windows).
APP_RUNNING_NAME = "WATPro.App"


def announce_program_running(parent=None):
    server = QLocalServer(parent)
    server.setSocketOptions(QLocalServer.SocketOption.WorldAccessOption)
    if not server.listen(APP_RUNNING_NAME):
        sock = QLocalSocket()
        sock.connectToServer(APP_RUNNING_NAME)
        if not sock.waitForConnected(200):
            QLocalServer.removeServer(APP_RUNNING_NAME)  # stale socket after a crash
            server.listen(APP_RUNNING_NAME)
    return server


def is_program_running() -> bool:
    sock = QLocalSocket()
    sock.connectToServer(APP_RUNNING_NAME)
    running = sock.waitForConnected(CONNECT_TIMEOUT_MS)
    if running:
        sock.disconnectFromServer()
    return running
