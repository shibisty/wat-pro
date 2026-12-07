"""
End-to-end: the program started the way Windows Task Scheduler starts it
(see scheduler/task_scheduler_bridge.py + core/launch.py): run.py by path,
with --project and --run-scenario. Each test gets its own data folder.
"""

import json
import os
import sqlite3
import subprocess
import sys
import uuid

import pytest

from src.core.launch import RUN_PY

pytestmark = pytest.mark.ui


def write_project(data_dir, name="P"):
    pid = str(uuid.uuid4())
    folder = data_dir / "projects" / pid
    (folder / "scenarios").mkdir(parents=True)
    (folder / "project.json").write_text(json.dumps({"id": pid, "name": name}), encoding="utf-8")
    return pid


def write_scenario(folder, url, steps):
    sid = str(uuid.uuid4())
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{sid}.json").write_text(json.dumps({
        "id": sid, "name": f"test {sid[:8]}", "url": url, "width": 800, "height": 600, "steps": steps,
    }), encoding="utf-8")
    return sid


def run(data_dir, *args):
    env = dict(os.environ, WATPRO_DATA_DIR=str(data_dir))
    # cwd deliberately NOT the repository: Task Scheduler starts in System32
    return subprocess.run([sys.executable, RUN_PY, *args], cwd=str(data_dir), env=env,
                          capture_output=True, text=True, timeout=120)


def collected(data_dir, sid):
    conn = sqlite3.connect(data_dir / "app_data.sqlite3")
    try:
        return [tuple(r) for r in conn.execute(
            "SELECT project_id, content_text FROM collected_data WHERE scenario_id = ? ORDER BY row_id", (sid,))]
    finally:
        conn.close()


GOOD_STEPS = [
    {"js": "document.title", "expected": "wat-test", "collect": True},
    {"js": "[innerWidth, innerHeight].join('x')", "expected": "800x600", "collect": True},
    {"js": "localStorage.getItem('token')", "expected": "abc", "collect": False},
]


def test_run_with_project_collects_into_that_project(tmp_path, http_server):
    pid = write_project(tmp_path)
    sid = write_scenario(tmp_path / "projects" / pid / "scenarios", f"{http_server}/index.html", GOOD_STEPS)
    proc = run(tmp_path, "--project", pid, "--run-scenario", sid)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert collected(tmp_path, sid) == [(pid, "wat-test"), (pid, "800x600")]


def test_old_task_without_project_still_runs(tmp_path, http_server):
    """Tasks created before projects: no --project, the project is found by scenario id."""
    write_project(tmp_path, "Other")
    pid = write_project(tmp_path, "Owner")
    sid = write_scenario(tmp_path / "projects" / pid / "scenarios", f"{http_server}/index.html", GOOD_STEPS[:1])
    proc = run(tmp_path, "--run-scenario", sid)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert collected(tmp_path, sid) == [(pid, "wat-test")]


def test_first_start_after_update_migrates_legacy_layout(tmp_path, http_server):
    """Data from a version before projects: scenarios/ in the data root."""
    sid = write_scenario(tmp_path / "scenarios", f"{http_server}/index.html", GOOD_STEPS[:1])
    proc = run(tmp_path, "--run-scenario", sid)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    projects = list((tmp_path / "projects").iterdir())
    assert len(projects) == 1
    assert (projects[0] / "scenarios" / f"{sid}.json").exists()
    assert collected(tmp_path, sid) == [(projects[0].name, "wat-test")]


def test_failed_expectation_exits_1_and_stops(tmp_path, http_server):
    pid = write_project(tmp_path)
    sid = write_scenario(tmp_path / "projects" / pid / "scenarios", f"{http_server}/index.html", [
        {"js": "document.title", "expected": "something else", "collect": False},
        {"js": "'never reached'", "expected": "", "collect": True},
    ])
    proc = run(tmp_path, "--project", pid, "--run-scenario", sid)
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert collected(tmp_path, sid) == []


def test_unknown_scenario_exits_1(tmp_path):
    write_project(tmp_path)
    assert run(tmp_path, "--run-scenario", "no-such-id").returncode == 1
