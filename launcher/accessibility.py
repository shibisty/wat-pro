# -- copy of src/core/accessibility.py (the launcher never imports the program); keep them identical --
"""
Accessibility settings — set in the launcher (first start, Settings →
Accessibility), applied to the launcher itself and passed to the program on
its command line like the other launch options:

    --ui-scale 1.5        everything 1.5× bigger (Qt scale factor)
    --high-contrast       high-contrast colours (black/white/yellow, or
                          white/black/blue in the light theme)
    --focus-highlight     a thick frame around the focused control
    --reduce-motion       no UI animations (menus, tooltips, the tour)

Plus, always on: icon-only buttons get an accessible name (from their
tooltip) for screen readers — Windows Narrator, NVDA.

The program and the launcher each have their own copy of this file
(src/core/accessibility.py, launcher/accessibility.py — the launcher never
imports the program); tests check the two stay the same.
"""

SCALES = (1.0, 1.25, 1.5, 1.75, 2.0)
DEFAULTS = {"ui_scale": 1.0, "high_contrast": False, "focus_highlight": False, "reduce_motion": False}

# applied in place over the normal palettes (theming.THEMES) when high contrast is on
HIGH_CONTRAST = {
    "dark": {
        "bg": "#000000", "surface": "#000000", "surface_alt": "#0a0a0a", "border": "#ffffff",
        "text": "#ffffff", "text_secondary": "#ffffff",
        "primary": "#ffd400", "primary_hover": "#ffe55c", "primary_pressed": "#e6bf00", "primary_contrast": "#000000",
        "success": "#3dff6e", "success_bg": "#002b0d", "error": "#ff6b6b", "error_bg": "#330000", "warning": "#ffb000",
        "hover": "#1f1f1f", "chrome_bar": "#000000", "chrome_field": "#000000",
        "appbar_bg": "#000000", "appbar_text": "#ffffff", "appbar_border": "#ffffff",
        "appbar_hover": "#333333", "appbar_pressed": "#4d4d4d", "canvas_bg": "#000000",
        "code_bg": "#000000", "code_text": "#ffffff", "code_tag": "#5cc8ff", "code_attr": "#ffd400",
        "code_value": "#9dff9d", "code_comment": "#c0c0c0", "code_linenum_bg": "#000000", "code_linenum_text": "#ffffff",
    },
    "light": {
        "bg": "#ffffff", "surface": "#ffffff", "surface_alt": "#ffffff", "border": "#000000",
        "text": "#000000", "text_secondary": "#000000",
        "primary": "#0000c0", "primary_hover": "#000090", "primary_pressed": "#000070", "primary_contrast": "#ffffff",
        "success": "#006400", "success_bg": "#e6ffe6", "error": "#b00000", "error_bg": "#ffe6e6", "warning": "#8a4b00",
        "hover": "#e6e6e6", "chrome_bar": "#ffffff", "chrome_field": "#ffffff",
        "appbar_bg": "#000000", "appbar_text": "#ffffff", "appbar_border": "#ffffff",
        "appbar_hover": "#333333", "appbar_pressed": "#4d4d4d", "canvas_bg": "#ffffff",
        "code_bg": "#ffffff", "code_text": "#000000", "code_tag": "#0000c0", "code_attr": "#7a3e00",
        "code_value": "#8b0000", "code_comment": "#005000", "code_linenum_bg": "#ffffff", "code_linenum_text": "#000000",
    },
}

CURRENT = dict(DEFAULTS)  # what this process runs with


def normalize(values) -> dict:
    out = dict(DEFAULTS)
    for key in DEFAULTS:
        if values and key in values and values[key] is not None:
            out[key] = values[key]
    try:
        scale = float(out["ui_scale"])
    except (TypeError, ValueError):
        scale = 1.0
    out["ui_scale"] = min(SCALES, key=lambda s: abs(s - scale))
    for key in ("high_contrast", "focus_highlight", "reduce_motion"):
        out[key] = bool(out[key])
    return out


def to_args(values) -> list:
    """Command-line arguments for the program."""
    v = normalize(values)
    args = []
    if v["ui_scale"] != 1.0:
        args += ["--ui-scale", f"{v['ui_scale']:g}"]
    for key, arg in (("high_contrast", "--high-contrast"), ("focus_highlight", "--focus-highlight"),
                     ("reduce_motion", "--reduce-motion")):
        if v[key]:
            args.append(arg)
    return args


def set_current(values):
    CURRENT.clear()
    CURRENT.update(normalize(values))
    return CURRENT


def apply_environment(environ=None):
    """Before the QApplication exists: the UI scale."""
    import os
    environ = os.environ if environ is None else environ
    if CURRENT["ui_scale"] != 1.0:
        environ["QT_SCALE_FACTOR"] = f"{CURRENT['ui_scale']:g}"
        environ.pop("QT_AUTO_SCREEN_SCALE_FACTOR", None)


def apply_palettes(themes: dict):
    """High contrast: overwrite the normal palettes in place (every
    stylesheet and painted colour then follows)."""
    if not CURRENT["high_contrast"]:
        return
    for name, colors in HIGH_CONTRAST.items():
        if name in themes:
            themes[name].update(colors)


def extra_qss(colors: dict) -> str:
    """Added at the end of the stylesheet: the focus frame."""
    if not (CURRENT["focus_highlight"] or CURRENT["high_contrast"]):
        return ""
    focus = colors.get("primary", "#ffd400")
    return (
        "\nQPushButton:focus, QToolButton:focus, QLineEdit:focus, QPlainTextEdit:focus, QTextEdit:focus, "
        "QComboBox:focus, QSpinBox:focus, QListWidget:focus, QTreeWidget:focus, QTableWidget:focus, "
        "QTabBar::tab:focus, QCheckBox:focus, QRadioButton:focus "
        f"{{ border: 3px solid {focus}; }}\n"
        f"QCheckBox:focus, QRadioButton:focus {{ padding: 2px; }}\n"
    )


def apply_app(app):
    """After the QApplication exists: animations off for reduce motion."""
    from PyQt6.QtCore import Qt
    from PyQt6.QtWidgets import QApplication
    if CURRENT["reduce_motion"]:
        for effect in (Qt.UIEffect.UI_AnimateMenu, Qt.UIEffect.UI_FadeMenu, Qt.UIEffect.UI_AnimateCombo,
                       Qt.UIEffect.UI_AnimateTooltip, Qt.UIEffect.UI_FadeTooltip, Qt.UIEffect.UI_AnimateToolBox):
            QApplication.setEffectEnabled(effect, False)


def name_icon_buttons(root):
    """Screen readers say nothing useful for "🔄" or "⏺": give every button
    whose text is only symbols an accessible name from its tooltip."""
    from PyQt6.QtWidgets import QAbstractButton
    for button in root.findChildren(QAbstractButton):
        text = (button.text() or "").replace("&", "")
        has_words = any(ch.isalpha() for ch in text)
        tip = (button.toolTip() or "").strip()
        if not has_words and tip:
            button.setAccessibleName(tip.split("\n")[0])
