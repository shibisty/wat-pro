"""
Scenario management: create/select (JSON files — easy to hand off to
other users), edit steps and run via ScenarioRunner.

"Live" behavior: picking a scenario in the list loads it immediately (no
separate button), and any change (name, URL, window size, steps) is
autosaved to disk immediately (no separate button) — see _autosave().
Explicit buttons remain only where a deliberate fork is needed: create
new / rename / delete.

A scenario stores not just its steps, but also the start URL, browser
window size (width/height) and zoom — so you can configure a test for
mobile/tablet/desktop once and have it remembered.

Steps with collect=True write their result to collected_data after
running; steps with notify=True send an e-mail notification right in
the middle of the scenario (independent of the overall scenario's final
success/failure).

Every scenario run (play_scenario) starts in a FRESH off-the-record
session (see _start_fresh_session) — a separate QWebEngineProfile with no
cookies/cache/localStorage/IndexedDB from previous runs. This matters,
for example, when a scenario adds an item to a cart: without session
isolation, a repeat run would see the cart already occupied from last
time and break. After the scenario finishes, the used session is also
cleaned up (cookies/cache), and the next run gets a brand new profile
regardless.
"""

import copy
import json

from PyQt6.QtCore import QUrl, QTimer
from PyQt6.QtWidgets import QInputDialog, QListWidgetItem, QDialog, QMessageBox, QFileDialog
from PyQt6.QtWebEngineCore import QWebEngineProfile

from ...core.theming import THEMES, qcolor
from ...core.scenario_runner import ScenarioRunner
from ...core.i18n import ACCEPT_LANGUAGE_MAP, NAVIGATOR_LOCALE_MAP
from ...data import scenarios_repo, collected_data_repo
from ...notifications import email_notifier
from ...widgets.dialogs import StepDialog, ScenarioDialog
from ...web.page import LoggingWebPage, configure_profile


