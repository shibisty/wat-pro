"""The launcher's first start (accessibility, language, theme), its tour,
the Accessibility tab, and the options passed to the program."""

import pytest
from PyQt6.QtCore import Qt

pytestmark = pytest.mark.ui


@pytest.fixture
def fresh(tmp_path, monkeypatch, qapp):
    from launcher import config as lc, accessibility
    from launcher.controller import LauncherController
    monkeypatch.setattr(lc, "CONFIG_PATH", str(tmp_path / "launcher.json"))
    style = qapp.styleSheet()
    c = LauncherController(cfg=lc.load(), starter=lambda *a: None)
    c.cfg["language"] = "en"
    c.reload_translations()
    yield c
    accessibility.set_current({})
    qapp.setStyleSheet(style)


def test_first_start_asks_then_tours(fresh, qtbot, monkeypatch):
    from launcher.window import LauncherWindow
    from launcher.first_run import FirstRunDialog
    from launcher import config as lc
    asked = []

    def fake_exec(dlg):
        asked.append(1)
        dlg.language_combo.setCurrentIndex(dlg.language_combo.findData("ru"))
        dlg.form.checks["reduce_motion"].setChecked(True)
        dlg.form.checks["focus_highlight"].setChecked(True)
        return 1
    monkeypatch.setattr(FirstRunDialog, "exec", fake_exec)
    win = LauncherWindow(fresh)
    qtbot.addWidget(win)
    win.show()
    qtbot.waitUntil(lambda: bool(asked) and win._tour is not None, timeout=5000)
    saved = lc.load()
    assert saved["first_run_done"] and saved["language"] == "ru"
    assert saved["accessibility"]["reduce_motion"] and saved["accessibility"]["focus_highlight"]
    assert win.start_btn.text() == "Запустить"
    tour = win._tour
    assert tour.reduce_motion is True  # applied at once, no restart needed
    assert "QPushButton:focus" in win.styleSheet() + __import__("PyQt6.QtWidgets").QtWidgets.QApplication.instance().styleSheet()
    for _ in tour.steps:
        qtbot.keyClick(tour, Qt.Key.Key_Return)
    assert tour.finished and lc.load()["tour_done"]
    # passed on to the program like the launch options
    assert fresh.launch_args()[-2:] == ["--focus-highlight", "--reduce-motion"]


def test_scale_change_restarts_the_launcher(fresh, qtbot, monkeypatch):
    from launcher.window import LauncherWindow
    from launcher.first_run import FirstRunDialog
    restarted = []
    monkeypatch.setattr(LauncherWindow, "restart", lambda self: restarted.append(1))
    monkeypatch.setattr(FirstRunDialog, "exec", lambda dlg: (
        dlg.form.scale_combo.setCurrentIndex(dlg.form.scale_combo.findData(1.5)), 1)[-1])
    win = LauncherWindow(fresh)
    qtbot.addWidget(win)
    win.show()
    qtbot.waitUntil(lambda: bool(restarted), timeout=5000)
    assert win._tour is None and fresh.launch_args() == ["--ui-scale", "1.5"]


def test_tour_targets_and_settings_tab(fresh, qtbot, monkeypatch):
    from launcher.window import LauncherWindow
    from launcher.settings_dialog import SettingsDialog
    fresh.cfg["first_run_done"] = fresh.cfg["tour_done"] = True
    win = LauncherWindow(fresh)
    qtbot.addWidget(win)
    win.show()
    tour = win.start_tour()
    for i, step in enumerate(tour.steps):
        assert tour.index == i
        if step.target is not None:
            assert tour.target_rect() is not None, step.title
        tour.next()
    assert tour.finished
    dlg = SettingsDialog(fresh, win)
    qtbot.addWidget(dlg)
    assert fresh.t("a11y_title") in [dlg.tabs.tabText(i) for i in range(dlg.tabs.count())]
    dlg.a11y_form.checks["high_contrast"].setChecked(True)
    dlg.save()
    assert dlg.needs_restart and fresh.cfg["accessibility"]["high_contrast"]
    dlg2 = SettingsDialog(fresh, win)
    qtbot.addWidget(dlg2)
    dlg2.tour_btn.click()
    assert dlg2.wants_tour
