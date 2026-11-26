"""
Variable groups of a project (like Postman environments):

    projects/<project-id>/variables.json
    {
      "default_group": "<group-id>" | null,
      "groups": [
        {"id": "...", "name": "Staging",
         "variables": [{"key": "base_url", "value": "https://stage.example.com",
                        "enabled": true, "secret": false}, ...]},
        ...
      ]
    }

Which group a run uses (first that applies):
  1. --env <group name or id> on the command line (launcher option, scheduler);
  2. the scenario's own choice — scenario JSON "variable_group": <group-id>;
  3. the project's default group;
  4. none (no variables).
Disabled variables are ignored; "secret" only hides the value in the UI and
logs — it is stored like any other (the project folder is plain files).
"""

import copy
import json
import os
import uuid

from ..core.variables import is_valid_name
from . import projects_repo

FILE = "variables.json"


def _path(project_id: str) -> str:
    return os.path.join(projects_repo.project_dir(project_id), FILE)


def load(project_id: str) -> dict:
    try:
        with open(_path(project_id), "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    groups = []
    for g in data.get("groups") or []:
        if not isinstance(g, dict) or not g.get("id"):
            continue
        variables = []
        for v in g.get("variables") or []:
            if isinstance(v, dict) and v.get("key"):
                variables.append({"key": str(v["key"]), "value": "" if v.get("value") is None else str(v["value"]),
                                  "enabled": bool(v.get("enabled", True)), "secret": bool(v.get("secret", False))})
        groups.append({"id": str(g["id"]), "name": str(g.get("name") or g["id"]), "variables": variables})
    default = data.get("default_group")
    if default not in {g["id"] for g in groups}:
        default = None
    return {"default_group": default, "groups": groups}


def validate(data: dict) -> list:
    """Problems as (group_index, var_index_or_None, code): empty_group_name,
    duplicate_group_name, bad_name, duplicate_name."""
    problems = []
    seen_groups = set()
    for gi, g in enumerate(data.get("groups", [])):
        name = (g.get("name") or "").strip()
        if not name:
            problems.append((gi, None, "empty_group_name"))
        elif name.lower() in seen_groups:
            problems.append((gi, None, "duplicate_group_name"))
        seen_groups.add(name.lower())
        seen = set()
        for vi, v in enumerate(g.get("variables", [])):
            key = (v.get("key") or "").strip()
            if not key and not v.get("value"):
                continue  # an empty row: dropped on save
            if not is_valid_name(key):
                problems.append((gi, vi, "bad_name"))
            elif key in seen:
                problems.append((gi, vi, "duplicate_name"))
            seen.add(key)
    return problems


def save(project_id: str, data: dict):
    if projects_repo.get_project(project_id) is None:
        raise KeyError(project_id)
    problems = validate(data)
    if problems:
        raise ValueError(f"invalid variables: {problems}")
    clean = copy.deepcopy(data)
    for g in clean["groups"]:
        g["name"] = g["name"].strip()
        g["variables"] = [dict(v, key=v["key"].strip()) for v in g.get("variables", [])
                          if (v.get("key") or "").strip()]
    if clean.get("default_group") not in {g["id"] for g in clean["groups"]}:
        clean["default_group"] = None
    path = _path(project_id)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(clean, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)


def new_group(name: str, variables=None) -> dict:
    return {"id": uuid.uuid4().hex[:12], "name": name, "variables": list(variables or [])}


def find_group(data: dict, ref):
    """A group by id, or by name (case-insensitive) — for --env."""
    if not ref:
        return None
    for g in data["groups"]:
        if g["id"] == ref:
            return g
    for g in data["groups"]:
        if g["name"].lower() == str(ref).strip().lower():
            return g
    return None


def active_group(project_id: str, scenario: dict = None, env: str = None):
    """The group a run of this scenario uses (see the module docstring), or None."""
    if not project_id:
        return None
    data = load(project_id)
    for ref in (env, (scenario or {}).get("variable_group"), data["default_group"]):
        g = find_group(data, ref)
        if g is not None:
            return g
    return None


def values_of(group) -> dict:
    if not group:
        return {}
    return {v["key"]: v["value"] for v in group["variables"] if v.get("enabled", True)}


def secret_names(group) -> set:
    if not group:
        return set()
    return {v["key"] for v in group["variables"] if v.get("secret")}


def resolve(project_id: str, scenario: dict = None, env: str = None):
    """(group_or_None, {name: value}) for a run."""
    g = active_group(project_id, scenario, env)
    return g, values_of(g)
