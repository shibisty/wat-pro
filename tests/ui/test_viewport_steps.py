"""One scenario, phone and desktop: "kind": "viewport" steps (web/emulation.py)."""

import json
import os
import sqlite3
import subprocess
import sys

import pytest

from src.core.launch import RUN_PY
from src.data import scenarios_repo
from src.web import emulation

pytestmark = pytest.mark.ui

PROBE = ("JSON.stringify([innerWidth, innerHeight, navigator.maxTouchPoints, 'ontouchstart' in window, "
         "matchMedia('(pointer: coarse)').matches, matchMedia('(hover: none)').matches, "
         "/Mobile/.test(navigator.userAgent)])")


def steps():
    return [
        {"js": PROBE, "expected": json.dumps([800, 600, 0, False, False, False, False]).replace(" ", ""), "collect": True},
        {"kind": "viewport", "preset": "iphone_15", "width": 393, "height": 852, "mobile": True, "reload": True},
        {"js": PROBE, "expected": json.dumps([393, 852, 5, True, True, True, True]).replace(" ", ""), "collect": True},
        {"js": "document.title", "expected": "wat-test"},  # the page was reloaded and is usable
        {"kind": "viewport", "width": 1366, "height": 768, "mobile": False, "reload": True},
        {"js": PROBE, "expected": json.dumps([1366, 768, 0, False, False, False, False]).replace(" ", ""), "collect": True},
    ]


def test_normalize_and_describe():
    s = emulation.normalize({"kind": "viewport", "preset": "mobile_m"})
    assert (s["width"], s["height"], s["mobile"], s["reload"]) == (375, 667, True, True)
    assert emulation.normalize({"width": 1000, "height": 700, "preset": "mobile_m"})["width"] == 1000
    assert emulation.describe({"width": 1920, "height": 1080, "reload": False}) == "🖥 1920×1080"


def test_editor_run_switches_phone_and_desktop(shell, editor, qtbot, http_server):
    sid = scenarios_repo.create_scenario("views", steps(), url=f"{http_server}/index.html", width=800, height=600)
    editor._refresh_scenario_list()
    editor._load_scenario(sid)
    results = []
    lines = []
    orig = editor.log
    editor.log = lambda text, level="info": (lines.append((level, text)), orig(text, level))
    try:
        done = editor.t("log_scenario_success")
        stopped = editor.t("log_scenario_stopped").split("{")[0]
        editor.play_scenario()
        qtbot.waitUntil(lambda: any(t == done or t.startswith(stopped) for _l, t in lines), timeout=60000)
    finally:
        editor.log = orig
    assert any(t == done for _l, t in lines), "\n".join(t for _l, t in lines)[-2000:]
    # the editor ends on the last view; the next run starts from the scenario's own size
    assert (editor.width_spin.value(), editor.height_spin.value()) == (1366, 768)
    assert "📱 393×852" in editor.steps_list.item(1).text()
    scenarios_repo.delete_scenario(sid)


def test_headless_run_switches_too(tmp_path, http_server, monkeypatch):
    from src.core import project_context
    from src.data import projects_repo
    monkeypatch.setattr(projects_repo, "APP_DIR", str(tmp_path))
    monkeypatch.setattr(projects_repo, "PROJECTS_DIR", str(tmp_path / "projects"))
    pid = projects_repo.create_project("V")
    monkeypatch.setattr(project_context, "_current_id", pid)
    sid = scenarios_repo.create_scenario("v", steps(), url=f"{http_server}/index.html", width=800, height=600)
    env = dict(os.environ, WATPRO_DATA_DIR=str(tmp_path))
    proc = subprocess.run([sys.executable, RUN_PY, "--project", pid, "--run-scenario", sid], cwd=str(tmp_path),
                          env=env, capture_output=True, text=True, timeout=120)
    assert proc.returncode == 0, proc.stdout[-3000:] + proc.stderr[-2000:]
    conn = sqlite3.connect(tmp_path / "app_data.sqlite3")
    rows = [r[0] for r in conn.execute("SELECT content_text FROM collected_data ORDER BY row_id")]
    conn.close()
    assert [json.loads(r)[0] for r in rows] == [800, 393, 1366]


def test_viewport_dialog(qapp, qtbot):
    from src.widgets.viewport_dialog import ViewportStepDialog
    dlg = ViewportStepDialog({}, tr=lambda k: k)
    qtbot.addWidget(dlg)
    d = dlg.get_data()
    assert d["kind"] == "viewport" and (d["width"], d["height"], d["mobile"], d["preset"]) == (393, 852, True, "iphone_15")
    dlg.preset_combo.setCurrentIndex(dlg.preset_combo.findData("desktop"))
    assert (dlg.width_spin.value(), dlg.mobile_check.isChecked()) == (1920, False)
    dlg.width_spin.setValue(1700)  # edited by hand → custom
    dlg.ua_edit.setText("MyBot/1.0")
    d = dlg.get_data()
    assert "preset" not in d and d["width"] == 1700 and d["user_agent"] == "MyBot/1.0"
    # editing keeps extra fields, shows the saved values
    dlg2 = ViewportStepDialog({"kind": "viewport", "width": 500, "height": 900, "mobile": True, "reload": False,
                               "note": "x"}, tr=lambda k: k)
    qtbot.addWidget(dlg2)
    d2 = dlg2.get_data()
    assert (d2["width"], d2["reload"], d2["note"]) == (500, False, "x") and "preset" not in d2