class ScenarioMixin:
    def _refresh_scenario_list(self):
        self.scenario_combo.blockSignals(True)
        self.scenario_combo.clear()
        self.scenario_combo.addItem(self.t("placeholder_choose_scenario"), None)
        for row in scenarios_repo.list_scenarios():
            self.scenario_combo.addItem(row["name"], row["id"])
        self.scenario_combo.blockSignals(False)
        if hasattr(self, "refresh_variables_combo"):
            self.refresh_variables_combo()

    # ---------------- variables ----------------

    def _active_variables(self):
        """(group, {name: value}, secret names) for the current scenario:
        --env, else the scenario's group, else the project default."""
        from ...core import project_context
        from ...core.runtime_options import OPTIONS
        from ...data import variables_repo
        pid = project_context.current_id()
        scenario = scenarios_repo.get_scenario(self.current_scenario_id) if getattr(
            self, "current_scenario_id", None) else None
        group = variables_repo.active_group(pid, scenario, OPTIONS.env)
        return group, variables_repo.values_of(group), variables_repo.secret_names(group)

    def substitute_variables(self, text):
        from ...core.variables import substitute
        if not text or "{{" not in text:
            return text
        _group, values, _secrets = self._active_variables()
        return substitute(text, values)

    def _project_extensions(self):
        from ...core import project_context
        from ...data import extensions_repo
        pid = project_context.current_id()
        if not pid:
            return None
        try:
            return extensions_repo.list_extensions(pid)
        except KeyError:
            return None

    def _save_extension_settings(self, data):
        if self.current_scenario_id and "extensions" in data:
            scenarios_repo.set_extension_settings(
                self.current_scenario_id, data["extensions"], data["extension_data"])

    def new_scenario(self):
        dlg = ScenarioDialog(
            width=self.width_spin.value(), height=self.height_spin.value(),
            tr=self.t, parent=self, extensions=self._project_extensions(),
        )
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        data = dlg.get_data()
        if not data["name"]:
            self.log(self.t("log_select_scenario_first"), "error")
            return
        # create the record right away — autosave has nothing to attach to otherwise
        self.current_scenario_id = scenarios_repo.create_scenario(
            data["name"], [], url=data["url"], width=data["width"], height=data["height"],
            zoom_auto=True, zoom_percent=100,
        )
        self._save_extension_settings(data)
        self.current_scenario_name = data["name"]
        self.steps = []
        self._refresh_steps_list()
        self._refresh_scenario_list()
        idx = self.scenario_combo.findData(self.current_scenario_id)
        if idx >= 0:
            self.scenario_combo.blockSignals(True)
            self.scenario_combo.setCurrentIndex(idx)
            self.scenario_combo.blockSignals(False)

        # apply the start URL/size to the current browser session right
        # away, so what was set in the dialog is visible on the live screen
        self.width_spin.setValue(data["width"])
        self.height_spin.setValue(data["height"])
        self.address_edit.setText(data["url"])
        if data["url"]:
            self.navigate()

        self.log(self.t("log_scenario_created").format(name=self.current_scenario_name))

    def _remember_last_scenario(self, scenario_id):
        """For the `--scenario last` launch option."""
        from ...core import project_context
        from ...data import projects_repo
        pid = project_context.current_id()
        if pid and projects_repo.get_project(pid):
            projects_repo.update_project(pid, last_scenario_id=scenario_id)

    def on_scenario_selected(self, index):
        """Auto-load on list selection — there's no separate "Load" button anymore."""
        if index < 0:
            return
        scenario_id = self.scenario_combo.currentData()
        if scenario_id is None:
            return
        self._load_scenario(scenario_id)

    def _load_scenario(self, scenario_id):
        data = scenarios_repo.get_scenario(scenario_id)
        if not data:
            self.log(self.t("log_scenario_not_found"), "error")
            return
        self.current_scenario_id = data["id"]
        self.current_scenario_name = data["name"]
        self.steps = data["steps"]
        self._refresh_steps_list()
        self._remember_last_scenario(data["id"])

        # restore the browser window size and zoom saved with the scenario
        self.width_spin.setValue(data.get("width", 1366))
        self.height_spin.setValue(data.get("height", 768))
        if data.get("zoom_auto", True):
            self.zoom_auto = True
            self.zoom_combo.setCurrentIndex(0)
            self._recompute_auto_zoom()
        else:
            self._set_manual_zoom_from_text(f"{data.get('zoom_percent', 100)}%")

        self.address_edit.setText(data.get("url", ""))
        if hasattr(self, "refresh_variables_combo"):
            self.refresh_variables_combo()
        if data.get("url"):
            self.navigate()
        self.log(self.t("log_scenario_loaded").format(name=self.current_scenario_name))

    def edit_scenario_name(self):
        """Edit the current scenario: name + start URL + start size
        (id/file stay the same, only the content changes). Saves url/
        width/height explicitly here — this is the ONE place they're
        meant to change, via the dialog, not via the general _autosave()
        (which only ever touches steps — see its docstring)."""
        if not self.current_scenario_name:
            self.log(self.t("log_select_scenario_first"), "error")
            return
        existing = scenarios_repo.get_scenario(self.current_scenario_id) if self.current_scenario_id else None
        dlg = ScenarioDialog(
            name=self.current_scenario_name,
            url=self.address_edit.text(),
            width=self.width_spin.value(),
            height=self.height_spin.value(),
            tr=self.t, parent=self,
            extensions=self._project_extensions(),
            extension_map=(existing or {}).get("extensions") or {},
            extension_data=(existing or {}).get("extension_data") or "scenario",
        )
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        data = dlg.get_data()
        if not data["name"]:
            return
        self.current_scenario_name = data["name"]
        self.width_spin.setValue(data["width"])
        self.height_spin.setValue(data["height"])
        self.address_edit.setText(data["url"])

        existing = scenarios_repo.get_scenario(self.current_scenario_id) if self.current_scenario_id else None
        zoom_auto = existing.get("zoom_auto", True) if existing else True
        zoom_percent = existing.get("zoom_percent", 100) if existing else 100
        self.current_scenario_id = scenarios_repo.upsert_scenario_by_name(
            data["name"], self.steps, data["url"],
            width=data["width"], height=data["height"],
            zoom_auto=zoom_auto, zoom_percent=zoom_percent,
        )
        self._save_extension_settings(data)
        self._refresh_scenario_list()
        idx = self.scenario_combo.findData(self.current_scenario_id)
        if idx >= 0:
            self.scenario_combo.blockSignals(True)
            self.scenario_combo.setCurrentIndex(idx)
            self.scenario_combo.blockSignals(False)

        if data["url"]:
            self.navigate()

    def delete_scenario(self):
        if self.current_scenario_id is None:
            self.log(self.t("log_select_scenario_list_first"), "error")
            return
        reply = QMessageBox.question(
            self,
            self.t("confirm_delete_scenario_title"),
            self.t("confirm_delete_scenario_text").format(name=self.current_scenario_name),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
        )
        if reply != QMessageBox.StandardButton.Yes:
            return
        scenarios_repo.delete_scenario(self.current_scenario_id)
        self.log(self.t("log_scenario_deleted").format(name=self.current_scenario_name))
        self.current_scenario_id = None
        self.current_scenario_name = ""
        self.steps = []
        self._refresh_steps_list()
        self._refresh_scenario_list()
        if self.scenario_combo.count() > 0:
            self.scenario_combo.setCurrentIndex(0)
            # activated doesn't fire on a programmatic index change —
            # load explicitly
            self._load_scenario(self.scenario_combo.currentData())

    def _autosave(self):
        """
        Silent save, no dialogs/extra logs — called after any change to
        the STEPS list (add/edit/delete/move/undo/record), provided the
        scenario already has a name (otherwise there's simply
        nothing/nowhere to save to).

        IMPORTANT: only `steps` gets updated here. url/width/height/zoom
        are set explicitly, once, via the scenario create/edit dialog
        (see new_scenario()/edit_scenario_name()) — this deliberately does
        NOT pull them from the live nav_bar fields. Without this, just
        navigating somewhere to poke around, or resizing the window for a
        quick look, would silently overwrite the scenario's configured
        start state on every step change.
        """
        if not self.current_scenario_name:
            return

        existing = None
        if self.current_scenario_id is not None:
            existing = scenarios_repo.get_scenario(self.current_scenario_id)
        if existing is None:
            existing = scenarios_repo.get_scenario_by_name(self.current_scenario_name)

        if existing is not None:
            url = existing.get("url", "")
            width = existing.get("width", 1366)
            height = existing.get("height", 768)
            zoom_auto = existing.get("zoom_auto", True)
            zoom_percent = existing.get("zoom_percent", 100)
        else:
            # a genuinely new scenario that somehow isn't on disk yet —
            # fall back to whatever the live fields currently show, just
            # this once, so there's at least something to write
            url = self.address_edit.text().strip()
            width = self.width_spin.value()
            height = self.height_spin.value()
            zoom_auto = self.zoom_auto
            zoom_percent = 100

        self.current_scenario_id = scenarios_repo.upsert_scenario_by_name(
            self.current_scenario_name, self.steps, url,
            width=width, height=height,
            zoom_auto=zoom_auto, zoom_percent=zoom_percent,
        )
        self._save_extension_settings(data)
        self._refresh_scenario_list()
        idx = self.scenario_combo.findData(self.current_scenario_id)
        if idx >= 0:
            self.scenario_combo.blockSignals(True)
            self.scenario_combo.setCurrentIndex(idx)
            self.scenario_combo.blockSignals(False)

    # ---------------- Scenario steps ----------------

    def _refresh_steps_list(self):
        self.steps_list.clear()
        for i, step in enumerate(self.steps):
            if step.get("kind") == "recorder":
                title = step.get("recorder_title") or "Recorder"
                count = len(step.get("recorder_steps", []))
                preview = f"🎬 {title} ({count} {self.t('recorder_actions_suffix')})"
            elif step.get("kind") == "viewport":
                from ...web.emulation import describe, normalize
                spec = normalize(step)
                preview = f"{describe(step)}  {self.t('view_mobile' if spec['mobile'] else 'view_desktop')}"
            else:
                preview = step["js"].strip().replace("\n", " ")[:60]
            marks = ""
            if step.get("collect"):
                marks += " 💾"
            if step.get("notify"):
                marks += " ✉️"
            if step.get("wait_for_navigation"):
                marks += " ⏳"
            if (step.get("wait_for_selector") or "").strip():
                marks += " 🔎"
            if step.get("delay_ms"):
                marks += " ⏱️"
            self.steps_list.addItem(QListWidgetItem(f"{i + 1}. {preview}{marks}"))

    def _push_undo(self):
        """Snapshot of the current step list before a change — for Ctrl+Z."""
        if not hasattr(self, "_undo_stack"):
            self._undo_stack = []
        self._undo_stack.append(copy.deepcopy(self.steps))
        if len(self._undo_stack) > 20:
            self._undo_stack.pop(0)

    def undo_steps(self):
        if not getattr(self, "_undo_stack", None):
            self.log(self.t("log_nothing_to_undo"), "info")
            return
        self.steps = self._undo_stack.pop()
        self._refresh_steps_list()
        self._autosave()
        self.log(self.t("log_undo_done"), "ok")

    def import_recorder_file(self):
        """
        The 🎬 Import Recorder button — takes a Chrome DevTools Recorder
        export (.json) and appends it to the current scenario as ONE
        opaque step (see core/scenario_runner.py /
        web/recorder_replay_js.py for how it actually plays back).
        """
        path, _ = QFileDialog.getOpenFileName(
            self, self.t("dialog_import_recorder_title"), "", "JSON (*.json)"
        )
        if not path:
            return
        step = self._load_recorder_file(path)
        if step is None:
            return
        self._push_undo()
        self.steps.append(step)
        self._refresh_steps_list()
        self._autosave()
        self.log(self.t("log_recorder_imported").format(title=step["recorder_title"]), "ok")

    def _load_recorder_file(self, path):
        """
        Parses and validates a Recorder .json file, returning a ready
        scenario step dict, or None (with an error already logged) if
        the file isn't a valid Recorder export.

        setViewport is pulled out here, at import time, if it's present
        as the first step (the overwhelmingly common case — Chrome always
        records it as the very first action) — page JS can't resize the
        actual browser window, so it's applied separately, on the Python
        side, right before the rest of the recording plays (see
        ScenarioRunner._execute_recorder_step / on_recorder_viewport).
        """
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
        except (OSError, json.JSONDecodeError) as e:
            self.log(self.t("log_recorder_import_failed").format(error=str(e)), "error")
            return None

        raw_steps = data.get("steps")
        if not isinstance(raw_steps, list):
            self.log(self.t("log_recorder_invalid_file"), "error")
            return None

        viewport = None
        if raw_steps and raw_steps[0].get("type") == "setViewport":
            viewport = {"width": raw_steps[0].get("width"), "height": raw_steps[0].get("height")}
            raw_steps = raw_steps[1:]

        return {
            "kind": "recorder",
            "recorder_title": data.get("title") or "Recorder",
            "recorder_steps": raw_steps,
            "recorder_viewport": viewport,
            "collect": False,
            "notify": False,
        }

    def add_step(self):
        dlg = StepDialog(tr=self.t, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            data = dlg.get_data()
            if data["js"].strip():
                self._push_undo()
                self.steps.append(data)
                self._refresh_steps_list()
                self._autosave()

    def add_viewport_step(self):
        """A "switch to mobile / desktop" step, inserted after the selected one."""
        from ...widgets.viewport_dialog import ViewportStepDialog
        if not getattr(self, "current_scenario_name", None):
            self.log(self.t("log_select_scenario_first"), "error")
            return None
        dlg = ViewportStepDialog({}, tr=self.t, parent=self)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return None
        self._push_undo()
        row = self.steps_list.currentRow()
        at = row + 1 if row >= 0 else len(self.steps)
        self.steps.insert(at, dlg.get_data())
        self._refresh_steps_list()
        self.steps_list.setCurrentRow(at)
        self._autosave()
        return at

    def edit_step(self):
        row = self.steps_list.currentRow()
        if row < 0:
            return
        step = self.steps[row]
        if step.get("kind") == "recorder":
            self._edit_recorder_step(row, step)
            return
        if step.get("kind") == "viewport":
            from ...widgets.viewport_dialog import ViewportStepDialog
            vdlg = ViewportStepDialog(step, tr=self.t, parent=self)
            if vdlg.exec() == QDialog.DialogCode.Accepted:
                self._push_undo()
                self.steps[row] = vdlg.get_data()
                self._refresh_steps_list()
                self._autosave()
            return
        dlg = StepDialog(step, tr=self.t, parent=self)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self._push_undo()
            self.steps[row] = dlg.get_data()
            self._refresh_steps_list()
            self._autosave()

    def _edit_recorder_step(self, row, step):
        """
        A recorder step isn't JS text — the normal StepDialog doesn't
        apply to it. For now: show what it is, offer to delete it or
        replace it with a freshly re-imported recording (e.g. after
        re-recording in Chrome). No in-place field editing of individual
        recorded actions yet.
        """
        title = step.get("recorder_title") or "Recorder"
        count = len(step.get("recorder_steps", []))
        reply = QMessageBox.question(
            self,
            self.t("dialog_recorder_step_title"),
            self.t("dialog_recorder_step_text").format(title=title, count=count),
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
            QMessageBox.StandardButton.No,
        )
        if reply == QMessageBox.StandardButton.Yes:
            path, _ = QFileDialog.getOpenFileName(
                self, self.t("dialog_import_recorder_title"), "", "JSON (*.json)"
            )
            if not path:
                return
            new_step = self._load_recorder_file(path)
            if new_step is None:
                return
            self._push_undo()
            self.steps[row] = new_step
            self._refresh_steps_list()
            self._autosave()

    def delete_step(self):
        """Deletes ALL selected steps (ExtendedSelection — Ctrl/Shift for
        multi-select). Works both via the 🗑️ button and the Delete key."""
        rows = sorted({index.row() for index in self.steps_list.selectedIndexes()}, reverse=True)
        if not rows:
            return
        self._push_undo()
        for row in rows:
            del self.steps[row]
        self._refresh_steps_list()
        self._autosave()

    def move_step(self, direction):
        row = self.steps_list.currentRow()
        new_row = row + direction
        if row < 0 or new_row < 0 or new_row >= len(self.steps):
            return
        self._push_undo()
        self.steps[row], self.steps[new_row] = self.steps[new_row], self.steps[row]
        self._refresh_steps_list()
        self.steps_list.setCurrentRow(new_row)
        self._autosave()

    def _on_bridge_insert(self, data):
        """
        InsertToDB(data) from the page's JS — see web/bridge.py. Unlike
        the 💾 collect flag on a step (one value per step, only after it
        finishes), this can be called any number of times from anywhere
        in the step's JS code, at any moment.
        """
        if getattr(self, "current_scenario_id", None) is None:
            self.log(self.t("log_insert_db_no_name"), "error")
            return
        collected_data_repo.insert_row(self.db_conn, self.current_scenario_id, data)
        self.log(self.t("log_insert_db_done").format(count=len(data)), "ok")

    # ---------------- Fresh (off-the-record) session for a run ----------------

    def _start_fresh_session(self):
        """
        Creates a new browser profile for a run — separate
        cookies/cache/localStorage/IndexedDB, fully isolated from previous
        state (e.g. an item left in the cart from the last run). Without
        extensions it is an anonymous off-the-record profile; with the
        scenario's extensions it is a throw-away named profile (see
        web/extension_session.py). Swaps self.web_view.page() for a page on
        this new profile and recreates ScenarioRunner (it was bound to the
        old page — its loadStarted/loadFinished signals would be listening
        to the wrong one).

        Returns the ExtensionSession: its ready() signal fires once the
        extensions are loaded and on (at once when there are none).
        """
        from ...core import project_context
        from ...web.extension_session import ExtensionSession

        previous = (getattr(self, "_ext_session", None), getattr(self, "_session_page", None))
        scenario = {}
        if getattr(self, "current_scenario_id", None):
            scenario = scenarios_repo.get_scenario(self.current_scenario_id) or {}
        ext_session = ExtensionSession(project_context.current_id(), scenario, self)
        profile = ext_session.create_profile(self)
        configure_profile(
            profile,
            self.app.interceptor,
            ACCEPT_LANGUAGE_MAP.get(self.language, ACCEPT_LANGUAGE_MAP["en"]),
            NAVIGATOR_LOCALE_MAP.get(self.language, "en-US"),
            self.theme,
        )
        new_page = LoggingWebPage(profile, self.web_view, self._on_page_console_message)
        new_page.loadFinished.connect(self._on_page_load_finished)
        new_page.urlChanged.connect(self._on_page_url_changed)
        new_page.bridge.dataInserted.connect(self._on_bridge_insert)
        if hasattr(self, "_wire_fullscreen"):
            self._wire_fullscreen(new_page)
        self.web_view.setPage(new_page)

        # keep references to these objects — otherwise Python/Qt might
        # garbage-collect them early, while the scenario is still running
        self._session_profile = profile
        self._session_page = new_page
        self._ext_session = ext_session
        self._dispose_session(*previous)

        # the runner was bound to the old page — recreate it
        self._scenario_runner = ScenarioRunner(new_page)

        def on_ready(loaded, errors):
            for entry, _info in loaded:
                self.log(self.t("ext_log_loaded").format(name=entry["name"]), "ok")
            for entry, message in errors:
                name = entry["name"] if entry else "?"
                self.log(self.t("ext_log_failed").format(name=name, error=message), "error")
            if hasattr(self, "_refresh_extension_buttons"):
                self._refresh_extension_buttons()

        ext_session.ready.connect(on_ready)
        ext_session.start()
        return ext_session

    def _dispose_session(self, old_session, old_page):
        """Drops the previous run's page and profile (only ones a run
        created — never the editor's own page) and saves its extension data."""
        if hasattr(self, "_close_extension_popups"):
            self._close_extension_popups()
        if old_page is not None and old_page is not self.web_view.page():
            old_page.deleteLater()
        if old_session is not None:
            old_session.dispose()

    def _cleanup_session(self):
        """Clean up cookies/cache of the used session — called when the
        scenario finishes (on top of the fact that the next run gets a
        brand new profile regardless) — and save what the extensions
        stored during the run."""
        if hasattr(self, "_session_profile"):
            self._session_profile.cookieStore().deleteAllCookies()
            self._session_profile.clearHttpCache()
        ext_session = getattr(self, "_ext_session", None)
        if ext_session is not None and ext_session.uses_extensions:
            # chrome.storage writes land a moment after the last step
            QTimer.singleShot(500, ext_session.harvest)

    # ---------------- Playing a scenario ----------------
    def play_scenario(self):
        """Always a full restart: a fresh (off-the-record) session, from
        step 1. To resume from where it stopped — see
        pause_scenario()/resume_scenario()."""
        if hasattr(self, "_scenario_runner") and self._scenario_runner.running:
            self.log(self.t("log_already_running"), "error")
            return
        if not self.steps:
            self.log(self.t("log_no_steps"), "error")
            return

        saved = scenarios_repo.get_scenario(self.current_scenario_id) if getattr(
            self, "current_scenario_id", None) else None
        if saved and any(st.get("kind") == "viewport" for st in self.steps):
            # a previous run may have ended on a phone size: start from the scenario's own
            self.width_spin.setValue(int(saved.get("width") or self.width_spin.value()))
            self.height_spin.setValue(int(saved.get("height") or self.height_spin.value()))
        self.log(self.t("log_new_session_start"))
        ext_session = self._start_fresh_session()

        group, values, secrets = self._active_variables()
        self._run_variables = (group, values, secrets)
        from ...core.runtime_options import OPTIONS
        groups = self._variable_groups() if hasattr(self, "_variable_groups") else None
        if OPTIONS.env and groups is not None:
            from ...data import variables_repo
            if variables_repo.find_group(groups, OPTIONS.env) is None:
                self.log(self.t("vars_log_env_missing").format(name=OPTIONS.env), "error")
        if group is not None:
            self.log(self.t("vars_log_group").format(name=group["name"], count=len(values)))
        url = self.substitute_variables(self.address_edit.text().strip())

        def start_after_load(ok=True):
            try:
                self._session_page.loadFinished.disconnect(start_after_load)
            except (TypeError, RuntimeError):
                pass
            self._run_loaded_scenario(resume_from=0)

        def open_start_page(*_):
            # extensions must be on before the first page, or their content
            # scripts miss it
            if url:
                full = url if url.startswith(("http://", "https://")) else "https://" + url
                self._session_page.loadFinished.connect(start_after_load)
                self.web_view.load(QUrl(full))
            else:
                # no URL set — go straight to running (an empty page is already "loaded")
                QTimer.singleShot(0, start_after_load)

        if ext_session.uses_extensions:
            ext_session.ready.connect(open_start_page)
        else:
            open_start_page()

    def pause_scenario(self):
        """Stop after the current step, WITHOUT cleaning up the session —
        the page stays as is, so you can inspect the state and continue."""
        if not hasattr(self, "_scenario_runner") or not self._scenario_runner.running:
            return
        self._scenario_runner.request_pause()
        self.pause_btn.setEnabled(False)  # until it actually stops (after the current step)

    def resume_scenario(self):
        """Continue from where it stopped — in the SAME session, no new navigation."""
        if not hasattr(self, "_scenario_runner") or self._scenario_runner.paused_at_index is None:
            return
        resume_from = self._scenario_runner.paused_at_index
        self.log(self.t("log_resuming").format(n=resume_from + 1))
        self._run_loaded_scenario(resume_from=resume_from)

    def _update_run_controls(self):
        running = hasattr(self, "_scenario_runner") and self._scenario_runner.running
        paused = hasattr(self, "_scenario_runner") and self._scenario_runner.paused_at_index is not None

        self.play_btn.setEnabled(not running)
        self.pause_btn.setEnabled(running)
        self.resume_btn.setEnabled(paused and not running)

    def _run_loaded_scenario(self, resume_from=0):
        def on_step_result(index, success, result):
            if not self._web_view_alive():
                return
            item = self.steps_list.item(index)
            if item:
                c = THEMES[self.theme]
                item.setBackground(qcolor(c["success_bg"] if success else c["error_bg"]))
            self.steps_list.setCurrentRow(index)

        def on_collect(index, step, result):
            if getattr(self, "current_scenario_id", None) is None:
                self.log(self.t("log_collect_no_name").format(n=index + 1), "error")
                return
            text = "" if result is None else str(result)
            collected_data_repo.insert_row(self.db_conn, self.current_scenario_id, text)
            self.log(self.t("log_collect_saved").format(n=index + 1), "ok")

        def on_notify(index, step, result):
            details = self.t("email_step_details").format(n=index + 1, code=step['js'].strip()[:120], result=result)
            email_notifier.send_manual_notification(
                self.db_conn, self.current_scenario_name or self.t("label_unnamed_scenario"), details
            )
            self.log(self.t("log_notify_sent").format(n=index + 1), "ok")

        def on_paused(next_index):
            self._update_run_controls()

        def on_finished(success):
            for listener in list(getattr(self, "run_finished_listeners", [])):
                try:
                    listener(success)  # e.g. the MCP live bridge waiting for a run
                except Exception:
                    pass
            self._cleanup_session()
            self.log(self.t("log_session_cleaned"))
            self._update_run_controls()

        def on_viewport(spec):
            from ...web.emulation import apply_profile
            self.width_spin.setValue(spec["width"])   # -> on_device_size_changed resizes the browser
            self.height_spin.setValue(spec["height"])
            profile = getattr(self, "_session_profile", None) or self.web_view.page().profile()
            apply_profile(profile, spec["mobile"], spec["user_agent"])

        def on_recorder_viewport(width, height):
            if width:
                self.width_spin.setValue(width)
            if height:
                self.height_spin.setValue(height)

        start_msg = self.t("log_scenario_start_named").format(
            name=self.current_scenario_name or self.t("label_unnamed_scenario"))
        self._scenario_runner.run(
            self.steps,
            on_log=self.log,
            on_step_result=on_step_result,
            on_collect=on_collect,
            on_notify=on_notify,
            on_finished=on_finished,
            on_paused=on_paused,
            on_recorder_viewport=on_recorder_viewport,
            on_viewport=on_viewport,
            start_message=start_msg,
            resume_from=resume_from,
            variables=getattr(self, "_run_variables", (None, {}, set()))[1] if resume_from == 0 else None,
            secrets=getattr(self, "_run_variables", (None, {}, set()))[2] if resume_from == 0 else None,
        )
        self._update_run_controls()
        