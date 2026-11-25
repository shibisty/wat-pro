"""
Chrome extension packages and ids, without Chrome.

* CRX2/CRX3 parsing: a .crx is a small signed header followed by a plain
  zip. We take the zip and the public key whose id matches the package's
  crx_id (CRX3 can carry several proofs) — that key, written into the
  manifest as "key", keeps the Chrome Web Store id when the extension is
  loaded from any folder.
* Extension ids: the first 128 bits of SHA-256 over the DER public key,
  hex digits mapped 0-f -> a-p. Qt WebEngine derives an id from the load
  path when the manifest has no "key", so every extension we store gets a
  key; that makes its id (and its saved data) the same in every profile.

Signatures are not verified: packages come from a file the user picked or
straight from Google over HTTPS.
"""

import base64
import hashlib
import os
import struct

CRX_MAGIC = b"Cr24"


class CrxError(ValueError):
    pass


def extension_id_from_key(der: bytes) -> str:
    digest = hashlib.sha256(der).hexdigest()[:32]
    return "".join(chr(ord("a") + int(c, 16)) for c in digest)


def extension_id_from_manifest_key(key_b64: str) -> str:
    try:
        der = base64.b64decode("".join(key_b64.split()), validate=True)
    except (ValueError, TypeError):
        raise CrxError("manifest key is not valid base64")
    if not der:
        raise CrxError("manifest key is empty")
    return extension_id_from_key(der)


def _crx_id_bytes_to_str(raw: bytes) -> str:
    return "".join(chr(ord("a") + (b >> 4)) + chr(ord("a") + (b & 15)) for b in raw)


def generate_key() -> bytes:
    """A fresh public key (DER) for an extension that has none. A real RSA
    key when `cryptography` is installed (so the folder can still be packed
    by Chrome); otherwise random bytes — Chromium only hashes the key."""
    try:
        from cryptography.hazmat.primitives import serialization
        from cryptography.hazmat.primitives.asymmetric import rsa
        k = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        return k.public_key().public_bytes(
            serialization.Encoding.DER, serialization.PublicFormat.SubjectPublicKeyInfo)
    except Exception:
        return os.urandom(294)


# ---- minimal protobuf reader (CRX3 header) ----

def _varint(buf: bytes, pos: int):
    result = shift = 0
    while True:
        if pos >= len(buf):
            raise CrxError("truncated varint")
        b = buf[pos]
        pos += 1
        result |= (b & 0x7F) << shift
        if not b & 0x80:
            return result, pos
        shift += 7
        if shift > 63:
            raise CrxError("varint too long")


def _fields(buf: bytes):
    """Yields (field_number, value) for length-delimited and varint fields."""
    pos = 0
    while pos < len(buf):
        tag, pos = _varint(buf, pos)
        field, wire = tag >> 3, tag & 7
        if wire == 0:
            value, pos = _varint(buf, pos)
        elif wire == 2:
            size, pos = _varint(buf, pos)
            if pos + size > len(buf):
                raise CrxError("truncated field")
            value, pos = buf[pos:pos + size], pos + size
        elif wire == 1:
            value, pos = buf[pos:pos + 8], pos + 8
        elif wire == 5:
            value, pos = buf[pos:pos + 4], pos + 4
        else:
            raise CrxError(f"unsupported wire type {wire}")
        yield field, value


def parse_crx(data: bytes):
    """Returns (zip_bytes, public_key_der_or_None, extension_id_or_None).
    Plain zip data is accepted too (a renamed .zip)."""
    if data[:4] == b"PK\x03\x04":
        return data, None, None
    if data[:4] != CRX_MAGIC or len(data) < 12:
        raise CrxError("not a CRX package")
    version = struct.unpack("<I", data[4:8])[0]
    if version == 2:
        if len(data) < 16:
            raise CrxError("truncated CRX2 header")
        key_len, sig_len = struct.unpack("<II", data[8:16])
        start = 16 + key_len + sig_len
        if start > len(data):
            raise CrxError("truncated CRX2 header")
        key = data[16:16 + key_len]
        return data[start:], key, extension_id_from_key(key)
    if version != 3:
        raise CrxError(f"unsupported CRX version {version}")
    header_len = struct.unpack("<I", data[8:12])[0]
    start = 12 + header_len
    if start > len(data):
        raise CrxError("truncated CRX3 header")
    header = data[12:start]
    keys, crx_id = [], None
    for field, value in _fields(header):
        if field in (2, 3) and isinstance(value, bytes):  # sha256_with_rsa / sha256_with_ecdsa
            for f2, v2 in _fields(value):
                if f2 == 1 and isinstance(v2, bytes):
                    keys.append(v2)
        elif field == 10000 and isinstance(value, bytes):  # signed_header_data
            for f2, v2 in _fields(value):
                if f2 == 1 and isinstance(v2, bytes):
                    crx_id = _crx_id_bytes_to_str(v2)
    key = None
    for k in keys:
        if crx_id is None or extension_id_from_key(k) == crx_id:
            key = k
            break
    ext_id = extension_id_from_key(key) if key else crx_id
    return data[start:], key, ext_id


def build_crx3(zip_bytes: bytes, public_key: bytes) -> bytes:
    """A CRX3 container with a dummy signature — for tests and for
    re-exporting; real Chrome would reject the signature."""
    def ld(field, payload):
        return _enc_varint((field << 3) | 2) + _enc_varint(len(payload)) + payload
    crx_id = hashlib.sha256(public_key).digest()[:16]
    proof = ld(1, public_key) + ld(2, b"\x00" * 16)
    header = ld(2, proof) + ld(10000, ld(1, crx_id))
    return CRX_MAGIC + struct.pack("<II", 3, len(header)) + header + zip_bytes


def _enc_varint(n: int) -> bytes:
    out = bytearray()
    while True:
        b = n & 0x7F
        n >>= 7
        if n:
            out.append(b | 0x80)
        else:
            out.append(b)
            return bytes(out)


# ---- Chrome Web Store ----

def webstore_id_from_text(text: str):
    """Accepts an id or any Web Store URL (old and new domains)."""
    import re
    text = (text or "").strip()
    m = re.search(r"(?<![a-p])([a-p]{32})(?![a-p])", text)
    return m.group(1) if m else None


def webstore_download_url(ext_id: str, chromium_version: str = "140.0.0.0") -> str:
    return ("https://clients2.google.com/service/update2/crx?response=redirect"
            f"&prodversion={chromium_version}&acceptformat=crx2,crx3"
            f"&x=id%3D{ext_id}%26uc")
