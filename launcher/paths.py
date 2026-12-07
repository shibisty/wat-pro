"""
Where the launcher's own files are, and where the shared user data is.

The launcher is a separate program: it ships its own translations and
resources (launcher/translations, launcher/resources) and never imports the
program's code. The one thing both share is the per-user data folder —
the launcher keeps launcher.json there and reads the program's language
from settings.ini as a fallback; projects in it are read and changed only
through the program (program_api.py).

APP_DIR follows the same rule as the program (src/core/config.py):
WATPRO_DATA_DIR, else %LOCALAPPDATA%\\WAT Pro (macOS: ~/Library/Application
Support, Linux: $XDG_DATA_HOME or ~/.local/share).
"""

import os
import platform
import sys

FROZEN = getattr(sys, "frozen", False)
# read-only files: next to this module in a checkout, the bundle when packaged
BUNDLE_DIR = getattr(sys, "_MEIPASS", os.path.dirname(sys.executable)) if FROZEN \
    else os.path.dirname(os.path.abspath(__file__))
TRANSLATIONS_DIR = os.path.join(BUNDLE_DIR, "translations")
RESOURCES_DIR = os.path.join(BUNDLE_DIR, "resources")
ICON_PATH = os.path.join(RESOURCES_DIR, "icon.png")
CHEVRON_DOWN_ICON_PATH = os.path.join(RESOURCES_DIR, "chevron_down.png")


def _user_data_dir() -> str:
    system = platform.system()
    if system == "Windows":
        base = os.environ.get("LOCALAPPDATA") or os.path.expanduser("~")
    elif system == "Darwin":
        base = os.path.expanduser("~/Library/Application Support")
    else:
        base = os.environ.get("XDG_DATA_HOME") or os.path.expanduser("~/.local/share")
    return os.path.join(base, "WAT Pro")


APP_DIR = os.environ.get("WATPRO_DATA_DIR") or _user_data_dir()
PROGRAM_SETTINGS_PATH = os.path.join(APP_DIR, "settings.ini")  # the program's; read only
