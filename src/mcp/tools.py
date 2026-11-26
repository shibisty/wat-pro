"""
The tools wat_mcp gives Claude.

Data tools work on the project files directly (no window needed):
    list_projects, list_scenarios, get_scenario, save_scenario,
    list_variables, get_collected_data, run_scenario (a headless run, the
    way Task Scheduler runs it)
Live tools work in an OPEN WAT Pro window (live_protocol.py):
    live_windows, live_status, live_navigate, live_run_js, live_get_html,
    live_screenshot, live_get_log, live_open_scenario, live_play_scenario
A live tool's project_id may be left out when exactly one window is open.

A handler returns a JSON-able value (sent as text) or Image(...); it raises
ToolError for a problem Claude should see and correct.
"""

import json
import os
import subprocess
import sys

from . import live_protocol
from .live_protocol import LiveError


class ToolError(Exception):
    pass


class Image:
    def __init__(self, png_base64, note=""):
        self.data = png_base64
        self.note = note


# ---------------- helpers ----------------

def _projects_repo():
    from ..data import projects_repo
    return projects_repo


def _require_project(project_id):
    if not project_id:
        raise ToolError("project_id is required (see list_projects)")
    p = _projects_repo().get_project(project_id)
    if p is None:
        raise ToolError(f"no project {project_id!r} (see list_projects)")
    from ..core import project_context
    project_context.set_current(project_id)  # scenarios_repo etc. work on the current project
    return p


def _scenario(project_id, scenario_id):
    from ..data import scenarios_repo
    _require_project(project_id)
    s = scenarios_repo.get_scenario(scenario_id) if scenario_id else None
    if s is None:
        raise ToolError(f"no scenario {scenario_id!r} in project {project_id} (see list_scenarios)")
    return s


def program_argv(*args):
    """The program, to run a scenario headless: the exe next to wat_mcp.exe,
    or run.py of this checkout."""
    if getattr(sys, "frozen", False):
        here = os.path.dirname(sys.executable)
        for name in ("wat_pro.exe", "WAT Pro.exe", "wat_pro", "WAT Pro"):
            path = os.path.join(here, name)
            if os.path.exists(path):
                return [path, *args]
        raise ToolError("the WAT Pro program was not found next to wat_mcp")
    from ..core.launch import RUN_PY
    return [sys.executable, RUN_PY, *args]


def _open_windows():
    return [p for p in _projects_repo().list_projects() if live_protocol.is_open(p["id"])]


def _window(project_id):
    if project_id:
        _require_project(project_id)
        return project_id
    open_ = _open_windows()
    if not open_:
        raise ToolError("no WAT Pro window is open — open a project in WAT Pro first "
                        "(or start it with the launcher)")
    if len(open_) > 1:
        names = ", ".join(f"{p['name']} ({p['id']})" for p in open_)
        raise ToolError(f"several windows are open, pass project_id: {names}")
    return open_[0]["id"]


def _live(project_id, method, params=None, timeout=30.0):
    pid = _window(project_id)
    try:
        return live_protocol.call(pid, method, params or {}, timeout=timeout)
    except LiveError as e:
        if e.code == "not_running":
            raise ToolError("that project is not open in a WAT Pro window (or it was started with --mcp off)")
        raise ToolError(f"{e.code}: {e.message}")


# ---------------- data tools ----------------

def list_projects(args):
    out = []
    for p in _projects_repo().list_projects():
        out.append({"id": p["id"], "name": p["name"], "description": p.get("description", ""),
                    "scenario_count": p.get("scenario_count", 0), "last_opened_at": p.get("last_opened_at"),
                    "open_in_window": live_protocol.is_open(p["id"])})
    return out


def list_scenarios(args):
    from ..data import scenarios_repo
    _require_project(args.get("project_id"))
    out = []
    for item in scenarios_repo.list_scenarios():
        s = scenarios_repo.get_scenario(item["id"]) or {}
        out.append({"id": item["id"], "name": item["name"], "url": item.get("url", ""),
                    "steps": len(s.get("steps", [])), "updated_at": item.get("updated_at"),
                    "variable_group": s.get("variable_group")})
    return out


def get_scenario(args):
    return _scenario(args.get("project_id"), args.get("scenario_id"))


