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

from . import config as launcher_config
from .paths import ICON_PATH
from .project_dialogs import ProjectPickerDialog
from .theming import THEMES, build_stylesheet
from .controller import LauncherController
from .settings_dialog import SettingsDialog
from .update_worker import UpdateWorker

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

        self.updates = UpdateWorker(self.c, self)
        self.updates.statusChanged.connect(self._on_update_status)
        self.updates.progressChanged.connect(self._on_update_progress)
        self._update_state = None

        self.apply_look()
        self._start_updates()
        self._tour = None
        # the first start: accessibility / language / theme, then the tour
        if not self.c.cfg.get("first_run_done"):
            QTimer.singleShot(250, self.first_run)
        elif not self.c.cfg.get("tour_done"):
            QTimer.singleShot(400, self.start_tour)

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
        if self._update_state is None:
            self._show_base_update_state()
        else:
            self._on_update_status(*self._update_state)
        self.settings_btn.setText("⚙  " + t("launcher_nav_settings"))
        from .accessibility import name_icon_buttons
        QTimer.singleShot(0, lambda: name_icon_buttons(self))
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
        dlg = ProjectPickerDialog(self.c.api(), self.c.t, self, open_text_key="launcher_open")
        if not dlg.exec() or not dlg.chosen_id:
            return
        try:
            self.c.open_project(dlg.chosen_id)
        except Exception as e:
            QMessageBox.critical(self, "WAT Pro", self.c.t("launcher_open_failed").format(error=e))
            return
        if self.c.cfg.get("close_on_start", True):
            QTimer.singleShot(CLOSE_DELAY_MS, self.close)

    # ---------------- first start, tour ----------------
    def first_run(self):
        from .first_run import FirstRunDialog
        dlg = FirstRunDialog(self.c, self)
        dlg.exec()  # closing it is also "done": the defaults stay
        cfg = dict(self.c.cfg)
        cfg["language"] = dlg.language_combo.currentData() or ""
        cfg["theme"] = dlg.theme_combo.currentData() or "system"
        cfg["first_run_done"] = True
        self.c.cfg = cfg
        from . import config as launcher_config
        launcher_config.save(cfg)
        self.c.reload_translations()
        if self.c.save_accessibility(dlg.form.values()):
            self.restart()  # the tour runs in the restarted launcher
            return dlg
        self.apply_look()
        QTimer.singleShot(200, self.start_tour)
        return dlg

    def tour_steps(self):
        from .tour import TourStep
        t = self.c.t
        return [
            TourStep(None, t("tour_launcher_welcome_title"), t("tour_launcher_welcome")),
            TourStep(lambda: self.start_btn, t("launcher_btn_start"), t("tour_launcher_start")),
            TourStep(lambda: self.settings_btn, t("launcher_nav_settings"), t("tour_launcher_settings")),
            TourStep(lambda: self.update_label if not self.check_btn.isVisible() else self.check_btn,
                     t("launcher_updates"), t("tour_launcher_updates")),
            TourStep(lambda: self.versions_label, t("tour_launcher_versions_title"), t("tour_launcher_versions")),
            TourStep(lambda: self.view, t("tour_launcher_news_title"), t("tour_launcher_news")),
        ]

    def start_tour(self):
        from . import accessibility
        from .theming import THEMES
        from .tour import Tour
        if self._tour is not None or not self.isVisible():
            return None
        colors = THEMES[self.c.theme()]

        def done(_completed):
            self._tour = None
            self.c.mark("tour_done")
        self._tour = Tour(self, self.tour_steps(), self.c.t, on_done=done,
                          reduce_motion=accessibility.CURRENT["reduce_motion"], accent=colors["primary"])
        self._tour.start()
        return self._tour

    def restart(self):
        """Start a new launcher and close this one (scale/contrast need a new process)."""
        import sys
        from PyQt6.QtCore import QProcess
        if getattr(sys, "frozen", False):
            QProcess.startDetached(sys.executable, sys.argv[1:])
        else:
            script = sys.argv[0] if sys.argv and sys.argv[0].endswith(".py") else None
            args = [script, *sys.argv[1:]] if script else ["-m", "launcher", *sys.argv[1:]]
            QProcess.startDetached(sys.executable, args)
        self.close()

    def open_settings(self):
        dlg = SettingsDialog(self.c, self)
        if dlg.exec():
            self.apply_look()
            if getattr(dlg, "needs_restart", False):
                answer = QMessageBox.question(self, self.c.t("a11y_title"), self.c.t("a11y_restart_question"))
                if answer == QMessageBox.StandardButton.Yes:
                    self.restart()
        elif getattr(dlg, "wants_tour", False):
            QTimer.singleShot(100, self.start_tour)
        return dlg

    # ---------------- program updates ----------------
    def _show_base_update_state(self):
        t = self.c.t
        state = self.c.update_status()["state"]
        key = {"store": "launcher_update_store", "not_configured": "launcher_update_not_configured",
               "no_key": "launcher_update_no_key", "dev": "launcher_update_dev"}.get(state, "launcher_update_idle")
        self.update_label.setText(t(key))
        self.update_label.setToolTip("")
        self.check_btn.setText(t("launcher_btn_check_updates"))
        self.check_btn.setVisible(state != "store")
        self.check_btn.setEnabled(state == "idle")
        return state

    def _start_updates(self):
        """On start: install an already downloaded build, or check (and with
        auto-update on, download and install) in the background."""
        if self._show_base_update_state() != "idle":
            return
        if self.c.ready_update():
            self.updates.start("install")
        elif self.c.cfg.get("auto_update", True):
            self.updates.start("auto")

    def check_updates(self):
        if self._update_state and self._update_state[0] in ("available", "ready_busy"):
            self.updates.start("install")
        else:
            self.updates.start("auto" if self.c.cfg.get("auto_update", True) else "check")

    def _on_update_progress(self, value):
        self.progress.setVisible(value >= 0)
        if value >= 0:
            self.progress.setValue(value)

    def _on_update_status(self, state, data):
        self._update_state = (state, data)
        t = self.c.t
        busy = state in ("checking", "downloading")
        text = {
            "checking": t("launcher_update_checking"),
            "up_to_date": t("launcher_update_up_to_date").format(version=data.get("version", "")),
            "available": t("launcher_update_available").format(version=data.get("version", "")),
            "downloading": t("launcher_update_downloading").format(version=data.get("version", "")),
            "installed": t("launcher_update_installed").format(version=data.get("version", "")),
            "ready_busy": t("launcher_update_ready_busy").format(version=data.get("version", "")),
            "error": t("launcher_update_error").format(
                error=t(f"launcher_update_err_{data.get('code', 'io')}")),
        }.get(state, "")
        self.update_label.setText(text)
        self.update_label.setToolTip(data.get("notes") or data.get("detail") or "")
        self.check_btn.setEnabled(not busy)
        self.check_btn.setText(t("launcher_btn_install") if state in ("available", "ready_busy")
                               else t("launcher_btn_check_updates"))
        if state == "installed":
            v = self.c.versions()
            self.versions_label.setText(f"{t('launcher_version_program')} {v['program']}   ·   "
                                        f"{t('launcher_version_launcher')} {v['launcher']}")

    def closeEvent(self, event):
        self.updates.cancel()
        cfg = self.c.cfg
        cfg["window"] = {"width": self.width(), "height": self.height(), "zoom": cfg.get("window", {}).get("zoom", 1.0)}
        try:
            launcher_config.save(cfg)
        except OSError:
            pass
        super().closeEvent(event)


def _html(text: str) -> str:
    return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
