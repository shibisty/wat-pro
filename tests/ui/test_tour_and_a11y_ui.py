"""The editor's tour, icon-button names, focus frame."""

import pytest
from PyQt6.QtCore import Qt

pytestmark = pytest.mark.ui


def test_editor_tour_walks_every_step_and_is_remembered(shell, editor, qtbot):
    shell.settings.remove("tour/editor_done")
    steps = shell.tour_steps()
    tour = shell.start_tour()
    assert tour is shell.start_tour()  # only one at a time
    qtbot.waitUntil(lambda: tour.isVisible(), timeout=2000)
    seen = []
    for i, step in enumerate(steps):
        assert tour.index == i
        if step.target is not None:
            rect = tour.target_rect()
            assert rect is not None and rect.isValid(), step.title  # the control exists and is shown
            assert not rect.intersects(tour.bubble.geometry().adjusted(2, 2, -2, -2)), step.title
        seen.append(tour.title.text())
        qtbot.keyClick(tour, Qt.Key.Key_Right)
    assert seen[0] == shell.t("tour_editor_welcome_title") and tour.finished
    assert shell.settings.value("tour/editor_done", False, type=bool)
    assert shell._tour is None


def test_tour_back_and_escape(shell, editor, qtbot):
    tour = shell.start_tour()
    qtbot.keyClick(tour, Qt.Key.Key_Right)
    qtbot.keyClick(tour, Qt.Key.Key_Right)
    qtbot.keyClick(tour, Qt.Key.Key_Left)
    assert tour.index == 1 and tour.back_btn.isEnabled()
    qtbot.keyClick(tour, Qt.Key.Key_Escape)
    assert tour.finished and shell._tour is None


def test_help_menu_has_the_tour(shell):
    assert shell.tour_action.text() == shell.t("menu_tour")
    assert shell.help_menu.title() == shell.t("menu_help")


def test_icon_buttons_have_accessible_names(shell, editor, qtbot):
    from src.core.accessibility import name_icon_buttons
    name_icon_buttons(shell)
    assert editor.add_viewport_btn.accessibleName() == shell.t("tooltip_add_viewport_step")
    assert editor.reload_btn.accessibleName() == shell.t("tooltip_reload")
