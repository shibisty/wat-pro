"""
Register a UI language in the program and the launcher.

    python tools/i18n_add_language.py <code> "<native name>" <bcp47> [--rtl]

Adds <code> to SUPPORTED_LANGUAGES, ACCEPT_LANGUAGE_MAP and
NAVIGATOR_LOCALE_MAP (src/core/i18n.py) and to LANGUAGES (launcher/i18n.py),
and to RTL_LANGUAGES in both with --rtl. The translation files themselves
come from tools/i18n_merge.py. Running it again for a registered code does
nothing.
"""

import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SRC = os.path.join(ROOT, "src", "core", "i18n.py")
LAUNCHER = os.path.join(ROOT, "launcher", "i18n.py")


def _insert_before_close(text, start_marker, line):
    """Put line before the closing brace of the dict that starts at start_marker."""
    i = text.index(start_marker)
    j = text.index("\n}", i)
    return text[:j] + "\n" + line + text[j:]


def _add_rtl(text, code):
    m = re.search(r"RTL_LANGUAGES = \{([^}]*)\}", text)
    codes = [c.strip().strip('"') for c in m.group(1).split(",") if c.strip()]
    if code not in codes:
        codes.append(code)
    return text[:m.start()] + "RTL_LANGUAGES = {" + ", ".join(f'"{c}"' for c in codes) + "}" + text[m.end():]


def add(code, name, tag, rtl=False):
    src = open(SRC, encoding="utf-8").read()
    if f'\n    "{code}": ' not in src.split("ACCEPT_LANGUAGE_MAP")[0]:
        base = tag.split("-")[0]
        accept = f"{tag},{base};q=0.9,en;q=0.8" if base == code else f"{tag},{base};q=0.9,{code};q=0.8,en;q=0.7"
        src = _insert_before_close(src, "SUPPORTED_LANGUAGES = {", f'    "{code}": "{name}",')
        src = _insert_before_close(src, "ACCEPT_LANGUAGE_MAP = {", f'    "{code}": "{accept}",')
        src = _insert_before_close(src, "NAVIGATOR_LOCALE_MAP = {", f'    "{code}": "{tag}",')
    if rtl:
        src = _add_rtl(src, code)
    open(SRC, "w", encoding="utf-8", newline="\n").write(src)

    lau = open(LAUNCHER, encoding="utf-8").read()
    if f'"{code}": ' not in lau.split("RTL_LANGUAGES")[0]:
        lau = _insert_before_close(lau, "LANGUAGES = {", f'    "{code}": "{name}",')
    if rtl:
        lau = _add_rtl(lau, code)
    open(LAUNCHER, "w", encoding="utf-8", newline="\n").write(lau)


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if a != "--rtl"]
    if len(args) != 3:
        sys.exit(__doc__)
    add(*args, rtl="--rtl" in sys.argv)
    print(f"OK  {args[0]}")