def _check_steps(steps):
    if not isinstance(steps, list):
        raise ToolError("steps must be a list of step objects")
    for i, st in enumerate(steps):
        if not isinstance(st, dict):
            raise ToolError(f"step {i + 1} is not an object")
        if st.get("kind") == "viewport":
            from ..web.emulation import PRESETS
            if st.get("preset") not in PRESETS and not (isinstance(st.get("width"), int)
                                                        and isinstance(st.get("height"), int)):
                raise ToolError(f"step {i + 1}: a viewport step needs \"preset\" ({', '.join(PRESETS)}) "
                                "or integer \"width\" and \"height\"")
            continue
        if st.get("kind") != "recorder" and not isinstance(st.get("js"), str):
            raise ToolError(f"step {i + 1}: \"js\" (string) is required")
        for key in ("expected", "wait_for_selector", "save_as"):
            if key in st and not isinstance(st[key], str):
                raise ToolError(f"step {i + 1}: \"{key}\" must be a string")


def save_scenario(args):
    from ..data import scenarios_repo
    pid = args.get("project_id")
    _require_project(pid)
    sid = args.get("scenario_id")
    steps = args.get("steps")
    if steps is not None:
        _check_steps(steps)
    size = {k: int(args[k]) for k in ("width", "height") if args.get(k) is not None}
    if sid:
        current = _scenario(pid, sid)
        scenarios_repo.update_scenario(
            sid, args.get("name") or current["name"],
            steps if steps is not None else current["steps"],
            url=args["url"] if args.get("url") is not None else current.get("url", ""),
            width=size.get("width", current.get("width", 1366)),
            height=size.get("height", current.get("height", 768)),
            zoom_auto=current.get("zoom_auto", True), zoom_percent=current.get("zoom_percent", 100))
        created = False
    else:
        name = (args.get("name") or "").strip()
        if not name:
            raise ToolError("name is required for a new scenario")
        sid = scenarios_repo.create_scenario(name, steps or [], url=args.get("url") or "",
                                             width=size.get("width", 1366), height=size.get("height", 768))
        created = True
    if "variable_group" in args:
        scenarios_repo.set_variable_group(sid, args.get("variable_group") or None)
    result = {"scenario_id": sid, "created": created, "reloaded_in_window": False}
    # an open window showing this scenario would otherwise keep (and autosave) its old copy
    if live_protocol.is_open(pid):
        try:
            status = live_protocol.call(pid, "status", timeout=5)
            if status.get("scenario_id") == sid and not status.get("scenario_running"):
                live_protocol.call(pid, "open_scenario", {"scenario_id": sid}, timeout=10)
                result["reloaded_in_window"] = True
        except LiveError:
            pass
    return result


def list_variables(args):
    from ..data import variables_repo
    pid = args.get("project_id")
    _require_project(pid)
    data = variables_repo.load(pid)
    groups = []
    for g in data["groups"]:
        groups.append({"id": g["id"], "name": g["name"], "default": g["id"] == data["default_group"],
                       "variables": [{"key": v["key"], "enabled": v["enabled"], "secret": v["secret"],
                                      "value": "••••" if v["secret"] else v["value"]} for v in g["variables"]]})
    return {"groups": groups,
            "usage": "{{name}} = the value as is; {{json:name}} = a quoted JS string; "
                     "a step's \"save_as\": \"name\" stores its result for the next steps"}


def get_collected_data(args):
    from ..data import database, collected_data_repo
    pid = args.get("project_id")
    _require_project(pid)
    limit = max(1, min(int(args.get("limit") or 100), 5000))
    conn = database.ensure_ready()
    try:
        rows = collected_data_repo.list_rows(conn, args.get("scenario_id") or None, project_id=pid)
    finally:
        conn.close()
    return {"total": len(rows), "rows": rows[:limit]}


def run_scenario(args):
    pid = args.get("project_id")
    scenario = _scenario(pid, args.get("scenario_id"))
    argv = program_argv("--project", pid, "--run-scenario", scenario["id"])
    if args.get("env"):
        argv += ["--env", str(args["env"])]
    timeout = max(10, min(int(args.get("timeout_s") or 600), 3600))
    from ..data import database, collected_data_repo
    conn = database.ensure_ready()
    try:
        before = {r["row_id"] for r in collected_data_repo.list_rows(conn, scenario["id"], project_id=pid)}
    finally:
        conn.close()
    kwargs = {"capture_output": True, "text": True, "encoding": "utf-8", "errors": "replace", "timeout": timeout}
    if sys.platform == "win32":
        kwargs["creationflags"] = subprocess.CREATE_NO_WINDOW
    try:
        proc = subprocess.run(argv, **kwargs)
    except subprocess.TimeoutExpired:
        raise ToolError(f"the run took longer than {timeout} s and was stopped")
    conn = database.ensure_ready()
    try:
        new_rows = [r for r in collected_data_repo.list_rows(conn, scenario["id"], project_id=pid)
                    if r["row_id"] not in before]
    finally:
        conn.close()
    log = [ln for ln in (proc.stdout or "").splitlines() if ln.strip()]
    return {"success": proc.returncode == 0, "exit_code": proc.returncode,
            "log": log[-300:], "collected": list(reversed(new_rows))}


