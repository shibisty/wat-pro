"""
The launcher is a separate program: it must not import the program's code
(src/), and its copies of the program's lists must match the program.
"""

import ast
import json
import os
import pathlib
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
LAUNCHER = ROOT / "launcher"


def test_no_source_file_imports_src():
    for path in LAUNCHER.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            names = []
            if isinstance(node, ast.Import):
                names = [a.name for a in node.names]
            elif isinstance(node, ast.ImportFrom) and node.level == 0:
                names = [node.module or ""]
            for name in names:
                assert name != "src" and not name.startswith("src."), f"{path.name} imports {name}"


def test_running_the_launcher_loads_no_program_module(tmp_path):
    code = ("import sys\n"
            "from PyQt6.QtWebEngineWidgets import QWebEngineView\n"
            "from PyQt6.QtWidgets import QApplication\n"
            "app = QApplication(['launcher'])\n"
            "from launcher.window import LauncherWindow\n"
            "w = LauncherWindow()\n"
            "w.c.api(); w.c.versions(); w.c.update_status()\n"
            "bad = sorted(m for m in sys.modules if m == 'src' or m.startswith('src.'))\n"
            "print('SRC-MODULES', bad)\n")
    env = dict(os.environ, WATPRO_DATA_DIR=str(tmp_path))
    proc = subprocess.run([sys.executable, "-c", code], cwd=str(ROOT), env=env,
                          capture_output=True, text=True, timeout=120)
    line = next((ln for ln in proc.stdout.splitlines() if ln.startswith("SRC-MODULES")), None)
    assert line == "SRC-MODULES []", proc.stdout + proc.stderr


def test_language_list_matches_the_program():
    from launcher.i18n import LANGUAGES, RTL_LANGUAGES
    from src.core import i18n
    assert LANGUAGES == i18n.SUPPORTED_LANGUAGES and RTL_LANGUAGES == i18n.RTL_LANGUAGES


def test_launch_option_values_match_the_program():
    from launcher import launch_params
    from src.core import runtime_options as ro
    assert (launch_params.PAGES, launch_params.THEMES, launch_params.WINDOW_MODES) == \
           (ro.PAGES, ro.THEMES, ro.WINDOW_MODES)


def test_project_api_versions_match():
    """The program offers everything this launcher asks for."""
    from launcher.mcp_proxy import MCP_API
    from launcher.program_api import PROJECT_API
    from launcher.target import program_api_version
    from src.version import PROJECT_API as PROGRAM_API
    assert program_api_version() == PROGRAM_API
    assert PROJECT_API <= PROGRAM_API and MCP_API <= PROGRAM_API


def test_every_language_file_and_used_key():
    import re
    en = json.loads((LAUNCHER / "translations" / "en.json").read_text(encoding="utf-8"))
    code = "".join(p.read_text(encoding="utf-8") for p in LAUNCHER.glob("*.py"))
    used = set(re.findall(r'\bt\("([a-z][a-z0-9_]+)"\)', code)) | set(re.findall(r'_tr\("([a-z][a-z0-9_]+)"\)', code))
    missing = sorted(k for k in used if k not in en)
    assert missing == []
    from launcher.i18n import LANGUAGES
    assert {p.stem for p in (LAUNCHER / "translations").glob("*.json")} == set(LANGUAGES)


def test_launcher_resources_exist():
    from launcher import paths
    assert os.path.isfile(paths.ICON_PATH) and os.path.isfile(paths.CHEVRON_DOWN_ICON_PATH)


def test_real_program_answers_the_launcher(tmp_path, monkeypatch):
    """ProgramApi against the real program in a child process (a checkout:
    run.py with the program's python)."""
    from launcher.program_api import ProgramApi
    monkeypatch.setenv("WATPRO_DATA_DIR", str(tmp_path))
    api = ProgramApi(lang="en")
    created = api.create_project("--looks-like-an-option", "d")
    assert created["name"] == "--looks-like-an-option"
    assert [p["id"] for p in api.list_projects() if p["name"] == created["name"]] == [created["id"]]
    from launcher.program_api import ProgramApiError
    with pytest.raises(ProgramApiError) as e:
        api.get_project("missing")
    assert e.value.code == "not_found"
