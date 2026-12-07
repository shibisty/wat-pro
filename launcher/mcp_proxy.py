"""
wat_mcp.exe — the MCP server Claude starts (Claude Desktop, Claude Code,
any MCP client), shipped WITH THE LAUNCHER: <root>/launcher/wat_mcp.exe.

Claude keeps this process running for the whole session, so it must not
live in the program folder (app/): a running exe there would block every
program update. This proxy holds the stdio session (JSON-RPC 2.0, one
message per line) and hands each request to the installed program as a
short process with no window:

    wat_pro.exe --mcp-request <request.json> --json-out <response.json>

The tools, their descriptions and all data handling come from the program
(src/mcp/), so they always match the installed version; this file only
moves messages. Requests run in parallel (a long run_scenario doesn't block
a ping); notifications/cancelled stops the request's program process.
No Qt and no program code here — like the rest of the launcher.
"""

import json
import os
import subprocess
import sys
import tempfile
import threading

from . import target

MCP_API = 2  # the program's PROJECT_API that has --mcp-request


class Proxy:
    def __init__(self, stdin, stdout, runner=None, api_version=None, argv=None):
        self.stdin = stdin
        self.stdout = stdout
        self._out_lock = threading.Lock()
        self._procs = {}
        self._procs_lock = threading.Lock()
        self._runner = runner  # tests: runner(msg) -> response
        self._api_version = api_version or target.program_api_version
        self._argv = argv or target.program_argv
        self.threads = []

    # ---------------- output ----------------
    def send(self, msg):
        with self._out_lock:
            self.stdout.write(json.dumps(msg, ensure_ascii=False) + "\n")
            self.stdout.flush()

    @staticmethod
    def error(mid, code, message):
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": code, "message": message}}

    # ---------------- one request ----------------
    def forward(self, msg):
        """The program's response to one message (None for a notification)."""
        if self._runner is not None:
            return self._runner(msg)
        mid = msg.get("id")
        if self._api_version() < MCP_API:
            return self.error(mid, -32603, "The installed WAT Pro is too old for MCP — update it from the launcher.")
        fd_in, path_in = tempfile.mkstemp(prefix="watpro-mcp-", suffix=".json")
        fd_out, path_out = tempfile.mkstemp(prefix="watpro-mcp-", suffix=".json")
        os.close(fd_out)
        try:
            with os.fdopen(fd_in, "w", encoding="utf-8") as f:
                json.dump(msg, f, ensure_ascii=False)
            kwargs = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.PIPE}
            if sys.platform == "win32":
                kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
            try:
                proc = subprocess.Popen(self._argv(f"--mcp-request={path_in}", f"--json-out={path_out}"), **kwargs)
            except OSError as e:
                return self.error(mid, -32603, f"WAT Pro could not be started: {e}")
            if mid is not None:
                with self._procs_lock:
                    self._procs[mid] = proc
            _out, err = proc.communicate()
            with self._procs_lock:
                self._procs.pop(mid, None)
            if proc.returncode != 0 and getattr(proc, "cancelled", False):
                return None  # cancelled: the client expects no response
            try:
                with open(path_out, "r", encoding="utf-8") as f:
                    text = f.read()
                return json.loads(text) if text.strip() else self.error(mid, -32603, "WAT Pro gave no answer")
            except (OSError, ValueError):
                tail = (err or b"").decode("utf-8", "replace").strip().splitlines()[-1:] or ["no answer"]
                return self.error(mid, -32603, f"WAT Pro failed: {tail[0]}")
        finally:
            for path in (path_in, path_out, path_out + ".tmp"):
                try:
                    os.remove(path)
                except OSError:
                    pass

    def _handle(self, msg):
        try:
            reply = self.forward(msg)
        except Exception as e:  # never leave the client waiting
            reply = self.error(msg.get("id"), -32603, f"{type(e).__name__}: {e}")
        if reply is not None and "id" in msg:
            self.send(reply)

    def cancel(self, request_id):
        with self._procs_lock:
            proc = self._procs.get(request_id)
        if proc is not None and proc.poll() is None:
            proc.cancelled = True
            proc.kill()

    # ---------------- loop ----------------
    def dispatch(self, line):
        line = line.strip()
        if not line:
            return
        try:
            msg = json.loads(line)
        except ValueError:
            self.send(self.error(None, -32700, "Parse error"))
            return
        if isinstance(msg, list):  # a batch (older protocol versions): one by one
            for m in msg:
                self.dispatch(json.dumps(m))
            return
        if not isinstance(msg, dict):
            self.send(self.error(None, -32600, "Invalid Request"))
            return
        method = msg.get("method")
        if method is None:
            return  # a response to something we never asked
        if "id" not in msg:  # a notification: nothing to answer
            if method == "notifications/cancelled":
                self.cancel((msg.get("params") or {}).get("requestId"))
            return
        t = threading.Thread(target=self._handle, args=(msg,), daemon=True)
        t.start()
        self.threads.append(t)

    def serve(self):
        for line in self.stdin:
            self.dispatch(line)
        for t in self.threads:  # stdin closed: let running requests answer
            t.join(timeout=5)


def _std_streams():
    """stdin/stdout as UTF-8 text, also when started without a console."""
    streams = []
    for stream, fd, mode in ((sys.stdin, 0, "r"), (sys.stdout, 1, "w")):
        if stream is None:
            stream = os.fdopen(fd, mode, encoding="utf-8", newline="\n")
        else:
            try:
                stream.reconfigure(encoding="utf-8", newline="\n")
            except (AttributeError, ValueError):
                pass
        streams.append(stream)
    return streams


def main():
    stdin, stdout = _std_streams()
    print("wat-pro MCP (launcher proxy) ready", file=sys.stderr, flush=True)
    Proxy(stdin, stdout).serve()


if __name__ == "__main__":
    main()
