"""
File → Claude (MCP)…: how to connect Claude to WAT Pro — the ready-made
config for Claude Desktop and the command for Claude Code, with the real
path of the LAUNCHER's wat_mcp (launcher/mcp_proxy.py) on this computer:
Claude keeps it running, so it must not live in the program folder.
"""

import json
import os
import subprocess
import sys

from PyQt6.QtGui import QGuiApplication
from PyQt6.QtWidgets import QDialog, QVBoxLayout, QHBoxLayout, QLabel, QPlainTextEdit, QPushButton


def server_command() -> list:
    """argv that starts the launcher's wat_mcp on this computer."""
    if getattr(sys, "frozen", False):
        root = os.path.dirname(os.path.dirname(sys.executable))  # <root>/app/WAT Pro.exe
        name = "wat_mcp.exe" if sys.platform == "win32" else "wat_mcp"
        return [os.path.join(root, "launcher", name)]
    root = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
    rel = ("launcher", "venv", "Scripts", "python.exe") if sys.platform == "win32" else ("launcher", "venv", "bin", "python")
    py = os.path.join(root, *rel)
    return [py if os.path.exists(py) else sys.executable, os.path.join(root, "launcher_mcp.py")]


def desktop_config() -> str:
    cmd = server_command()
    return json.dumps({"mcpServers": {"wat-pro": {"command": cmd[0], "args": cmd[1:]}}}, indent=2)


def claude_code_command() -> str:
    return "claude mcp add wat-pro -- " + subprocess.list2cmdline(server_command())


class McpDialog(QDialog):
    def __init__(self, tr, live_enabled=True, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("dialog_mcp_title"))
        self.resize(720, 520)
        layout = QVBoxLayout(self)
        intro = QLabel(tr("mcp_intro"))
        intro.setWordWrap(True)
        layout.addWidget(intro)
        if not live_enabled:
            off = QLabel(tr("mcp_live_off"))
            off.setWordWrap(True)
            off.setObjectName("dialogErrorLabel")
            layout.addWidget(off)

        self.desktop_text = self._block(layout, tr("mcp_desktop_label"), desktop_config(), tr)
        self.code_text = self._block(layout, tr("mcp_code_label"), claude_code_command(), tr)

        row = QHBoxLayout()
        row.addStretch()
        close = QPushButton(tr("btn_close"))
        close.clicked.connect(self.accept)
        row.addWidget(close)
        layout.addLayout(row)

    def _block(self, layout, label, text, tr):
        layout.addWidget(QLabel(label))
        edit = QPlainTextEdit(text)
        edit.setReadOnly(True)
        edit.setMaximumHeight(140)
        layout.addWidget(edit)
        copy = QPushButton(tr("btn_copy"))
        copy.setAutoDefault(False)
        copy.clicked.connect(lambda: QGuiApplication.clipboard().setText(text))
        row = QHBoxLayout()
        row.addStretch()
        row.addWidget(copy)
        layout.addLayout(row)
        return edit
