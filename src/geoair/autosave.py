"""Atomic background auto-save & crash recovery for GeoAir Studio."""

from __future__ import annotations

import json
import os
from pathlib import Path

from .project_io import load_project, serialize_pages


AUTOSAVE_FILENAME = "autosave_recovery.geoair"


def write_autosave(
    path: str | Path | None,
    pages,
    *,
    current_index: int = 0,
    workspace_mode: str = "work",
) -> bool:
    """Atomically persist the active notebook pages to a recovery file if any strokes exist."""
    if path is None:
        return False
    target = Path(path)
    page_list = list(pages or ())
    if not any(getattr(p, "strokes", None) for p in page_list):
        clear_autosave(target)
        return False

    target.parent.mkdir(parents=True, exist_ok=True)
    tmp_path = target.with_name(target.name + ".tmp")
    try:
        payload = serialize_pages(
            page_list,
            current_index=current_index,
            workspace_mode=workspace_mode,
        )
        tmp_path.write_text(
            json.dumps(payload, ensure_ascii=False, separators=(",", ":")),
            encoding="utf-8",
        )
        os.replace(tmp_path, target)
        return True
    except Exception:
        try:
            if tmp_path.exists():
                tmp_path.unlink()
        except OSError:
            pass
        return False


def has_recoverable_autosave(path: str | Path | None) -> bool:
    """Return True if a valid non-empty recovery file exists."""
    if path is None:
        return False
    target = Path(path)
    if not target.is_file() or target.stat().st_size < 32:
        return False
    try:
        pages, _idx, _mode = load_project(target)
        return any(p.strokes for p in pages)
    except Exception:
        return False


def clear_autosave(path: str | Path | None) -> None:
    """Remove the recovery file on clean exit or when user declines recovery."""
    if path is None:
        return
    target = Path(path)
    for candidate in (target, target.with_name(target.name + ".tmp")):
        try:
            if candidate.exists():
                candidate.unlink()
        except OSError:
            pass
