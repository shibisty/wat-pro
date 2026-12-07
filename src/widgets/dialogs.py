"""
Modal dialogs: editing HTTP headers and editing a single scenario step
(with a button to insert the JS form randomizer).
"""

from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QLabel, QLineEdit, QTextEdit,
    QPushButton, QTableWidget, QTableWidgetItem, QCheckBox, QSpinBox, QFrame
)

from ..web.randomizer_js import RANDOMIZE_FORM_JS


class HeadersDialog(QDialog):
    def __init__(self, headers: dict, tr, parent=None):
        super().__init__(parent)
        self.setWindowTitle(tr("dialog_headers_title"))
        self.resize(520, 420)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(10)

        self.table = QTableWidget(0, 2)
        self.table.setHorizontalHeaderLabels([tr("col_header_name"), tr("col_header_value")])
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.verticalHeader().setVisible(False)
        layout.addWidget(self.table)

        for name, value in headers.items():
            self._add_row(name, value)

        btn_row = QHBoxLayout()
        add_btn = QPushButton(tr("btn_add_row"))
        add_btn.setAutoDefault(False)
        add_btn.clicked.connect(lambda: self._add_row("", ""))
        del_btn = QPushButton(tr("btn_remove_row"))
        del_btn.setAutoDefault(False)
        del_btn.clicked.connect(self._remove_row)
        btn_row.addWidget(add_btn)
        btn_row.addWidget(del_btn)
        btn_row.addStretch()
        layout.addLayout(btn_row)

        ok_row = QHBoxLayout()
        ok_row.addStretch()
        cancel_btn = QPushButton(tr("btn_cancel"))
        cancel_btn.setAutoDefault(False)
        cancel_btn.clicked.connect(self.reject)
        ok_btn = QPushButton(tr("btn_save_dialog"))
        ok_btn.setProperty("class", "primaryBtn")
        ok_btn.setDefault(True)
        ok_btn.setAutoDefault(True)
        ok_btn.clicked.connect(self.accept)
        ok_row.addWidget(cancel_btn)
        ok_row.addWidget(ok_btn)
        layout.addLayout(ok_row)

    def _add_row(self, name, value):
        row = self.table.rowCount()
        self.table.insertRow(row)
        self.table.setItem(row, 0, QTableWidgetItem(name))
        self.table.setItem(row, 1, QTableWidgetItem(value))

    def _remove_row(self):
        row = self.table.currentRow()
        if row >= 0:
            self.table.removeRow(row)

    def get_headers(self):
        result = {}
        for row in range(self.table.rowCount()):
            name_item = self.table.item(row, 0)
            value_item = self.table.item(row, 1)
            name = name_item.text().strip() if name_item else ""
            value = value_item.text().strip() if value_item else ""
            if name:
                result[name] = value
        return result


