import pathlib

import pytest

from src.core import accessibility as a11y
from src.core import runtime_options

ROOT = pathlib.Path(__file__).resolve().parents[2]


@pytest.fixture(autouse=True)
def reset():
    yield
    a11y.set_current({})


def test_normalize_and_args():
    assert a11y.normalize(None) == a11y.DEFAULTS
    v = a11y.normalize({"ui_scale": "1.4", "high_contrast": 1, "junk": 5})
    assert v["ui_scale"] == 1.5 and v["high_contrast"] is True and "junk" not in v
    assert a11y.to_args({}) == []
    assert a11y.to_args({"ui_scale": 2, "high_contrast": True, "focus_highlight": True, "reduce_motion": True}) == \
        ["--ui-scale", "2", "--high-contrast", "--focus-highlight", "--reduce-motion"]


def test_program_parses_what_the_launcher_passes():
    args = a11y.to_args({"ui_scale": 1.25, "high_contrast": True, "reduce_motion": True})
    opts = runtime_options.parse_args(["--project", "p", *args])
    assert (opts.ui_scale, opts.high_contrast, opts.focus_highlight, opts.reduce_motion) == (1.25, True, False, True)
    env = {}
    runtime_options.apply_environment(opts, env)
    assert env["QT_SCALE_FACTOR"] == "1.25" and a11y.CURRENT["high_contrast"] is True
    runtime_options.parse_args([])


def test_palettes_and_focus_qss():
    themes = {"light": {"text": "#123", "primary": "#1976d2"}, "dark": {"text": "#eee", "primary": "#90caf9"}}
    a11y.set_current({})
    a11y.apply_palettes(themes)
    assert themes["dark"]["text"] == "#eee" and a11y.extra_qss(themes["dark"]) == ""
    a11y.set_current({"high_contrast": True})
    a11y.apply_palettes(themes)
    assert themes["dark"]["bg"] == "#000000" and themes["light"]["text"] == "#000000"
    assert "3px solid #ffd400" in a11y.extra_qss(themes["dark"])
    # every colour key the program's themes use is covered
    from src.core.theming import THEMES
    for name in ("light", "dark"):
        assert set(a11y.HIGH_CONTRAST[name]) >= set(THEMES[name]) - {"name"}


def test_stylesheet_gets_the_focus_frame():
    from src.core.theming import build_stylesheet
    a11y.set_current({"focus_highlight": True})
    assert "QPushButton:focus" in build_stylesheet("light")
    a11y.set_current({})
    assert "QPushButton:focus, QToolButton:focus" not in build_stylesheet("light")


def test_launcher_copies_are_identical():
    """The launcher never imports the program: same logic, separate files."""
    src = (ROOT / "src" / "core" / "accessibility.py").read_text(encoding="utf-8")
    launcher = (ROOT / "launcher" / "accessibility.py").read_text(encoding="utf-8")
    assert launcher.split("\n", 1)[1] == src
    assert (ROOT / "src" / "widgets" / "tour.py").read_text(encoding="utf-8") == \
        (ROOT / "launcher" / "tour.py").read_text(encoding="utf-8")
