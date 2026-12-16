from dataclasses import dataclass
from statistics import median
from typing import Literal

from .config import BOARD_SIZE, TRACKING_GAP_NS, Point
from .filtering import OneEuroFilter
from .geometry import (
    Fit,
    distance,
    finger_posture,
    is_fist,
    is_open_palm,
    is_relaxed_closed_palm,
    pinch_metrics,
)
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
INDEX_CLOSE_CONFIRM_NS = 30_000_000
INDEX_MAX_START_DRIFT = 140.0
INDEX_RELEASE_CONFIRM_FRAMES = 4
INDEX_CLEAR_RELEASE_CONFIRM_FRAMES = 2
MAX_START_DRIFT = 75.0
MAX_MARGINAL_START_DRIFT = 42.0
BRIEF_LOSS_NS = 135_000_000
MAX_BRIEF_LOSS_FRAMES = 4
JUMP_LIMIT = 0.12 * max(BOARD_SIZE)
HARD_JUMP_LIMIT = 0.185 * max(BOARD_SIZE)
REAPPEAR_RESET_LIMIT = 0.10 * max(BOARD_SIZE)
REAPPEAR_MAX_RAW_LIMIT = 0.16 * max(BOARD_SIZE)
DEFAULT_PINCH_START = 0.25
DEFAULT_PINCH_END = 0.31
# A ratio this far above the release threshold is an unambiguous open hand and cuts instantly.
# Borderline readings (end <= ratio < end + margin) freeze the pen and must be confirmed by the
# next frame, so a single noisy landmark frame no longer splits a stroke in two.
RELEASE_CLEAR_MARGIN = 0.10
RELEASE_REARM_COOLDOWN_NS = 65_000_000
EDGE_EXIT_MARGIN = 0.04
BOTTOM_EXIT_Y = 0.94
BOTTOM_EDGE_MARGIN = 0.0
# A fist seen during an active stroke only ends it once it persists this long (and for at least
# FIST_END_FRAMES frames); shorter fist readings are usually landmark collapses during fast motion.
FIST_END_FRAMES = 3
FIST_END_NS = 150_000_000
PALM_ERASER_FRAMES = 4
PALM_ERASER_RELEASE_FRAMES = 2
PALM_ERASER_COOLDOWN_NS = 150_000_000
PALM_ERASER_JUMP_LIMIT = 220.0
PALM_WIPE_LEG_PX = 45.0
PALM_WIPE_RETURN_PX = 40.0
POST_DRAW_PALM_COOLDOWN_NS = 500_000_000
DOUBLE_OPEN_CLEAR_WINDOW_NS = 3_200_000_000
DOUBLE_OPEN_CLEAR_COOLDOWN_NS = 2_000_000_000
DOUBLE_OPEN_CLEAR_PALM_SUPPRESS_NS = 450_000_000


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
        min_cutoff: float = 0.85,
        beta: float = 0.030,
        mode: GestureMode = "pinch",
        pinch_start: float = DEFAULT_PINCH_START,
        pinch_end: float = DEFAULT_PINCH_END,
        active_margin: float = 0.0,
        bottom_margin: float = 0.0,
        z_weight: float = 0.00,
        palm_eraser: bool = False,
        bottom_reach_crop: bool = False,
        double_open_clear: bool = True,
    ):
        self.filter = OneEuroFilter(min_cutoff, beta)
        self._palm_filter = OneEuroFilter(min_cutoff, beta)
        self.mirror = mirror
        self.sensitivity = sensitivity
        self.pinch_start = pinch_start
        self.pinch_end = pinch_end
        self.active_margin = max(0.0, min(0.20, float(active_margin)))
        self.bottom_margin = max(0.0, min(0.25, float(bottom_margin)))
        self.z_weight = max(0.0, min(1.0, float(z_weight)))
        self.palm_eraser = bool(palm_eraser)
        self.bottom_reach_crop = bool(bottom_reach_crop)
        self.double_open_clear = bool(double_open_clear)
        self.mode: GestureMode = mode if mode in GESTURE_MODES else "pinch"
        self.active = False
        self.palm_erasing = False
        self._sustained_open_frames: int = 0
        self._index_release_frames: int = 0
        self._index_clear_release_frames: int = 0
        self._index_release_pending: bool = False
        self._doc_stage: int = 0
        self._double_open_cycle_times: list[int] = []
        self._doc_cooldown_until_ns: int = 0
        self._clear_board_pending: bool = False
        self._palm_suppress_until_ns: int = 0
        self._palm_wipe_anchor: Point | None = None
        self._palm_wipe_dir_x: int = 0
        self._palm_wipe_peak_x: float = 0.0
        self._palm_wipe_dir_y: int = 0
        self._palm_wipe_peak_y: float = 0.0
        self._last_active_ns: int | None = None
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
        self._palm_cooldown_until_ns = 0
        self._release_cooldown_until_ns = 0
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
        self._last_norm_index: Point | None = None
        self._prev_palm_cursor: Point | None = None
        self._prev_raw_palm_cursor: Point | None = None
        self._loss_since = None
        self._loss_frames = 0
        self._open_streak = 0
        self._fist_streak = 0
        self._fist_since = None
        self._pending_release_frames = 0
        self._sustained_open_frames = 0
        self._index_release_frames = 0
        self._index_clear_release_frames = 0
        self._index_release_pending = False
        self._active_palm: float | None = None
        self._stroke_palm_ref: float | None = None
        self._last_active_ns = None
        self._reset_palm_wipe()
        self._reset_double_open_clear()
        self._clear_board_pending = False
        self.filter.reset()
        self._palm_filter.reset()
        return events

    def _reset_palm_wipe(self) -> None:
        self._palm_wipe_anchor = None
        self._palm_wipe_dir_x = 0
        self._palm_wipe_peak_x = 0.0
        self._palm_wipe_dir_y = 0
        self._palm_wipe_peak_y = 0.0

    def _reset_double_open_clear(self) -> None:
        self._doc_stage = 0
        self._double_open_cycle_times.clear()

    def consume_clear_board_gesture(self) -> bool:
        if self._clear_board_pending:
            self._clear_board_pending = False
            return True
        return False

    def _update_double_open_clear(self, time_ns: int, palm_open: bool, fist_now: bool) -> bool:
        if not self.double_open_clear or self.active or time_ns < self._doc_cooldown_until_ns:
            self._reset_double_open_clear()
            return False
        self._double_open_cycle_times = [
            t for t in self._double_open_cycle_times if (time_ns - t) <= DOUBLE_OPEN_CLEAR_WINDOW_NS
        ]
        if self._doc_stage == 0:
            if palm_open:
                self._doc_stage = 1
        elif self._doc_stage == 1:
            if fist_now:
                self._doc_stage = 2
        elif self._doc_stage == 2:
            if palm_open:
                self._double_open_cycle_times.append(time_ns)
                self._double_open_cycle_times = [
                    t for t in self._double_open_cycle_times if (time_ns - t) <= DOUBLE_OPEN_CLEAR_WINDOW_NS
                ]
                if len(self._double_open_cycle_times) >= 2:
                    self._clear_board_pending = True
                    self._doc_cooldown_until_ns = time_ns + DOUBLE_OPEN_CLEAR_COOLDOWN_NS
                    self._palm_cooldown_until_ns = max(
                        self._palm_cooldown_until_ns,
                        time_ns + DOUBLE_OPEN_CLEAR_PALM_SUPPRESS_NS,
                    )
                    self._palm_suppress_until_ns = max(
                        self._palm_suppress_until_ns,
                        time_ns + DOUBLE_OPEN_CLEAR_PALM_SUPPRESS_NS,
                    )
                    self._reset_double_open_clear()
                    return True
                self._doc_stage = 1
        return False

    @staticmethod
    def _is_near_frame_edge(norm_pt: Point | None) -> bool:
        if norm_pt is None:
            return False
        nx, ny = norm_pt
        return (
            nx <= EDGE_EXIT_MARGIN
            or nx >= 1.0 - EDGE_EXIT_MARGIN
            or ny <= EDGE_EXIT_MARGIN
            or ny >= 0.975
        )

    def _handle_missing(self, time_ns: int, events: tuple[PenEvent, ...]) -> tuple[PenEvent, ...]:
        was_near_edge = self._is_near_frame_edge(self._last_norm_index)
        self.cursor = None
        self.raw_cursor = None
        self.close_since = self.close_point = self.close_raw_point = None
        self.close_marginal = False
        self._open_streak = 0
        self._fist_streak = 0
        self._fist_since = None
        self._pending_release_frames = 0
        self._sustained_open_frames = 0
        self._index_release_frames = 0
        self._index_clear_release_frames = 0
        self._index_release_pending = False
        self.last_ratio = None
        self.last_fist = False
        self._palm_filter.reset()
        self._prev_palm_cursor = None
        self._prev_raw_palm_cursor = None
        self._reset_palm_wipe()
        if self._loss_since is None:
            self._loss_since = time_ns
        self._loss_frames += 1
        # If the hand disappears right at a frame border (e.g., lowered off the bottom),
        # immediately end the active stroke at its last valid point without bridging or predicting.
        if self.active and was_near_edge:
            return events + self.reset(time_ns)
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
            tip_ratio = None
            ratio = None
        else:
            metrics = pinch_metrics(
                observation.landmarks,
                aspect,
                observation.depths,
                self.z_weight,
            )
            if metrics is None:
                return self._handle_missing(time_ns, events)
            start_ratio = metrics.hold_distance / metrics.palm
            wrist_near_bottom = (
                observation.landmarks[0][1] > 0.80
                or observation.landmarks[8][1] > 0.74
            )
            if self.active:
                # Active release uses direct uninflated tip distance / palm so slowly
                # separating fingertips never remain stuck via DIP hold_distance or palm inflation.
                # Near/past the bottom frame border, floor palm against active baseline so
                # wrist clipping does not artificially spike tip_ratio above pinch_end.
                if wrist_near_bottom and self._active_palm is not None:
                    effective_palm = max(metrics.palm, self._active_palm * 0.92)
                    if metrics.palm > self._active_palm:
                        self._active_palm = metrics.palm
                    self._stroke_palm_ref = metrics.palm
                else:
                    effective_palm = metrics.palm
                    self._active_palm = metrics.palm
                    self._stroke_palm_ref = metrics.palm
                tip_ratio = metrics.tip_distance / effective_palm
                if (
                    self.mode == "pinch"
                    and self.active
                    and observation.landmarks[8][1] > 0.78
                    and self._stroke_palm_ref is not None
                    and metrics.palm < self._stroke_palm_ref * 0.85
                ):
                    tip_ratio = min(tip_ratio, metrics.tip_distance / (self._stroke_palm_ref * 0.85))
                ratio = tip_ratio
            else:
                tip_ratio = metrics.tip_distance / metrics.palm
                self._active_palm = metrics.palm
                ratio = start_ratio
            posture = None

        was_lost = self._loss_since is not None
        self._loss_since = None
        self._loss_frames = 0

        self.last_time = time_ns
        raw_norm_index = observation.landmarks[8]
        # End immediately without appending a plunging point if the active hand exits frame bounds
        # or plunges rapidly into the bottom border (lowering hand out of camera view).
        if self.active:
            out_of_frame = (
                raw_norm_index[0] < 0.0
                or raw_norm_index[0] > 1.0
                or raw_norm_index[1] < 0.0
                or raw_norm_index[1] > 1.0
            )
            fast_bottom_drop = (
                self._last_norm_index is not None
                and raw_norm_index[1] >= 0.975
                and (raw_norm_index[1] - self._last_norm_index[1]) >= 0.055
            )
            if out_of_frame or fast_bottom_drop:
                self.active = False
                events += (PenEvent("end", time_ns, ratio=ratio, opening=True),)
                events += self.reset(time_ns)
                self.last_time = time_ns
                self._last_norm_index = raw_norm_index
                return events

        index = raw_norm_index
        if self.mode == "pinch" and self.active:
            blend = 0.20
            thumb = observation.landmarks[4]
            index = (
                index[0] * (1.0 - blend) + thumb[0] * blend,
                index[1] * (1.0 - blend) + thumb[1] * blend,
            )
        fit = Fit.cover(observation.frame_size, BOARD_SIZE)
        if self.bottom_reach_crop:
            index = (
                max(0.0, min(1.0, (index[0] - 0.05) / 0.90)),
                max(0.0, min(1.0, index[1] / 0.90)),
            )
        margin = max(0.0, min(0.20, self.active_margin))
        top_margin = margin
        bottom_margin = max(margin, max(0.0, min(0.25, self.bottom_margin)))
        if margin > 0.0:
            x_span = max(1.0 - 2.0 * margin, 1e-6)
            ix = max(0.0, min(1.0, (index[0] - margin) / x_span))
        else:
            ix = max(0.0, min(1.0, index[0]))
        if top_margin > 0.0 or bottom_margin > 0.0:
            y_span = max(1.0 - top_margin - bottom_margin, 1e-6)
            iy = max(0.0, min(1.0, (index[1] - top_margin) / y_span))
        else:
            iy = max(0.0, min(1.0, index[1]))
        index = (ix, iy)
        projected = fit.project(index, self.mirror)
        raw_cursor = (
            max(0.0, min(float(BOARD_SIZE[0]), projected[0])),
            max(0.0, min(float(BOARD_SIZE[1]), projected[1])),
        )
        if was_lost and self.active and self.prev_raw_cursor is not None:
            raw_reappear_dist = distance(self.prev_raw_cursor, raw_cursor)
            near_edge = (
                self._is_near_frame_edge(raw_norm_index)
                or self._is_near_frame_edge(self._last_norm_index)
            )
            reappear_too_far = near_edge or (raw_reappear_dist > REAPPEAR_RESET_LIMIT)
            if (
                raw_reappear_dist > REAPPEAR_RESET_LIMIT
                and not near_edge
                and raw_reappear_dist <= REAPPEAR_MAX_RAW_LIMIT
            ):
                # Allow bridging an interior horizontal/writing motion-blur dropout when the hand
                # reappears along its damped pre-dropout velocity vector, never on downward edge exits.
                predicted = self.filter.predict(time_ns)
                if predicted is not None:
                    vx, vy = self.filter.velocity
                    mx = raw_cursor[0] - self.prev_raw_cursor[0]
                    my = raw_cursor[1] - self.prev_raw_cursor[1]
                    if (
                        (mx * vx + my * vy) > 0.0
                        and my <= REAPPEAR_RESET_LIMIT * 0.75
                        and distance(predicted, raw_cursor) <= REAPPEAR_RESET_LIMIT
                    ):
                        reappear_too_far = False
            if reappear_too_far:
                events += self.reset(time_ns)
                self.last_time = time_ns
                self.cursor = self.filter.update(raw_cursor, time_ns)
                self.raw_cursor = raw_cursor
                self.prev_cursor = self.cursor
                self.prev_raw_cursor = raw_cursor
                self._last_norm_index = raw_norm_index
                if self.mode == "pinch":
                    self.prev_ratio = ratio
                    self.prev_ratio_time_ns = time_ns
                return events

        prev_vx, prev_vy = self.filter.velocity
        filtered_cursor = self.filter.update(raw_cursor, time_ns)
        jump_dist = max(
            distance(self.prev_raw_cursor, raw_cursor) if self.prev_raw_cursor is not None else 0.0,
            distance(self.prev_cursor, filtered_cursor) if self.prev_cursor is not None else 0.0,
        )
        jump_near_edge = (
            self._is_near_frame_edge(raw_norm_index)
            or self._is_near_frame_edge(self._last_norm_index)
        )
        jump_reversed = False
        if self.prev_raw_cursor is not None and (prev_vx * prev_vx + prev_vy * prev_vy) > 1.0:
            step_x = raw_cursor[0] - self.prev_raw_cursor[0]
            step_y = raw_cursor[1] - self.prev_raw_cursor[1]
            jump_reversed = (step_x * prev_vx + step_y * prev_vy) < 0.0
        self.cursor = filtered_cursor
        self.raw_cursor = raw_cursor

        palm_open = is_open_palm(observation.landmarks, aspect, observation.depths, self.z_weight)
        if self.active:
            self._last_active_ns = time_ns
        _la = getattr(self, "_last_active_ns", None)
        recent_draw = _la is not None and (time_ns - _la) < 250_000_000
        if (self.active or recent_draw) and observation.landmarks[0][1] > 0.85:
            palm_open = False
        post_draw_palm_blocked = bool(
            self.active
            or (_la is not None and (time_ns - _la) < POST_DRAW_PALM_COOLDOWN_NS)
        )
        fist_for_clear = (
            False
            if (palm_open or self.active or not self.double_open_clear)
            else is_relaxed_closed_palm(observation.landmarks, aspect, observation.depths, self.z_weight)
        )
        if self._update_double_open_clear(time_ns, palm_open, fist_for_clear):
            self._palm_streak = 0
            self._palm_off_streak = 0
            self._reset_palm_wipe()
            if self.palm_erasing:
                self.palm_erasing = False
                self._palm_filter.reset()
                self._prev_palm_cursor = None
                self._prev_raw_palm_cursor = None
                events += (PenEvent("end", time_ns, eraser=True),)
        if self.palm_eraser:
            if palm_open and time_ns >= self._palm_suppress_until_ns and not post_draw_palm_blocked:
                self._palm_streak += 1
                self._palm_off_streak = 0
                palm_pt = observation.landmarks[9]
                if self.bottom_reach_crop:
                    palm_pt = (
                        max(0.0, min(1.0, (palm_pt[0] - 0.05) / 0.90)),
                        max(0.0, min(1.0, palm_pt[1] / 0.90)),
                    )
                if margin > 0.0:
                    span = max(1.0 - 2.0 * margin, 1e-6)
                    palm_pt = (
                        max(0.0, min(1.0, (palm_pt[0] - margin) / span)),
                        max(0.0, min(1.0, (palm_pt[1] - margin) / span)),
                    )
                else:
                    palm_pt = (max(0.0, min(1.0, palm_pt[0])), max(0.0, min(1.0, palm_pt[1])))
                palm_proj = fit.project(palm_pt, self.mirror)
                raw_palm_cursor = (
                    max(0.0, min(float(BOARD_SIZE[0]), palm_proj[0])),
                    max(0.0, min(float(BOARD_SIZE[1]), palm_proj[1])),
                )
                wipe_triggered = self.palm_erasing
                if not self.palm_erasing:
                    px, py = raw_palm_cursor
                    if self._palm_wipe_anchor is None:
                        self._palm_wipe_anchor = raw_palm_cursor
                        self._palm_wipe_dir_x = 0
                        self._palm_wipe_peak_x = px
                        self._palm_wipe_dir_y = 0
                        self._palm_wipe_peak_y = py
                    else:
                        ax, ay = self._palm_wipe_anchor
                        if self._palm_wipe_dir_x == 0:
                            if abs(px - ax) >= PALM_WIPE_LEG_PX:
                                self._palm_wipe_dir_x = 1 if px > ax else -1
                                self._palm_wipe_peak_x = px
                        elif self._palm_wipe_dir_x == 1:
                            if px > self._palm_wipe_peak_x:
                                self._palm_wipe_peak_x = px
                            elif (self._palm_wipe_peak_x - px) >= PALM_WIPE_RETURN_PX:
                                wipe_triggered = True
                        elif self._palm_wipe_dir_x == -1:
                            if px < self._palm_wipe_peak_x:
                                self._palm_wipe_peak_x = px
                            elif (px - self._palm_wipe_peak_x) >= PALM_WIPE_RETURN_PX:
                                wipe_triggered = True
                        if not wipe_triggered:
                            if self._palm_wipe_dir_y == 0:
                                if abs(py - ay) >= PALM_WIPE_LEG_PX:
                                    self._palm_wipe_dir_y = 1 if py > ay else -1
                                    self._palm_wipe_peak_y = py
                            elif self._palm_wipe_dir_y == 1:
                                if py > self._palm_wipe_peak_y:
                                    self._palm_wipe_peak_y = py
                                elif (self._palm_wipe_peak_y - py) >= PALM_WIPE_RETURN_PX:
                                    wipe_triggered = True
                            elif self._palm_wipe_dir_y == -1:
                                if py < self._palm_wipe_peak_y:
                                    self._palm_wipe_peak_y = py
                                elif (py - self._palm_wipe_peak_y) >= PALM_WIPE_RETURN_PX:
                                    wipe_triggered = True
                if wipe_triggered:
                    self._palm_filter.min_cutoff = self.filter.min_cutoff
                    self._palm_filter.beta = self.filter.beta
                    if self.active:
                        self.active = False
                        self._open_streak = 0
                        self._fist_streak = 0
                        self._fist_since = None
                        self._pending_release_frames = 0
                        self._sustained_open_frames = 0
                        self._index_release_pending = False
                        self._active_palm = None
                        events += (PenEvent("end", time_ns, ratio=ratio, opening=True),)
                    jumped = (
                        self._prev_raw_palm_cursor is None
                        or distance(self._prev_raw_palm_cursor, raw_palm_cursor) > PALM_ERASER_JUMP_LIMIT
                    )
                    if not self.palm_erasing or jumped:
                        if self.palm_erasing and jumped:
                            events += (PenEvent("end", time_ns, eraser=True),)
                        self._palm_filter.reset()
                        palm_cursor = self._palm_filter.update(raw_palm_cursor, time_ns)
                        self.palm_erasing = True
                        events += (PenEvent("begin", time_ns, palm_cursor, eraser=True),)
                    else:
                        palm_cursor = self._palm_filter.update(raw_palm_cursor, time_ns)
                        events += (PenEvent("point", time_ns, palm_cursor, eraser=True),)
                    self.cursor = palm_cursor
                    self.raw_cursor = raw_palm_cursor
                    self._prev_palm_cursor = palm_cursor
                    self._prev_raw_palm_cursor = raw_palm_cursor
                    self.close_since = self.close_point = self.close_raw_point = None
                    self.prev_cursor = self.cursor
                    self.prev_raw_cursor = raw_cursor
                    self._last_norm_index = raw_norm_index
                    if self.mode == "pinch":
                        self.prev_ratio = ratio
                        self.prev_ratio_time_ns = time_ns
                    return events
            else:
                self._palm_streak = 0
                self._reset_palm_wipe()
                if self.palm_erasing:
                    self._palm_off_streak += 1
                    if self._palm_off_streak >= PALM_ERASER_RELEASE_FRAMES:
                        self.palm_erasing = False
                        self._palm_off_streak = 0
                        self.armed = True
                        self._palm_cooldown_until_ns = time_ns + PALM_ERASER_COOLDOWN_NS
                        self.close_since = self.close_point = self.close_raw_point = None
                        self.close_marginal = False
                        self._palm_filter.reset()
                        self._prev_palm_cursor = None
                        self._prev_raw_palm_cursor = None
                        events += (PenEvent("end", time_ns, eraser=True),)
                    self.prev_cursor = self.cursor
                    self.prev_raw_cursor = raw_cursor
                    self._last_norm_index = raw_norm_index
                    return events
        else:
            self._palm_streak = 0
            self._palm_off_streak = 0
            self._reset_palm_wipe()
            if self.palm_erasing:
                self.palm_erasing = False
                self.armed = True
                self._palm_cooldown_until_ns = time_ns + PALM_ERASER_COOLDOWN_NS
                self.close_since = self.close_point = self.close_raw_point = None
                self.close_marginal = False
                self._palm_filter.reset()
                self._prev_palm_cursor = None
                self._prev_raw_palm_cursor = None
                events += (PenEvent("end", time_ns, eraser=True),)
                self.prev_cursor = self.cursor
                self.prev_raw_cursor = raw_cursor
                self._last_norm_index = raw_norm_index
                return events

        if self.mode == "index":
            assert posture is not None
            if not self.armed:
                self.armed = posture.release_now
            elif self.active:
                if jump_dist > JUMP_LIMIT and posture.opening_tendency:
                    self.active = False
                    self._index_release_frames = 0
                    self._index_clear_release_frames = 0
                    self._index_release_pending = False
                    events += (PenEvent("end", time_ns, opening=True),)
                elif posture.clear_release:
                    self._index_release_frames += 1
                    self._index_clear_release_frames += 1
                    self._index_release_pending = True
                    if (
                        self._index_clear_release_frames >= INDEX_CLEAR_RELEASE_CONFIRM_FRAMES
                        or self._index_release_frames >= INDEX_RELEASE_CONFIRM_FRAMES
                    ):
                        self.active = False
                        self._index_release_frames = 0
                        self._index_clear_release_frames = 0
                        self._index_release_pending = False
                        events += (PenEvent("end", time_ns, opening=True),)
                elif posture.release_now:
                    self._index_release_frames += 1
                    self._index_clear_release_frames = 0
                    self._index_release_pending = True
                    if self._index_release_frames >= INDEX_RELEASE_CONFIRM_FRAMES:
                        self.active = False
                        self._index_release_frames = 0
                        self._index_clear_release_frames = 0
                        self._index_release_pending = False
                        events += (PenEvent("end", time_ns, opening=True),)
                else:
                    self._index_release_frames = 0
                    self._index_clear_release_frames = 0
                    self._index_release_pending = False
                    if self.prev_cursor is not None and distance(self.prev_cursor, self.cursor) > 380.0:
                        self.filter.reset()
                        self.cursor = self.filter.update(raw_cursor, time_ns)
                        events += (
                            PenEvent("end", time_ns),
                            PenEvent("begin", time_ns, self.cursor, None),
                        )
                    else:
                        events += (PenEvent("point", time_ns, self.cursor, None),)
            else:
                cooldown_active = False
                if self._palm_cooldown_until_ns:
                    if posture.release_now or time_ns >= self._palm_cooldown_until_ns:
                        self._palm_cooldown_until_ns = 0
                    else:
                        cooldown_active = True
                if cooldown_active or not posture.only_index_start:
                    self.close_since = self.close_point = self.close_raw_point = None
                elif self.close_since is None:
                    self.close_since = time_ns
                    self.close_point = self.cursor
                    self.close_raw_point = raw_cursor
                elif (
                    self.close_raw_point is not None
                    and distance(self.close_raw_point, raw_cursor) > INDEX_MAX_START_DRIFT
                ):
                    self.close_since = time_ns
                    self.close_point = self.cursor
                    self.close_raw_point = raw_cursor
                elif time_ns - self.close_since >= INDEX_CLOSE_CONFIRM_NS:
                    self.active = True
                    self._index_release_frames = 0
                    self._index_clear_release_frames = 0
                    self._index_release_pending = False
                    events += (
                        PenEvent("begin", self.close_since, self.close_point, None),
                        PenEvent("point", time_ns, self.cursor, None),
                    )
                    self.close_since = self.close_point = self.close_raw_point = None
            self.prev_cursor = self.cursor
            self.prev_raw_cursor = raw_cursor
            self._last_norm_index = raw_norm_index
            return events

        assert ratio is not None
        self.last_ratio = ratio
        start, end = self.thresholds
        raw_fist = is_fist(observation.landmarks, aspect, observation.depths, self.z_weight)
        fist = False if (self.active and ratio <= end) else raw_fist
        self.last_fist = fist
        if fist:
            if self._fist_streak == 0:
                self._fist_since = time_ns
            self._fist_streak += 1
        else:
            self._fist_streak = 0
            self._fist_since = None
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
            and opening_rate >= 1.5
        )
        self._open_streak = self._open_streak + 1 if opening_step else 0
        fast_opening = self._open_streak >= 2
        opening_tendency = (ratio > start) or (self.prev_ratio is not None and dr >= 0.03)

        if self.active:
            clear_open = ratio >= end + RELEASE_CLEAR_MARGIN
            confirmed_open = ratio >= end and self._pending_release_frames >= 1
            sustained_threshold = max(start + 0.01, end - 0.02)
            if not fist and ratio >= sustained_threshold:
                self._sustained_open_frames += 1
            else:
                self._sustained_open_frames = 0
            sustained_open = self._sustained_open_frames >= 6
            jump_release = (
                (jump_dist > JUMP_LIMIT and (opening_tendency or jump_near_edge or jump_reversed))
                or (jump_dist > HARD_JUMP_LIMIT)
            )
            fist_confirmed = (
                fist
                and self._fist_streak >= FIST_END_FRAMES
                and self._fist_since is not None
                and time_ns - self._fist_since >= FIST_END_NS
            )
            if (
                palm_open
                or clear_open
                or confirmed_open
                or sustained_open
                or fast_opening
                or jump_release
                or fist_confirmed
            ):
                self.active = False
                if fist_confirmed:
                    self.armed = False
                self._release_cooldown_until_ns = time_ns + RELEASE_REARM_COOLDOWN_NS
                self._open_streak = 0
                self._fist_streak = 0
                self._fist_since = None
                self._pending_release_frames = 0
                self._sustained_open_frames = 0
                self._active_palm = None
                self._stroke_palm_ref = None
                events += (PenEvent("end", time_ns, ratio=ratio, opening=True),)
            elif ratio >= end:
                # Borderline opening: freeze the pen (no new point) until subsequent frame confirms it.
                self._pending_release_frames += 1
            elif fist:
                # Brief fist reading: hold the stroke without appending a point.
                self._pending_release_frames = 0
            else:
                self._pending_release_frames = 0
                if self.prev_cursor is not None and distance(self.prev_cursor, self.cursor) > 380.0:
                    self.filter.reset()
                    self.cursor = self.filter.update(raw_cursor, time_ns)
                    events += (
                        PenEvent("end", time_ns, ratio=ratio),
                        PenEvent("begin", time_ns, self.cursor, ratio),
                    )
                else:
                    events += (PenEvent("point", time_ns, self.cursor, ratio),)
        elif not self.armed:
            assert start_ratio is not None
            if fist:
                self.close_since = self.close_point = self.close_raw_point = None
                self.close_marginal = False
                self._open_streak = 0
            else:
                rearm_threshold = start + 0.5 * (end - start)
                self.armed = start_ratio >= rearm_threshold
        else:
            assert start_ratio is not None and metrics is not None
            is_marginal = start_ratio > max(0.0, start - 0.06)
            cooldown_active = False
            if self._palm_cooldown_until_ns:
                if start_ratio >= end or time_ns >= self._palm_cooldown_until_ns:
                    self._palm_cooldown_until_ns = 0
                else:
                    cooldown_active = True
            release_cooldown_active = False
            if self._release_cooldown_until_ns:
                if start_ratio >= end or time_ns >= self._release_cooldown_until_ns:
                    self._release_cooldown_until_ns = 0
                else:
                    release_cooldown_active = True
            # Prevent accidental stroke start while fingers are actively spreading open
            # (e.g. transitioning from pinch toward an open palm).
            opening_away = (
                self.prev_ratio is not None
                and dr >= 0.025
                and opening_rate >= 0.8
            )
            if fist:
                self.armed = False
                self._palm_cooldown_until_ns = 0
                self._release_cooldown_until_ns = 0
                self.close_since = self.close_point = self.close_raw_point = None
                self.close_marginal = False
                self._open_streak = 0
            elif (
                cooldown_active
                or release_cooldown_active
                or palm_open
                or opening_away
                or start_ratio > start
            ):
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
                    self._sustained_open_frames = 0
                    self._active_palm = metrics.palm
                    self._stroke_palm_ref = metrics.palm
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
        self._last_norm_index = raw_norm_index
        return events

