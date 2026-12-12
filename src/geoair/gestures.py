from dataclasses import dataclass
from statistics import median
from typing import Literal

from .config import BOARD_SIZE, TRACKING_GAP_NS, Point
from .filtering import OneEuroFilter
from .geometry import Fit, distance, finger_posture, is_fist, is_open_palm, pinch_metrics
from .observations import HandObservation

EventKind = Literal["begin", "point", "end"]
GestureMode = Literal["pinch", "index"]

GESTURE_MODES: tuple[GestureMode, ...] = ("pinch", "index")
GESTURE_MODE_LABELS: dict[GestureMode, str] = {
    "pinch": "Çimdik (Pinch)",
    "index": "Tek Parmak (İşaret)",
}

CLOSE_CONFIRM_NS = 24_000_000
CLOSE_MARGINAL_CONFIRM_NS = 55_000_000
MAX_START_DRIFT = 75.0
MAX_MARGINAL_START_DRIFT = 42.0
BRIEF_LOSS_NS = 95_000_000
MAX_BRIEF_LOSS_FRAMES = 2
JUMP_LIMIT = 0.12 * max(BOARD_SIZE)
REAPPEAR_RESET_LIMIT = 0.10 * max(BOARD_SIZE)
DEFAULT_PINCH_START = 0.30
DEFAULT_PINCH_END = 0.40
# A ratio this far above the release threshold is an unambiguous open hand and cuts instantly.
# Borderline readings (end <= ratio < end + margin) freeze the pen and must be confirmed by the
# next frame, so a single noisy landmark frame no longer splits a stroke in two.
RELEASE_CLEAR_MARGIN = 0.10
# A fist seen during an active stroke only ends it once it persists this long (and for at least
# FIST_END_FRAMES frames); shorter fist readings are usually landmark collapses during fast motion.
FIST_END_FRAMES = 3
FIST_END_NS = 150_000_000
PALM_ERASER_FRAMES = 4
PALM_ERASER_RELEASE_FRAMES = 2


@dataclass(frozen=True)
class PenEvent:
    kind: EventKind
    time_ns: int
    point: Point | None = None
    ratio: float | None = None
    opening: bool = False
    eraser: bool = False


