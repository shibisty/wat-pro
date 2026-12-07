import json
import zipfile

import pytest

from src.data import projects_repo, scenarios_repo


def test_create_get_list(app_dir):
    pid = projects_repo.create_project("  Shop  ", "e2e tests")
    p = projects_repo.get_project(pid)
    assert (p["name"], p["description"]) == ("Shop", "e2e tests")
    assert p["created_at"] and p["last_opened_at"] is None
    assert [x["name"] for x in projects_repo.list_projects()] == ["Shop"]
    assert projects_repo.list_projects()[0]["scenario_count"] == 0


@pytest.mark.parametrize("bad", ["", "   ", None])
def test_empty_name_rejected(app_dir, bad):
    with pytest.raises(ValueError):
        projects_repo.create_project(bad)


def test_list_order_recent_first_then_by_name(app_dir):
    b = projects_repo.create_project("beta")
    projects_repo.create_project("Alpha")
    c = projects_repo.create_project("gamma")
    projects_repo.update_project(c, last_opened_at="2026-01-01 00:00:00")
    projects_repo.update_project(b, last_opened_at="2026-02-01 00:00:00")
    assert [p["name"] for p in projects_repo.list_projects()] == ["beta", "gamma", "Alpha"]


def test_update_and_touch(app_dir):
    pid = projects_repo.create_project("A")
    projects_repo.update_project(pid, name="B", description="d", custom={"x": 1})
    projects_repo.touch_opened(pid)
    p = projects_repo.get_project(pid)
    assert (p["name"], p["description"], p["custom"]) == ("B", "d", {"x": 1})
    assert p["last_opened_at"]
    with pytest.raises(ValueError):
        projects_repo.update_project(pid, name=" ")
    with pytest.raises(KeyError):
        projects_repo.update_project("missing", name="x")


def test_broken_or_foreign_folders_are_ignored(app_dir):
    projects_repo.create_project("Ok")
    (app_dir / "projects" / "junk").mkdir()
    (app_dir / "projects" / "broken").mkdir()
    (app_dir / "projects" / "broken" / "project.json").write_text("{nope", encoding="utf-8")
    assert [p["name"] for p in projects_repo.list_projects()] == ["Ok"]
    assert projects_repo.get_project("../etc") is None


def test_duplicate_copies_scenarios(project):
    scenarios_repo.create_scenario("Login", [{"js": "1"}])
    copy = projects_repo.duplicate_project(project, "Copy")
    p = projects_repo.get_project(copy)
    assert p["name"] == "Copy" and p["last_opened_at"] is None
    assert [x["scenario_count"] for x in projects_repo.list_projects() if x["id"] == copy] == [1]


def test_delete_moves_to_trash(app_dir):
    pid = projects_repo.create_project("Gone")
    dest = projects_repo.delete_project(pid)
    assert projects_repo.get_project(pid) is None
    assert (app_dir / "trash" / "projects").is_dir()
    assert json.loads(open(f"{dest}/project.json", encoding="utf-8").read())["name"] == "Gone"


def test_find_project_for_scenario(project):
    sid = scenarios_repo.create_scenario("S", [])
    projects_repo.create_project("Other")
    assert projects_repo.find_project_for_scenario(sid) == project
    assert projects_repo.find_project_for_scenario("nope") is None


def test_export_import_roundtrip_gets_new_id(project, tmp_path):
    scenarios_repo.create_scenario("Exported", [{"js": "x"}])
    archive = tmp_path / "p.watproj"
    projects_repo.export_project(project, archive)
    first = projects_repo.import_project(archive)
    second = projects_repo.import_project(archive)
    assert len({project, first, second}) == 3
    assert projects_repo.get_project(first)["name"] == "Test project"
    assert projects_repo.find_project_for_scenario  # sanity
    assert [p["scenario_count"] for p in projects_repo.list_projects() if p["id"] == first] == [1]


def test_import_rejects_non_projects_and_path_traversal(app_dir, tmp_path):
    not_project = tmp_path / "x.zip"
    with zipfile.ZipFile(not_project, "w") as zf:
        zf.writestr("readme.txt", "hi")
    with pytest.raises(ValueError):
        projects_repo.import_project(not_project)

    evil = tmp_path / "evil.zip"
    with zipfile.ZipFile(evil, "w") as zf:
        zf.writestr("project.json", "{}")
        zf.writestr("../../escaped.txt", "x")
    with pytest.raises(ValueError):
        projects_repo.import_project(evil)
    assert not (tmp_path.parent / "escaped.txt").exists()
    assert projects_repo.list_projects() == []
