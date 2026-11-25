"""python -m launcher  (or run_launcher.py / the packaged launcher.exe)"""

import sys


def main():
    # WebEngine must be imported before the QApplication exists
    from PyQt6.QtWebEngineWidgets import QWebEngineView  # noqa: F401
    from PyQt6.QtWidgets import QApplication
    from PyQt6.QtGui import QIcon
    from src.core.config import ICON_PATH
    from .window import LauncherWindow

    app = QApplication(sys.argv)
    app.setApplicationName("WAT Pro Launcher")
    app.setWindowIcon(QIcon(ICON_PATH))
    win = LauncherWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
