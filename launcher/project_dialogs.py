"""
The launcher's project window (Start). Same look and actions as the
program's File → Open project (src/widgets/project_dialogs.py), but every
change goes through the program (program_api.py): the launcher doesn't
know the project format.

ProjectPickerDialog — list with search; create, import, open; per-project
context menu (open, name & description, duplicate, export, move to trash).
`chosen_id` is set when the user opens a project; what "open" means is up
to the caller (the program relaunches itself, the launcher starts the
program).

ProjectSettingsDialog — name + description (create / edit).
"""

from datetime import datetime, timezone

from PyQt6.QtCore import Qt, QSize
from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QListWidget, QListWidgetItem, QPushButton,
    QLineEdit, QPlainTextEdit, QDialogButtonBox, QLabel, QMessageBox, QFileDialog,
    QInputDialog, QFormLayout, QWidget, QMenu, QAbstractItemView,
)

from .program_api import ProgramApiError, EXPORT_EXT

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


def format_opened(stamp, tr) -> str:
    """'opened 25.11.2026 06:52' in the user's locale, or 'never opened'."""
    if not stamp:
        return tr("launcher_never_opened")
    try:
        dt = datetime.strptime(stamp, "%Y-%m-%d %H:%M:%S").replace(tzinfo=timezone.utc).astimezone()
    except ValueError:
        return stamp
    return tr("project_opened_at").format(when=dt.strftime("%d.%m.%Y %H:%M"))


class ProjectItemWidget(QWidget):
    """One row: name (bold) · description · scenarios + last opened."""

    def __init__(self, project: dict, tr, is_current=False, parent=None):
        super().__init__(parent)
        self.setObjectName("projectItem")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 8, 12, 8)
        layout.setSpacing(2)
        top = QHBoxLayout()
        self.name_label = QLabel(project["name"])
        self.name_label.setObjectName("projectItemName")
        font = self.name_label.font()
        font.setBold(True)
        font.setPointSizeF(font.pointSizeF() + 1)
        self.name_label.setFont(font)
        top.addWidget(self.name_label, stretch=1)
        if is_current:
            badge = QLabel(tr("project_current_marker"))
            badge.setObjectName("projectItemBadge")
            top.addWidget(badge)
        layout.addLayout(top)
        if project.get("description"):
            desc = QLabel(project["description"].splitlines()[0])
            desc.setObjectName("projectItemDescription")
            desc.setToolTip(project["description"])
            layout.addWidget(desc)
        meta = QLabel(tr("project_scenarios_count").format(count=project.get("scenario_count", 0))
                      + "   ·   " + format_opened(project.get("last_opened_at"), tr))
        meta.setObjectName("projectItemMeta")
        layout.addWidget(meta)
        for label in self.findChildren(QLabel):
            label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents)


