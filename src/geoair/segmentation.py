from pathlib import Path
from typing import Literal

import numpy as np

from .config import SEGMENTER_MODEL_PATH

CameraBgMode = Literal["off", "blur", "remove"]
CAMERA_BG_MODES: tuple[CameraBgMode, ...] = ("off", "blur", "remove")
CAMERA_BG_MODE_LABELS: dict[CameraBgMode, str] = {
    "off": "Kapalı",
    "blur": "Bulanık",
    "remove": "Kaldır",
}

SEGMENTER_WORK_WIDTH = 256
SEGMENTER_FRAME_INTERVAL = 3
DEFAULT_REMOVE_BG_BGR: tuple[int, int, int] = (28, 24, 22)
_DEFAULT_BACKDROP_CACHE: dict = {}


def normalize_camera_bg_mode(value: object) -> CameraBgMode:
    if isinstance(value, str):
        lowered = value.strip().lower()
        if lowered in CAMERA_BG_MODES:
            return lowered  # type: ignore[return-value]
    return "off"


def _odd_ksize(value: int, minimum: int = 3) -> int:
    k = max(minimum, int(value))
    return k if k % 2 == 1 else k + 1


def extract_foreground_mask(result) -> np.ndarray | None:
    """Return a 2D float32 foreground mask in [0, 1] from MediaPipe segmenter output."""
    if result is None:
        return None
    masks = getattr(result, "confidence_masks", None)
    if not masks:
        return None
    first = masks[0]
    arr0 = first.numpy_view() if hasattr(first, "numpy_view") else np.asarray(first)
    fg = np.asarray(arr0, dtype=np.float32)
    fg = np.squeeze(fg)
    if fg.ndim != 2 or fg.size == 0:
        return None
    if len(masks) >= 2:
        fg = 1.0 - fg
    return np.clip(fg, 0.0, 1.0)


def _studio_backdrop(
    height: int,
    width: int,
    color_bgr: tuple[int, int, int] = DEFAULT_REMOVE_BG_BGR,
    cache: dict | None = None,
) -> np.ndarray:
    b, g, r = (int(color_bgr[0]), int(color_bgr[1]), int(color_bgr[2]))
    key = (height, width, b, g, r)
    if cache is not None and key in cache:
        return cache[key]
    backdrop = np.empty((height, width, 3), dtype=np.uint8)
    backdrop[:, :, 0] = max(0, min(255, b))
    backdrop[:, :, 1] = max(0, min(255, g))
    backdrop[:, :, 2] = max(0, min(255, r))
    if cache is not None:
        cache.clear()
        cache[key] = backdrop
    return backdrop


