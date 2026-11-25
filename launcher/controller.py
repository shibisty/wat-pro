"""
Launcher logic without any widgets: settings, language/theme resolution,
launch options, starting the program. The Qt windows (window.py,
settings_dialog.py) only display this and call it.
"""

from PyQt6.QtCore import QSettings

from src.core.config import SETTINGS_PATH
from src.core.i18n import SUPPORTED_LANGUAGES, RTL_LANGUAGES, load_translations, detect_system_language
from src.data import projects_repo, migrations

from . import config as launcher_config, launch_params, target, updates
from .version import VERSION, STORE_BUILD

URL_PATTERN = r"^https?://[^\s/]+(/\S*)?$"


class LauncherController:
    def __init__(self, cfg=None, starter=None):
        self.cfg = cfg if cfg is not None else launcher_config.load()
        self._starter = starter or target.start_program
        self.started = []  # argv of every program start (shown in tests/diagnostics)
        self._tr = load_translations(self.language())

    # ---------------- language / theme ----------------
    def language(self) -> str:
        lang = self.cfg.get("language") or ""
        if lang in SUPPORTED_LANGUAGES:
            return lang
        saved = QSettings(SETTINGS_PATH, QSettings.Format.IniFormat).value("profile/language", "")
        return saved if saved in SUPPORTED_LANGUAGES else detect_system_language()

    def is_rtl(self) -> bool:
        return self.language() in RTL_LANGUAGES

    def theme(self) -> str:
        theme = self.cfg.get("theme", "system")
        if theme in ("light", "dark"):
            return theme
        from src.core.system_theme import detect_system_theme
        return detect_system_theme()

    def t(self, key: str) -> str:
        return self._tr.get(key, key)

    def reload_translations(self):
        self._tr = load_translations(self.language())

    # ---------------- data ----------------
    def prepare_projects(self):
        """The launcher is the first thing that runs: do the one-time move of
        old scenarios into a project before listing projects."""
        from src.data import database
        conn = database.ensure_ready()
        try:
            migrations.migrate_to_projects(conn, self.t("default_project_name"))
        finally:
            conn.close()

    def versions(self) -> dict:
        return {"launcher": VERSION, "program": target.program_version()}

    def update_status(self) -> dict:
        return updates.status(self.cfg, target.app_dir())

    # ---------------- program updates (called from a worker thread) ----------------
    def installed_version(self) -> str:
        return target.program_version()

    def check_updates(self) -> dict:
        return updates.check(self.cfg, self.installed_version())

    def download_update(self, manifest, progress=None, cancelled=None):
        return updates.download(manifest, target.app_dir(), progress, cancelled)

    def ready_update(self):
        """Version of a downloaded, not yet installed update (if newer)."""
        folder = target.app_dir()
        v = updates.ready_version(folder) if folder else None
        return v if v and updates.is_newer(v, self.installed_version()) else None

    def install_update(self) -> str:
        from src.core.single_instance import is_program_running
        if is_program_running():
            raise updates.UpdateError("busy", "the program is running")
        return updates.install(target.app_dir())

    @property
    def store_build(self) -> bool:
        return STORE_BUILD

    def changelog(self) -> str:
        return target.changelog_text()

    # ---------------- launching ----------------
    def launch_args(self) -> list:
        return launch_params.build_args(self.cfg.get("launch", {}))

    def open_project(self, project_id: str) -> list:
        """Starts the program with the project; returns the argv used."""
        if not projects_repo.get_project(project_id):
            raise KeyError(project_id)
        args = ["--project", project_id, *self.launch_args()]
        self._starter(*args)
        argv = target.program_argv(*args)
        self.started.append(argv)
        return argv

    def command_preview(self, launch_values: dict) -> tuple:
        clean, errors = launch_params.normalize(launch_values)
        return target.command_line("--project", "<project>", *launch_params.build_args(clean)), errors

    # ---------------- settings ----------------
    def save_settings(self, language, theme, auto_update, close_on_start, launch_values,
                      update_url=None) -> dict:
        """Validates and saves. Returns {} on success, else {field: error_code}
        (launch option keys, or "update_url")."""
        import re
        launch, errors = launch_params.normalize(launch_values)
        if update_url is not None:
            update_url = update_url.strip()
            if update_url and not re.match(URL_PATTERN, update_url):
                errors["update_url"] = "format"
        if errors:
            return errors
        cfg = dict(self.cfg)
        cfg["language"] = language if language in SUPPORTED_LANGUAGES else ""
        cfg["theme"] = theme if theme in ("light", "dark", "system") else "system"
        cfg["auto_update"] = bool(auto_update)
        cfg["close_on_start"] = bool(close_on_start)
        cfg["launch"] = launch
        if update_url is not None:
            cfg["update_url"] = update_url
        self.cfg = cfg
        launcher_config.save(cfg)
        self.reload_translations()
        return {}
