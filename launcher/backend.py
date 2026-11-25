"""
The object the HTML interface talks to (QWebChannel name: "backend").

Every slot takes/returns plain strings (JSON) — the simplest thing that
crosses the Python/JS boundary reliably. Errors come back as
{"ok": false, "error": "..."} instead of exceptions (an exception in a
slot would just vanish on the JS side).
"""

import json
import traceback

from PyQt6.QtCore import QObject, QSettings, QTimer, pyqtSlot, pyqtSignal
from PyQt6.QtWidgets import QApplication, QFileDialog

from src.core.config import SETTINGS_PATH
from src.core.i18n import SUPPORTED_LANGUAGES, RTL_LANGUAGES, load_translations, detect_system_language
from src.data import projects_repo, migrations

from . import config as launcher_config, launch_params, target, updates
from .version import VERSION, STORE_BUILD

CLOSE_DELAY_MS = 400


def _ok(**data):
    return json.dumps({"ok": True, **data}, ensure_ascii=False)


def _err(error):
    return json.dumps({"ok": False, "error": str(error)}, ensure_ascii=False)


def _safe(fn):
    """Slot decorator: any exception -> {"ok": false, "error"}."""
    def wrapper(self, *args):
        try:
            return fn(self, *args)
        except Exception as e:
            traceback.print_exc()
            return _err(e)
    wrapper.__name__ = fn.__name__
    return wrapper


class LauncherBackend(QObject):
    settingsChanged = pyqtSignal()

    def __init__(self, window=None, cfg=None, parent=None):
        super().__init__(parent)
        self.window = window
        self.cfg = cfg if cfg is not None else launcher_config.load()
        self.started = []  # argv of programs started (tests look here)
        self._prepare_projects()

    # ---------------- helpers ----------------
    def _prepare_projects(self):
        from src.data import database
        conn = database.ensure_ready()
        try:
            # same first-start migration the program does — the launcher is
            # now the first thing that runs, it must see the user's scenarios
            migrations.migrate_to_projects(conn, self.tr_dict().get("default_project_name", "My scenarios"))
        finally:
            conn.close()

    def language(self) -> str:
        lang = self.cfg.get("language") or ""
        if lang in SUPPORTED_LANGUAGES:
            return lang
        saved = QSettings(SETTINGS_PATH, QSettings.Format.IniFormat).value("profile/language", "")
        return saved if saved in SUPPORTED_LANGUAGES else detect_system_language()

    def theme(self) -> str:
        theme = self.cfg.get("theme", "system")
        if theme in ("light", "dark"):
            return theme
        try:
            from PyQt6.QtCore import Qt
            scheme = QApplication.styleHints().colorScheme()
            return "dark" if scheme == Qt.ColorScheme.Dark else "light"
        except Exception:
            return "light"

    def tr_dict(self) -> dict:
        return load_translations(self.language())

    def _project_dto(self, p):
        return {k: p.get(k) for k in ("id", "name", "description", "scenario_count",
                                      "last_opened_at", "created_at")}

    # ---------------- state ----------------
    @pyqtSlot(result=str)
    @_safe
    def state(self):
        lang = self.language()
        return _ok(
            language=lang,
            rtl=lang in RTL_LANGUAGES,
            theme=self.theme(),
            i18n=self.tr_dict(),
            languages=[[code, name] for code, name in SUPPORTED_LANGUAGES.items()],
            versions={"launcher": VERSION, "program": target.program_version()},
            store_build=STORE_BUILD,
            settings=self.cfg,
            launch_spec=launch_params.SPEC,
            launch_groups=launch_params.GROUPS,
            update=updates.status(self.cfg),
            changelog=target.changelog_text(),
            command=target.command_line("--project", "<project>", *launch_params.build_args(self.cfg["launch"])),
        )

    # ---------------- projects ----------------
    @pyqtSlot(result=str)
    @_safe
    def listProjects(self):
        return _ok(projects=[self._project_dto(p) for p in projects_repo.list_projects()])

    @pyqtSlot(str, str, result=str)
    @_safe
    def createProject(self, name, description):
        return _ok(id=projects_repo.create_project(name, description))

    @pyqtSlot(str, str, str, result=str)
    @_safe
    def updateProject(self, project_id, name, description):
        projects_repo.update_project(project_id, name=name, description=description)
        return _ok()

    @pyqtSlot(str, str, result=str)
    @_safe
    def duplicateProject(self, project_id, name):
        return _ok(id=projects_repo.duplicate_project(project_id, name))

    @pyqtSlot(str, result=str)
    @_safe
    def deleteProject(self, project_id):
        projects_repo.delete_project(project_id)
        return _ok()

    @pyqtSlot(str, result=str)
    @_safe
    def exportProject(self, project_id):
        project = projects_repo.get_project(project_id)
        safe = "".join(ch if ch.isalnum() or ch in " -_." else "_" for ch in project["name"]).strip() or "project"
        path, _ = QFileDialog.getSaveFileName(
            self.window, self.tr_dict().get("launcher_export", "Export"), safe + projects_repo.EXPORT_EXT,
            f"WAT Pro (*{projects_repo.EXPORT_EXT})")
        if not path:
            return _ok(cancelled=True)
        projects_repo.export_project(project_id, path)
        return _ok(path=path)

    @pyqtSlot(result=str)
    @_safe
    def importProject(self):
        path, _ = QFileDialog.getOpenFileName(
            self.window, self.tr_dict().get("launcher_import", "Import"), "",
            f"WAT Pro (*{projects_repo.EXPORT_EXT});;Zip (*.zip)")
        if not path:
            return _ok(cancelled=True)
        return _ok(id=projects_repo.import_project(path))

    @pyqtSlot(str, result=str)
    @_safe
    def openProject(self, project_id):
        if not projects_repo.get_project(project_id):
            return _err("project not found")
        args = ["--project", project_id, *launch_params.build_args(self.cfg["launch"])]
        target.start_program(*args)
        self.started.append(target.program_argv(*args))
        if self.cfg.get("close_on_start", True) and self.window is not None:
            QTimer.singleShot(CLOSE_DELAY_MS, self.window.close)
        return _ok(command=target.command_line(*args))

    # ---------------- settings ----------------
    @pyqtSlot(str, result=str)
    @_safe
    def saveSettings(self, payload):
        data = json.loads(payload)
        launch, errors = launch_params.normalize(data.get("launch", self.cfg["launch"]))
        if errors:
            return json.dumps({"ok": False, "errors": errors})
        cfg = dict(self.cfg)
        if data.get("language", "") in ("", *SUPPORTED_LANGUAGES):
            cfg["language"] = data.get("language", "")
        if data.get("theme") in ("light", "dark", "system"):
            cfg["theme"] = data["theme"]
        for flag in ("auto_update", "close_on_start"):
            if flag in data:
                cfg[flag] = bool(data[flag])
        cfg["launch"] = launch
        self.cfg = cfg
        launcher_config.save(cfg)
        self.settingsChanged.emit()
        return _ok()

    @pyqtSlot(str, result=str)
    @_safe
    def previewCommand(self, launch_json):
        launch, errors = launch_params.normalize(json.loads(launch_json or "{}"))
        return _ok(command=target.command_line("--project", "<project>", *launch_params.build_args(launch)),
                   errors=errors)
