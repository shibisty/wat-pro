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

from .paths import APP_DIR

CONFIG_PATH = os.path.join(APP_DIR, "launcher.json")


def _defaults_file():
    """launcher_defaults.json next to the packaged launcher (written by
    scripts/release.ps1: e.g. the update server URL for this release)."""
    import sys
    if getattr(sys, "frozen", False):
        return os.path.join(os.path.dirname(sys.executable), "launcher_defaults.json")
    return None

DEFAULTS = {
    "language": "",          # "" = follow the system / the program's language
    "theme": "system",       # light | dark | system
    "auto_update": True,
    "update_url": "",        # base URL of the update server (…/app/manifest.json under it)
    "close_on_start": True,
    "launch": {},            # launch option key -> value (only non-default ones)
    "window": {"width": 1100, "height": 760, "zoom": 1.0},
    # accessibility.py: applied to the launcher and passed to the program
    "accessibility": {},
    "first_run_done": False,  # the first start asks for accessibility/language/theme
    "tour_done": False,       # the launcher's short tour was shown
}


def defaults() -> dict:
    cfg = copy.deepcopy(DEFAULTS)
    path = _defaults_file()
    if path:
        try:
            with open(path, "r", encoding="utf-8-sig") as f:
                data = json.load(f)
            for key in ("update_url", "auto_update", "close_on_start", "theme", "language"):
                if key in data and isinstance(data[key], type(DEFAULTS[key])):
                    cfg[key] = data[key]
        except (OSError, ValueError):
            pass
    return cfg


def load(path=None) -> dict:
    cfg = defaults()
    try:
        with open(path or CONFIG_PATH, "r", encoding="utf-8-sig") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return cfg
    if not isinstance(data, dict):
        return cfg
    if not data.get("update_url"):
        data.pop("update_url", None)  # keep the release default unless the user set one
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