# ---------------- live tools ----------------

def live_windows(args):
    out = []
    for p in _open_windows():
        try:
            out.append(live_protocol.call(p["id"], "status", timeout=5))
        except LiveError:
            continue
    return out


def live_status(args):
    return _live(args.get("project_id"), "status")


def live_navigate(args):
    t = int(args.get("timeout_s") or 30)
    return _live(args.get("project_id"), "navigate", {"url": args.get("url"), "timeout_ms": t * 1000}, t + 10)


def live_run_js(args):
    t = int(args.get("timeout_s") or 30)
    return _live(args.get("project_id"), "run_js",
                 {"code": args.get("code"), "await_promise": bool(args.get("await_promise")),
                  "timeout_ms": t * 1000}, t + 10)


def live_get_html(args):
    return _live(args.get("project_id"), "get_html", {"max_chars": args.get("max_chars") or 200000})


def live_screenshot(args):
    r = _live(args.get("project_id"), "screenshot")
    return Image(r["png_base64"], f"{r['width']}×{r['height']} px")


def live_get_log(args):
    return _live(args.get("project_id"), "get_log", {"limit": args.get("limit") or 100})


def live_open_scenario(args):
    return _live(args.get("project_id"), "open_scenario", {"scenario_id": args.get("scenario_id")})


def live_play_scenario(args):
    t = max(10, min(int(args.get("timeout_s") or 300), 3600))
    return _live(args.get("project_id"), "play_scenario",
                 {"scenario_id": args.get("scenario_id"), "timeout_ms": t * 1000}, t + 15)


# ---------------- schema ----------------

def _obj(props, required=()):
    return {"type": "object", "properties": props, "required": list(required), "additionalProperties": False}


PID = {"type": "string", "description": "Project id (list_projects)"}
PID_LIVE = {"type": "string", "description": "Project id of the window; optional when one window is open"}
SID = {"type": "string", "description": "Scenario id (list_scenarios)"}
STEP = {
    "type": "object",
    "description": "A JavaScript step ({js, ...}) or a view switch "
                   "({kind: \"viewport\", preset | width+height, mobile, user_agent, reload}) "
                   "to test mobile and desktop in one scenario",
    "properties": {
        "kind": {"type": "string", "enum": ["viewport"],
                 "description": "\"viewport\": switch the view (phone/desktop) from this step on"},
        "preset": {"type": "string", "description": "viewport: mobile_s, mobile_m, mobile_l, iphone_15, tablet, "
                                                    "laptop, desktop"},
        "width": {"type": "integer"},
        "height": {"type": "integer"},
        "mobile": {"type": "boolean", "description": "viewport: touch + mobile User-Agent"},
        "user_agent": {"type": "string"},
        "reload": {"type": "boolean", "description": "viewport: reload the page after switching (default true)"},
        "js": {"type": "string", "description": "JavaScript run in the page; its last expression is the result"},
        "expected": {"type": "string", "description": "If set, the result (as a string) must equal it or the run stops"},
        "collect": {"type": "boolean", "description": "Store the result in the project's collected data"},
        "save_as": {"type": "string", "description": "Store the result as variable {{name}} for the next steps"},
        "wait_for_selector": {"type": "string", "description": "CSS selector to wait for before the step"},
        "wait_timeout_ms": {"type": "integer"},
        "wait_for_navigation": {"type": "boolean"},
        "delay_ms": {"type": "integer", "description": "Pause after the step"},
        "notify": {"type": "boolean"},
    },
}

