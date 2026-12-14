"""Standalone & PyInstaller entry point for GeoAir Studio."""

from __future__ import annotations

import multiprocessing
from pathlib import Path
import sys


def _bootstrap() -> int:
    multiprocessing.freeze_support()
    if not getattr(sys, "frozen", False):
        src_dir = str(Path(__file__).resolve().parent / "src")
        if src_dir not in sys.path:
            sys.path.insert(0, src_dir)
    from geoair.main import main

    return main()


if __name__ == "__main__":
    raise SystemExit(_bootstrap())
