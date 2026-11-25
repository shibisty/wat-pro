"""
CRUD for data that scenarios save via a "collect" step
(row_id, scenario_id, content_text, created_at). scenario_id is the
scenario's text UUID (scenarios are now JSON files, not a table in this
DB), so the scenario name is fetched via a separate call to
scenarios_repo, not a SQL JOIN.
"""

from . import scenarios_repo
from ..core import project_context


def _pid(project_id):
    return project_id if project_id is not None else project_context.require_current_id()


def _scenario_name_map() -> dict:
    return {s["id"]: s["name"] for s in scenarios_repo.list_scenarios()}


def insert_row(conn, scenario_id, content_text: str, project_id=None) -> int:
    cur = conn.execute(
        "INSERT INTO collected_data (project_id, scenario_id, content_text) VALUES (?, ?, ?)",
        (_pid(project_id), scenario_id, content_text),
    )
    conn.commit()
    return cur.lastrowid


def list_rows(conn, scenario_id=None, project_id=None) -> list:
    """Rows of the current project (or project_id), newest first."""
    pid = _pid(project_id)
    if scenario_id:
        rows = conn.execute(
            "SELECT row_id, scenario_id, content_text, created_at "
            "FROM collected_data WHERE project_id = ? AND scenario_id = ? ORDER BY row_id DESC",
            (pid, scenario_id),
        ).fetchall()
    else:
        rows = conn.execute(
            "SELECT row_id, scenario_id, content_text, created_at "
            "FROM collected_data WHERE project_id = ? ORDER BY row_id DESC",
            (pid,),
        ).fetchall()

    names = _scenario_name_map()
    result = []
    for r in rows:
        d = dict(r)
        d["scenario_name"] = names.get(d["scenario_id"], d["scenario_id"] or "—")
        result.append(d)
    return result


def update_row(conn, row_id: int, content_text: str):
    conn.execute("UPDATE collected_data SET content_text = ? WHERE row_id = ?", (content_text, row_id))
    conn.commit()


def delete_row(conn, row_id: int):
    conn.execute("DELETE FROM collected_data WHERE row_id = ?", (row_id,))
    conn.commit()


def delete_all_for_scenario(conn, scenario_id: str, project_id=None):
    conn.execute("DELETE FROM collected_data WHERE project_id = ? AND scenario_id = ?",
                 (_pid(project_id), scenario_id))
    conn.commit()
