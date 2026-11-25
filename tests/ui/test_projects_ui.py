import pytest
from PyQt6.QtWidgets import QDialog

from src.core import project_context
from src.data import projects_repo, scenarios_repo
from src.widgets.project_dialogs import ProjectPickerDialog, ProjectSettingsDialog

pytestmark = pytest.mark.ui


def test_shell_opens_a_project(shell):
    assert project_context.current_id() == shell.project_id
    project = projects_repo.get_project(shell.project_id)
    assert project["last_opened_at"]
    assert project["name"] in shell.windowTitle()
    assert project["name"] in shell.project_label.text()
    assert shell.settings.value("projects/last") == shell.project_id


def test_new_scenarios_land_in_the_current_project(shell):
    sid = scenarios_repo.create_scenario("UI scenario", [])
    assert projects_repo.find_project_for_scenario(sid) == shell.project_id


def test_picker_lists_marks_current_and_protects_it(shell, qtbot):
    other = projects_repo.create_project("Picker other")
    dlg = ProjectPickerDialog(shell.project_id, shell.t, shell)
    qtbot.addWidget(dlg)
    from PyQt6.QtWidgets import QLabel
    badges = [lbl.text() for lbl in dlg.list.findChildren(QLabel) if lbl.objectName() == "projectItemBadge"]
    assert badges == [shell.t("project_current_marker")]
    assert "Picker other" in dlg.item_names()
    dlg._select(shell.project_id)
    dlg.delete_selected()  # refused for the open project, no question asked
    assert projects_repo.get_project(shell.project_id) is not None
    dlg.search_edit.setText("picker oth")
    assert dlg.item_names() == ["Picker other"]
    dlg.open_selected()
    assert dlg.chosen_id == other and dlg.result() == QDialog.DialogCode.Accepted


def test_picker_create_and_delete(shell, qtbot, monkeypatch):
    dlg = ProjectPickerDialog(shell.project_id, shell.t, shell)
    qtbot.addWidget(dlg)

    def fake_exec(self):
        self.name_edit.setText("Created in picker")
        return True
    monkeypatch.setattr(ProjectSettingsDialog, "exec", fake_exec)
    dlg.create_project()
    created = dlg.selected_id()
    assert projects_repo.get_project(created)["name"] == "Created in picker"

    from PyQt6.QtWidgets import QMessageBox
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
    dlg.delete_selected()
    assert projects_repo.get_project(created) is None


def test_switch_project_relaunches_with_project_arg(shell, monkeypatch):
    calls = []
    from PyQt6.QtCore import QProcess
    monkeypatch.setattr(QProcess, "startDetached", staticmethod(lambda prog, args: calls.append([prog, *args]) or True))
    monkeypatch.setattr(shell, "close", lambda: calls.append("closed"))
    target = projects_repo.create_project("Switch target")
    shell.switch_project(target)
    assert calls[0][-2:] == ["--project", target]
    assert calls[0][1].endswith("run.py")
    assert calls[1] == "closed"


def test_project_settings_rename_updates_title(shell, monkeypatch):
    def fake_exec(self):
        self.name_edit.setText("Renamed project")
        self.description_edit.setPlainText("about it")
        return True
    monkeypatch.setattr(ProjectSettingsDialog, "exec", fake_exec)
    shell.edit_project_settings()
    assert projects_repo.get_project(shell.project_id)["description"] == "about it"
    assert "Renamed project" in shell.windowTitle()


def test_settings_dialog_rejects_empty_name(shell, qtbot):
    dlg = ProjectSettingsDialog({"name": "x"}, shell.t, shell)
    qtbot.addWidget(dlg)
    dlg.name_edit.setText("  ")
    dlg._accept()
    assert dlg.result() != QDialog.DialogCode.Accepted
    assert dlg.error_label.text() == shell.t("error_project_name_empty")


def test_export_current_project(shell, tmp_path, monkeypatch):
    out = tmp_path / "exported.watproj"
    monkeypatch.setattr("PyQt6.QtWidgets.QFileDialog.getSaveFileName", lambda *a, **k: (str(out), ""))
    shell.export_current_project()
    imported = projects_repo.import_project(out)
    assert projects_repo.get_project(imported)["name"] == projects_repo.get_project(shell.project_id)["name"]