# ---------------------------------------------------------------------------
# Dialog for adding/editing a single scenario step
# ---------------------------------------------------------------------------
class StepDialog(QDialog):
    def __init__(self, step: dict = None, tr=None, parent=None):
        super().__init__(parent)
        step = step or {}
        tr = tr or (lambda k: k)
        self.setWindowTitle(tr("dialog_step_title"))
        self.resize(560, 560)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(8)

        layout.addWidget(QLabel(tr("label_js_code")))

        snippet_row = QHBoxLayout()
        snippet_row.addStretch()
        insert_randomizer_btn = QPushButton("🎲  " + tr("btn_insert_randomizer"))
        insert_randomizer_btn.setAutoDefault(False)
        insert_randomizer_btn.clicked.connect(self._insert_randomizer)
        snippet_row.addWidget(insert_randomizer_btn)
        layout.addLayout(snippet_row)

        self._original = dict(step)  # fields this dialog doesn't edit survive (recorder steps etc.)
        self.js_edit = QTextEdit()
        self.js_edit.setPlainText(step.get("js", ""))
        self.js_edit.setToolTip(tr("tooltip_step_variables"))
        layout.addWidget(self.js_edit)

        layout.addWidget(QLabel(tr("label_expected_result")))
        self.expected_edit = QLineEdit()
        self.expected_edit.setText(step.get("expected", ""))
        layout.addWidget(self.expected_edit)

        save_row = QHBoxLayout()
        save_row.addWidget(QLabel(tr("label_save_as_variable")))
        self.save_as_edit = QLineEdit()
        self.save_as_edit.setText(step.get("save_as", ""))
        self.save_as_edit.setPlaceholderText(tr("placeholder_save_as_variable"))
        self.save_as_edit.setToolTip(tr("tooltip_save_as_variable"))
        save_row.addWidget(self.save_as_edit, stretch=1)
        layout.addLayout(save_row)

        self.collect_check = QCheckBox(tr("chk_collect_result"))
        self.collect_check.setChecked(bool(step.get("collect", False)))
        layout.addWidget(self.collect_check)

        self.notify_check = QCheckBox(tr("chk_notify_step"))
        self.notify_check.setChecked(bool(step.get("notify", False)))
        layout.addWidget(self.notify_check)

        # ---- sync: wait for navigation / wait for element / extra pause ----
        separator = QFrame()
        separator.setFrameShape(QFrame.Shape.HLine)
        layout.addWidget(separator)

        sync_label = QLabel(tr("label_sync_section"))
        sync_label.setProperty("class", "sectionLabel")
        layout.addWidget(sync_label)

        self.wait_nav_check = QCheckBox(tr("chk_wait_navigation"))
        self.wait_nav_check.setChecked(bool(step.get("wait_for_navigation", False)))
        layout.addWidget(self.wait_nav_check)

        layout.addWidget(QLabel(tr("label_wait_selector")))
        selector_row = QHBoxLayout()
        self.wait_selector_edit = QLineEdit()
        self.wait_selector_edit.setText(step.get("wait_for_selector", ""))
        self.wait_selector_edit.setPlaceholderText(tr("placeholder_wait_selector"))
        selector_row.addWidget(self.wait_selector_edit, stretch=1)
        selector_row.addWidget(QLabel(tr("label_timeout_ms")))
        self.wait_timeout_spin = QSpinBox()
        self.wait_timeout_spin.setRange(500, 60000)
        self.wait_timeout_spin.setSingleStep(500)
        self.wait_timeout_spin.setValue(int(step.get("wait_timeout_ms", 5000) or 5000))
        self.wait_timeout_spin.setSuffix(" " + tr("unit_ms"))
        selector_row.addWidget(self.wait_timeout_spin)
        layout.addLayout(selector_row)

        delay_row = QHBoxLayout()
        delay_row.addWidget(QLabel(tr("label_delay_after")))
        self.delay_spin = QSpinBox()
        self.delay_spin.setRange(0, 30000)
        self.delay_spin.setSingleStep(100)
        self.delay_spin.setValue(int(step.get("delay_ms", 0) or 0))
        self.delay_spin.setSuffix(" " + tr("unit_ms"))
        delay_row.addWidget(self.delay_spin)
        delay_row.addStretch()
        layout.addLayout(delay_row)

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        cancel_btn = QPushButton(tr("btn_cancel"))
        cancel_btn.setAutoDefault(False)
        cancel_btn.clicked.connect(self.reject)
        ok_btn = QPushButton(tr("btn_ok"))
        ok_btn.setProperty("class", "primaryBtn")
        ok_btn.setDefault(True)
        ok_btn.setAutoDefault(True)
        ok_btn.clicked.connect(self.accept)
        btn_row.addWidget(cancel_btn)
        btn_row.addWidget(ok_btn)
        layout.addLayout(btn_row)

    def get_data(self) -> dict:
        data = dict(self._original)
        data.update(self._fields())
        if not data.get("save_as"):
            data.pop("save_as", None)
        return data

    def _fields(self) -> dict:
        return {
            "save_as": self.save_as_edit.text().strip(),
            "js": self.js_edit.toPlainText(),
            "expected": self.expected_edit.text(),
            "collect": self.collect_check.isChecked(),
            "notify": self.notify_check.isChecked(),
            "wait_for_navigation": self.wait_nav_check.isChecked(),
            "wait_for_selector": self.wait_selector_edit.text().strip(),
            "wait_timeout_ms": self.wait_timeout_spin.value(),
            "delay_ms": self.delay_spin.value(),
        }

    def _insert_randomizer(self):
        self.js_edit.setPlainText(RANDOMIZE_FORM_JS.strip())


