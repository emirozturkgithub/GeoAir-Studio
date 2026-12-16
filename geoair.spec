# -*- mode: python ; coding: utf-8 -*-
"""PyInstaller single-file (.exe) build specification for GeoAir Studio."""

from importlib.util import find_spec
from pathlib import Path
import sys
from PyInstaller.utils.hooks import (
    collect_all,
    collect_data_files,
    collect_dynamic_libs,
    collect_submodules,
)

PROJECT_ROOT = Path(SPECPATH).resolve()
SRC_DIR = PROJECT_ROOT / "src"
if str(SRC_DIR) not in sys.path:
    sys.path.insert(0, str(SRC_DIR))

datas = [
    (str(PROJECT_ROOT / "assets" / "models" / "hand_landmarker.task"), "assets/models"),
    (str(PROJECT_ROOT / "assets" / "geoair_icon.ico"), "assets"),
    (str(PROJECT_ROOT / "assets" / "geoair_icon.png"), "assets"),
]
segmenter_model = PROJECT_ROOT / "assets" / "models" / "selfie_segmenter.tflite"
if segmenter_model.is_file():
    datas.append((str(segmenter_model), "assets/models"))

# Include optional local LaTeX OCR weights if the user installed them via setup.bat --with-ocr
ocr_dir = PROJECT_ROOT / "assets" / "models" / "latex_ocr"
if ocr_dir.is_dir():
    datas.append((str(ocr_dir), "assets/models/latex_ocr"))

binaries = []
hiddenimports = [
    "sympy.parsing.sympy_parser",
]

# Collect all GeoAir submodules cleanly
hiddenimports += collect_submodules("geoair")

# Collect native libraries and data assets for MediaPipe, PyPDFium2, OpenCV, SoundDevice
for pkg in ("mediapipe", "pypdfium2", "pypdfium2_raw"):
    pkg_datas, pkg_bins, pkg_hidden = collect_all(pkg)
    datas += pkg_datas
    binaries += pkg_bins
    hiddenimports += pkg_hidden

if find_spec("sounddevice") is not None:
    hiddenimports.append("sounddevice")
if find_spec("_sounddevice_data") is not None:
    datas += collect_data_files("_sounddevice_data")
if find_spec("imageio_ffmpeg") is not None:
    ff_datas, ff_bins, ff_hidden = collect_all("imageio_ffmpeg")
    datas += ff_datas
    binaries += ff_bins
    hiddenimports += ff_hidden
    try:
        import imageio_ffmpeg as _imageio_ffmpeg

        _ff_exe = Path(_imageio_ffmpeg.get_ffmpeg_exe())
        if _ff_exe.is_file():
            binaries.append((str(_ff_exe), "imageio_ffmpeg/binaries"))
    except Exception:
        pass

if find_spec("rapid_latex_ocr") is not None:
    for ocr_pkg in ("rapid_latex_ocr", "onnxruntime"):
        if find_spec(ocr_pkg) is not None:
            pkg_datas, pkg_bins, pkg_hidden = collect_all(ocr_pkg)
            datas += pkg_datas
            binaries += pkg_bins
            hiddenimports += pkg_hidden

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
