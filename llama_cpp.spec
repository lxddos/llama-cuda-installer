# -*- mode: python ; coding: utf-8 -*-
"""
PyInstaller spec for LLaMA.cpp Desktop GUI
Build command (from project root):
    pyinstaller llama_cpp.spec
Output: dist\LLaMA Desktop\
"""

import os
import sys
import customtkinter

# Resolve paths relative to this .spec file
SPEC_DIR = os.path.dirname(os.path.abspath(SPECPATH))
PROJECT_ROOT = SPEC_DIR

# Data files to bundle (themes, assets, etc.)
datas = [
    (os.path.join(SPEC_DIR, "requirements.txt"), "."),  # optional metadata
]

# Hidden imports for dynamic imports used by CustomTkinter / requests / pystray
hiddenimports = [
    "customtkinter",
    "customtkinter.windows.widgets",
    "requests",
    "pystray",
    "PIL",
    "PIL._tkinter_finder",
    "json",
    "urllib",
    "urllib.request",
]

# Binaries / extensions often needed
binaries = []

# Collect everything from the package directories
a = Analysis(
    [os.path.join(SPEC_DIR, "gui_app.py")],
    pathex=[SPEC_DIR],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[],
    noarchive=False,
)

# Build the executable
pyz = PYZ(a.pure, a.zipped_data, cipher=None)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name="LLaMA Desktop",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=True,
    upx_exclude=[],
    runtime_hooks=[],
    console=False,
    disable_windowed_traceback=False,
    target_arch="x86_64",
    codesign_identity=None,
    entitlements_file=None,
    icon=os.path.join(SPEC_DIR, "app_icon.ico") if os.path.exists(os.path.join(SPEC_DIR, "app_icon.ico")) else None,
)
