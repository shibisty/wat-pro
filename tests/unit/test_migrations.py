import json
import sqlite3

import pytest

from src.data import database, migrations, projects_repo


@pytest.fixture
def conn():
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    database.init_schema(c)
    yield c
    c.close()


def legacy_scenario(app_dir, sid, name):
    folder = app_dir / "scenarios"
    folder.mkdir(exist_ok=True)
    (folder / f"{sid}.json").write_text(json.dumps({"id": sid, "name": name, "steps": []}), encoding="utf-8")


def test_fresh_install_gets_one_empty_project(app_dir, conn):
    result = migrations.migrate_to_projects(conn, "Мои сценарии")
    assert [p["name"] for p in projects_repo.list_projects()] == ["Мои сценарии"]
    assert result.project_id and not result.changed
    migrations.migrate_to_projects(conn, "Мои сценарии")
    assert len(projects_repo.list_projects()) == 1  # idempotent


def test_legacy_scenarios_rows_and_jobs_move_into_a_project(app_dir, conn):
    legacy_scenario(app_dir, "s1", "Login")
    legacy_scenario(app_dir, "s2", "Cart")
    conn.execute("INSERT INTO collected_data (scenario_id, content_text) VALUES ('s1', 'x')")
    conn.execute("INSERT INTO cron_jobs (scenario_id, task_name, schedule_type, schedule_value)"
                 " VALUES ('s1', 'QtTestTool_Login_1', 'daily', '03:00')")
    conn.commit()

    result = migrations.migrate_to_projects(conn, "My scenarios")
    pid = result.project_id
    assert result.moved_scenarios == 2 and result.adopted_rows == 2
    assert [j["task_name"] for j in result.jobs_to_reregister] == ["QtTestTool_Login_1"]
    assert projects_repo.get_project(pid)["migrated_from_legacy"] is True
    assert not (app_dir / "scenarios").exists()
    assert conn.execute("SELECT COUNT(*) FROM collected_data WHERE project_id = ?", (pid,)).fetchone()[0] == 1
    assert conn.execute("SELECT project_id FROM cron_jobs").fetchone()[0] == pid

    again = migrations.migrate_to_projects(conn, "My scenarios")
    assert not again.changed and len(projects_repo.list_projects()) == 1

    # the launcher migrates first; the program re-creates the tasks later
    pending = migrations.take_pending_reregistration()
    assert [(j["task_name"], j["project_id"]) for j in pending] == [("QtTestTool_Login_1", pid)]
    assert migrations.take_pending_reregistration() == []  # taken once


def test_late_legacy_files_join_the_same_project(app_dir, conn):
    legacy_scenario(app_dir, "a", "A")
    first = migrations.migrate_to_projects(conn, "My scenarios").project_id
    legacy_scenario(app_dir, "b", "B")  # e.g. an old build ran once more
    second = migrations.migrate_to_projects(conn, "My scenarios").project_id
    assert first == second
    assert projects_repo.list_projects()[0]["scenario_count"] == 2


def test_choose_project(app_dir):
    a = projects_repo.create_project("A")
    b = projects_repo.create_project("B")
    projects_repo.touch_opened(b)
    assert migrations.choose_project(a, b) == a
    assert migrations.choose_project("deleted", b) == b
    assert migrations.choose_project(None, "deleted") == b  # most recent
    projects_repo.delete_project(a)
    projects_repo.delete_project(b)
    new = migrations.choose_project(None, None, "Default")
    assert projects_repo.get_project(new)["name"] == "Default"


class FakeBridge:
    def __init__(self, existing, fail=()):
        self.existing, self.fail, self.created = set(existing), set(fail), []

    def is_supported(self):
        return True

    def task_exists(self, name):
        return name in self.existing

    def create_task(self, name, scenario_id, schedule_type, schedule_value, project_id=None):
        if name in self.fail:
            raise RuntimeError("access denied")
        self.created.append((name, scenario_id, schedule_type, schedule_value, project_id))


def test_reregister_windows_tasks():
    jobs = [
        {"task_name": "t1", "scenario_id": "s1", "schedule_type": "daily", "schedule_value": "03:00"},
        {"task_name": "gone", "scenario_id": "s2", "schedule_type": "once", "schedule_value": "04:00"},
        {"task_name": "t3", "scenario_id": "s3", "schedule_type": "minutely", "schedule_value": "15"},
    ]
    bridge = FakeBridge(existing={"t1", "t3"}, fail={"t3"})
    jobs[0]["project_id"] = "from-job"
    report = migrations.reregister_windows_tasks(jobs, "P", bridge=bridge)
    assert bridge.created == [("t1", "s1", "daily", "03:00", "from-job")]
    assert report == [("t1", None), ("t3", "access denied")]
