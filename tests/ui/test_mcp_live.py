"""wat_mcp ↔ an open window: the live bridge with the real editor.
The MCP side is blocking, so it runs in a thread while Qt's loop runs here."""

import base64
import json
import threading

import pytest

from src.data import scenarios_repo
from src.mcp import live_protocol, tools
from src.mcp.live_bridge import LiveBridge

pytestmark = pytest.mark.ui


@pytest.fixture
def bridge(shell):
    b = LiveBridge(shell, shell.project_id)
    assert b.listen()
    yield b
    b.server.close()
    b.deleteLater()


def in_thread(qtbot, fn, timeout=30000):
    box = {}

    def run():
        try:
            box["value"] = fn()
        except Exception as e:  # handed to the test thread
            box["error"] = e
    t = threading.Thread(target=run, daemon=True)
    t.start()
    qtbot.waitUntil(lambda: not t.is_alive(), timeout=timeout)
    if "error" in box:
        raise box["error"]
    return box["value"]


def tool(qtbot, name, timeout=30000, **args):
    res = in_thread(qtbot, lambda: tools.call_tool(name, args), timeout)
    if res.get("isError"):
        return True, res["content"][0]["text"]
    first = res["content"][0]
    return False, (first if first["type"] == "image" else json.loads(first["text"]))


def test_ping_status_and_unknown(bridge, shell, editor, qtbot):
    pid = shell.project_id
    assert in_thread(qtbot, lambda: live_protocol.call(pid, "ping")) == "pong"
    with pytest.raises(live_protocol.LiveError) as e:
        in_thread(qtbot, lambda: live_protocol.call(pid, "nope"))
    assert e.value.code == "unknown_method"
    err, st = tool(qtbot, "live_status")  # one window → no project_id needed
    assert not err and st["project_id"] == pid and "viewport" in st
    err, wins = tool(qtbot, "live_windows")
    assert [w["project_id"] for w in wins] == [pid]
    err, projects = tool(qtbot, "list_projects")
    assert any(p["id"] == pid and p["open_in_window"] for p in projects)
    with pytest.raises(live_protocol.LiveError) as e:
        live_protocol.call("no-such-project", "ping", timeout=2)
    assert e.value.code == "not_running"


def test_navigate_js_html_screenshot_log(bridge, shell, editor, qtbot, http_server):
    err, nav = tool(qtbot, "live_navigate", url=f"{http_server}/index.html")
    assert not err and nav["ok"] and nav["title"] == "wat-test"
    err, r = tool(qtbot, "live_run_js", code="document.title + ':' + (1 + 1)")
    assert r == {"result": "wat-test:2"}
    err, r = tool(qtbot, "live_run_js", code="new Promise(r => setTimeout(() => r({a: [1, 2]}), 150))",
                  await_promise=True)
    assert r == {"result": {"a": [1, 2]}}
    err, msg = tool(qtbot, "live_run_js", code="Promise.reject(new Error('boom'))", await_promise=True)
    assert err and "boom" in msg
    err, msg = tool(qtbot, "live_run_js", code="")
    assert err and "code is required" in msg
    err, h = tool(qtbot, "live_get_html", max_chars=50)
    assert h["truncated"] and h["html"].startswith("<html") and len(h["html"]) == 50
    err, img = tool(qtbot, "live_screenshot")
    assert img["type"] == "image" and base64.b64decode(img["data"])[:8] == b"\x89PNG\r\n\x1a\n"
    editor.log("hello from the log", "ok")
    err, log = tool(qtbot, "live_get_log", limit=3)
    assert log[-1] == {"level": "ok", "text": "hello from the log"}


def test_open_play_and_reload_after_save(bridge, shell, editor, qtbot, http_server):
    pid = shell.project_id
    sid = scenarios_repo.create_scenario("mcp live", [{"js": "document.title", "expected": "wat-test"}],
                                         url=f"{http_server}/index.html", width=800, height=600)
    err, opened = tool(qtbot, "live_open_scenario", scenario_id=sid)
    assert not err and editor.current_scenario_id == sid
    # Claude changes the scenario on disk → the window showing it reloads it
    err, saved = tool(qtbot, "save_scenario", project_id=pid, scenario_id=sid,
                      steps=[{"js": "document.title", "expected": "wat-test"},
                             {"js": "location.pathname", "expected": "/index.html"}])
    assert saved["reloaded_in_window"] and len(editor.steps) == 2
    err, run = tool(qtbot, "live_play_scenario", timeout=60000)
    assert not err and run["success"] is True
    assert any(line["text"] == shell.t("log_scenario_success") for line in run["log"])
    err, msg = tool(qtbot, "live_open_scenario", scenario_id="nope")
    assert err and "not_found" in msg
    scenarios_repo.delete_scenario(sid)


def test_run_scenario_headless_tool(tmp_path, http_server, monkeypatch, qtbot):
    """run_scenario starts the program headless and reports the log and new rows."""
    from src.core import project_context
    from src.data import projects_repo
    monkeypatch.setenv("WATPRO_DATA_DIR", str(tmp_path))
    monkeypatch.setattr(projects_repo, "APP_DIR", str(tmp_path))
    monkeypatch.setattr(projects_repo, "PROJECTS_DIR", str(tmp_path / "projects"))
    import src.data.database as database
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "app_data.sqlite3"))
    monkeypatch.setattr(project_context, "_current_id", None)
    pid = projects_repo.create_project("Headless")
    project_context.set_current(pid)
    sid = scenarios_repo.create_scenario("h", [{"js": "document.title", "expected": "wat-test", "collect": True}],
                                         url=f"{http_server}/index.html", width=800, height=600)
    res = tools.call_tool("run_scenario", {"project_id": pid, "scenario_id": sid, "timeout_s": 120})
    out = json.loads(res["content"][0]["text"])
    assert out["success"] and out["exit_code"] == 0
    assert [r["content_text"] for r in out["collected"]] == ["wat-test"]


def test_mcp_dialog_shows_working_config(shell, qtbot):
    import sys
    from PyQt6.QtWidgets import QApplication
    from src.widgets import mcp_dialog
    dlg = mcp_dialog.McpDialog(shell.t, live_enabled=False, parent=shell)
    qtbot.addWidget(dlg)
    cfg = json.loads(dlg.desktop_text.toPlainText())
    entry = cfg["mcpServers"]["wat-pro"]
    # Claude starts the LAUNCHER's wat_mcp (it stays running; app/ must stay free for updates)
    assert entry["args"][0].endswith("launcher_mcp.py")
    assert dlg.code_text.toPlainText().startswith("claude mcp add wat-pro -- ")
    copy = [b for b in dlg.findChildren(type(dlg.findChild(__import__("PyQt6.QtWidgets").QtWidgets.QPushButton)))
            if b.text() == shell.t("btn_copy")][0]
    copy.click()
    assert json.loads(QApplication.clipboard().text()) == cfg
