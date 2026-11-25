"""
SQLite connection and DB schema — only runtime data that doesn't need to
be handed off between users as a file: collected data, a mirror of Task
Scheduler jobs, notification settings (except the password — that's in
keyring). The scenarios themselves are, again, JSON files in scenarios/
(see scenarios_repo.py), so scenario_id here is just a plain text UUID
with no foreign key to a table (that table no longer exists). project_id
says which project the row belongs to (scenario ids are only unique
within a project: a duplicated project keeps them).
"""

import os
import sqlite3

from ..core.config import APP_DIR

DB_PATH = os.path.join(APP_DIR, "app_data.sqlite3")


SCHEMA = """
CREATE TABLE IF NOT EXISTS collected_data (
    row_id INTEGER PRIMARY KEY AUTOINCREMENT,
    scenario_id TEXT,
    content_text TEXT,
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS cron_jobs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    scenario_id TEXT NOT NULL,
    task_name TEXT NOT NULL UNIQUE,
    schedule_type TEXT NOT NULL,      -- 'once' | 'daily' | 'weekly' | 'minutely'
    schedule_value TEXT NOT NULL,     -- e.g. "14:30" or "5" (minutes) — interpreted depending on schedule_type
    enabled INTEGER NOT NULL DEFAULT 1,
    last_run_at TEXT,
    last_status TEXT,                 -- 'success' | 'failure' | NULL (hasn't run yet)
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);

CREATE TABLE IF NOT EXISTS notification_settings (
    id INTEGER PRIMARY KEY CHECK (id = 1),
    smtp_host TEXT,
    smtp_port INTEGER DEFAULT 587,
    username TEXT,
    from_addr TEXT,
    to_addr TEXT,
    notify_on_success INTEGER NOT NULL DEFAULT 0,
    notify_on_failure INTEGER NOT NULL DEFAULT 1,
    use_tls INTEGER NOT NULL DEFAULT 1
);
"""


def get_connection() -> sqlite3.Connection:
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


# columns added after the first release — added in place on older DBs
# (CREATE TABLE IF NOT EXISTS never changes an existing table)
ADDED_COLUMNS = [
    ("collected_data", "project_id", "TEXT"),
    ("cron_jobs", "project_id", "TEXT"),
]

INDEXES = """
CREATE INDEX IF NOT EXISTS idx_collected_project ON collected_data(project_id, scenario_id);
CREATE INDEX IF NOT EXISTS idx_cron_project ON cron_jobs(project_id);
"""


def _columns(conn, table) -> set:
    return {row[1] for row in conn.execute(f"PRAGMA table_info({table})")}


def init_schema(conn: sqlite3.Connection):
    conn.executescript(SCHEMA)
    for table, column, sql_type in ADDED_COLUMNS:
        if column not in _columns(conn, table):
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {sql_type}")
    conn.executescript(INDEXES)
    conn.commit()


def ensure_ready() -> sqlite3.Connection:
    conn = get_connection()
    init_schema(conn)
    return conn
