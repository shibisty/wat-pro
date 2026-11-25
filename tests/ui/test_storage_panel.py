import json

import pytest
from PyQt6.QtCore import Qt, QUrl

from .conftest import load_page, run_js

pytestmark = pytest.mark.ui


@pytest.fixture
def page(editor, qtbot, http_server):
    load_page(qtbot, editor, f"{http_server}/index.html")
    view = editor.storage_view
    if view.kind() != "localStorage":
        view.kind_combo.setCurrentIndex(0)
    editor._poll_local_storage()
    qtbot.waitUntil(lambda: {i["key"] for i in view._all_items} >= {"token", "json"}, timeout=5000)
    return view


def keys(view):
    return sorted(i["key"] for i in view._all_items)


def values(view):
    return {i["key"]: i["value"] for i in view._all_items}


def test_reads_items_and_shows_origin_in_search(page, http_server):
    assert keys(page) == ["json", "token"]
    assert http_server in page.search_edit.placeholderText()
    assert not page.origin_label.isVisible()


def test_set_roundtrips_awkward_strings(editor, page, qtbot):
    key, value = 'quo"te\'key', 'line1\nline2 </script> \\ "x" — юникод'
    editor._on_storage_changes("localStorage", [{"op": "set", "key": key, "value": value}])
    qtbot.waitUntil(lambda: key in values(page), timeout=5000)
    assert values(page)[key] == value
    assert json.loads(run_js(qtbot, editor, f"JSON.stringify(localStorage.getItem({json.dumps(key)}))")) == value


def test_long_or_multiline_values_are_not_inline_editable(editor, page, qtbot):
    editor._on_storage_changes("localStorage", [{"op": "set", "key": "multi", "value": "a\nb"}])
    qtbot.waitUntil(lambda: "multi" in values(page), timeout=5000)
    row = next(r for r in range(page.table.rowCount()) if page.table.item(r, 0).text() == "multi")
    assert not (page.table.item(row, 1).flags() & Qt.ItemFlag.ItemIsEditable)


def test_inline_value_edit_and_key_rename(page, qtbot):
    row = next(r for r in range(page.table.rowCount()) if page.table.item(r, 0).text() == "token")
    page.table.item(row, 1).setText("edited")
    qtbot.waitUntil(lambda: values(page).get("token") == "edited", timeout=5000)

    row = next(r for r in range(page.table.rowCount()) if page.table.item(r, 0).text() == "token")
    page.table.item(row, 0).setText("token2")
    qtbot.waitUntil(lambda: "token2" in values(page) and "token" not in values(page), timeout=5000)
    assert values(page)["token2"] == "edited"


def test_delete_selected_and_clear(editor, page, qtbot, monkeypatch):
    row = next(r for r in range(page.table.rowCount()) if page.table.item(r, 0).text() == "json")
    page.table.selectRow(row)
    page.delete_selected()
    qtbot.waitUntil(lambda: "json" not in values(page), timeout=5000)

    monkeypatch.setattr(page, "_confirm", lambda text: True)
    page.clear_all()
    qtbot.waitUntil(lambda: page._all_items == [], timeout=5000)


def test_session_storage(editor, page, qtbot):
    page.kind_combo.setCurrentIndex(1)
    qtbot.waitUntil(lambda: values(page) == {"s1": "v1"}, timeout=5000)
    page.kind_combo.setCurrentIndex(0)
    qtbot.waitUntil(lambda: "token" in values(page), timeout=5000)


def test_make_step_creates_runnable_setitem(editor, page, qtbot):
    before = len(editor.steps)
    editor._on_storage_make_step("sessionStorage", "k\"1", "v'1\n2")
    assert len(editor.steps) == before + 1
    step_js = editor.steps[-1]["js"]
    run_js(qtbot, editor, step_js + " 'done'")
    assert run_js(qtbot, editor, "sessionStorage.getItem('k\"1')") == "v'1\n2"
    editor.undo_steps()
    assert len(editor.steps) == before


def test_export_import_json(page, editor, qtbot, tmp_path, monkeypatch):
    out = tmp_path / "ls.json"
    monkeypatch.setattr("src.widgets.storage_view.QFileDialog.getSaveFileName", lambda *a, **k: (str(out), ""))
    page.export_json()
    assert json.loads(out.read_text(encoding="utf-8"))["token"] == "abc"

    src = tmp_path / "in.json"
    src.write_text(json.dumps({"imported": "yes", "obj": {"a": 1}}), encoding="utf-8")
    monkeypatch.setattr("src.widgets.storage_view.QFileDialog.getOpenFileName", lambda *a, **k: (str(src), ""))
    page.import_json()
    qtbot.waitUntil(lambda: values(page).get("imported") == "yes", timeout=5000)
    assert json.loads(values(page)["obj"]) == {"a": 1}


def test_blank_page_shows_friendly_message(editor, qtbot):
    editor.web_view.load(QUrl("about:blank"))
    qtbot.waitUntil(lambda: editor.web_view.url().toString() == "about:blank", timeout=5000)
    qtbot.wait(300)
    editor._poll_local_storage()
    view = editor.storage_view
    qtbot.waitUntil(lambda: view.origin_label.isVisible(), timeout=5000)
    assert view.origin_label.text() == editor.t("storage_no_origin")
