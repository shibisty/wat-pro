"""
The link between wat_mcp (the MCP server Claude starts) and an OPEN WAT Pro
window: a local socket per project — on Windows the named pipe
\\\\.\\pipe\\WATPro.MCP.<project>, elsewhere a Unix socket in the temp folder
(that's where Qt's QLocalServer puts them). Only the same user can connect.

Messages are one JSON object per line:
    → {"id": 1, "method": "run_js", "params": {...}}
    ← {"id": 1, "result": ...}   or   {"id": 1, "error": {"code": ..., "message": ...}}

This module has no Qt: the MCP server stays small. The window side is
live_bridge.py.
"""

import json
import os
import re
import socket
import sys
import tempfile
import time

PREFIX = "WATPro.MCP."


def server_name(project_id: str) -> str:
    return PREFIX + re.sub(r"[^A-Za-z0-9_.-]", "_", project_id or "default")


class LiveError(Exception):
    """code: not_running | timeout | protocol | <error code from the window>"""

    def __init__(self, code, message=""):
        super().__init__(f"{code}: {message}" if message else code)
        self.code = code
        self.message = message or code


class _Conn:
    def __init__(self, name, timeout):
        self.deadline = time.monotonic() + timeout
        if sys.platform == "win32":
            path = r"\\.\pipe" + "\\" + name
            while True:
                try:
                    self.f = open(path, "r+b", buffering=0)
                    break
                except FileNotFoundError:
                    raise LiveError("not_running", "no WAT Pro window with this project")
                except OSError:  # ERROR_PIPE_BUSY: another client right now
                    if time.monotonic() > self.deadline:
                        raise LiveError("timeout", "the window is busy")
                    time.sleep(0.05)
            self.sock = None
        else:
            path = os.path.join(tempfile.gettempdir(), name)
            self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            self.sock.settimeout(timeout)
            try:
                self.sock.connect(path)
            except OSError:
                self.sock.close()
                raise LiveError("not_running", "no WAT Pro window with this project")
            self.f = None

    def send(self, data: bytes):
        if self.sock is not None:
            self.sock.sendall(data)
        else:
            self.f.write(data)

    def readline(self) -> bytes:
        buf = b""
        while not buf.endswith(b"\n"):
            remaining = self.deadline - time.monotonic()
            if remaining <= 0:
                raise LiveError("timeout", "the window did not answer in time")
            if self.sock is not None:
                self.sock.settimeout(remaining)
                try:
                    chunk = self.sock.recv(65536)
                except socket.timeout:
                    raise LiveError("timeout", "the window did not answer in time")
            else:
                chunk = self._pipe_read(remaining)
            if not chunk:
                raise LiveError("protocol", "the window closed the connection")
            buf += chunk
        return buf

    def _pipe_read(self, timeout):
        """A pipe read can't time out on its own: read in a helper thread;
        a window that stopped answering gets the pipe closed under it."""
        import threading
        box = {}

        def run():
            try:
                box["data"] = self.f.read(65536)
            except OSError as e:
                box["error"] = e
        t = threading.Thread(target=run, daemon=True)
        t.start()
        t.join(timeout)
        if t.is_alive():
            self.close()
            raise LiveError("timeout", "the window did not answer in time")
        if "error" in box:
            raise LiveError("protocol", str(box["error"]))
        return box.get("data", b"")

    def close(self):
        try:
            (self.sock or self.f).close()
        except OSError:
            pass


def call(project_id: str, method: str, params: dict = None, timeout: float = 30.0):
    """One request to the window of this project; returns its result."""
    conn = _Conn(server_name(project_id), timeout)
    try:
        conn.send((json.dumps({"id": 1, "method": method, "params": params or {}}) + "\n").encode("utf-8"))
        try:
            answer = json.loads(conn.readline().decode("utf-8"))
        except ValueError:
            raise LiveError("protocol", "not a JSON answer")
    finally:
        conn.close()
    if "error" in answer:
        err = answer["error"] or {}
        raise LiveError(err.get("code", "error"), err.get("message", ""))
    return answer.get("result")


def is_open(project_id: str) -> bool:
    try:
        call(project_id, "ping", timeout=2.0)
        return True
    except LiveError:
        return False
