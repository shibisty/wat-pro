"""
Release tooling for WAT Pro updates (pure Python, works on Windows and Linux).

Formats match the C updater exactly (../updater/src/sign.c, workflow.c):
  - keys: libsodium Ed25519. release_private.key = hex of the 64-byte secret
    key (seed + public key), release_public.key = hex of the 32-byte public
    key — the same files the updater's own keygen/sign_manifest tools use;
  - a channel is a folder served as-is: the build's files + manifest.json +
    manifest.json.sig (hex of the detached signature over manifest.json's
    exact bytes);
  - manifest.json = {"version", "notes"?, "files": [{"file": <url>,
    "signature": <sha256 hex>}]}, file URLs = <channel url>/<relative path>,
    percent-encoded (a space is not valid in a URL).

Channels: updater/ (updater.exe, updater_new.exe, resources), launcher/
(managed by the C updater), app/ (the program, managed by the launcher).

    python tools/release.py keygen --out release_keys
    python tools/release.py channel --box release/app --url https://host/app \\
        --version 0.1.1 --key release_keys/release_private.key [--notes notes.txt]
    python tools/release.py verify --box release/app --pubkey release_keys/release_public.key
"""

import argparse
import hashlib
import json
import os
import sys
from urllib.parse import quote

SKIP = {"manifest.json", "manifest.json.sig"}


def _nacl():
    try:
        import nacl.signing  # noqa: F401
        return __import__("nacl.signing").signing
    except ImportError:
        sys.exit("PyNaCl is required: pip install PyNaCl")


def keygen(out_dir: str) -> str:
    signing = _nacl()
    key = signing.SigningKey.generate()
    os.makedirs(out_dir, exist_ok=True)
    secret_hex = (bytes(key) + bytes(key.verify_key)).hex()  # libsodium layout
    public_hex = bytes(key.verify_key).hex()
    with open(os.path.join(out_dir, "release_private.key"), "w") as f:
        f.write(secret_hex + "\n")
    with open(os.path.join(out_dir, "release_public.key"), "w") as f:
        f.write(public_hex + "\n")
    return public_hex


def load_signing_key(path: str):
    signing = _nacl()
    with open(path, "r") as f:
        raw = bytes.fromhex(f.read().strip())
    if len(raw) not in (32, 64):
        raise ValueError(f"{path}: expected a 32-byte seed or 64-byte libsodium secret key")
    return signing.SigningKey(raw[:32])


def public_key_hex(path: str) -> str:
    return bytes(load_signing_key(path).verify_key).hex()


def sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def list_files(box: str) -> list:
    out = []
    for folder, dirs, files in os.walk(box):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        for name in sorted(files):
            if name.startswith(".") or (folder == box and name in SKIP):
                continue
            out.append(os.path.relpath(os.path.join(folder, name), box).replace(os.sep, "/"))
    return out


def build_manifest(box: str, url: str, version: str, notes: str = None) -> dict:
    url = url.rstrip("/")
    manifest = {"version": version}
    if notes:
        manifest["notes"] = notes
    manifest["files"] = [
        {"file": f"{url}/{quote(rel, safe='/')}", "signature": sha256_file(os.path.join(box, rel))}
        for rel in list_files(box)
    ]
    return manifest


def write_channel(box: str, url: str, version: str, key_path: str, notes: str = None) -> dict:
    manifest = build_manifest(box, url, version, notes)
    data = json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8")
    with open(os.path.join(box, "manifest.json"), "wb") as f:
        f.write(data)
    signature = load_signing_key(key_path).sign(data).signature.hex()
    with open(os.path.join(box, "manifest.json.sig"), "w") as f:
        f.write(signature + "\n")
    return manifest


def verify_channel(box: str, public_hex: str) -> dict:
    """Checks the signature and that every listed file is in the box with
    that hash (a sanity check before uploading a release)."""
    signing = _nacl()
    with open(os.path.join(box, "manifest.json"), "rb") as f:
        data = f.read()
    with open(os.path.join(box, "manifest.json.sig")) as f:
        sig = bytes.fromhex(f.read().strip())
    signing.VerifyKey(bytes.fromhex(public_hex)).verify(data, sig)
    manifest = json.loads(data)
    by_suffix = {"/" + quote(rel, safe="/"): rel for rel in list_files(box)}
    for entry in manifest["files"]:
        rel = next((r for suffix, r in by_suffix.items() if entry["file"].endswith(suffix)), None)
        if rel is None:
            raise ValueError(f"listed but missing: {entry['file']}")
        if sha256_file(os.path.join(box, rel)) != entry["signature"]:
            raise ValueError(f"hash mismatch: {rel}")
    return manifest


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    k = sub.add_parser("keygen")
    k.add_argument("--out", required=True)
    c = sub.add_parser("channel")
    c.add_argument("--box", required=True)
    c.add_argument("--url", required=True)
    c.add_argument("--version", required=True)
    c.add_argument("--key", required=True)
    c.add_argument("--notes", help="text file with release notes")
    v = sub.add_parser("verify")
    v.add_argument("--box", required=True)
    v.add_argument("--pubkey", required=True, help="release_public.key file or hex")
    pk = sub.add_parser("pubkey")
    pk.add_argument("--key", required=True)
    a = p.parse_args(argv)

    if a.cmd == "keygen":
        print(keygen(a.out))
    elif a.cmd == "pubkey":
        print(public_key_hex(a.key))
    elif a.cmd == "channel":
        notes = open(a.notes, encoding="utf-8").read() if a.notes else None
        m = write_channel(a.box, a.url, a.version, a.key, notes)
        print(f"{a.box}: version {m['version']}, {len(m['files'])} files")
    elif a.cmd == "verify":
        pub = a.pubkey
        if os.path.exists(pub):
            pub = open(pub).read().strip()
        m = verify_channel(a.box, pub)
        print(f"OK: version {m['version']}, {len(m['files'])} files")


if __name__ == "__main__":
    main()
