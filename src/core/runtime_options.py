"""
Launch options of THIS process — what the launcher passes on the command
line (launcher settings → "Program launch options"). They override saved
settings for this run only; nothing here is written back to settings.ini.

Parsed once in main.py (parse_args) BEFORE QApplication exists, because
the Chromium-level options (proxy, GPU, certificates, remote debugging)
only take effect through environment variables read at WebEngine startup.
"""

import argparse
import os
from dataclasses import dataclass, field

PAGES = ("editor", "scheduler", "notifications", "database")
PAGE_KEYS = {"editor": "scenario_editor", "scheduler": "scheduler",
             "notifications": "notifications", "database": "database"}
THEMES = ("light", "dark", "system")
WINDOW_MODES = ("normal", "maximized", "fullscreen")


@dataclass
class RuntimeOptions:
    project: str = None
    run_scenario: str = None
    scenario: str = None             # "last" or a scenario id to open on start
    page: str = None
    lang: str = None
    theme: str = None
    window: str = None
    screen: int = None
    browser_fullscreen: bool = False
    env: str = None                  # variable group (used by the variables feature)
    user_agent: str = None
    proxy_server: str = None
    remote_debugging_port: int = None
    ignore_certificate_errors: bool = False
    disable_gpu: bool = False
    chromium_flags: str = None
    dev: bool = False
    mcp: str = None                  # "on" / "off" (MCP live-window level)
    ui_scale: float = None           # accessibility (core/accessibility.py)
    high_contrast: bool = False
    focus_highlight: bool = False
    reduce_motion: bool = False
    unknown: list = field(default_factory=list)


OPTIONS = RuntimeOptions()


def build_parser(description="") -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description=description)
    p.add_argument("--project", metavar="ID", help="project this process works with (default: last opened)")
    p.add_argument("--run-scenario", metavar="ID", help="headless run of one scenario (Task Scheduler)")
    p.add_argument("--scenario", metavar="ID|last", help="scenario to open on start")
    p.add_argument("--page", choices=PAGES, help="start page")
    p.add_argument("--lang", metavar="CODE", help="UI language for this run")
    p.add_argument("--theme", choices=THEMES, help="UI theme for this run")
    p.add_argument("--window", choices=WINDOW_MODES, help="main window state")
    p.add_argument("--screen", type=int, metavar="N", help="monitor number, 0 = primary")
    p.add_argument("--browser-fullscreen", action="store_true", help="start with the browser full screen (F11)")
    p.add_argument("--env", metavar="NAME", help="variable group")
    p.add_argument("--user-agent", metavar="UA", help="default User-Agent")
    p.add_argument("--proxy-server", metavar="HOST:PORT", help="proxy for the browser")
    p.add_argument("--remote-debugging-port", type=int, metavar="PORT", help="Chrome DevTools from outside")
    p.add_argument("--ignore-certificate-errors", action="store_true", help="for test stands with self-signed certificates")
    p.add_argument("--disable-gpu", action="store_true", help="software rendering (RDP, problem GPUs)")
    p.add_argument("--chromium-flags", metavar="FLAGS", help="extra Chromium flags")
    p.add_argument("--dev", action="store_true", help="console window with the log")
    p.add_argument("--mcp", choices=("on", "off"), help="MCP live-window access")
    p.add_argument("--ui-scale", type=float, metavar="X", help="accessibility: scale the interface (1.25, 1.5, 2)")
    p.add_argument("--high-contrast", action="store_true", help="accessibility: high-contrast colours")
    p.add_argument("--focus-highlight", action="store_true", help="accessibility: thick frame around the focus")
    p.add_argument("--reduce-motion", action="store_true", help="accessibility: no UI animations")
    return p


def parse_args(argv, description="") -> RuntimeOptions:
    """Tolerant: unknown arguments (Qt's own -platform …, options of a newer
    launcher) are kept in .unknown instead of aborting startup."""
    ns, unknown = build_parser(description).parse_known_args(argv)
    opts = RuntimeOptions(**{k: v for k, v in vars(ns).items()}, unknown=unknown)
    OPTIONS.__dict__.update(opts.__dict__)
    return OPTIONS


def chromium_flags(opts: RuntimeOptions) -> list:
    flags = []
    if opts.proxy_server:
        flags.append(f"--proxy-server={opts.proxy_server}")
    if opts.ignore_certificate_errors:
        flags.append("--ignore-certificate-errors")
    if opts.disable_gpu:
        flags.append("--disable-gpu")
    if opts.chromium_flags:
        flags += opts.chromium_flags.split()
    return flags


def accessibility_values(opts: RuntimeOptions) -> dict:
    return {"ui_scale": opts.ui_scale or 1.0, "high_contrast": opts.high_contrast,
            "focus_highlight": opts.focus_highlight, "reduce_motion": opts.reduce_motion}


def apply_environment(opts: RuntimeOptions, environ=None):
    """Must run before QApplication / WebEngine start."""
    environ = os.environ if environ is None else environ
    from . import accessibility
    accessibility.set_current(accessibility_values(opts))
    accessibility.apply_environment(environ)
    flags = chromium_flags(opts)
    if flags:
        existing = environ.get("QTWEBENGINE_CHROMIUM_FLAGS", "")
        environ["QTWEBENGINE_CHROMIUM_FLAGS"] = " ".join(f for f in [existing, *flags] if f)
    if opts.remote_debugging_port:
        environ["QTWEBENGINE_REMOTE_DEBUGGING"] = str(opts.remote_debugging_port)
