# -*- mode: python ; coding: utf-8 -*-

from PyInstaller.utils.hooks import collect_submodules
import glob

block_cipher = None

hiddenimports = collect_submodules("src")

datas = []
for f in glob.glob("src/translations/*.json"):
    datas.append((f, "translations"))
for f in glob.glob("src/resources/*"):
    datas.append((f, "resources"))

a = Analysis(
    ["run.py"],
    pathex=[],
    binaries=[],
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
    cipher=block_cipher,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="WAT Pro",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    icon="src/resources/icon.ico",
)

# ---- wat_mcp.exe: the MCP server for Claude (src/mcp/server.py) ----
# A console program next to the main exe (the MCP client talks to it over
# stdin/stdout). No Qt in it: it reads project files and reaches open
# windows through a named pipe without Qt (src/mcp/live_protocol.py).
mcp_a = Analysis(
    ["mcp_server.py"],
    pathex=[],
    binaries=[],
    datas=[],
    hiddenimports=["src.mcp.server", "src.mcp.tools", "src.mcp.live_protocol"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["PyQt6", "src.mcp.live_bridge", "src.ui", "src.web", "src.widgets", "keyring"],
    noarchive=False,
    cipher=block_cipher,
)
mcp_pyz = PYZ(mcp_a.pure, mcp_a.zipped_data, cipher=block_cipher)
mcp_exe = EXE(
    mcp_pyz,
    mcp_a.scripts,
    [],
    exclude_binaries=True,
    name="wat_mcp",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=True,
    icon="src/resources/icon.ico",
)

coll = COLLECT(
    exe,
    mcp_exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    mcp_a.binaries,
    mcp_a.zipfiles,
    mcp_a.datas,
    strip=False,
    upx=False,
    upx_exclude=[],
    name="WAT Pro",
)
