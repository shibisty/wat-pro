"""The extension manager window, scenario settings and a run in the editor."""

import pathlib

import pytest
from PyQt6.QtCore import QThread, pyqtSignal

from src.core import crx, project_context
from src.data import extensions_repo, scenarios_repo
from src.widgets.dialogs import ScenarioDialog
from src.widgets.extensions_dialog import ExtensionsDialog

from .conftest import run_js

pytestmark = pytest.mark.ui

FIXTURE = pathlib.Path(__file__).resolve().parent.parent / "fixtures" / "extensions"


class _Text(str):
    def format(self, *args, **kwargs):
        return " ".join([str(self), *map(str, args), *map(str, kwargs.values())])


def tr(key):
    return _Text(key)


def _zip_bytes(folder):
    import io, os, zipfile
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for root, _d, files in os.walk(folder):
            for f in files:
                full = os.path.join(root, f)
                zf.write(full, os.path.relpath(full, folder))
    return buf.getvalue()


KEY = crx.generate_key()
STORE_ID = crx.extension_id_from_key(KEY)


class FakeDownload(QThread):
    done = pyqtSignal(bytes)
    failed = pyqtSignal(str)
    calls = []

    def __init__(self, ext_id, parent=None):
        super().__init__(parent)
        self.ext_id = ext_id
        FakeDownload.calls.append(ext_id)

    def run(self):
        if self.ext_id == STORE_ID:
            self.done.emit(crx.build_crx3(_zip_bytes(FIXTURE / "counter"), KEY))
        else:
            self.failed.emit("HTTP Error 204")


@pytest.fixture
def clean_project(shell):
    pid = shell.project_id
    for e in extensions_repo.list_extensions(pid):
        extensions_repo.remove_extension(pid, e["id"])
    yield pid
    for e in extensions_repo.list_extensions(pid):
        extensions_repo.remove_extension(pid, e["id"])


def test_manager_add_toggle_remove(shell, clean_project, qtbot, tmp_path):
    dlg = ExtensionsDialog(clean_project, tr, shell, downloader=FakeDownload)
    qtbot.addWidget(dlg)
    assert dlg.empty_label.isVisibleTo(dlg) and not dlg.remove_btn.isEnabled()
    changed = []
    dlg.changed.connect(lambda: changed.append(1))

    dlg.add_folder(str(FIXTURE / "v2"))
    assert "V3" in dlg.status_label.text() and dlg.list.count() == 0

    dlg.add_folder(str(FIXTURE / "counter"))
    assert dlg.list.count() == 1 and changed
    row = dlg.list.itemWidget(dlg.list.item(0))
    assert "WAT counter" in row.name_label.text()
    row.default_check.setChecked(False)
    ext_id = dlg.selected_id()
    assert extensions_repo.get_extension(clean_project, ext_id)["default_enabled"] is False
    assert not dlg.update_btn.isEnabled()  # not from the store

    dlg.add_from_store("https://example.com/nothing")
    assert "ext_store_bad_id" in dlg.status_label.text()
    dlg.add_from_store(f"https://chromewebstore.google.com/detail/x/{STORE_ID}")
    qtbot.waitUntil(lambda: dlg._download is None and dlg.list.count() == 2, timeout=10000)
    store_item = extensions_repo.get_extension(clean_project, STORE_ID)
    assert store_item["source"] == "webstore" and store_item["webstore_id"] == STORE_ID
    assert dlg.selected_id() == STORE_ID and dlg.update_btn.isEnabled()
    dlg.update_selected()
    qtbot.waitUntil(lambda: dlg._download is None, timeout=10000)
    assert dlg.status_label.text().startswith("ext_updated") and dlg.list.count() == 2

    dlg.add_from_store("p" * 32)
    qtbot.waitUntil(lambda: dlg._download is None, timeout=10000)
    assert "HTTP Error 204" in dlg.status_label.text()

    # data: nothing saved yet → button off; with data → on; forget → off
    assert not dlg.clear_btn.isEnabled()
    d = pathlib.Path(extensions_repo.data_dir(clean_project, None, "project")) / "Local Extension Settings" / STORE_ID
    d.mkdir(parents=True)
    (d / "x").write_text("1")
    dlg.refresh()
    assert dlg.clear_btn.isEnabled()
    dlg.clear_selected_data(confirm=False)
    assert not d.exists() and not dlg.clear_btn.isEnabled()

    dlg.remove_selected(confirm=False)
    assert dlg.list.count() == 1 and extensions_repo.get_extension(clean_project, STORE_ID) is None


