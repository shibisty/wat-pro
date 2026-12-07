"""
Project → Variables…: variable groups of the project, like environments in
Postman. Left: groups (add, duplicate, rename, delete, ★ = the project's
default). Right: the group's variables — on/off, name, value, secret.

{{name}} in steps and the start URL is replaced with the value of the
active group (core/variables.py, data/variables_repo.py). A group can be
imported from / exported to a Postman environment file.

Nothing is written until Save; the dialog edits a copy.
"""

import copy
import json

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QColor
from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QListWidget, QListWidgetItem, QPushButton, QLabel,
    QTableWidget, QTableWidgetItem, QHeaderView, QInputDialog, QMessageBox, QFileDialog,
    QSplitter, QWidget, QStyledItemDelegate, QAbstractItemView, QLineEdit,
)

from ..data import variables_repo

COL_ON, COL_NAME, COL_VALUE, COL_SECRET = range(4)
MASK = "••••••"


class _ValueDelegate(QStyledItemDelegate):
    """Secret values are shown as dots; editing shows them in a password field."""

    def __init__(self, table):
        super().__init__(table)
        self.table = table

    def _secret(self, index):
        item = self.table.item(index.row(), COL_SECRET)
        return item is not None and item.checkState() == Qt.CheckState.Checked

    def initStyleOption(self, option, index):
        super().initStyleOption(option, index)
        if self._secret(index) and option.text:
            option.text = MASK

    def createEditor(self, parent, option, index):
        editor = super().createEditor(parent, option, index)
        if isinstance(editor, QLineEdit) and self._secret(index):
            editor.setEchoMode(QLineEdit.EchoMode.PasswordEchoOnEdit)
        return editor


