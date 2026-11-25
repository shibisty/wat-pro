"""
Project commands for the launcher — the launcher is a separate program and
never reads or writes project data itself; it asks the program:

    wat_pro.exe --list-projects                      --json-out <file>
    wat_pro.exe --get-project ID                     --json-out <file>
    wat_pro.exe --create-project NAME [--description TEXT]
    wat_pro.exe --update-project ID [--name NAME] [--description TEXT]
    wat_pro.exe --duplicate-project ID --name NAME
    wat_pro.exe --delete-project ID                  (to the trash; refused while it is open)
    wat_pro.exe --export-project ID --file PATH.watproj
    wat_pro.exe --import-project PATH.watproj
    common: --lang CODE (name of the default project on first start)

The answer is JSON — {"ok": true, "api": N, "result": ...} or
{"ok": false, "api": N, "error": {"code": ..., "message": ...}} — written to
--json-out (a windowed exe has no usable stdout), else printed. Exit code 0
on success, 1 on an error. Every command first runs the one-time move of
pre-project scenarios into a project, so the launcher (the first thing a
user starts) sees the same projects the program will open.

No window, no browser, no single-instance check: a GUI instance of the same
program may be running at the same time. PROJECT_API (src/version.py) is
bumped when this contract changes; the launcher reads it from version.json
before calling.

Error codes: usage | not_found | invalid | open (project open in a window) | io
"""

import argparse
import json
import os
import sys

COMMANDS = ("--list-projects", "--get-project", "--create-project", "--update-project",
            "--duplicate-project", "--delete-project", "--export-project", "--import-project")


class CliError(Exception):
    def __init__(self, code, message=""):
        super().__init__(message or code)
        self.code = code
        self.message = message or code


def is_command(argv) -> bool:
    return any(a.split("=", 1)[0] in COMMANDS for a in argv)


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise CliError("usage", message)


def build_parser():
    p = _Parser(prog="wat_pro", add_help=False)
    g = p.add_mutually_exclusive_group(required=True)
    g.add_argument("--list-projects", action="store_true")
    g.add_argument("--get-project", metavar="ID")
    g.add_argument("--create-project", metavar="NAME")
    g.add_argument("--update-project", metavar="ID")
    g.add_argument("--duplicate-project", metavar="ID")
    g.add_argument("--delete-project", metavar="ID")
    g.add_argument("--export-project", metavar="ID")
    g.add_argument("--import-project", metavar="FILE")
    p.add_argument("--name")
    p.add_argument("--description")
    p.add_argument("--file")
    p.add_argument("--lang")
    p.add_argument("--json-out", metavar="FILE")
    return p


def _parse(argv):
    ns, _unknown = build_parser().parse_known_args(argv)
    return ns


def _project_out(p: dict) -> dict:
    keys = ("id", "name", "description", "created_at", "updated_at", "last_opened_at", "scenario_count")
    return {k: p.get(k) for k in keys}


def _default_project_name(lang):
    from .core import i18n
    code = lang if lang in i18n.SUPPORTED_LANGUAGES else None
    if code is None:
        try:
            from .core.config import SETTINGS_PATH
            import configparser
            cp = configparser.ConfigParser()
            cp.read(SETTINGS_PATH, encoding="utf-8")
            saved = cp.get("profile", "language", fallback="")
            code = saved if saved in i18n.SUPPORTED_LANGUAGES else None
        except Exception:
            code = None
    if code is None:
        code = i18n.detect_system_language()
    return i18n.load_translations(code).get("default_project_name", "My scenarios")


def _prepare(lang):
    from .data import database, migrations
    conn = database.ensure_ready()
    try:
        migrations.migrate_to_projects(conn, _default_project_name(lang))
    finally:
        conn.close()


def _project_is_open(project_id) -> bool:
    from PyQt6.QtCore import QCoreApplication
    from PyQt6.QtNetwork import QLocalSocket
    from .core.single_instance import server_name, CONNECT_TIMEOUT_MS
    _app = QCoreApplication.instance() or QCoreApplication([])  # noqa: F841
    sock = QLocalSocket()
    sock.connectToServer(server_name(project_id))
    if sock.waitForConnected(CONNECT_TIMEOUT_MS):
        sock.disconnectFromServer()
        return True
    return False


def _existing(project_id):
    from .data import projects_repo
    p = projects_repo.get_project(project_id)
    if p is None:
        raise CliError("not_found", f"no project {project_id}")
    return p


def run(ns):
    from .data import projects_repo
    _prepare(ns.lang)
    try:
        if ns.list_projects:
            return [_project_out(p) for p in projects_repo.list_projects()]
        if ns.get_project:
            _existing(ns.get_project)
            return next(_project_out(p) for p in projects_repo.list_projects() if p["id"] == ns.get_project)
        if ns.create_project is not None:
            pid = projects_repo.create_project(ns.create_project, ns.description or "")
            return _project_out(dict(projects_repo.get_project(pid), scenario_count=0))
        if ns.update_project:
            _existing(ns.update_project)
            fields = {}
            if ns.name is not None:
                fields["name"] = ns.name
            if ns.description is not None:
                fields["description"] = ns.description
            return _project_out(projects_repo.update_project(ns.update_project, **fields))
        if ns.duplicate_project:
            _existing(ns.duplicate_project)
            if not (ns.name or "").strip():
                raise CliError("invalid", "--name is required")
            return {"id": projects_repo.duplicate_project(ns.duplicate_project, ns.name)}
        if ns.delete_project:
            _existing(ns.delete_project)
            if _project_is_open(ns.delete_project):
                raise CliError("open", "the project is open in a window")
            return {"trash": projects_repo.delete_project(ns.delete_project)}
        if ns.export_project:
            _existing(ns.export_project)
            if not ns.file:
                raise CliError("invalid", "--file is required")
            projects_repo.export_project(ns.export_project, ns.file)
            return {"file": os.path.abspath(ns.file)}
        if ns.import_project:
            return {"id": projects_repo.import_project(ns.import_project)}
    except ValueError as e:
        raise CliError("invalid", str(e))
    except OSError as e:
        raise CliError("io", str(e))
    raise CliError("usage", "no command")


def _write(answer, json_out):
    text = json.dumps(answer, ensure_ascii=False)
    if json_out:
        tmp = json_out + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            f.write(text)
        os.replace(tmp, json_out)
    elif sys.stdout is not None:
        print(text)


def main(argv) -> int:
    from .version import PROJECT_API
    json_out = None
    try:
        ns = _parse(argv)
        json_out = ns.json_out
        answer = {"ok": True, "api": PROJECT_API, "result": run(ns)}
    except CliError as e:
        answer = {"ok": False, "api": PROJECT_API, "error": {"code": e.code, "message": e.message}}
    except Exception as e:  # never die without an answer: the launcher waits for one
        answer = {"ok": False, "api": PROJECT_API, "error": {"code": "io", "message": f"{type(e).__name__}: {e}"}}
    if json_out is None:
        for i, a in enumerate(argv):  # parse failed: still find where to answer
            if a == "--json-out" and i + 1 < len(argv):
                json_out = argv[i + 1]
            elif a.startswith("--json-out="):
                json_out = a.split("=", 1)[1]
    _write(answer, json_out)
    return 0 if answer["ok"] else 1