class GestureEngine:
    def __init__(
        self,
        sensitivity: float = 1.0,
        mirror: bool = True,
        min_cutoff: float = 1.85,
        beta: float = 0.015,
        mode: GestureMode = "pinch",
        pinch_start: float = DEFAULT_PINCH_START,
        pinch_end: float = DEFAULT_PINCH_END,
        active_margin: float = 0.0,
        z_weight: float = 0.38,
        palm_eraser: bool = False,
    ):
        self.filter = OneEuroFilter(min_cutoff, beta)
        self.mirror = mirror
        self.sensitivity = sensitivity
        self.pinch_start = pinch_start
        self.pinch_end = pinch_end
        self.active_margin = max(0.0, min(0.20, float(active_margin)))
        self.z_weight = max(0.0, min(1.0, float(z_weight)))
        self.palm_eraser = bool(palm_eraser)
        self.mode: GestureMode = mode if mode in GESTURE_MODES else "pinch"
        self.active = False
        self.palm_erasing = False
        self.reset()

    @property
    def thresholds(self):
        start = self.pinch_start * self.sensitivity
        end = max(start + 0.04, self.pinch_end * self.sensitivity)
        return start, end

    @property
    def pinch_closeness(self) -> float:
        if self.mode != "pinch" or self.last_ratio is None or self.last_fist:
            return 0.0
        start, end = self.thresholds
        far = end + 0.16
        if self.last_ratio >= far:
            return 0.0
        if self.last_ratio <= start:
            return 1.0
        return (far - self.last_ratio) / max(far - start, 1e-6)

    def reset(self, time_ns: int = 0) -> tuple[PenEvent, ...]:
        events: tuple[PenEvent, ...] = ()
        if self.palm_erasing:
            events += (PenEvent("end", time_ns, eraser=True),)
        elif self.active:
            events += (PenEvent("end", time_ns),)
        self.active = False
        self.palm_erasing = False
        self._palm_streak = 0
        self._palm_off_streak = 0
        self.armed = False
        self.close_since = self.last_time = None
        self.close_point = None
        self.close_raw_point: Point | None = None
        self.close_marginal = False
        self.cursor = None
        self.raw_cursor: Point | None = None
        self.prev_ratio = None
        self.prev_ratio_time_ns = None
        self.last_ratio = None
        self.last_fist = False
        self.prev_cursor = None
        self.prev_raw_cursor = None
        self._loss_since = None
        self._loss_frames = 0
        self._open_streak = 0
        self._fist_streak = 0
        self._fist_since = None
        self._pending_release_frames = 0
        self._active_palm: float | None = None
        self.filter.reset()
        return events

    def _handle_missing(self, time_ns: int, events: tuple[PenEvent, ...]) -> tuple[PenEvent, ...]:
        self.cursor = None
        self.raw_cursor = None
        self.close_since = self.close_point = self.close_raw_point = None
        self.close_marginal = False
        self._open_streak = 0
        self._fist_streak = 0
        self._fist_since = None
        self._pending_release_frames = 0
        self.last_ratio = None
        self.last_fist = False
        if self._loss_since is None:
            self._loss_since = time_ns
        self._loss_frames += 1
        exceeded = (
            self._loss_frames > MAX_BRIEF_LOSS_FRAMES
            or (time_ns - self._loss_since > BRIEF_LOSS_NS)
            or (self.last_time is not None and time_ns - self.last_time > BRIEF_LOSS_NS)
        )
        if exceeded:
            return events + self.reset(time_ns)
        return events

    def update(self, observation: HandObservation) -> tuple[PenEvent, ...]:
        time_ns = observation.time_ns
        if self.last_time is not None and time_ns <= self.last_time:
            return ()
        events: tuple[PenEvent, ...] = ()
        if self.last_time is not None and time_ns - self.last_time > TRACKING_GAP_NS:
            events = self.reset(time_ns)
        width, height = observation.frame_size
        if width <= 0 or height <= 0 or not observation.detected:
            return self._handle_missing(time_ns, events)

        aspect = width / height
        if self.mode == "index":
            posture = finger_posture(observation.landmarks, aspect, observation.depths, self.z_weight)
            if posture is None:
                return self._handle_missing(time_ns, events)
            metrics = None
            start_ratio = None
            ratio = None
        else:
            metrics = pinch_metrics(observation.landmarks, aspect, observation.depths, self.z_weight)
            if metrics is None:
                return self._handle_missing(time_ns, events)
            start_ratio = metrics.tip_distance / metrics.palm
            if self.active:
                if self._active_palm is None or metrics.palm >= self._active_palm:
                    self._active_palm = (
                        metrics.palm
                        if self._active_palm is None
                        else self._active_palm + 0.35 * (metrics.palm - self._active_palm)
                    )
                else:
                    self._active_palm = max(
                        0.82 * self._active_palm,
                        self._active_palm + 0.08 * (metrics.palm - self._active_palm),
                    )
                eff_palm = max(metrics.palm, self._active_palm)
                ratio = metrics.hold_distance / eff_palm
            else:
                self._active_palm = metrics.palm
                ratio = start_ratio
            posture = None

        was_lost = self._loss_since is not None
        self._loss_since = None
        self._loss_frames = 0

        self.last_time = time_ns
        index = observation.landmarks[8]
        if self.mode == "pinch" and ratio is not None:
            start_th, end_th = self.thresholds
            span = max(end_th - start_th, 1e-6)
            blend = max(0.0, min(1.0, (end_th - ratio) / span)) * 0.25
            if blend > 0.0:
                thumb = observation.landmarks[4]
                index = (
                    index[0] * (1.0 - blend) + thumb[0] * blend,
                    index[1] * (1.0 - blend) + thumb[1] * blend,
                )
        fit = Fit.cover(observation.frame_size, BOARD_SIZE)
        margin = max(0.0, min(0.20, self.active_margin))
        if margin > 0.0:
            span = max(1.0 - 2.0 * margin, 1e-6)
            index = (
                max(0.0, min(1.0, (index[0] - margin) / span)),
                max(0.0, min(1.0, (index[1] - margin) / span)),
            )
        else:
            index = (max(0.0, min(1.0, index[0])), max(0.0, min(1.0, index[1])))
        projected = fit.project(index, self.mirror)
        raw_cursor = (
            max(0.0, min(float(BOARD_SIZE[0]), projected[0])),
            max(0.0, min(float(BOARD_SIZE[1]), projected[1])),
        )
        if (
            was_lost
            and self.active
            and self.prev_raw_cursor is not None
            and distance(self.prev_raw_cursor, raw_cursor) > REAPPEAR_RESET_LIMIT
        ):
            events += self.reset(time_ns)
            self.last_time = time_ns
            self.cursor = self.filter.update(raw_cursor, time_ns)
            self.raw_cursor = raw_cursor
            self.prev_cursor = self.cursor
            self.prev_raw_cursor = raw_cursor
            if self.mode == "pinch":
                self.prev_ratio = ratio
                self.prev_ratio_time_ns = time_ns
            return events

        filtered_cursor = self.filter.update(raw_cursor, time_ns)
        jump_dist = max(
            distance(self.prev_raw_cursor, raw_cursor) if self.prev_raw_cursor is not None else 0.0,
            distance(self.prev_cursor, filtered_cursor) if self.prev_cursor is not None else 0.0,
        )
        self.cursor = filtered_cursor
        self.raw_cursor = raw_cursor

        if self.palm_eraser:
            palm_open = is_open_palm(observation.landmarks, aspect, observation.depths, self.z_weight)
            if palm_open:
                self._palm_streak += 1
                self._palm_off_streak = 0
                if self._palm_streak >= PALM_ERASER_FRAMES:
                    palm_pt = observation.landmarks[9]
                    if margin > 0.0:
                        span = max(1.0 - 2.0 * margin, 1e-6)
                        palm_pt = (
                            max(0.0, min(1.0, (palm_pt[0] - margin) / span)),
                            max(0.0, min(1.0, (palm_pt[1] - margin) / span)),
                        )
                    else:
                        palm_pt = (max(0.0, min(1.0, palm_pt[0])), max(0.0, min(1.0, palm_pt[1])))
                    palm_proj = fit.project(palm_pt, self.mirror)
                    palm_cursor = (
                        max(0.0, min(float(BOARD_SIZE[0]), palm_proj[0])),
                        max(0.0, min(float(BOARD_SIZE[1]), palm_proj[1])),
                    )
                    self.cursor = palm_cursor
                    if self.active:
                        self.active = False
                        events += (PenEvent("end", time_ns, opening=True),)
                    if not self.palm_erasing:
                        self.palm_erasing = True
                        events += (PenEvent("begin", time_ns, palm_cursor, eraser=True),)
                    else:
                        events += (PenEvent("point", time_ns, palm_cursor, eraser=True),)
                    self.close_since = self.close_point = self.close_raw_point = None
                    self.prev_cursor = self.cursor
                    self.prev_raw_cursor = raw_cursor
                    return events
            else:
                self._palm_streak = 0
                if self.palm_erasing:
                    self._palm_off_streak += 1
                    if self._palm_off_streak >= PALM_ERASER_RELEASE_FRAMES:
                        self.palm_erasing = False
                        self._palm_off_streak = 0
                        events += (PenEvent("end", time_ns, eraser=True),)

        if self.mode == "index":
            assert posture is not None
            if not self.armed:
                self.armed = posture.release_now
            elif self.active:
                if posture.release_now or (jump_dist > JUMP_LIMIT and posture.opening_tendency):
                    self.active = False
                    events += (PenEvent("end", time_ns, opening=True),)
                else:
                    events += (PenEvent("point", time_ns, self.cursor, None),)
            else:
                if not posture.only_index_start:
                    self.close_since = self.close_point = None
                elif self.close_since is None:
                    self.close_since = time_ns
                    self.close_point = self.cursor
                elif time_ns - self.close_since >= CLOSE_CONFIRM_NS:
                    self.active = True
                    events += (
                        PenEvent("begin", self.close_since, self.close_point, None),
                        PenEvent("point", time_ns, self.cursor, None),
                    )
                    self.close_since = self.close_point = None
            self.prev_cursor = self.cursor
            self.prev_raw_cursor = raw_cursor
            return events

        assert ratio is not None
        self.last_ratio = ratio
        fist = is_fist(observation.landmarks, aspect, observation.depths, self.z_weight)
        self.last_fist = fist
        if fist:
            if self._fist_streak == 0:
                self._fist_since = time_ns
            self._fist_streak += 1
        else:
            self._fist_streak = 0
            self._fist_since = None
        start, end = self.thresholds
        dr = (ratio - self.prev_ratio) if self.prev_ratio is not None else 0.0
        dt_s = (
            (time_ns - self.prev_ratio_time_ns) * 1e-9
            if self.prev_ratio_time_ns is not None
            else 0.0
        )
        opening_rate = dr / dt_s if dt_s > 0 else 0.0
        opening_step = (
            self.prev_ratio is not None
            and ratio >= start + 0.65 * (end - start)
            and dr >= 0.025
            and opening_rate >= 1.2
        )
        self._open_streak = self._open_streak + 1 if opening_step else 0
        fast_opening = self._open_streak >= 2
        opening_tendency = (ratio > start) or (self.prev_ratio is not None and dr >= 0.03)

        if not self.armed:
            assert start_ratio is not None
            if fist:
                self.close_since = self.close_point = self.close_raw_point = None
                self.close_marginal = False
                self._open_streak = 0
            else:
                self.armed = start_ratio >= end
        elif self.active:
            clear_open = ratio >= end + RELEASE_CLEAR_MARGIN
            closing_back = dr <= -0.004 and ratio < end + RELEASE_CLEAR_MARGIN
            grazing_motion = ratio < end + 0.05 and jump_dist >= 8.0
            needed_pending = 3 if closing_back else (2 if grazing_motion else 1)
            confirmed_open = ratio >= end and self._pending_release_frames >= needed_pending
            jump_release = jump_dist > JUMP_LIMIT and opening_tendency
            fist_confirmed = (
                fist
                and self._fist_streak >= FIST_END_FRAMES
                and self._fist_since is not None
                and time_ns - self._fist_since >= FIST_END_NS
            )
            if clear_open or confirmed_open or fast_opening or jump_release or fist_confirmed:
                self.active = False
                self._open_streak = 0
                self._fist_streak = 0
                self._fist_since = None
                self._pending_release_frames = 0
                self._active_palm = None
                events += (PenEvent("end", time_ns, ratio=ratio, opening=True),)
            elif ratio >= end:
                # Borderline opening: freeze the pen (no new point) until subsequent frames confirm it.
                self._pending_release_frames += 1
            elif fist:
                # Brief fist reading: hold the stroke without appending a point.
                self._pending_release_frames = 0
            else:
                self._pending_release_frames = 0
                events += (PenEvent("point", time_ns, self.cursor, ratio),)
        else:
            assert start_ratio is not None and metrics is not None
            is_marginal = start_ratio > max(0.0, start - 0.06)
            if fist:
                self.armed = False
                self.close_since = self.close_point = self.close_raw_point = None
                self.close_marginal = False
                self._open_streak = 0
            elif start_ratio > start:
                self.close_since = self.close_point = self.close_raw_point = None
                self.close_marginal = False
            elif self.close_since is None:
                self.close_since = time_ns
                self.close_point = self.cursor
                self.close_raw_point = raw_cursor
                self.close_marginal = is_marginal
            elif (
                self.close_raw_point is not None
                and distance(self.close_raw_point, raw_cursor)
                > (
                    MAX_MARGINAL_START_DRIFT
                    if (self.close_marginal or is_marginal)
                    else MAX_START_DRIFT
                )
            ):
                self.close_since = time_ns
                self.close_point = self.cursor
                self.close_raw_point = raw_cursor
                self.close_marginal = is_marginal
            else:
                confirm_ns = (
                    CLOSE_MARGINAL_CONFIRM_NS
                    if start_ratio > max(0.0, start - 0.04)
                    else CLOSE_CONFIRM_NS
                )
                if time_ns - self.close_since >= confirm_ns:
                    self.active = True
                    self._open_streak = 0
                    self._pending_release_frames = 0
                    self._active_palm = metrics.palm
                    events += (
                        PenEvent("begin", self.close_since, self.close_point, start_ratio),
                        PenEvent("point", time_ns, self.cursor, start_ratio),
                    )
                    self.close_since = self.close_point = self.close_raw_point = None
                    self.close_marginal = False

        self.prev_ratio = ratio
        self.prev_ratio_time_ns = time_ns
        self.prev_cursor = self.cursor
        self.prev_raw_cursor = raw_cursor
        return events

