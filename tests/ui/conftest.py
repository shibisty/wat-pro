import pytest
from PyQt6.QtCore import QUrl

pytestmark = pytest.mark.ui


@pytest.fixture(scope="module")
def shell(qapp):
    """One AppShell per test module (building it takes ~1 s)."""
    from src.ui.shell import AppShell

    win = AppShell()
    win.resize(1600, 1000)
    win.show()
    yield win
    win.close()
    win.deleteLater()


@pytest.fixture
def editor(shell, qtbot):
    ed = shell.pages["scenario_editor"]
    qtbot.waitUntil(lambda: any(b.isVisible() for b in ed.tool_dock_manager._overlay_buttons), timeout=3000)
    return ed


def load_page(qtbot, editor, url, title="wat-test"):
    editor.web_view.load(QUrl(url))
    qtbot.waitUntil(lambda: editor.web_view.title() == title, timeout=20000)


def run_js(qtbot, editor, code):
    out = []
    editor.web_view.page().runJavaScript(code, lambda r: out.append(r))
    qtbot.waitUntil(lambda: bool(out), timeout=5000)
    return out[0]


def wait_inner_size(qtbot, editor, width, height, timeout=5000):
    """window.innerWidth/innerHeight follow a resize asynchronously in Chromium."""
    def check():
        return run_js(qtbot, editor, "[innerWidth, innerHeight]") == [width, height]
    qtbot.waitUntil(check, timeout=timeout)
