import json
from math import isfinite
from pathlib import Path

from .config import APP_ROOT

DEFAULT_SETTINGS_PATH = APP_ROOT / "geoair_settings.json"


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


def save_settings(data: dict, path: Path = DEFAULT_SETTINGS_PATH) -> None:
    """Persist user preferences cleanly to a local JSON config file."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, indent=2, ensure_ascii=False), encoding="utf-8")
    tmp.replace(path)
