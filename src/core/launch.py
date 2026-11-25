"""
How to start this program again as a new process — used to open another
project (relaunch with --project) and by Windows Task Scheduler jobs.

A packaged build is just its own .exe. A dev checkout is the Python
interpreter + run.py by ABSOLUTE path: `python -m src.main` only works with
the repository as the working directory, and Task Scheduler starts tasks in
C:\\Windows\\System32 — so scheduled runs built that way never found the
module.
"""

import os
import subprocess
import sys

from .config import _is_frozen

ROOT_DIR = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
RUN_PY = os.path.join(ROOT_DIR, "run.py")


def _windowless_python(exe: str) -> str:
    """pythonw.exe next to python.exe, if present — no console window."""
    if exe.lower().endswith("python.exe"):
        candidate = exe[: -len("python.exe")] + "pythonw.exe"
        if os.path.exists(candidate):
            return candidate
    return exe


def program_argv(*args, windowless=False) -> list:
    """argv list that starts the program with the given extra arguments."""
    if _is_frozen():
        return [sys.executable, *args]
    exe = _windowless_python(sys.executable) if windowless else sys.executable
    return [exe, RUN_PY, *args]


def program_command_line(*args, windowless=False) -> str:
    """The same as a single Windows command line (for schtasks /tr)."""
    return subprocess.list2cmdline(program_argv(*args, windowless=windowless))
