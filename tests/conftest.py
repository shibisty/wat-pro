"""
Shared test setup.

Everything here runs BEFORE any `src` module is imported:
- WATPRO_DATA_DIR points the app at a throwaway data folder, so tests never
  touch real scenarios/settings/DB and the legacy-data migration in
  core/config.py is skipped;
- Qt runs offscreen (no display needed), WebEngine without GPU/sandbox;
- QtWebEngineWidgets is imported before pytest-qt creates the QApplication
  (WebEngine refuses to load afterwards).
"""

import functools
import http.server
import os
import pathlib
import sys
import tempfile
import threading

import pytest

ROOT = pathlib.Path(__file__).resolve().parent.parent
_DATA_DIR = tempfile.mkdtemp(prefix="watpro-tests-")

os.environ["WATPRO_DATA_DIR"] = _DATA_DIR
# Qt's own profile folder (run profiles with extensions live there) — Linux/macOS
os.environ["XDG_DATA_HOME"] = os.path.join(_DATA_DIR, "xdg")
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ.setdefault("QTWEBENGINE_CHROMIUM_FLAGS", "--no-sandbox --disable-gpu")
os.environ.setdefault("QTWEBENGINE_DISABLE_SANDBOX", "1")
sys.path.insert(0, str(ROOT))

import PyQt6.QtWebEngineWidgets  # noqa: E402,F401  (must precede QApplication)

SITE_DIR = ROOT / "tests" / "fixtures" / "site"


@pytest.fixture(scope="session")
def data_dir() -> pathlib.Path:
    return pathlib.Path(_DATA_DIR)


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


@pytest.fixture(scope="session")
def http_server():
    """Serves tests/fixtures/site on 127.0.0.1:<free port>; yields the base URL."""
    handler = functools.partial(_QuietHandler, directory=str(SITE_DIR))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    yield f"http://127.0.0.1:{server.server_address[1]}"
    server.shutdown()
