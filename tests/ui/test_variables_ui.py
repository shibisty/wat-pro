"""Variables in runs (editor and headless), the Variables window and the {{ }} switch."""

import json
import os
import subprocess
import sys

import pytest
from PyQt6.QtCore import Qt

from src.core import project_context
from src.core.launch import RUN_PY
from src.data import scenarios_repo, variables_repo

pytestmark = pytest.mark.ui


class _Text(str):
    def format(self, *a, **k):
        return " ".join([str(self), *map(str, a), *map(str, k.values())])


def tr(key):
    return _Text(key)


@pytest.fixture
def groups(shell):
    pid = shell.project_id
    stage = variables_repo.new_group("Stage", [
        {"key": "page", "value": "index.html", "enabled": True, "secret": False},
        {"key": "title", "value": "wat-test", "enabled": True, "secret": False},
        {"key": "pw", "value": "TOP'SECRET\"", "enabled": True, "secret": True},
    ])
    other = variables_repo.new_group("Other", [{"key": "title", "value": "something else", "enabled": True}])
    variables_repo.save(pid, {"default_group": stage["id"], "groups": [stage, other]})
    yield pid, stage, other
    variables_repo.save(pid, {"default_group": None, "groups": []})


def test_editor_run_substitutes_saves_and_hides_secrets(shell, editor, qtbot, http_server, groups):
    pid, stage, other = groups
    sid = scenarios_repo.create_scenario("vars", [
        {"js": "document.title", "expected": "{{title}}", "save_as": "got"},
        {"js": "{{json:pw}}.length + ':' + '{{got}}'", "expected": "11:wat-test"},
        {"js": "'{{undefined_one}}'", "expected": ""},
    ], url=http_server + "/{{page}}", width=800, height=600)
    editor._refresh_scenario_list()
    editor._load_scenario(sid)
    lines = []
    orig_log = editor.log
    editor.log = lambda text, level="info": (lines.append((level, text)), orig_log(text, level))
    try:
        done = editor.t("log_scenario_success")
        editor.play_scenario()
        qtbot.waitUntil(lambda: any(t == done for _l, t in lines), timeout=30000)
    finally:
        editor.log = orig_log
    text = "\n".join(t for _l, t in lines)
    assert "TOP'SECRET" not in text  # the secret never reaches the log
    assert "{{got}} = wat-test" in text
    assert any(level == "error" and "undefined_one" in t for level, t in lines)
    assert editor._scenario_runner.variables["got"] == "wat-test"

    # the scenario's own choice beats the project default → "Other": step 1 fails
    scenarios_repo.set_variable_group(sid, other["id"])
    lines.clear()
    editor.log = lambda text, level="info": (lines.append((level, text)), orig_log(text, level))
    try:
        editor.play_scenario()
        stopped = editor.t("log_scenario_stopped").split("{")[0]
        qtbot.waitUntil(lambda: any(t.startswith(stopped) for _l, t in lines), timeout=30000)
    finally:
        editor.log = orig_log
    assert any("something else" in t for _l, t in lines)
    scenarios_repo.delete_scenario(sid)


def test_switch_next_to_the_scenario(shell, editor, qtbot, groups):
    pid, stage, other = groups
    sid = scenarios_repo.create_scenario("switch", [])
    editor._refresh_scenario_list()
    editor._load_scenario(sid)
    combo = editor.variables_combo
    assert combo.parentWidget() is editor.scenario_combo.parentWidget()  # in the top bar, with the scenario
    labels = [combo.itemText(i) for i in range(combo.count())]
    assert any("Stage" in x for x in labels[:1]) and any(x.endswith("Other") for x in labels)
    assert combo.currentData() == ""
    idx = combo.findData(other["id"])
    combo.setCurrentIndex(idx)
    combo.activated.emit(idx)
    assert scenarios_repo.get_scenario(sid)["variable_group"] == other["id"]
    assert editor._active_variables()[0]["name"] == "Other"
    editor._load_scenario(sid)
    assert combo.currentData() == other["id"]
    # typed into the address bar: {{page}} works there too
    assert editor.substitute_variables("x/{{title}}") == "x/something else"
    scenarios_repo.delete_scenario(sid)


