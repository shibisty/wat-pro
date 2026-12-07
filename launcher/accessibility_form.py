"""The accessibility controls (accessibility.py): in the first-start window
and on the Settings → Accessibility tab."""

from PyQt6.QtWidgets import QWidget, QFormLayout, QComboBox, QCheckBox, QLabel

from .accessibility import SCALES, normalize


class AccessibilityForm(QWidget):
    def __init__(self, values, tr, parent=None):
        super().__init__(parent)
        v = normalize(values)
        form = QFormLayout(self)
        self.scale_combo = QComboBox()
        for s in SCALES:
            self.scale_combo.addItem(f"{int(round(s * 100))} %", s)
        self.scale_combo.setCurrentIndex(max(0, self.scale_combo.findData(v["ui_scale"])))
        self.scale_combo.setAccessibleName(tr("a11y_scale"))
        form.addRow(tr("a11y_scale"), self.scale_combo)
        self.checks = {}
        for key in ("high_contrast", "focus_highlight", "reduce_motion"):
            box = QCheckBox(tr(f"a11y_{key}"))
            box.setChecked(v[key])
            hint = QLabel(tr(f"a11y_{key}_hint"))
            hint.setWordWrap(True)
            hint.setObjectName("mutedLabel")
            form.addRow(box)
            form.addRow(hint)
            self.checks[key] = box
        note = QLabel(tr("a11y_note"))
        note.setWordWrap(True)
        note.setObjectName("mutedLabel")
        form.addRow(note)

    def values(self) -> dict:
        out = {"ui_scale": self.scale_combo.currentData()}
        out.update({k: box.isChecked() for k, box in self.checks.items()})
        return normalize(out)
