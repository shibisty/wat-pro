"""The launcher window and its dialogs (Qt, offscreen)."""

import pytest
from PyQt6.QtWidgets import QDialog, QCheckBox, QComboBox, QLineEdit

from src.data import projects_repo  # the test checks what the PROGRAM sees

pytestmark = pytest.mark.ui
PICKER = "launcher.project_dialogs.ProjectPickerDialog"


def in_process_api(lang=None):
    """The launcher's real ProgramApi, but the program's project commands run
    in this process instead of a child process (fast; same contract)."""
    from launcher.program_api import ProgramApi
    from src import project_cli

    class Done:
        stderr = ""

    def runner(argv, timeout):
        project_cli.main([a for a in argv if a.startswith("--")])
        return Done()
    return ProgramApi(lang=lang, runner=runner, api_version=lambda: 1)


@pytest.fixture
def controller(tmp_path, monkeypatch):
    from launcher import config as lc
    from launcher.controller import LauncherController
    monkeypatch.setattr(lc, "CONFIG_PATH", str(tmp_path / "launcher.json"))
    started = []
    c = LauncherController(cfg=lc.load(), starter=lambda *args: started.append(list(args)),
                           api_factory=in_process_api)
    c.cfg["language"] = "en"
    c.cfg["first_run_done"] = True  # the first-start window and the tour have tests of their own
    c.cfg["tour_done"] = True
    c.reload_translations()
    c.started_args = started
    return c


@pytest.fixture
def window(qtbot, qapp, controller):
    from launcher.window import LauncherWindow
    style, direction = qapp.styleSheet(), qapp.layoutDirection()
    win = LauncherWindow(controller)
    qtbot.addWidget(win)
    win.show()
    yield win
    # the launcher styles the whole QApplication; tests share one — restore it
    qapp.setStyleSheet(style)
    qapp.setLayoutDirection(direction)


def page_text(qtbot, win):
    out = []
    qtbot.waitUntil(lambda: win.view.page().toPlainText(out.append) or bool(out), timeout=10000)
    return out[0]


def test_html_is_only_the_start_page(window, qtbot):
    qtbot.waitUntil(lambda: "WAT Pro" in page_text(qtbot, window), timeout=10000)
    assert window.c.t("launcher_home_placeholder") in page_text(qtbot, window)
    # everything interactive is native Qt
    assert window.start_btn.text() == "Start"
    assert "0.1.0" in window.versions_label.text()
    assert window.update_label.text() == window.c.t("launcher_update_not_configured")
    assert not window.check_btn.isEnabled()


def test_start_opens_project_window_and_starts_program(window, qtbot, monkeypatch):
    pid = projects_repo.create_project("Launcher target")
    window.c.cfg["close_on_start"] = False

    def fake_exec(dlg):
        assert dlg.open_btn.text() == window.c.t("launcher_open")
        dlg._select(pid)
        dlg.open_selected()
        return True
    monkeypatch.setattr(PICKER + ".exec", fake_exec)
    window.start()
    assert window.c.started_args[-1][:2] == ["--project", pid]
    assert window.isVisible()


def test_close_on_start(window, qtbot, monkeypatch):
    pid = projects_repo.create_project("Closer")
    window.c.cfg["close_on_start"] = True
    monkeypatch.setattr(PICKER + ".exec",
                        lambda dlg: (dlg._select(pid), dlg.open_selected(), True)[-1])
    window.start()
    qtbot.waitUntil(lambda: not window.isVisible(), timeout=3000)


def test_cancelled_project_window_starts_nothing(window, monkeypatch):
    monkeypatch.setattr(PICKER + ".exec", lambda dlg: False)
    window.start()
    assert window.c.started_args == []


def test_settings_dialog_builds_every_option(window, qtbot):
    from launcher.settings_dialog import SettingsDialog
    from launcher import launch_params
    dlg = SettingsDialog(window.c, window)
    qtbot.addWidget(dlg)
    assert set(dlg.fields) == {s["key"] for s in launch_params.SPEC}
    kinds = {s["key"]: s["kind"] for s in launch_params.SPEC}
    for key, w in dlg.fields.items():
        expected = {"bool": QCheckBox, "choice": QComboBox}.get(kinds[key], QLineEdit)
        assert isinstance(w, expected), key


