# -*- mode: python ; coding: utf-8 -*-
# PyInstaller bundle specification for Finance Tracker (onedir GUI build).
from PyInstaller.utils.hooks import collect_all

# openpyxl is imported lazily by services/exporter.py, so include it explicitly in hiddenimports.
datas, binaries, hiddenimports = [], [], ["openpyxl"]

ctk_datas, ctk_binaries, ctk_hidden = collect_all("customtkinter")
datas += ctk_datas
binaries += ctk_binaries
hiddenimports += ctk_hidden

# Bundle runtime image assets (splash screen, window icons, preset wallet icons) under "assets/".
datas += [("assets", "assets")]
# Standalone developer utilities under dev_tools/ are excluded from packaged builds.

a = Analysis(
    ["main.py"],
    pathex=[],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=["dev_tools", "PyQt5", "PyQt6", "PySide2", "PySide6", "wx", "IPython"],
    noarchive=False,
    optimize=0,
)
pyz = PYZ(a.pure)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="FinanceTracker",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon="assets/app.ico",          # Windows executable icon
)
coll = COLLECT(
    exe,
    a.binaries,
    a.datas,
    strip=False,
    upx=False,
    name="FinanceTracker",
)