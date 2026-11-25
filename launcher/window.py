"""Launcher window: one QWebEngineView with web/index.html, talking to
LauncherBackend through QWebChannel. Remembers size and zoom (Ctrl+wheel,
Ctrl +/-/0)."""

import os

from PyQt6.QtCore import QUrl
from PyQt6.QtGui import QIcon, QKeySequence, QShortcut
from PyQt6.QtWebChannel import QWebChannel
from PyQt6.QtWebEngineCore import QWebEnginePage
from PyQt6.QtWebEngineWidgets import QWebEngineView
from PyQt6.QtWidgets import QMainWindow

from src.core.config import ICON_PATH

from . import config as launcher_config
from .backend import LauncherBackend

WEB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")


class LauncherWindow(QMainWindow):
    def __init__(self, cfg=None):
        super().__init__()
        self.setWindowTitle("WAT Pro")
        self.setWindowIcon(QIcon(ICON_PATH))
        self.backend = LauncherBackend(window=self, cfg=cfg)
        geo = self.backend.cfg.get("window", {})
        self.resize(int(geo.get("width", 1100)), int(geo.get("height", 760)))

        self.view = QWebEngineView(self)
        self.channel = QWebChannel(self.view.page())
        self.channel.registerObject("backend", self.backend)
        self.view.page().setWebChannel(self.channel)
        self.view.page().setZoomFactor(float(geo.get("zoom", 1.0)))
        self.setCentralWidget(self.view)
        self.view.load(QUrl.fromLocalFile(os.path.join(WEB_DIR, "index.html")))

        for keys, step in (("Ctrl+=", 0.1), ("Ctrl++", 0.1), ("Ctrl+-", -0.1), ("Ctrl+0", None)):
            sc = QShortcut(QKeySequence(keys), self)
            sc.activated.connect(lambda s=step: self._zoom(s))

    def _zoom(self, step):
        page = self.view.page()
        page.setZoomFactor(1.0 if step is None else min(3.0, max(0.5, page.zoomFactor() + step)))

    def run_js(self, code, callback=None):
        if callback is None:
            self.view.page().runJavaScript(code)
        else:
            self.view.page().runJavaScript(code, callback)

    def closeEvent(self, event):
        cfg = self.backend.cfg
        cfg["window"] = {"width": self.width(), "height": self.height(),
                         "zoom": round(self.view.page().zoomFactor(), 2)}
        try:
            launcher_config.save(cfg)
        except OSError:
            pass
        super().closeEvent(event)
