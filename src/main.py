"""
Application entry point.

Normal (GUI) run — normally started by the launcher with a project:
    python run.py --project <project-id>
    (without --project: the last opened project)

Headless run of a single scenario (invoked by Windows Task Scheduler,
see scheduler/task_scheduler_bridge.py):
    python run.py --project <project-id> --run-scenario <scenario-id>
    (tasks created before projects have no --project: the project is
    found by the scenario id)
"""

import sys

from .core.config import APP_NAME, APP_FULL_NAME, ICON_PATH


def _open_dev_console():
    """--dev in a windowed (no console) build: attach a console window so
    the log printed to stdout is visible."""
    if sys.platform != "win32":
        return
    try:
        import ctypes
        if ctypes.windll.kernel32.GetConsoleWindow() == 0:
            ctypes.windll.kernel32.AllocConsole()
            sys.stdout = open("CONOUT$", "w", encoding="utf-8", buffering=1)
            sys.stderr = sys.stdout
    except Exception:
        pass


def run_gui(opts):
    from PyQt6.QtWidgets import QApplication
    from PyQt6.QtGui import QIcon
    from .ui.shell import AppShell
    from .core.single_instance import SingleInstance, bring_to_front

    if opts.dev:
        _open_dev_console()
    app = QApplication(sys.argv)
    from .core import accessibility, theming
    accessibility.apply_palettes(theming.THEMES)  # high contrast, before any stylesheet
    accessibility.apply_app(app)
    app.setApplicationName(APP_NAME)
    app.setApplicationDisplayName(APP_FULL_NAME)
    app.setWindowIcon(QIcon(ICON_PATH))

    # the launcher always passes --project: check before building the window
    if opts.project and SingleInstance(opts.project).notify_running_instance():
        sys.exit(0)

    win = AppShell(project_id=opts.project, options=opts)
    instance = SingleInstance(win.project_id, app)
    if not opts.project and instance.notify_running_instance():
        sys.exit(0)
    instance.listen()
    instance.activationRequested.connect(lambda: bring_to_front(win))
    from .core.single_instance import announce_program_running
    running_marker = announce_program_running(app)  # noqa: F841 — keeps the launcher from updating app/
    if opts.mcp != "off":  # Claude (wat_mcp) can reach this window — see src/mcp/
        from .mcp.live_bridge import LiveBridge
        win.mcp_bridge = LiveBridge(win, win.project_id, app)
        win.mcp_bridge.listen()
    win.show_with_options()
    sys.exit(app.exec())


