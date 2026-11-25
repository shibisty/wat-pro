"""
One-time move from "global scenarios" to projects.

Before projects, every scenario lived in <APP_DIR>/scenarios/ and the DB
rows (collected data, scheduled jobs) had no project. On the first start
of a version with projects:

1. the legacy scenario files are moved into a project (default name
   "My scenarios", localized by the caller), marked `migrated_from_legacy`
   so a later run reuses it instead of creating a second one;
2. DB rows with no project_id get that project;
3. the scheduled jobs that got a project are returned, so the caller can
   re-register their Windows tasks with the new command line
   (`--project … --run-scenario …`, see core/launch.py).

Safe to call on every start: with nothing left to move it does nothing,
except creating an empty default project on a fresh install.
"""

import os
import shutil
from dataclasses import dataclass, field

from ..core.config import LEGACY_SCENARIOS_DIR
from . import projects_repo


@dataclass
class MigrationResult:
    project_id: str = None
    moved_scenarios: int = 0
    adopted_rows: int = 0
    jobs_to_reregister: list = field(default_factory=list)

    @property
    def changed(self) -> bool:
        return bool(self.moved_scenarios or self.adopted_rows or self.jobs_to_reregister)


def _legacy_files():
    if not os.path.isdir(LEGACY_SCENARIOS_DIR):
        return []
    return sorted(f for f in os.listdir(LEGACY_SCENARIOS_DIR) if f.endswith(".json"))


def _legacy_project(default_name: str) -> str:
    for p in projects_repo.list_projects():
        if p.get("migrated_from_legacy"):
            return p["id"]
    pid = projects_repo.create_project(default_name)
    projects_repo.update_project(pid, migrated_from_legacy=True)
    return pid


def _has_orphan_rows(conn) -> bool:
    for table in ("collected_data", "cron_jobs"):
        if conn.execute(f"SELECT 1 FROM {table} WHERE project_id IS NULL LIMIT 1").fetchone():
            return True
    return False


def migrate_to_projects(conn, default_name: str) -> MigrationResult:
    projects_repo.ensure_ready()
    result = MigrationResult()
    files = _legacy_files()

    if not files and not _has_orphan_rows(conn):
        if not projects_repo.list_projects():
            result.project_id = projects_repo.create_project(default_name)
        return result

    pid = _legacy_project(default_name)
    result.project_id = pid
    dest_dir = projects_repo.scenarios_dir(pid)
    os.makedirs(dest_dir, exist_ok=True)
    for name in files:
        src = os.path.join(LEGACY_SCENARIOS_DIR, name)
        dst = os.path.join(dest_dir, name)
        if os.path.exists(dst):
            continue  # already there from an interrupted earlier run — keep the moved copy
        shutil.move(src, dst)
        result.moved_scenarios += 1
    try:
        os.rmdir(LEGACY_SCENARIOS_DIR)  # only succeeds when empty
    except OSError:
        pass

    job_ids = [r[0] for r in conn.execute("SELECT id FROM cron_jobs WHERE project_id IS NULL")]
    cur = conn.execute("UPDATE collected_data SET project_id = ? WHERE project_id IS NULL", (pid,))
    result.adopted_rows += cur.rowcount
    cur = conn.execute("UPDATE cron_jobs SET project_id = ? WHERE project_id IS NULL", (pid,))
    result.adopted_rows += cur.rowcount
    conn.commit()
    if job_ids:
        marks = ",".join("?" * len(job_ids))
        result.jobs_to_reregister = [dict(r) for r in conn.execute(
            f"SELECT * FROM cron_jobs WHERE id IN ({marks})", job_ids)]
    return result


def reregister_windows_tasks(jobs, project_id, bridge=None) -> list:
    """Re-creates existing Windows tasks of migrated jobs with the new command
    line. Returns [(task_name, error_or_None)]. Tasks that no longer exist in
    Task Scheduler are left alone (the user deleted them)."""
    if bridge is None:
        from ..scheduler import task_scheduler_bridge as bridge
    report = []
    if not bridge.is_supported():
        return report
    for job in jobs:
        name = job["task_name"]
        if not bridge.task_exists(name):
            continue
        try:
            bridge.create_task(name, job["scenario_id"], job["schedule_type"], job["schedule_value"],
                               project_id=project_id)
            report.append((name, None))
        except Exception as e:  # keep going: one broken task shouldn't block the others
            report.append((name, str(e)))
    return report


def choose_project(requested_id=None, last_id=None, default_name="My scenarios") -> str:
    """The project to open: the requested one, else the last opened, else the
    most recent, else a new empty one."""
    for pid in (requested_id, last_id):
        if pid and projects_repo.get_project(pid):
            return pid
    projects = projects_repo.list_projects()
    if projects:
        return projects[0]["id"]
    return projects_repo.create_project(default_name)
