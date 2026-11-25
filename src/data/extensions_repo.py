"""
Browser extensions (Manifest V3) belong to a project:

    projects/<project-id>/
        project.json            "extensions": [{id, name, version, source, webstore_id,
                                                default_enabled, added_at}, ...]
        extensions/<ext-id>/    the unpacked extension; its manifest always has a
                                "key", so the id is the same in every browser profile
        extension_data/
            project/<ext-id>/...             data shared by the project's scenarios
            scenarios/<scenario-id>/<ext-id>/...   data of one scenario

A scenario stores which extensions are on — "extensions": {ext-id: bool};
an extension missing there uses its project default — and where their data
lives — "extension_data": "scenario" (default) | "project" | "fresh".

Extension data = the parts of a Chromium profile that belong to one
extension (see DATA_LAYOUT); web/extension_session.py copies them into the
run's browser profile before the run and back after it.
"""

import base64
import json
import os
import shutil
import tempfile
import zipfile
from datetime import datetime, timezone

from ..core import crx
from . import projects_repo

DATA_MODES = ("scenario", "project", "fresh")
DEFAULT_DATA_MODE = "scenario"

# Profile sub-paths holding one extension's data; {id} is the extension id.
DATA_LAYOUT = (
    "Local Extension Settings/{id}",          # chrome.storage.local
    "Sync Extension Settings/{id}",           # chrome.storage.sync (kept locally)
    "Managed Extension Settings/{id}",
    "IndexedDB/chrome-extension_{id}_0.indexeddb.leveldb",
    "IndexedDB/chrome-extension_{id}_0.indexeddb.blob",
    "File System/chrome-extension_{id}_0",
)
SKIP_FILES = {"LOCK"}


class ExtensionError(ValueError):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M:%S")


def extensions_dir(project_id: str) -> str:
    return os.path.join(projects_repo.project_dir(project_id), "extensions")


def extension_path(project_id: str, ext_id: str) -> str:
    _check_id(ext_id)
    return os.path.join(extensions_dir(project_id), ext_id)


def data_root(project_id: str) -> str:
    return os.path.join(projects_repo.project_dir(project_id), "extension_data")


def _check_id(ext_id: str):
    if not ext_id or len(ext_id) != 32 or any(c not in "abcdefghijklmnop" for c in ext_id):
        raise ExtensionError(f"bad extension id: {ext_id!r}")


# ---------------- manifest ----------------

def read_manifest(folder: str) -> dict:
    path = os.path.join(folder, "manifest.json")
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            data = json.load(f)
    except OSError:
        raise ExtensionError("manifest.json not found")
    except ValueError as e:
        raise ExtensionError(f"manifest.json is not valid JSON: {e}")
    if not isinstance(data, dict):
        raise ExtensionError("manifest.json is not an object")
    return data


def localized(folder: str, manifest: dict, value: str) -> str:
    """Resolves "__MSG_name__" via _locales/<default_locale>/messages.json."""
    if not isinstance(value, str) or not (value.startswith("__MSG_") and value.endswith("__")):
        return value if isinstance(value, str) else ""
    key = value[6:-2].lower()
    locales = []
    if manifest.get("default_locale"):
        locales.append(manifest["default_locale"])
    locales += ["en", "en_US"]
    for loc in locales:
        path = os.path.join(folder, "_locales", loc, "messages.json")
        try:
            with open(path, "r", encoding="utf-8-sig") as f:
                messages = {k.lower(): v for k, v in json.load(f).items()}
        except (OSError, ValueError, AttributeError):
            continue
        msg = messages.get(key)
        if isinstance(msg, dict) and msg.get("message"):
            return msg["message"]
    return value


def icon_path(folder: str, manifest: dict = None):
    """The largest icon the extension declares (toolbar icon first)."""
    manifest = manifest or read_manifest(folder)
    candidates = []
    action = manifest.get("action") or {}
    for source in (action.get("default_icon"), manifest.get("icons")):
        if isinstance(source, str):
            candidates.append((0, source))
        elif isinstance(source, dict):
            for size, rel in source.items():
                try:
                    candidates.append((int(size), rel))
                except (TypeError, ValueError):
                    pass
        if candidates:
            break
    for _size, rel in sorted(candidates, reverse=True):
        full = os.path.normpath(os.path.join(folder, rel.lstrip("/")))
        if full.startswith(os.path.normpath(folder)) and os.path.isfile(full):
            return full
    return None


def _validate(folder: str) -> dict:
    manifest = read_manifest(folder)
    if manifest.get("manifest_version") != 3:
        raise ExtensionError(
            f"only Manifest V3 extensions are supported (this one is V{manifest.get('manifest_version', '?')})")
    if not manifest.get("name"):
        raise ExtensionError("manifest.json has no name")
    return manifest


