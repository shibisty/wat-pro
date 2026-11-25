"""
The Ed25519 public key the launcher trusts for program update manifests
(the same key as the C updater's -DUPDATER_PUBLIC_KEY_HEX).

Release builds: scripts/release.ps1 writes launcher/_release_key.py
(PUBLIC_KEY_HEX = "...", git-ignored) before running PyInstaller, so the
key is baked into the packaged launcher without editing this file. Dev checkout: release_keys/release_public.key
(created by `python tools/release.py keygen --out release_keys`).
WATPRO_UPDATE_PUBKEY overrides both (tests, a local test server).
"""

import os

PUBLIC_KEY_HEX = ""
try:
    from ._release_key import PUBLIC_KEY_HEX  # noqa: F811
except ImportError:
    pass

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def public_key_hex() -> str:
    env = os.environ.get("WATPRO_UPDATE_PUBKEY", "").strip()
    if env:
        return env
    if PUBLIC_KEY_HEX:
        return PUBLIC_KEY_HEX
    try:
        with open(os.path.join(_ROOT, "release_keys", "release_public.key"), "r") as f:
            return f.read().strip()
    except OSError:
        return ""
