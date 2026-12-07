"""
The first start of the launcher: before anything else, the person picks
how the interface should look and read — language, theme and the
accessibility settings — then the launcher shows its short tour.
"""

from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QFormLayout, QComboBox, QLabel, QDialogButtonBox,
)

from .accessibility_form import AccessibilityForm
from .i18n import LANGUAGES


class FirstRunDialog(QDialog):
    def __init__(self, controller, parent=None):
        super().__init__(parent)
        c = controller
        t = c.t
        self.setWindowTitle(t("first_run_title"))
        layout = QVBoxLayout(self)
        intro = QLabel(t("first_run_intro"))
        intro.setWordWrap(True)
        layout.addWidget(intro)
        form = QFormLayout()
        self.language_combo = QComboBox()
        self.language_combo.addItem(t("launcher_language_auto"), "")
        for code, name in LANGUAGES.items():
            self.language_combo.addItem(name, code)
        self.language_combo.setCurrentIndex(max(0, self.language_combo.findData(c.cfg.get("language", ""))))
        form.addRow(t("launcher_settings_language"), self.language_combo)
        self.theme_combo = QComboBox()
        for value in ("system", "light", "dark"):
            self.theme_combo.addItem(t(f"launcher_theme_{value}"), value)
        self.theme_combo.setCurrentIndex(max(0, self.theme_combo.findData(c.cfg.get("theme", "system"))))
        form.addRow(t("launcher_settings_theme"), self.theme_combo)
        layout.addLayout(form)
        title = QLabel(t("a11y_title"))
        font = title.font()
        font.setBold(True)
        title.setFont(font)
        layout.addWidget(title)
        self.form = AccessibilityForm(c.accessibility(), t, self)
        layout.addWidget(self.form)
        layout.addStretch()
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok)
        ok = buttons.button(QDialogButtonBox.StandardButton.Ok)
        ok.setText(t("first_run_continue"))
        ok.setProperty("class", "primaryBtn")
        buttons.accepted.connect(self.accept)
        layout.addWidget(buttons)
        self.language_combo.setFocus()
        # tall enough for every hint at any interface size (wrapped labels
        # report their height only once the width is known)
        self.setMinimumWidth(600)
        layout.activate()
        self.resize(600, max(560, layout.totalHeightForWidth(600) + 40))
