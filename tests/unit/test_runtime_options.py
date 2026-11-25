import pytest

from src.core import runtime_options as ro


def test_parse_all_options():
    o = ro.parse_args([
        "--project", "P", "--scenario", "last", "--page", "database", "--lang", "ru", "--theme", "dark",
        "--window", "maximized", "--screen", "1", "--browser-fullscreen", "--env", "dev",
        "--user-agent", "UA/1", "--proxy-server", "127.0.0.1:8888", "--remote-debugging-port", "9222",
        "--ignore-certificate-errors", "--disable-gpu", "--chromium-flags", "--a --b=1", "--dev", "--mcp", "off",
    ])
    assert (o.project, o.scenario, o.page, o.lang, o.theme) == ("P", "last", "database", "ru", "dark")
    assert (o.window, o.screen, o.browser_fullscreen, o.env) == ("maximized", 1, True, "dev")
    assert (o.user_agent, o.proxy_server, o.remote_debugging_port) == ("UA/1", "127.0.0.1:8888", 9222)
    assert o.ignore_certificate_errors and o.disable_gpu and o.dev and o.mcp == "off"
    assert o.chromium_flags == "--a --b=1"


def test_unknown_arguments_do_not_abort_startup():
    o = ro.parse_args(["--project", "P", "-platform", "offscreen", "--future-option", "x"])
    assert o.project == "P"
    assert "--future-option" in o.unknown


def test_chromium_environment():
    o = ro.parse_args(["--proxy-server", "h:1", "--ignore-certificate-errors", "--disable-gpu",
                       "--chromium-flags", "--x --y", "--remote-debugging-port", "9333"])
    env = {"QTWEBENGINE_CHROMIUM_FLAGS": "--no-sandbox"}
    ro.apply_environment(o, env)
    assert env["QTWEBENGINE_CHROMIUM_FLAGS"] == "--no-sandbox --proxy-server=h:1 --ignore-certificate-errors --disable-gpu --x --y"
    assert env["QTWEBENGINE_REMOTE_DEBUGGING"] == "9333"


def test_no_options_leaves_environment_alone():
    env = {}
    ro.apply_environment(ro.parse_args([]), env)
    assert env == {}


@pytest.fixture(autouse=True)
def _reset_global_options():
    yield
    ro.OPTIONS.__dict__.update(ro.RuntimeOptions().__dict__)