# ---------------------------------------------------------------------------
# Dialog for creating/editing a scenario: name + start page + size
# ---------------------------------------------------------------------------
class ScenarioDialog(QDialog):
    """Name, start URL, start size — and, when `extensions` (the project's,
    data/extensions_repo.list_extensions) is given, which of them are on
    for this scenario and where their data is kept."""

    def __init__(self, name="", url="", width=1366, height=768, tr=None, parent=None,
                 extensions=None, extension_map=None, extension_data="scenario"):
        super().__init__(parent)
        tr = tr or (lambda k: k)
        self.setWindowTitle(tr("dialog_scenario_title"))
        self.resize(460, 260 if extensions is None else 460)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 16, 16, 16)
        layout.setSpacing(8)

        layout.addWidget(QLabel(tr("label_scenario_name")))
        self.name_edit = QLineEdit()
        self.name_edit.setText(name)
        layout.addWidget(self.name_edit)

        layout.addWidget(QLabel(tr("label_start_url")))
        self.url_edit = QLineEdit()
        self.url_edit.setText(url)
        self.url_edit.setPlaceholderText(tr("placeholder_start_url"))
        layout.addWidget(self.url_edit)

        layout.addWidget(QLabel(tr("label_start_size")))
        size_row = QHBoxLayout()
        self.width_spin = QSpinBox()
        self.width_spin.setRange(200, 7680)
        self.width_spin.setValue(int(width or 1366))
        self.width_spin.setSuffix(" px")
        size_row.addWidget(self.width_spin)
        size_row.addWidget(QLabel("×"))
        self.height_spin = QSpinBox()
        self.height_spin.setRange(200, 7680)
        self.height_spin.setValue(int(height or 768))
        self.height_spin.setSuffix(" px")
        size_row.addWidget(self.height_spin)
        size_row.addStretch()
        layout.addLayout(size_row)

        self.extension_checks = {}
        self.extension_data_combo = None
        if extensions is not None:
            self._build_extensions(layout, tr, extensions, extension_map or {}, extension_data)

        layout.addStretch()

        btn_row = QHBoxLayout()
        btn_row.addStretch()
        cancel_btn = QPushButton(tr("btn_cancel"))
        cancel_btn.setAutoDefault(False)
        cancel_btn.clicked.connect(self.reject)
        ok_btn = QPushButton(tr("btn_ok"))
        ok_btn.setProperty("class", "primaryBtn")
        ok_btn.setDefault(True)
        ok_btn.setAutoDefault(True)
        ok_btn.clicked.connect(self.accept)
        btn_row.addWidget(cancel_btn)
        btn_row.addWidget(ok_btn)
        layout.addLayout(btn_row)

    def _build_extensions(self, layout, tr, extensions, extension_map, extension_data):
        from PyQt6.QtWidgets import QComboBox, QGroupBox
        box = QGroupBox(tr("label_scenario_extensions"))
        box_layout = QVBoxLayout(box)
        if not extensions:
            empty = QLabel(tr("scenario_no_extensions"))
            empty.setWordWrap(True)
            box_layout.addWidget(empty)
        for ext in extensions:
            check = QCheckBox(f"{ext['name']}  {ext.get('version', '')}".strip())
            check.setToolTip(ext["id"])
            check.setChecked(bool(extension_map.get(ext["id"], ext.get("default_enabled", True))))
            box_layout.addWidget(check)
            self.extension_checks[ext["id"]] = check
        row = QHBoxLayout()
        row.addWidget(QLabel(tr("label_extension_data")))
        self.extension_data_combo = QComboBox()
        for mode in ("scenario", "project", "fresh"):
            self.extension_data_combo.addItem(tr(f"ext_data_{mode}"), mode)
        idx = self.extension_data_combo.findData(extension_data or "scenario")
        self.extension_data_combo.setCurrentIndex(max(idx, 0))
        row.addWidget(self.extension_data_combo, stretch=1)
        box_layout.addLayout(row)
        layout.addWidget(box)

    def get_data(self) -> dict:
        data = {
            "name": self.name_edit.text().strip(),
            "url": self.url_edit.text().strip(),
            "width": self.width_spin.value(),
            "height": self.height_spin.value(),
        }
        if self.extension_data_combo is not None:
            data["extensions"] = {i: c.isChecked() for i, c in self.extension_checks.items()}
            data["extension_data"] = self.extension_data_combo.currentData()
        return data
        