class ProjectPickerDialog(QDialog):
    def __init__(self, api, tr, parent=None, current_id=None, open_text_key="launcher_open"):
        super().__init__(parent)
        self.api = api
        self._projects = []
        self._tr = tr
        self.current_id = current_id
        self.chosen_id = None
        self.setWindowTitle(tr("dialog_open_project_title"))
        self.resize(640, 520)

        layout = QVBoxLayout(self)
        layout.setSpacing(10)
        top = QHBoxLayout()
        self.search_edit = QLineEdit()
        self.search_edit.setPlaceholderText(tr("launcher_search_placeholder"))
        self.search_edit.setClearButtonEnabled(True)
        self.search_edit.textChanged.connect(lambda *_: self.refresh(reload=False))
        self.search_edit.returnPressed.connect(self.open_selected)
        top.addWidget(self.search_edit, stretch=1)
        self.import_btn = QPushButton(tr("btn_import_project"))
        self.import_btn.clicked.connect(self.import_project)
        top.addWidget(self.import_btn)
        self.new_btn = QPushButton(tr("btn_new_project"))
        self.new_btn.clicked.connect(self.create_project)
        top.addWidget(self.new_btn)
        layout.addLayout(top)

        self.list = QListWidget()
        self.list.setObjectName("projectList")
        # the app stylesheet pads list items by 10px; here every row is a
        # widget with its own margins — that padding would squash the rows
        self.list.setStyleSheet("QListWidget#projectList::item { padding: 0px; margin: 2px 0px; }")
        self.list.setSelectionMode(QAbstractItemView.SelectionMode.SingleSelection)
        self.list.setSpacing(2)
        self.list.itemDoubleClicked.connect(lambda _item: self.open_selected())
        self.list.currentItemChanged.connect(lambda *_: self._update_buttons())
        self.list.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.list.customContextMenuRequested.connect(self._context_menu)
        layout.addWidget(self.list, stretch=1)

        self.empty_label = QLabel(tr("launcher_no_projects"))
        self.empty_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.empty_label.setObjectName("projectListEmpty")
        layout.addWidget(self.empty_label)

        bottom = QHBoxLayout()
        self.more_btn = QPushButton("⋯")
        self.more_btn.setProperty("class", "circleBtn")
        self.more_btn.setToolTip(tr("tooltip_project_actions"))
        self.more_btn.clicked.connect(lambda: self._context_menu(None))
        bottom.addWidget(self.more_btn)
        bottom.addStretch()
        self.cancel_btn = QPushButton(tr("launcher_cancel"))
        self.cancel_btn.clicked.connect(self.reject)
        bottom.addWidget(self.cancel_btn)
        self.open_btn = QPushButton(tr(open_text_key))
        self.open_btn.setProperty("class", "primaryBtn")
        self.open_btn.setDefault(True)
        self.open_btn.clicked.connect(self.open_selected)
        bottom.addWidget(self.open_btn)
        layout.addLayout(bottom)
        self.refresh()

    # ---------------- talking to the program ----------------
    def _call(self, title_key, fn, *args):
        """Runs a program command with a wait cursor; shows its error.
        Returns (ok, result)."""
        from PyQt6.QtWidgets import QApplication
        QApplication.setOverrideCursor(Qt.CursorShape.WaitCursor)
        try:
            return True, fn(*args)
        except ProgramApiError as e:
            QApplication.restoreOverrideCursor()
            QMessageBox.critical(self, self._tr(title_key), self.error_text(e))
            return False, None
        finally:
            if QApplication.overrideCursor() is not None:
                QApplication.restoreOverrideCursor()

    def error_text(self, e: ProgramApiError) -> str:
        key = f"launcher_api_error_{e.code}"
        text = self._tr(key)
        if text == key:
            text = self._tr("launcher_api_error_failed")
        return text + (f"\n\n{e.message}" if e.message else "")

    def _project(self, pid):
        return next((p for p in self._projects if p["id"] == pid), None)

    # ---------------- list ----------------
    def refresh(self, reload=True):
        query = self.search_edit.text().strip().lower()
        selected = self.selected_id()
        if reload:
            ok, projects = self._call("dialog_open_project_title", self.api.list_projects)
            if ok:
                self._projects = projects or []
        self.list.clear()
        all_projects = self._projects
        for p in all_projects:
            if query and query not in p["name"].lower() and query not in (p.get("description") or "").lower():
                continue
            item = QListWidgetItem()
            item.setData(ID_ROLE, p["id"])
            item.setData(Qt.ItemDataRole.AccessibleTextRole, p["name"])
            widget = ProjectItemWidget(p, self._tr, is_current=p["id"] == self.current_id)
            self.list.addItem(item)
            self.list.setItemWidget(item, widget)
            # measure AFTER the widget is in the list and polished by the
            # stylesheet — before that, fonts/paddings aren't final and rows overlap
            widget.ensurePolished()
            for child in widget.findChildren(QWidget):
                child.ensurePolished()
            widget.layout().activate()
            item.setSizeHint(QSize(0, widget.sizeHint().height() + 6))
        self.empty_label.setVisible(not all_projects)
        self.list.setVisible(bool(all_projects))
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

    def item_names(self) -> list:
        return [self.list.item(i).data(Qt.ItemDataRole.AccessibleTextRole) for i in range(self.list.count())]

    def _update_buttons(self):
        pid = self.selected_id()
        self.open_btn.setEnabled(bool(pid))
        self.more_btn.setEnabled(bool(pid))

    def _select(self, pid) -> bool:
        for i in range(self.list.count()):
            if self.list.item(i).data(ID_ROLE) == pid:
                self.list.setCurrentRow(i)
                return True
        return False

    def _context_menu(self, pos):
        if pos is not None:
            item = self.list.itemAt(pos)
            if item is None:
                return
            self.list.setCurrentItem(item)
        pid = self.selected_id()
        if not pid:
            return
        t = self._tr
        menu = QMenu(self)
        actions = {
            menu.addAction(t("btn_open_project")): self.open_selected,
            menu.addAction(t("launcher_rename")): self.edit_selected,
            menu.addAction(t("btn_duplicate_project")): self.duplicate_selected,
            menu.addAction(t("launcher_export")): self.export_selected,
        }
        menu.addSeparator()
        delete = menu.addAction(t("launcher_delete"))
        delete.setEnabled(pid != self.current_id)  # not the project this window has open
        actions[delete] = self.delete_selected
        where = self.list.viewport().mapToGlobal(pos) if pos is not None else \
            self.more_btn.mapToGlobal(self.more_btn.rect().bottomLeft())
        chosen = menu.exec(where)
        if chosen in actions:
            actions[chosen]()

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
        ok, project = self._call("btn_new_project", self.api.create_project, name, description)
        if not ok:
            return
        self.search_edit.clear()
        self.refresh()
        self._select(project["id"])

    def edit_selected(self):
        pid = self.selected_id()
        if not pid:
            return
        dlg = ProjectSettingsDialog(self._project(pid) or {}, self._tr, self, title_key="launcher_rename")
        if dlg.exec():
            name, description = dlg.values()
            self._call("launcher_rename", self.api.update_project, pid, name, description)
            self.refresh()

    def import_project(self):
        path, _ = QFileDialog.getOpenFileName(
            self, self._tr("btn_import_project"), "",
            f"WAT Pro (*{EXPORT_EXT});;Zip (*.zip)")
        if not path:
            return
        ok, pid = self._call("btn_import_project", self.api.import_project, path)
        if not ok:
            return
        self.search_edit.clear()
        self.refresh()
        self._select(pid)

    def export_selected(self):
        pid = self.selected_id()
        if not pid:
            return
        name = (self._project(pid) or {}).get("name", "project")
        safe = "".join(ch if ch.isalnum() or ch in " -_." else "_" for ch in name).strip() or "project"
        path, _ = QFileDialog.getSaveFileName(
            self, self._tr("launcher_export"), safe + EXPORT_EXT, f"WAT Pro (*{EXPORT_EXT})")
        if not path:
            return
        self._call("launcher_export", self.api.export_project, pid, path)

    def duplicate_selected(self):
        pid = self.selected_id()
        if not pid:
            return
        source = self._project(pid) or {"name": ""}
        name, ok = QInputDialog.getText(
            self, self._tr("btn_duplicate_project"), self._tr("label_project_name"),
            text=self._tr("project_copy_name").format(name=source["name"]))
        if not ok or not name.strip():
            return
        ok, new_id = self._call("btn_duplicate_project", self.api.duplicate_project, pid, name)
        if not ok:
            return
        self.refresh()
        self._select(new_id)

    def delete_selected(self):
        pid = self.selected_id()
        if not pid or pid == self.current_id:
            return
        name = (self._project(pid) or {}).get("name", pid)
        answer = QMessageBox.question(self, self._tr("launcher_delete"),
                                      self._tr("confirm_delete_project").format(name=name))
        if answer != QMessageBox.StandardButton.Yes:
            return
        self._call("launcher_delete", self.api.delete_project, pid)
        self.refresh()
