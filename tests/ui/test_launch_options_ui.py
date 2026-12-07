"""The program applies the launcher's options on start (AppShell + show_with_options)."""

import pytest

from src.core.runtime_options import RuntimeOptions
from src.data import scenarios_repo, projects_repo

pytestmark = pytest.mark.ui


@pytest.fixture
def make_shell(qtbot):
    shells = []

    def make(**options):
        from src.ui.shell import AppShell
        shell = AppShell(options=RuntimeOptions(**options))
        qtbot.addWidget(shell)
        shells.append(shell)
        shell.show_with_options()
        return shell
    yield make
    for s in shells:
        s.close()


def test_page_theme_and_language_override_without_saving(make_shell):
    first = make_shell()
    saved_theme = first.settings.value("profile/theme")
    other = "dark" if saved_theme == "light" else "light"
    shell = make_shell(page="database", theme=other, lang="ru")
    assert shell.stack.currentWidget() is shell.pages["database"]
    assert shell.theme == other and shell.language == "ru"
    assert shell.settings.value("profile/theme") == saved_theme  # this run only


def test_scenario_last_opens_the_last_scenario(make_shell, qtbot):
    shell = make_shell()
    sid = scenarios_repo.create_scenario("Remember me", [{"js": "1"}])
    editor = shell.pages["scenario_editor"]
    editor._refresh_scenario_list()
    editor._load_scenario(sid)
    assert projects_repo.get_project(shell.project_id)["last_scenario_id"] == sid
    shell.close()

    again = make_shell(scenario="last")
    assert again.pages["scenario_editor"].current_scenario_id == sid


def test_unknown_scenario_is_logged(make_shell):
    shell = make_shell(scenario="does-not-exist")
    editor = shell.pages["scenario_editor"]
    assert editor.current_scenario_id != "does-not-exist"
    assert any("does-not-exist" in text for text, level in editor.log_entries if level == "error")


def test_browser_fullscreen_option(make_shell, qtbot):
    shell = make_shell(browser_fullscreen=True)
    editor = shell.pages["scenario_editor"]
    qtbot.waitUntil(editor.is_browser_fullscreen, timeout=3000)
    editor.exit_browser_fullscreen()


def test_window_maximized(make_shell):
    assert make_shell(window="maximized").isMaximized()