def _find_root(folder: str) -> str:
    """The folder with manifest.json: the folder itself or its only subfolder."""
    if os.path.isfile(os.path.join(folder, "manifest.json")):
        return folder
    entries = [e for e in os.listdir(folder) if not e.startswith((".", "__MACOSX"))]
    if len(entries) == 1 and os.path.isdir(os.path.join(folder, entries[0])):
        return _find_root(os.path.join(folder, entries[0]))
    raise ExtensionError("manifest.json not found")


def _safe_extract(zip_bytes_or_path, dest: str):
    import io
    src = io.BytesIO(zip_bytes_or_path) if isinstance(zip_bytes_or_path, bytes) else zip_bytes_or_path
    try:
        with zipfile.ZipFile(src) as zf:
            root = os.path.realpath(dest)
            for member in zf.namelist():
                target = os.path.realpath(os.path.join(dest, member))
                if target != root and not target.startswith(root + os.sep):
                    raise ExtensionError(f"unsafe path in archive: {member}")
            zf.extractall(dest)
    except zipfile.BadZipFile:
        raise ExtensionError("the archive is damaged or is not a zip")


# ---------------- project list ----------------

def _project(project_id: str) -> dict:
    data = projects_repo.get_project(project_id)
    if data is None:
        raise KeyError(project_id)
    return data


def list_extensions(project_id: str) -> list:
    """Entries from project.json whose folder still exists, with name/version
    refreshed from the manifest and "path"/"icon" added."""
    items = []
    for entry in _project(project_id).get("extensions") or []:
        ext_id = entry.get("id")
        try:
            folder = extension_path(project_id, ext_id)
            manifest = read_manifest(folder)
        except ExtensionError:
            continue
        item = dict(entry)
        item.setdefault("default_enabled", True)
        item["name"] = localized(folder, manifest, manifest.get("name", "")) or item.get("name") or ext_id
        item["version"] = manifest.get("version", item.get("version", ""))
        item["description"] = localized(folder, manifest, manifest.get("description", ""))
        item["path"] = folder
        item["icon"] = icon_path(folder, manifest)
        item["has_popup"] = bool((manifest.get("action") or {}).get("default_popup"))
        items.append(item)
    return items


def get_extension(project_id: str, ext_id: str):
    for item in list_extensions(project_id):
        if item["id"] == ext_id:
            return item
    return None


def _save_entries(project_id: str, entries: list):
    projects_repo.update_project(project_id, extensions=entries)


def _install_folder(project_id: str, source_root: str, source: str, webstore_id=None,
                    public_key: bytes = None) -> dict:
    """Copies an unpacked extension into the project, adding a "key" so its
    id is stable. Re-adding the same extension updates it in place."""
    manifest = _validate(source_root)
    os.makedirs(extensions_dir(project_id), exist_ok=True)
    with tempfile.TemporaryDirectory(dir=extensions_dir(project_id), prefix=".add-") as tmp:
        staged = os.path.join(tmp, "ext")
        shutil.copytree(source_root, staged, ignore=shutil.ignore_patterns(".git", "_metadata"))
        if manifest.get("key"):
            ext_id = crx.extension_id_from_manifest_key(manifest["key"])
        else:
            der = public_key or crx.generate_key()
            manifest["key"] = base64.b64encode(der).decode("ascii")
            ext_id = crx.extension_id_from_key(der)
            with open(os.path.join(staged, "manifest.json"), "w", encoding="utf-8") as f:
                json.dump(manifest, f, ensure_ascii=False, indent=2)
        final = extension_path(project_id, ext_id)
        if os.path.isdir(final):
            old = os.path.join(tmp, "old")
            os.replace(final, old)
        os.replace(staged, final)

    entries = [e for e in (_project(project_id).get("extensions") or [])]
    existing = next((e for e in entries if e.get("id") == ext_id), None)
    name = localized(final, manifest, manifest.get("name", ""))
    if existing:
        existing.update({"name": name, "version": manifest.get("version", ""), "source": source,
                         "updated_at": _now()})
        if webstore_id:
            existing["webstore_id"] = webstore_id
    else:
        entries.append({
            "id": ext_id, "name": name, "version": manifest.get("version", ""),
            "source": source, "webstore_id": webstore_id, "default_enabled": True,
            "added_at": _now(),
        })
    _save_entries(project_id, entries)
    return get_extension(project_id, ext_id)


def add_from_folder(project_id: str, folder: str) -> dict:
    return _install_folder(project_id, _find_root(folder), "folder")


def add_from_zip(project_id: str, zip_path: str) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        _safe_extract(zip_path, tmp)
        return _install_folder(project_id, _find_root(tmp), "zip")


def add_from_crx_bytes(project_id: str, data: bytes, source: str = "crx", webstore_id=None) -> dict:
    try:
        zip_bytes, key, crx_id = crx.parse_crx(data)
    except crx.CrxError as e:
        raise ExtensionError(str(e))
    with tempfile.TemporaryDirectory() as tmp:
        _safe_extract(zip_bytes, tmp)
        return _install_folder(project_id, _find_root(tmp), source,
                               webstore_id=webstore_id, public_key=key)


