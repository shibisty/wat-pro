import json
import os
import pathlib
import shutil
import zipfile

import pytest

from src.core import crx
from src.data import extensions_repo as repo
from src.data import projects_repo

FIXTURE = pathlib.Path(__file__).resolve().parent.parent / "fixtures" / "extensions"


def test_add_from_folder_adds_key_and_lists(project, tmp_path):
    item = repo.add_from_folder(project, str(FIXTURE / "counter"))
    folder = pathlib.Path(repo.extension_path(project, item["id"]))
    manifest = json.loads((folder / "manifest.json").read_text(encoding="utf-8"))
    assert crx.extension_id_from_manifest_key(manifest["key"]) == item["id"]
    assert (item["name"], item["version"], item["source"]) == ("WAT counter", "1.2.0", "folder")
    assert item["default_enabled"] is True and item["has_popup"] is True
    assert item["icon"].endswith("icon48.png")
    # the source folder is untouched
    assert "key" not in json.loads((FIXTURE / "counter" / "manifest.json").read_text())
    assert [e["id"] for e in repo.list_extensions(project)] == [item["id"]]


def test_readding_same_folder_with_key_updates_in_place(project, tmp_path):
    src = tmp_path / "ext"
    shutil.copytree(FIXTURE / "counter", src)
    first = repo.add_from_folder(project, str(src))
    m = json.loads((pathlib.Path(first["path"]) / "manifest.json").read_text())
    m["version"] = "2.0"
    (src / "manifest.json").write_text(json.dumps(m))
    repo.set_default_enabled(project, first["id"], False)
    second = repo.add_from_folder(project, str(src))
    assert second["id"] == first["id"] and second["version"] == "2.0"
    assert second["default_enabled"] is False  # user choice kept
    assert len(repo.list_extensions(project)) == 1


def test_mv2_and_broken_rejected(project, tmp_path):
    with pytest.raises(repo.ExtensionError, match="V3"):
        repo.add_from_folder(project, str(FIXTURE / "v2"))
    (tmp_path / "bad").mkdir()
    (tmp_path / "bad" / "manifest.json").write_text("{nope")
    with pytest.raises(repo.ExtensionError):
        repo.add_from_folder(project, str(tmp_path / "bad"))
    with pytest.raises(repo.ExtensionError):
        repo.add_from_folder(project, str(tmp_path))
    assert repo.list_extensions(project) == []


def _zip_dir(folder, zip_path, prefix=""):
    with zipfile.ZipFile(zip_path, "w") as zf:
        for root, _d, files in os.walk(folder):
            for f in files:
                full = os.path.join(root, f)
                zf.write(full, prefix + os.path.relpath(full, folder))


def test_add_from_zip_with_subfolder(project, tmp_path):
    z = tmp_path / "e.zip"
    _zip_dir(FIXTURE / "counter", z, prefix="counter-1.2/")
    item = repo.add_from_file(project, str(z))
    assert item["source"] == "zip" and item["name"] == "WAT counter"


def test_zip_slip_rejected(project, tmp_path):
    z = tmp_path / "evil.zip"
    with zipfile.ZipFile(z, "w") as zf:
        zf.writestr("../evil.txt", "x")
    with pytest.raises(repo.ExtensionError, match="unsafe"):
        repo.add_from_file(project, str(z))


def test_add_from_crx_keeps_store_id(project, tmp_path):
    z = tmp_path / "e.zip"
    _zip_dir(FIXTURE / "counter", z)
    key = crx.generate_key()
    blob = crx.build_crx3(z.read_bytes(), key)
    (tmp_path / "e.crx").write_bytes(blob)
    item = repo.add_from_file(project, str(tmp_path / "e.crx"))
    assert item["id"] == crx.extension_id_from_key(key) and item["source"] == "crx"
    item2 = repo.add_from_crx_bytes(project, blob, source="webstore", webstore_id=item["id"])
    assert item2["webstore_id"] == item["id"] and len(repo.list_extensions(project)) == 1


def test_scenario_enable_map_and_modes(project):
    a = repo.add_from_folder(project, str(FIXTURE / "counter"))
    assert [e["id"] for e in repo.enabled_for_scenario(project, {})] == [a["id"]]
    assert repo.enabled_for_scenario(project, {"extensions": {a["id"]: False}}) == []
    repo.set_default_enabled(project, a["id"], False)
    assert repo.enabled_for_scenario(project, {}) == []
    assert len(repo.enabled_for_scenario(project, {"extensions": {a["id"]: True}})) == 1
    assert repo.data_mode({}) == "scenario" and repo.data_mode({"extension_data": "x"}) == "scenario"
    assert repo.data_dir(project, "s1", "fresh") is None
    assert repo.data_dir(project, "s1", "scenario").endswith(os.path.join("scenarios", "s1"))
    assert repo.data_dir(project, "s1", "project").endswith(os.path.join("extension_data", "project"))


def test_copy_has_clear_data(project, tmp_path):
    a = repo.add_from_folder(project, str(FIXTURE / "counter"))
    profile = tmp_path / "profile"
    store = profile / "Local Extension Settings" / a["id"]
    store.mkdir(parents=True)
    (store / "000003.log").write_text("data")
    (store / "LOCK").write_text("")
    (profile / "Local Extension Settings" / ("b" * 32)).mkdir()  # someone else's
    dest = repo.data_dir(project, "s1", "scenario")
    assert repo.copy_data(str(profile), dest, [a["id"]]) == 1
    saved = pathlib.Path(dest) / "Local Extension Settings" / a["id"]
    assert (saved / "000003.log").read_text() == "data" and not (saved / "LOCK").exists()
    assert not (pathlib.Path(dest) / "Local Extension Settings" / ("b" * 32)).exists()
    assert repo.has_data(project) and repo.has_data(project, a["id"]) and repo.has_data(project, a["id"], "s1")
    assert not repo.has_data(project, a["id"], "s2")
    repo.clear_data(project, a["id"], "s1")
    assert not repo.has_data(project, a["id"])
    with pytest.raises(repo.ExtensionError):
        repo.copy_data(str(profile), dest, ["../../x"])


def test_remove_extension_drops_folder_and_data(project, tmp_path):
    a = repo.add_from_folder(project, str(FIXTURE / "counter"))
    d = pathlib.Path(repo.data_dir(project, None, "project")) / "Local Extension Settings" / a["id"]
    d.mkdir(parents=True)
    (d / "x").write_text("1")
    repo.remove_extension(project, a["id"])
    assert repo.list_extensions(project) == [] and not os.path.exists(a["path"]) and not d.exists()
    assert projects_repo.get_project(project)["extensions"] == []


def test_entry_without_folder_is_hidden(project):
    projects_repo.update_project(project, extensions=[{"id": "a" * 32, "name": "ghost"}])
    assert repo.list_extensions(project) == []