def test_variables_dialog_edit_validate_save(shell, qtbot, groups, tmp_path, monkeypatch):
    from src.widgets.variables_dialog import VariablesDialog, COL_NAME, COL_VALUE, COL_SECRET, MASK
    pid, stage, other = groups
    dlg = VariablesDialog(pid, tr, shell)
    qtbot.addWidget(dlg)
    assert dlg.groups_list.count() == 2 and dlg.groups_list.item(0).text().startswith("★ Stage")
    # the secret value is masked in the table
    opt_text = [dlg.table.item(r, COL_NAME).text() for r in range(dlg.table.rowCount())]
    assert opt_text == ["page", "title", "pw"]
    from PyQt6.QtWidgets import QStyleOptionViewItem
    opt = QStyleOptionViewItem()
    dlg.table.itemDelegateForColumn(COL_VALUE).initStyleOption(opt, dlg.table.model().index(2, COL_VALUE))
    assert opt.text == MASK

    r = dlg.add_variable("bad name", "1")
    assert not dlg.save_btn.isEnabled() and "vars_err_bad_name" in dlg.error_label.text()
    dlg.table.item(r, COL_NAME).setText("token")
    assert dlg.save_btn.isEnabled() and dlg.error_label.text() == ""

    g = dlg.add_group("QA")
    assert g is not None and dlg.groups_list.currentRow() == 2
    dlg.add_variable("base", "https://qa")
    assert dlg.add_group("qa") is None  # names are unique, any case
    dlg.groups_list.setCurrentRow(1)
    dlg.toggle_default()
    dlg.groups_list.setCurrentRow(0)
    dlg.delete_group(confirm=False)
    out = tmp_path / "qa.json"
    dlg.groups_list.setCurrentRow(1)
    assert dlg.export_postman(str(out)) == str(out)
    env = json.loads(out.read_text(encoding="utf-8"))
    assert env["name"] == "QA" and env["values"][0]["key"] == "base"
    imported = dlg.import_postman(str(out))
    assert imported["name"] == "QA (2)"
    bad = tmp_path / "bad.json"
    bad.write_text("[]")
    assert dlg.import_postman(str(bad)) is None and "vars_import_failed" in dlg.error_label.text()
    assert dlg.save() is True

    data = variables_repo.load(pid)
    assert [g["name"] for g in data["groups"]] == ["Other", "QA", "QA (2)"]
    assert variables_repo.find_group(data, data["default_group"])["name"] == "Other"
    assert variables_repo.values_of(data["groups"][1]) == {"base": "https://qa"}


def test_cancel_writes_nothing(shell, qtbot, groups):
    from src.widgets.variables_dialog import VariablesDialog
    pid, stage, other = groups
    before = variables_repo.load(pid)
    dlg = VariablesDialog(pid, tr, shell)
    qtbot.addWidget(dlg)
    dlg.add_group("Temp")
    dlg.reject()
    assert variables_repo.load(pid) == before


def test_step_dialog_save_as_and_keeps_other_fields(qapp, qtbot):
    from src.widgets.dialogs import StepDialog
    dlg = StepDialog({"js": "1", "kind": "recorder", "recorder_steps": [1], "save_as": "x"}, tr=tr)
    qtbot.addWidget(dlg)
    assert dlg.save_as_edit.text() == "x"
    dlg.save_as_edit.setText("")
    data = dlg.get_data()
    assert data["kind"] == "recorder" and data["recorder_steps"] == [1] and "save_as" not in data


def _headless(data_dir, *args):
    env = dict(os.environ, WATPRO_DATA_DIR=str(data_dir))
    return subprocess.run([sys.executable, RUN_PY, *args], cwd=str(data_dir), env=env,
                          capture_output=True, text=True, timeout=120)


def test_headless_env_option(tmp_path, http_server, monkeypatch):
    from src.data import projects_repo
    import sqlite3
    monkeypatch.setattr(projects_repo, "APP_DIR", str(tmp_path))
    monkeypatch.setattr(projects_repo, "PROJECTS_DIR", str(tmp_path / "projects"))
    pid = projects_repo.create_project("H")
    a = variables_repo.new_group("A", [{"key": "who", "value": "alpha", "enabled": True},
                                       {"key": "page", "value": "index.html", "enabled": True}])
    b = variables_repo.new_group("B", [{"key": "who", "value": "beta", "enabled": True},
                                       {"key": "page", "value": "index.html", "enabled": True}])
    variables_repo.save(pid, {"default_group": a["id"], "groups": [a, b]})
    monkeypatch.setattr(project_context, "_current_id", pid)
    sid = scenarios_repo.create_scenario("h", [{"js": "'{{who}}'", "expected": "", "collect": True}],
                                         url=http_server + "/{{page}}", width=800, height=600)

    def collected():
        conn = sqlite3.connect(tmp_path / "app_data.sqlite3")
        try:
            return [r[0] for r in conn.execute(
                "SELECT content_text FROM collected_data WHERE scenario_id = ? ORDER BY row_id", (sid,))]
        finally:
            conn.close()

    assert _headless(tmp_path, "--project", pid, "--run-scenario", sid).returncode == 0
    assert _headless(tmp_path, "--project", pid, "--run-scenario", sid, "--env", "b").returncode == 0
    proc = _headless(tmp_path, "--project", pid, "--run-scenario", sid, "--env", "missing")
    assert proc.returncode == 1 and "missing" in proc.stdout
    assert collected() == ["alpha", "beta"]
