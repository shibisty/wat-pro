"""
Project dialogs inside the program: pick/create/import/duplicate/delete a
project, and edit the current project's name/description.

The launcher will get its own, richer project screen; this one keeps the
program usable on its own (File → Open project…) and is what tests drive.
"""

from PyQt6.QtCore import Qt
from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QListWidget, QListWidgetItem, QPushButton,
    QLineEdit, QPlainTextEdit, QDialogButtonBox, QLabel, QMessageBox, QFileDialog,
    QInputDialog, QFormLayout,
)

from ..data import projects_repo

ID_ROLE = Qt.ItemDataRole.UserRole


class ProjectSettingsDialog(QDialog):
    def __init__(self, project: dict, tr, parent=None, title_key="menu_project_settings"):
        super().__init__(parent)
        self._tr = tr
        self.setWindowTitle(tr(title_key))
        self.resize(480, 300)
        form = QFormLayout(self)
        self.name_edit = QLineEdit(project.get("name", ""))
        self.description_edit = QPlainTextEdit(project.get("description", ""))
        form.addRow(tr("label_project_name"), self.name_edit)
        form.addRow(tr("label_project_description"), self.description_edit)
        self.error_label = QLabel()
        self.error_label.setObjectName("dialogErrorLabel")
        form.addRow(self.error_label)
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        form.addRow(buttons)
        self.name_edit.setFocus()

    def _accept(self):
        if not self.name_edit.text().strip():
            self.error_label.setText(self._tr("error_project_name_empty"))
            return
        self.accept()

    def values(self):
        return self.name_edit.text().strip(), self.description_edit.toPlainText().strip()


class ProjectPickerDialog(QDialog):
    """Lists projects; `chosen_id` is set when the user opens one."""

    def __init__(self, current_id, tr, parent=None):
        super().__init__(parent)
        self._tr = tr
        self.current_id = current_id
        self.chosen_id = None
        self.setWindowTitle(tr("dialog_open_project_title"))
        self.resize(560, 420)

        layout = QVBoxLayout(self)
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText(tr("placeholder_table_search"))
        self.search_edit.textChanged.connect(self.refresh)
        layout.addWidget(self.search_edit)

        self.list = QListWidget()
        self.list.itemDoubleClicked.connect(lambda _item: self.open_selected())
        self.list.currentItemChanged.connect(lambda *_: self._update_buttons())
        layout.addWidget(self.list, stretch=1)

        row = QHBoxLayout()

        def btn(key, slot):
            b = QPushButton(tr(key))
            b.clicked.connect(slot)
            row.addWidget(b)
            return b

        self.new_btn = btn("btn_new_project", self.create_project)
        self.import_btn = btn("btn_import_project", self.import_project)
        self.duplicate_btn = btn("btn_duplicate_project", self.duplicate_selected)
        self.delete_btn = btn("btn_delete_project", self.delete_selected)
        row.addStretch()
        self.open_btn = btn("btn_open_project", self.open_selected)
        self.open_btn.setDefault(True)
        layout.addLayout(row)
        self.refresh()

    # ---------------- list ----------------
    def refresh(self, *_):
        query = self.search_edit.text().strip().lower()
        selected = self.selected_id()
        self.list.clear()
        for p in projects_repo.list_projects():
            if query and query not in p["name"].lower() and query not in (p.get("description") or "").lower():
                continue
            text = p["name"] + "   ·   " + self._tr("project_scenarios_count").format(count=p["scenario_count"])
            if p["id"] == self.current_id:
                text += "   " + self._tr("project_current_marker")
            item = QListWidgetItem(text)
            item.setData(ID_ROLE, p["id"])
            item.setToolTip(p.get("description") or p["name"])
            self.list.addItem(item)
        # keep the selection; otherwise highlight the open project, else the first row
        for pid in (selected, self.current_id):
            if pid and self._select(pid):
                break
        else:
            if self.list.count():
                self.list.setCurrentRow(0)
        self._update_buttons()

    def selected_id(self):
        item = self.list.currentItem() if hasattr(self, "list") else None
        return item.data(ID_ROLE) if item else None

    def _update_buttons(self):
        pid = self.selected_id()
        self.open_btn.setEnabled(bool(pid))
        self.duplicate_btn.setEnabled(bool(pid))
        # the project this window has open can't be deleted from inside it
        self.delete_btn.setEnabled(bool(pid) and pid != self.current_id)

    def _select(self, pid) -> bool:
        for i in range(self.list.count()):
            if self.list.item(i).data(ID_ROLE) == pid:
                self.list.setCurrentRow(i)
                return True
        return False

    # ---------------- actions ----------------
    def open_selected(self):
        pid = self.selected_id()
        if pid:
            self.chosen_id = pid
            self.accept()

    def create_project(self):
        dlg = ProjectSettingsDialog({}, self._tr, self, title_key="btn_new_project")
        if not dlg.exec():
            return
        name, description = dlg.values()
        pid = projects_repo.create_project(name, description)
        self.search_edit.clear()
        self.refresh()
        self._select(pid)

    def import_project(self):
        path, _ = QFileDialog.getOpenFileName(
            self, self._tr("btn_import_project"), "",
            f"WAT Pro (*{projects_repo.EXPORT_EXT});;Zip (*.zip)")
        if not path:
            return
        try:
            pid = projects_repo.import_project(path)
        except Exception as e:
            QMessageBox.critical(self, self._tr("btn_import_project"), str(e))
            return
        self.search_edit.clear()
        self.refresh()
        self._select(pid)

    def duplicate_selected(self):
        pid = self.selected_id()
        if not pid:
            return
        source = projects_repo.get_project(pid)
        name, ok = QInputDialog.getText(
            self, self._tr("btn_duplicate_project"), self._tr("label_project_name"),
            text=self._tr("project_copy_name").format(name=source["name"]))
        if not ok or not name.strip():
            return
        new_id = projects_repo.duplicate_project(pid, name)
        self.refresh()
        self._select(new_id)

    def delete_selected(self):
        pid = self.selected_id()
        if not pid or pid == self.current_id:
            return
        name = projects_repo.get_project(pid)["name"]
        answer = QMessageBox.question(self, self._tr("btn_delete_project"),
                                      self._tr("confirm_delete_project").format(name=name))
        if answer != QMessageBox.StandardButton.Yes:
            return
        projects_repo.delete_project(pid)
        self.refresh()
