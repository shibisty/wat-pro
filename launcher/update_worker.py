"""
Runs program update steps (check -> download -> install) in a background
thread and reports to the window through Qt signals (queued into the GUI
thread automatically). One run at a time.

States sent with statusChanged(state, data):
  checking · up_to_date{version} · available{version, notes} ·
  downloading{version} · installed{version} ·
  ready_busy{version} (downloaded, the program is running — installs later) ·
  error{code, detail}
"""

import threading

from PyQt6.QtCore import QObject, pyqtSignal

from .updates import UpdateError


class UpdateWorker(QObject):
    statusChanged = pyqtSignal(str, dict)
    progressChanged = pyqtSignal(int)   # 0..100; -1 = hide
    finished = pyqtSignal()

    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self.c = controller
        self._thread = None
        self._cancel = False
        self.manifest = None

    def is_running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self, mode: str):
        """mode: "check" (report only), "auto" (check + download + install),
        "install" (download + install the last checked or already downloaded build)."""
        if self.is_running():
            return False
        self._cancel = False
        self._thread = threading.Thread(target=self._run, args=(mode,), daemon=True)
        self._thread.start()
        return True

    def cancel(self):
        self._cancel = True

    def wait(self, timeout=None):
        if self._thread:
            self._thread.join(timeout)

    # ---------------- thread ----------------
    def _run(self, mode):
        try:
            if mode == "install" and self.manifest is None and self.c.ready_update():
                self._install(self.c.ready_update())
                return
            if mode != "install" or self.manifest is None:
                self.statusChanged.emit("checking", {})
                m = self.c.check_updates()
                if not m["available"]:
                    self.statusChanged.emit("up_to_date", {"version": self.c.installed_version()})
                    return
                self.manifest = m
                if mode == "check":
                    self.statusChanged.emit("available", {"version": m["version"], "notes": m.get("notes", "")})
                    return
            m = self.manifest
            if self.c.ready_update() != m["version"]:
                self.statusChanged.emit("downloading", {"version": m["version"]})
                self.progressChanged.emit(0)
                self.c.download_update(
                    m, progress=lambda done, total: self.progressChanged.emit(int(done * 100 / max(total, 1))),
                    cancelled=lambda: self._cancel)
            self._install(m["version"])
        except UpdateError as e:
            self.statusChanged.emit("error", {"code": e.code, "detail": e.detail})
        except Exception as e:  # never let a worker exception vanish silently
            self.statusChanged.emit("error", {"code": "io", "detail": str(e)})
        finally:
            self.progressChanged.emit(-1)
            self.finished.emit()

    def _install(self, version):
        try:
            installed = self.c.install_update()
        except UpdateError as e:
            if e.code == "busy":
                self.statusChanged.emit("ready_busy", {"version": version})
                return
            raise
        self.manifest = None
        self.statusChanged.emit("installed", {"version": installed})
