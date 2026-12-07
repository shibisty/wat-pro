# Web Automation Tools

![Screenshot](_example/logo.png)

[![Patreon](https://c5.patreon.com/external/logo/become_a_patron_button.png)](https://www.patreon.com/cw/shibisty)

## Launch

```bash
pip install PyQt6 PyQt6-WebEngine keyring
python run.py
```

## Five Latest Fixes (Before Testing)

### 1 & 2. Live Theme/Language Injection into an Already Open Page
Previously, switching the theme or language would recreate the bridge script,
causing the website to lose all of its `matchMedia('change', ...)`
subscriptions. The state is now persistent (`window.__qttThemeState`), and
switching calls `window.__qttSetTheme()` / `window.__qttSetLanguage()`,
which triggers the site's existing callbacks without reloading the page.

Verified: the JavaScript `change` event handler is triggered when switching
the theme from the application, and `navigator.language` updates in the
same way.

### 3. Zoom Fixed Properly, Not Just Visually
Confirmed through testing that `QWebEngineView.setZoomFactor()` changes
`window.innerWidth/innerHeight`, meaning it actually zooms the page content
inside the viewport (at 50% zoom the page sees twice as much space) rather
than emulating a smaller device.

The mechanism has been replaced with `QGraphicsView` +
`QGraphicsProxyWidget` (`web/zoomable_canvas.py`), so only the visual
representation is scaled while the `web_view` always remains at its
configured pixel size. `innerWidth/innerHeight` stay unchanged regardless
of the zoom level, verified by tests (900×700 remains 900×700 even at 40%
zoom).

### 4. Panels No Longer Disappear Permanently
The three panels (Tools + Scenario, HTML, Console) have been migrated from
`QSplitter` to `QDockWidget` inside an embedded `QMainWindow`, providing:

- proper minimum size while resizing (panels no longer collapse to 0);
- a close button on every panel;
- a **🗔** button next to the scenario address bar that opens the native
  `QMainWindow.createPopupMenu()` (the standard Windows dropdown menu)
  listing all panels with show/hide checkboxes.

Verified: after closing and restoring a panel through the menu, its width is
**non-zero** (actual test result: 533px, not 0).

### 5. HTML Source and DOM Tree Update on Demand
The automatic refresh timer (once per second) has been removed since it made
the content difficult to inspect.

Now the HTML view refreshes automatically only once when navigating to a new
page. After that, refreshing is done manually using the **🔄 Refresh**
button in the HTML panel header.

## Launcher

```bash
python run_launcher.py        # the launcher (normal way to start)
python run.py --project <id>  # the program directly with a project
```

The launcher (`launcher/`) is a **separate program** with its own process,
venv, translations (`launcher/translations`) and resources: it never imports
the program's code (`src/`), so updating the program (`app/`) never touches
the running launcher. Projects are read and changed only by the program —
the launcher runs it with a project command and reads a JSON answer
(`src/project_cli.py`, `launcher/program_api.py`):

```bash
python run.py --list-projects --json-out answer.json
python run.py --create-project "Shop" --description "e2e" --json-out answer.json
#   also --get-project, --update-project, --duplicate-project, --delete-project,
#   --export-project ID --file X.watproj, --import-project X.watproj
```

`PROJECT_API` (`src/version.py`, also written to `app/version.json`) is the
contract version; the launcher refuses to call an older program.

It is a Qt widgets window; HTML is used only for its
start page (a placeholder for now — news/release notes later). The bottom bar
shows versions and update status; **Start** opens the project window (the same
one as File → Open project in the program), where projects are created,
imported/exported, duplicated, renamed or moved to the trash, and opened;
**Settings** is a Qt dialog. A project opens as `run.py --project <id>` plus the **program launch
options** from the launcher settings (common for all projects: start page,
scenario, language/theme, window, monitor, browser full screen, User-Agent,
proxy, DevTools port, certificate errors, GPU, extra Chromium flags, log
console). The program accepts the same options on its own command line
(`python run.py --help`). One window per project: opening an already open
project brings its window to the front.

Build (Windows), with its own venv `launcher\venv`:

```bat
launcher\install.bat   :: once / to update: creates launcher\venv, installs launcher\requirements.txt
launcher\run.bat       :: run from the checkout (= python -m launcher from the root)
launcher\build.bat     :: -> dist\launcher\launcher.exe
```

`build.bat` bakes `release_keys\release_public.key` (if present) into the exe
as the update key. Installed layout is `<root>/launcher/launcher.exe` +
`<root>/app/` (see `launcher/target.py`).

## Updates and releases

Start chain: `updater.exe` (C, `../updater`) updates itself and the launcher,
then starts it; the launcher updates the program (`app\`). Every step is
optional: offline or with a broken update the installed version starts.

- Channels on the server: `<url>/updater`, `<url>/launcher`, `<url>/app` —
  each a folder with the files + `manifest.json` + `manifest.json.sig`
  (Ed25519, the same key for all three; SHA-256 per file).
- Keys: `python tools/release.py keygen --out release_keys` (never commit
  `release_keys/`). The updater is built with
  `-DUPDATER_PUBLIC_KEY_HEX=<release_public.key>`; the launcher gets the key
  from `launcher/_release_key.py`, written by the release script.
- Release: `.\scripts\release.ps1 -Version 0.1.1 -BaseUrl https://… -UpdaterBuild <updater build>`
  builds program + launcher, signs the three channels into `release\`, and
  assembles `release\install\` (what an installer puts on disk).
  `-Store` builds the MSIX instead: entry point `launcher\launcher.exe`,
  no updater; inside the package the launcher detects MSIX and leaves
  updates to the Store.
- Local testing: `python tools/local_update_server.py` serves `release\` on
  `http://127.0.0.1:8765`; set it as the update server in the launcher
  settings (a release build gets its URL from `launcher_defaults.json`).
- The launcher installs a program update atomically (`app.new` → `app`,
  rollback on failure), reuses unchanged files instead of downloading them,
  and postpones the install while the program is running.

## Accessibility and the tour

The **first start of the launcher** asks for the language, the theme and
the accessibility settings, then shows a short tour of the launcher. The
program shows its own tour the first time a project opens (again any time:
**Help → Tour**; the launcher's: Settings → Accessibility → Show the tour).

Accessibility (launcher **Settings → Accessibility**) applies to the
launcher and is passed to the program like the launch options:
`--ui-scale 1.25|1.5|1.75|2`, `--high-contrast` (black/white/yellow, or
white/black/blue in the light theme), `--focus-highlight` (a thick frame on
the focused control), `--reduce-motion` (no UI animations). Scale and
contrast need a launcher restart (it offers one). Icon-only buttons always
get an accessible name from their tooltip for screen readers.

Code: `src/core/accessibility.py` (+ an identical `launcher/accessibility.py`),
`src/widgets/tour.py` (+ `launcher/tour.py`), `launcher/first_run.py`.

## Mobile and desktop in one scenario

The 📱 button next to the step buttons adds a **view switch** step
(`"kind": "viewport"`): a device (small phone … iPhone 15 … tablet, laptop,
desktop) or a custom size, mobile or not, an optional User-Agent, reload or
not. From that step on the page has that viewport; *mobile* also gives a
phone User-Agent and touch as pages detect it (`navigator.maxTouchPoints`,
`ontouchstart`, `(pointer: coarse)`, `(hover: none)`). With *reload* (the
default) the page is loaded again, since most sites pick their layout on
load. So one scenario can go: checks as a phone → switch → the same checks
as a desktop. Works in the window, headless runs and through MCP.
Code: `src/web/emulation.py`, `ScenarioRunner._execute_viewport_step`.

## Variables

Postman-style string variables per project: **File → Variables…** holds
groups (Staging, Production, …), each a list of `name = value` (on/off,
secret). In a step's JS, expected result, wait selector, a Chrome Recorder
step and the start URL:

- `{{name}}` — the value as is: `location.href = '{{base_url}}/login'`
- `{{json:name}}` — a quoted JS string, safe for any value: `input.value = {{json:password}}`

A step can **save its result into a variable** ("Save result to
variable") for the following steps of the same run.

Which group a run uses: `--env <group>` (launcher option / scheduled task),
else the scenario's choice (the `{{ }}` switch next to the scenario in the
top bar), else the project's default group ★. A headless run with an unknown
`--env` fails instead of testing the wrong environment. Unknown names are
left as they are and reported in the log; secret values never reach the
log. Groups import from / export to Postman environment files.

Storage: `projects/<id>/variables.json`; the scenario keeps
`"variable_group"`. Code: `src/core/variables.py`, `src/data/variables_repo.py`,
`src/widgets/variables_dialog.py`.

## MCP for Claude

Claude (Claude Desktop, Claude Code, any MCP client) starts **the launcher's
`wat_mcp.exe`** (`<root>/launcher/wat_mcp.exe`; from a checkout
`launcher_mcp.py`). Claude keeps it running all session, so it lives with the
launcher, not in `app/` — a running exe there would block program updates.
It only holds the stdio session (`launcher/mcp_proxy.py`) and hands each
request to the installed program as a short windowless process
(`wat_pro.exe --mcp-request <file> --json-out <file>`, `PROJECT_API` 2), so
the tools always match the installed program. The config with the real path:
launcher **Settings → Claude (MCP)** or the program's **File → Claude (MCP)…**.
Claude Code: `claude mcp add wat-pro -- "<root>\launcher\wat_mcp.exe"`.

Tools on the project files (no window needed): `list_projects`,
`list_scenarios`, `get_scenario`, `save_scenario`, `list_variables` (secret
values hidden), `get_collected_data`, `run_scenario` (headless, waits, returns
the log and the new collected rows).

Tools in an open window (`live_*`): `live_windows`, `live_status`,
`live_navigate`, `live_run_js` (no confirmation from WAT Pro; `await_promise`
waits for a Promise), `live_get_html`, `live_screenshot`, `live_get_log`,
`live_open_scenario`, `live_play_scenario`. Each window listens on a local
socket `WATPro.MCP.<project>` (a named pipe on Windows, current user only);
`--mcp off` turns that off. `save_scenario` makes a window showing that
scenario reload it, so the window doesn't overwrite Claude's change.

Code: `src/mcp/` — `server.py` (JSON-RPC; `python -m src.mcp` also serves
stdio directly from a checkout), `tools.py`, `live_protocol.py` (client, no
Qt), `live_bridge.py` (the window side); `launcher/mcp_proxy.py` (the exe
Claude starts).

## Browser extensions

Chrome extensions (Manifest V3 only — a Qt WebEngine limit) belong to a
project: **File → Extensions…** adds them from an unpacked folder, a
.zip/.crx file or the Chrome Web Store (link or id). Each scenario's
settings dialog switches them on/off and picks where their data lives:
kept for the scenario (default), shared by the project, or fresh on
every run. The 🧩 button next to the address bar opens an extension's
toolbar popup during a run.

How it works (`src/data/extensions_repo.py`, `src/web/extension_session.py`):

- `projects/<id>/extensions/<ext-id>/` — the unpacked extension; a "key" is
  written into its manifest so the id is the same everywhere (Web Store
  packages keep their store id).
- A run with extensions uses a throw-away named profile `wat-runs/<uuid>` in
  Qt's profile folder (`%APPDATA%/<app>/QtWebEngine` on Windows): Qt can't
  load extensions into off-the-record profiles, and changing a profile's
  storage path after creating it crashes `setExtensionEnabled` in Qt 6.11.
- The extension's data (`Local Extension Settings/<id>` = chrome.storage,
  its IndexedDB, …) is copied from `projects/<id>/extension_data/` into the
  profile before the run and back after it.
- Qt implements only part of the chrome.* API (no `tabs.query`, `windows`,
  `contextMenus`, native messaging); extensions that rely on those load but
  won't fully work.

## Tests

```bash
pip install -r requirements-dev.txt
pytest                    # everything (UI tests run offscreen, no window appears)
pytest -m "not ui"        # fast tests only, no Qt WebEngine
pytest --cov              # with coverage (also measures the headless subprocess)
python tools/check_translations.py   # translation completeness report
```

- `tests/unit` — pure Python: storage JS builders, scenario files, SQLite
  repos, i18n, translation consistency.
- `tests/ui` — the real `AppShell` in offscreen Qt against a local HTTP
  server (`tests/fixtures/site`): tool docks, Storage panel, F11, language and
  theme switching, and an end-to-end headless run (`--run-scenario`).
- Tests use a throwaway data folder via `WATPRO_DATA_DIR`; your scenarios,
  settings and DB are never touched.
- CI: `.github/workflows/tests.yml` runs everything on `windows-latest` and
  publishes the coverage table in the job summary.

## Package Structure (Current)

```
run.py
src/
├── main.py                    # GUI; --run-scenario <id> → headless execution
├── core/                      # theme, i18n, system detection, ScenarioRunner
├── web/
│   ├── page.py                # LoggingWebPage, HeaderInterceptor,
│   │                           # build_page_init_script + build_live_update_script
│   ├── zoomable_canvas.py      # QGraphicsView canvas: visual zoom without viewport distortion
│   ├── randomizer_js.py
│   ├── dom_tree_js.py
│   └── recorder_js.py
├── widgets/
│   ├── html_viewer.py          # source viewer + syntax highlighting + hover spans
│   ├── dom_tree_view.py
│   ├── history_line_edit.py
│   ├── dialogs.py
│   └── cards.py
├── data/                       # SQLite: collected_data, cron_jobs, notification_settings
├── scheduler/task_scheduler_bridge.py
├── notifications/
└── ui/
    ├── shell.py                 # AppBar (screen switching, theme/language, window geometry)
    ├── mixins/
    └── pages/
        ├── scenario_editor_page.py   # now uses QDockWidget instead of QSplitter
        ├── scheduler_page.py
        ├── notifications_page.py
        └── database_page.py
```

## What Was Tested During This Session

A single automated run (Qt offscreen) verified:

- live theme switching (`change` event triggered correctly);
- live language switching;
- zoom preserving `innerWidth/innerHeight`;
- closing and restoring dock widgets with a non-zero width;
- manual HTML refresh button working correctly;
- automatic refresh timer is confirmed to be removed.

## Known Limitations

- `QGraphicsProxyWidget` + `QWebEngineView` is a well-known Qt combination
  that had compositing issues (blank widgets) in some Qt5 versions. Under
  PyQt6/Qt6-WebEngine (tested with Chromium 140), everything works
  correctly (JavaScript executes, zoom behaves properly). However,
  **visual rendering on a real Windows display should be the first thing to
  verify**, since the sandbox's offscreen mode cannot validate actual
  on-screen rendering.
- Cron scheduling is still Windows-only (`schtasks.exe`).

![Screenshot](_example/Screenshot_1.png)

[![Patreon](https://c5.patreon.com/external/logo/become_a_patron_button.png)](https://www.patreon.com/cw/shibisty)

If this project helps you, consider supporting its development on Patreon ❤️
