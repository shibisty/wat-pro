import pytest

from src.core import project_context
from src.data import projects_repo, migrations


@pytest.fixture
def app_dir(tmp_path, monkeypatch):
    """A private APP_DIR for one test: projects, trash and the legacy folder."""
    monkeypatch.setattr(projects_repo, "APP_DIR", str(tmp_path))
    monkeypatch.setattr(projects_repo, "PROJECTS_DIR", str(tmp_path / "projects"))
    monkeypatch.setattr(projects_repo, "TRASH_DIR", str(tmp_path / "trash" / "projects"))
    monkeypatch.setattr(migrations, "LEGACY_SCENARIOS_DIR", str(tmp_path / "scenarios"))
    monkeypatch.setattr(migrations, "PENDING_FILE", str(tmp_path / "pending_task_reregistration.json"))
    monkeypatch.setattr(project_context, "_current_id", None)
    return tmp_path


@pytest.fixture
def project(app_dir, monkeypatch):
    """A fresh project, set as the current one."""
    pid = projects_repo.create_project("Test project")
    monkeypatch.setattr(project_context, "_current_id", pid)
    return pid
