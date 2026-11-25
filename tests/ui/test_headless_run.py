"""
End-to-end: `python -m src.main --run-scenario <id>` — exactly how Windows
Task Scheduler starts a scheduled run (see scheduler/task_scheduler_bridge.py).
"""

import json
import os
import sqlite3
import subprocess
import sys
import uuid

import pytest

pytestmark = pytest.mark.ui

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def make_scenario(data_dir, url, steps):
    sid = str(uuid.uuid4())
    folder = data_dir / "scenarios"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / f"{sid}.json").write_text(json.dumps({
        "id": sid, "name": f"test {sid[:8]}", "url": url, "width": 800, "height": 600,
        "steps": steps,
    }), encoding="utf-8")
    return sid


def run_headless(sid, data_dir):
    env = dict(os.environ, WATPRO_DATA_DIR=str(data_dir))
    return subprocess.run(
        [sys.executable, "-m", "src.main", "--run-scenario", sid],
        cwd=ROOT, env=env, capture_output=True, text=True, timeout=120,
    )


def collected(data_dir, sid):
    conn = sqlite3.connect(data_dir / "app_data.sqlite3")
    try:
        return [r[0] for r in conn.execute(
            "SELECT content_text FROM collected_data WHERE scenario_id = ? ORDER BY row_id", (sid,))]
    finally:
        conn.close()


def test_successful_run_collects_data_and_exits_0(data_dir, http_server):
    sid = make_scenario(data_dir, f"{http_server}/index.html", [
        {"js": "document.title", "expected": "wat-test", "collect": True},
        {"js": "[innerWidth, innerHeight].join('x')", "expected": "800x600", "collect": True},
        {"js": "localStorage.getItem('token')", "expected": "abc", "collect": False},
    ])
    proc = run_headless(sid, data_dir)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert collected(data_dir, sid) == ["wat-test", "800x600"]


def test_failed_expectation_exits_1_and_stops(data_dir, http_server):
    sid = make_scenario(data_dir, f"{http_server}/index.html", [
        {"js": "document.title", "expected": "something else", "collect": False},
        {"js": "'never reached'", "expected": "", "collect": True},
    ])
    proc = run_headless(sid, data_dir)
    assert proc.returncode == 1, proc.stdout + proc.stderr
    assert collected(data_dir, sid) == []


def test_unknown_scenario_exits_1(data_dir):
    proc = run_headless("no-such-id", data_dir)
    assert proc.returncode == 1
