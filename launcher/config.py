"""
Launcher settings: <APP_DIR>/launcher.json (the same per-user data folder
as the program, so projects and settings live together).

The launch options under "launch" are COMMON for all projects (decided in
the plan): the launcher turns them into command-line arguments for every
project it opens — see launch_params.py.
"""

import copy
import json
import os

from src.core.config import APP_DIR

CONFIG_PATH = os.path.join(APP_DIR, "launcher.json")

DEFAULTS = {
    "language": "",          # "" = follow the system / the program's language
    "theme": "system",       # light | dark | system
    "auto_update": True,
    "close_on_start": True,
    "launch": {},            # launch option key -> value (only non-default ones)
    "window": {"width": 1100, "height": 760, "zoom": 1.0},
}


def load(path=None) -> dict:
    cfg = copy.deepcopy(DEFAULTS)
    try:
        with open(path or CONFIG_PATH, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return cfg
    if not isinstance(data, dict):
        return cfg
    for key, default in DEFAULTS.items():
        if key not in data:
            continue
        if isinstance(default, dict):
            if isinstance(data[key], dict):
                cfg[key].update(data[key])
        elif isinstance(data[key], type(default)):
            cfg[key] = data[key]
    return cfg


def save(cfg: dict, path=None):
    path = str(path or CONFIG_PATH)
    os.makedirs(os.path.dirname(path), exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(cfg, f, ensure_ascii=False, indent=2)
    os.replace(tmp, path)