class VariablesDialog(QDialog):
    def __init__(self, project_id: str, tr, parent=None):
        super().__init__(parent)
        self.project_id = project_id
        self._tr = tr
        self.data = variables_repo.load(project_id)
        self._current = -1
        self._loading = False
        self.saved = False
        self.setWindowTitle(tr("dialog_variables_title"))
        self.resize(1000, 580)

        layout = QVBoxLayout(self)
        hint = QLabel(tr("vars_hint"))
        hint.setWordWrap(True)
        hint.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(hint)

        splitter = QSplitter(Qt.Orientation.Horizontal)
        layout.addWidget(splitter, stretch=1)

        # ---- groups ----
        left = QWidget()
        left_l = QVBoxLayout(left)
        left_l.setContentsMargins(0, 0, 0, 0)
        self.groups_list = QListWidget()
        self.groups_list.currentRowChanged.connect(self._on_group_changed)
        self.groups_list.itemDoubleClicked.connect(lambda *_: self.rename_group())
        left_l.addWidget(self.groups_list, stretch=1)
        row1 = QHBoxLayout()
        self.add_group_btn = self._btn(tr("vars_add_group"), self.add_group, row1)
        self.dup_group_btn = self._btn(tr("vars_duplicate_group"), self.duplicate_group, row1)
        left_l.addLayout(row1)
        row2 = QHBoxLayout()
        self.rename_group_btn = self._btn(tr("vars_rename_group"), self.rename_group, row2)
        self.default_btn = self._btn(tr("vars_make_default"), self.toggle_default, row2)
        self.delete_group_btn = self._btn(tr("vars_delete_group"), self.delete_group, row2)
        left_l.addLayout(row2)
        row3 = QHBoxLayout()
        self.import_btn = self._btn(tr("vars_import"), self.import_postman, row3)
        self.export_btn = self._btn(tr("vars_export"), self.export_postman, row3)
        left_l.addLayout(row3)
        splitter.addWidget(left)

        # ---- variables ----
        right = QWidget()
        right_l = QVBoxLayout(right)
        right_l.setContentsMargins(0, 0, 0, 0)
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["", tr("vars_col_name"), tr("vars_col_value"), tr("vars_col_secret")])
        header = self.table.horizontalHeader()
        header.setSectionResizeMode(COL_ON, QHeaderView.ResizeMode.ResizeToContents)
        header.setSectionResizeMode(COL_NAME, QHeaderView.ResizeMode.Interactive)
        header.setSectionResizeMode(COL_VALUE, QHeaderView.ResizeMode.Stretch)
        header.setSectionResizeMode(COL_SECRET, QHeaderView.ResizeMode.ResizeToContents)
        self.table.setColumnWidth(COL_NAME, 170)
        self.table.verticalHeader().setVisible(False)
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setItemDelegateForColumn(COL_VALUE, _ValueDelegate(self.table))
        self.table.itemChanged.connect(self._on_item_changed)
        right_l.addWidget(self.table, stretch=1)
        row4 = QHBoxLayout()
        self.add_var_btn = self._btn(tr("vars_add_variable"), self.add_variable, row4)
        self.remove_var_btn = self._btn(tr("vars_remove_variable"), self.remove_variables, row4)
        row4.addStretch()
        right_l.addLayout(row4)
        splitter.addWidget(right)
        splitter.setSizes([280, 700])

        self.error_label = QLabel()
        self.error_label.setObjectName("dialogErrorLabel")
        self.error_label.setWordWrap(True)
        layout.addWidget(self.error_label)

        bottom = QHBoxLayout()
        bottom.addStretch()
        cancel = QPushButton(tr("btn_cancel"))
        cancel.setAutoDefault(False)
        cancel.clicked.connect(self.reject)
        bottom.addWidget(cancel)
        self.save_btn = QPushButton(tr("btn_save"))
        self.save_btn.setProperty("class", "primaryBtn")
        self.save_btn.clicked.connect(self.save)
        bottom.addWidget(self.save_btn)
        layout.addLayout(bottom)

        self._fill_groups(0)

    def _btn(self, text, slot, row):
        b = QPushButton(text)
        b.setAutoDefault(False)
        b.clicked.connect(lambda *_: slot())
        row.addWidget(b)
        return b

    # ---------------- groups ----------------
    def _group_label(self, g):
        star = "★ " if g["id"] == self.data.get("default_group") else ""
        return f"{star}{g['name']}  ({len([v for v in g['variables'] if v.get('key')])})"

    def _fill_groups(self, select=None):
        self._store_table()
        self.groups_list.blockSignals(True)
        self.groups_list.clear()
        for g in self.data["groups"]:
            item = QListWidgetItem(self._group_label(g))
            item.setData(Qt.ItemDataRole.UserRole, g["id"])
            self.groups_list.addItem(item)
        self.groups_list.blockSignals(False)
        self._current = -1
        if self.data["groups"]:
            row = select if select is not None and 0 <= select < len(self.data["groups"]) else 0
            self.groups_list.setCurrentRow(row)
            self._on_group_changed(row)
        else:
            self._load_table(None)
        self._update_buttons()

    def _update_buttons(self):
        has = self.current_group() is not None
        for b in (self.dup_group_btn, self.rename_group_btn, self.default_btn, self.delete_group_btn,
                  self.export_btn, self.add_var_btn, self.remove_var_btn):
            b.setEnabled(has)
        self.table.setEnabled(has)
        g = self.current_group()
        is_default = bool(g) and g["id"] == self.data.get("default_group")
        self.default_btn.setText(self._tr("vars_unmake_default" if is_default else "vars_make_default"))

    def current_group(self):
        row = self.groups_list.currentRow()
        return self.data["groups"][row] if 0 <= row < len(self.data["groups"]) else None

    def _on_group_changed(self, row):
        if row == self._current:
            return
        self._store_table()
        self._current = row
        self._load_table(self.current_group())
        self._update_buttons()

    def _ask_name(self, title_key, text=""):
        name, ok = QInputDialog.getText(self, self._tr(title_key), self._tr("vars_group_name"), text=text)
        name = (name or "").strip()
        return name if ok and name else None

    def _free_name(self, name, except_group=None):
        """The name if no other group has it (any case); else None + an error."""
        name = (name or "").strip()
        if not name:
            return None
        if any(g["name"].lower() == name.lower() for g in self.data["groups"] if g is not except_group):
            self.error_label.setText(self._tr("vars_err_duplicate_group_name").format(name=name))
            return None
        return name

    def add_group(self, name=None):
        name = self._free_name(name or self._ask_name("vars_add_group"))
        if not name:
            return None
        self._store_table()
        g = variables_repo.new_group(name)
        self.data["groups"].append(g)
        if len(self.data["groups"]) == 1:
            self.data["default_group"] = g["id"]  # the first group is used right away
        self._fill_groups(len(self.data["groups"]) - 1)
        return g

    def duplicate_group(self, name=None):
        src = self.current_group()
        if src is None:
            return None
        self._store_table()
        name = self._free_name(name or self._ask_name(
            "vars_duplicate_group", self._tr("project_copy_name").format(name=src["name"])))
        if not name:
            return None
        g = variables_repo.new_group(name, copy.deepcopy(src["variables"]))
        self.data["groups"].append(g)
        self._fill_groups(len(self.data["groups"]) - 1)
        return g

    def rename_group(self, name=None):
        g = self.current_group()
        if g is None:
            return
        name = self._free_name(name or self._ask_name("vars_rename_group", g["name"]), except_group=g)
        if name:
            g["name"] = name
            self._fill_groups(self.groups_list.currentRow())

    def toggle_default(self):
        g = self.current_group()
        if g is None:
            return
        self.data["default_group"] = None if self.data.get("default_group") == g["id"] else g["id"]
        self._fill_groups(self.groups_list.currentRow())

    def delete_group(self, confirm=True):
        g = self.current_group()
        if g is None:
            return
        if confirm and QMessageBox.question(
                self, self._tr("vars_delete_group"), self._tr("vars_delete_confirm").format(name=g["name"]),
        ) != QMessageBox.StandardButton.Yes:
            return
        row = self.groups_list.currentRow()
        self._current = -1  # don't store the table into the group being removed
        self.data["groups"].remove(g)
        if self.data.get("default_group") == g["id"]:
            self.data["default_group"] = None
        self._fill_groups(max(0, row - 1))

    # ---------------- variables table ----------------
    def _load_table(self, group):
        self._loading = True
        self.table.setRowCount(0)
        for v in (group or {}).get("variables", []):
            self._append_row(v)
        self._loading = False
        self._mark_errors()

    def _append_row(self, v):
        r = self.table.rowCount()
        self.table.insertRow(r)
        on = QTableWidgetItem()
        on.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
        on.setCheckState(Qt.CheckState.Checked if v.get("enabled", True) else Qt.CheckState.Unchecked)
        self.table.setItem(r, COL_ON, on)
        self.table.setItem(r, COL_NAME, QTableWidgetItem(v.get("key", "")))
        self.table.setItem(r, COL_VALUE, QTableWidgetItem(v.get("value", "")))
        secret = QTableWidgetItem()
        secret.setFlags(Qt.ItemFlag.ItemIsUserCheckable | Qt.ItemFlag.ItemIsEnabled | Qt.ItemFlag.ItemIsSelectable)
        secret.setCheckState(Qt.CheckState.Checked if v.get("secret") else Qt.CheckState.Unchecked)
        self.table.setItem(r, COL_SECRET, secret)
        return r

    def _store_table(self):
        if not hasattr(self, "table") or not (0 <= self._current < len(self.data["groups"])):
            return
        rows = []
        for r in range(self.table.rowCount()):
            def text(c):
                it = self.table.item(r, c)
                return it.text() if it else ""
            def checked(c):
                it = self.table.item(r, c)
                return bool(it) and it.checkState() == Qt.CheckState.Checked
            rows.append({"key": text(COL_NAME).strip(), "value": text(COL_VALUE),
                         "enabled": checked(COL_ON), "secret": checked(COL_SECRET)})
        self.data["groups"][self._current]["variables"] = rows

    def add_variable(self, key="", value=""):
        if self.current_group() is None:
            return -1
        r = self._append_row({"key": key, "value": value, "enabled": True})
        self.table.setCurrentCell(r, COL_NAME)
        if not key:
            self.table.editItem(self.table.item(r, COL_NAME))
        self._store_table()
        return r

    def remove_variables(self):
        rows = sorted({i.row() for i in self.table.selectedIndexes()}, reverse=True)
        for r in rows:
            self.table.removeRow(r)
        self._store_table()
        self._mark_errors()

    def _on_item_changed(self, item):
        if self._loading:
            return
        if item.column() == COL_SECRET:
            self.table.viewport().update()
        self._store_table()
        self._mark_errors()
        row = self.groups_list.currentRow()
        if row >= 0:
            self.groups_list.item(row).setText(self._group_label(self.data["groups"][row]))

    def _mark_errors(self):
        problems = variables_repo.validate(self.data)
        self._loading = True
        bad_rows = {vi for gi, vi, _c in problems if gi == self._current and vi is not None}
        for r in range(self.table.rowCount()):
            it = self.table.item(r, COL_NAME)
            if it is not None:
                it.setBackground(QColor(220, 60, 60, 70) if r in bad_rows else QColor(0, 0, 0, 0))
        self._loading = False
        if problems:
            gi, vi, code = problems[0]
            g = self.data["groups"][gi]
            name = g["variables"][vi]["key"] if vi is not None else g["name"]
            self.error_label.setText(self._tr(f"vars_err_{code}").format(name=name, group=g["name"]))
        else:
            self.error_label.setText("")
        self.save_btn.setEnabled(not problems)
        return problems

    # ---------------- Postman files ----------------
    def import_postman(self, path=None):
        path = path or QFileDialog.getOpenFileName(self, self._tr("vars_import"), "", "JSON (*.json)")[0]
        if not path:
            return None
        try:
            with open(path, "r", encoding="utf-8-sig") as f:
                env = json.load(f)
            values = env.get("values") if isinstance(env, dict) else None
            if not isinstance(values, list):
                raise ValueError("no \"values\" list")
            variables = [{"key": str(v.get("key", "")).strip(), "value": "" if v.get("value") is None else str(v["value"]),
                          "enabled": bool(v.get("enabled", True)), "secret": v.get("type") == "secret"}
                         for v in values if isinstance(v, dict) and str(v.get("key", "")).strip()]
        except (OSError, ValueError, AttributeError) as e:
            self.error_label.setText(self._tr("vars_import_failed").format(error=e))
            return None
        name = str(env.get("name") or "Imported").strip()
        taken = {g["name"].lower() for g in self.data["groups"]}
        base, n = name, 2
        while name.lower() in taken:
            name, n = f"{base} ({n})", n + 1
        self._store_table()
        g = variables_repo.new_group(name, variables)
        self.data["groups"].append(g)
        self._fill_groups(len(self.data["groups"]) - 1)
        return g

    def export_postman(self, path=None):
        g = self.current_group()
        if g is None:
            return None
        self._store_table()
        path = path or QFileDialog.getSaveFileName(
            self, self._tr("vars_export"), f"{g['name']}.postman_environment.json", "JSON (*.json)")[0]
        if not path:
            return None
        env = {"name": g["name"], "_postman_variable_scope": "environment",
               "values": [{"key": v["key"], "value": v["value"], "enabled": v.get("enabled", True),
                           "type": "secret" if v.get("secret") else "default"}
                          for v in g["variables"] if v.get("key")]}
        with open(path, "w", encoding="utf-8") as f:
            json.dump(env, f, ensure_ascii=False, indent=2)
        return path

    # ---------------- save ----------------
    def save(self):
        self._store_table()
        if self._mark_errors():
            return False
        variables_repo.save(self.project_id, self.data)
        self.saved = True
        self.accept()
        return True
