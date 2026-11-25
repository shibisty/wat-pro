"""
The "Storage" panel — view AND edit localStorage / sessionStorage of the
current page.

The widget itself never talks to the page: it emits signals with what
the user asked for (`changesRequested(kind, ops)`, `refreshRequested`,
`makeStepRequested(kind, key, value)`), and BrowserMixin turns them into
runJavaScript calls (web/inspect_js.build_storage_write_js) and then
re-reads the storage. That keeps all JS escaping in one place.

ops = [{"op": "set", "key", "value"} | {"op": "remove", "key"} | {"op": "clear"}]

Editing: double-click a key or value cell to edit it inline (renaming a
key = set new + remove old); long or multi-line values open a dialog
with a "Format JSON" button instead. Search and column sorting work as
before.
"""

import json

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QLineEdit, QTableWidget, QTableWidgetItem,
    QHeaderView, QComboBox, QLabel, QPushButton, QMenu, QApplication, QDialog,
    QDialogButtonBox, QPlainTextEdit, QMessageBox, QFileDialog, QAbstractItemView,
)

from .format_utils import format_size, NumericTableWidgetItem

KINDS = ("localStorage", "sessionStorage")
LONG_VALUE_CHARS = 200
KEY_ROLE = Qt.ItemDataRole.UserRole  # original key stored on the key cell


class ValueEditDialog(QDialog):
    """Multi-line editor for a single key/value pair."""

    def __init__(self, key: str, value: str, tr, parent=None, new_item=False):
        super().__init__(parent)
        self._tr = tr
        self.setWindowTitle(tr("dialog_storage_edit_title"))
        self.resize(640, 460)
        layout = QVBoxLayout(self)

        self.key_edit = QLineEdit(key)
        self.key_edit.setPlaceholderText(tr("col_key"))
        layout.addWidget(self.key_edit)

        self.value_edit = QPlainTextEdit(value)
        self.value_edit.setPlaceholderText(tr("col_value"))
        layout.addWidget(self.value_edit, stretch=1)

        bottom = QHBoxLayout()
        self.format_btn = QPushButton(tr("btn_format_json"))
        self.format_btn.clicked.connect(self._format_json)
        bottom.addWidget(self.format_btn)
        self.error_label = QLabel()
        self.error_label.setObjectName("dialogErrorLabel")
        bottom.addWidget(self.error_label, stretch=1)
        buttons = QDialogButtonBox(
            QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel
        )
        buttons.accepted.connect(self._accept)
        buttons.rejected.connect(self.reject)
        bottom.addWidget(buttons)
        layout.addLayout(bottom)

        (self.key_edit if new_item else self.value_edit).setFocus()

    def _format_json(self):
        try:
            data = json.loads(self.value_edit.toPlainText())
        except ValueError as e:
            self.error_label.setText(self._tr("storage_not_json").format(error=e))
            return
        self.error_label.clear()
        self.value_edit.setPlainText(json.dumps(data, ensure_ascii=False, indent=2))

    def _accept(self):
        if not self.key_edit.text():
            self.error_label.setText(self._tr("storage_key_empty"))
            return
        self.accept()

    def result_pair(self):
        return self.key_edit.text(), self.value_edit.toPlainText()