def test_settings_preview_validation_and_save(window, qtbot):
    from launcher.settings_dialog import SettingsDialog
    dlg = SettingsDialog(window.c, window)
    qtbot.addWidget(dlg)
    dlg.set_launch_values({"page": "database", "screen": "1", "dev": True})
    assert dlg.preview.text().endswith("--project <project> --page database --screen 1 --dev")

    dlg.fields["screen"].setText("abc")
    assert not dlg.error_labels["screen"].isHidden()
    assert dlg.fields["screen"].property("invalid") == "true"
    dlg.save()
    assert dlg.result() != QDialog.DialogCode.Accepted and dlg.tabs.currentIndex() == 1

    dlg.fields["screen"].setText("1")
    dlg.save()
    assert dlg.result() == QDialog.DialogCode.Accepted
    assert window.c.cfg["launch"] == {"page": "database", "screen": 1, "dev": True}

    pid = projects_repo.create_project("With options")
    window.c.open_project(pid)
    assert window.c.started_args[-1] == ["--project", pid, "--page", "database", "--screen", "1", "--dev"]


def test_reset_clears_launch_options(window, qtbot):
    from launcher.settings_dialog import SettingsDialog
    window.c.cfg["launch"] = {"page": "scheduler"}
    dlg = SettingsDialog(window.c, window)
    qtbot.addWidget(dlg)
    assert "--page scheduler" in dlg.preview.text()
    dlg.reset_launch()
    assert dlg.launch_values()["page"] == "" and dlg.preview.text().endswith("<project>")


def test_language_and_theme_apply_after_save(window, qtbot, monkeypatch):
    from launcher.settings_dialog import SettingsDialog
    monkeypatch.setattr(SettingsDialog, "exec", lambda dlg: (
        dlg.language_combo.setCurrentIndex(dlg.language_combo.findData("ru")),
        dlg.theme_combo.setCurrentIndex(dlg.theme_combo.findData("dark")),
        dlg.save(), dlg.result())[-1])
    window.open_settings()
    assert window.start_btn.text() == "Запустить"
    assert window.c.theme() == "dark"
    qtbot.waitUntil(lambda: "Здесь будут новости" in page_text(qtbot, window), timeout=10000)


def test_project_window_context_actions(qtbot, controller, monkeypatch, tmp_path):
    from launcher.project_dialogs import ProjectPickerDialog, ProjectSettingsDialog
    pid = projects_repo.create_project("Ctx", "first line\nsecond")
    dlg = ProjectPickerDialog(controller.api(), controller.t, None)
    qtbot.addWidget(dlg)
    dlg._select(pid)

    monkeypatch.setattr(ProjectSettingsDialog, "exec", lambda d: (d.name_edit.setText("Ctx 2"), True)[-1])
    dlg.edit_selected()
    assert projects_repo.get_project(pid)["name"] == "Ctx 2"

    out = tmp_path / "ctx.watproj"
    monkeypatch.setattr("launcher.project_dialogs.QFileDialog.getSaveFileName", lambda *a, **k: (str(out), ""))
    dlg._select(pid)
    dlg.export_selected()
    assert out.exists()

    from PyQt6.QtWidgets import QMessageBox
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
    dlg._select(pid)
    dlg.delete_selected()  # current_id is None in the launcher: any project can go
    assert projects_repo.get_project(pid) is None
    assert "Ctx 2" not in dlg.item_names()


def test_project_window_shows_program_errors(qtbot, controller, monkeypatch):
    """An open project can't be deleted: the program refuses, the launcher says why."""
    from launcher.project_dialogs import ProjectPickerDialog
    from PyQt6.QtWidgets import QMessageBox
    from src import project_cli
    pid = projects_repo.create_project("Busy")
    monkeypatch.setattr(project_cli, "_project_is_open", lambda p: p == pid)
    shown = []
    monkeypatch.setattr(QMessageBox, "question", lambda *a, **k: QMessageBox.StandardButton.Yes)
    monkeypatch.setattr(QMessageBox, "critical", lambda parent, title, text: shown.append(text))
    dlg = ProjectPickerDialog(controller.api(), controller.t, None)
    qtbot.addWidget(dlg)
    dlg._select(pid)
    dlg.delete_selected()
    assert projects_repo.get_project(pid) is not None
    assert shown and shown[0].startswith(controller.t("launcher_api_error_open"))


def test_too_old_program_is_not_asked(qtbot, controller, monkeypatch):
    from launcher.program_api import ProgramApi
    from launcher.project_dialogs import ProjectPickerDialog
    from PyQt6.QtWidgets import QMessageBox
    called = []
    api = ProgramApi(runner=lambda *a: called.append(a), api_version=lambda: 0)
    shown = []
    monkeypatch.setattr(QMessageBox, "critical", lambda parent, title, text: shown.append(text))
    dlg = ProjectPickerDialog(api, controller.t, None)
    qtbot.addWidget(dlg)
    assert called == [] and dlg.list.count() == 0
    assert shown[0].startswith(controller.t("launcher_api_error_too_old"))


