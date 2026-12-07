"""The project commands the launcher calls (src/project_cli.py), in-process
and as a real process the way the launcher starts it."""

import json
import os
import subprocess
import sys
import zipfile

import pytest

from src import project_cli
from src.core.launch import RUN_PY
from src.data import projects_repo
from src.version import PROJECT_API


@pytest.fixture
def cli(app_dir, tmp_path, monkeypatch):
    import src.data.database as database
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "db.sqlite3"), raising=False)
    monkeypatch.setattr(project_cli, "_project_is_open", lambda pid: False)

    def call(*args):
        out = tmp_path / "answer.json"
        code = project_cli.main([*args, "--json-out", str(out)])
        answer = json.loads(out.read_text(encoding="utf-8"))
        assert answer["api"] == PROJECT_API
        assert code == (0 if answer["ok"] else 1)
        return answer
    return call


def test_is_command():
    assert project_cli.is_command(["--list-projects"])
    assert project_cli.is_command(["--lang", "ru", "--delete-project=abc"])
    assert not project_cli.is_command(["--project", "x", "--page", "editor"])


def test_list_creates_default_project_on_first_start(cli):
    answer = cli("--list-projects", "--lang", "ru")
    from src.core.i18n import load_translations
    assert answer["ok"]
    assert [p["name"] for p in answer["result"]] == [load_translations("ru")["default_project_name"]]
    assert answer["result"][0]["scenario_count"] == 0


def test_crud_cycle(cli, tmp_path):
    created = cli("--create-project", "Shop", "--description", "e2e")["result"]
    assert (created["name"], created["description"], created["scenario_count"]) == ("Shop", "e2e", 0)
    pid = created["id"]
    assert cli("--get-project", pid)["result"]["name"] == "Shop"
    assert cli("--update-project", pid, "--name", "Shop 2")["result"]["name"] == "Shop 2"
    dup = cli("--duplicate-project", pid, "--name", "Copy")["result"]["id"]
    names = {p["name"] for p in cli("--list-projects")["result"]}
    assert {"Shop 2", "Copy"} <= names
    file = tmp_path / "p.watproj"
    assert cli("--export-project", pid, "--file", str(file))["ok"] and zipfile.is_zipfile(file)
    imported = cli("--import-project", str(file))["result"]["id"]
    assert imported not in (pid, dup) and projects_repo.get_project(imported)["name"] == "Shop 2"
    trash = cli("--delete-project", dup)["result"]["trash"]
    assert os.path.isdir(trash) and projects_repo.get_project(dup) is None


def test_errors(cli, monkeypatch, tmp_path):
    assert cli("--get-project", "nope")["error"]["code"] == "not_found"
    assert cli("--create-project", "  ")["error"]["code"] == "invalid"
    pid = cli("--create-project", "A")["result"]["id"]
    assert cli("--duplicate-project", pid)["error"]["code"] == "invalid"
    assert cli("--export-project", pid)["error"]["code"] == "invalid"
    bad = tmp_path / "bad.watproj"
    bad.write_bytes(b"not a zip")
    assert cli("--import-project", str(bad))["ok"] is False
    monkeypatch.setattr(project_cli, "_project_is_open", lambda p: p == pid)
    assert cli("--delete-project", pid)["error"]["code"] == "open"
    assert projects_repo.get_project(pid) is not None
    # two commands at once = usage error, still answered
    assert cli("--list-projects", "--delete-project", pid)["error"]["code"] == "usage"


def test_real_process_without_window(tmp_path):
    """As the launcher runs it: a separate process, no display needed, answer in a file."""
    out = tmp_path / "a.json"
    env = dict(os.environ, WATPRO_DATA_DIR=str(tmp_path / "data"))
    env.pop("QT_QPA_PLATFORM", None)  # no window may be needed at all
    proc = subprocess.run([sys.executable, RUN_PY, "--create-project", "Real", "--json-out", str(out)],
                          cwd=str(tmp_path), env=env, capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0, proc.stderr
    answer = json.loads(out.read_text(encoding="utf-8"))
    assert answer["ok"] and answer["result"]["name"] == "Real"
    assert (tmp_path / "data" / "projects" / answer["result"]["id"] / "project.json").exists()