class StorageView(QWidget):
    changesRequested = pyqtSignal(str, list)        # kind, ops
    refreshRequested = pyqtSignal()
    makeStepRequested = pyqtSignal(str, str, str)   # kind, key, value
    kindChanged = pyqtSignal(str)

    def __init__(self, tr, parent=None):
        super().__init__(parent)
        self._tr = tr
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 8, 0, 0)
        layout.setSpacing(6)

        # one row: storage kind · search · actions — no extra height compared
        # to the old read-only tab, which already had a search row
        top = QHBoxLayout()
        top.setSpacing(6)
        self.kind_combo = QComboBox()
        self.kind_combo.addItems(KINDS)
        self.kind_combo.currentIndexChanged.connect(self._on_kind_changed)
        top.addWidget(self.kind_combo)

        self.search_edit = QLineEdit()
        self.search_edit.setObjectName("tableSearchEdit")
        self.search_edit.textChanged.connect(self._apply_filter)
        top.addWidget(self.search_edit, stretch=1)

        def icon_btn(text, slot):
            b = QPushButton(text)
            b.setProperty("class", "circleBtn")
            b.setCursor(Qt.CursorShape.PointingHandCursor)
            b.clicked.connect(slot)
            top.addWidget(b)
            return b

        self.add_btn = icon_btn("➕", self.add_item)
        self.delete_btn = icon_btn("🗑️", self.delete_selected)
        self.clear_btn = icon_btn("🧹", self.clear_all)
        self.import_btn = icon_btn("📥", self.import_json)
        self.export_btn = icon_btn("📤", self.export_json)
        layout.addLayout(top)

        self.origin_label = QLabel()
        self.origin_label.setObjectName("storageOriginLabel")
        self.origin_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        layout.addWidget(self.origin_label)

        self.table = QTableWidget(0, 3)
        self.table.setEditTriggers(
            QAbstractItemView.EditTrigger.DoubleClicked | QAbstractItemView.EditTrigger.EditKeyPressed
        )
        self.table.setSelectionBehavior(QAbstractItemView.SelectionBehavior.SelectRows)
        self.table.setSortingEnabled(True)
        self.table.verticalHeader().setDefaultSectionSize(32)
        self.table.verticalHeader().setVisible(False)
        self.header_keys = ["col_key", "col_value", "col_size"]
        hh = self.table.horizontalHeader()
        hh.setSectionResizeMode(0, QHeaderView.ResizeMode.Interactive)
        hh.setSectionResizeMode(1, QHeaderView.ResizeMode.Stretch)
        hh.setSectionResizeMode(2, QHeaderView.ResizeMode.ResizeToContents)
        self.table.setColumnWidth(0, 180)
        self.table.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._on_context_menu)
        self.table.itemChanged.connect(self._on_item_changed)
        self.table.itemDoubleClicked.connect(self._on_double_click)
        layout.addWidget(self.table)

        self._all_items = []
        self._origin = ""
        self._populating = False
        self.retranslate()

    # ---------------- public ----------------
    def kind(self) -> str:
        return self.kind_combo.currentText()

    def setHorizontalHeaderLabels(self, labels):
        self.table.setHorizontalHeaderLabels(labels)

    def retranslate(self):
        t = self._tr
        self.setHorizontalHeaderLabels([t(k) for k in self.header_keys])
        self.kind_combo.setToolTip(t("tooltip_storage_kind"))
        self.add_btn.setToolTip(t("tooltip_storage_add"))
        self.delete_btn.setToolTip(t("tooltip_storage_delete"))
        self.clear_btn.setToolTip(t("tooltip_storage_clear"))
        self.import_btn.setToolTip(t("tooltip_storage_import"))
        self.export_btn.setToolTip(t("tooltip_storage_export"))
        self._update_origin_label()

    def load_result(self, result):
        """result = parsed JSON from build_storage_read_js: {origin, items} | {origin, error}."""
        if not isinstance(result, dict):
            result = {"items": result if isinstance(result, list) else []}
        self._origin = result.get("origin") or ""
        self._error = result.get("error")
        self._all_items = result.get("items") or []
        self._update_origin_label()
        self._apply_filter()

    # backward-compatible name used by older call sites
    def load_items(self, items):
        self.load_result({"items": items if isinstance(items, list) else []})

    # ---------------- actions ----------------
    def add_item(self):
        dlg = ValueEditDialog("", "", self._tr, self, new_item=True)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        key, value = dlg.result_pair()
        if any(it.get("key") == key for it in self._all_items):
            if not self._confirm(self._tr("confirm_storage_overwrite").format(key=key)):
                return
        self.changesRequested.emit(self.kind(), [{"op": "set", "key": key, "value": value}])

    def delete_selected(self):
        keys = self._selected_keys()
        if not keys:
            return
        self.changesRequested.emit(self.kind(), [{"op": "remove", "key": k} for k in keys])

    def clear_all(self):
        if not self._all_items:
            return
        msg = self._tr("confirm_storage_clear").format(kind=self.kind(), origin=self._origin or "—",
                                                       count=len(self._all_items))
        if self._confirm(msg):
            self.changesRequested.emit(self.kind(), [{"op": "clear"}])

    def export_json(self):
        path, _ = QFileDialog.getSaveFileName(
            self, self._tr("tooltip_storage_export"), f"{self.kind()}.json", "JSON (*.json)"
        )
        if not path:
            return
        data = {it.get("key", ""): it.get("value", "") for it in self._all_items}
        with open(path, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)

    def import_json(self):
        path, _ = QFileDialog.getOpenFileName(
            self, self._tr("tooltip_storage_import"), "", "JSON (*.json)"
        )
        if not path:
            return
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            if not isinstance(data, dict):
                raise ValueError(self._tr("storage_import_not_object"))
        except (OSError, ValueError) as e:
            QMessageBox.warning(self, self._tr("tooltip_storage_import"), str(e))
            return
        ops = [{"op": "set", "key": str(k),
                "value": v if isinstance(v, str) else json.dumps(v, ensure_ascii=False)}
               for k, v in data.items()]
        if ops:
            self.changesRequested.emit(self.kind(), ops)

    # ---------------- internals ----------------
    def _confirm(self, text) -> bool:
        return QMessageBox.question(self, self._tr("dialog_storage_edit_title"), text) \
            == QMessageBox.StandardButton.Yes

    def _on_kind_changed(self):
        self._all_items = []
        self._populate([])
        self.kindChanged.emit(self.kind())
        self.refreshRequested.emit()

    def _update_origin_label(self):
        # the origin lives in the search field's placeholder — no extra row;
        # the separate label only appears for errors / no page
        error = getattr(self, "_error", None)
        has_origin = bool(self._origin) and self._origin != "null"
        if not has_origin:
            # about:blank / data: — the browser's "access denied" is just noise here
            self.origin_label.setText(self._tr("storage_no_origin"))
        elif error:
            self.origin_label.setText(self._tr("storage_error").format(error=error))
        else:
            self.origin_label.clear()
        self.origin_label.setVisible(bool(error) or not has_origin)
        search = self._tr("placeholder_table_search")
        self.search_edit.setPlaceholderText(f"{search}  ·  {self._origin}" if has_origin else search)
        self.search_edit.setToolTip(self._origin if has_origin else "")

    def _apply_filter(self):
        query = self.search_edit.text().strip().lower()
        items = self._all_items
        if query:
            items = [it for it in items
                     if query in (it.get("key") or "").lower() or query in (it.get("value") or "").lower()]
        self._populate(items)

    def _populate(self, items):
        self._populating = True
        self.table.setSortingEnabled(False)
        self.table.setRowCount(0)
        self.table.setRowCount(len(items))
        for row, item in enumerate(items):
            key = item.get("key", "")
            value = item.get("value", "") or ""
            key_item = QTableWidgetItem(key)
            key_item.setData(KEY_ROLE, key)
            value_item = QTableWidgetItem(value)
            value_item.setToolTip(value[:2000])
            if self._is_long(value):
                # long/multi-line values are edited in the dialog, not inline
                value_item.setFlags(value_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            size_item = NumericTableWidgetItem(format_size(item.get("size", 0)), item.get("size", 0))
            size_item.setFlags(size_item.flags() & ~Qt.ItemFlag.ItemIsEditable)
            self.table.setItem(row, 0, key_item)
            self.table.setItem(row, 1, value_item)
            self.table.setItem(row, 2, size_item)
        self.table.setSortingEnabled(True)
        self._populating = False

    @staticmethod
    def _is_long(value: str) -> bool:
        return len(value) > LONG_VALUE_CHARS or "\n" in value

    def _row_pair(self, row):
        key_item = self.table.item(row, 0)
        if key_item is None:
            return None, None
        orig_key = key_item.data(KEY_ROLE)
        for it in self._all_items:
            if it.get("key") == orig_key:
                return orig_key, it.get("value", "") or ""
        return orig_key, ""

    def _selected_keys(self):
        rows = sorted({i.row() for i in self.table.selectedIndexes()})
        keys = []
        for r in rows:
            item = self.table.item(r, 0)
            if item is not None:
                keys.append(item.data(KEY_ROLE))
        return keys

    def _on_item_changed(self, item):
        if self._populating:
            return
        row, col = item.row(), item.column()
        orig_key, orig_value = self._row_pair(row)
        if orig_key is None:
            return
        if col == 0:
            new_key = item.text()
            if not new_key or new_key == orig_key:
                self._apply_filter()  # revert an empty/unchanged edit
                return
            if any(it.get("key") == new_key for it in self._all_items):
                if not self._confirm(self._tr("confirm_storage_overwrite").format(key=new_key)):
                    self._apply_filter()
                    return
            ops = [{"op": "set", "key": new_key, "value": orig_value},
                   {"op": "remove", "key": orig_key}]
        elif col == 1:
            if item.text() == orig_value:
                return
            ops = [{"op": "set", "key": orig_key, "value": item.text()}]
        else:
            return
        self.changesRequested.emit(self.kind(), ops)

    def _on_double_click(self, item):
        if item.column() == 1 and not (item.flags() & Qt.ItemFlag.ItemIsEditable):
            self._edit_in_dialog(item.row())

    def _edit_in_dialog(self, row):
        orig_key, orig_value = self._row_pair(row)
        if orig_key is None:
            return
        dlg = ValueEditDialog(orig_key, orig_value, self._tr, self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        key, value = dlg.result_pair()
        ops = [{"op": "set", "key": key, "value": value}]
        if key != orig_key:
            ops.append({"op": "remove", "key": orig_key})
        self.changesRequested.emit(self.kind(), ops)

    def _on_context_menu(self, pos):
        item = self.table.itemAt(pos)
        menu = QMenu(self.table)
        if item is not None:
            row = item.row()
            key, value = self._row_pair(row)
            copy_value = menu.addAction(self._tr("ctx_storage_copy_value"))
            copy_key = menu.addAction(self._tr("ctx_storage_copy_key"))
            edit = menu.addAction(self._tr("ctx_storage_edit"))
            make_step = menu.addAction(self._tr("ctx_storage_make_step"))
            menu.addSeparator()
            delete = menu.addAction(self._tr("tooltip_storage_delete"))
        else:
            copy_value = copy_key = edit = make_step = delete = None
        add = menu.addAction(self._tr("tooltip_storage_add"))
        refresh = menu.addAction(self._tr("btn_refresh"))
        chosen = menu.exec(self.table.viewport().mapToGlobal(pos))
        if chosen is None:
            return
        if chosen == add:
            self.add_item()
        elif chosen == refresh:
            self.refreshRequested.emit()
        elif chosen == copy_value:
            QApplication.clipboard().setText(value)
        elif chosen == copy_key:
            QApplication.clipboard().setText(key)
        elif chosen == edit:
            self._edit_in_dialog(row)
        elif chosen == make_step:
            self.makeStepRequested.emit(self.kind(), key, value)
        elif chosen == delete:
            self.delete_selected()
