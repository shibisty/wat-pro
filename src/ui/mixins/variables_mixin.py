"""
The variable-group switch in the top bar, next to the scenario (like
Postman's environment selector): which group the CURRENT scenario uses — "project default" or a
named group — plus "Edit variables…" (widgets/variables_dialog.py).
The choice is saved into the scenario ("variable_group"); --env on the
command line overrides it for the whole process, so the switch is locked
then.
"""

from PyQt6.QtWidgets import QComboBox

EDIT = "__edit__"
DEFAULT = ""


class VariablesMixin:
    def _build_variables_combo(self, layout=None):
        self.variables_combo = QComboBox()
        self.variables_combo.setObjectName("variablesCombo")
        self.variables_combo.setMinimumContentsLength(18)
        self.variables_combo.setMaximumWidth(300)
        self.variables_combo.setSizeAdjustPolicy(QComboBox.SizeAdjustPolicy.AdjustToMinimumContentsLengthWithIcon)
        self.variables_combo.activated.connect(self._on_variables_combo)
        if layout is not None:
            layout.addWidget(self.variables_combo)

    def refresh_variables_combo(self):
        if not hasattr(self, "variables_combo"):
            return
        from ...core.runtime_options import OPTIONS
        from ...data import variables_repo
        combo = self.variables_combo
        data = self._variable_groups() or {"groups": [], "default_group": None}
        scenario = scenarios_repo_get(getattr(self, "current_scenario_id", None))
        default = variables_repo.find_group(data, data.get("default_group"))
        combo.blockSignals(True)
        combo.clear()
        combo.addItem("{{ }}  " + (self.t("vars_combo_default").format(name=default["name"]) if default
                                   else self.t("vars_combo_none")), DEFAULT)
        for g in data["groups"]:
            combo.addItem("{{ }}  " + g["name"], g["id"])
        combo.insertSeparator(combo.count())
        combo.addItem(self.t("menu_variables"), EDIT)
        chosen = (scenario or {}).get("variable_group") or DEFAULT
        idx = combo.findData(chosen)
        combo.setCurrentIndex(idx if idx >= 0 else 0)
        combo.blockSignals(False)
        forced = variables_repo.find_group(data, OPTIONS.env) if OPTIONS.env else None
        if OPTIONS.env:
            combo.setEnabled(False)
            combo.setToolTip(self.t("vars_combo_forced").format(name=forced["name"] if forced else OPTIONS.env))
        else:
            combo.setEnabled(True)
            combo.setToolTip(self.t("tooltip_variables_combo"))

    def _on_variables_combo(self, index):
        from ...data import scenarios_repo
        value = self.variables_combo.itemData(index)
        if value == EDIT:
            self.open_variables_dialog()
            return
        sid = getattr(self, "current_scenario_id", None)
        if not sid:
            self.log(self.t("log_select_scenario_first"), "error")
            self.refresh_variables_combo()
            return
        scenarios_repo.set_variable_group(sid, value or None)
        self.log(self.t("vars_log_switched").format(name=self.variables_combo.itemText(index).replace("{{ }}  ", "")))

    def _variable_groups(self):
        from ...core import project_context
        from ...data import variables_repo
        pid = project_context.current_id()
        return variables_repo.load(pid) if pid else None

    def open_variables_dialog(self):
        from ...core import project_context
        from ...widgets.variables_dialog import VariablesDialog
        pid = project_context.current_id()
        if not pid:
            return None
        dlg = VariablesDialog(pid, self.t, self)
        dlg.exec()
        self.refresh_variables_combo()
        return dlg


def scenarios_repo_get(scenario_id):
    from ...data import scenarios_repo
    return scenarios_repo.get_scenario(scenario_id) if scenario_id else None
