import pytest
from PyQt6.QtWidgets import QDockWidget

from .conftest import load_page, wait_inner_size

pytestmark = pytest.mark.ui


@pytest.fixture
def fs(editor, qtbot, http_server):
    load_page(qtbot, editor, f"{http_server}/index.html")
    yield editor
    if editor.is_browser_fullscreen():
        editor.exit_browser_fullscreen()


def visible_docks(editor):
    return [d for d in editor.inner_window.findChildren(QDockWidget) if d.isVisible()]


def test_f11_hides_everything_and_stretches_viewport(fs, shell, qtbot):
    editor = fs
    editor.toggle_browser_fullscreen()
    # nothing else is left on screen: the browser takes the whole window
    qtbot.waitUntil(lambda: shell.isFullScreen() and editor.web_view.size() == shell.size(), timeout=5000)
    assert not shell.menuBar().isVisible() and not shell.top_bar.isVisible() and not editor.nav_bar.isVisible()
    assert visible_docks(editor) == []
    assert editor.device_canvas.zoom() == 1.0
    wait_inner_size(qtbot, editor, shell.width(), shell.height())


def test_second_f11_restores_everything(fs, shell, qtbot):
    editor = fs
    editor.width_spin.setValue(1024)
    editor.height_spin.setValue(700)
    docks_before = {d.objectName() for d in visible_docks(editor)}
    editor.toggle_browser_fullscreen()
    qtbot.wait(200)
    editor.toggle_browser_fullscreen()
    qtbot.waitUntil(lambda: not shell.isFullScreen(), timeout=3000)
    assert editor.web_view.size().width() == 1024 and editor.web_view.size().height() == 700
    assert shell.menuBar().isVisible() and shell.top_bar.isVisible() and editor.nav_bar.isVisible()
    assert {d.objectName() for d in visible_docks(editor)} == docks_before
    wait_inner_size(qtbot, editor, 1024, 700)


def test_size_change_during_fullscreen_applies_on_exit(fs, qtbot):
    editor = fs
    editor.toggle_browser_fullscreen()
    qtbot.wait(200)
    fs_size = editor.web_view.size()
    editor.width_spin.setValue(800)
    assert editor.web_view.size() == fs_size  # not applied while in F11
    editor.toggle_browser_fullscreen()
    assert editor.web_view.size().width() == 800


def test_manual_zoom_is_restored(fs, qtbot):
    editor = fs
    editor._set_manual_zoom_from_text("50%")
    editor.toggle_browser_fullscreen()
    qtbot.wait(200)
    editor.toggle_browser_fullscreen()
    assert editor.zoom_auto is False and editor.device_canvas.zoom() == 0.5
    editor.on_zoom_activated(0)  # back to auto for other tests


def test_page_fullscreen_request_uses_same_mode(fs, qtbot):
    editor = fs

    class FakeRequest:
        def __init__(self, on):
            self._on, self.accepted = on, False

        def accept(self):
            self.accepted = True

        def toggleOn(self):
            return self._on

    req = FakeRequest(True)
    editor._on_page_fullscreen_requested(req)
    assert req.accepted and editor.is_browser_fullscreen()
    editor._on_page_fullscreen_requested(FakeRequest(False))
    assert not editor.is_browser_fullscreen()


def test_f11_shortcut_is_bound_to_browser_area(fs):
    sc = fs._fs_shortcut
    assert sc.key().toString() == "F11"
    assert sc.parent() is fs.device_canvas
