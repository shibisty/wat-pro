"""
The window side of the MCP live link (protocol: live_protocol.py). Every
WAT Pro window listens on WATPro.MCP.<project> unless started with
--mcp off. wat_mcp connects, sends one request, gets one answer.

What Claude can do in an open window (decided in the plan: run_js without
asking — the MCP client itself asks the user before calling a tool):
    ping, status, navigate, run_js (optionally awaiting a Promise),
    get_html, screenshot, get_log, open_scenario, play_scenario
Everything happens in the editor's browser — the same page the user sees.
"""

import base64
import itertools
import json

from PyQt6.QtCore import QObject, QTimer, QBuffer, QByteArray, QIODevice, QUrl
from PyQt6.QtNetwork import QLocalServer

from .live_protocol import server_name

MAX_HTML = 2_000_000
_ids = itertools.count(1)


class LiveBridge(QObject):
    def __init__(self, shell, project_id, parent=None):
        super().__init__(parent or shell)
        self.shell = shell
        self.project_id = project_id
        self.name = server_name(project_id)
        self.server = None
        self.handlers = {
            "ping": self._ping, "status": self._status, "navigate": self._navigate,
            "run_js": self._run_js, "get_html": self._get_html, "screenshot": self._screenshot,
            "get_log": self._get_log, "open_scenario": self._open_scenario,
            "play_scenario": self._play_scenario,
        }

    @property
    def editor(self):
        return self.shell.pages["scenario_editor"]

    def listen(self) -> bool:
        QLocalServer.removeServer(self.name)  # a stale socket file after a crash (Unix)
        self.server = QLocalServer(self)
        self.server.setSocketOptions(QLocalServer.SocketOption.UserAccessOption)
        self.server.newConnection.connect(self._on_connection)
        return self.server.listen(self.name)

    # ---------------- transport ----------------
    def _on_connection(self):
        while self.server.hasPendingConnections():
            conn = self.server.nextPendingConnection()
            conn.setProperty("buf", b"")
            conn.readyRead.connect(lambda c=conn: self._on_ready(c))
            conn.disconnected.connect(conn.deleteLater)
            if conn.bytesAvailable():
                # the request can arrive with the connection itself: readyRead
                # for it fired before we were listening, and won't fire again
                self._on_ready(conn)

    def _on_ready(self, conn):
        buf = conn.property("buf") + bytes(conn.readAll())
        while b"\n" in buf:
            line, buf = buf.split(b"\n", 1)
            self._dispatch(conn, line)
        conn.setProperty("buf", buf)

    def _dispatch(self, conn, line):
        try:
            req = json.loads(line.decode("utf-8"))
            rid, method, params = req.get("id"), req.get("method"), req.get("params") or {}
        except (ValueError, AttributeError):
            self._send(conn, {"id": None, "error": {"code": "protocol", "message": "bad JSON"}})
            return
        handler = self.handlers.get(method)
        if handler is None:
            self._send(conn, {"id": rid, "error": {"code": "unknown_method", "message": str(method)}})
            return
        done = []

        def reply(result=None, error=None, code="error"):
            if done:
                return
            done.append(1)
            msg = {"id": rid}
            if error is not None:
                msg["error"] = {"code": code, "message": str(error)}
            else:
                msg["result"] = result
            self._send(conn, msg)
        try:
            handler(params, reply)
        except Exception as e:  # a bug must not leave the client hanging
            reply(error=f"{type(e).__name__}: {e}", code="internal")

    def _send(self, conn, msg):
        try:
            data = json.dumps(msg, ensure_ascii=False, default=str) + "\n"
        except (TypeError, ValueError) as e:
            data = json.dumps({"id": msg.get("id"), "error": {"code": "internal", "message": str(e)}}) + "\n"
        if conn.state() == conn.LocalSocketState.ConnectedState:
            conn.write(data.encode("utf-8"))
            conn.flush()

    # ---------------- methods ----------------
    def _ping(self, params, reply):
        reply("pong")

    def _status(self, params, reply):
        ed = self.editor
        runner = getattr(ed, "_scenario_runner", None)
        project = self.shell.project() if hasattr(self.shell, "project") else {}
        reply({
            "project_id": self.project_id,
            "project_name": (project or {}).get("name"),
            "url": ed.web_view.url().toString(),
            "title": ed.web_view.title(),
            "scenario_id": getattr(ed, "current_scenario_id", None),
            "scenario_name": getattr(ed, "current_scenario_name", None) or None,
            "scenario_running": bool(runner and runner.running),
            "viewport": [ed.width_spin.value(), ed.height_spin.value()],
        })

    def _navigate(self, params, reply):
        url = (params.get("url") or "").strip()
        if not url:
            reply(error="url is required", code="invalid")
            return
        if "://" not in url and not url.startswith(("about:", "data:")):
            url = "https://" + url
        ed = self.editor
        page = ed.web_view.page()
        timer = QTimer(self)
        timer.setSingleShot(True)

        def finished(ok):
            timer.stop()
            try:
                page.loadFinished.disconnect(finished)
            except (TypeError, RuntimeError):
                pass
            reply({"ok": bool(ok), "url": ed.web_view.url().toString(), "title": ed.web_view.title()})

        def timed_out():
            try:
                page.loadFinished.disconnect(finished)
            except (TypeError, RuntimeError):
                pass
            reply({"ok": False, "timeout": True, "url": ed.web_view.url().toString()})

        page.loadFinished.connect(finished)
        timer.timeout.connect(timed_out)
        timer.start(int(params.get("timeout_ms") or 30000))
        ed.address_edit.setText(url)
        ed.web_view.load(QUrl(url))

    def _run_js(self, params, reply):
        code = params.get("code")
        if not isinstance(code, str) or not code.strip():
            reply(error="code is required", code="invalid")
            return
        page = self.editor.web_view.page()
        if not params.get("await_promise"):
            page.runJavaScript(code, lambda result: reply({"result": result}))
            return
        # runJavaScript doesn't wait for Promises: start it, park the outcome
        # on window, poll for it
        key = f"r{next(_ids)}"
        start = ("(() => { const box = (window.__watMcp = window.__watMcp || {});"
                 f" const key = {json.dumps(key)};"
                 f" try {{ Promise.resolve(eval({json.dumps(code)}))"
                 "   .then(v => { box[key] = {ok: true, v: v === undefined ? null : v}; },"
                 "         e => { box[key] = {ok: false, e: String(e && e.stack || e)}; }); }"
                 " catch (e) { box[key] = {ok: false, e: String(e && e.stack || e)}; } })()")
        check = (f"(() => {{ const b = window.__watMcp || {{}}; const r = b[{json.dumps(key)}];"
                 f" if (r === undefined) return null; delete b[{json.dumps(key)}];"
                 " try { return JSON.stringify(r); } catch (e) { return JSON.stringify({ok: true, v: String(r.v)}); } })()")
        deadline = int(params.get("timeout_ms") or 30000)
        waited = [0]

        def poll(_=None):
            def got(value):
                if value is None:
                    if waited[0] >= deadline:
                        reply(error="the Promise did not settle in time", code="timeout")
                        return
                    waited[0] += 100
                    QTimer.singleShot(100, poll)
                    return
                r = json.loads(value)
                if r.get("ok"):
                    reply({"result": r.get("v")})
                else:
                    reply(error=r.get("e"), code="js_error")
            page.runJavaScript(check, got)
        page.runJavaScript(start, poll)

    def _get_html(self, params, reply):
        limit = int(params.get("max_chars") or MAX_HTML)

        def got(html):
            html = html or ""
            reply({"html": html[:limit], "truncated": len(html) > limit, "length": len(html)})
        self.editor.web_view.page().runJavaScript(
            "document.documentElement ? document.documentElement.outerHTML : ''", got)

    def _screenshot(self, params, reply):
        pixmap = self.editor.web_view.grab()
        data = QByteArray()
        buf = QBuffer(data)
        buf.open(QIODevice.OpenModeFlag.WriteOnly)
        pixmap.save(buf, "PNG")
        reply({"png_base64": base64.b64encode(bytes(data)).decode("ascii"),
               "width": pixmap.width(), "height": pixmap.height()})

    def _get_log(self, params, reply):
        limit = max(1, min(int(params.get("limit") or 100), 2000))
        entries = list(getattr(self.editor, "log_entries", []))[-limit:]
        reply([{"level": level, "text": text} for text, level in entries])

    def _open_scenario(self, params, reply):
        from ..data import scenarios_repo
        sid = params.get("scenario_id")
        if not sid or scenarios_repo.get_scenario(sid) is None:
            reply(error=f"no scenario {sid}", code="not_found")
            return
        ed = self.editor
        if getattr(ed, "_scenario_runner", None) is not None and ed._scenario_runner.running:
            reply(error="a scenario is running in the window", code="busy")
            return
        ed._refresh_scenario_list()
        ed._load_scenario(sid)
        idx = ed.scenario_combo.findData(sid)
        if idx >= 0:
            ed.scenario_combo.setCurrentIndex(idx)
        reply({"scenario_id": sid, "scenario_name": ed.current_scenario_name})

    def _play_scenario(self, params, reply):
        ed = self.editor
        sid = params.get("scenario_id")
        if getattr(ed, "_scenario_runner", None) is not None and ed._scenario_runner.running:
            reply(error="a scenario is already running in the window", code="busy")
            return
        if sid:
            answered = []
            self._open_scenario({"scenario_id": sid}, lambda result=None, error=None, code="error":
                                answered.append((result, error, code)))
            if answered and answered[0][1] is not None:
                reply(error=answered[0][1], code=answered[0][2])
                return
        if not getattr(ed, "current_scenario_id", None) or not ed.steps:
            reply(error="no scenario with steps is open in the window", code="invalid")
            return
        start = len(ed.log_entries)
        listeners = ed.__dict__.setdefault("run_finished_listeners", [])
        timer = QTimer(self)
        timer.setSingleShot(True)

        def finished(success):
            timer.stop()
            if finished in listeners:
                listeners.remove(finished)
            reply({"success": bool(success),
                   "log": [{"level": lv, "text": tx} for tx, lv in ed.log_entries[start:]]})

        def timed_out():
            if finished in listeners:
                listeners.remove(finished)
            reply({"success": False, "timeout": True,
                   "log": [{"level": lv, "text": tx} for tx, lv in ed.log_entries[start:]]})

        listeners.append(finished)
        timer.timeout.connect(timed_out)
        timer.start(int(params.get("timeout_ms") or 300000))
        ed.play_scenario()
