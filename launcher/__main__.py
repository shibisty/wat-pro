"""python -m launcher  (or run_launcher.py / the packaged launcher.exe)"""

import sys


def main():
    # WebEngine must be imported before the QApplication exists
    from PyQt6.QtWebEngineWidgets import QWebEngineView  # noqa: F401
    from PyQt6.QtWidgets import QApplication
    from PyQt6.QtGui import QIcon
    from . import accessibility, config, theming
    from .paths import ICON_PATH
    from .window import LauncherWindow

    # accessibility: the scale must be set before the QApplication exists
    accessibility.set_current(config.load().get("accessibility"))
    accessibility.apply_environment()
    app = QApplication(sys.argv)
    accessibility.apply_palettes(theming.THEMES)
    accessibility.apply_app(app)
    app.setApplicationName("WAT Pro Launcher")
    app.setWindowIcon(QIcon(ICON_PATH))
    win = LauncherWindow()
    win.show()
    sys.exit(app.exec())


if __name__ == "__main__":
    main()
