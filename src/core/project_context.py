"""
The project this process works with. A WAT Pro process always runs with
exactly one project (`--project <id>`, chosen in the launcher); every
scenario read/write, collected data row and scheduled job belongs to it.

Set once at startup (AppShell / headless run) via set_current(); the
repositories read it from here instead of having the project threaded
through every call.
"""

import os

_current_id = None


class NoProjectSelected(RuntimeError):
    pass


def set_current(project_id):
    global _current_id
    _current_id = project_id


def current_id():
    return _current_id


def require_current_id() -> str:
    if not _current_id:
        raise NoProjectSelected("No project selected — start the app with --project <id>")
    return _current_id


def scenarios_dir() -> str:
    from ..data import projects_repo  # local import: projects_repo imports config only
    return projects_repo.scenarios_dir(require_current_id())


def project_dir() -> str:
    from ..data import projects_repo
    return projects_repo.project_dir(require_current_id())
