"""The "switch view" step (mobile ↔ desktop) — see web/emulation.py."""

from PyQt6.QtWidgets import (
    QDialog, QVBoxLayout, QHBoxLayout, QFormLayout, QComboBox, QSpinBox, QCheckBox, QLineEdit,
    QLabel, QPushButton,
)

from ..web.emulation import PRESETS, normalize

CUSTOM = ""


class ViewportStepDialog(QDialog):
    def __init__(self, step=None, tr=None, parent=None):
        super().__init__(parent)
        tr = tr or (lambda k: k)
        self._tr = tr
        self._original = dict(step or {})
        spec = normalize(dict(step or {"preset": "iphone_15"}))
        self.setWindowTitle(tr("dialog_viewport_title"))
        self.resize(460, 330)
        layout = QVBoxLayout(self)
        hint = QLabel(tr("viewport_hint"))
        hint.setWordWrap(True)
        layout.addWidget(hint)

        form = QFormLayout()
        self.preset_combo = QComboBox()
        for key, (w, h, mobile) in PRESETS.items():
            self.preset_combo.addItem(f"{'📱' if mobile else '🖥'} {tr('viewport_preset_' + key)} — {w}×{h}", key)
        self.preset_combo.addItem(tr("viewport_custom"), CUSTOM)
        form.addRow(tr("viewport_preset"), self.preset_combo)

        size = QHBoxLayout()
        self.width_spin = QSpinBox()
        self.width_spin.setRange(200, 7680)
        self.width_spin.setSuffix(" px")
        self.height_spin = QSpinBox()
        self.height_spin.setRange(200, 7680)
        self.height_spin.setSuffix(" px")
        size.addWidget(self.width_spin)
        size.addWidget(QLabel("×"))
        size.addWidget(self.height_spin)
        size.addStretch()
        form.addRow(tr("viewport_size"), size)

        self.mobile_check = QCheckBox(tr("viewport_mobile"))
        self.mobile_check.setToolTip(tr("viewport_mobile_tip"))
        form.addRow("", self.mobile_check)
        self.ua_edit = QLineEdit()
        self.ua_edit.setPlaceholderText(tr("viewport_ua_placeholder"))
        form.addRow(tr("viewport_ua"), self.ua_edit)
        self.reload_check = QCheckBox(tr("viewport_reload"))
        self.reload_check.setToolTip(tr("viewport_reload_tip"))
        form.addRow("", self.reload_check)
        layout.addLayout(form)
        layout.addStretch()

        row = QHBoxLayout()
        row.addStretch()
        cancel = QPushButton(tr("btn_cancel"))
        cancel.setAutoDefault(False)
        cancel.clicked.connect(self.reject)
        ok = QPushButton(tr("btn_ok"))
        ok.setProperty("class", "primaryBtn")
        ok.setDefault(True)
        ok.clicked.connect(self.accept)
        row.addWidget(cancel)
        row.addWidget(ok)
        layout.addLayout(row)

        # current values
        preset = self._original.get("preset", "iphone_15" if not self._original else CUSTOM)
        idx = self.preset_combo.findData(preset)
        self.preset_combo.setCurrentIndex(idx if idx >= 0 else self.preset_combo.findData(CUSTOM))
        self.width_spin.setValue(spec["width"])
        self.height_spin.setValue(spec["height"])
        self.mobile_check.setChecked(spec["mobile"])
        self.ua_edit.setText(spec["user_agent"])
        self.reload_check.setChecked(spec["reload"])
        self.preset_combo.currentIndexChanged.connect(self._on_preset)
        for w in (self.width_spin, self.height_spin):
            w.valueChanged.connect(self._on_manual)
        self.mobile_check.toggled.connect(self._on_manual)

    def _on_preset(self, *_):
        key = self.preset_combo.currentData()
        if key not in PRESETS:
            return
        w, h, mobile = PRESETS[key]
        for widget in (self.width_spin, self.height_spin, self.mobile_check):
            widget.blockSignals(True)
        self.width_spin.setValue(w)
        self.height_spin.setValue(h)
        self.mobile_check.setChecked(mobile)
        for widget in (self.width_spin, self.height_spin, self.mobile_check):
            widget.blockSignals(False)

    def _on_manual(self, *_):
        key = self.preset_combo.currentData()
        if key in PRESETS and PRESETS[key] != (self.width_spin.value(), self.height_spin.value(),
                                               self.mobile_check.isChecked()):
            self.preset_combo.blockSignals(True)
            self.preset_combo.setCurrentIndex(self.preset_combo.findData(CUSTOM))
            self.preset_combo.blockSignals(False)

    def get_data(self) -> dict:
        data = {k: v for k, v in self._original.items()
                if k not in ("preset", "width", "height", "mobile", "user_agent", "reload")}
        data.update({
            "kind": "viewport",
            "width": self.width_spin.value(),
            "height": self.height_spin.value(),
            "mobile": self.mobile_check.isChecked(),
            "reload": self.reload_check.isChecked(),
        })
        if self.preset_combo.currentData():
            data["preset"] = self.preset_combo.currentData()
        if self.ua_edit.text().strip():
            data["user_agent"] = self.ua_edit.text().strip()
        return data
