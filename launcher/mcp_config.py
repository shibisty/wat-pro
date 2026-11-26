"""How Claude starts WAT Pro's MCP server: the launcher's wat_mcp.exe
(mcp_proxy.py). Shown in the launcher settings ("Claude (MCP)" tab)."""

import json
import os
import subprocess
import sys

from .target import ROOT_DIR


def server_command() -> list:
    if getattr(sys, "frozen", False):
        name = "wat_mcp.exe" if sys.platform == "win32" else "wat_mcp"
        return [os.path.join(os.path.dirname(sys.executable), name)]
    rel = ("launcher", "venv", "Scripts", "python.exe") if sys.platform == "win32" else ("launcher", "venv", "bin", "python")
    py = os.path.join(ROOT_DIR, *rel)
    return [py if os.path.exists(py) else sys.executable, os.path.join(ROOT_DIR, "launcher_mcp.py")]


def desktop_config() -> str:
    cmd = server_command()
    return json.dumps({"mcpServers": {"wat-pro": {"command": cmd[0], "args": cmd[1:]}}}, indent=2)


def claude_code_command() -> str:
    return "claude mcp add wat-pro -- " + subprocess.list2cmdline(server_command())