def composite_background(
    frame_bgr: np.ndarray,
    alpha_mask: np.ndarray,
    mode: CameraBgMode,
    backdrop_bgr: np.ndarray | tuple[int, int, int] | None = None,
    *,
    blur_ksize: int = 11,
    cv_module=None,
    studio_backdrop_cache: dict | None = None,
) -> np.ndarray:
    """Blend foreground speaker with either a blurred room or a studio/board backdrop."""
    if mode not in ("blur", "remove"):
        return frame_bgr
    if frame_bgr is None or not hasattr(frame_bgr, "ndim") or frame_bgr.ndim != 3 or frame_bgr.shape[2] != 3:
        return frame_bgr

    height, width = frame_bgr.shape[:2]
    if height <= 0 or width <= 0:
        return frame_bgr

    cv = cv_module
    if cv is None:
        try:
            import cv2 as cv  # type: ignore[no-redef]
        except ImportError:
            cv = None

    mask_arr = np.asarray(alpha_mask)
    if mask_arr.ndim == 3:
        mask_arr = np.squeeze(mask_arr)
    if mask_arr.ndim != 2 or mask_arr.size == 0:
        return frame_bgr
    if mask_arr.dtype == np.uint8:
        mask_u8 = mask_arr
    else:
        mask_u8 = np.clip(mask_arr.astype(np.float32, copy=False) * 255.0 + 0.5, 0.0, 255.0).astype(
            np.uint8
        )
    if mask_u8.shape != (height, width):
        if cv is not None and hasattr(cv, "resize"):
            mask_u8 = cv.resize(mask_u8, (width, height), interpolation=cv.INTER_LINEAR)
        else:
            yi = np.linspace(0, mask_u8.shape[0] - 1, height).astype(np.int32)
            xi = np.linspace(0, mask_u8.shape[1] - 1, width).astype(np.int32)
            mask_u8 = mask_u8[np.ix_(yi, xi)]

    cache = _DEFAULT_BACKDROP_CACHE if studio_backdrop_cache is None else studio_backdrop_cache

    if mode == "blur":
        if cv is not None and hasattr(cv, "GaussianBlur") and hasattr(cv, "resize"):
            dw = min(320, max(32, width // 4))
            dh = max(24, int(round(height * dw / max(1, width))))
            small = cv.resize(frame_bgr, (dw, dh), interpolation=cv.INTER_LINEAR)
            k = _odd_ksize(blur_ksize)
            blurred_small = cv.GaussianBlur(small, (k, k), 0)
            background = cv.resize(blurred_small, (width, height), interpolation=cv.INTER_LINEAR)
        else:
            mean_bgr = tuple(int(v) for v in np.mean(frame_bgr, axis=(0, 1)))
            background = _studio_backdrop(height, width, mean_bgr, cache)
    else:
        if (
            isinstance(backdrop_bgr, np.ndarray)
            and backdrop_bgr.ndim == 3
            and backdrop_bgr.shape[:2] == (height, width)
            and backdrop_bgr.shape[2] == 3
        ):
            background = backdrop_bgr
        else:
            col = backdrop_bgr if isinstance(backdrop_bgr, tuple) and len(backdrop_bgr) == 3 else DEFAULT_REMOVE_BG_BGR
            background = _studio_backdrop(height, width, col, cache)

    m = mask_u8[:, :, None].astype(np.uint16)
    m += m >> 7
    inv_m = np.uint16(256) - m
    fg_term = frame_bgr.astype(np.uint16)
    fg_term *= m
    bg_term = background.astype(np.uint16)
    bg_term *= inv_m
    fg_term += bg_term
    fg_term >>= 8
    return fg_term.astype(np.uint8)


class _FallbackImage:
    """Minimal wrapper when MediaPipe is absent (used only for injected fake segmenters)."""

    def __init__(self, data: np.ndarray):
        self._data = data

    def numpy_view(self) -> np.ndarray:
        return self._data


class BackgroundSegmenter:
    """Lightweight selfie background blur/removal with downscaled inference and frame skipping."""

    def __init__(
        self,
        model_path: Path | str = SEGMENTER_MODEL_PATH,
        *,
        work_width: int = SEGMENTER_WORK_WIDTH,
        frame_interval: int = SEGMENTER_FRAME_INTERVAL,
        temporal_alpha: float = 0.65,
        feather_ksize: int = 9,
        blur_ksize: int = 11,
        segmenter=None,
    ):
        self.model_path = Path(model_path)
        self.work_width = max(64, int(work_width))
        self.frame_interval = max(1, int(frame_interval))
        self.temporal_alpha = max(0.05, min(1.0, float(temporal_alpha)))
        self.feather_ksize = _odd_ksize(feather_ksize)
        self.blur_ksize = _odd_ksize(blur_ksize)

        self.available: bool = False
        self.error: str | None = None
        self._segmenter = None
        self._mp = None
        self._cv = None
        self._prev_work_mask: np.ndarray | None = None
        self._cached_work_mask: np.ndarray | None = None
        self._frame_count: int = 0
        self._last_ts_ms: int = 0
        self._backdrop_cache: dict = {}

        try:
            import cv2

            self._cv = cv2
        except Exception:
            self._cv = None

        if segmenter is not None:
            self._segmenter = segmenter
            self.available = True
            try:
                import mediapipe as mp

                self._mp = mp
            except Exception:
                self._mp = None
            return

        if not self.model_path.is_file():
            self.error = f"Segmentasyon modeli bulunamadı: {self.model_path}"
            return

        try:
            import mediapipe as mp

            model_bytes = self.model_path.read_bytes()
            base_options_cls = mp.tasks.BaseOptions
            vision = mp.tasks.vision
            try:
                base_options = base_options_cls(
                    model_asset_buffer=model_bytes,
                    delegate=base_options_cls.Delegate.CPU,
                )
            except Exception:
                base_options = base_options_cls(model_asset_buffer=model_bytes)

            options = vision.ImageSegmenterOptions(
                base_options=base_options,
                running_mode=vision.RunningMode.VIDEO,
                output_confidence_masks=True,
                output_category_mask=False,
            )
            self._segmenter = vision.ImageSegmenter.create_from_options(options)
            self._mp = mp
            self.available = True
        except Exception as exc:
            self.available = False
            self.error = str(exc)
            self._segmenter = None

    def reset(self) -> None:
        self._prev_work_mask = None
        self._cached_work_mask = None
        self._frame_count = 0

    def close(self) -> None:
        if self._segmenter is not None and hasattr(self._segmenter, "close"):
            try:
                self._segmenter.close()
            except Exception:
                pass
        self._segmenter = None
        self.available = False
        self.reset()

    def _next_timestamp_ms(self, timestamp_ms: int | None) -> int:
        ts = int(timestamp_ms) if timestamp_ms is not None else (self._last_ts_ms + 33)
        if ts <= self._last_ts_ms:
            ts = self._last_ts_ms + 1
        self._last_ts_ms = ts
        return ts

    def _wrap_rgb(self, rgb: np.ndarray):
        if self._mp is not None and hasattr(self._mp, "Image") and hasattr(self._mp, "ImageFormat"):
            return self._mp.Image(image_format=self._mp.ImageFormat.SRGB, data=rgb)
        return _FallbackImage(rgb)

    def process(
        self,
        frame_bgr: np.ndarray,
        mode: CameraBgMode = "off",
        backdrop_bgr: np.ndarray | tuple[int, int, int] | None = None,
        timestamp_ms: int | None = None,
    ) -> np.ndarray:
        norm_mode = normalize_camera_bg_mode(mode)
        if norm_mode == "off":
            self.reset()
            return frame_bgr
        if not self.available or self._segmenter is None:
            return frame_bgr
        if (
            frame_bgr is None
            or not hasattr(frame_bgr, "ndim")
            or frame_bgr.ndim != 3
            or frame_bgr.shape[2] != 3
        ):
            return frame_bgr
        height, width = frame_bgr.shape[:2]
        if width <= 0 or height <= 0:
            return frame_bgr

        cv = self._cv
        should_infer = (self._cached_work_mask is None) or (self._frame_count % self.frame_interval == 0)
        self._frame_count += 1

        if should_infer:
            if width > self.work_width:
                work_w = self.work_width
                work_h = max(16, int(round(height * work_w / width)))
                if cv is not None and hasattr(cv, "resize"):
                    work_bgr = cv.resize(frame_bgr, (work_w, work_h), interpolation=cv.INTER_LINEAR)
                else:
                    yi = np.linspace(0, height - 1, work_h).astype(np.int32)
                    xi = np.linspace(0, width - 1, work_w).astype(np.int32)
                    work_bgr = frame_bgr[np.ix_(yi, xi)]
            else:
                work_w, work_h = width, height
                work_bgr = frame_bgr

            if cv is not None and hasattr(cv, "cvtColor"):
                work_rgb = cv.cvtColor(work_bgr, cv.COLOR_BGR2RGB)
            else:
                work_rgb = np.ascontiguousarray(work_bgr[:, :, ::-1])

            try:
                ts_ms = self._next_timestamp_ms(timestamp_ms)
                mp_img = self._wrap_rgb(work_rgb)
                if hasattr(self._segmenter, "segment_for_video"):
                    result = self._segmenter.segment_for_video(mp_img, ts_ms)
                else:
                    result = self._segmenter.segment(mp_img)
                raw_mask = extract_foreground_mask(result)
            except Exception:
                raw_mask = None

            if raw_mask is not None:
                if raw_mask.shape != (work_h, work_w):
                    if cv is not None and hasattr(cv, "resize"):
                        raw_mask = cv.resize(raw_mask, (work_w, work_h), interpolation=cv.INTER_LINEAR)
                    else:
                        yi = np.linspace(0, raw_mask.shape[0] - 1, work_h).astype(np.int32)
                        xi = np.linspace(0, raw_mask.shape[1] - 1, work_w).astype(np.int32)
                        raw_mask = raw_mask[np.ix_(yi, xi)]

                if self._prev_work_mask is not None and self._prev_work_mask.shape == raw_mask.shape:
                    smooth_mask = (
                        self.temporal_alpha * raw_mask
                        + (1.0 - self.temporal_alpha) * self._prev_work_mask
                    ).astype(np.float32)
                else:
                    smooth_mask = raw_mask.astype(np.float32, copy=False)
                self._prev_work_mask = smooth_mask

                if cv is not None and hasattr(cv, "GaussianBlur"):
                    k = self.feather_ksize
                    smooth_mask = cv.GaussianBlur(smooth_mask, (k, k), 0)
                self._cached_work_mask = np.clip(smooth_mask * 255.0 + 0.5, 0.0, 255.0).astype(np.uint8)

        if self._cached_work_mask is None:
            return frame_bgr

        return composite_background(
            frame_bgr,
            self._cached_work_mask,
            norm_mode,
            backdrop_bgr=backdrop_bgr,
            blur_ksize=self.blur_ksize,
            cv_module=cv,
            studio_backdrop_cache=self._backdrop_cache,
        )
