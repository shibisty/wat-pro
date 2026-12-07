"""
The launcher's own translations: launcher/translations/<code>.json (only the
strings the launcher shows), English for anything missing.

LANGUAGES lists the program's UI languages too: the launcher's language
picker and the "--lang" launch option offer them. Keep it in step with the
program's list (src/core/i18n.py) — tests/launcher/test_independence.py checks.
"""

import json
import os

from .paths import TRANSLATIONS_DIR

LANGUAGES = {
    "en": "English", "ru": "Русский", "uk": "Українська", "zh": "中文", "ko": "한국어",
    "ja": "日本語", "es": "Español", "fr": "Français", "ar": "العربية", "pt": "Português",
    "hi": "हिन्दी", "de": "Deutsch", "bn": "বাংলা", "vi": "Tiếng Việt", "tr": "Türkçe",
    "it": "Italiano", "th": "ไทย", "id": "Bahasa Indonesia", "pl": "Polski", "nl": "Nederlands",
    "sr": "Српски", "hr": "Hrvatski", "pa": "ਪੰਜਾਬੀ", "ur": "اردو", "fa": "فارسی",
    "ps": "پښتو", "jv": "Basa Jawa", "te": "తెలుగు", "mr": "मराठी", "ta": "தமிழ்",
    "ha": "Hausa", "gu": "ગુજરાતી",
    "ro": "Română",
    "hu": "Magyar",
    "cs": "Čeština",
    "el": "Ελληνικά",
    "be": "Беларуская",
    "az": "Azərbaycan",
    "uz": "Oʻzbek",
    "ms": "Bahasa Melayu",
    "tl": "Tagalog",
    "ceb": "Cebuano",
    "su": "Basa Sunda",
    "yo": "Yorùbá",
    "ig": "Igbo",
    "sn": "chiShona",
    "mg": "Malagasy",
    "om": "Afaan Oromoo",
    "ne": "नेपाली",
    "ml": "മലയാളം",
    "kn": "ಕನ್ನಡ",
    "or": "ଓଡ଼ିଆ",
    "as": "অসমীয়া",
    "si": "සිංහල",
    "my": "မြန်မာ",
    "am": "አማርኛ",
    "sd": "سنڌي",
}
RTL_LANGUAGES = {"ar", "ur", "fa", "ps", "sd"}


def _read(code) -> dict:
    try:
        with open(os.path.join(TRANSLATIONS_DIR, f"{code}.json"), "r", encoding="utf-8") as f:
            return json.load(f)
    except (OSError, ValueError):
        return {}


def load_translations(code: str) -> dict:
    data = _read("en")
    if code != "en":
        data.update(_read(code))
    return data


def detect_system_language() -> str:
    try:
        from PyQt6.QtCore import QLocale
        code = QLocale.system().name().split("_")[0].lower()
    except Exception:
        return "en"
    if code in LANGUAGES:
        return code
    return "zh" if code.startswith("zh") else "en"
