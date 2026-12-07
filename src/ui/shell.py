"""
Application shell: a shared AppBar (screen switching, language, theme) +
a QStackedWidget with four pages. All shared state (theme, language, DB
connection, WebEngine HTTP profile) lives here and is passed down to the
pages via self (AppShell is passed to each page as `app`).
"""

from PyQt6.QtCore import Qt, QSettings, QTimer
from PyQt6.QtGui import QIcon, QActionGroup
from PyQt6.QtWidgets import (
    QApplication, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QPushButton, QStackedWidget, QFrame, QMessageBox,
)
from PyQt6.QtWebEngineCore import QWebEngineProfile

from ..core.config import SETTINGS_PATH, APP_FULL_NAME, ICON_PATH
from ..core.i18n import (
    SUPPORTED_LANGUAGES, RTL_LANGUAGES, ACCEPT_LANGUAGE_MAP, NAVIGATOR_LOCALE_MAP,
    load_translations, detect_system_language, set_active_language,
)
from ..core.system_theme import detect_system_theme, apply_native_titlebar_theme
from ..core.theming import build_stylesheet
from ..web.page import HeaderInterceptor, build_live_update_script, configure_profile
from ..core import project_context
from ..data import database, scenarios_repo, projects_repo, migrations

from .pages.scenario_editor_page import ScenarioEditorPage
from .pages.scheduler_page import SchedulerPage
from .pages.notifications_page import NotificationsPage
from .pages.database_page import DatabasePage


PAGES = [
    ("scenario_editor", "tab_scenario_editor", "📝"),
    ("scheduler", "tab_scheduler", "⏱️"),
    ("notifications", "tab_notifications", "✉️"),
    ("database", "tab_database", "🗄️"),
]


