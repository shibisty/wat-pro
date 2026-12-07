"""
UI localization: supported languages, loading translations from
translations/*.json, detecting the system language, HTTP/JS locale
settings that get forwarded into the web page itself.
"""

import json
import os

from .config import TRANSLATIONS_DIR

# ---------------------------------------------------------------------------
# Supported UI languages
# ---------------------------------------------------------------------------
SUPPORTED_LANGUAGES = {
    "en": "English",
    "ru": "Русский",
    "uk": "Українська",
    "zh": "中文",
    "ko": "한국어",
    "ja": "日本語",
    "es": "Español",
    "fr": "Français",
    "ar": "العربية",
    "pt": "Português",
    "hi": "हिन्दी",
    "de": "Deutsch",
    "bn": "বাংলা",
    "vi": "Tiếng Việt",
    "tr": "Türkçe",
    "it": "Italiano",
    "th": "ไทย",
    "id": "Bahasa Indonesia",
    "pl": "Polski",
    "nl": "Nederlands",
    "sr": "Српски",
    "hr": "Hrvatski",
    "pa": "ਪੰਜਾਬੀ",
    "ur": "اردو",
    "fa": "فارسی",
    "ps": "پښتو",
    "jv": "Basa Jawa",
    "te": "తెలుగు",
    "mr": "मराठी",
    "ta": "தமிழ்",
    "ha": "Hausa",
    "gu": "ગુજરાતી",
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

# The Accept-Language header that actually goes out in HTTP requests to the site
ACCEPT_LANGUAGE_MAP = {
    "en": "en-US,en;q=0.9",
    "ru": "ru-RU,ru;q=0.9,en;q=0.8",
    "uk": "uk-UA,uk;q=0.9,en;q=0.8",
    "zh": "zh-CN,zh;q=0.9,en;q=0.8",
    "ko": "ko-KR,ko;q=0.9,en;q=0.8",
    "ja": "ja-JP,ja;q=0.9,en;q=0.8",
    "es": "es-ES,es;q=0.9,en;q=0.8",
    "fr": "fr-FR,fr;q=0.9,en;q=0.8",
    "ar": "ar-SA,ar;q=0.9,en;q=0.8",
    "pt": "pt-PT,pt;q=0.9,en;q=0.8",
    "hi": "hi-IN,hi;q=0.9,en;q=0.8",
    "de": "de-DE,de;q=0.9,en;q=0.8",
    "bn": "bn-BD,bn;q=0.9,en;q=0.8",
    "vi": "vi-VN,vi;q=0.9,en;q=0.8",
    "tr": "tr-TR,tr;q=0.9,en;q=0.8",
    "it": "it-IT,it;q=0.9,en;q=0.8",
    "th": "th-TH,th;q=0.9,en;q=0.8",
    "id": "id-ID,id;q=0.9,en;q=0.8",
    "pl": "pl-PL,pl;q=0.9,en;q=0.8",
    "nl": "nl-NL,nl;q=0.9,en;q=0.8",
    "sr": "sr-RS,sr;q=0.9,en;q=0.8",
    "hr": "hr-HR,hr;q=0.9,en;q=0.8",
    "pa": "pa-IN,pa;q=0.9,en;q=0.8",
    "ur": "ur-PK,ur;q=0.9,en;q=0.8",
    "fa": "fa-IR,fa;q=0.9,en;q=0.8",
    "ps": "ps-AF,ps;q=0.9,en;q=0.8",
    "jv": "jv-ID,jv;q=0.9,en;q=0.8",
    "te": "te-IN,te;q=0.9,en;q=0.8",
    "mr": "mr-IN,mr;q=0.9,en;q=0.8",
    "ta": "ta-IN,ta;q=0.9,en;q=0.8",
    "ha": "ha-NG,ha;q=0.9,en;q=0.8",
    "gu": "gu-IN,gu;q=0.9,en;q=0.8",
    "ro": "ro-RO,ro;q=0.9,en;q=0.8",
    "hu": "hu-HU,hu;q=0.9,en;q=0.8",
    "cs": "cs-CZ,cs;q=0.9,en;q=0.8",
    "el": "el-GR,el;q=0.9,en;q=0.8",
    "be": "be-BY,be;q=0.9,en;q=0.8",
    "az": "az-AZ,az;q=0.9,en;q=0.8",
    "uz": "uz-UZ,uz;q=0.9,en;q=0.8",
    "ms": "ms-MY,ms;q=0.9,en;q=0.8",
    "tl": "fil-PH,fil;q=0.9,tl;q=0.8,en;q=0.7",
    "ceb": "ceb-PH,ceb;q=0.9,en;q=0.8",
    "su": "su-ID,su;q=0.9,en;q=0.8",
    "yo": "yo-NG,yo;q=0.9,en;q=0.8",
    "ig": "ig-NG,ig;q=0.9,en;q=0.8",
    "sn": "sn-ZW,sn;q=0.9,en;q=0.8",
    "mg": "mg-MG,mg;q=0.9,en;q=0.8",
    "om": "om-ET,om;q=0.9,en;q=0.8",
    "ne": "ne-NP,ne;q=0.9,en;q=0.8",
    "ml": "ml-IN,ml;q=0.9,en;q=0.8",
    "kn": "kn-IN,kn;q=0.9,en;q=0.8",
    "or": "or-IN,or;q=0.9,en;q=0.8",
    "as": "as-IN,as;q=0.9,en;q=0.8",
    "si": "si-LK,si;q=0.9,en;q=0.8",
    "my": "my-MM,my;q=0.9,en;q=0.8",
    "am": "am-ET,am;q=0.9,en;q=0.8",
    "sd": "sd-PK,sd;q=0.9,en;q=0.8",
}

# The BCP47 tag the page will see via navigator.language/languages
NAVIGATOR_LOCALE_MAP = {
    "en": "en-US", "ru": "ru-RU", "uk": "uk-UA", "zh": "zh-CN", "ko": "ko-KR",
    "ja": "ja-JP", "es": "es-ES", "fr": "fr-FR", "ar": "ar-SA", "pt": "pt-PT", "hi": "hi-IN",
    "de": "de-DE",
    "bn": "bn-BD", "vi": "vi-VN", "tr": "tr-TR", "it": "it-IT", "th": "th-TH",
    "id": "id-ID", "pl": "pl-PL", "nl": "nl-NL", "sr": "sr-RS", "hr": "hr-HR",
    "pa": "pa-IN", "ur": "ur-PK", "fa": "fa-IR", "ps": "ps-AF", "jv": "jv-ID",
    "te": "te-IN", "mr": "mr-IN", "ta": "ta-IN", "ha": "ha-NG", "gu": "gu-IN",
    "ro": "ro-RO",
    "hu": "hu-HU",
    "cs": "cs-CZ",
    "el": "el-GR",
    "be": "be-BY",
    "az": "az-AZ",
    "uz": "uz-UZ",
    "ms": "ms-MY",
    "tl": "fil-PH",
    "ceb": "ceb-PH",
    "su": "su-ID",
    "yo": "yo-NG",
    "ig": "ig-NG",
    "sn": "sn-ZW",
    "mg": "mg-MG",
    "om": "om-ET",
    "ne": "ne-NP",
    "ml": "ml-IN",
    "kn": "kn-IN",
    "or": "or-IN",
    "as": "as-IN",
    "si": "si-LK",
    "my": "my-MM",
    "am": "am-ET",
    "sd": "sd-PK",
}


def load_translations(lang_code: str) -> dict:
    """
    Loads the translation JSON file from translations/<lang>.json.
    If the file is missing or some keys are missing — the gaps are
    filled in from the English (base) file, so the UI never shows blank
    labels.
    """
    def _read(code):
        path = os.path.join(TRANSLATIONS_DIR, f"{code}.json")
        if os.path.exists(path):
            try:
                with open(path, "r", encoding="utf-8") as f:
                    return json.load(f)
            except Exception:
                return {}
        return {}

    base = _read("en")
    if lang_code == "en":
        return base
    merged = dict(base)
    merged.update(_read(lang_code))
    return merged


def detect_system_language() -> str:
    """Detects the OS language and maps it to a supported one."""
    try:
        from PyQt6.QtCore import QLocale  # here, so i18n imports without Qt (the MCP process)
        locale_name = QLocale.system().name()  # e.g. "ru_RU", "zh_CN"
        code = locale_name.split("_")[0].lower()
        if code in SUPPORTED_LANGUAGES:
            return code
        if code.startswith("zh"):
            return "zh"
        if code == "fil" and "tl" in SUPPORTED_LANGUAGES:  # Windows reports Filipino as fil_PH
            return "tl"
    except Exception:
        pass
    return "en"
    


# ---------------------------------------------------------------------------
# The active UI language for code that has no window of its own: the
# scenario runner's log, e-mail notifications, scheduler errors, the
# headless run. The window sets it (and again on a language switch); a
# headless run sets it from --lang or the saved setting.
# ---------------------------------------------------------------------------
_active = {"code": "en", "texts": None}


def set_active_language(code: str):
    _active["code"] = code if code in SUPPORTED_LANGUAGES else "en"
    _active["texts"] = load_translations(_active["code"])


def active_language() -> str:
    return _active["code"]


def text(key: str, **values) -> str:
    """The key's text in the active language; {placeholders} filled from values."""
    if _active["texts"] is None:
        set_active_language(_active["code"])
    s = _active["texts"].get(key, key)
    if values:
        try:
            return s.format(**values)
        except (KeyError, IndexError, ValueError):
            return s
    return s


def saved_language(cli_lang: str = None) -> str:
    """--lang, else the language saved by the window, else the system's."""
    if cli_lang in SUPPORTED_LANGUAGES:
        return cli_lang
    try:
        from PyQt6.QtCore import QSettings
        from .config import SETTINGS_PATH
        value = QSettings(SETTINGS_PATH, QSettings.Format.IniFormat).value("profile/language")
        if value in SUPPORTED_LANGUAGES:
            return value
    except Exception:
        pass
    return detect_system_language()
