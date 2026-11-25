"""
Where the program is and what version it is.

Installed layout (see the plan, section 1):
    <root>/launcher/launcher.exe     <- this process when packaged
    <root>/app/wat_pro.exe + version.json
Microsoft Store (MSIX): both executables in one folder.
Dev checkout: python + run.py of this repository.
WATPRO_APP_DIR points at an installed program folder (tests, unusual
setups); WATPRO_APP_EXE overrides the executable itself.
"""

import json
import os
import subprocess
import sys

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
EXE_NAMES = ("wat_pro.exe", "WAT Pro.exe")


def _frozen() -> bool:
    return getattr(sys, "frozen", False)


def app_dir():
    """Folder of the installed program, or None in a dev checkout."""
    override = os.environ.get("WATPRO_APP_DIR")
    if override:
        return override
    if not _frozen():
        return None
    here = os.path.dirname(sys.executable)
    for folder in (os.path.join(os.path.dirname(here), "app"), here):
        for name in EXE_NAMES:
            if os.path.exists(os.path.join(folder, name)):
                return folder
    return os.path.join(os.path.dirname(here), "app")


def dev_python() -> str:
    """A checkout: the program runs with ITS venv (venv\\ at the repository
    root, with keyring and the rest), not with the launcher's own
    launcher\\venv, which only has what the launcher needs."""
    rel = ("venv", "Scripts", "python.exe") if sys.platform == "win32" else ("venv", "bin", "python")
    path = os.path.join(ROOT_DIR, *rel)
    return path if os.path.exists(path) else sys.executable


def program_argv(*args) -> list:
    override = os.environ.get("WATPRO_APP_EXE")
    if override:
        return [override, *args]
    folder = app_dir()
    if folder is None:
        return [dev_python(), os.path.join(ROOT_DIR, "run.py"), *args]
    for name in EXE_NAMES:
        path = os.path.join(folder, name)
        if os.path.exists(path):
            return [path, *args]
    return [os.path.join(folder, EXE_NAMES[0]), *args]


def command_line(*args) -> str:
    return subprocess.list2cmdline(program_argv(*args))


def _dev_version_field(name):
    """A field of src/version.py in a checkout — read as text: the launcher
    never imports the program's code."""
    import re
    try:
        with open(os.path.join(ROOT_DIR, "src", "version.py"), "r", encoding="utf-8") as f:
            text = f.read()
    except OSError:
        return None
    m = re.search(rf"^{name}\s*=\s*[\"']?([^\"'\s#]+)", text, re.M)
    return m.group(1) if m else None


def _version_json() -> dict:
    try:
        with open(os.path.join(app_dir(), "version.json"), "r", encoding="utf-8-sig") as f:  # PowerShell writes a BOM
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError, TypeError):
        return {}


def program_version() -> str:
    if app_dir() is None:
        return _dev_version_field("VERSION") or "?"
    return str(_version_json().get("version", "?"))


def program_api_version() -> int:
    """PROJECT_API of the installed program (0 = too old: no project commands)."""
    value = _dev_version_field("PROJECT_API") if app_dir() is None else _version_json().get("project_api")
    try:
        return int(value or 0)
    except (TypeError, ValueError):
        return 0


def changelog_text() -> str:
    candidates = [os.path.join(ROOT_DIR, "changelog.txt")]
    folder = app_dir()
    if folder:
        candidates.insert(0, os.path.join(folder, "changelog.txt"))
    for path in candidates:
        try:
            with open(path, "r", encoding="utf-8") as f:
                return f.read()
        except OSError:
            continue
    return ""


def start_program(*args):
    """Starts the program detached from the launcher (it keeps running after
    the launcher closes). Returns the Popen object."""
    argv = program_argv(*args)
    kwargs = {"close_fds": True}
    if sys.platform == "win32":
        kwargs["creationflags"] = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        kwargs["start_new_session"] = True
    return subprocess.Popen(argv, **kwargs)
