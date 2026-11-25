# -*- mode: python ; coding: utf-8 -*-
"""
Build the WAT Pro launcher:  pyinstaller launcher.spec
Result: dist/launcher/launcher.exe — goes to <install root>/launcher/
(the program goes to <install root>/app/, see launcher/target.py).

A separate program: Qt widgets, QtWebEngine only for the start page, its
own translations/resources (launcher/translations, launcher/resources).
It never imports the program's code (src/ is excluded below, and
tests/launcher/test_independence.py checks it); projects are read and
changed by running the program (launcher/program_api.py).
"""

import glob

block_cipher = None

datas = [(f, "launcher/web") for f in glob.glob("launcher/web/*")]  # the start page
datas += [(f, "translations") for f in glob.glob("launcher/translations/*.json")]
datas += [(f, "resources") for f in glob.glob("launcher/resources/*")]
datas += [("changelog.txt", ".")]

a = Analysis(
    ["run_launcher.py"],
    pathex=[],
    binaries=[],
    datas=datas,
    hiddenimports=["nacl.signing", "nacl.exceptions"],  # update signature check
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    # the program's code: the launcher must not need any of it
    excludes=["src", "PyQt6.QtMultimedia", "keyring"],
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
    icon="launcher/resources/icon.ico",
)

coll = COLLECT(exe, a.binaries, a.zipfiles, a.datas, strip=False, upx=False, upx_exclude=[], name="launcher")
