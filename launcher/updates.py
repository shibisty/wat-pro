"""
Program updates, done by the launcher (the C updater only updates itself
and the launcher). No Qt here — window.py runs this in a background thread.

Server layout (tools/release.py): <update_url>/app/manifest.json +
manifest.json.sig + the build's files. Trust: the manifest's Ed25519
signature (same key as the C updater), then each file's SHA-256 from it.

Install = the same atomic swap as the C updater:
    download into <app>.new  (unchanged files are copied from <app>, not re-downloaded)
    <app> -> <app>.old, <app>.new -> <app>, remove <app>.old
If the first rename fails — on Windows that's what happens while the
program is running from <app> — nothing changes and the downloaded build
stays in <app>.new (marked complete) to be installed on the next try.
"""

import hashlib
import json
import os
import shutil
import urllib.error
import urllib.request
from urllib.parse import unquote

from .update_key import public_key_hex
from .version import STORE_BUILD

TIMEOUT = 20
COMPLETE_MARK = ".complete.json"


class UpdateError(Exception):
    """code: network | signature | hash | parse | busy | io"""

    def __init__(self, code, detail=""):
        super().__init__(f"{code}: {detail}" if detail else code)
        self.code = code
        self.detail = detail


# ---------------- versions ----------------
def version_tuple(v: str) -> tuple:
    parts = []
    for seg in str(v or "0").split("."):
        digits = "".join(ch for ch in seg if ch.isdigit())
        parts.append(int(digits) if digits else 0)
    while len(parts) > 1 and parts[-1] == 0:
        parts.pop()
    return tuple(parts)


def is_newer(remote: str, installed: str) -> bool:
    return version_tuple(remote) > version_tuple(installed)


# ---------------- configuration ----------------
def channel_url(cfg: dict) -> str:
    return (cfg.get("update_url") or "").strip().rstrip("/") + "/app"


def status(cfg: dict, app_dir=None) -> dict:
    """What the update area can do right now (before any network)."""
    if STORE_BUILD:
        return {"state": "store"}
    if not (cfg.get("update_url") or "").strip():
        return {"state": "not_configured"}
    if not public_key_hex():
        return {"state": "no_key"}
    if app_dir is None:
        return {"state": "dev"}
    return {"state": "idle"}


# ---------------- manifest ----------------
def _get(url: str) -> bytes:
    try:
        with urllib.request.urlopen(url, timeout=TIMEOUT) as r:
            return r.read()
    except (urllib.error.URLError, OSError, ValueError) as e:
        raise UpdateError("network", f"{url}: {e}")


def fetch_manifest(base_url: str, pubkey_hex: str) -> dict:
    data = _get(base_url + "/manifest.json")
    sig_text = _get(base_url + "/manifest.json.sig").decode("ascii", "replace").strip()
    try:
        from nacl.signing import VerifyKey
        from nacl.exceptions import BadSignatureError
    except ImportError:
        raise UpdateError("signature", "PyNaCl is not installed")
    try:
        VerifyKey(bytes.fromhex(pubkey_hex)).verify(data, bytes.fromhex(sig_text))
    except (BadSignatureError, ValueError) as e:
        raise UpdateError("signature", str(e) or "bad signature")
    try:
        manifest = json.loads(data.decode("utf-8"))
        version = str(manifest["version"])
        files = []
        for entry in manifest["files"]:
            files.append({"rel": relative_path(entry["file"], base_url), "sha256": entry["signature"].lower()})
    except (ValueError, KeyError, TypeError) as e:
        raise UpdateError("parse", str(e))
    return {"version": version, "notes": manifest.get("notes", ""), "files": files, "base_url": base_url}


def relative_path(file_url: str, base_url: str) -> str:
    prefix = base_url.rstrip("/") + "/"
    if not file_url.startswith(prefix):
        raise ValueError(f"file outside the channel: {file_url}")
    rel = unquote(file_url[len(prefix):])
    parts = rel.replace("\\", "/").split("/")
    if not rel or rel.startswith("/") or ":" in parts[0] or any(p in ("", ".", "..") for p in parts):
        raise ValueError(f"unsafe path: {file_url}")
    return "/".join(parts)


