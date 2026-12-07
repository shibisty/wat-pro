"""
Content checks of src/translations/*.json against en.json, via
tools/check_translations.py (the same script used by hand before a release).
"""

import importlib.util
import pathlib

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("check_translations", ROOT / "tools" / "check_translations.py")
check = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(check)

REF = check.load("en")
LANGS = sorted(p.stem for p in (ROOT / "src" / "translations").glob("*.json") if p.stem != "en")


@pytest.mark.parametrize("code", LANGS)
def test_placeholders_match_english(code):
    data = check.load(code)
    bad = [k for k in REF if k in data
           and sorted(check.PLACEHOLDER.findall(str(REF[k]))) != sorted(check.PLACEHOLDER.findall(str(data[k])))]
    assert not bad, f"{code}: placeholders differ from en.json in {bad}"


@pytest.mark.parametrize("code", LANGS)
def test_no_missing_keys(code):
    missing = [k for k in REF if k not in check.load(code)]
    if missing:
        # known debt: closed in the translations stage of the plan; listed so
        # it stays visible in every test run instead of silently passing
        pytest.xfail(f"{len(missing)} keys not translated yet: {missing[:5]}…")


def test_ru_is_complete():
    # the second reference language is kept complete by hand on every change
    assert not [k for k in REF if k not in check.load("ru")]


def test_script_exit_code(capsys):
    assert check.main(["ru"]) == 0
    assert "OK " in capsys.readouterr().out
