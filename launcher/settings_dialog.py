"""
Launcher settings (Qt): the launcher itself, and the program launch options
(common for all projects) generated from launch_params.SPEC, with inline
validation and a live command-line preview.
"""

from PyQt6.QtCore import Qt
from PyQt6.QtGui import QGuiApplication
from PyQt6.QtWidgets import (
    QPlainTextEdit,
    QSizePolicy, QDialog, QVBoxLayout, QHBoxLayout, QTabWidget, QWidget, QFormLayout, QComboBox,
    QCheckBox, QLineEdit, QLabel, QGroupBox, QScrollArea, QPushButton, QDialogButtonBox,
)

from .i18n import LANGUAGES as SUPPORTED_LANGUAGES

from . import launch_params


class SettingsDialog(QDialog):
    def __init__(self, controller, parent=None):
        super().__init__(parent)
        self.c = controller
        t = controller.t
        cfg = controller.cfg
        self.setWindowTitle(t("launcher_nav_settings"))
        self.resize(720, 640)
        layout = QVBoxLayout(self)
        self.tabs = QTabWidget()
        layout.addWidget(self.tabs, stretch=1)

        # ---- launcher ----
        general = QWidget()
        form = QFormLayout(general)
        form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
        self.language_combo = QComboBox()
        self.language_combo.addItem(t("launcher_language_auto"), "")
        for code, name in SUPPORTED_LANGUAGES.items():
            self.language_combo.addItem(name, code)
        self.language_combo.setCurrentIndex(max(0, self.language_combo.findData(cfg.get("language", ""))))
        form.addRow(t("launcher_settings_language"), self.language_combo)
        self.theme_combo = QComboBox()
        for value in ("system", "light", "dark"):
            self.theme_combo.addItem(t(f"launcher_theme_{value}"), value)
        self.theme_combo.setCurrentIndex(max(0, self.theme_combo.findData(cfg.get("theme", "system"))))
        form.addRow(t("launcher_settings_theme"), self.theme_combo)
        self.auto_update_check = QCheckBox(t("launcher_settings_auto_update"))
        self.auto_update_check.setChecked(bool(cfg.get("auto_update", True)))
        self.auto_update_check.setEnabled(not controller.store_build)
        form.addRow("", self.auto_update_check)
        self.close_on_start_check = QCheckBox(t("launcher_settings_close_on_start"))
        self.close_on_start_check.setChecked(bool(cfg.get("close_on_start", True)))
        form.addRow("", self.close_on_start_check)
        self.update_url_edit = QLineEdit(cfg.get("update_url", ""))
        self.update_url_edit.setPlaceholderText("https://…")
        self.update_url_edit.setEnabled(not controller.store_build)
        self.update_url_error = QLabel()
        self.update_url_error.setObjectName("dialogErrorLabel")
        self.update_url_error.hide()
        url_cell = QWidget()
        url_layout = QVBoxLayout(url_cell)
        url_layout.setContentsMargins(0, 0, 0, 0)
        url_layout.addWidget(self.update_url_edit)
        url_layout.addWidget(self.update_url_error)
        form.addRow(t("launcher_settings_update_url"), url_cell)
        self.tabs.addTab(general, t("launcher_settings_general"))

        # ---- program launch options ----
        launch_tab = QWidget()
        launch_layout = QVBoxLayout(launch_tab)
        head = QHBoxLayout()
        hint = QLabel(t("launcher_settings_launch_hint"))
        hint.setObjectName("mutedLabel")
        hint.setWordWrap(True)
        head.addWidget(hint, stretch=1)
        self.reset_btn = QPushButton(t("launcher_reset"))
        self.reset_btn.clicked.connect(self.reset_launch)
        head.addWidget(self.reset_btn)
        launch_layout.addLayout(head)

        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setFrameShape(QScrollArea.Shape.NoFrame)
        scroll.setObjectName("launchScroll")
        inner = QWidget()
        inner.setObjectName("launchOptionsInner")
        inner_layout = QVBoxLayout(inner)
        inner_layout.setContentsMargins(0, 0, 14, 0)  # keep fields clear of the scrollbar
        self.fields = {}
        self.error_labels = {}
        values = cfg.get("launch", {})
        for group in launch_params.GROUPS:
            box = QGroupBox(t(f"launch_group_{group}"))
            box_form = QFormLayout(box)
            box_form.setFieldGrowthPolicy(QFormLayout.FieldGrowthPolicy.ExpandingFieldsGrow)
            for spec in (s for s in launch_params.SPEC if s["group"] == group):
                widget = self._make_field(spec, values.get(spec["key"]))
                self.fields[spec["key"]] = widget
                cell = QWidget()
                cell_layout = QVBoxLayout(cell)
                cell_layout.setContentsMargins(0, 0, 0, 0)
                cell_layout.setSpacing(2)
                cell_layout.addWidget(widget)
                hint_key = f"launch_hint_{spec['key']}"
                if t(hint_key) != hint_key:
                    widget.setToolTip(t(hint_key))
                    h = QLabel(t(hint_key))
                    h.setObjectName("mutedLabel")
                    cell_layout.addWidget(h)
                err = QLabel()
                err.setObjectName("dialogErrorLabel")
                err.hide()
                cell_layout.addWidget(err)
                self.error_labels[spec["key"]] = err
                box_form.addRow(t(f"launch_param_{spec['key']}"), cell)
            inner_layout.addWidget(box)
        inner_layout.addStretch()
        scroll.setWidget(inner)
        launch_layout.addWidget(scroll, stretch=1)

        launch_layout.addWidget(QLabel(t("launcher_command_preview")))
        self.preview = QLineEdit()
        self.preview.setReadOnly(True)
        self.preview.setObjectName("commandPreview")
        launch_layout.addWidget(self.preview)
        self.tabs.addTab(launch_tab, t("launcher_settings_launch"))

        # ---- accessibility (also passed to the program) ----
        from .accessibility_form import AccessibilityForm
        a11y_tab = QWidget()
        a11y_layout = QVBoxLayout(a11y_tab)
        self.a11y_form = AccessibilityForm(controller.accessibility(), t, a11y_tab)
        a11y_layout.addWidget(self.a11y_form)
        self.tour_btn = QPushButton(t("tour_show_again"))
        self.tour_btn.setAutoDefault(False)
        self.tour_btn.clicked.connect(self._show_tour)
        a11y_layout.addWidget(self.tour_btn)
        a11y_layout.addStretch()
        self.tabs.addTab(a11y_tab, t("a11y_title"))
        self.wants_tour = False

        # ---- Claude (MCP): how to connect, nothing to set ----
        from . import mcp_config
        mcp_tab = QWidget()
        mcp_layout = QVBoxLayout(mcp_tab)
        intro = QLabel(t("launcher_mcp_intro"))
        intro.setWordWrap(True)
        mcp_layout.addWidget(intro)
        self.mcp_texts = {}
        for key, text in (("launcher_mcp_desktop", mcp_config.desktop_config()),
                          ("launcher_mcp_code", mcp_config.claude_code_command())):
            label = QLabel(t(key))
            label.setWordWrap(True)
            mcp_layout.addWidget(label)
            box = QPlainTextEdit(text)
            box.setReadOnly(True)
            box.setMaximumHeight(130)
            mcp_layout.addWidget(box)
            copy = QPushButton(t("launcher_copy"))
            copy.setAutoDefault(False)
            copy.clicked.connect(lambda _=False, v=text: QGuiApplication.clipboard().setText(v))
            row = QHBoxLayout()
            row.addStretch()
            row.addWidget(copy)
            mcp_layout.addLayout(row)
            self.mcp_texts[key] = box
        mcp_layout.addStretch()
        self.tabs.addTab(mcp_tab, t("launcher_settings_mcp"))

        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Save | QDialogButtonBox.StandardButton.Cancel)
        buttons.button(QDialogButtonBox.StandardButton.Save).setText(t("launcher_save"))
        buttons.button(QDialogButtonBox.StandardButton.Cancel).setText(t("launcher_cancel"))
        buttons.accepted.connect(self.save)
        buttons.rejected.connect(self.reject)
        layout.addWidget(buttons)
        self.update_preview()

    # ---------------- fields ----------------
    def _make_field(self, spec, value):
        t = self.c.t
        kind = spec["kind"]
        if kind == "bool":
            w = QCheckBox(spec["arg"])
            w.setChecked(bool(value))
            w.toggled.connect(self.update_preview)
        elif kind == "choice":
            w = QComboBox()
            for choice in spec["choices"]:
                w.addItem(self._choice_label(spec, choice), choice)
            w.setCurrentIndex(max(0, w.findData(value or "")))
            w.currentIndexChanged.connect(self.update_preview)
        else:
            w = QLineEdit("" if value is None else str(value))
            w.setPlaceholderText(t("launcher_default"))
            w.setClearButtonEnabled(True)
            w.textChanged.connect(self.update_preview)
        if not isinstance(w, QCheckBox):
            # every field the same width, whatever its content
            w.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            w.setMinimumWidth(200)
        return w

    def _choice_label(self, spec, value):
        t = self.c.t
        if value == "":
            return t("launcher_default")
        if spec["key"] == "lang":
            return SUPPORTED_LANGUAGES.get(value, value)
        key = f"launch_value_{spec['key']}_{value}"
        return t(key) if t(key) != key else value

    def launch_values(self) -> dict:
        out = {}
        for key, w in self.fields.items():
            if isinstance(w, QCheckBox):
                out[key] = w.isChecked()
            elif isinstance(w, QComboBox):
                out[key] = w.currentData()
            else:
                out[key] = w.text()
        return out

    def set_launch_values(self, values: dict):
        for key, w in self.fields.items():
            v = values.get(key)
            if isinstance(w, QCheckBox):
                w.setChecked(bool(v))
            elif isinstance(w, QComboBox):
                w.setCurrentIndex(max(0, w.findData(v or "")))
            else:
                w.setText("" if v is None else str(v))
        self.update_preview()

    def reset_launch(self):
        self.set_launch_values({})

    def _show_errors(self, errors):
        t = self.c.t
        for key, label in self.error_labels.items():
            w = self.fields[key]
            if key in errors:
                label.setText(t(f"launcher_error_{errors[key]}"))
                label.show()
                w.setProperty("invalid", "true")
            else:
                label.hide()
                w.setProperty("invalid", "false")
            w.style().unpolish(w)
            w.style().polish(w)

    def update_preview(self, *_):
        command, errors = self.c.command_preview(self.launch_values())
        self.preview.setText(command)
        self.preview.setCursorPosition(0)  # show the start (the program), not the tail
        self.preview.setToolTip(command)
        self._show_errors(errors)

    def _show_tour(self):
        self.wants_tour = True
        self.reject()

    def save(self):
        from . import accessibility
        running = dict(accessibility.CURRENT)
        errors = self.c.save_settings(
            self.language_combo.currentData(), self.theme_combo.currentData(),
            self.auto_update_check.isChecked(), self.close_on_start_check.isChecked(),
            self.launch_values(), update_url=self.update_url_edit.text(),
            accessibility=self.a11y_form.values(),
        )
        url_error = errors.pop("update_url", None)
        self.update_url_error.setVisible(bool(url_error))
        self.update_url_error.setText(self.c.t("launcher_error_format") if url_error else "")
        if url_error:
            self.tabs.setCurrentIndex(0)
            return
        if errors:
            self.tabs.setCurrentIndex(1)
            self._show_errors(errors)
            return
        new = self.c.accessibility()
        self.needs_restart = (new["ui_scale"], new["high_contrast"]) != (running["ui_scale"], running["high_contrast"])
        accessibility.set_current(dict(new, ui_scale=running["ui_scale"], high_contrast=running["high_contrast"]))
        self.accept()
