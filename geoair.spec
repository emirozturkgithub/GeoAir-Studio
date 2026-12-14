# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller single-file (.exe) build specification for GeoAir Studio."""

from pathlib import Path
from PyInstaller.utils.hooks import (
    collect_all,
    collect_data_files,
    collect_dynamic_libs,
    collect_submodules,
)

PROJECT_ROOT = Path(SPECPATH).resolve()
SRC_DIR = PROJECT_ROOT / "src"

datas = [
    (str(PROJECT_ROOT / "assets" / "models" / "hand_landmarker.task"), "assets/models"),
    (str(PROJECT_ROOT / "assets" / "geoair_icon.ico"), "assets"),
    (str(PROJECT_ROOT / "assets" / "geoair_icon.png"), "assets"),
]

# Include optional local LaTeX OCR weights if the user installed them via setup.bat --with-ocr
ocr_dir = PROJECT_ROOT / "assets" / "models" / "latex_ocr"
if ocr_dir.is_dir():
    datas.append((str(ocr_dir), "assets/models/latex_ocr"))

binaries = []
hiddenimports = [
    "sympy.parsing.sympy_parser",
    "matplotlib.backends.backend_agg",
]

# Collect all GeoAir submodules cleanly
hiddenimports += collect_submodules("geoair")

# Collect native libraries and data assets for MediaPipe, PyPDFium2, OpenCV, SoundDevice
for pkg in ("mediapipe", "pypdfium2", "pypdfium2_raw"):
    try:
        pkg_datas, pkg_bins, pkg_hidden = collect_all(pkg)
        datas += pkg_datas
        binaries += pkg_bins
        hiddenimports += pkg_hidden
    except Exception:
        pass

for optional_pkg in ("_sounddevice_data", "rapid_latex_ocr"):
    try:
        datas += collect_data_files(optional_pkg)
    except Exception:
        pass

try:
    binaries += collect_dynamic_libs("cv2")
except Exception:
    pass

block_cipher = None

a = Analysis(
    [str(PROJECT_ROOT / "geoair_launcher.py")],
    pathex=[str(PROJECT_ROOT), str(SRC_DIR)],
    binaries=binaries,
    datas=datas,
    hiddenimports=hiddenimports,
    hookspath=[],
    hooksconfig={},
    runtime_hooks=[],
    excludes=[
        "tkinter",
        "_tkinter",
        "unittest",
        "pytest",
        "IPython",
        "jupyter",
        "notebook",
        "PyQt5",
        "PyQt6",
        "PySide2",
    ],
    win_no_prefer_redirects=False,
    win_private_assemblies=False,
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    a.binaries,
    a.zipfiles,
    a.datas,
    [],
    name="GeoAirStudio",
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
    upx_exclude=[],
    runtime_tmpdir=None,
    console=False,
    disable_windowed_traceback=False,
    argv_emulation=False,
    target_arch=None,
    codesign_identity=None,
    entitlements_file=None,
    icon=str(PROJECT_ROOT / "assets" / "geoair_icon.ico"),
)
