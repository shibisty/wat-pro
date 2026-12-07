import json
import sys

import pytest

from .conftest import release_tool


def test_keygen_writes_libsodium_compatible_files(tmp_path):
    pub = release_tool.keygen(str(tmp_path))
    secret = bytes.fromhex((tmp_path / "release_private.key").read_text().strip())
    assert len(secret) == 64 and secret[32:].hex() == pub  # libsodium: seed + public key
    assert (tmp_path / "release_public.key").read_text().strip() == pub
    assert release_tool.public_key_hex(str(tmp_path / "release_private.key")) == pub


def test_channel_manifest_signature_and_verify(tmp_path):
    keys = tmp_path / "keys"
    pub = release_tool.keygen(str(keys))
    box = tmp_path / "box"
    (box / "_internal").mkdir(parents=True)
    (box / "WAT Pro.exe").write_bytes(b"exe")
    (box / "_internal" / "q.pyd").write_bytes(b"pyd")
    (box / ".hidden").write_text("skip me")
    (box / "manifest.json").write_text("old, must not be hashed into itself")
    m = release_tool.write_channel(str(box), "http://h/app/", "1.2.3", str(keys / "release_private.key"), "notes")
    assert m["version"] == "1.2.3" and m["notes"] == "notes"
    assert [f["file"] for f in m["files"]] == ["http://h/app/WAT%20Pro.exe", "http://h/app/_internal/q.pyd"]
    assert len((box / "manifest.json.sig").read_text().strip()) == 128  # hex, as the C updater expects
    assert release_tool.verify_channel(str(box), pub)["version"] == "1.2.3"

    (box / "_internal" / "q.pyd").write_bytes(b"tampered")
    with pytest.raises(ValueError):
        release_tool.verify_channel(str(box), pub)


def test_verify_rejects_edited_manifest(tmp_path):
    keys = tmp_path / "keys"
    pub = release_tool.keygen(str(keys))
    box = tmp_path / "box"
    box.mkdir()
    (box / "a").write_bytes(b"1")
    release_tool.write_channel(str(box), "http://h/app", "1.0", str(keys / "release_private.key"))
    data = json.loads((box / "manifest.json").read_text())
    data["version"] = "9.9"
    (box / "manifest.json").write_text(json.dumps(data))
    with pytest.raises(Exception):
        release_tool.verify_channel(str(box), pub)


def test_release_defaults_file(tmp_path, monkeypatch):
    from launcher import config as lc
    (tmp_path / "launcher_defaults.json").write_text(json.dumps({"update_url": "https://upd.example", "junk": 1}))
    monkeypatch.setattr(sys, "frozen", True, raising=False)
    monkeypatch.setattr(sys, "executable", str(tmp_path / "launcher.exe"))
    cfg_path = tmp_path / "launcher.json"
    assert lc.load(cfg_path)["update_url"] == "https://upd.example"
    lc.save({**lc.load(cfg_path), "update_url": ""}, cfg_path)        # user never set one
    assert lc.load(cfg_path)["update_url"] == "https://upd.example"
    lc.save({**lc.load(cfg_path), "update_url": "http://mine"}, cfg_path)
    assert lc.load(cfg_path)["update_url"] == "http://mine"            # the user's choice wins


def test_store_detection_is_false_outside_msix():
    from launcher import version
    assert version._running_as_msix() is False
