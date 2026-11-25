import json

from src.web import inspect_js


def test_read_js_only_accepts_known_storage_kinds():
    assert '"sessionStorage"' in inspect_js.build_storage_read_js("sessionStorage")
    evil = "x'); alert(1); ('"
    js = inspect_js.build_storage_read_js(evil)
    assert evil not in js
    assert '"localStorage"' in js


def test_write_js_embeds_ops_as_json():
    ops = [
        {"op": "set", "key": 'quote"key', "value": "line1\nline2 </script> 'single'"},
        {"op": "remove", "key": "old"},
        {"op": "clear"},
    ]
    js = inspect_js.build_storage_write_js("localStorage", ops)
    assert json.dumps(ops, ensure_ascii=False) in js
    assert js.strip().endswith(");")


def test_write_js_sanitizes_kind():
    js = inspect_js.build_storage_write_js("window.top", [{"op": "clear"}])
    assert "window.top" not in js
    assert '"localStorage"' in js


def test_legacy_constant_still_exported():
    assert inspect_js.LOCAL_STORAGE_JS == inspect_js.build_storage_read_js("localStorage")
