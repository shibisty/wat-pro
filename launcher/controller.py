"""
Launcher logic without any widgets: settings, language/theme resolution,
launch options, starting the program. The Qt windows (window.py,
settings_dialog.py) only display this and call it.
"""

from PyQt6.QtCore import QSettings

from . import config as launcher_config, launch_params, target, updates
from .i18n import LANGUAGES as SUPPORTED_LANGUAGES, RTL_LANGUAGES, load_translations, detect_system_language
from .paths import PROGRAM_SETTINGS_PATH
from .program_api import ProgramApi
from .version import VERSION, STORE_BUILD

URL_PATTERN = r"^https?://[^\s/]+(/\S*)?$"


class LauncherController:
    def __init__(self, cfg=None, starter=None, api_factory=None):
        self.cfg = cfg if cfg is not None else launcher_config.load()
        self._starter = starter or target.start_program
        self._api_factory = api_factory or ProgramApi
        self.started = []  # argv of every program start (shown in tests/diagnostics)
        self._tr = load_translations(self.language())

    # ---------------- language / theme ----------------
    def language(self) -> str:
        lang = self.cfg.get("language") or ""
        if lang in SUPPORTED_LANGUAGES:
            return lang
        # the program's own choice, as a fallback (read only)
        saved = QSettings(PROGRAM_SETTINGS_PATH, QSettings.Format.IniFormat).value("profile/language", "")
        return saved if saved in SUPPORTED_LANGUAGES else detect_system_language()

    def is_rtl(self) -> bool:
        return self.language() in RTL_LANGUAGES

    def theme(self) -> str:
        theme = self.cfg.get("theme", "system")
        if theme in ("light", "dark"):
            return theme
        from .system_theme import detect_system_theme
        return detect_system_theme()

    def t(self, key: str) -> str:
        return self._tr.get(key, key)

    def reload_translations(self):
        self._tr = load_translations(self.language())

    # ---------------- projects (through the program) ----------------
    def api(self) -> ProgramApi:
        """Project commands of the installed program. The program also does
        the one-time move of pre-project scenarios on the first call."""
        return self._api_factory(lang=self.language())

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
        from .running import is_program_running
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
        from . import accessibility
        return (launch_params.build_args(self.cfg.get("launch", {}))
                + accessibility.to_args(self.cfg.get("accessibility")))

    # ---------------- accessibility / first start ----------------
    def accessibility(self) -> dict:
        from . import accessibility
        return accessibility.normalize(self.cfg.get("accessibility"))

    def save_accessibility(self, values: dict) -> bool:
        """Saves; returns True when the launcher must restart to apply it
        (the UI scale and high contrast are set when the process starts)."""
        from . import accessibility
        new = accessibility.normalize(values)
        running = accessibility.CURRENT
        restart = (new["ui_scale"], new["high_contrast"]) != (running["ui_scale"], running["high_contrast"])
        cfg = dict(self.cfg)
        cfg["accessibility"] = new
        self.cfg = cfg
        launcher_config.save(cfg)
        # focus frame and reduce motion work right away (scale/contrast after a restart)
        accessibility.set_current(dict(new, ui_scale=running["ui_scale"], high_contrast=running["high_contrast"]))
        return restart

    def mark(self, key, value=True):
        cfg = dict(self.cfg)
        cfg[key] = value
        self.cfg = cfg
        launcher_config.save(cfg)

    def open_project(self, project_id: str) -> list:
        """Starts the program with the project; returns the argv used."""
        if not project_id:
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
                      update_url=None, accessibility=None) -> dict:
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
        if accessibility is not None:
            from . import accessibility as a11y
            cfg["accessibility"] = a11y.normalize(accessibility)
        if update_url is not None:
            cfg["update_url"] = update_url
        self.cfg = cfg
        launcher_config.save(cfg)
        self.reload_translations()
        return {}