def check(cfg: dict, installed_version: str) -> dict:
    """Network check. Returns the manifest plus "available": bool."""
    m = fetch_manifest(channel_url(cfg), public_key_hex())
    m["available"] = is_newer(m["version"], installed_version)
    return m


# ---------------- download ----------------
def _sha256(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def staging_dir(app_dir: str) -> str:
    return app_dir.rstrip("\\/") + ".new"


def ready_version(app_dir: str):
    """Version of a fully downloaded build waiting in <app>.new, or None."""
    try:
        with open(os.path.join(staging_dir(app_dir), COMPLETE_MARK), "r", encoding="utf-8") as f:
            return json.load(f)["version"]
    except (OSError, ValueError, KeyError):
        return None


def download(manifest: dict, app_dir: str, progress=None, cancelled=None) -> str:
    """Builds <app>.new for the manifest. Files already present with the right
    hash — in <app>.new from an interrupted run, or unchanged in <app> — are
    not downloaded again. Returns the staging folder."""
    stage = staging_dir(app_dir)
    os.makedirs(stage, exist_ok=True)
    try:
        os.remove(os.path.join(stage, COMPLETE_MARK))
    except OSError:
        pass
    files = manifest["files"]
    wanted = set()
    for i, f in enumerate(files):
        if cancelled and cancelled():
            raise UpdateError("io", "cancelled")
        rel = f["rel"]
        wanted.add(rel)
        dst = os.path.join(stage, *rel.split("/"))
        os.makedirs(os.path.dirname(dst), exist_ok=True)
        if not (os.path.exists(dst) and _sha256(dst) == f["sha256"]):
            current = os.path.join(app_dir, *rel.split("/"))
            if os.path.exists(current) and _sha256(current) == f["sha256"]:
                shutil.copy2(current, dst)
            else:
                tmp = dst + ".part"
                with open(tmp, "wb") as out:
                    out.write(_get(manifest["base_url"] + "/" + _quote(rel)))
                if _sha256(tmp) != f["sha256"]:
                    os.remove(tmp)
                    raise UpdateError("hash", rel)
                os.replace(tmp, dst)
        if progress:
            progress(i + 1, len(files))
    # drop leftovers that the new build doesn't have
    for folder, _dirs, names in os.walk(stage, topdown=False):
        for name in names:
            rel = os.path.relpath(os.path.join(folder, name), stage).replace(os.sep, "/")
            if rel not in wanted:
                os.remove(os.path.join(folder, name))
        if folder != stage and not os.listdir(folder):
            os.rmdir(folder)
    with open(os.path.join(stage, COMPLETE_MARK), "w", encoding="utf-8") as fh:
        json.dump({"version": manifest["version"]}, fh)
    return stage


def _quote(rel: str) -> str:
    from urllib.parse import quote
    return quote(rel, safe="/")


# ---------------- install ----------------
def install(app_dir: str) -> str:
    """Swaps the complete <app>.new in. Returns the installed version.
    Raises UpdateError("busy") if <app> can't be moved (program running)."""
    version = ready_version(app_dir)
    if not version:
        raise UpdateError("io", "no complete download")
    app_dir = app_dir.rstrip("\\/")
    stage, old = staging_dir(app_dir), app_dir + ".old"
    shutil.rmtree(old, ignore_errors=True)
    had_app = os.path.isdir(app_dir)
    if had_app:
        try:
            os.rename(app_dir, old)
        except OSError as e:
            raise UpdateError("busy", str(e))
    try:
        os.rename(stage, app_dir)
    except OSError as e:
        if had_app:
            os.rename(old, app_dir)  # roll back
        raise UpdateError("io", str(e))
    try:
        os.remove(os.path.join(app_dir, COMPLETE_MARK))
    except OSError:
        pass
    shutil.rmtree(old, ignore_errors=True)
    return version