class PinchCalibrator:
    """Two-stage guided hand calibrator computing personalized (pinch_start, pinch_end)."""

    def __init__(self, samples_per_stage: int = 24, z_weight: float = 0.20):
        self.samples_per_stage = max(8, int(samples_per_stage))
        self.z_weight = max(0.0, min(1.0, float(z_weight)))
        self.stage: Literal["open", "pinch", "done"] = "open"
        self.open_samples: list[float] = []
        self.pinch_samples: list[float] = []
        self.result: tuple[float, float] | None = None

    @property
    def progress(self) -> float:
        if self.stage == "open":
            return len(self.open_samples) / self.samples_per_stage
        if self.stage == "pinch":
            return len(self.pinch_samples) / self.samples_per_stage
        return 1.0

    def feed(self, observation: HandObservation) -> tuple[float, float] | None:
        if self.stage == "done":
            return self.result
        width, height = observation.frame_size
        if width <= 0 or height <= 0 or not observation.detected:
            return None
        aspect = width / height
        if is_fist(observation.landmarks, aspect, observation.depths, self.z_weight):
            return None
        metrics = pinch_metrics(observation.landmarks, aspect, observation.depths, self.z_weight)
        if metrics is None:
            return None
        ratio = metrics.tip_distance / metrics.palm
        if self.stage == "open":
            # Accept clearly open hand readings (> 0.35)
            if ratio >= 0.35:
                self.open_samples.append(ratio)
                if len(self.open_samples) >= self.samples_per_stage:
                    self.stage = "pinch"
        elif self.stage == "pinch":
            open_med = median(self.open_samples)
            # Accept pinched readings meaningfully tighter than open hand
            if ratio < open_med * 0.78:
                self.pinch_samples.append(ratio)
                if len(self.pinch_samples) >= self.samples_per_stage:
                    pinch_med = median(self.pinch_samples)
                    gap = max(open_med - pinch_med, 0.12)
                    start = round(max(0.16, min(0.44, pinch_med + 0.32 * gap)), 2)
                    end = round(max(start + 0.09, min(0.58, pinch_med + 0.58 * gap)), 2)
                    self.result = (start, end)
                    self.stage = "done"
                    return self.result
        return None