class PinchCalibrator:
    """Two-stage guided hand calibrator computing personalized (pinch_start, pinch_end)."""

    DEFAULT_TRANSITION_DELAY_NS = 3_000_000_000
    DEFAULT_STABILITY_FRAMES = 3
    DEFAULT_MAX_RATIO_DELTA = 0.035

    def __init__(
        self,
        samples_per_stage: int = 24,
        z_weight: float = 0.20,
        transition_delay_ns: int = DEFAULT_TRANSITION_DELAY_NS,
        stability_frames: int = DEFAULT_STABILITY_FRAMES,
        max_ratio_delta: float = DEFAULT_MAX_RATIO_DELTA,
    ):
        self.samples_per_stage = max(8, int(samples_per_stage))
        self.z_weight = max(0.0, min(1.0, float(z_weight)))
        self.transition_delay_ns = max(0, int(transition_delay_ns))
        self.stability_frames = max(1, int(stability_frames))
        self.max_ratio_delta = max(0.005, float(max_ratio_delta))
        self.stage: Literal["open", "pinch", "done"] = "open"
        self.open_samples: list[float] = []
        self.pinch_samples: list[float] = []
        self.result: tuple[float, float] | None = None
        self._prev_ratio: float | None = None
        self._stable_streak: int = 0
        self._pinch_entered_ns: int | None = None
        self._last_obs_ns: int | None = None
        self.is_stable: bool = False

    @property
    def progress(self) -> float:
        if self.stage == "open":
            return len(self.open_samples) / self.samples_per_stage
        if self.stage == "pinch":
            return len(self.pinch_samples) / self.samples_per_stage
        return 1.0

    @property
    def pinch_pause_remaining_ns(self) -> int:
        if self.stage != "pinch" or self._pinch_entered_ns is None:
            return 0
        if self._last_obs_ns is None:
            return self.transition_delay_ns
        elapsed = max(0, self._last_obs_ns - self._pinch_entered_ns)
        return max(0, self.transition_delay_ns - elapsed)

    @property
    def pinch_pause_remaining_s(self) -> float:
        return self.pinch_pause_remaining_ns / 1_000_000_000.0

    def _reset_stability(self, prev_ratio: float | None = None) -> None:
        self._prev_ratio = prev_ratio
        self._stable_streak = 0
        self.is_stable = False

    def _update_stability(self, ratio: float) -> bool:
        if (
            self._prev_ratio is not None
            and abs(ratio - self._prev_ratio) <= self.max_ratio_delta
        ):
            self._stable_streak += 1
        else:
            self._stable_streak = 0
        self._prev_ratio = ratio
        self.is_stable = self._stable_streak >= self.stability_frames
        return self.is_stable

    def feed(self, observation: HandObservation) -> tuple[float, float] | None:
        if self.stage == "done":
            return self.result
        if self.stage == "pinch" and self._pinch_entered_ns is not None:
            if self._last_obs_ns is None or observation.time_ns > self._last_obs_ns:
                self._last_obs_ns = observation.time_ns
        width, height = observation.frame_size
        if width <= 0 or height <= 0 or not observation.detected:
            self._reset_stability()
            return None
        aspect = width / height
        if is_fist(observation.landmarks, aspect, observation.depths, self.z_weight):
            self._reset_stability()
            return None
        metrics = pinch_metrics(
            observation.landmarks,
            aspect,
            observation.depths,
            self.z_weight,
        )
        if metrics is None:
            self._reset_stability()
            return None
        ratio = metrics.tip_distance / metrics.palm
        if self.stage == "open":
            # Accept clearly open, stationary hand readings (>= 0.40) after stability confirmation
            if ratio >= 0.40:
                if self._update_stability(ratio):
                    self.open_samples.append(ratio)
                    if len(self.open_samples) >= self.samples_per_stage:
                        self.stage = "pinch"
                        self._pinch_entered_ns = observation.time_ns
                        self._last_obs_ns = observation.time_ns
                        self._reset_stability()
            else:
                self._reset_stability(ratio)
        elif self.stage == "pinch":
            if self.pinch_pause_remaining_ns > 0:
                self._reset_stability(ratio)
                return None
            open_med = median(self.open_samples)
            # Require a true closed pinch meaningfully tighter than open palm and capped <= 0.44
            pinch_accept_limit = min(open_med * 0.58, 0.44)
            if ratio < pinch_accept_limit:
                if self._update_stability(ratio):
                    self.pinch_samples.append(ratio)
                    if len(self.pinch_samples) >= self.samples_per_stage:
                        # Use the lower 60% median so early transition frames cannot inflate thresholds
                        sorted_pinch = sorted(self.pinch_samples)
                        keep_n = max(1, (len(sorted_pinch) * 6 + 9) // 10)
                        pinch_med = median(sorted_pinch[:keep_n])
                        capped_open = min(open_med, 0.52)
                        gap = max(capped_open - pinch_med, 0.12)
                        start = round(max(0.24, min(0.30, pinch_med + 0.42 * gap)), 2)
                        end = round(
                            max(0.32, start + 0.06, min(0.38, start + max(0.06, 0.18 * gap))),
                            2,
                        )
                        self.result = (start, end)
                        self.stage = "done"
                        return self.result
            else:
                self._reset_stability(ratio)
        return None
