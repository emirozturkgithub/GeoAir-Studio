"""Runs native dependency smoke checks and reports the host's Windows AVX2 flag."""

import argparse
import ctypes
import os
from pathlib import Path
import platform
import subprocess
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "src"))


def child():
    os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
    import _cffi_backend
    import contourpy
    import cv2
    import kiwisolver
    import matplotlib._path
    import mediapipe
    import numpy as np
    from PIL import Image
    import psutil
    from PySide6.QtWidgets import QApplication
    import shiboken6
    import sounddevice

    from geoair.board import Board
    from geoair.drawing import StrokeEngine
    from geoair.telemetry import Telemetry
    from geoair.tracking import HandTrackingEngine

    cpu_lines = [
        line.strip()
        for line in cv2.getBuildInformation().splitlines()
        if line.strip().startswith(("Baseline:", "Dispatched"))
    ]
    if cpu_lines:
        for line in cpu_lines:
            print("OpenCV", line, flush=True)
    else:
        print("OpenCV baseline/dispatched bilgisi bildirilmiyor.", flush=True)
    np.dot(np.ones(16), np.ones(16))
    Image.new("RGB", (64, 48)).resize((32, 24))
    psutil.Process().memory_info()
    app = QApplication([])
    board = Board(StrokeEngine(), Telemetry())
    board.resize(320, 240)
    board.show()
    app.processEvents()
    board.grab()
    with HandTrackingEngine() as tracker:
        frame = np.zeros((480, 640, 3), dtype=np.uint8)
        for timestamp in (0, 1, 33_000_000):
            tracker.detect(frame, timestamp, 320)
    board.close()
    print("Yerel kütüphaneler, Qt raster ve MediaPipe CPU çıkarımı çalıştı.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--require-no-avx2", action="store_true")
    parser.add_argument("--child", action="store_true", help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.child:
        try:
            child()
        except (ImportError, OSError, RuntimeError, ValueError, AttributeError) as error:
            print(f"Yerel bileşen çalıştırılamadı: {error}", file=sys.stderr)
            return 1
        return 0
    available = None
    if sys.platform == "win32":
        build = sys.getwindowsversion().build
        if build >= 19041:
            available = bool(ctypes.windll.kernel32.IsProcessorFeaturePresent(40))
        else:
            print(
                f"Uyarı: Windows yapı {build} (< 19041) PF_AVX2 sorgusunu güvenilir "
                "bildirmiyor; AVX2 durumu belirsiz.",
                flush=True,
            )
    print(f"Python {platform.python_version()} / {platform.machine()} / AVX2: {available}", flush=True)
    if args.require_no_avx2 and available is not False:
        print("Doğrulama için Windows'un AVX2 desteklemediğini bildirdiği gerçek bir sistem gerekli.")
        return 2
    result = subprocess.run([sys.executable, __file__, "--child"], check=False)
    if result.returncode:
        print(f"Yerel probe başarısız. Çıkış kodu 0x{result.returncode & 0xffffffff:08X}.")
    return 1 if result.returncode else 0


if __name__ == "__main__":
    raise SystemExit(main())
