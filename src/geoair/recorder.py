from __future__ import annotations

import os
import shutil
import tempfile
from pathlib import Path
from time import monotonic
from typing import Any

import numpy as np


class BoardVideoRecorder:
    """Lightweight OpenCV MP4 video recorder with Unicode-safe Windows path handling."""

    def __init__(self):
        self._writer: Any = None
        self._path: Path | None = None
        self._temp_path: Path | None = None
        self._size: tuple[int, int] = (1280, 720)
        self._fps: float = 15.0
        self._started_at: float = 0.0
        self.frame_count: int = 0

    @property
    def active(self) -> bool:
        return self._writer is not None

    @property
    def elapsed_seconds(self) -> float:
        if not self.active:
            return 0.0
        return max(0.0, monotonic() - self._started_at)

    @staticmethod
    def _is_ascii_path(path: Path) -> bool:
        try:
            str(path).encode("ascii")
            return True
        except UnicodeEncodeError:
            return False

    def start(
        self,
        path: str | Path,
        size: tuple[int, int] = (1280, 720),
        fps: float = 15.0,
    ) -> Path:
        if self.active:
            self.stop()
        import cv2

        dest = Path(path)
        if dest.suffix.lower() != ".mp4":
            dest = dest.with_suffix(".mp4")
        dest.parent.mkdir(parents=True, exist_ok=True)

        w, h = max(16, int(size[0])), max(16, int(size[1]))
        # Ensure even dimensions for MP4 codecs
        w -= w % 2
        h -= h % 2

        use_temp = not self._is_ascii_path(dest)
        write_target = dest
        temp_path: Path | None = None
        if use_temp:
            fd, tmp_name = tempfile.mkstemp(prefix="geoair_rec_", suffix=".mp4")
            os.close(fd)
            temp_path = Path(tmp_name)
            write_target = temp_path

        writer = None
        for fourcc_code in ("mp4v", "avc1", "MJPG"):
            fourcc = cv2.VideoWriter_fourcc(*fourcc_code)
            cand = cv2.VideoWriter(str(write_target), fourcc, float(fps), (w, h))
            if cand.isOpened():
                writer = cand
                break
            cand.release()
        if writer is None:
            if temp_path is not None:
                temp_path.unlink(missing_ok=True)
            raise RuntimeError("MP4 video yazıcısı başlatılamadı (OpenCV codec desteklenmiyor).")

        self._writer = writer
        self._path = dest
        self._temp_path = temp_path
        self._size = (w, h)
        self._fps = float(fps)
        self._started_at = monotonic()
        self.frame_count = 0
        return dest

    def write_bgr(self, bgr: np.ndarray) -> bool:
        if not self.active or bgr is None or getattr(bgr, "size", 0) == 0:
            return False
        import cv2

        h, w = bgr.shape[:2]
        tw, th = self._size
        if (w, h) != (tw, th):
            bgr = cv2.resize(bgr, (tw, th), interpolation=cv2.INTER_AREA)
        if bgr.dtype != np.uint8 or not bgr.flags["C_CONTIGUOUS"]:
            bgr = np.ascontiguousarray(bgr, dtype=np.uint8)
        self._writer.write(bgr)
        self.frame_count += 1
        return True

    def write_qimage(self, qimg: Any) -> bool:
        if not self.active or qimg is None or qimg.isNull():
            return False
        import cv2
        from PySide6.QtGui import QImage

        rgb_img = qimg.convertToFormat(QImage.Format.Format_RGB888)
        w = rgb_img.width()
        h = rgb_img.height()
        bpl = rgb_img.bytesPerLine()
        raw = bytes(rgb_img.constBits())
        arr = np.frombuffer(raw, dtype=np.uint8).reshape((h, bpl))
        rgb = arr[:, : w * 3].reshape((h, w, 3))
        bgr = cv2.cvtColor(rgb, cv2.COLOR_RGB2BGR)
        return self.write_bgr(bgr)

    def stop(self) -> tuple[Path | None, int, float]:
        if not self.active:
            return None, 0, 0.0
        elapsed = self.elapsed_seconds
        frames = self.frame_count
        out_path = self._path
        temp_path = self._temp_path
        try:
            self._writer.release()
        finally:
            self._writer = None
            self._path = None
            self._temp_path = None
            self.frame_count = 0
        if temp_path is not None and out_path is not None and temp_path.is_file():
            out_path.parent.mkdir(parents=True, exist_ok=True)
            shutil.move(str(temp_path), str(out_path))
        return out_path, frames, elapsed
