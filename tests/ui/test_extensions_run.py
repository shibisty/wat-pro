"""
Extensions in real runs: headless (as Task Scheduler starts it) and in the
editor window. The fixture extension counts page loads in
chrome.storage.local, so "is the saved data carried over" is a number.
"""

import json
import os
import pathlib
import subprocess
import sys
import uuid

import pytest

from src.core.launch import RUN_PY

pytestmark = pytest.mark.ui

FIXTURE = pathlib.Path(__file__).resolve().parent.parent / "fixtures" / "extensions" / "counter"

COUNTER_STEPS = [
    {"js": "document.documentElement.dataset.watCounter", "expected": "", "collect": True,
     "wait_for_selector": "html[data-wat-counter]", "wait_timeout_ms": 10000},
    {"js": "document.documentElement.dataset.watBg || ''", "expected": "", "collect": True,
     "wait_for_selector": "html[data-wat-bg]", "wait_timeout_ms": 10000},
]


def setup_project(data_dir, monkeypatch):
    """Creates a project with the counter extension via the real repository."""
    from src.data import projects_repo, extensions_repo
    monkeypatch.setattr(projects_repo, "APP_DIR", str(data_dir))
    monkeypatch.setattr(projects_repo, "PROJECTS_DIR", str(data_dir / "projects"))
    pid = projects_repo.create_project("Ext")
    ext = extensions_repo.add_from_folder(pid, str(FIXTURE))
    return pid, ext


def write_scenario(data_dir, pid, url, **extra):
    sid = str(uuid.uuid4())
    folder = data_dir / "projects" / pid / "scenarios"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{sid}.json").write_text(json.dumps(dict({
        "id": sid, "name": "ext run", "url": url, "width": 800, "height": 600, "steps": COUNTER_STEPS,
    }, **extra)), encoding="utf-8")
    return sid


def run(data_dir, *args):
    env = dict(os.environ, WATPRO_DATA_DIR=str(data_dir), XDG_DATA_HOME=str(data_dir / "xdg"))
    return subprocess.run([sys.executable, RUN_PY, *args], cwd=str(data_dir), env=env,
                          capture_output=True, text=True, timeout=150)


def collected(data_dir, sid):
    import sqlite3
    conn = sqlite3.connect(data_dir / "app_data.sqlite3")
    try:
        return [r[0] for r in conn.execute(
            "SELECT content_text FROM collected_data WHERE scenario_id = ? ORDER BY row_id", (sid,))]
    finally:
        conn.close()


def test_headless_run_keeps_extension_data_per_scenario(tmp_path, http_server, monkeypatch):
    pid, ext = setup_project(tmp_path, monkeypatch)
    sid = write_scenario(tmp_path, pid, f"{http_server}/index.html")
    other = write_scenario(tmp_path, pid, f"{http_server}/index.html")
    for _ in range(2):
        proc = run(tmp_path, "--project", pid, "--run-scenario", sid)
        assert proc.returncode == 0, proc.stdout + proc.stderr
    proc = run(tmp_path, "--project", pid, "--run-scenario", other)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert collected(tmp_path, sid) == ["1", "bg-ok", "2", "bg-ok"]
    assert collected(tmp_path, other) == ["1", "bg-ok"]  # its own data
    saved = tmp_path / "projects" / pid / "extension_data" / "scenarios" / sid / "Local Extension Settings" / ext["id"]
    assert saved.is_dir()
    # the throw-away profiles are gone (removed now or at the next start)
    runs = tmp_path / "xdg"
    leftovers = [p for p in runs.rglob("wat-runs/*") if p.parent.name == "wat-runs"]
    assert len(leftovers) <= 1


def test_headless_fresh_and_project_modes_and_disabled(tmp_path, http_server, monkeypatch):
    pid, ext = setup_project(tmp_path, monkeypatch)
    fresh = write_scenario(tmp_path, pid, f"{http_server}/index.html", extension_data="fresh")
    shared_a = write_scenario(tmp_path, pid, f"{http_server}/index.html", extension_data="project")
    shared_b = write_scenario(tmp_path, pid, f"{http_server}/index.html", extension_data="project")
    off = write_scenario(tmp_path, pid, f"{http_server}/index.html", extensions={ext["id"]: False},
                         steps=[{"js": "String(document.documentElement.dataset.watCounter)",
                                 "expected": "undefined", "collect": True, "delay_ms": 1500}])
    for sid in (fresh, fresh, shared_a, shared_b, off):
        proc = run(tmp_path, "--project", pid, "--run-scenario", sid)
        assert proc.returncode == 0, proc.stdout + proc.stderr
    assert collected(tmp_path, fresh)[::2] == ["1", "1"]
    assert collected(tmp_path, shared_a)[0] == "1" and collected(tmp_path, shared_b)[0] == "2"
    assert collected(tmp_path, off) == ["undefined"]
