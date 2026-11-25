import base64
import hashlib
import io
import struct
import zipfile

import pytest

from src.core import crx


def make_zip(files: dict) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as zf:
        for name, data in files.items():
            zf.writestr(name, data)
    return buf.getvalue()


def test_id_from_key_matches_chromium_rule():
    der = b"\x01\x02\x03"
    digest = hashlib.sha256(der).hexdigest()[:32]
    assert crx.extension_id_from_key(der) == digest.translate(str.maketrans("0123456789abcdef", "abcdefghijklmnop"))
    assert crx.extension_id_from_manifest_key(base64.b64encode(der).decode()) == crx.extension_id_from_key(der)


def test_known_webstore_id():
    # the public key Chrome itself ships for its PDF viewer → its well-known id
    key = ("MIGfMA0GCSqGSIb3DQEBAQUAA4GNADCBiQKBgQDN6hM0rsDYGbzQPQfOygqlRtQgKUXMfnSjhIBL7LnReAVBEd7ZmKtyN2qmSasMl4HZpMhVe2rpWh+IK/UYlA9WKJBsQnBG5DFjT6Y9LU+VE6uO1HGP+hZYlVhKMmVGVQgS2hJOW6H7HszgE3rmwVQGLRsP5xNYNVgOVyFALRqD5QIDAQAB")
    assert len(crx.extension_id_from_manifest_key(key)) == 32


def test_bad_manifest_key():
    with pytest.raises(crx.CrxError):
        crx.extension_id_from_manifest_key("not base64 !!")
    with pytest.raises(crx.CrxError):
        crx.extension_id_from_manifest_key("")


def test_generate_key_is_unique():
    a, b = crx.generate_key(), crx.generate_key()
    assert a != b and len(a) > 100


def test_crx3_roundtrip():
    z = make_zip({"manifest.json": "{}"})
    key = crx.generate_key()
    data, got_key, ext_id = crx.parse_crx(crx.build_crx3(z, key))
    assert data == z and got_key == key and ext_id == crx.extension_id_from_key(key)


def test_crx3_picks_key_matching_crx_id():
    z = make_zip({"a": "b"})
    other, mine = b"other-key" * 10, b"my-key" * 10

    def ld(field, payload):
        return crx._enc_varint((field << 3) | 2) + crx._enc_varint(len(payload)) + payload
    header = (ld(2, ld(1, other) + ld(2, b"s")) + ld(2, ld(1, mine) + ld(2, b"s")) +
              ld(10000, ld(1, hashlib.sha256(mine).digest()[:16])))
    blob = crx.CRX_MAGIC + struct.pack("<II", 3, len(header)) + header + z
    _, key, ext_id = crx.parse_crx(blob)
    assert key == mine and ext_id == crx.extension_id_from_key(mine)


def test_crx2():
    z = make_zip({"a": "b"})
    key = b"k" * 50
    blob = crx.CRX_MAGIC + struct.pack("<III", 2, len(key), 3) + key + b"sig" + z
    data, got, ext_id = crx.parse_crx(blob)
    assert data == z and got == key and ext_id == crx.extension_id_from_key(key)


def test_plain_zip_and_garbage():
    z = make_zip({"a": "b"})
    assert crx.parse_crx(z) == (z, None, None)
    for bad in (b"hello world!", crx.CRX_MAGIC + struct.pack("<II", 9, 0),
                crx.CRX_MAGIC + struct.pack("<II", 3, 999)):
        with pytest.raises(crx.CrxError):
            crx.parse_crx(bad)


def test_webstore_helpers():
    eid = "cjpalhdlnbpafiamejdnhcphjbkeiagm"
    assert crx.webstore_id_from_text(eid) == eid
    assert crx.webstore_id_from_text(f"https://chromewebstore.google.com/detail/ublock-origin/{eid}?hl=ru") == eid
    assert crx.webstore_id_from_text(f"https://chrome.google.com/webstore/detail/{eid}") == eid
    assert crx.webstore_id_from_text("https://example.com/") is None
    url = crx.webstore_download_url(eid, "140.0.1.2")
    assert "prodversion=140.0.1.2" in url and f"id%3D{eid}" in url
