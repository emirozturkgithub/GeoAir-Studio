import json
from math import isfinite
from pathlib import Path

from .config import APP_ROOT

DEFAULT_SETTINGS_PATH = APP_ROOT / "geoair_settings.json"

CUSTOM_PRESET_BOUNDS: dict[str, tuple[float, float, float]] = {
    "pinch_start": (0.12, 0.45, 0.25),
    "pinch_end": (0.20, 0.60, 0.31),
    "sensitivity": (0.60, 1.50, 1.0),
    "min_cutoff": (0.30, 8.00, 0.85),
    "beta": (0.00, 0.25, 0.030),
    "active_margin": (0.00, 0.18, 0.0),
    "z_weight": (0.00, 0.60, 0.0),
}


def sanitize_custom_preset(raw: object, fallback: dict[str, float] | None = None) -> dict[str, float]:
    """Return a validated custom writing preset dict from persisted settings JSON."""
    fb_dict = fallback if isinstance(fallback, dict) else {}
    src = raw if isinstance(raw, dict) else fb_dict
    out: dict[str, float] = {}
    for key, (lo, hi, default) in CUSTOM_PRESET_BOUNDS.items():
        fb_val = max(lo, min(hi, get_finite_number(fb_dict, key, default))) if fb_dict else default
        val = max(lo, min(hi, get_finite_number(src, key, fb_val)))
        digits = 4 if key == "beta" else 3
        out[key] = round(val, digits)
    min_end = round(min(0.60, out["pinch_start"] + 0.04), 3)
    if out["pinch_end"] < min_end:
        out["pinch_end"] = min_end
    return out


RECORD_QUALITY_VALUES: tuple[str, ...] = ("lite", "standard", "high")
DEFAULT_RECORD_QUALITY = "standard"
DEFAULT_RECORD_CLEAN_AUDIO = True
DEFAULT_RECORD_MIC_DEVICE = ""
DEFAULT_RECORD_KEEP_MP3 = False
DEFAULT_RECORD_INCLUDE_UI = False
DEFAULT_DOCK_SHOW_LABELS = True
DEFAULT_AERO_GLASS = True
DEFAULT_BOTTOM_REACH_CROP = True
DEFAULT_BOTTOM_REACH_PROMPT_SEEN = False
CAMERA_BG_MODE_VALUES: tuple[str, ...] = ("off", "blur", "remove")
DEFAULT_CAMERA_BG_MODE = "off"
DEFAULT_DOUBLE_OPEN_CLEAR = True
DEFAULT_DISMISSED_UPDATE_VERSION = ""


def sanitize_record_quality(value: object) -> str:
    """Return a valid recording quality key ('lite' | 'standard' | 'high')."""
    return value if isinstance(value, str) and value in RECORD_QUALITY_VALUES else DEFAULT_RECORD_QUALITY


def sanitize_record_clean_audio(value: object) -> bool:
    return value if isinstance(value, bool) else DEFAULT_RECORD_CLEAN_AUDIO


def sanitize_record_mic_device(value: object) -> str:
    return value.strip() if isinstance(value, str) else DEFAULT_RECORD_MIC_DEVICE


def sanitize_record_keep_mp3(value: object) -> bool:
    return value if isinstance(value, bool) else DEFAULT_RECORD_KEEP_MP3


def sanitize_record_include_ui(value: object) -> bool:
    return value if isinstance(value, bool) else DEFAULT_RECORD_INCLUDE_UI


def sanitize_dock_show_labels(value: object) -> bool:
    return value if isinstance(value, bool) else DEFAULT_DOCK_SHOW_LABELS


def sanitize_aero_glass(value: object) -> bool:
    return value if isinstance(value, bool) else DEFAULT_AERO_GLASS


def sanitize_bottom_reach_crop(value: object) -> bool:
    return value if isinstance(value, bool) else DEFAULT_BOTTOM_REACH_CROP


def sanitize_bottom_reach_prompt_seen(value: object) -> bool:
    return value if isinstance(value, bool) else DEFAULT_BOTTOM_REACH_PROMPT_SEEN


def sanitize_camera_bg_mode(value: object) -> str:
    """Return a valid camera background effect mode ('off' | 'blur' | 'remove')."""
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in CAMERA_BG_MODE_VALUES:
            return lowered
    return DEFAULT_CAMERA_BG_MODE


def sanitize_double_open_clear(value: object) -> bool:
    return value if isinstance(value, bool) else DEFAULT_DOUBLE_OPEN_CLEAR


def sanitize_dismissed_update_version(value: object) -> str:
    return value.strip() if isinstance(value, str) else DEFAULT_DISMISSED_UPDATE_VERSION


def load_settings(path: Path = DEFAULT_SETTINGS_PATH) -> dict:
    """Load persisted user preferences from JSON without crashing on missing or corrupt files."""
    if not path.is_file():
        return {}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def get_finite_number(data: dict, key: str, default: float) -> float:
    value = data.get(key)
    if not isinstance(value, (int, float)) or isinstance(value, bool):
        return default
    try:
        number = float(value)
    except OverflowError:
        return default
    return number if isfinite(number) else default


def save_settings(data: dict, path: Path = DEFAULT_SETTINGS_PATH) -> bool:
    """Persist user preferences cleanly to a local JSON config file."""
    tmp = path.with_suffix(".tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
        tmp.replace(path)
        return True
    except OSError:
        try:
            if tmp.exists():
                tmp.unlink()
        except OSError:
            pass
        return False
