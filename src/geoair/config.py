import os
from pathlib import Path
import sys


def _is_dir_writable(directory: Path) -> bool:
    """Return True if we can create and remove a small probe file in directory."""
    try:
        directory.mkdir(parents=True, exist_ok=True)
        probe = directory / f".geoair_write_test_{os.getpid()}"
        probe.write_text("", encoding="utf-8")
        probe.unlink()
        return True
    except OSError:
        return False


def _resolve_roots() -> tuple[Path, Path]:
    """Return (resource_root, app_data_root) for both source and frozen (.exe) runs.

    - In a PyInstaller --onefile/--onedir executable:
      * resource_root (ROOT) points to bundled read-only assets (sys._MEIPASS).
      * app_data_root (APP_ROOT) points next to GeoAirStudio.exe so settings and
        autosave stay portable; if that folder is read-only (e.g. Program Files),
        it falls back to %LOCALAPPDATA%/GeoAir Studio.
    - In a normal source checkout: both point to the repository root.
    """
    if getattr(sys, "frozen", False):
        exe_dir = Path(sys.executable).resolve().parent
        resource_root = Path(getattr(sys, "_MEIPASS", exe_dir))
        if _is_dir_writable(exe_dir):
            return resource_root, exe_dir
        local_base = Path(os.environ.get("LOCALAPPDATA") or Path.home())
        return resource_root, local_base / "GeoAir Studio"

    source_root = Path(__file__).resolve().parents[2]
    return source_root, source_root


ROOT, APP_ROOT = _resolve_roots()
MODEL_PATH = ROOT / "assets" / "models" / "hand_landmarker.task"
SEGMENTER_MODEL_PATH = ROOT / "assets" / "models" / "selfie_segmenter.tflite"
APP_ICON_ICO = ROOT / "assets" / "geoair_icon.ico"
APP_ICON_PNG = ROOT / "assets" / "geoair_icon.png"
APP_VERSION = "0.8.0"
GITHUB_REPO = "emirozturkgithub/GeoAir-Studio"
BOARD_SIZE = (1280, 720)
TRACKING_GAP_NS = 250_000_000

Point = tuple[float, float]
