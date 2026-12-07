"""
A scenario run with browser extensions.

Qt WebEngine loads extensions only into named (on-disk) profiles, never
into off-the-record ones, and a profile must not change its storage path
after it is created (Qt 6.11 then crashes in setExtensionEnabled —
QTBUG-150594). So a run with extensions gets its own throw-away named
profile, "wat-runs/<uuid>", under Qt's default profile folder:

  1. before the profile exists, the scenario's saved extension data
     (data/extensions_repo.py) is copied into its folder;
  2. the extensions enabled for the scenario are loaded from the project
     and switched on (Qt always loads them disabled);
  3. the run happens; `harvest()` copies the extensions' data back;
  4. `dispose()` drops the profile; its folder is removed now or, if the
     browser still holds files, by purge_stale() at the next start.

A run without extensions keeps the old off-the-record profile.
"""

import os
import shutil
import uuid

from PyQt6.QtCore import QObject, QStandardPaths, QTimer, pyqtSignal
from PyQt6.QtWebEngineCore import QWebEngineProfile

from ..data import extensions_repo

RUNS_PREFIX = "wat-runs"
LOAD_TIMEOUT_MS = 15000
SETTLE_MS = 400


def profiles_root() -> str:
    base = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.AppDataLocation)
    return os.path.join(base, "QtWebEngine")


def purge_stale(keep=()):
    """Removes run profiles left behind by earlier runs (crash, locked files)."""
    root = os.path.join(profiles_root(), RUNS_PREFIX)
    if not os.path.isdir(root):
        return
    for name in os.listdir(root):
        if name not in keep:
            shutil.rmtree(os.path.join(root, name), ignore_errors=True)


class ExtensionSession(QObject):
    """ready(loaded, errors): loaded = [(entry, QWebEngineExtensionInfo)],
    errors = [(entry, message)]."""

    ready = pyqtSignal(list, list)

    def __init__(self, project_id, scenario: dict, parent=None, extensions=None):
        super().__init__(parent)
        self.project_id = project_id
        self.scenario = scenario or {}
        self.extensions = (extensions if extensions is not None else
                           (extensions_repo.enabled_for_scenario(project_id, self.scenario)
                            if project_id else []))
        self.mode = extensions_repo.data_mode(self.scenario)
        self.data_dir = (extensions_repo.data_dir(project_id, self.scenario.get("id"), self.mode)
                         if project_id else None)
        self.profile = None
        self.name = None
        self.loaded = []
        self.errors = []
        self.infos = {}
        self._pending = set()
        self._done = False
        self._timer = None

    @property
    def uses_extensions(self) -> bool:
        return bool(self.extensions)

    @property
    def ids(self) -> list:
        return [e["id"] for e in self.extensions]

    @property
    def storage_path(self):
        return self.profile.persistentStoragePath() if self.profile is not None and self.name else None

    def create_profile(self, parent=None) -> QWebEngineProfile:
        if not self.uses_extensions:
            self.profile = QWebEngineProfile(parent)  # off-the-record, in memory
            return self.profile
        self.name = f"{RUNS_PREFIX}/{uuid.uuid4().hex}"
        expected = os.path.join(profiles_root(), *self.name.split("/"))
        self._seed(expected)
        # Left with its defaults on purpose: changing the storage path after
        # creation rebuilds the prefs under Chromium's extension registrar
        # (crash in setExtensionEnabled), and the other path/cache settings
        # go through the same code. The folder is thrown away after the run.
        self.profile = QWebEngineProfile(self.name, parent)
        actual = self.profile.persistentStoragePath()
        if os.path.normcase(os.path.normpath(actual)) != os.path.normcase(os.path.normpath(expected)):
            self._seed(actual)  # nothing has opened it yet
        return self.profile

    def _seed(self, profile_path):
        os.makedirs(profile_path, exist_ok=True)
        if self.data_dir and os.path.isdir(self.data_dir):
            extensions_repo.copy_data(self.data_dir, profile_path, self.ids)

    def start(self):
        """Loads and enables the extensions; emits ready() when all are done
        (immediately when there are none)."""
        if not self.uses_extensions:
            QTimer.singleShot(0, self._finish)
            return
        mgr = self.profile.extensionManager()
        mgr.loadFinished.connect(self._on_load_finished)
        self._pending = set(self.ids)
        self._timer = QTimer(self)
        self._timer.setSingleShot(True)
        self._timer.timeout.connect(self._on_timeout)
        self._timer.start(LOAD_TIMEOUT_MS)
        for entry in self.extensions:
            mgr.loadExtension(entry["path"])

    def _entry(self, ext_id):
        return next((e for e in self.extensions if e["id"] == ext_id), None)

    def _on_load_finished(self, info):
        entry = self._entry(info.id())
        if entry is None:
            # a failed load has no id: match it by path
            entry = next((e for e in self.extensions
                          if os.path.normcase(os.path.normpath(e["path"])) ==
                          os.path.normcase(os.path.normpath(info.path() or ""))), None)
        if entry is None or entry["id"] not in self._pending:
            return
        if not info.isLoaded() or info.error():
            self.errors.append((entry, info.error() or "load failed"))
            self._pending.discard(entry["id"])
            self._maybe_finish()
            return
        # Enabling from inside the signal handler re-enters the manager, and
        # the `info` PyQt hands to the slot dies with the signal (using it
        # later crashes): defer, and look the extension up again.
        QTimer.singleShot(0, lambda e=entry: self._enable(e))

    def _enable(self, entry):
        if self.profile is None:
            return
        info = self.info(entry["id"])
        if info is None:
            self.errors.append((entry, "disappeared after loading"))
            self._pending.discard(entry["id"])
            self._maybe_finish()
            return
        self.profile.extensionManager().setExtensionEnabled(info, True)
        current = self.info(entry["id"]) or info
        self.infos[entry["id"]] = current
        self.loaded.append((entry, current))
        self._pending.discard(entry["id"])
        if not self._pending:
            # content scripts reach the renderers a moment after enabling
            QTimer.singleShot(SETTLE_MS, self._finish)

    def _on_timeout(self):
        for ext_id in list(self._pending):
            self.errors.append((self._entry(ext_id), "timed out while loading"))
        self._pending.clear()
        self._maybe_finish()

    def _maybe_finish(self):
        if not self._pending:
            self._finish()

    def _finish(self):
        if self._done:
            return
        self._done = True
        if self._timer is not None:
            self._timer.stop()
        self.ready.emit(self.loaded, self.errors)

    def info(self, ext_id):
        """The current QWebEngineExtensionInfo (fresh: Qt returns copies)."""
        if self.profile is None or not self.name:
            return None
        return next((x for x in self.profile.extensionManager().extensions() if x.id() == ext_id), None)

    def harvest(self) -> int:
        """Saves the extensions' data from the profile (scenario/project mode)."""
        path = self.storage_path
        if not path or not self.data_dir or not os.path.isdir(path):
            return 0
        os.makedirs(self.data_dir, exist_ok=True)
        return extensions_repo.copy_data(path, self.data_dir, self.ids)

    def dispose(self):
        """Call after the page using the profile is gone."""
        path = self.storage_path
        self.harvest()
        profile, self.profile = self.profile, None
        if profile is not None:
            profile.deleteLater()
        if path:
            # the browser side lets go of the files a little later
            QTimer.singleShot(1500, lambda p=path: shutil.rmtree(p, ignore_errors=True))
