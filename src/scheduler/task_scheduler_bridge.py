"""
A wrapper around the Windows Task Scheduler (schtasks.exe). It's the OS
that's responsible for "waking up" the process at the right time, even
if the app is closed — the cron_jobs table in SQLite just mirrors the
state for display purposes.

Only works on Windows; on other OSes create_task()/run_task_now() raise
a RuntimeError with a clear message.
"""

import platform
import subprocess

TASK_PREFIX = "QtTestTool_"


def is_supported() -> bool:
    return platform.system() == "Windows"


def build_run_command(project_id: str, scenario_id: str) -> str:
    """Command line Task Scheduler runs: the program (packaged .exe, or
    pythonw + run.py by absolute path in a dev checkout — see core/launch.py)
    with --project and --run-scenario."""
    from ..core.launch import program_command_line
    return program_command_line("--project", project_id, "--run-scenario", scenario_id, windowless=True)


def create_task(task_name: str, scenario_id: str, schedule_type: str, schedule_value: str,
                project_id: str = None) -> bool:
    """
    schedule_type: 'once' | 'daily' | 'weekly' | 'minutely'
    schedule_value:
      - 'once' / 'daily' / 'weekly' -> time in "HH:MM" format
      - 'minutely' -> number of minutes between runs, e.g. "15"
    """
    if not is_supported():
        raise RuntimeError("Планировщик задач (Task Scheduler) доступен только на Windows")

    if project_id is None:
        from ..core import project_context
        project_id = project_context.require_current_id()
    command = build_run_command(project_id, scenario_id)
    args = ["schtasks", "/create", "/tn", task_name, "/tr", command, "/f"]

    if schedule_type == "daily":
        args += ["/sc", "daily", "/st", schedule_value]
    elif schedule_type == "weekly":
        args += ["/sc", "weekly", "/st", schedule_value]
    elif schedule_type == "once":
        args += ["/sc", "once", "/st", schedule_value]
    elif schedule_type == "minutely":
        args += ["/sc", "minute", "/mo", str(int(schedule_value))]
    else:
        raise ValueError(f"Неизвестный тип расписания: {schedule_type}")

    result = subprocess.run(args, capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"schtasks завершился с ошибкой: {(result.stderr or result.stdout).strip()}")
    return True


def delete_task(task_name: str):
    if not is_supported():
        return
    subprocess.run(["schtasks", "/delete", "/tn", task_name, "/f"], capture_output=True, text=True)


def run_task_now(task_name: str):
    if not is_supported():
        raise RuntimeError("Планировщик задач (Task Scheduler) доступен только на Windows")
    result = subprocess.run(["schtasks", "/run", "/tn", task_name], capture_output=True, text=True)
    if result.returncode != 0:
        raise RuntimeError(f"Не удалось запустить задачу: {(result.stderr or result.stdout).strip()}")


def task_exists(task_name: str) -> bool:
    if not is_supported():
        return False
    result = subprocess.run(["schtasks", "/query", "/tn", task_name], capture_output=True, text=True)
    return result.returncode == 0
    