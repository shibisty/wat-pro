import json
import os
import sys

from launcher import target


def test_dev_checkout_runs_run_py():
    argv = target.program_argv("--project", "P")
    assert argv[0] == target.dev_python() and argv[1].endswith("run.py") and argv[2:] == ["--project", "P"]


def test_env_override(monkeypatch):
    monkeypatch.setenv("WATPRO_APP_EXE", r"C:\x\wat_pro.exe")
    assert target.program_argv("--a") == [r"C:\x\wat_pro.exe", "--a"]


def test_installed_layout(tmp_path, monkeypatch):
    (tmp_path / "launcher").mkdir()
    (tmp_path / "app").mkdir()
    (tmp_path / "app" / "wat_pro.exe").write_text("")
    (tmp_path / "app" / "version.json").write_text(json.dumps({"version": "1.2.3"}))
    (tmp_path / "app" / "changelog.txt").write_text("v1.2.3 notes", encoding="utf-8")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "launcher" / "launcher.exe"))
    assert target.program_argv("--project", "P") == [str(tmp_path / "app" / "wat_pro.exe"), "--project", "P"]
    assert target.program_version() == "1.2.3"
    assert target.changelog_text() == "v1.2.3 notes"


def test_store_layout_same_folder(tmp_path, monkeypatch):
    (tmp_path / "WAT Pro.exe").write_text("")
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "launcher.exe"))
    assert target.program_argv() == [str(tmp_path / "WAT Pro.exe")]
    assert target.program_version() == "?"  # no version.json


def test_dev_python_prefers_program_venv(tmp_path, monkeypatch):
    monkeypatch.setattr(target, "ROOT_DIR", str(tmp_path))
    assert target.dev_python() == sys.executable
    py = tmp_path / "venv" / ("Scripts/python.exe" if sys.platform == "win32" else "bin/python")
    py.parent.mkdir(parents=True)
    py.write_text("")
    assert target.dev_python() == str(py)


def test_version_json_with_bom_and_api(tmp_path, monkeypatch):
    """release.ps1 / build_msix.ps1 write version.json with PowerShell (UTF-8 BOM)."""
    monkeypatch.setenv("WATPRO_APP_DIR", str(tmp_path))
    (tmp_path / "version.json").write_bytes('﻿{"version": "1.2.3", "project_api": 1}'.encode("utf-8"))
    assert target.program_version() == "1.2.3" and target.program_api_version() == 1
    (tmp_path / "version.json").write_text('{"version": "1.0.0"}', encoding="utf-8")
    assert target.program_api_version() == 0  # an install from before the project commands
