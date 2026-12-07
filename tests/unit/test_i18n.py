import json
import os

import pytest

from src.core import i18n
from src.core.config import TRANSLATIONS_DIR


def test_every_supported_language_has_a_file():
    for code in i18n.SUPPORTED_LANGUAGES:
        assert os.path.exists(os.path.join(TRANSLATIONS_DIR, f"{code}.json")), code


def test_every_language_has_http_and_js_locale():
    for code in i18n.SUPPORTED_LANGUAGES:
        assert code in i18n.ACCEPT_LANGUAGE_MAP, code
        assert code in i18n.NAVIGATOR_LOCALE_MAP, code


def test_rtl_languages_are_supported_ones():
    assert i18n.RTL_LANGUAGES <= set(i18n.SUPPORTED_LANGUAGES)


def test_missing_keys_fall_back_to_english(tmp_path, monkeypatch):
    (tmp_path / "en.json").write_text(json.dumps({"a": "A", "b": "B"}), encoding="utf-8")
    (tmp_path / "xx.json").write_text(json.dumps({"a": "Ä"}), encoding="utf-8")
    monkeypatch.setattr(i18n, "TRANSLATIONS_DIR", str(tmp_path))
    assert i18n.load_translations("xx") == {"a": "Ä", "b": "B"}
    assert i18n.load_translations("missing") == {"a": "A", "b": "B"}


def test_broken_translation_file_does_not_crash(tmp_path, monkeypatch):
    (tmp_path / "en.json").write_text(json.dumps({"a": "A"}), encoding="utf-8")
    (tmp_path / "xx.json").write_text("{broken", encoding="utf-8")
    monkeypatch.setattr(i18n, "TRANSLATIONS_DIR", str(tmp_path))
    assert i18n.load_translations("xx") == {"a": "A"}
