"""
"Program launch options" in the launcher settings: what they are, how they
are shown, and how they become command-line arguments of the program
(parsed there by src/core/runtime_options.py — keep the two in sync; a test
checks every option here is accepted by the program's parser). The value
lists are the launcher's own copies: the launcher never imports the program.
"""

import re

from .i18n import LANGUAGES as SUPPORTED_LANGUAGES

PAGES = ("editor", "scheduler", "notifications", "database")
THEMES = ("light", "dark", "system")
WINDOW_MODES = ("normal", "maximized", "fullscreen")

# kind: choice | text | int | bool. "" in choices = not passed (program default)
SPEC = [
    {"key": "scenario", "arg": "--scenario", "kind": "choice", "choices": ["", "last"], "group": "start"},
    {"key": "page", "arg": "--page", "kind": "choice", "choices": ["", *PAGES], "group": "start"},
    {"key": "lang", "arg": "--lang", "kind": "choice", "choices": ["", *SUPPORTED_LANGUAGES], "group": "start"},
    {"key": "theme", "arg": "--theme", "kind": "choice", "choices": ["", *THEMES], "group": "start"},
    {"key": "window", "arg": "--window", "kind": "choice", "choices": ["", *WINDOW_MODES], "group": "window"},
    {"key": "screen", "arg": "--screen", "kind": "int", "min": 0, "max": 15, "group": "window"},
    {"key": "browser_fullscreen", "arg": "--browser-fullscreen", "kind": "bool", "group": "window"},
    {"key": "env", "arg": "--env", "kind": "text", "group": "start"},
    {"key": "user_agent", "arg": "--user-agent", "kind": "text", "group": "browser"},
    {"key": "proxy_server", "arg": "--proxy-server", "kind": "text", "group": "browser",
     "pattern": r"^([a-z0-9]+://)?[^\s:/]+(:\d{1,5})?$"},
    {"key": "remote_debugging_port", "arg": "--remote-debugging-port", "kind": "int", "min": 1024, "max": 65535,
     "group": "browser"},
    {"key": "ignore_certificate_errors", "arg": "--ignore-certificate-errors", "kind": "bool", "group": "browser"},
    {"key": "disable_gpu", "arg": "--disable-gpu", "kind": "bool", "group": "browser"},
    {"key": "chromium_flags", "arg": "--chromium-flags", "kind": "text", "group": "browser",
     "pattern": r"^(--[\w-]+(=\S+)?)(\s+--[\w-]+(=\S+)?)*$"},
    {"key": "dev", "arg": "--dev", "kind": "bool", "group": "debug"},
    {"key": "mcp", "arg": "--mcp", "kind": "choice", "choices": ["", "on", "off"], "group": "debug"},
]
BY_KEY = {p["key"]: p for p in SPEC}
GROUPS = ["start", "window", "browser", "debug"]


def normalize(values: dict) -> tuple:
    """Cleans user input. Returns (clean_values, errors{key: error_code});
    clean_values keeps only options that differ from "not set"."""
    clean, errors = {}, {}
    for key, raw in (values or {}).items():
        spec = BY_KEY.get(key)
        if spec is None:
            continue
        kind = spec["kind"]
        if kind == "bool":
            if raw is True or str(raw).lower() in ("1", "true", "on", "yes"):
                clean[key] = True
            continue
        text = "" if raw is None else str(raw).strip()
        if text == "":
            continue
        if kind == "choice":
            if text in spec["choices"]:
                clean[key] = text
            else:
                errors[key] = "choice"
        elif kind == "int":
            try:
                number = int(text)
            except ValueError:
                errors[key] = "int"
                continue
            if not spec.get("min", number) <= number <= spec.get("max", number):
                errors[key] = "range"
                continue
            clean[key] = number
        else:
            if spec.get("pattern") and not re.match(spec["pattern"], text):
                errors[key] = "format"
                continue
            clean[key] = text
    return clean, errors


def build_args(values: dict) -> list:
    """Command-line arguments for the program, in SPEC order."""
    clean, _errors = normalize(values)
    args = []
    for spec in SPEC:
        if spec["key"] not in clean:
            continue
        value = clean[spec["key"]]
        if spec["kind"] == "bool":
            args.append(spec["arg"])
        else:
            args += [spec["arg"], str(value)]
    return args
