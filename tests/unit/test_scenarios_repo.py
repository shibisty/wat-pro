import json

import pytest

import pathlib

from src.data import scenarios_repo, projects_repo


@pytest.fixture
def folder(project):
    return pathlib.Path(projects_repo.scenarios_dir(project))


@pytest.fixture
def repo(project):
    return scenarios_repo


def test_create_and_get_with_defaults(repo):
    sid = repo.create_scenario("Login", [{"js": "1"}], url="example.com")
    data = repo.get_scenario(sid)
    assert data["name"] == "Login"
    assert data["url"] == "example.com"
    assert data["steps"] == [{"js": "1"}]
    assert (data["width"], data["height"]) == (1366, 768)
    assert data["zoom_auto"] is True
    assert data["created_at"] and data["updated_at"]


def test_get_fills_defaults_for_old_files(repo, folder):
    (folder / "old.json").write_text(json.dumps({"id": "old", "name": "Old"}), encoding="utf-8")
    data = repo.get_scenario("old")
    assert data["steps"] == [] and data["url"] == "" and data["zoom_percent"] == 100


def test_list_is_sorted_case_insensitive_and_skips_broken_files(repo, folder):
    repo.create_scenario("beta", [])
    repo.create_scenario("Alpha", [])
    (folder / "broken.json").write_text("{not json", encoding="utf-8")
    (folder / "notes.txt").write_text("ignored", encoding="utf-8")
    assert [s["name"] for s in repo.list_scenarios()] == ["Alpha", "beta"]


def test_update_keeps_id_and_created_at(repo):
    sid = repo.create_scenario("A", [])
    created = repo.get_scenario(sid)["created_at"]
    repo.update_scenario(sid, "A2", [{"js": "2"}], url="u", width=320, height=568)
    data = repo.get_scenario(sid)
    assert data["id"] == sid and data["created_at"] == created
    assert (data["name"], data["width"], data["height"]) == ("A2", 320, 568)


def test_upsert_by_name(repo):
    first = repo.upsert_scenario_by_name("Same", [])
    second = repo.upsert_scenario_by_name("Same", [{"js": "x"}])
    assert first == second
    assert repo.get_scenario_by_name("Same")["steps"] == [{"js": "x"}]
    assert len(repo.list_scenarios()) == 1


def test_unicode_is_stored_readably(repo, folder):
    sid = repo.create_scenario("Сценарий", [{"js": "alert('привет')"}])
    raw = (folder / f"{sid}.json").read_text(encoding="utf-8")
    assert "привет" in raw


def test_delete(repo):
    sid = repo.create_scenario("D", [])
    repo.delete_scenario(sid)
    assert repo.get_scenario(sid) is None
    repo.delete_scenario(sid)  # deleting twice is harmless
    assert repo.get_scenario_by_name("missing") is None


def test_scenarios_are_per_project(repo, monkeypatch):
    from src.core import project_context
    repo.create_scenario("In first", [])
    other = projects_repo.create_project("Other")
    monkeypatch.setattr(project_context, "_current_id", other)
    assert repo.list_scenarios() == []
    repo.create_scenario("In other", [])
    assert [s["name"] for s in repo.list_scenarios()] == ["In other"]


def test_no_current_project_is_an_error(app_dir):
    from src.core.project_context import NoProjectSelected
    with pytest.raises(NoProjectSelected):
        scenarios_repo.list_scenarios()
