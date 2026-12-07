"""Version of the program (WAT Pro). The launcher has its own (launcher/version.py).
Release builds write the same number into app/version.json next to the exe,
which is what the launcher compares with the update manifest."""

VERSION = "0.1.0"

# Version of the project commands the launcher calls (src/project_cli.py);
# written into app/version.json too, so the launcher can tell a program that
# doesn't have them (an older install) from one that does.
#   1 — project commands (--list-projects, --create-project, …)
#   2 — + --mcp-request (MCP for Claude through the launcher's wat_mcp)
PROJECT_API = 2
