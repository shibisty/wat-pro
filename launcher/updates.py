"""
Update status shown on the launcher's home screen.

This module is the seam for the next stage (auto-update): checking
<server>/app/manifest.json + .sig, downloading and swapping app/. For now
it only reports why there is nothing to check yet, so the UI and its
wiring are final and the next stage only fills in check()/apply().
"""

from .version import STORE_BUILD


def status(cfg: dict) -> dict:
    if STORE_BUILD:
        return {"state": "store"}
    if not cfg.get("update_url"):
        return {"state": "not_configured"}
    return {"state": "idle"}
