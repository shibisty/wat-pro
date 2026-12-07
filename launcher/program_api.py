"""
Projects, as the program sees them. The launcher never touches project
files itself: it runs the program with a project command
(src/project_cli.py — "wat_pro.exe --list-projects --json-out <file>") and
reads the JSON answer. So a launcher left behind by a program update can't
damage data in a format it doesn't know, and the program alone decides
what a project is.

Each call is a short-lived program process with no window. PROJECT_API is
the contract version this launcher speaks; a program reporting a lower one
(an older install, version.json without "project_api") is refused before
anything is run, because an old program would just open its window.
"""

import json
import os
import subprocess
import sys
import tempfile

from . import target

PROJECT_API = 1  # project commands; MCP needs 2 (mcp_proxy.MCP_API)
TIMEOUT_S = 90
EXPORT_EXT = ".watproj"


class ProgramApiError(Exception):
    """code: too_old | not_found | invalid | open | io | usage | failed"""

    def __init__(self, code, message=""):
        super().__init__(f"{code}: {message}" if message else code)
        self.code = code
        self.message = message


def _run(argv, timeout):
    kwargs = {"capture_output": True, "text": True, "timeout": timeout}
    if sys.platform == "win32":
        kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
    return subprocess.run(argv, **kwargs)


class ProgramApi:
    def __init__(self, lang=None, runner=None, api_version=None, argv=None):
        self.lang = lang
        self._runner = runner or _run
        self._api_version = api_version or target.program_api_version
        self._argv = argv or target.program_argv

    def available(self) -> bool:
        return self._api_version() >= PROJECT_API

    def call(self, *args):
        if not self.available():
            raise ProgramApiError("too_old", f"the program supports project API {self._api_version()}, "
                                             f"the launcher needs {PROJECT_API}")
        fd, out = tempfile.mkstemp(prefix="watpro-launcher-", suffix=".json")
        os.close(fd)
        try:
            extra = [f"--lang={self.lang}"] if self.lang else []
            argv = self._argv(*args, *extra, f"--json-out={out}")
            try:
                proc = self._runner(argv, TIMEOUT_S)
            except (OSError, subprocess.SubprocessError) as e:
                raise ProgramApiError("failed", str(e))
            try:
                with open(out, "r", encoding="utf-8") as f:
                    answer = json.load(f)
            except (OSError, ValueError):
                detail = (getattr(proc, "stderr", "") or "").strip().splitlines()[-1:] or ["no answer"]
                raise ProgramApiError("failed", detail[0])
        finally:
            for path in (out, out + ".tmp"):
                try:
                    os.remove(path)
                except OSError:
                    pass
        if not answer.get("ok"):
            err = answer.get("error") or {}
            raise ProgramApiError(err.get("code", "failed"), err.get("message", ""))
        return answer.get("result")

    # ---------------- commands ----------------
    # values always as --opt=value: a name like "-x" or "--draft" must not
    # be taken for an option
    def list_projects(self) -> list:
        return self.call("--list-projects")

    def get_project(self, project_id) -> dict:
        return self.call(f"--get-project={project_id}")

    def create_project(self, name, description="") -> dict:
        return self.call(f"--create-project={name}", f"--description={description or ''}")

    def update_project(self, project_id, name=None, description=None) -> dict:
        args = [f"--update-project={project_id}"]
        if name is not None:
            args.append(f"--name={name}")
        if description is not None:
            args.append(f"--description={description}")
        return self.call(*args)

    def duplicate_project(self, project_id, name) -> str:
        return self.call(f"--duplicate-project={project_id}", f"--name={name}")["id"]

    def delete_project(self, project_id) -> str:
        return self.call(f"--delete-project={project_id}")["trash"]

    def export_project(self, project_id, path) -> str:
        return self.call(f"--export-project={project_id}", f"--file={path}")["file"]

    def import_project(self, path) -> str:
        return self.call(f"--import-project={path}")["id"]
