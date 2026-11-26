"""The launcher's wat_mcp (launcher/mcp_proxy.py): stdio session with Claude,
every request answered by a short program process."""

import io
import json
import os
import subprocess
import sys
import threading
import time

import pytest

from launcher import mcp_proxy

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def run_proxy(lines, runner):
    out = io.StringIO()
    p = mcp_proxy.Proxy(io.StringIO("".join(json.dumps(x) + "\n" for x in lines)), out, runner=runner)
    p.serve()
    return [json.loads(ln) for ln in out.getvalue().splitlines()], p


def test_forwards_requests_skips_notifications_answers_bad_lines():
    seen = []

    def runner(msg):
        seen.append(msg["method"])
        return {"jsonrpc": "2.0", "id": msg["id"], "result": {"echo": msg["method"]}}
    out = io.StringIO()
    p = mcp_proxy.Proxy(io.StringIO('{"jsonrpc":"2.0","id":1,"method":"initialize"}\n'
                                    '{"jsonrpc":"2.0","method":"notifications/initialized"}\n'
                                    'not json\n\n'
                                    '[{"jsonrpc":"2.0","id":2,"method":"tools/list"}]\n'), out, runner=runner)
    p.serve()
    replies = [json.loads(x) for x in out.getvalue().splitlines()]
    assert sorted(seen) == ["initialize", "tools/list"]
    by_id = {r["id"]: r for r in replies}
    assert by_id[1]["result"] == {"echo": "initialize"} and by_id[2]["result"] == {"echo": "tools/list"}
    assert by_id[None]["error"]["code"] == -32700


def test_requests_run_in_parallel_and_errors_become_responses():
    gate = threading.Event()

    def runner(msg):
        if msg["method"] == "slow":
            gate.wait(5)
            return {"jsonrpc": "2.0", "id": msg["id"], "result": "slow"}
        if msg["method"] == "boom":
            raise RuntimeError("bad")
        gate.set()
        return {"jsonrpc": "2.0", "id": msg["id"], "result": "fast"}
    replies, _ = run_proxy([{"jsonrpc": "2.0", "id": 1, "method": "slow"},
                            {"jsonrpc": "2.0", "id": 2, "method": "fast"},
                            {"jsonrpc": "2.0", "id": 3, "method": "boom"}], runner)
    order = [r["id"] for r in replies]
    assert order.index(2) < order.index(1)  # the fast one didn't wait for the slow one
    assert next(r for r in replies if r["id"] == 3)["error"]["message"] == "RuntimeError: bad"


def test_too_old_program_is_not_started():
    started = []
    p = mcp_proxy.Proxy(io.StringIO(), io.StringIO(), api_version=lambda: 1,
                        argv=lambda *a: started.append(a) or ["false"])
    r = p.forward({"jsonrpc": "2.0", "id": 7, "method": "tools/list"})
    assert started == [] and r["id"] == 7 and "too old" in r["error"]["message"]


def test_cancel_kills_the_request_process(tmp_path):
    """notifications/cancelled stops the program process of that request; no response follows."""
    sleeper = [sys.executable, "-c", "import time; time.sleep(30)"]
    out = io.StringIO()
    p = mcp_proxy.Proxy(io.StringIO(), out, api_version=lambda: 2, argv=lambda *a: sleeper)
    p.dispatch(json.dumps({"jsonrpc": "2.0", "id": 5, "method": "tools/call", "params": {}}))
    deadline = time.time() + 10
    while 5 not in p._procs and time.time() < deadline:
        time.sleep(0.05)
    p.dispatch(json.dumps({"jsonrpc": "2.0", "method": "notifications/cancelled", "params": {"requestId": 5}}))
    p.threads[0].join(10)
    assert not p.threads[0].is_alive() and out.getvalue() == ""


def test_real_session_through_the_program(tmp_path):
    """As Claude runs it: launcher_mcp.py ↔ JSON lines; each request runs the real program."""
    env = dict(os.environ, WATPRO_DATA_DIR=str(tmp_path))
    msgs = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize",
         "params": {"protocolVersion": "2025-06-18", "capabilities": {}, "clientInfo": {"name": "t", "version": "1"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/list"},
        {"jsonrpc": "2.0", "id": 3, "method": "tools/call",
         "params": {"name": "save_scenario", "arguments": {"project_id": "nope", "name": "x"}}},
    ]
    proc = subprocess.run([sys.executable, os.path.join(ROOT, "launcher_mcp.py")],
                          input="\n".join(json.dumps(m) for m in msgs) + "\n",
                          cwd=str(tmp_path), env=env, capture_output=True, text=True, encoding="utf-8", timeout=120)
    replies = {r["id"]: r for r in (json.loads(x) for x in proc.stdout.splitlines() if x.strip())}
    assert set(replies) == {1, 2, 3}, proc.stdout + proc.stderr
    assert replies[1]["result"]["serverInfo"]["name"] == "wat-pro"
    assert "live_run_js" in {t["name"] for t in replies[2]["result"]["tools"]}
    assert replies[3]["result"]["isError"] and "no project" in replies[3]["result"]["content"][0]["text"]
    assert not list(tmp_path.glob("watpro-mcp-*"))  # temp files cleaned (they live in the temp folder anyway)


def test_launcher_shows_how_to_connect(qtbot, qapp):
    from launcher.controller import LauncherController
    from launcher.settings_dialog import SettingsDialog
    from launcher import config as lc
    c = LauncherController(cfg=lc.defaults())
    dlg = SettingsDialog(c)
    qtbot.addWidget(dlg)
    titles = [dlg.tabs.tabText(i) for i in range(dlg.tabs.count())]
    assert c.t("launcher_settings_mcp") in titles
    cfg = json.loads(dlg.mcp_texts["launcher_mcp_desktop"].toPlainText())
    assert cfg["mcpServers"]["wat-pro"]["args"][-1].endswith("launcher_mcp.py")
