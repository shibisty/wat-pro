"""
Projects: a project is a folder that groups scenarios (and later its
extensions and variable groups), easy to copy or hand to someone else:

    <APP_DIR>/projects/<project-uuid>/
        project.json        id, name, description, created_at, updated_at, last_opened_at
        scenarios/<scenario-uuid>.json

Deleting moves the folder to <APP_DIR>/trash/projects/ instead of erasing
it. Export/import = a zip of the folder (.watproj).
"""

import json
import os
import shutil
import tempfile
import uuid
import zipfile
from datetime import datetime, timezone

from ..core.config import APP_DIR
from ..core.i18n import text as _t

PROJECTS_DIR = os.path.join(APP_DIR, "projects")
TRASH_DIR = os.path.join(APP_DIR, "trash", "projects")
PROJECT_FILE = "project.json"
EXPORT_EXT = ".watproj"


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def project_dir(project_id: str) -> str:
    return os.path.join(PROJECTS_DIR, project_id)


def scenarios_dir(project_id: str) -> str:
    return os.path.join(project_dir(project_id), "scenarios")


def _read(project_id: str):
    path = os.path.join(project_dir(project_id), PROJECT_FILE)
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    data["id"] = project_id  # the folder name is the source of truth
    data.setdefault("name", project_id)
    data.setdefault("description", "")
    return data


def _write(data: dict):
    os.makedirs(project_dir(data["id"]), exist_ok=True)
    data["updated_at"] = _now()
    path = os.path.join(project_dir(data["id"]), PROJECT_FILE)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)  # never leave a half-written project.json


def _scenario_count(project_id: str) -> int:
    folder = scenarios_dir(project_id)
    if not os.path.isdir(folder):
        return 0
    return sum(1 for f in os.listdir(folder) if f.endswith(".json"))


def ensure_ready():
    os.makedirs(PROJECTS_DIR, exist_ok=True)


def list_projects() -> list:
    """Most recently opened first, then by name."""
    ensure_ready()
    items = []
    for name in os.listdir(PROJECTS_DIR):
        data = _read(name)
        if data is None:
            continue
        data["scenario_count"] = _scenario_count(name)
        items.append(data)
    opened = sorted((p for p in items if p.get("last_opened_at")),
                    key=lambda p: p["last_opened_at"], reverse=True)
    never = sorted((p for p in items if not p.get("last_opened_at")), key=lambda p: p["name"].lower())
    return opened + never


def get_project(project_id: str):
    if not project_id or os.sep in project_id or "/" in project_id or project_id.startswith("."):
        return None
    return _read(project_id)


def create_project(name: str, description: str = "") -> str:
    name = (name or "").strip()
    if not name:
        raise ValueError(_t("error_project_name_empty"))
    project_id = str(uuid.uuid4())
    os.makedirs(scenarios_dir(project_id), exist_ok=True)
    _write({
        "id": project_id,
        "name": name,
        "description": description or "",
        "created_at": _now(),
        "last_opened_at": None,
    })
    return project_id


def update_project(project_id: str, **fields) -> dict:
    data = get_project(project_id)
    if data is None:
        raise KeyError(project_id)
    if "name" in fields:
        fields["name"] = (fields["name"] or "").strip()
        if not fields["name"]:
            raise ValueError(_t("error_project_name_empty"))
    fields.pop("id", None)
    data.update(fields)
    data.pop("scenario_count", None)
    _write(data)
    return data


def touch_opened(project_id: str):
    update_project(project_id, last_opened_at=_now())


def duplicate_project(project_id: str, new_name: str) -> str:
    if get_project(project_id) is None:
        raise KeyError(project_id)
    new_id = str(uuid.uuid4())
    shutil.copytree(project_dir(project_id), project_dir(new_id))
    data = _read(new_id)
    data.update({"name": (new_name or "").strip() or data["name"], "created_at": _now(), "last_opened_at": None})
    _write(data)
    return new_id


def delete_project(project_id: str) -> str:
    """Moves the project to the trash folder; returns where it went."""
    if get_project(project_id) is None:
        raise KeyError(project_id)
    os.makedirs(TRASH_DIR, exist_ok=True)
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    dest = os.path.join(TRASH_DIR, f"{project_id}-{stamp}")
    shutil.move(project_dir(project_id), dest)
    return dest


def find_project_for_scenario(scenario_id: str):
    """Which project holds this scenario (for scheduled tasks created before
    projects existed, whose command line has no --project)."""
    for p in list_projects():
        if os.path.exists(os.path.join(scenarios_dir(p["id"]), f"{scenario_id}.json")):
            return p["id"]
    return None


def export_project(project_id: str, zip_path: str):
    if get_project(project_id) is None:
        raise KeyError(project_id)
    root = project_dir(project_id)
    with zipfile.ZipFile(zip_path, "w", zipfile.ZIP_DEFLATED) as zf:
        for folder, _dirs, files in os.walk(root):
            for f in files:
                if f.endswith(".tmp"):
                    continue
                full = os.path.join(folder, f)
                zf.write(full, os.path.relpath(full, root))


def import_project(zip_path: str) -> str:
    """Imports a .watproj; always gets a NEW id, so importing the same file
    twice (or a copy of an existing project) never overwrites anything."""
    ensure_ready()
    # unpack next to (not inside) projects/, so a half-imported folder is never listed
    with tempfile.TemporaryDirectory(dir=APP_DIR) as tmp:
        with zipfile.ZipFile(zip_path) as zf:
            for member in zf.namelist():
                target = os.path.realpath(os.path.join(tmp, member))
                if not target.startswith(os.path.realpath(tmp) + os.sep):
                    raise ValueError(_t("project_import_unsafe_path", path=member))
            zf.extractall(tmp)
        meta_path = os.path.join(tmp, PROJECT_FILE)
        try:
            with open(meta_path, "r", encoding="utf-8") as f:
                meta = json.load(f)
        except (OSError, ValueError):
            raise ValueError(_t("project_import_not_project"))
        new_id = str(uuid.uuid4())
        os.makedirs(os.path.join(tmp, "scenarios"), exist_ok=True)
        shutil.copytree(tmp, project_dir(new_id))
    data = _read(new_id)
    data.update({"name": meta.get("name") or "Imported project", "last_opened_at": None})
    _write(data)
    return new_id