class AppShell(QMainWindow):
    def __init__(self, project_id=None, options=None):
        super().__init__()
        from ..core.runtime_options import RuntimeOptions
        self.options = options or RuntimeOptions()
        self.setWindowTitle(APP_FULL_NAME)
        self.setWindowIcon(QIcon(ICON_PATH))
        self.resize(1800, 1100)

        # ---- profile settings (.ini): theme and language ----
        self.settings = QSettings(SETTINGS_PATH, QSettings.Format.IniFormat)
        saved_theme = self.settings.value("profile/theme", "")
        saved_language = self.settings.value("profile/language", "")

        self.theme = saved_theme if saved_theme in ("light", "dark") else detect_system_theme()
        self.language = (
            saved_language if saved_language in SUPPORTED_LANGUAGES else detect_system_language()
        )
        if not saved_theme:
            self.settings.setValue("profile/theme", self.theme)
        if not saved_language:
            self.settings.setValue("profile/language", self.language)
        self.settings.sync()
        # launch options override for THIS run only (not saved)
        if self.options.theme in ("light", "dark"):
            self.theme = self.options.theme
        elif self.options.theme == "system":
            self.theme = detect_system_theme()
        if self.options.lang in SUPPORTED_LANGUAGES:
            self.language = self.options.lang

        self.tr_dict = load_translations(self.language)
        set_active_language(self.language)
        QApplication.instance().setLayoutDirection(
            Qt.LayoutDirection.RightToLeft if self.language in RTL_LANGUAGES else Qt.LayoutDirection.LeftToRight
        )

        # ---- shared WebEngine profile (headers, Accept-Language, JS bridge) ----
        self.interceptor = HeaderInterceptor()
        profile = QWebEngineProfile.defaultProfile()
        profile.setUrlRequestInterceptor(self.interceptor)
        profile.setHttpAcceptLanguage(ACCEPT_LANGUAGE_MAP.get(self.language, ACCEPT_LANGUAGE_MAP["en"]))
        self._install_page_scripts()

        # ---- shared DB connection (not scenarios — those are JSON files again) ----
        self.db_conn = database.ensure_ready()

        # ---- project: this process works with exactly one (see core/project_context.py) ----
        self.migration = migrations.migrate_to_projects(self.db_conn, self.t("default_project_name"))
        self.project_id = migrations.choose_project(
            project_id, self.settings.value("projects/last", ""), self.t("default_project_name"))
        project_context.set_current(self.project_id)
        projects_repo.touch_opened(self.project_id)
        self.settings.setValue("projects/last", self.project_id)
        scenarios_repo.ensure_ready()

        self.pages = {}
        self._build_ui()
        self.apply_theme()
        self.retranslate_ui()
        self._restore_geometry()
        self._update_window_title()
        self._report_migration()

    def _restore_geometry(self):
        geometry = self.settings.value("window/geometry")
        if geometry is not None:
            self.restoreGeometry(geometry)

    def closeEvent(self, event):
        self.settings.setValue("window/geometry", self.saveGeometry())
        for page in self.pages.values():
            if hasattr(page, "save_splitter_state"):
                page.save_splitter_state()
        self.settings.sync()
        super().closeEvent(event)

    def t(self, key: str) -> str:
        return self.tr_dict.get(key, key)

    # ---------------- UI ----------------
    def _build_ui(self):
        central = QWidget()
        outer = QVBoxLayout(central)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)
        self.setCentralWidget(central)

        # ---- top AppBar: screen switching + language + theme ----
        top_bar = QWidget()
        top_bar.setObjectName("topBar")
        top_layout = QHBoxLayout(top_bar)
        top_layout.setContentsMargins(20, 0, 20, 0)
        top_layout.setSpacing(8)

        self.page_buttons = {}
        for key, tr_key, icon in PAGES:
            btn = QPushButton(icon)
            btn.setProperty("class", "pageTabBtn")
            btn.setCheckable(True)
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            btn.clicked.connect(lambda checked, k=key: self.switch_page(k))
            top_layout.addWidget(btn)
            self.page_buttons[key] = btn

        outer.addWidget(top_bar)
        self.top_bar = top_bar

        # ---- pages ----
        self.stack = QStackedWidget()
        outer.addWidget(self.stack, stretch=1)

        self.pages["scenario_editor"] = ScenarioEditorPage(self)
        self.pages["scheduler"] = SchedulerPage(self)
        self.pages["notifications"] = NotificationsPage(self)
        self.pages["database"] = DatabasePage(self)

        for key, _, _ in PAGES:
            self.stack.addWidget(self.pages[key])

        # scenario_combo/edit_scen_btn/delete_scen_btn are CREATED inside
        # ScenarioEditorPage (that's where their state/logic lives, via
        # ScenarioMixin) but physically placed here instead, in the top
        # AppBar — visible regardless of which page is active. A
        # separator marks the boundary between page-switching and
        # scenario management.
        separator = QFrame()
        separator.setObjectName("appbarSeparator")
        separator.setFrameShape(QFrame.Shape.VLine)
        top_layout.addWidget(separator)

        editor = self.pages["scenario_editor"]
        self.project_label = QPushButton()
        self.project_label.setObjectName("appbarProjectBtn")
        self.project_label.setCursor(Qt.CursorShape.PointingHandCursor)
        self.project_label.clicked.connect(self.open_project_dialog)
        top_layout.addWidget(self.project_label)
        top_layout.addWidget(editor.scenario_combo)
        top_layout.addWidget(editor.edit_scen_btn)
        top_layout.addWidget(editor.delete_scen_btn)
        # the scenario's variable group, next to the scenario it belongs to
        top_layout.addWidget(editor.variables_combo)

        top_layout.addStretch()

        self.theme_btn = QPushButton("🌙")
        self.theme_btn.setObjectName("themeToggle")
        self.theme_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.theme_btn.clicked.connect(self.toggle_theme)
        top_layout.addWidget(self.theme_btn)

        # docks referenced by the View menu must exist first — built
        # after the pages, not before
        self._build_menu_bar()

        self.switch_page("scenario_editor")

    def _build_menu_bar(self):
        """
        A standard Windows-style top menu bar (File/View/Languages) —
        alongside the existing custom AppBar, not replacing it. View
        reflects the visibility of the scenario editor's three docks
        (Scenario steps/Auxiliary Tools/JS console) — previously only
        reachable via the 🗔 button that lived inside that page, moved
        here so it's available regardless of which page is active.
        Languages replaces the old AppBar combo box.
        """
        menubar = self.menuBar()

        self.file_menu = menubar.addMenu("")
        self.open_project_action = self.file_menu.addAction("")
        self.open_project_action.triggered.connect(self.open_project_dialog)
        self.project_settings_action = self.file_menu.addAction("")
        self.project_settings_action.triggered.connect(self.edit_project_settings)
        self.export_project_action = self.file_menu.addAction("")
        self.export_project_action.triggered.connect(self.export_current_project)
        self.variables_action = self.file_menu.addAction("")
        self.variables_action.triggered.connect(lambda: self.pages["scenario_editor"].open_variables_dialog())
        self.mcp_action = self.file_menu.addAction("")
        self.mcp_action.triggered.connect(self.open_mcp_dialog)
        self.extensions_action = self.file_menu.addAction("")
        self.extensions_action.triggered.connect(lambda: self.pages["scenario_editor"].open_extensions_dialog())
        self.file_menu.addSeparator()
        self.create_scenario_action = self.file_menu.addAction("")
        self.create_scenario_action.triggered.connect(lambda: self.pages["scenario_editor"].new_scenario())
        self.file_menu.addSeparator()
        self.exit_action = self.file_menu.addAction("")
        self.exit_action.triggered.connect(self.close)

        self.view_menu = menubar.addMenu("")
        editor = self.pages["scenario_editor"]
        # toggleViewAction() is a built-in Qt convenience — a ready-made
        # checkable QAction tied to the dock's visibility, with its text
        # automatically kept in sync with the dock's windowTitle()
        # (which the page's own retranslate() already updates), so no
        # extra retranslation work is needed for these three specifically
        self.view_menu.addAction(editor.left_dock.toggleViewAction())
        self.view_menu.addAction(editor.console_dock.toggleViewAction())
        self.view_menu.addSeparator()
        # each tool panel (Code/Tree/Storage/Cache) is its own dock now
        for key in ("code", "tree", "storage", "cache"):
            self.view_menu.addAction(editor.tool_docks[key].toggleViewAction())
        self.view_menu.addSeparator()
        # no shortcut on the action itself: F11 is bound to the browser area
        # (see FullscreenMixin) so it doesn't fire from text fields elsewhere
        self.browser_fullscreen_action = self.view_menu.addAction("")
        self.browser_fullscreen_action.triggered.connect(editor.toggle_browser_fullscreen)

        self.help_menu = menubar.addMenu("")
        self.tour_action = self.help_menu.addAction("")
        self.tour_action.triggered.connect(self.start_tour)

        self.languages_menu = menubar.addMenu("")
        self._language_actions = {}
        lang_group = QActionGroup(self)
        lang_group.setExclusive(True)
        for code, name in SUPPORTED_LANGUAGES.items():
            action = self.languages_menu.addAction(name)
            action.setCheckable(True)
            action.setChecked(code == self.language)
            lang_group.addAction(action)
            action.triggered.connect(lambda checked, c=code: self.on_language_menu_selected(c))
            self._language_actions[code] = action

    def switch_page(self, key: str):
        self.stack.setCurrentWidget(self.pages[key])
        for k, btn in self.page_buttons.items():
            btn.setChecked(k == key)
        # the DB/scheduler pages' data can go stale while they're not visible
        if key == "database" and hasattr(self.pages["database"], "refresh"):
            self.pages["database"].refresh()
        if key == "scheduler" and hasattr(self.pages["scheduler"], "refresh"):
            self.pages["scheduler"].refresh()

    # ---------------- Theme/language (shared across all pages) ----------------
    def _install_page_scripts(self):
        """
        This used to have its own copy of the profile script setup — as a
        result, the default profile (used before the first scenario run,
        while the page hasn't been swapped for an off-the-record one yet)
        never got the resource observer (the "Cache" tab stayed empty) and
        was in general a source of drift from configure_profile(). Now
        both places that configure a profile go through the same function.
        """
        profile = QWebEngineProfile.defaultProfile()
        nav_lang = NAVIGATOR_LOCALE_MAP.get(self.language, "en-US")
        accept_lang = ACCEPT_LANGUAGE_MAP.get(self.language, ACCEPT_LANGUAGE_MAP["en"])
        configure_profile(profile, self.interceptor, accept_lang, nav_lang, self.theme)

    def apply_theme(self):
        self.setStyleSheet(build_stylesheet(self.theme))
        for w in self.findChildren(QWidget):
            w.style().unpolish(w)
            w.style().polish(w)
        apply_native_titlebar_theme(self, self.theme == "dark")
        if self.theme == "light":
            self.theme_btn.setText("🌙")
        else:
            self.theme_btn.setText("☀️")

        self._install_page_scripts()
        nav_lang = NAVIGATOR_LOCALE_MAP.get(self.language, "en-US")

        for page in self.pages.values():
            page.theme = self.theme
            page.apply_theme()
            web_view = getattr(page, "web_view", None)
            if web_view is not None:
                # build_live_update_script calls the
                # window.__qttSetTheme/__qttSetLanguage already installed
                # on the page — this actually fires the site's subscribed
                # matchMedia('change') callbacks, instead of just
                # redefining matchMedia again (which would wipe out
                # already-subscribed listeners).
                web_view.page().runJavaScript(build_live_update_script(nav_lang, self.theme))

    def toggle_theme(self):
        self.theme = "dark" if self.theme == "light" else "light"
        self.settings.setValue("profile/theme", self.theme)
        self.settings.sync()
        self.apply_theme()

    def on_language_menu_selected(self, code):
        if not code or code == self.language:
            return
        self.language = code
        self.settings.setValue("profile/language", self.language)
        self.settings.sync()
        self.tr_dict = load_translations(self.language)
        set_active_language(self.language)
        QApplication.instance().setLayoutDirection(
            Qt.LayoutDirection.RightToLeft if self.language in RTL_LANGUAGES else Qt.LayoutDirection.LeftToRight
        )
        QWebEngineProfile.defaultProfile().setHttpAcceptLanguage(
            ACCEPT_LANGUAGE_MAP.get(self.language, ACCEPT_LANGUAGE_MAP["en"])
        )
        self._install_page_scripts()
        nav_lang = NAVIGATOR_LOCALE_MAP.get(self.language, "en-US")

        self.retranslate_ui()
        for page in self.pages.values():
            page.language = self.language
            page.retranslate()
            web_view = getattr(page, "web_view", None)
            if web_view is not None:
                web_view.page().runJavaScript(build_live_update_script(nav_lang, self.theme))

    def retranslate_ui(self):
        t = self.t
        for key, tr_key, icon in PAGES:
            self.page_buttons[key].setToolTip(t(tr_key))
        self.theme_btn.setToolTip(t("tooltip_theme_toggle"))
        self.file_menu.setTitle(t("menu_file"))
        self.create_scenario_action.setText(t("menu_create_scenario"))
        self.open_project_action.setText(t("menu_open_project"))
        self.project_settings_action.setText(t("menu_project_settings"))
        self.export_project_action.setText(t("menu_export_project"))
        self.extensions_action.setText(t("menu_extensions"))
        self.variables_action.setText(t("menu_variables"))
        self.mcp_action.setText(t("menu_mcp"))
        self.project_label.setToolTip(t("tooltip_current_project"))
        self._update_window_title()
        self.exit_action.setText(t("menu_exit"))
        self.view_menu.setTitle(t("menu_view"))
        self.browser_fullscreen_action.setText(t("menu_browser_fullscreen") + "\tF11")
        self.languages_menu.setTitle(t("menu_languages"))
        self.help_menu.setTitle(t("menu_help"))
        self.tour_action.setText(t("menu_tour"))
        from ..core.accessibility import name_icon_buttons
        QTimer.singleShot(0, lambda: name_icon_buttons(self))
        
    # ---------------- tour ----------------
    def tour_steps(self):
        from ..widgets.tour import TourStep
        t = self.t
        ed = self.pages["scenario_editor"]
        return [
            TourStep(None, t("tour_editor_welcome_title"), t("tour_editor_welcome")),
            TourStep(lambda: self.project_label, t("tour_editor_project_title"), t("tour_editor_project")),
            TourStep(lambda: ed.scenario_combo, t("tour_editor_scenario_title"), t("tour_editor_scenario")),
            TourStep(lambda: ed.variables_combo, t("tour_editor_variables_title"), t("tour_editor_variables")),
            TourStep(lambda: ed.steps_list, t("tour_editor_steps_title"), t("tour_editor_steps")),
            TourStep(lambda: ed.add_viewport_btn, t("tour_editor_viewport_title"), t("tour_editor_viewport")),
            TourStep(lambda: ed.play_btn, t("tour_editor_play_title"), t("tour_editor_play")),
            TourStep(lambda: ed.address_pill, t("tour_editor_browser_title"), t("tour_editor_browser")),
            TourStep(lambda: ed.width_spin, t("tour_editor_device_title"), t("tour_editor_device")),
            TourStep(lambda: ed.tool_docks["code"], t("tour_editor_tools_title"), t("tour_editor_tools")),
            TourStep(lambda: ed.console_dock, t("tour_editor_console_title"), t("tour_editor_console")),
            TourStep(lambda: self.menuBar(), t("tour_editor_menu_title"), t("tour_editor_menu")),
            TourStep(None, t("tour_editor_done_title"), t("tour_editor_done")),
        ]

    def start_tour(self):
        from ..core import accessibility
        from ..core.theming import THEMES
        from ..widgets.tour import Tour
        if getattr(self, "_tour", None) is not None:
            return self._tour
        self.switch_page("scenario_editor")

        def done(_completed):
            self._tour = None
            self.settings.setValue("tour/editor_done", True)
            self.settings.sync()
        self._tour = Tour(self, self.tour_steps(), self.t, on_done=done,
                          reduce_motion=accessibility.CURRENT["reduce_motion"],
                          accent=THEMES[self.theme]["primary"])
        self._tour.start()
        return self._tour

    def open_mcp_dialog(self):
        from ..widgets.mcp_dialog import McpDialog
        dlg = McpDialog(self.t, live_enabled=self.options.mcp != "off", parent=self)
        dlg.exec()
        return dlg

    # ---------------- Project ----------------
    def project(self) -> dict:
        return projects_repo.get_project(self.project_id) or {"id": self.project_id, "name": "?"}

    def _update_window_title(self):
        if not hasattr(self, "project_label"):
            return
        name = self.project().get("name", "")
        self.project_label.setText("📁  " + name)
        self.setWindowTitle(self.t("window_title").format(project=name, app=APP_FULL_NAME))

    def _report_migration(self):
        m = self.migration
        editor = self.pages["scenario_editor"]
        if m.moved_scenarios:
            target = projects_repo.get_project(m.project_id) or {}
            editor.log(self.t("log_project_migrated").format(
                count=m.moved_scenarios, project=target.get("name", m.project_id)), "ok")
        # pending from this start OR from an earlier migration done by the launcher
        for task_name, error in migrations.reregister_windows_tasks(migrations.take_pending_reregistration()):
            if error:
                editor.log(self.t("log_task_reregister_failed").format(task=task_name, error=error), "error")
            else:
                editor.log(self.t("log_task_reregistered").format(task=task_name), "ok")

    def open_project_dialog(self):
        from ..widgets.project_dialogs import ProjectPickerDialog
        dlg = ProjectPickerDialog(self.project_id, self.t, self)
        if dlg.exec() and dlg.chosen_id and dlg.chosen_id != self.project_id:
            self.switch_project(dlg.chosen_id)
        else:
            self._update_window_title()  # the current one may have been renamed

    def switch_project(self, project_id: str):
        """A process works with one project: open the other one as a new
        process (same arguments, new --project) and close this window."""
        from PyQt6.QtCore import QProcess
        from ..core.launch import program_argv
        argv = program_argv("--project", project_id)
        if QProcess.startDetached(argv[0], argv[1:]):
            self.close()
        else:
            QMessageBox.critical(self, "", self.t("error_open_project_failed"))

    def edit_project_settings(self):
        from ..widgets.project_dialogs import ProjectSettingsDialog
        dlg = ProjectSettingsDialog(self.project(), self.t, self)
        if dlg.exec():
            name, description = dlg.values()
            projects_repo.update_project(self.project_id, name=name, description=description)
            self._update_window_title()

    def export_current_project(self):
        from PyQt6.QtWidgets import QFileDialog
        name = self.project().get("name", "project")
        safe = "".join(ch if ch.isalnum() or ch in " -_." else "_" for ch in name).strip() or "project"
        path, _ = QFileDialog.getSaveFileName(
            self, self.t("menu_export_project"), safe + projects_repo.EXPORT_EXT,
            f"WAT Pro (*{projects_repo.EXPORT_EXT})")
        if not path:
            return
        try:
            projects_repo.export_project(self.project_id, path)
        except Exception as e:
            QMessageBox.critical(self, "", str(e))
            return
        self.pages["scenario_editor"].log(self.t("log_project_exported").format(path=path), "ok")

    # ---------------- Launch options (from the launcher) ----------------
    def show_with_options(self):
        """show() + the window/page/scenario launch options. Called by main.py
        instead of a plain show()."""
        from PyQt6.QtCore import QTimer
        from ..core.runtime_options import PAGE_KEYS
        opts = self.options
        screens = QApplication.screens()
        if opts.screen is not None and 0 <= opts.screen < len(screens):
            geo = screens[opts.screen].availableGeometry()
            self.move(geo.topLeft())
            self.resize(min(self.width(), geo.width()), min(self.height(), geo.height()))
        if opts.window == "maximized":
            self.showMaximized()
        elif opts.window == "fullscreen":
            self.showFullScreen()
        else:
            self.show()
        if opts.page in PAGE_KEYS:
            self.switch_page(PAGE_KEYS[opts.page])
        editor = self.pages["scenario_editor"]
        if opts.scenario:
            scenario_id = opts.scenario
            if scenario_id == "last":
                scenario_id = self.project().get("last_scenario_id")
            if scenario_id:
                idx = editor.scenario_combo.findData(scenario_id)
                if idx >= 0:
                    editor.scenario_combo.setCurrentIndex(idx)
                    editor._load_scenario(scenario_id)
                else:
                    editor.log(self.t("log_launch_scenario_missing").format(id=scenario_id), "error")
        if opts.browser_fullscreen:
            QTimer.singleShot(300, editor.enter_browser_fullscreen)
        elif not self.settings.value("tour/editor_done", False, type=bool):
            QTimer.singleShot(700, self.start_tour)  # the first start: a short tour
