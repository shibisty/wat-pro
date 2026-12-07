"""wat_mcp: the JSON-RPC layer and the data tools (no window needed)."""

import json
import os
import subprocess
import sys

import pytest

from src.mcp import server, tools
from src.data import scenarios_repo, variables_repo, collected_data_repo, database


def rpc(method, params=None, mid=1):
    msg = {"jsonrpc": "2.0", "method": method, "params": params or {}}
    if mid is not None:
        msg["id"] = mid
    return server.handle(msg)


def call(tool, **args):
    res = rpc("tools/call", {"name": tool, "arguments": args})["result"]
    text = res["content"][0]["text"]
    return res.get("isError", False), (text if res.get("isError") else json.loads(text))


@pytest.fixture
def db(app_dir, monkeypatch, tmp_path):
    monkeypatch.setattr(database, "DB_PATH", str(tmp_path / "db.sqlite3"))
    monkeypatch.setattr("src.mcp.live_protocol.is_open", lambda pid: False)


def test_initialize_and_lists():
    init = rpc("initialize", {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t"}})
    r = init["result"]
    assert r["protocolVersion"] == "2025-06-18" and "tools" in r["capabilities"] and r["serverInfo"]["name"] == "wat-pro"
    assert rpc("initialize", {"protocolVersion": "1999-01-01"})["result"]["protocolVersion"] == server.SUPPORTED[0]
    assert rpc("notifications/initialized", mid=None) is None
    assert rpc("ping")["result"] == {}
    names = [t["name"] for t in rpc("tools/list")["result"]["tools"]]
    assert {"list_projects", "save_scenario", "run_scenario", "live_run_js", "live_screenshot"} <= set(names)
    for t in rpc("tools/list")["result"]["tools"]:
        assert t["inputSchema"]["type"] == "object" and t["description"]
    assert rpc("nope/method")["error"]["code"] == -32601
    assert rpc("tools/call", {"name": "nope"})["result"]["isError"]


def test_scenario_tools(db, project):
    err, projects = call("list_projects")
    assert not err and [p["id"] for p in projects] == [project] and projects[0]["open_in_window"] is False
    err, msg = call("list_scenarios", project_id="missing")
    assert err and "no project" in msg
    err, made = call("save_scenario", project_id=project, name="Login", url="https://{{host}}/",
                     steps=[{"js": "document.title", "expected": "Shop", "save_as": "t"}])
    assert not err and made["created"]
    sid = made["scenario_id"]
    err, s = call("get_scenario", project_id=project, scenario_id=sid)
    assert s["url"] == "https://{{host}}/" and s["steps"][0]["save_as"] == "t"
    err, _ = call("save_scenario", project_id=project, scenario_id=sid, width=375, height=812,
                  variable_group="g1")
    s = scenarios_repo.get_scenario(sid)
    assert (s["width"], s["height"], s["variable_group"], s["name"], len(s["steps"])) == (375, 812, "g1", "Login", 1)
    err, lst = call("list_scenarios", project_id=project)
    assert lst[0]["steps"] == 1 and lst[0]["variable_group"] == "g1"
    for bad in ([{"expected": "x"}], "nope", [{"js": "1", "expected": 5}]):
        err, msg = call("save_scenario", project_id=project, scenario_id=sid, steps=bad)
        assert err
    assert call("save_scenario", project_id=project)[0]  # a new scenario needs a name


def test_variables_and_collected(db, project):
    g = variables_repo.new_group("Stage", [{"key": "host", "value": "x.test", "enabled": True},
                                           {"key": "pw", "value": "hunter2", "enabled": True, "secret": True}])
    variables_repo.save(project, {"default_group": g["id"], "groups": [g]})
    err, v = call("list_variables", project_id=project)
    assert v["groups"][0]["default"] and "hunter2" not in json.dumps(v)
    sid = scenarios_repo.create_scenario("s", [])
    conn = database.ensure_ready()
    for text in ("a", "b", "c"):
        collected_data_repo.insert_row(conn, sid, text, project_id=project)
    conn.close()
    err, rows = call("get_collected_data", project_id=project, scenario_id=sid, limit=2)
    assert rows["total"] == 3 and [r["content_text"] for r in rows["rows"]] == ["c", "b"]


def test_live_tools_without_window(db, project):
    err, msg = call("live_status")
    assert err and "no WAT Pro window" in msg


def test_stdio_process_speaks_mcp_and_has_no_qt(tmp_path):
    """As Claude starts it: a separate process, JSON-RPC lines over stdio."""
    env = dict(os.environ, WATPRO_DATA_DIR=str(tmp_path))
    msgs = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize",
         "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {"name": "list_projects", "arguments": {}}},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/list"},
    ]
    code = "import runpy, sys; sys.argv=['x']; " \
           "import src.mcp.server as s; s.main(); " \
           "print('QT' if any(m.startswith('PyQt6') for m in sys.modules) else 'NOQT', file=sys.stderr)"
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    proc = subprocess.run([sys.executable, "-c", code], input="\n".join(json.dumps(m) for m in msgs) + "\n",
                          cwd=root, env=env, capture_output=True, text=True, encoding="utf-8", timeout=60)
    lines = [json.loads(ln) for ln in proc.stdout.splitlines() if ln.strip()]
    assert [m["id"] for m in lines] == [1, 2, 3], proc.stdout + proc.stderr
    assert json.loads(lines[1]["result"]["content"][0]["text"]) == []
    assert "NOQT" in proc.stderr  # the MCP server stays small: no Qt


def test_save_scenario_accepts_viewport_steps(db, project):
    err, made = call("save_scenario", project_id=project, name="Views", steps=[
        {"kind": "viewport", "preset": "iphone_15"}, {"js": "innerWidth", "expected": "393"},
        {"kind": "viewport", "width": 1366, "height": 768, "mobile": False}])
    assert not err and len(scenarios_repo.get_scenario(made["scenario_id"])["steps"]) == 3
    err, msg = call("save_scenario", project_id=project, name="Bad", steps=[{"kind": "viewport"}])
    assert err and "preset" in msg