TOOLS = [
    ("list_projects", "List WAT Pro projects (id, name, scenario count, whether a window has it open).",
     _obj({}), list_projects, True),
    ("list_scenarios", "List the scenarios of a project.", _obj({"project_id": PID}, ["project_id"]),
     list_scenarios, True),
    ("get_scenario", "Get a scenario with all its steps (JS code, expectations, waits).",
     _obj({"project_id": PID, "scenario_id": SID}, ["project_id", "scenario_id"]), get_scenario, True),
    ("save_scenario",
     "Create a scenario (no scenario_id) or change one: name, start url, browser size, steps (replace all), "
     "variable_group. Steps run in order in a fresh browser session after the start url loads. "
     "{{name}} / {{json:name}} in steps and url are variables (list_variables). "
     "An open window showing the scenario reloads it.",
     _obj({"project_id": PID, "scenario_id": SID, "name": {"type": "string"},
           "url": {"type": "string"}, "width": {"type": "integer"}, "height": {"type": "integer"},
           "steps": {"type": "array", "items": STEP},
           "variable_group": {"type": ["string", "null"], "description": "Group id; null = project default"}},
          ["project_id"]), save_scenario, False),
    ("list_variables", "Variable groups of a project (secret values hidden) and how to use them in steps.",
     _obj({"project_id": PID}, ["project_id"]), list_variables, True),
    ("get_collected_data", "Results the project's scenarios stored (steps with collect, InsertToDB), newest first.",
     _obj({"project_id": PID, "scenario_id": SID, "limit": {"type": "integer"}}, ["project_id"]),
     get_collected_data, True),
    ("run_scenario",
     "Run a scenario headless (no window, like a scheduled run) and wait: success, log, newly collected rows.",
     _obj({"project_id": PID, "scenario_id": SID,
           "env": {"type": "string", "description": "Variable group name or id (default: the scenario's)"},
           "timeout_s": {"type": "integer"}}, ["project_id", "scenario_id"]), run_scenario, False),
    ("live_windows", "Open WAT Pro windows and what each shows (page, scenario, running or not).",
     _obj({}), live_windows, True),
    ("live_status", "What the window shows now: url, title, open scenario, whether it runs.",
     _obj({"project_id": PID_LIVE}), live_status, True),
    ("live_navigate", "Open a URL in the window's browser and wait for it to load.",
     _obj({"project_id": PID_LIVE, "url": {"type": "string"}, "timeout_s": {"type": "integer"}}, ["url"]),
     live_navigate, False),
    ("live_run_js",
     "Run JavaScript in the page open in the window (the page the user sees); returns the value of the last "
     "expression (JSON-able). await_promise=true waits for a Promise result. Use it to inspect the DOM, test "
     "selectors and try step code before saving it.",
     _obj({"project_id": PID_LIVE, "code": {"type": "string"}, "await_promise": {"type": "boolean"},
           "timeout_s": {"type": "integer"}}, ["code"]), live_run_js, False),
    ("live_get_html", "The current page's HTML (document.documentElement.outerHTML), cut at max_chars.",
     _obj({"project_id": PID_LIVE, "max_chars": {"type": "integer"}}), live_get_html, True),
    ("live_screenshot", "A PNG of the browser area of the window.", _obj({"project_id": PID_LIVE}),
     live_screenshot, True),
    ("live_get_log", "The window's log: scenario runs, page console messages.",
     _obj({"project_id": PID_LIVE, "limit": {"type": "integer"}}), live_get_log, True),
    ("live_open_scenario", "Open a scenario in the window's editor (re-reads it from disk).",
     _obj({"project_id": PID_LIVE, "scenario_id": SID}, ["scenario_id"]), live_open_scenario, False),
    ("live_play_scenario",
     "Run a scenario in the window, visibly, and wait for the end: success and the run's log.",
     _obj({"project_id": PID_LIVE, "scenario_id": SID, "timeout_s": {"type": "integer"}}),
     live_play_scenario, False),
]
BY_NAME = {t[0]: t for t in TOOLS}


def list_tools():
    out = []
    for name, description, schema, _fn, read_only in TOOLS:
        out.append({"name": name, "description": description, "inputSchema": schema,
                    "annotations": {"readOnlyHint": read_only}})
    return out


def call_tool(name, args):
    """MCP tools/call result."""
    tool = BY_NAME.get(name)
    if tool is None:
        return {"content": [{"type": "text", "text": f"unknown tool {name}"}], "isError": True}
    try:
        value = tool[3](args or {})
    except ToolError as e:
        return {"content": [{"type": "text", "text": str(e)}], "isError": True}
    except Exception as e:
        return {"content": [{"type": "text", "text": f"{type(e).__name__}: {e}"}], "isError": True}
    if isinstance(value, Image):
        content = [{"type": "image", "data": value.data, "mimeType": "image/png"}]
        if value.note:
            content.append({"type": "text", "text": value.note})
        return {"content": content}
    return {"content": [{"type": "text", "text": json.dumps(value, ensure_ascii=False, indent=1, default=str)}]}
