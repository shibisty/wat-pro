"""
A local update server for testing updates end to end (the real server is
configured later — only its URL changes).

    python tools/local_update_server.py                # serves release/ on 127.0.0.1:8765
    python tools/local_update_server.py --root release --port 8765

release/ is what scripts/release.ps1 produces: updater/, launcher/, app/
channels, each with manifest.json + manifest.json.sig + files.

Point the installation at it:
  - updater settings.ini:  [Updater] uri=http://127.0.0.1:8765/updater
                           [App]     uri=http://127.0.0.1:8765/launcher
  - launcher: Settings -> Update server = http://127.0.0.1:8765
Test keys: python tools/release.py keygen --out release_keys (the launcher
in a dev checkout trusts release_keys/release_public.key automatically; the
updater must be built with -DUPDATER_PUBLIC_KEY_HEX=<that key>).
"""

import argparse
import functools
import http.server
import os


class Handler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, fmt, *args):
        print("[update-server]", fmt % args)


def main(argv=None):
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("--root", default="release")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=8765)
    a = p.parse_args(argv)
    root = os.path.abspath(a.root)
    if not os.path.isdir(root):
        raise SystemExit(f"{root} not found — build a release first (scripts/release.ps1)")
    for channel in ("updater", "launcher", "app"):
        mark = "ok" if os.path.exists(os.path.join(root, channel, "manifest.json")) else "missing"
        print(f"  {channel:9} {mark}")
    httpd = http.server.ThreadingHTTPServer((a.host, a.port), functools.partial(Handler, directory=root))
    print(f"Serving {root} at http://{a.host}:{a.port}  (Ctrl+C to stop)")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        pass


if __name__ == "__main__":
    main()
