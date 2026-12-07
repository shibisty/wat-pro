import os
import sys

from src.core import launch
from src.scheduler import task_scheduler_bridge as ts


def test_dev_checkout_runs_run_py_by_absolute_path():
    argv = launch.program_argv("--project", "P")
    assert argv[0] == sys.executable
    assert os.path.isabs(argv[1]) and argv[1].endswith("run.py") and os.path.exists(argv[1])
    assert argv[2:] == ["--project", "P"]
    assert "-m" not in argv  # `-m src.main` needs the repo as cwd; Task Scheduler uses System32


def test_frozen_build_runs_its_own_exe(monkeypatch):
    monkeypatch.setattr(launch, "_is_frozen", lambda: True)
    monkeypatch.setattr(sys, "executable", r"C:\Program Files\WAT Pro\app\wat_pro.exe")
    assert launch.program_argv("--project", "P") == [r"C:\Program Files\WAT Pro\app\wat_pro.exe", "--project", "P"]
    line = launch.program_command_line("--run-scenario", "S")
    assert line == r'"C:\Program Files\WAT Pro\app\wat_pro.exe" --run-scenario S'


def test_windowless_prefers_pythonw(tmp_path, monkeypatch):
    python = tmp_path / "python.exe"
    pythonw = tmp_path / "pythonw.exe"
    python.write_text("")
    pythonw.write_text("")
    monkeypatch.setattr(sys, "executable", str(python))
    assert launch.program_argv(windowless=True)[0] == str(pythonw)
    assert launch.program_argv()[0] == str(python)


def test_scheduled_task_command_has_project_and_scenario():
    cmd = ts.build_run_command("proj-1", "scen-2")
    assert cmd.endswith("--project proj-1 --run-scenario scen-2")
    assert "run.py" in cmd