def test_add_file_crx(shell, clean_project, qtbot, tmp_path):
    path = tmp_path / "x.crx"
    path.write_bytes(crx.build_crx3(_zip_bytes(FIXTURE / "counter"), KEY))
    dlg = ExtensionsDialog(clean_project, tr, shell)
    qtbot.addWidget(dlg)
    dlg.add_file(str(path))
    assert dlg.selected_id() == STORE_ID
    (tmp_path / "bad.zip").write_bytes(b"nope")
    dlg.add_file(str(tmp_path / "bad.zip"))
    assert dlg.status_label.text().startswith("ext_add_failed")


def test_scenario_dialog_extension_section(qtbot):
    exts = [{"id": "a" * 32, "name": "A", "version": "1", "default_enabled": True},
            {"id": "b" * 32, "name": "B", "version": "2", "default_enabled": False}]
    dlg = ScenarioDialog(name="s", tr=tr, extensions=exts, extension_map={"a" * 32: False},
                         extension_data="project")
    qtbot.addWidget(dlg)
    assert [c.isChecked() for c in dlg.extension_checks.values()] == [False, False]
    dlg.extension_checks["b" * 32].setChecked(True)
    data = dlg.get_data()
    assert data["extensions"] == {"a" * 32: False, "b" * 32: True}
    assert data["extension_data"] == "project"
    plain = ScenarioDialog(name="s", tr=tr)
    qtbot.addWidget(plain)
    assert "extensions" not in plain.get_data()


def test_editor_run_uses_extensions_popup_and_saves_data(shell, editor, clean_project, qtbot, http_server, monkeypatch):
    ext = extensions_repo.add_from_folder(clean_project, str(FIXTURE / "counter"))
    sid = scenarios_repo.create_scenario("ext ui", [
        {"js": "document.documentElement.dataset.watCounter", "expected": "", "collect": False,
         "wait_for_selector": "html[data-wat-counter]", "wait_timeout_ms": 10000},
    ], url=f"{http_server}/index.html", width=800, height=600)
    editor._refresh_scenario_list()
    editor._load_scenario(sid)

    def counter():
        value = run_js(qtbot, editor, "document.documentElement.dataset.watCounter || ''")
        return value if isinstance(value, str) and value.isdigit() else None

    def run_and_count():
        editor.play_scenario()
        session = editor._ext_session
        qtbot.waitUntil(lambda: session._done, timeout=20000)
        qtbot.waitUntil(lambda: counter() is not None, timeout=20000)
        qtbot.waitUntil(lambda: not editor._scenario_runner.running, timeout=20000)
        return counter()

    assert run_and_count() == "1"
    assert editor.extensions_btn.text() == "🧩1"
    editor._fill_extensions_menu()
    names = [a.text() for a in editor.extensions_menu.actions()]
    assert "WAT counter" in names
    popup = editor.open_extension_popup(ext["id"])
    assert popup is not None
    qtbot.waitUntil(lambda: popup.title() == "wat-popup", timeout=10000)
    out = []

    def popup_text():
        popup.page().runJavaScript("document.getElementById('v').textContent", out.append)
        return bool(out) and out[-1] == "count 1"
    qtbot.waitUntil(popup_text, timeout=10000)

    saved = pathlib.Path(extensions_repo.data_dir(clean_project, sid, "scenario"))
    qtbot.waitUntil(lambda: (saved / "Local Extension Settings" / ext["id"]).is_dir(), timeout=5000)
    assert run_and_count() == "2"
    assert editor._extension_popups == []  # closed with the old session

    # switched off for the scenario → nothing loads, no counter
    scenarios_repo.set_extension_settings(sid, {ext["id"]: False})
    editor.play_scenario()
    qtbot.waitUntil(lambda: editor._ext_session._done, timeout=20000)
    qtbot.waitUntil(lambda: not editor._scenario_runner.running, timeout=30000)
    assert not editor._ext_session.uses_extensions and editor.extensions_btn.text() == "🧩"
    scenarios_repo.delete_scenario(sid)
