import sqlite3

import pytest

from src.data import (
    database, scenarios_repo, collected_data_repo, cron_jobs_repo, notification_settings_repo,
)


@pytest.fixture
def conn(project):
    c = sqlite3.connect(":memory:")
    c.row_factory = sqlite3.Row
    database.init_schema(c)
    database.init_schema(c)  # idempotent
    yield c
    c.close()


def test_collected_data_crud_with_scenario_names(conn):
    sid = scenarios_repo.create_scenario("Shop", [])
    first = collected_data_repo.insert_row(conn, sid, "order 1")
    collected_data_repo.insert_row(conn, "deleted-scenario", "orphan")
    rows = collected_data_repo.list_rows(conn)
    assert [r["content_text"] for r in rows] == ["orphan", "order 1"]  # newest first
    assert {r["scenario_name"] for r in rows} == {"Shop", "deleted-scenario"}
    assert len(collected_data_repo.list_rows(conn, sid)) == 1

    collected_data_repo.update_row(conn, first, "order 1 (edited)")
    assert collected_data_repo.list_rows(conn, sid)[0]["content_text"] == "order 1 (edited)"
    collected_data_repo.delete_all_for_scenario(conn, sid)
    assert collected_data_repo.list_rows(conn, sid) == []


def test_cron_jobs(conn):
    sid = scenarios_repo.create_scenario("Nightly", [])
    job_id = cron_jobs_repo.create_job(conn, sid, "WATPro_nightly", "daily", "03:00")
    job = cron_jobs_repo.get_job(conn, job_id)
    assert job["enabled"] and job["last_status"] is None
    cron_jobs_repo.set_enabled(conn, job_id, False)
    cron_jobs_repo.report_run_result(conn, "WATPro_nightly", False)
    job = cron_jobs_repo.get_job_by_task_name(conn, "WATPro_nightly")
    assert not job["enabled"] and job["last_status"] == "failure" and job["last_run_at"]
    assert [j["task_name"] for j in cron_jobs_repo.list_jobs(conn)] == ["WATPro_nightly"]
    cron_jobs_repo.delete_job(conn, job_id)
    assert cron_jobs_repo.list_jobs(conn) == []


def test_cron_task_name_is_unique(conn):
    cron_jobs_repo.create_job(conn, "s", "dup", "once", "10:00")
    with pytest.raises(sqlite3.IntegrityError):
        cron_jobs_repo.create_job(conn, "s", "dup", "once", "11:00")


def test_notification_settings_defaults_then_save(conn):
    defaults = notification_settings_repo.get_settings(conn)
    assert defaults["notify_on_failure"] is True
    notification_settings_repo.save_settings(conn, {"smtp_host": "smtp.test", "notify_on_success": True})
    notification_settings_repo.save_settings(conn, {"smtp_host": "smtp2.test", "notify_on_success": True})
    saved = notification_settings_repo.get_settings(conn)
    assert saved["smtp_host"] == "smtp2.test" and saved["notify_on_success"] is True
    assert conn.execute("SELECT COUNT(*) FROM notification_settings").fetchone()[0] == 1


def test_rows_and_jobs_are_per_project(conn, project, monkeypatch):
    from src.core import project_context
    from src.data import projects_repo
    collected_data_repo.insert_row(conn, "s1", "first project")
    cron_jobs_repo.create_job(conn, "s1", "task-a", "daily", "01:00")
    other = projects_repo.create_project("Other")
    monkeypatch.setattr(project_context, "_current_id", other)
    assert collected_data_repo.list_rows(conn) == []
    assert cron_jobs_repo.list_jobs(conn) == []
    # same scenario id in another project (a duplicated project keeps ids)
    collected_data_repo.insert_row(conn, "s1", "other project")
    collected_data_repo.delete_all_for_scenario(conn, "s1")
    assert collected_data_repo.list_rows(conn) == []
    assert [r["content_text"] for r in collected_data_repo.list_rows(conn, project_id=project)] == ["first project"]


def test_old_database_gets_project_columns():
    c = sqlite3.connect(":memory:")
    c.executescript("""
        CREATE TABLE collected_data (row_id INTEGER PRIMARY KEY AUTOINCREMENT, scenario_id TEXT,
            content_text TEXT, created_at TEXT NOT NULL DEFAULT (datetime('now')));
        CREATE TABLE cron_jobs (id INTEGER PRIMARY KEY AUTOINCREMENT, scenario_id TEXT NOT NULL,
            task_name TEXT NOT NULL UNIQUE, schedule_type TEXT NOT NULL, schedule_value TEXT NOT NULL,
            enabled INTEGER NOT NULL DEFAULT 1, last_run_at TEXT, last_status TEXT,
            created_at TEXT NOT NULL DEFAULT (datetime('now')));
        INSERT INTO collected_data (scenario_id, content_text) VALUES ('s', 'old row');
    """)
    database.init_schema(c)
    cols = {r[1] for r in c.execute("PRAGMA table_info(collected_data)")}
    assert "project_id" in cols
    assert c.execute("SELECT content_text, project_id FROM collected_data").fetchone() == ("old row", None)
