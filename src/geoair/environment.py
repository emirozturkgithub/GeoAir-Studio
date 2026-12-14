from __future__ import annotations

from dataclasses import dataclass
from math import hypot
from typing import Literal, Sequence

import numpy as np

from .config import Point
from .observations import HandObservation

WarningLevel = Literal["ok", "warn", "alert"]


@dataclass(frozen=True)
class EnvironmentStatus:
    level: WarningLevel = "ok"
    code: str = "ok"
    message: str = ""
    luma: float = 128.0
    palm_span: float = 0.0


def _hand_palm_span(landmarks: Sequence[Point]) -> float:
    if len(landmarks) != 21:
        return 0.0
    w0, m9 = landmarks[0], landmarks[9]
    return hypot(w0[0] - m9[0], w0[1] - m9[1])


def _hand_pinch_ratio(landmarks: Sequence[Point]) -> float | None:
    span = _hand_palm_span(landmarks)
    if span <= 1e-5:
        return None
    t4, i8 = landmarks[4], landmarks[8]
    return hypot(t4[0] - i8[0], t4[1] - i8[1]) / span


def _hand_pinch_center(landmarks: Sequence[Point]) -> Point:
    t4, i8 = landmarks[4], landmarks[8]
    return ((t4[0] + i8[0]) * 0.5, (t4[1] + i8[1]) * 0.5)


def measure_frame_luma(pixels: np.ndarray | None) -> float:
    """Fast subsampled mean luminance in [0, 255] (<0.05 ms on 720p frames)."""
    if pixels is None or not hasattr(pixels, "ndim") or pixels.size == 0:
        return 128.0
    step = max(1, min(pixels.shape[0], pixels.shape[1]) // 40)
    sample = pixels[::step, ::step]
    if sample.ndim == 2:
        return float(np.mean(sample))
    if sample.ndim == 3 and sample.shape[2] >= 3:
        # BGR channel weights (OpenCV format)
        b = sample[:, :, 0].astype(np.float32)
        g = sample[:, :, 1].astype(np.float32)
        r = sample[:, :, 2].astype(np.float32)
        return float(np.mean(0.114 * b + 0.587 * g + 0.299 * r))
    return float(np.mean(sample))


def assess_environment(
    pixels: np.ndarray | None,
    observation: HandObservation | None,
    *,
    low_light_luma: float = 42.0,
    high_light_luma: float = 232.0,
    min_palm_span: float = 0.065,
    max_palm_span: float = 0.38,
) -> EnvironmentStatus:
    """Evaluate camera lighting and hand-to-camera distance for live guidance badges."""
    luma = measure_frame_luma(pixels)
    palm_span = (
        _hand_palm_span(observation.landmarks)
        if observation is not None and observation.detected
        else 0.0
    )

    if pixels is not None and luma < low_light_luma:
        return EnvironmentStatus("alert", "low_light", "Ortam karanlık • Işığı artırın", luma, palm_span)
    if pixels is not None and luma > high_light_luma:
        return EnvironmentStatus("warn", "overexposed", "Aşırı ışık • Parlamayı azaltın", luma, palm_span)
    if palm_span > 0.0:
        if palm_span > max_palm_span:
            return EnvironmentStatus("warn", "too_close", "El çok yakın • Biraz uzaklaşın", luma, palm_span)
        if palm_span < min_palm_span:
            return EnvironmentStatus("warn", "too_far", "El çok uzak • Kameraya yaklaşın", luma, palm_span)
    return EnvironmentStatus("ok", "ok", "", luma, palm_span)


class TwoHandZoomController:
    """Detects simultaneous two-hand pinch-to-zoom and returns smooth target scale."""

    def __init__(
        self,
        pinch_threshold: float = 0.44,
        release_threshold: float = 0.56,
        min_scale: float = 0.5,
        max_scale: float = 2.5,
        confirm_frames: int = 2,
        min_start_distance: float = 0.14,
    ):
        self.pinch_threshold = pinch_threshold
        self.release_threshold = release_threshold
        self.min_scale = min_scale
        self.max_scale = max_scale
        self.confirm_frames = max(1, int(confirm_frames))
        self.min_start_distance = max(0.04, float(min_start_distance))
        self.active: bool = False
        self._streak: int = 0
        self._anchor_dist: float = 0.0
        self._base_scale: float = 1.0
        self._smooth_scale: float = 1.0

    def reset(self):
        self.active = False
        self._streak = 0
        self._anchor_dist = 0.0

    def update(
        self,
        observation: HandObservation | None,
        current_scale: float,
        *,
        min_scale: float | None = None,
        max_scale: float | None = None,
    ) -> tuple[bool, float | None]:
        """Returns (is_active, new_scale_or_None)."""
        if observation is None or not observation.two_hands_detected:
            self.reset()
            return False, None

        r1 = _hand_pinch_ratio(observation.landmarks)
        r2 = _hand_pinch_ratio(observation.secondary_landmarks)
        if r1 is None or r2 is None:
            self.reset()
            return False, None

        limit = self.release_threshold if self.active else self.pinch_threshold
        both_pinched = r1 <= limit and r2 <= limit
        if not both_pinched:
            self.reset()
            return False, None

        c1 = _hand_pinch_center(observation.landmarks)
        c2 = _hand_pinch_center(observation.secondary_landmarks)
        dist = hypot(c1[0] - c2[0], c1[1] - c2[1])
        if dist < 0.04:
            return self.active, None

        lo = self.min_scale if min_scale is None else min_scale
        hi = self.max_scale if max_scale is None else max_scale

        if not self.active:
            p1 = (
                0.5 * (observation.landmarks[0][0] + observation.landmarks[9][0]),
                0.5 * (observation.landmarks[0][1] + observation.landmarks[9][1]),
            )
            p2 = (
                0.5 * (observation.secondary_landmarks[0][0] + observation.secondary_landmarks[9][0]),
                0.5 * (observation.secondary_landmarks[0][1] + observation.secondary_landmarks[9][1]),
            )
            palm_dist = hypot(p1[0] - p2[0], p1[1] - p2[1])
            if dist < self.min_start_distance or palm_dist < self.min_start_distance:
                self.reset()
                return False, None
            self._streak += 1
            if self._streak < self.confirm_frames:
                return False, None
            self.active = True
            self._anchor_dist = dist
            self._base_scale = float(current_scale)
            self._smooth_scale = float(current_scale)
            return True, None

        ratio = dist / max(self._anchor_dist, 1e-4)
        raw_target = max(lo, min(hi, self._base_scale * ratio))
        self._smooth_scale = self._smooth_scale + 0.35 * (raw_target - self._smooth_scale)
        rounded = round(self._smooth_scale, 2)
        if abs(rounded - current_scale) < 0.02:
            return True, None
        return True, rounded
