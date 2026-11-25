"""
Launcher main window (Qt). The HTML part is ONLY the start page (a
placeholder for now; later — news / release notes from the update server).
Everything else is native: the bottom bar with versions, update status and
the buttons; projects and settings are Qt dialogs.
"""

import os
from string import Template

from PyQt6.QtCore import Qt, QUrl, QTimer
from PyQt6.QtGui import QIcon
from PyQt6.QtWebEngineWidgets import QWebEngineView
from PyQt6.QtWidgets import (
    QMainWindow, QWidget, QVBoxLayout, QHBoxLayout, QLabel, QPushButton, QFrame,
    QProgressBar, QApplication, QMessageBox,
)

from src.core.config import ICON_PATH
from src.core.theming import THEMES, build_stylesheet
from src.widgets.project_dialogs import ProjectPickerDialog

from . import config as launcher_config
from .controller import LauncherController
from .settings_dialog import SettingsDialog

WEB_DIR = os.path.join(os.path.dirname(os.path.abspath(__file__)), "web")
CLOSE_DELAY_MS = 300

LAUNCHER_QSS = """
QFrame#launcherBar {{ background: {surface}; border-top: 1px solid {border}; }}
QPushButton#startButton {{ font-size: 16px; font-weight: 600; padding: 10px 34px; min-height: 26px; }}
QLabel#mutedLabel, QLabel#projectItemMeta, QLabel#projectItemDescription {{ color: {text_secondary}; }}
QLabel#projectItemBadge {{ color: {primary}; }}
QLabel#dialogErrorLabel {{ color: {error}; }}
QLineEdit[invalid="true"], QComboBox[invalid="true"] {{ border: 1px solid {error}; }}
QLineEdit#commandPreview {{ font-family: Consolas, "Cascadia Mono", monospace; }}
QScrollArea#launchScroll, QWidget#launchOptionsInner {{ background: transparent; }}
QGroupBox {{ border: 1px solid {border}; border-radius: 10px; margin-top: 14px; padding: 14px 10px 8px 10px;
             background: {surface}; color: {text}; font-weight: 600; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 12px; padding: 0 4px; color: {text_secondary}; }}
QGroupBox QLabel, QGroupBox QCheckBox {{ font-weight: normal; }}
"""


class LauncherWindow(QMainWindow):
    def __init__(self, controller=None):
        super().__init__()
        self.c = controller or LauncherController()
        self.c.prepare_projects()
        self.setWindowIcon(QIcon(ICON_PATH))
        geo = self.c.cfg.get("window", {})
        self.resize(int(geo.get("width", 1000)), int(geo.get("height", 680)))

        central = QWidget()
        layout = QVBoxLayout(central)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(0)
        self.setCentralWidget(central)

        self.view = QWebEngineView()
        self.view.setContextMenuPolicy(Qt.ContextMenuPolicy.NoContextMenu)
        layout.addWidget(self.view, stretch=1)

        bar = QFrame()
        bar.setObjectName("launcherBar")
        bar_layout = QHBoxLayout(bar)
        bar_layout.setContentsMargins(20, 12, 20, 12)
        bar_layout.setSpacing(12)
        info = QVBoxLayout()
        info.setSpacing(2)
        self.versions_label = QLabel()
        self.versions_label.setObjectName("mutedLabel")
        info.addWidget(self.versions_label)
        status_row = QHBoxLayout()
        status_row.setSpacing(12)
        self.update_label = QLabel()
        status_row.addWidget(self.update_label)
        self.check_btn = QPushButton()
        self.check_btn.clicked.connect(self.check_updates)
        status_row.addWidget(self.check_btn)
        status_row.addStretch()
        info.addLayout(status_row)
        self.progress = QProgressBar()
        self.progress.setMaximumHeight(6)
        self.progress.setTextVisible(False)
        self.progress.hide()
        info.addWidget(self.progress)
        bar_layout.addLayout(info, stretch=1)

        self.settings_btn = QPushButton()
        self.settings_btn.clicked.connect(self.open_settings)
        bar_layout.addWidget(self.settings_btn)
        self.start_btn = QPushButton()
        self.start_btn.setObjectName("startButton")
        self.start_btn.setProperty("class", "primaryBtn")
        self.start_btn.setDefault(True)
        self.start_btn.clicked.connect(self.start)
        bar_layout.addWidget(self.start_btn)
        layout.addWidget(bar)

        self.apply_look()

    # ---------------- look & texts ----------------
    def apply_look(self):
        theme = self.c.theme()
        colors = THEMES[theme]
        app = QApplication.instance()
        app.setLayoutDirection(Qt.LayoutDirection.RightToLeft if self.c.is_rtl() else Qt.LayoutDirection.LeftToRight)
        app.setStyleSheet(build_stylesheet(theme) + LAUNCHER_QSS.format(**colors))
        t = self.c.t
        self.setWindowTitle(f"WAT Pro — {t('launcher_version_launcher')}")
        v = self.c.versions()
        self.versions_label.setText(f"{t('launcher_version_program')} {v['program']}   ·   "
                                    f"{t('launcher_version_launcher')} {v['launcher']}")
        state = self.c.update_status()["state"]
        self.update_label.setText(t({"store": "launcher_update_store",
                                     "not_configured": "launcher_update_not_configured"}.get(state, "launcher_update_idle")))
        self.check_btn.setText(t("launcher_btn_check_updates"))
        self.check_btn.setVisible(state != "store")
        self.check_btn.setEnabled(state == "idle")
        self.settings_btn.setText("⚙  " + t("launcher_nav_settings"))
        self.start_btn.setText(t("launcher_btn_start"))
        self._load_home(colors)

    def _load_home(self, colors):
        t = self.c.t
        with open(os.path.join(WEB_DIR, "home.html"), "r", encoding="utf-8") as f:
            html = Template(f.read()).safe_substitute(
                lang=self.c.language(), dir="rtl" if self.c.is_rtl() else "ltr",
                scheme="dark" if self.c.theme() == "dark" else "light",
                bg=colors["bg"], text=colors["text"], muted=colors["text_secondary"],
                primary=colors["primary"], on_primary=colors["primary_contrast"],
                subtitle=_html(t("launcher_subtitle")), placeholder=_html(t("launcher_home_placeholder")),
            )
        self.view.setHtml(html, QUrl.fromLocalFile(WEB_DIR + os.sep))

    # ---------------- actions ----------------
    def start(self):
        """Start → project window; opening a project starts the program."""
        dlg = ProjectPickerDialog(None, self.c.t, self, open_text_key="launcher_open")
        if not dlg.exec() or not dlg.chosen_id:
            return
        try:
            self.c.open_project(dlg.chosen_id)
        except Exception as e:
            QMessageBox.critical(self, "WAT Pro", self.c.t("launcher_open_failed").format(error=e))
            return
        if self.c.cfg.get("close_on_start", True):
            QTimer.singleShot(CLOSE_DELAY_MS, self.close)

    def open_settings(self):
        dlg = SettingsDialog(self.c, self)
        if dlg.exec():
            self.apply_look()

    def check_updates(self):
        pass  # the next stage (auto-update) fills this in; the button is disabled until then

    def closeEvent(self, event):
        cfg = self.c.cfg
        cfg["window"] = {"width": self.width(), "height": self.height(), "zoom": cfg.get("window", {}).get("zoom", 1.0)}
        try:
            launcher_config.save(cfg)
        except OSError:
            pass
        super().closeEvent(event)


def _html(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
