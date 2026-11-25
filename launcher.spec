# -*- mode: python ; coding: utf-8 -*-
"""
Build the WAT Pro launcher:  pyinstaller launcher.spec
Result: dist/launcher/launcher.exe — goes to <install root>/launcher/
(the program goes to <install root>/app/, see launcher/target.py).

The launcher uses QtWebEngine for its HTML interface, plus the program's
own data/i18n modules (src.core, src.data) and translation files — not the
program's UI, so the program's heavy modules are not collected.
"""

import glob

block_cipher = None

datas = [(f, "launcher/web") for f in glob.glob("launcher/web/*")]
datas += [(f, "translations") for f in glob.glob("src/translations/*.json")]
datas += [(f, "resources") for f in glob.glob("src/resources/*")]
datas += [("changelog.txt", ".")]

a = Analysis(
    ["run_launcher.py"],
    pathex=[],
    binaries=[],
    datas=datas,
    hiddenimports=["PyQt6.QtWebChannel"],
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # the program's UI and features the launcher never imports
    excludes=["src.ui", "src.widgets", "src.web", "src.scheduler", "src.notifications",
              "PyQt6.QtMultimedia", "keyring"],
    noarchive=False,
    cipher=block_cipher,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="launcher",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    icon="src/resources/icon.ico",
)

coll = COLLECT(exe, a.binaries, a.zipfiles, a.datas, strip=False, upx=False, upx_exclude=[], name="launcher")
