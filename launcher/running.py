"""
"Is WAT Pro running?" — the launcher must not replace app/ while any
program process runs from it. Every program process listens on a local
socket with this name (src/core/single_instance.py, APP_RUNNING_NAME); the
name is the contract between the two programs.
"""

APP_RUNNING_NAME = "WATPro.App"
CONNECT_TIMEOUT_MS = 500


def is_program_running() -> bool:
    from PyQt6.QtNetwork import QLocalSocket
    sock = QLocalSocket()
    sock.connectToServer(APP_RUNNING_NAME)
    running = sock.waitForConnected(CONNECT_TIMEOUT_MS)
    if running:
        sock.disconnectFromServer()
    return running