# ---------------- program updates from the launcher window ----------------

@pytest.fixture
def update_window(qtbot, qapp, controller, update_server, installed_app, monkeypatch):
    from launcher.window import LauncherWindow
    monkeypatch.setattr("launcher.running.is_program_running", lambda: False)
    controller.cfg["update_url"] = update_server.url
    style, direction = qapp.styleSheet(), qapp.layoutDirection()

    def make(auto=True):
        controller.cfg["auto_update"] = auto
        win = LauncherWindow(controller)
        qtbot.addWidget(win)
        win.show()
        return win
    yield make
    qapp.setStyleSheet(style)
    qapp.setLayoutDirection(direction)


def test_auto_update_installs_on_start(update_window, update_server, installed_app, qtbot):
    update_server.publish("0.2.0", {"wat_pro.exe": b"new exe"}, notes="Fixes")
    win = update_window(auto=True)
    qtbot.waitUntil(lambda: bool(win._update_state and win._update_state[0] == "installed"), timeout=15000)
    assert (installed_app / "wat_pro.exe").read_bytes() == b"new exe"
    assert "0.2.0" in win.versions_label.text()
    assert win.update_label.text() == win.c.t("launcher_update_installed").format(version="0.2.0")


def test_manual_mode_offers_install_button(update_window, update_server, installed_app, qtbot):
    update_server.publish("0.2.0", {"wat_pro.exe": b"new exe"}, notes="Release notes")
    win = update_window(auto=False)
    assert win._update_state is None  # no automatic check
    win.check_updates()
    qtbot.waitUntil(lambda: bool(win._update_state and win._update_state[0] == "available"), timeout=15000)
    assert win.check_btn.text() == win.c.t("launcher_btn_install")
    assert win.update_label.toolTip() == "Release notes"
    assert (installed_app / "wat_pro.exe").read_bytes() == b"old exe"
    win.check_updates()
    qtbot.waitUntil(lambda: win._update_state[0] == "installed", timeout=15000)
    assert (installed_app / "wat_pro.exe").read_bytes() == b"new exe"


def test_program_running_postpones_install(update_window, update_server, installed_app, qtbot, monkeypatch):
    update_server.publish("0.2.0", {"wat_pro.exe": b"new exe"})
    monkeypatch.setattr("launcher.running.is_program_running", lambda: True)
    win = update_window(auto=True)
    qtbot.waitUntil(lambda: bool(win._update_state and win._update_state[0] == "ready_busy"), timeout=15000)
    assert (installed_app / "wat_pro.exe").read_bytes() == b"old exe"
    assert win.check_btn.text() == win.c.t("launcher_btn_install")

    monkeypatch.setattr("launcher.running.is_program_running", lambda: False)
    win.check_updates()  # "Install" — no new download needed
    qtbot.waitUntil(lambda: win._update_state[0] == "installed", timeout=15000)
    assert (installed_app / "wat_pro.exe").read_bytes() == b"new exe"


def test_offline_shows_error_and_keeps_app(update_window, installed_app, qtbot, controller):
    controller.cfg["update_url"] = "http://127.0.0.1:9"
    win = update_window(auto=True)
    qtbot.waitUntil(lambda: bool(win._update_state and win._update_state[0] == "error"), timeout=15000)
    assert win.c.t("launcher_update_err_network") in win.update_label.text()
    assert win.check_btn.isEnabled() and win.start_btn.isEnabled()


def test_up_to_date(update_window, update_server, qtbot):
    update_server.publish("0.1.0", {"wat_pro.exe": b"old exe"})
    win = update_window(auto=True)
    qtbot.waitUntil(lambda: bool(win._update_state and win._update_state[0] == "up_to_date"), timeout=15000)


def test_update_url_validated_in_settings(window, qtbot):
    from launcher.settings_dialog import SettingsDialog
    dlg = SettingsDialog(window.c, window)
    qtbot.addWidget(dlg)
    dlg.update_url_edit.setText("not a url")
    dlg.save()
    assert dlg.result() != QDialog.DialogCode.Accepted and not dlg.update_url_error.isHidden()
    dlg.update_url_edit.setText("https://updates.example.com/wat")
    dlg.save()
    assert window.c.cfg["update_url"] == "https://updates.example.com/wat"
