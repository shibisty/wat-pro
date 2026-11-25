import json
import os

import pytest

from launcher import updates
from launcher.updates import UpdateError


@pytest.mark.parametrize("a,b,newer", [
    ("0.2.0", "0.1.9", True), ("0.10.0", "0.9.0", True), ("1.0", "1.0.0", False),
    ("0.1.0", "0.1.0", False), ("0.1.0", "0.2.0", False), ("1.0.1-beta", "1.0.0", True),
])
def test_version_compare(a, b, newer):
    assert updates.is_newer(a, b) is newer


@pytest.mark.parametrize("url", [
    "http://h/other/x.dll", "http://h/app/../evil.dll", "http://h/app/%2e%2e/evil.dll",
    "http://h/app/C:/evil.dll", "http://h/app/", "http://h/app/a//b",
])
def test_unsafe_paths_rejected(url):
    with pytest.raises(ValueError):
        updates.relative_path(url, "http://h/app")


def test_relative_path_decodes():
    assert updates.relative_path("http://h/app/WAT%20Pro.exe", "http://h/app") == "WAT Pro.exe"
    assert updates.relative_path("http://h/app/_internal/a.pyd", "http://h/app/") == "_internal/a.pyd"


def test_status_states(monkeypatch, tmp_path):
    monkeypatch.delenv("WATPRO_UPDATE_PUBKEY", raising=False)
    monkeypatch.setattr(updates, "public_key_hex", lambda: "")
    assert updates.status({}, None)["state"] == "not_configured"
    assert updates.status({"update_url": "http://x"}, None)["state"] == "no_key"
    monkeypatch.setattr(updates, "public_key_hex", lambda: "ab" * 32)
    assert updates.status({"update_url": "http://x"}, None)["state"] == "dev"
    assert updates.status({"update_url": "http://x"}, str(tmp_path))["state"] == "idle"
    monkeypatch.setattr(updates, "STORE_BUILD", True)
    assert updates.status({"update_url": "http://x"}, str(tmp_path))["state"] == "store"


def test_check_download_install_reuses_unchanged_files(update_server, installed_app, monkeypatch):
    update_server.publish("0.2.0", {"wat_pro.exe": b"new exe", "same.dll": b"unchanged",
                                    "web/home page.html": b"<p>"}, notes="Fixes")
    cfg = {"update_url": update_server.url}
    m = updates.check(cfg, "0.1.0")
    assert m["available"] and m["version"] == "0.2.0" and m["notes"] == "Fixes"

    fetched = []
    real_get = updates._get
    monkeypatch.setattr(updates, "_get", lambda url: fetched.append(url) or real_get(url))
    progress = []
    updates.download(m, str(installed_app), progress=lambda d, t: progress.append((d, t)))
    assert not any(u.endswith("/same.dll") for u in fetched)  # copied from the installed app
    assert progress[-1] == (len(m["files"]), len(m["files"]))
    assert updates.ready_version(str(installed_app)) == "0.2.0"

    assert updates.install(str(installed_app)) == "0.2.0"
    assert (installed_app / "wat_pro.exe").read_bytes() == b"new exe"
    assert (installed_app / "web" / "home page.html").exists()
    assert not (installed_app / "removed_in_new.dll").exists()
    assert json.loads((installed_app / "version.json").read_text())["version"] == "0.2.0"
    assert not os.path.exists(str(installed_app) + ".new") and not os.path.exists(str(installed_app) + ".old")
    assert not (installed_app / updates.COMPLETE_MARK).exists()


def test_bad_signature(update_server, installed_app, monkeypatch):
    update_server.publish("0.2.0", {"a": b"1"})
    (update_server.root / "app" / "manifest.json.sig").write_text("00" * 64)
    with pytest.raises(UpdateError) as e:
        updates.check({"update_url": update_server.url}, "0.1.0")
    assert e.value.code == "signature"


def test_manifest_signed_by_another_key(update_server, installed_app, monkeypatch, tmp_path):
    update_server.publish("0.2.0", {"a": b"1"})
    from importlib import import_module
    other = import_module("nacl.signing").SigningKey.generate()
    monkeypatch.setenv("WATPRO_UPDATE_PUBKEY", bytes(other.verify_key).hex())
    with pytest.raises(UpdateError) as e:
        updates.check({"update_url": update_server.url}, "0.1.0")
    assert e.value.code == "signature"


def test_damaged_file_stops_download_and_keeps_app(update_server, installed_app):
    box = update_server.publish("0.2.0", {"wat_pro.exe": b"new exe"})
    m = updates.check({"update_url": update_server.url}, "0.1.0")
    (box / "wat_pro.exe").write_bytes(b"tampered")
    with pytest.raises(UpdateError) as e:
        updates.download(m, str(installed_app))
    assert e.value.code == "hash"
    assert updates.ready_version(str(installed_app)) is None
    assert (installed_app / "wat_pro.exe").read_bytes() == b"old exe"


def test_no_server(installed_app, monkeypatch):
    monkeypatch.setenv("WATPRO_UPDATE_PUBKEY", "ab" * 32)
    with pytest.raises(UpdateError) as e:
        updates.check({"update_url": "http://127.0.0.1:9"}, "0.1.0")
    assert e.value.code == "network"


def test_busy_folder_keeps_download_for_later(update_server, installed_app, monkeypatch):
    update_server.publish("0.2.0", {"wat_pro.exe": b"new exe"})
    m = updates.check({"update_url": update_server.url}, "0.1.0")
    updates.download(m, str(installed_app))
    real_rename = os.rename

    def locked(src, dst):  # Windows: a folder with a running exe can't be renamed
        if src == str(installed_app):
            raise PermissionError("in use")
        return real_rename(src, dst)
    monkeypatch.setattr(updates.os, "rename", locked)
    with pytest.raises(UpdateError) as e:
        updates.install(str(installed_app))
    assert e.value.code == "busy"
    assert (installed_app / "wat_pro.exe").read_bytes() == b"old exe"
    assert updates.ready_version(str(installed_app)) == "0.2.0"  # still waiting
    monkeypatch.setattr(updates.os, "rename", real_rename)
    assert updates.install(str(installed_app)) == "0.2.0"


def test_failed_second_rename_rolls_back(update_server, installed_app, monkeypatch):
    update_server.publish("0.2.0", {"wat_pro.exe": b"new exe"})
    updates.download(updates.check({"update_url": update_server.url}, "0.1.0"), str(installed_app))
    real_rename = os.rename

    def fail_second(src, dst):
        if src.endswith(".new"):
            raise OSError("disk full")
        return real_rename(src, dst)
    monkeypatch.setattr(updates.os, "rename", fail_second)
    with pytest.raises(UpdateError):
        updates.install(str(installed_app))
    assert (installed_app / "wat_pro.exe").read_bytes() == b"old exe"


def test_interrupted_download_resumes(update_server, installed_app, monkeypatch):
    update_server.publish("0.2.0", {"a.bin": b"A", "b.bin": b"B"})
    m = updates.check({"update_url": update_server.url}, "0.1.0")
    with pytest.raises(UpdateError):
        updates.download(m, str(installed_app), progress=lambda d, t: (_ for _ in ()).throw(UpdateError("io", "x")) if d == 2 else None)
    fetched = []
    real_get = updates._get
    monkeypatch.setattr(updates, "_get", lambda url: fetched.append(url) or real_get(url))
    updates.download(m, str(installed_app))
    assert not any(u.endswith("/a.bin") for u in fetched)  # already in app.new with the right hash
