"""
Mobile / desktop view for a scenario step ("kind": "viewport") — so one
scenario can check the site as a phone and as a desktop in a single run:

    {"kind": "viewport", "width": 390, "height": 844, "mobile": true,
     "user_agent": "", "reload": true}

What switching does:
  * the page's viewport = width×height (the browser widget is resized; the
    page sees that window.innerWidth/innerHeight, media queries follow);
  * mobile: a phone User-Agent (or the step's own) for the requests and
    navigator.userAgent, and touch input as pages detect it —
    navigator.maxTouchPoints, 'ontouchstart' in window, matchMedia
    '(pointer: coarse)', '(hover: none)', '(any-pointer: coarse)';
  * desktop: the browser's own User-Agent, no touch;
  * reload (default for a mobile↔desktop change): the page is loaded again —
    servers and scripts usually pick the mobile/desktop layout on load,
    and the touch overrides apply to new documents.
Qt WebEngine has no device emulation API, so touch is emulated with a
script injected before the page's own (a QWebEngineScript of the profile).
"""

from PyQt6.QtWebEngineCore import QWebEngineScript

SCRIPT_NAME = "wat-mobile-emulation"

MOBILE_UA = ("Mozilla/5.0 (Linux; Android 14; Pixel 8) AppleWebKit/537.36 (KHTML, like Gecko) "
             "Chrome/140.0.0.0 Mobile Safari/537.36")

PRESETS = {  # key: (width, height, mobile)
    "mobile_s": (320, 568, True),
    "mobile_m": (375, 667, True),
    "mobile_l": (414, 896, True),
    "iphone_15": (393, 852, True),
    "tablet": (768, 1024, True),
    "laptop": (1366, 768, False),
    "desktop": (1920, 1080, False),
}

TOUCH_JS = r"""
(() => {
  if (window.__watMobile) return; window.__watMobile = true;
  try { Object.defineProperty(Navigator.prototype, 'maxTouchPoints', {get: () => 5, configurable: true}); } catch (e) {}
  try { if (!('ontouchstart' in window)) window.ontouchstart = null; } catch (e) {}
  try { if (!('ontouchstart' in document.documentElement)) document.documentElement.ontouchstart = null; } catch (e) {}
  const real = window.matchMedia ? window.matchMedia.bind(window) : null;
  if (!real) return;
  const fake = {
    '(pointer: coarse)': true, '(pointer:coarse)': true, '(pointer: fine)': false, '(pointer:fine)': false,
    '(any-pointer: coarse)': true, '(any-pointer:coarse)': true, '(any-pointer: fine)': false,
    '(hover: none)': true, '(hover:none)': true, '(hover: hover)': false, '(hover:hover)': false,
    '(any-hover: none)': true, '(any-hover: hover)': false,
  };
  window.matchMedia = function (query) {
    const key = String(query).trim().toLowerCase();
    if (!(key in fake)) return real(query);
    const result = real(query);
    try { Object.defineProperty(result, 'matches', {get: () => fake[key]}); } catch (e) {}
    return result;
  };
})();
"""


def normalize(step: dict) -> dict:
    """Fills width/height/mobile from "preset" and defaults."""
    out = dict(step)
    preset = PRESETS.get(out.get("preset") or "")
    if preset:
        out.setdefault("width", preset[0])
        out.setdefault("height", preset[1])
        out.setdefault("mobile", preset[2])
    out["width"] = int(out.get("width") or 1366)
    out["height"] = int(out.get("height") or 768)
    out["mobile"] = bool(out.get("mobile", False))
    out["user_agent"] = (out.get("user_agent") or "").strip()
    out["reload"] = bool(out.get("reload", True))
    return out


def describe(step: dict) -> str:
    s = normalize(step)
    icon = "📱" if s["mobile"] else "🖥"
    return f"{icon} {s['width']}×{s['height']}" + (" ⟳" if s["reload"] else "")


def is_mobile(profile) -> bool:
    return any(s.name() == SCRIPT_NAME for s in profile.scripts().toList())


def apply_profile(profile, mobile: bool, user_agent: str = ""):
    """User-Agent and touch emulation of a profile. The browser's own UA is
    remembered on the profile the first time, to go back to desktop."""
    if profile.property("watDesktopUA") is None:
        profile.setProperty("watDesktopUA", profile.httpUserAgent())
    desktop_ua = profile.property("watDesktopUA")
    ua = user_agent or (MOBILE_UA if mobile else desktop_ua)
    if profile.httpUserAgent() != ua:
        profile.setHttpUserAgent(ua)
    scripts = profile.scripts()
    for s in scripts.toList():
        if s.name() == SCRIPT_NAME:
            scripts.remove(s)
    if mobile:
        script = QWebEngineScript()
        script.setName(SCRIPT_NAME)
        script.setInjectionPoint(QWebEngineScript.InjectionPoint.DocumentCreation)
        script.setWorldId(QWebEngineScript.ScriptWorldId.MainWorld)
        script.setRunsOnSubFrames(True)
        script.setSourceCode(TOUCH_JS)
        scripts.insert(script)
