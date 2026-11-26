"""
The MCP server for Claude (Claude Desktop, Claude Code, any MCP client):
JSON-RPC 2.0 messages → handle(). Tools: tools.py.

Claude starts the LAUNCHER's wat_mcp.exe (<root>/launcher/wat_mcp.exe,
launcher/mcp_proxy.py) — a stable path that survives program updates. It
keeps the stdio session with Claude and hands every request to the program
as a short process:

    wat_pro.exe --mcp-request <request.json> --json-out <response.json>

so the program folder (app/) is never held open between calls and the
launcher can update it; the tools always come from the installed program.

From a checkout the stdio loop can also run directly: python -m src.mcp
Uses the same data folder as the program (WATPRO_DATA_DIR works too).
"""

import json
import sys

from . import tools

SUPPORTED = ("2025-11-25", "2025-06-18", "2025-03-26", "2024-11-05")


def _version():
    try:
        from ..version import VERSION
        return VERSION
    except Exception:
        return "?"


def handle(msg):
    """One JSON-RPC message → the response dict (None for notifications)."""
    if not isinstance(msg, dict):
        return {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid Request"}}
    method, mid, params = msg.get("method"), msg.get("id"), msg.get("params") or {}
    is_notification = "id" not in msg
    if method is None:
        return None  # a response to something we never send
    try:
        if method == "initialize":
            asked = params.get("protocolVersion")
            result = {
                "protocolVersion": asked if asked in SUPPORTED else SUPPORTED[0],
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "wat-pro", "title": "WAT Pro", "version": _version()},
                "instructions": (
                    "WAT Pro runs browser test scenarios: a scenario = start url + steps of JavaScript run in "
                    "the page one after another (each with an optional expected result). Data tools read and "
                    "change projects/scenarios on disk and run scenarios headless; live_* tools act in an open "
                    "WAT Pro window — use live_run_js to explore a page and try step code before saving it."),
            }
        elif method == "ping":
            result = {}
        elif method == "tools/list":
            result = {"tools": tools.list_tools()}
        elif method == "tools/call":
            result = tools.call_tool(params.get("name"), params.get("arguments") or {})
        elif method.startswith("notifications/"):
            return None
        else:
            if is_notification:
                return None
            return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32601, "message": f"Method not found: {method}"}}
    except Exception as e:
        if is_notification:
            return None
        return {"jsonrpc": "2.0", "id": mid, "error": {"code": -32603, "message": f"{type(e).__name__}: {e}"}}
    if is_notification:
        return None
    return {"jsonrpc": "2.0", "id": mid, "result": result}


def serve(stdin=None, stdout=None):
    stdin = stdin or sys.stdin
    stdout = stdout or sys.stdout
    for line in stdin:
        line = line.strip()
        if not line:
            continue
        try:
            msg = json.loads(line)
        except ValueError:
            reply = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}}
        else:
            if isinstance(msg, list):  # a batch (older protocol versions)
                replies = [r for r in (handle(m) for m in msg) if r is not None]
                reply = replies or None
            else:
                reply = handle(msg)
        if reply is not None:
            stdout.write(json.dumps(reply, ensure_ascii=False) + "\n")
            stdout.flush()


def is_request_mode(argv) -> bool:
    return any(a.split("=", 1)[0] == "--mcp-request" for a in argv)


def main_request(argv) -> int:
    """--mcp-request IN --json-out OUT: one message in, its response out
    (the file holds JSON null for a notification)."""
    import argparse
    import os
    p = argparse.ArgumentParser(add_help=False)
    p.add_argument("--mcp-request", required=True)
    p.add_argument("--json-out", required=True)
    ns, _unknown = p.parse_known_args(argv)
    try:
        with open(ns.mcp_request, "r", encoding="utf-8") as f:
            msg = json.load(f)
    except (OSError, ValueError) as e:
        reply = {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": f"Parse error: {e}"}}
    else:
        reply = handle(msg)
    tmp = ns.json_out + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(reply, f, ensure_ascii=False)
    os.replace(tmp, ns.json_out)
    return 0


def main():
    # stdout carries the protocol only: UTF-8, no stray prints
    for stream in (sys.stdin, sys.stdout):
        try:
            stream.reconfigure(encoding="utf-8")
        except (AttributeError, ValueError):
            pass
    print(f"wat-pro MCP server {_version()} ready", file=sys.stderr, flush=True)
    serve()


if __name__ == "__main__":
    main()
