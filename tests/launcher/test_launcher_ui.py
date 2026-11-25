"""The real launcher window (offscreen) driven through its own JS (window.App)."""

import json
import time

import pytest
from PyQt6.QtCore import QEventLoop, QTimer

from src.data import projects_repo

pytestmark = pytest.mark.ui


def js(qtbot, win, code, timeout=5000):
    out = []
    win.view.page().runJavaScript(code, lambda r: out.append(r))
    qtbot.waitUntil(lambda: bool(out), timeout=timeout)
    return out[0]


def js_async(qtbot, win, expr, timeout=5000):
    """Evaluate a Promise-returning expression; result comes back as JSON."""
    key = f"__r{time.time_ns()}"
    js(qtbot, win, f"window.{key} = undefined; Promise.resolve({expr}).then(v => window.{key} = JSON.stringify(v === undefined ? null : v)); 1")
    qtbot.waitUntil(lambda: js(qtbot, win, f"window.{key} !== undefined"), timeout=timeout)
    return json.loads(js(qtbot, win, f"window.{key}"))


@pytest.fixture
def launcher(qtbot, tmp_path, monkeypatch):
    from launcher import config as lc
    from launcher.window import LauncherWindow
    monkeypatch.setattr(lc, "CONFIG_PATH", str(tmp_path / "launcher.json"))
    win = LauncherWindow(cfg=lc.load())
    started = []
    monkeypatch.setattr("launcher.target.start_program", lambda *args: started.append(list(args)))
    win.started = started
    qtbot.addWidget(win)
    win.show()
    qtbot.waitUntil(lambda: js(qtbot, win, "!!(window.App && window.App.ready)"), timeout=20000)
    return win


def test_home_shows_versions_update_state_and_changelog(launcher, qtbot):
    assert "0.1.0" in js(qtbot, launcher, "document.querySelector('#versions').textContent")
    status = js(qtbot, launcher, "document.querySelector('#update-status').textContent")
    assert status == launcher.backend.tr_dict()["launcher_update_not_configured"]
    assert "v0.0.2" in js(qtbot, launcher, "document.querySelector('#changelog').textContent")
    assert js(qtbot, launcher, "document.querySelector('#view-home').classList.contains('active')")


def test_start_button_goes_to_projects(launcher, qtbot):
    js(qtbot, launcher, "document.querySelector('#start-btn').click()")
    qtbot.waitUntil(lambda: js(qtbot, launcher, "App.S.view") == "projects")


def test_create_via_modal_then_open_starts_program_with_project(launcher, qtbot):
    js(qtbot, launcher, "App.show('projects'); document.querySelector('#new-project-btn').click()")
    js(qtbot, launcher, "document.querySelector('#f-name').value = 'Из лаунчера'; document.querySelector('#modal-ok').click()")
    qtbot.waitUntil(lambda: any(p["name"] == "Из лаунчера" for p in projects_repo.list_projects()))
    pid = next(p["id"] for p in projects_repo.list_projects() if p["name"] == "Из лаунчера")
    qtbot.waitUntil(lambda: js(qtbot, launcher, f"!!document.querySelector('.project[data-open=\"{pid}\"]')"))

    launcher.backend.cfg["close_on_start"] = False
    js(qtbot, launcher, f"document.querySelector('.project[data-open=\"{pid}\"] .name').click()")
    qtbot.waitUntil(lambda: bool(launcher.started))
    assert launcher.started[-1][:2] == ["--project", pid]


def test_empty_name_shows_error_in_modal(launcher, qtbot):
    js(qtbot, launcher, "App.show('projects'); document.querySelector('#new-project-btn').click()")
    js(qtbot, launcher, "document.querySelector('#f-name').value = '   '; document.querySelector('#modal-ok').click()")
    qtbot.waitUntil(lambda: js(qtbot, launcher, "document.querySelector('#modal-error').textContent") != "")
    assert not js(qtbot, launcher, "document.querySelector('#modal').classList.contains('hidden')")
    js(qtbot, launcher, "document.querySelector('#modal-cancel').click()")


def test_card_menu_rename_duplicate_delete(launcher, qtbot):
    pid = projects_repo.create_project("Menu target")
    js_async(qtbot, launcher, "App.loadProjects()")
    js(qtbot, launcher, "App.show('projects')")
    js_async(qtbot, launcher, f"(App.menuAction('edit', '{pid}'), 0)")
    js(qtbot, launcher, "document.querySelector('#f-name').value = 'Renamed'; document.querySelector('#modal-ok').click()")
    qtbot.waitUntil(lambda: projects_repo.get_project(pid)["name"] == "Renamed")

    before = len(projects_repo.list_projects())
    js_async(qtbot, launcher, f"(App.menuAction('duplicate', '{pid}'), 0)")
    js(qtbot, launcher, "document.querySelector('#modal-ok').click()")
    qtbot.waitUntil(lambda: len(projects_repo.list_projects()) == before + 1)

    js_async(qtbot, launcher, f"(App.menuAction('delete', '{pid}'), 0)")
    js(qtbot, launcher, "document.querySelector('#modal-ok').click()")
    qtbot.waitUntil(lambda: projects_repo.get_project(pid) is None)


def test_settings_save_launch_options_and_preview(launcher, qtbot):
    js(qtbot, launcher, "App.show('settings')")
    js_async(qtbot, launcher, "App.setLaunch({page: 'database', dev: true, screen: '1'})")
    preview = js(qtbot, launcher, "document.querySelector('#command-preview').textContent")
    assert preview.endswith("--project <project> --page database --screen 1 --dev")
    assert js_async(qtbot, launcher, "App.saveSettings()") is True
    assert launcher.backend.cfg["launch"] == {"page": "database", "dev": True, "screen": 1}

    pid = projects_repo.create_project("With options")
    launcher.backend.cfg["close_on_start"] = False
    js_async(qtbot, launcher, f"App.openProject('{pid}')")
    assert launcher.started[-1] == ["--project", pid, "--page", "database", "--screen", "1", "--dev"]


def test_settings_reject_invalid_launch_option(launcher, qtbot):
    js(qtbot, launcher, "App.show('settings')")
    js_async(qtbot, launcher, "App.setLaunch({screen: 'abc'})")
    assert js(qtbot, launcher, "document.querySelector('[data-launch=screen]').classList.contains('invalid')")
    assert js_async(qtbot, launcher, "App.saveSettings()") is False
    assert launcher.backend.cfg["launch"].get("screen") is None


def test_language_and_theme_apply_after_save(launcher, qtbot):
    js(qtbot, launcher, "App.show('settings')")
    js(qtbot, launcher, "document.querySelector('#set-language').value = 'ru';"
                        "document.querySelector('#set-theme [data-value=dark]').click()")
    assert js_async(qtbot, launcher, "App.saveSettings()") is True
    assert js(qtbot, launcher, "document.body.classList.contains('dark')")
    assert js(qtbot, launcher, "document.querySelector('[data-view=projects] span:last-child').textContent") == "Проекты"


def test_close_on_start_closes_window(launcher, qtbot):
    pid = projects_repo.create_project("Closer")
    launcher.backend.cfg["close_on_start"] = True
    js_async(qtbot, launcher, f"App.openProject('{pid}')")
    qtbot.waitUntil(lambda: not launcher.isVisible(), timeout=3000)
