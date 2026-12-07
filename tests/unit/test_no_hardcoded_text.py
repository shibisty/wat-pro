"""No Russian text hard-coded in the code: everything a user reads goes
through translations/*.json (t()/tr() in windows, core.i18n.text() elsewhere),
so every UI language gets it in its own language."""

import ast
import glob
import os
import re

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
CYRILLIC = re.compile("[Ѐ-ӿ]")
ALLOWED = {
    os.path.join("src", "core", "i18n.py"),          # language names in their own script
    os.path.join("launcher", "i18n.py"),
    os.path.join("src", "web", "randomizer_js.py"),  # sample data for form filling
    os.path.join("src", "ui", "main_window.py"),     # legacy window, not imported
    os.path.join("src", "ui", "mixins", "theme_lang_mixin.py"),
}


def _literals(path):
    tree = ast.parse(open(path, encoding="utf-8").read())
    docstrings = {id(n.value) for n in ast.walk(tree)
                  if isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant)}
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str) and id(node) not in docstrings:
            yield node.lineno, node.value


def test_no_cyrillic_literals():
    found = []
    for path in glob.glob(os.path.join(ROOT, "src", "**", "*.py"), recursive=True) + \
            glob.glob(os.path.join(ROOT, "launcher", "*.py")):
        rel = os.path.relpath(path, ROOT)
        if rel in ALLOWED:
            continue
        found += [f"{rel}:{line}: {text[:60]!r}" for line, text in _literals(path) if CYRILLIC.search(text)]
    assert not found, "\n".join(found)