def add_from_file(project_id: str, path: str) -> dict:
    """.crx or .zip (by content, not by extension)."""
    with open(path, "rb") as f:
        head = f.read(4)
    if head == crx.CRX_MAGIC:
        with open(path, "rb") as f:
            return add_from_crx_bytes(project_id, f.read())
    return add_from_zip(project_id, path)


def set_default_enabled(project_id: str, ext_id: str, enabled: bool):
    entries = _project(project_id).get("extensions") or []
    for e in entries:
        if e.get("id") == ext_id:
            e["default_enabled"] = bool(enabled)
            _save_entries(project_id, entries)
            return
    raise KeyError(ext_id)


def remove_extension(project_id: str, ext_id: str):
    """Removes the extension and everything it saved in this project."""
    entries = [e for e in (_project(project_id).get("extensions") or []) if e.get("id") != ext_id]
    _save_entries(project_id, entries)
    shutil.rmtree(extension_path(project_id, ext_id), ignore_errors=True)
    clear_data(project_id, ext_id=ext_id)


# ---------------- per scenario ----------------

def enabled_for_scenario(project_id: str, scenario: dict) -> list:
    """Extensions to load for a run of this scenario (list_extensions items)."""
    overrides = (scenario or {}).get("extensions") or {}
    return [e for e in list_extensions(project_id)
            if overrides.get(e["id"], e.get("default_enabled", True))]


def data_mode(scenario: dict) -> str:
    mode = (scenario or {}).get("extension_data") or DEFAULT_DATA_MODE
    return mode if mode in DATA_MODES else DEFAULT_DATA_MODE


def data_dir(project_id: str, scenario_id=None, mode: str = DEFAULT_DATA_MODE):
    """Where a run's extension data is kept; None for "fresh" runs."""
    if mode == "fresh":
        return None
    if mode == "scenario" and scenario_id:
        return os.path.join(data_root(project_id), "scenarios", scenario_id)
    return os.path.join(data_root(project_id), "project")


def _copy_tree(src: str, dst: str):
    if os.path.isdir(dst):
        shutil.rmtree(dst, ignore_errors=True)
    os.makedirs(dst, exist_ok=True)
    for folder, _dirs, files in os.walk(src):
        rel = os.path.relpath(folder, src)
        target = os.path.join(dst, rel) if rel != "." else dst
        os.makedirs(target, exist_ok=True)
        for f in files:
            if f in SKIP_FILES:
                continue
            try:
                shutil.copy2(os.path.join(folder, f), os.path.join(target, f))
            except OSError:
                pass  # a file the browser holds exclusively; the rest is still useful


def copy_data(src_root: str, dst_root: str, ext_ids) -> int:
    """Copies the extensions' parts (DATA_LAYOUT) between a stored data
    folder and a profile folder, either way. Returns how many were copied."""
    copied = 0
    for ext_id in ext_ids:
        _check_id(ext_id)
        for pattern in DATA_LAYOUT:
            rel = pattern.format(id=ext_id)
            src = os.path.join(src_root, *rel.split("/"))
            if os.path.isdir(src):
                _copy_tree(src, os.path.join(dst_root, *rel.split("/")))
                copied += 1
    return copied


def _scopes(project_id: str, scenario_id: str = None) -> list:
    root = data_root(project_id)
    if scenario_id:
        return [os.path.join(root, "scenarios", scenario_id)]
    scopes = [os.path.join(root, "project")]
    sc = os.path.join(root, "scenarios")
    if os.path.isdir(sc):
        scopes += [os.path.join(sc, s) for s in sorted(os.listdir(sc))]
    return scopes


def has_data(project_id: str, ext_id: str = None, scenario_id: str = None) -> bool:
    for scope in _scopes(project_id, scenario_id):
        if not os.path.isdir(scope):
            continue
        if ext_id is None:
            if any(files for _d, _s, files in os.walk(scope)):
                return True
            continue
        for pattern in DATA_LAYOUT:
            if os.path.isdir(os.path.join(scope, *pattern.format(id=ext_id).split("/"))):
                return True
    return False


def clear_data(project_id: str, ext_id: str = None, scenario_id: str = None):
    """Forget saved extension data: all of it, of one extension, of one
    scenario, or of one extension in one scenario."""
    scopes = _scopes(project_id, scenario_id)
    for scope in scopes:
        if not os.path.isdir(scope):
            continue
        if ext_id is None:
            shutil.rmtree(scope, ignore_errors=True)
            continue
        for pattern in DATA_LAYOUT:
            shutil.rmtree(os.path.join(scope, *pattern.format(id=ext_id).split("/")), ignore_errors=True)
