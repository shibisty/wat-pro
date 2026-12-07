"""Every literal key the code passes to t()/tr() exists in en.json.

A missing key shows up in the UI as the raw key name in every language, and
tools/i18n_merge.py works from en.json, so a key absent there never gets
translated."""

import glob
import json
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CALL = re.compile(r"""\b(?:t|tr|_t|translate)\(\s*["']([A-Za-z0-9_]+)["']\s*[),]""")
# Legacy window nobody imports any more (the program runs src/ui/shell.py).
SKIP = {os.path.join("src", "ui", "main_window.py"), os.path.join("src", "ui", "mixins", "theme_lang_mixin.py")}


def _used(dirs):
    keys = {}
    for d in dirs:
        for path in glob.glob(os.path.join(ROOT, d, "**", "*.py"), recursive=True):
            rel = os.path.relpath(path, ROOT)
            if rel in SKIP or f"{os.sep}venv{os.sep}" in path:
                continue
            with open(path, encoding="utf-8") as f:
                for key in CALL.findall(f.read()):
                    keys.setdefault(key, rel)
    return keys


def _en(*parts):
    with open(os.path.join(ROOT, *parts, "en.json"), encoding="utf-8") as f:
        return json.load(f)


def test_program_keys_exist():
    en = _en("src", "translations")
    missing = {k: f for k, f in _used(["src"]).items() if k not in en}
    assert not missing, missing


def test_launcher_keys_exist():
    en = _en("launcher", "translations")
    missing = {k: f for k, f in _used(["launcher"]).items() if k not in en}
    assert not missing, missing
