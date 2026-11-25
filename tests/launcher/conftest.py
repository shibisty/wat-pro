import functools
import http.server
import importlib.util
import json
import os
import pathlib
import threading

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location("release_tool", ROOT / "tools" / "release.py")
release_tool = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(release_tool)


class _Quiet(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass


@pytest.fixture
def update_server(tmp_path, monkeypatch):
    """A local update server + a fresh signing key the launcher trusts.
    publish(version, files: {rel: bytes}, notes=None) puts a signed app/ channel up."""
    www = tmp_path / "www"
    www.mkdir()
    keys = tmp_path / "keys"
    pub = release_tool.keygen(str(keys))
    monkeypatch.setenv("WATPRO_UPDATE_PUBKEY", pub)
    httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), functools.partial(_Quiet, directory=str(www)))
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    base = f"http://127.0.0.1:{httpd.server_address[1]}"

    class Server:
        url = base
        root = www
        key = str(keys / "release_private.key")

        def publish(self, version, files, notes=None):
            box = www / "app"
            import shutil
            shutil.rmtree(box, ignore_errors=True)
            box.mkdir()
            for rel, data in {**files, "version.json": json.dumps({"version": version}).encode()}.items():
                p = box / rel
                p.parent.mkdir(parents=True, exist_ok=True)
                p.write_bytes(data)
            release_tool.write_channel(str(box), f"{base}/app", version, self.key, notes)
            return box

    yield Server()
    httpd.shutdown()


@pytest.fixture
def installed_app(tmp_path, monkeypatch):
    """An "installed" program folder (version 0.1.0) the launcher manages."""
    app = tmp_path / "install" / "app"
    app.mkdir(parents=True)
    (app / "version.json").write_text(json.dumps({"version": "0.1.0"}))
    (app / "wat_pro.exe").write_bytes(b"old exe")
    (app / "same.dll").write_bytes(b"unchanged")
    (app / "removed_in_new.dll").write_bytes(b"x")
    monkeypatch.setenv("WATPRO_APP_DIR", str(app))
    return app
