import pytest
from PyQt6.QtCore import QPoint
from PyQt6.QtWidgets import QTabBar

pytestmark = pytest.mark.ui

TOOLS = ("code", "tree", "storage", "cache")


def test_tools_are_four_tabified_docks(editor):
    iw = editor.inner_window
    code = editor.tool_docks["code"]
    assert {d.objectName() for d in iw.tabifiedDockWidgets(code)} == {"treeDock", "storageDock", "cacheDock"}
    assert not hasattr(editor, "html_dock"), "the old single Auxiliary Tools dock must be gone"


def test_grouped_docks_have_no_title_bar(editor):
    for key in TOOLS:
        bar = editor.tool_docks[key].titleBarWidget()
        assert type(bar).__name__ == "QWidget", key  # empty widget = no title row


def test_refresh_button_sits_in_the_tab_row_at_the_right(editor, qtbot):
    iw = editor.inner_window
    titles = {editor.tool_docks[k].windowTitle() for k in TOOLS}
    bars = [b for b in iw.findChildren(QTabBar) if b.isVisible()
            and any(b.tabText(i) in titles for i in range(b.count()))]
    assert len(bars) == 1
    bar = bars[0]
    btn = next(b for b in editor.tool_dock_manager._overlay_buttons if b.isVisible())
    bar_pos = bar.mapTo(iw, QPoint(0, 0))
    dock = editor.tool_docks["code"]
    dock_right = dock.mapTo(iw, QPoint(0, 0)).x() + dock.width()
    # vertically inside the tab row, horizontally at the right edge of the group
    assert bar_pos.y() <= btn.y() and btn.y() + btn.height() <= bar_pos.y() + bar.height()
    assert dock_right - 40 <= btn.x() + btn.width() <= dock_right
    # and it doesn't cover the last tab
    last_tab_right = bar_pos.x() + bar.tabRect(bar.count() - 1).right()
    assert last_tab_right < btn.x()


def test_refresh_button_triggers_refresh(editor, qtbot, monkeypatch):
    calls = []
    monkeypatch.setattr(editor, "_poll_html_source", lambda: calls.append("html"))
    monkeypatch.setattr(editor, "_poll_local_storage", lambda: calls.append("storage"))
    monkeypatch.setattr(editor, "_poll_cache_files", lambda: calls.append("cache"))
    btn = next(b for b in editor.tool_dock_manager._overlay_buttons if b.isVisible())
    btn.click()
    assert calls == ["html", "storage", "cache"]


def test_lone_or_floating_dock_gets_slim_title_and_back(editor, qtbot):
    cache = editor.tool_docks["cache"]
    cache.setFloating(True)
    qtbot.waitUntil(lambda: type(cache.titleBarWidget()).__name__ == "SlimDockTitleBar", timeout=2000)
    cache.setFloating(False)
    qtbot.waitUntil(lambda: type(cache.titleBarWidget()).__name__ == "QWidget", timeout=2000)
    # the slim bar it no longer uses must not stay drawn over the dock's content
    qtbot.wait(50)
    slim = editor.tool_dock_manager._slim_title[cache]
    assert not slim.isVisible()
    for key, dock in editor.tool_docks.items():
        for bar in (editor.tool_dock_manager._slim_title[dock], editor.tool_dock_manager._empty_title[dock]):
            if bar is not dock.titleBarWidget():
                assert bar.isHidden(), (key, type(bar).__name__)


def test_view_menu_lists_each_tool_and_fullscreen(shell, editor):
    texts = [a.text() for a in shell.view_menu.actions()]
    for key in TOOLS:
        assert editor.tool_docks[key].windowTitle() in texts
    assert any(t.endswith("\tF11") for t in texts)


def test_language_switch_retranslates_docks(shell, editor, qtbot):
    original = shell.language
    try:
        shell.on_language_menu_selected("ru" if original != "ru" else "en")
        expected = shell.t("tab_storage")
        assert editor.tool_docks["storage"].windowTitle() == expected
        assert shell.browser_fullscreen_action.text().startswith(shell.t("menu_browser_fullscreen"))
    finally:
        shell.on_language_menu_selected(original)


def test_theme_toggle_restyles_every_dock(shell, editor):
    before = shell.theme
    shell.toggle_theme()
    try:
        for dock in editor._all_docks():
            assert dock.styleSheet()  # floating docks don't inherit the shell's QSS
    finally:
        if shell.theme != before:
            shell.toggle_theme()


def test_layout_version_bumped_on_close(shell, editor):
    editor.save_splitter_state()
    assert shell.settings.value("window/dock_layout_version", type=int) == 3
    assert shell.settings.value("window/right_dock_width", type=int) > 0
