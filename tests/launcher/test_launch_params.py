import pytest

from launcher import launch_params as lp
from launcher import config as lc
from src.core import runtime_options as ro


def test_every_launcher_option_is_understood_by_the_program():
    """The launcher builds arguments, the program parses them: keep them in sync."""
    sample = {}
    for spec in lp.SPEC:
        if spec["kind"] == "bool":
            sample[spec["key"]] = True
        elif spec["kind"] == "int":
            sample[spec["key"]] = spec.get("min", 1)
        elif spec["kind"] == "choice":
            sample[spec["key"]] = spec["choices"][-1]
        else:
            sample[spec["key"]] = {"proxy_server": "127.0.0.1:8080", "chromium_flags": "--foo=1 --bar"}.get(spec["key"], "x")
    args = lp.build_args(sample)
    opts = ro.parse_args(args)
    try:
        assert opts.unknown == []
        for spec in lp.SPEC:
            got = getattr(opts, spec["key"])
            assert got == sample[spec["key"]], spec["key"]
    finally:
        ro.OPTIONS.__dict__.update(ro.RuntimeOptions().__dict__)


def test_empty_and_default_values_produce_no_args():
    assert lp.build_args({"page": "", "screen": "", "dev": False, "user_agent": "  "}) == []


def test_order_follows_spec_and_bools_are_flags():
    args = lp.build_args({"dev": True, "page": "editor", "screen": "2"})
    assert args == ["--page", "editor", "--screen", "2", "--dev"]


@pytest.mark.parametrize("key,value,error", [
    ("screen", "abc", "int"), ("screen", "99", "range"), ("remote_debugging_port", "80", "range"),
    ("page", "nope", "choice"), ("proxy_server", "has space:1", "format"),
    ("chromium_flags", "no-dashes", "format"),
])
def test_validation_errors(key, value, error):
    clean, errors = lp.normalize({key: value})
    assert errors == {key: error} and key not in clean


def test_unknown_keys_ignored():
    assert lp.normalize({"evil": "--x"}) == ({}, {})


def test_config_defaults_merge_and_roundtrip(tmp_path):
    path = tmp_path / "launcher.json"
    cfg = lc.load(path)
    assert cfg == lc.DEFAULTS and cfg is not lc.DEFAULTS
    cfg["theme"] = "dark"
    cfg["launch"] = {"page": "database"}
    cfg["window"]["zoom"] = 1.25
    lc.save(cfg, path)
    again = lc.load(path)
    assert again["theme"] == "dark" and again["launch"] == {"page": "database"}
    assert again["window"] == {"width": 1100, "height": 760, "zoom": 1.25}


def test_config_survives_garbage(tmp_path):
    path = tmp_path / "launcher.json"
    path.write_text('{"theme": 5, "launch": "x", "window": {"width": 900}, "junk": 1}', encoding="utf-8")
    cfg = lc.load(path)
    assert cfg["theme"] == "system" and cfg["launch"] == {} and cfg["window"]["width"] == 900
    path.write_text("not json", encoding="utf-8")
    assert lc.load(path) == lc.DEFAULTS