def run_headless(scenario_id: str, project_id: str = None, opts_env: str = None, lang: str = None):
    """
    Opens the scenario's URL, runs its steps through the same
    ScenarioRunner as the interactive editor, writes collect results to
    the DB, updates the last-run status in cron_jobs, and (if configured)
    sends an e-mail notification about success/failure.

    Like the interactive run (see ScenarioMixin._start_fresh_session), it
    uses an off-the-record profile — every run (even in a separate
    process, like here) gets a clean session with no cookies/cache from
    last time. This matters for headless mode too: a regular
    defaultProfile stores data on disk between separate process runs, so
    without an explicit off-the-record profile you could still hit
    "already in the cart" on a repeat scheduled run.
    """
    from PyQt6.QtCore import QUrl
    from PyQt6.QtWebEngineWidgets import QWebEngineView
    from PyQt6.QtWidgets import QApplication

    from .core.scenario_runner import ScenarioRunner
    from .core.i18n import ACCEPT_LANGUAGE_MAP, NAVIGATOR_LOCALE_MAP, set_active_language, saved_language, text as _t
    from .core import project_context
    from .data import database, scenarios_repo, collected_data_repo, cron_jobs_repo, projects_repo, migrations
    from .notifications import email_notifier
    from .web.page import LoggingWebPage, HeaderInterceptor, configure_profile

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    set_active_language(saved_language(lang))  # the run log and the e-mail
    from .core.single_instance import announce_program_running
    running_marker = announce_program_running(app)  # noqa: F841

    conn = database.ensure_ready()
    migrations.migrate_to_projects(conn, "My scenarios")
    if not project_id or not projects_repo.get_project(project_id):
        project_id = projects_repo.find_project_for_scenario(scenario_id)
    if not project_id:
        print(_t("log_headless_scenario_no_project", id=scenario_id), file=sys.stderr)
        sys.exit(1)
    project_context.set_current(project_id)
    scenario = scenarios_repo.get_scenario(scenario_id)
    if not scenario:
        print(_t("log_headless_scenario_not_found", id=scenario_id), file=sys.stderr)
        sys.exit(1)

    # off-the-record, or a throw-away named profile when the scenario has
    # extensions (web/extension_session.py)
    from .web.extension_session import ExtensionSession, purge_stale
    purge_stale()
    ext_session = ExtensionSession(project_id, scenario)
    profile = ext_session.create_profile()
    interceptor = HeaderInterceptor()
    configure_profile(profile, interceptor, ACCEPT_LANGUAGE_MAP["en"], NAVIGATOR_LOCALE_MAP["en"], "light")

    view = QWebEngineView()
    page = LoggingWebPage(profile, view, lambda *a: None)
    view.setPage(page)

    def on_bridge_insert(data):
        collected_data_repo.insert_row(conn, scenario_id, data)

    page.bridge.dataInserted.connect(on_bridge_insert)
    view.setFixedSize(scenario.get("width", 1366), scenario.get("height", 768))
    # A never-shown QWebEngineView has NO render size: the page then sees
    # window.innerWidth/innerHeight = 0×0 and responsive sites lay out for
    # a zero-size window. "Shown, but not on screen" gives the page the
    # scenario's real viewport without any window popping up.
    from PyQt6.QtCore import Qt
    view.setAttribute(Qt.WidgetAttribute.WA_DontShowOnScreen, True)
    view.show()
    # Zoom is purely a visual scale for viewing with your own eyes (see
    # web/zoomable_canvas.py) — there's nothing to display in headless
    # mode, and applying zoomFactor would distort
    # window.innerWidth/innerHeight and end up testing a different
    # viewport than the one the scenario specifies — so it's deliberately
    # not applied here.
    log_lines = []

    def log(text, level="info"):
        log_lines.append(f"[{level}] {text}")
        print(text)

    def on_collect(index, step, result):
        text = "" if result is None else str(result)
        collected_data_repo.insert_row(conn, scenario_id, text)

    def finish(success):
        for job in cron_jobs_repo.list_jobs(conn):
            if job["scenario_id"] == scenario_id:
                cron_jobs_repo.report_run_result(conn, job["task_name"], success)

        details = "\n".join(log_lines[-20:])
        try:
            email_notifier.send_notification(conn, scenario["name"], success, details)
        except Exception as e:
            print(_t("log_headless_notify_failed", error=e), file=sys.stderr)

        conn.close()
        code = 0 if success else 1  # exit code = result, so Task Scheduler (and tests/CI) see a failed run

        def save_and_exit():
            ext_session.harvest()
            app.exit(code)

        if ext_session.uses_extensions:
            # chrome.storage writes reach the disk a moment after the last step
            from PyQt6.QtCore import QTimer
            QTimer.singleShot(700, save_and_exit)
        else:
            save_and_exit()

    def on_load_finished(ok):
        # only the START page starts the run: later loads (a link a step
        # clicks, a reload after switching to mobile) belong to the run
        try:
            view.page().loadFinished.disconnect(on_load_finished)
        except (TypeError, RuntimeError):
            pass
        if not ok:
            log(_t("log_headless_load_failed"), "error")
            finish(False)
            return
        runner = ScenarioRunner(view.page())

        def on_viewport(spec):
            from .web.emulation import apply_profile
            view.setFixedSize(spec["width"], spec["height"])
            apply_profile(profile, spec["mobile"], spec["user_agent"])

        runner.run(
            scenario["steps"],
            on_viewport=on_viewport,
            variables=var_values,
            secrets=variables_repo.secret_names(var_group),
            on_log=log,
            on_collect=on_collect,
            on_finished=finish,
            start_message=_t("log_headless_run_named", name=scenario['name']),
        )

    # {{name}} variables: --env (the scheduler / launcher), else the scenario's
    # group, else the project's default group
    from .data import variables_repo
    from .core.variables import substitute
    env_missing = bool(opts_env) and variables_repo.find_group(variables_repo.load(project_id), opts_env) is None
    var_group, var_values = variables_repo.resolve(project_id, scenario, None if env_missing else opts_env)
    if env_missing:
        log(_t("log_headless_env_missing", name=opts_env), "error")
    elif var_group is not None:
        log(_t("vars_log_group", name=var_group['name'], count=len(var_values)))
    url = substitute((scenario.get("url") or "").strip(), var_values)

    def open_start_page(loaded=(), errors=()):
        for entry, _info in loaded:
            log(_t("ext_log_loaded", name=entry['name']))
        for entry, message in errors:
            log(_t("ext_log_failed", name=entry['name'] if entry else '?', error=message), "error")
        if env_missing:
            finish(False)  # a scheduled run against the wrong environment is worse than none
            return
        if not url:
            log(_t("log_headless_no_url"), "error")
            finish(False)
            return
        full = url if url.startswith(("http://", "https://")) else "https://" + url
        view.page().loadFinished.connect(on_load_finished)
        view.load(QUrl(full))

    ext_session.ready.connect(open_start_page)
    ext_session.start()

    sys.exit(app.exec())


def main(argv=None):
    from .core import runtime_options
    from . import project_cli

    argv = sys.argv[1:] if argv is None else argv
    if project_cli.is_command(argv):  # the launcher asking about projects: no window
        sys.exit(project_cli.main(argv))
    from .mcp import server as mcp_server
    if mcp_server.is_request_mode(argv):  # one MCP request from the launcher's wat_mcp: no window
        sys.exit(mcp_server.main_request(argv))

    opts = runtime_options.parse_args(argv, APP_FULL_NAME)
    runtime_options.apply_environment(opts)  # Chromium flags: before QApplication

    if opts.run_scenario is not None:
        run_headless(opts.run_scenario, opts.project, opts.env, opts.lang)
    else:
        run_gui(opts)


if __name__ == "__main__":
    main()
