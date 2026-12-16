from collections import deque
from dataclasses import dataclass, field, replace
from itertools import pairwise
from math import atan2, cos, hypot, pi, radians, sin
from typing import Literal, Sequence

from .config import BOARD_SIZE, Point
from .geometry import distance, point_segment_distance, segment_distance
from .gestures import PenEvent
from .shapes import RecognizedShape, recognize_shape

TAIL_NS = 55_000_000
TAIL_POINTS = 6
RELEASE_TRIM_NS = 140_000_000
MIN_POINT_STEP = 1.8
MAX_STROKE_POINTS = 4096
MAX_DOCUMENT_POINTS = 40_000
MAX_HISTORY_POINTS = 40_000
MAX_HISTORY_ACTIONS = 32

ToolMode = Literal["pointer", "pen", "eraser", "shape", "select", "laser"]
PenType = Literal["marker", "fountain", "highlighter"]
ShapeKind = Literal["line", "dashed", "arrow", "rect", "ellipse", "triangle", "polygon"]


def effective_width(width: int, pen_type: PenType = "marker") -> float:
    if pen_type == "highlighter":
        return max(width * 2.2, width + 6.0)
    if pen_type == "fountain":
        return width * 1.25
    return float(width)


def shape_segments(
    shape: ShapeKind,
    start: Point,
    end: Point,
    samples: Sequence["Sample"] | None = None,
    angle: float = 0.0,
) -> list[tuple[Point, Point]]:
    if shape == "polygon" or (shape in ("triangle", "rect") and samples is not None and len(samples) >= 3):
        if samples is not None and len(samples) >= 3:
            pts = [s.point for s in samples]
            return [(pts[i], pts[(i + 1) % len(pts)]) for i in range(len(pts))]
    if shape in ("line", "dashed"):
        return [(start, end)]
    if shape == "arrow":
        dx, dy = end[0] - start[0], end[1] - start[1]
        length = hypot(dx, dy)
        if length == 0:
            return [(start, end)]
        head_len = max(14.0, min(32.0, 0.25 * length))
        angle = atan2(dy, dx)
        wing = radians(28)
        left_wing = (end[0] - head_len * cos(angle - wing), end[1] - head_len * sin(angle - wing))
        right_wing = (end[0] - head_len * cos(angle + wing), end[1] - head_len * sin(angle + wing))
        return [(start, end), (end, left_wing), (end, right_wing)]
    if shape == "rect":
        x0, x1 = min(start[0], end[0]), max(start[0], end[0])
        y0, y1 = min(start[1], end[1]), max(start[1], end[1])
        p00, p10, p11, p01 = (x0, y0), (x1, y0), (x1, y1), (x0, y1)
        return [(p00, p10), (p10, p11), (p11, p01), (p01, p00)]
    if shape == "triangle":
        apex = ((start[0] + end[0]) / 2, start[1])
        left = (start[0], end[1])
        right = (end[0], end[1])
        return [(apex, right), (right, left), (left, apex)]
    # ellipse approximated with 24 segments for uniform bounds and eraser hit testing
    cx = (start[0] + end[0]) / 2
    cy = (start[1] + end[1]) / 2
    rx = abs(end[0] - start[0]) / 2
    ry = abs(end[1] - start[1]) / 2
    ca, sa = cos(angle), sin(angle)
    vertices = []
    for i in range(24):
        lx = rx * cos(2 * pi * i / 24)
        ly = ry * sin(2 * pi * i / 24)
        vertices.append((cx + lx * ca - ly * sa, cy + lx * sa + ly * ca))
    return [(vertices[i], vertices[(i + 1) % 24]) for i in range(24)]


@dataclass(frozen=True)
class Sample:
    point: Point
    time_ns: int
    ratio: float | None = None


@dataclass(frozen=True)
class Stroke:
    uid: int
    samples: tuple[Sample, ...]
    color: str
    width: int
    bounds: tuple[float, float, float, float]
    pen_type: PenType = "marker"
    shape: ShapeKind | None = None
    angle: float = 0.0
    label: str | None = None
    label_point: Point | None = None
    is_graph: bool = False
    graph_id: str | None = None

    @classmethod
    def finish(cls, active: "ActiveStroke", samples: list[Sample]):
        x, y = zip(*(sample.point for sample in samples))
        radius = effective_width(active.width, active.pen_type) / 2
        return cls(
            active.uid,
            tuple(samples),
            active.color,
            active.width,
            (min(x) - radius, min(y) - radius, max(x) + radius, max(y) + radius),
            pen_type=active.pen_type,
        )

    @classmethod
    def finish_shape(cls, active: "ActiveShape"):
        samples = (
            Sample(active.start, active.start_time_ns),
            Sample(active.end, active.end_time_ns),
        )
        segments = shape_segments(active.shape, active.start, active.end, samples)
        points = [pt for seg in segments for pt in seg]
        x, y = zip(*points)
        radius = effective_width(active.width, active.pen_type) / 2
        return cls(
            active.uid,
            samples,
            active.color,
            active.width,
            (min(x) - radius, min(y) - radius, max(x) + radius, max(y) + radius),
            pen_type=active.pen_type,
            shape=active.shape,
        )

    @classmethod
    def from_recognized(
        cls,
        uid: int,
        recognized: RecognizedShape,
        color: str,
        width: int,
        pen_type: PenType,
        start_time_ns: int,
        end_time_ns: int,
    ) -> "Stroke":
        if recognized.kind == "line":
            shape: ShapeKind = "line"
            pts = recognized.points[:2]
        elif recognized.kind in ("circle", "ellipse"):
            shape = "ellipse"
            pts = recognized.points[:2]
        elif recognized.kind == "triangle":
            shape = "triangle"
            pts = recognized.points[:3]
        else:
            shape = "polygon"
            pts = recognized.points[:4]

        samples = tuple(
            Sample(pt, start_time_ns if idx == 0 else end_time_ns)
            for idx, pt in enumerate(pts)
        )
        segments = shape_segments(shape, samples[0].point, samples[-1].point, samples, recognized.angle)
        all_pts = [pt for seg in segments for pt in seg]
        x, y = zip(*all_pts)
        radius = effective_width(width, pen_type) / 2
        return cls(
            uid,
            samples,
            color,
            width,
            (min(x) - radius, min(y) - radius, max(x) + radius, max(y) + radius),
            pen_type=pen_type,
            shape=shape,
            angle=recognized.angle,
        )


@dataclass
class ActiveStroke:
    uid: int
    color: str
    width: int
    pen_type: PenType = "marker"
    stable: list[Sample] = field(default_factory=list)
    tail: deque[Sample] = field(default_factory=deque)

    def append(self, sample: Sample):
        while self.tail and (
            len(self.tail) >= TAIL_POINTS or sample.time_ns - self.tail[0].time_ns >= TAIL_NS
        ):
            self.stable.append(self.tail.popleft())
        last = self.tail[-1] if self.tail else self.stable[-1] if self.stable else None
        if last is None or distance(last.point, sample.point) >= MIN_POINT_STEP:
            self.tail.append(sample)

    def finalized(self, opening: bool, start_ratio: float, end_time_ns: int | None = None) -> list[Sample]:
        points = list(self.stable) + list(self.tail)
        # Pass 1: Trim release artifacts (flings, reversals, sharp opening kinks) within 140 ms
        # while preserving smooth curved endings such as '3' and '5'.
        if opening and points:
            ref_ns = end_time_ns if end_time_ns is not None else points[-1].time_ns
            trimmed = 0
            while (
                trimmed < 3
                and len(points) > 2
                and ref_ns - points[-1].time_ns <= RELEASE_TRIM_NS
                and (points[-1].ratio is None or points[-1].ratio > start_ratio)
            ):
                a, b, c = points[-3], points[-2], points[-1]
                prev_vx = b.point[0] - a.point[0]
                prev_vy = b.point[1] - a.point[1]
                cur_vx = c.point[0] - b.point[0]
                cur_vy = c.point[1] - b.point[1]
                prev_len = hypot(prev_vx, prev_vy)
                cur_len = hypot(cur_vx, cur_vy)
                prev_dt = max((b.time_ns - a.time_ns) * 1e-9, 1e-3)
                cur_dt = max((c.time_ns - b.time_ns) * 1e-9, 1e-3)
                prev_speed = prev_len / prev_dt
                cur_speed = cur_len / cur_dt
                cos_angle = (
                    (prev_vx * cur_vx + prev_vy * cur_vy) / (prev_len * cur_len)
                    if prev_len > 1e-6 and cur_len > 1e-6
                    else 1.0
                )
                is_fling = cur_len > 45.0 and (
                    cur_speed > 1.75 * prev_speed or (prev_len > 4.0 and cur_len > 2.0 * prev_len)
                )
                is_reverse = cos_angle < 0.0
                is_opening_kink = (
                    c.ratio is not None
                    and c.ratio > start_ratio + 0.05
                    and (cos_angle < 0.25 or (cur_len > 18.0 and cur_speed > 1.65 * prev_speed))
                )
                if is_fling or is_reverse or is_opening_kink:
                    points.pop()
                    trimmed += 1
                else:
                    break

        best_trim = 0
        # Pass 2: Discard multi-point reversing hooks (<= 45 px) or post-pause opening flings.
        if opening and len(points) > 3:
            ref_ns = end_time_ns if end_time_ns is not None else points[-1].time_ns
            if ref_ns - points[-1].time_ns <= RELEASE_TRIM_NS:
                max_trim = min(TAIL_POINTS, len(points) - 3)
                for k in range(1, max_trim + 1):
                    suffix = points[-k:]
                    if not all(
                        s.ratio is not None
                        and s.ratio > start_ratio
                        and points[-1].time_ns - s.time_ns <= RELEASE_TRIM_NS
                        for s in suffix
                    ):
                        break
                    base = points[:-k]
                    b_sample = base[-1]
                    b = b_sample.point
                    a_sample = base[-2]
                    for back in range(2, min(len(base), 5) + 1):
                        cand = base[-back]
                        if hypot(b[0] - cand.point[0], b[1] - cand.point[1]) >= 8.0:
                            a_sample = cand
                            break
                    a = a_sample.point
                    ux, uy = b[0] - a[0], b[1] - a[1]
                    u_len = hypot(ux, uy)
                    total_len = 0.0
                    prev = b
                    all_reversing = u_len > 0
                    for sample in suffix:
                        vx, vy = sample.point[0] - prev[0], sample.point[1] - prev[1]
                        step = hypot(vx, vy)
                        total_len += step
                        if total_len > 45.0:
                            break
                        if ux * vx + uy * vy >= -0.15 * u_len * step:
                            all_reversing = False
                        prev = sample.point

                    inst_prev = base[-2]
                    inst_len = hypot(b[0] - inst_prev.point[0], b[1] - inst_prev.point[1])
                    inst_dt = max((b_sample.time_ns - inst_prev.time_ns) * 1e-9, 1e-3)
                    inst_speed = inst_len / inst_dt
                    onset = suffix[0]
                    onset_step = hypot(onset.point[0] - b[0], onset.point[1] - b[1])
                    onset_dt = max((onset.time_ns - b_sample.time_ns) * 1e-9, 1e-3)
                    onset_speed = onset_step / onset_dt
                    is_opening_surge = (
                        inst_len < 16.0
                        and onset_step > 22.0
                        and onset_speed > 2.5 * max(inst_speed, 1.0)
                        and any(s.ratio is not None and s.ratio >= start_ratio + 0.07 for s in suffix)
                    )
                    if (total_len <= 45.0 and all_reversing) or is_opening_surge:
                        best_trim = k
        if best_trim:
            points = points[:-best_trim]
        return self._smooth_samples(points)

    @staticmethod
    def _smooth_samples(points: list[Sample]) -> list[Sample]:
        """Single-pass 3-point smoothing on 5+ point freehand strokes, preserving endpoints & sharp corners."""
        if len(points) < 5:
            return points
        smoothed: list[Sample] = [points[0]]
        for i in range(1, len(points) - 1):
            prev_pt = points[i - 1].point
            cur_pt = points[i].point
            next_pt = points[i + 1].point
            v1x, v1y = cur_pt[0] - prev_pt[0], cur_pt[1] - prev_pt[1]
            v2x, v2y = next_pt[0] - cur_pt[0], next_pt[1] - cur_pt[1]
            n1 = hypot(v1x, v1y)
            n2 = hypot(v2x, v2y)
            if n1 > 1e-6 and n2 > 1e-6:
                cos_angle = (v1x * v2x + v1y * v2y) / (n1 * n2)
                if cos_angle < 0.2:
                    smoothed.append(points[i])
                    continue
            sx = 0.20 * prev_pt[0] + 0.60 * cur_pt[0] + 0.20 * next_pt[0]
            sy = 0.20 * prev_pt[1] + 0.60 * cur_pt[1] + 0.20 * next_pt[1]
            smoothed.append(replace(points[i], point=(sx, sy)))
        smoothed.append(points[-1])
        return smoothed


@dataclass
class ActiveShape:
    uid: int
    shape: ShapeKind
    color: str
    width: int
    pen_type: PenType
    start: Point
    end: Point
    start_time_ns: int
    end_time_ns: int


@dataclass(frozen=True)
class UndoAction:
    added: Stroke | None = None
    removed: tuple[Stroke, ...] = ()
    added_many: tuple[Stroke, ...] = ()

    @property
    def added_uid(self) -> int | None:
        return self.added.uid if self.added is not None else None

    @property
    def weight(self) -> int:
        added_weight = len(self.added.samples) if self.added is not None else 0
        many_weight = sum(len(stroke.samples) for stroke in self.added_many)
        return added_weight + many_weight + sum(len(stroke.samples) for stroke in self.removed)


class StrokeEngine:
    def __init__(self):
        self.strokes: list[Stroke] = []
        self.active: ActiveStroke | None = None
        self.active_shape: ActiveShape | None = None
        self.revision = 0
        self.color = "#e4f95b"
        self.width = 5
        self.tool: ToolMode = "pen"
        self.pen_type: PenType = "marker"
        self.shape: ShapeKind = "line"
        self.smart_shapes: bool = False
        self.symmetry: bool = False
        self.eraser_radius = 25
        self.eraser_mode: Literal["stroke", "area"] = "stroke"
        self.erase_previous: Point | None = None
        self.erased: list[Stroke] = []
        self.erased_added: list[Stroke] = []
        self.point_count = 0
        self.history: deque[UndoAction] = deque()
        self.history_weight = 0
        self.redo_stack: deque[UndoAction] = deque()
        self.redo_weight = 0
        self.next_uid = 0
        self._graph_seq = 0
        self.selected_uids: set[int] = set()
        self.select_box: tuple[float, float, float, float] | None = None
        self._select_anchor: Point | None = None
        self._select_dragging: bool = False
        self._select_last_point: Point | None = None
        self._select_orig_strokes: list[Stroke] = []
        self._select_moved: bool = False
        self._transform_active: bool = False
        self._transform_orig_strokes: list[Stroke] = []
        self._transform_center: Point | None = None
        self._transform_changed: bool = False

    @property
    def eraser(self) -> bool:
        return self.tool == "eraser"

    @eraser.setter
    def eraser(self, value: bool):
        if value:
            self.tool = "eraser"
        elif self.tool == "eraser":
            self.tool = "pen"

    @property
    def can_undo(self) -> bool:
        return bool(self.history)

    @property
    def can_redo(self) -> bool:
        return bool(self.redo_stack)

    @property
    def has_active(self) -> bool:
        return (
            self.active is not None
            or self.active_shape is not None
            or self.erase_previous is not None
            or self._select_anchor is not None
        )

    def _push_history(self, action: UndoAction):
        self.history.append(action)
        self.history_weight += action.weight
        while len(self.history) > 1 and (
            len(self.history) > MAX_HISTORY_ACTIONS or self.history_weight > MAX_HISTORY_POINTS
        ):
            self.history_weight -= self.history.popleft().weight

    def _push_redo(self, action: UndoAction):
        self.redo_stack.append(action)
        self.redo_weight += action.weight
        while len(self.redo_stack) > 1 and (
            len(self.redo_stack) > MAX_HISTORY_ACTIONS or self.redo_weight > MAX_HISTORY_POINTS
        ):
            self.redo_weight -= self.redo_stack.popleft().weight

    def _remember(self, action: UndoAction):
        self._push_history(action)
        self.redo_stack.clear()
        self.redo_weight = 0

    def handle(self, event: PenEvent, start_ratio: float) -> Literal["stroke_limit", "document_limit"] | None:
        if event.kind == "end":
            self.finish(event.opening, start_ratio, event.time_ns)
            return
        if self.tool in ("pointer", "laser"):
            return
        assert event.point is not None
        if self.tool == "select":
            self._handle_select(event)
            return
        if self.tool == "text":
            return
        if self.tool == "eraser":
            if event.kind == "begin":
                self.finish()
                self.erase_previous = event.point
            elif self.erase_previous is None:
                self.erase_previous = event.point
            if self.erase_previous is not None:
                self._erase(self.erase_previous, event.point)
                self.erase_previous = event.point
            return
        if self.tool == "shape":
            if event.kind == "begin":
                self.finish()
                if MAX_DOCUMENT_POINTS - self.point_count < 2:
                    return "document_limit"
                self.next_uid += 1
                self.active_shape = ActiveShape(
                    self.next_uid,
                    self.shape,
                    self.color,
                    self.width,
                    self.pen_type,
                    event.point,
                    event.point,
                    event.time_ns,
                    event.time_ns,
                )
            elif self.active_shape is not None:
                self.active_shape.end = event.point
                self.active_shape.end_time_ns = event.time_ns
            return
        if event.kind == "begin":
            self.finish()
            if self.limit_reached or (self.symmetry and MAX_DOCUMENT_POINTS - self.point_count < 2):
                return "document_limit"
            self.next_uid += 1
            self.active = ActiveStroke(self.next_uid, self.color, self.width, self.pen_type)
        if self.active is not None:
            self.active.append(Sample(event.point, event.time_ns, event.ratio))
            remaining = MAX_DOCUMENT_POINTS - self.point_count
            cap = (remaining // 2) if self.symmetry else remaining
            maximum = min(MAX_STROKE_POINTS, max(1, cap))
            if len(self.active.stable) + len(self.active.tail) >= maximum:
                self.finish()
                if maximum < MAX_STROKE_POINTS or self.limit_reached:
                    return "document_limit"
                return "stroke_limit"

    @property
    def limit_reached(self):
        return self.point_count >= MAX_DOCUMENT_POINTS

    def finish(self, opening: bool = False, start_ratio: float = 0.28,
               end_time_ns: int | None = None, *, reserve_points: int = 0) -> bool:
        """Commit the current action only if it leaves room for the requested points."""
        available = MAX_DOCUMENT_POINTS - self.point_count - reserve_points
        if available < 0:
            return False
        if self.active is not None:
            samples = self.active.finalized(opening, start_ratio, end_time_ns)
            if samples:
                recognized = (
                    recognize_shape([s.point for s in samples], aspect_ratio=1.0)
                    if self.smart_shapes
                    else None
                )
                raw_stroke = Stroke.finish(self.active, samples)
                stroke = raw_stroke
                if recognized is not None:
                    stroke = Stroke.from_recognized(
                        self.next_uid + 1, recognized, self.active.color, self.active.width,
                        self.active.pen_type, samples[0].time_ns, samples[-1].time_ns,
                    )
                if self.symmetry:
                    if len(stroke.samples) * 2 > available:
                        if reserve_points == 0:
                            self.active = None
                        return False
                    base_uid = stroke.uid if recognized is not None else self.next_uid
                    self.next_uid = base_uid + 1
                    mirrored = self._mirror_stroke_x(stroke, BOARD_SIZE[0], self.next_uid)
                    self.strokes.append(stroke)
                    self.strokes.append(mirrored)
                    self.point_count += len(stroke.samples) + len(mirrored.samples)
                    self._remember(UndoAction(added_many=(stroke, mirrored)))
                else:
                    if len(stroke.samples) > available:
                        if reserve_points == 0:
                            self.active = None
                        return False
                    self.strokes.append(stroke)
                    self.point_count += len(stroke.samples)
                    self._remember(UndoAction(added=raw_stroke))
                    if recognized is not None:
                        self.next_uid = stroke.uid
                        self._remember(UndoAction(added=stroke, removed=(raw_stroke,)))
            self.active = None
        if self.active_shape is not None:
            if distance(self.active_shape.start, self.active_shape.end) >= 4.0:
                if available < 2:
                    if reserve_points == 0:
                        self.active_shape = None
                    return False
                stroke = Stroke.finish_shape(self.active_shape)
                self.strokes.append(stroke)
                self.point_count += len(stroke.samples)
                self._remember(UndoAction(added=stroke))
            self.active_shape = None
        if self.erased or self.erased_added:
            self._remember(UndoAction(removed=tuple(self.erased), added_many=tuple(self.erased_added)))
            self.erased.clear()
            self.erased_added.clear()
        self.erase_previous = None
        self._commit_select_interaction()
        return True

    def convert_last_stroke_to_shape(self, aspect_ratio: float = 1.0) -> RecognizedShape | None:
        self.finish()
        if not self.strokes or self.strokes[-1].shape is not None:
            return None
        last = self.strokes[-1]
        recognized = recognize_shape([s.point for s in last.samples], aspect_ratio=aspect_ratio)
        if recognized is None:
            return None
        new_stroke = Stroke.from_recognized(
            self.next_uid + 1,
            recognized,
            last.color,
            last.width,
            last.pen_type,
            last.samples[0].time_ns,
            last.samples[-1].time_ns,
        )
        if self.point_count - len(last.samples) + len(new_stroke.samples) > MAX_DOCUMENT_POINTS:
            return None
        self.next_uid = new_stroke.uid
        self.strokes[-1] = new_stroke
        self._remember(UndoAction(added=new_stroke, removed=(last,)))
        self.point_count += len(new_stroke.samples) - len(last.samples)
        self.revision += 1
        return recognized

    def add_graph_strokes(
        self,
        branches: list[list[Point]],
        label: str | None = None,
        label_point: Point | None = None,
        color: str | None = None,
        width: int | None = None,
        time_ns: int = 0,
        key_points: list[tuple[Point, str, str]] | None = None,
        record_history: bool = True,
        graph_id: str | None = None,
    ) -> list[Stroke]:
        branches = [branch for branch in branches if len(branch) >= 2]
        if not branches or not self.finish(reserve_points=sum(map(len, branches))):
            return []
        if graph_id is None:
            self._graph_seq += 1
            gid = f"g_{self._graph_seq}"
        else:
            gid = graph_id
        use_color = color if color is not None else self.color
        use_width = width if width is not None else max(3, min(6, self.width))
        added: list[Stroke] = []
        radius = effective_width(use_width, "marker") / 2
        for idx, branch in enumerate(branches):
            self.next_uid += 1
            samples = tuple(Sample(pt, time_ns) for pt in branch)
            xs = [pt[0] for pt in branch]
            ys = [pt[1] for pt in branch]
            stroke = Stroke(
                uid=self.next_uid,
                samples=samples,
                color=use_color,
                width=use_width,
                bounds=(min(xs) - radius, min(ys) - radius, max(xs) + radius, max(ys) + radius),
                pen_type="marker",
                shape=None,
                label=label if idx == 0 else None,
                label_point=label_point if idx == 0 else None,
                is_graph=True,
                graph_id=gid,
            )
            self.strokes.append(stroke)
            added.append(stroke)
            self.point_count += len(samples)
        for kp_pt, kp_label, _kp_kind in (key_points or ()):
            if self.point_count + 2 > MAX_DOCUMENT_POINTS:
                break
            self.next_uid += 1
            kp_stroke = Stroke(
                uid=self.next_uid,
                samples=(Sample(kp_pt, time_ns), Sample(kp_pt, time_ns)),
                color=use_color,
                width=use_width,
                bounds=(kp_pt[0] - 8.0, kp_pt[1] - 8.0, kp_pt[0] + 8.0, kp_pt[1] + 8.0),
                pen_type="marker",
                shape="keypoint",
                label=kp_label,
                label_point=kp_pt,
                is_graph=True,
                graph_id=gid,
            )
            self.strokes.append(kp_stroke)
            added.append(kp_stroke)
            self.point_count += 2
        if record_history:
            self._remember(UndoAction(added_many=tuple(added)))
        self.revision += 1
        return added

    def replace_strokes_silent(
        self,
        old_uids,
        branches: list[list[Point]],
        label: str | None = None,
        label_point: Point | None = None,
        color: str | None = None,
        width: int | None = None,
        time_ns: int = 0,
        key_points: list[tuple[Point, str, str]] | None = None,
        graph_id: str | None = None,
    ) -> list[Stroke]:
        """Replace a parametric graph in-place during live slider drag without flooding Undo."""
        uid_set = set(old_uids or ())
        existing_gid = next(
            (s.graph_id for s in self.strokes if s.uid in uid_set and s.graph_id),
            graph_id,
        )
        removed_any = False
        if uid_set or existing_gid:
            before_len = len(self.strokes)
            removed_uids: set[int] = set()
            kept_strokes: list[Stroke] = []
            for s in self.strokes:
                if s.uid in uid_set or (existing_gid and s.graph_id == existing_gid):
                    removed_uids.add(s.uid)
                else:
                    kept_strokes.append(s)
            if len(kept_strokes) < before_len:
                removed_any = True
                self.strokes = kept_strokes
                self.selected_uids.difference_update(removed_uids)
                self.point_count = sum(len(s.samples) for s in self.strokes)
        added = self.add_graph_strokes(
            branches,
            label=label,
            label_point=label_point,
            color=color,
            width=width,
            time_ns=time_ns,
            key_points=key_points,
            record_history=False,
            graph_id=existing_gid,
        )
        if removed_any and not added:
            self.revision += 1
        if uid_set or existing_gid:
            for idx in range(len(self.history) - 1, -1, -1):
                act = self.history[idx]
                if act.added_many and any(
                    (s.uid in uid_set or (existing_gid and s.graph_id == existing_gid))
                    for s in act.added_many
                ):
                    new_act = UndoAction(added_many=tuple(added))
                    self.history[idx] = new_act
                    self.history_weight += new_act.weight - act.weight
                    break
        return added

    def classify_roi(self, roi_rect: tuple[float, float, float, float]) -> Literal["empty", "graph_only", "handwriting"]:
        """Classify whether roi_rect contains user handwriting, only plotted graphs, or nothing."""
        left, right = sorted((roi_rect[0], roi_rect[2]))
        top, bottom = sorted((roi_rect[1], roi_rect[3]))
        corners = ((left, top), (right, top), (right, bottom), (left, bottom))
        edges = tuple(pairwise((*corners, corners[0])))

        def hits_segment(a: Point, b: Point, radius: float) -> bool:
            if (
                max(a[0], b[0]) + radius < left
                or min(a[0], b[0]) - radius > right
                or max(a[1], b[1]) + radius < top
                or min(a[1], b[1]) - radius > bottom
            ):
                return False
            if left <= a[0] <= right and top <= a[1] <= bottom:
                return True
            # Distance to the edges includes crossings and rounded stroke caps.
            return any(segment_distance(a, b, c, d) <= radius for c, d in edges)

        has_graph = False
        for stroke in self.strokes:
            sx, sy, ex, ey = stroke.bounds
            if ex < left or sx > right or ey < top or sy > bottom:
                continue
            first = stroke.samples[0].point
            if stroke.shape is not None:
                segments = shape_segments(
                    stroke.shape, first, stroke.samples[-1].point, stroke.samples, stroke.angle,
                )
            elif len(stroke.samples) == 1:
                segments = ((first, first),)
            else:
                segments = pairwise(sample.point for sample in stroke.samples)
            radius = effective_width(stroke.width, stroke.pen_type) / 2
            if not any(hits_segment(a, b, radius) for a, b in segments):
                continue
            if getattr(stroke, "is_graph", False):
                has_graph = True
            else:
                return "handwriting"
        return "graph_only" if has_graph else "empty"

    def _erase(self, a: Point, b: Point):
        radius = self.eraser_radius
        left, right = sorted((a[0], b[0]))
        top, bottom = sorted((a[1], b[1]))
        survivors: list[Stroke] = []
        changed = False
        for stroke in self.strokes:
            sx, sy, ex, ey = stroke.bounds
            area_overlaps = left - radius <= ex and right + radius >= sx and (
                top - radius <= ey and bottom + radius >= sy
            )
            if not area_overlaps:
                survivors.append(stroke)
                continue
            if self.eraser_mode == "area" and stroke.shape is None and len(stroke.samples) >= 2:
                hit_r = radius + effective_width(stroke.width, stroke.pen_type) / 2.0
                keep_flags = [
                    point_segment_distance(s.point, a, b) > hit_r
                    for s in stroke.samples
                ]
                # Also break segments whose interior crosses the eraser circle
                runs: list[list[Sample]] = []
                cur_run: list[Sample] = []
                for idx, sample in enumerate(stroke.samples):
                    if not keep_flags[idx]:
                        if len(cur_run) >= 2:
                            runs.append(cur_run)
                        cur_run = []
                    else:
                        if cur_run and segment_distance(cur_run[-1].point, sample.point, a, b) <= hit_r:
                            if len(cur_run) >= 2:
                                runs.append(cur_run)
                            cur_run = [sample]
                        else:
                            cur_run.append(sample)
                if len(cur_run) >= 2:
                    runs.append(cur_run)

                if len(runs) == 1 and len(runs[0]) == len(stroke.samples):
                    survivors.append(stroke)
                    continue

                changed = True
                self.selected_uids.discard(stroke.uid)
                if stroke in self.erased_added:
                    self.erased_added.remove(stroke)
                else:
                    self.erased.append(stroke)
                self.point_count -= len(stroke.samples)
                half_w = effective_width(stroke.width, stroke.pen_type) / 2.0
                for run in runs:
                    self.next_uid += 1
                    xs = [pt.point[0] for pt in run]
                    ys = [pt.point[1] for pt in run]
                    frag = Stroke(
                        self.next_uid,
                        tuple(run),
                        stroke.color,
                        stroke.width,
                        (min(xs) - half_w, min(ys) - half_w, max(xs) + half_w, max(ys) + half_w),
                        pen_type=stroke.pen_type,
                        shape=None,
                        angle=0.0,
                        is_graph=stroke.is_graph,
                        graph_id=stroke.graph_id,
                    )
                    survivors.append(frag)
                    self.erased_added.append(frag)
                    self.point_count += len(frag.samples)
            elif self._hits(stroke, a, b):
                changed = True
                self.selected_uids.discard(stroke.uid)
                if stroke in self.erased_added:
                    self.erased_added.remove(stroke)
                else:
                    self.erased.append(stroke)
                self.point_count -= len(stroke.samples)
            else:
                survivors.append(stroke)
        if changed:
            self.strokes = survivors
            self.revision += 1

    def _hits(self, stroke: Stroke, a: Point, b: Point) -> bool:
        radius = self.eraser_radius + effective_width(stroke.width, stroke.pen_type) / 2
        if stroke.shape == "text":
            sx, sy, ex, ey = stroke.bounds
            pad = float(self.eraser_radius)
            if (sx - pad <= a[0] <= ex + pad and sy - pad <= a[1] <= ey + pad) or (
                sx - pad <= b[0] <= ex + pad and sy - pad <= b[1] <= ey + pad
            ):
                return True
            rect_edges = (
                ((sx, sy), (ex, sy)),
                ((ex, sy), (ex, ey)),
                ((ex, ey), (sx, ey)),
                ((sx, ey), (sx, sy)),
            )
            return any(segment_distance(p1, p2, a, b) <= pad for p1, p2 in rect_edges)
        if stroke.shape is not None:
            for p1, p2 in shape_segments(
                stroke.shape,
                stroke.samples[0].point,
                stroke.samples[-1].point,
                stroke.samples,
                stroke.angle,
            ):
                if segment_distance(p1, p2, a, b) <= radius:
                    return True
            return False
        previous = stroke.samples[0].point
        for sample in stroke.samples:
            if segment_distance(previous, sample.point, a, b) <= radius:
                return True
            previous = sample.point
        return False

    def clear(self):
        self.finish()
        self.clear_selection()
        if self.strokes:
            self._remember(UndoAction(removed=tuple(self.strokes)))
            self.strokes.clear()
            self.point_count = 0
            self.revision += 1

    def undo(self) -> bool:
        self.finish()
        if not self.history:
            return False
        action = self.history.pop()
        self.history_weight -= action.weight
        added_uids = {stroke.uid for stroke in action.added_many}
        if action.added is not None:
            added_uids.add(action.added.uid)
        if added_uids:
            self.strokes = [stroke for stroke in self.strokes if stroke.uid not in added_uids]
        if action.removed:
            self.strokes = sorted([*self.strokes, *action.removed], key=lambda stroke: stroke.uid)
        self._push_redo(action)
        live_uids = {stroke.uid for stroke in self.strokes}
        self.selected_uids.intersection_update(live_uids)
        self.point_count = sum(len(stroke.samples) for stroke in self.strokes)
        self.revision += 1
        return True

    def redo(self) -> bool:
        self.finish()
        if not self.redo_stack:
            return False
        action = self.redo_stack.pop()
        self.redo_weight -= action.weight
        if action.removed:
            removed_uids = {stroke.uid for stroke in action.removed}
            self.strokes = [stroke for stroke in self.strokes if stroke.uid not in removed_uids]
        to_add = list(action.added_many)
        if action.added is not None:
            to_add.append(action.added)
        if to_add:
            self.strokes = sorted([*self.strokes, *to_add], key=lambda stroke: stroke.uid)
        self._push_history(action)
        live_uids = {stroke.uid for stroke in self.strokes}
        self.selected_uids.intersection_update(live_uids)
        self.point_count = sum(len(stroke.samples) for stroke in self.strokes)
        self.revision += 1
        return True

    @staticmethod
    def _mirror_stroke_x(stroke: Stroke, board_width: float, uid: int) -> Stroke:
        new_samples = tuple(
            Sample((board_width - s.point[0], s.point[1]), s.time_ns, s.ratio)
            for s in stroke.samples
        )
        bx0, by0, bx1, by1 = stroke.bounds
        return Stroke(
            uid=uid,
            samples=new_samples,
            color=stroke.color,
            width=stroke.width,
            bounds=(board_width - bx1, by0, board_width - bx0, by1),
            pen_type=stroke.pen_type,
            shape=stroke.shape,
            angle=-stroke.angle,
            label=None,
            label_point=None,
            is_graph=stroke.is_graph,
            graph_id=stroke.graph_id,
        )

    @staticmethod
    def _shift_stroke(stroke: Stroke, dx: float, dy: float, uid: int | None = None) -> Stroke:
        new_samples = tuple(
            Sample((s.point[0] + dx, s.point[1] + dy), s.time_ns, s.ratio)
            for s in stroke.samples
        )
        bx0, by0, bx1, by1 = stroke.bounds
        new_lp = (
            (stroke.label_point[0] + dx, stroke.label_point[1] + dy)
            if stroke.label_point is not None
            else None
        )
        return Stroke(
            uid=stroke.uid if uid is None else uid,
            samples=new_samples,
            color=stroke.color,
            width=stroke.width,
            bounds=(bx0 + dx, by0 + dy, bx1 + dx, by1 + dy),
            pen_type=stroke.pen_type,
            shape=stroke.shape,
            angle=stroke.angle,
            label=stroke.label,
            label_point=new_lp,
            is_graph=stroke.is_graph,
            graph_id=stroke.graph_id,
        )

    def clear_selection(self):
        self.selected_uids.clear()
        self.select_box = None
        self._select_anchor = None
        self._select_dragging = False
        self._select_last_point = None
        self._select_orig_strokes.clear()
        self._select_moved = False
        self._transform_active = False
        self._transform_orig_strokes.clear()
        self._transform_center = None
        self._transform_changed = False

    def selection_bounds(self) -> tuple[float, float, float, float] | None:
        if not self.selected_uids:
            return None
        chosen = [s for s in self.strokes if s.uid in self.selected_uids]
        if not chosen:
            self.selected_uids.clear()
            return None
        return (
            min(s.bounds[0] for s in chosen),
            min(s.bounds[1] for s in chosen),
            max(s.bounds[2] for s in chosen),
            max(s.bounds[3] for s in chosen),
        )

    def _hit_stroke_point(self, stroke: Stroke, pt: Point, tolerance: float = 12.0) -> bool:
        sx, sy, ex, ey = stroke.bounds
        if pt[0] < sx - tolerance or pt[0] > ex + tolerance or pt[1] < sy - tolerance or pt[1] > ey + tolerance:
            return False
        if stroke.shape == "text":
            return True
        radius = tolerance + effective_width(stroke.width, stroke.pen_type) / 2.0
        if stroke.shape is not None:
            for p1, p2 in shape_segments(
                stroke.shape,
                stroke.samples[0].point,
                stroke.samples[-1].point,
                stroke.samples,
                stroke.angle,
            ):
                if segment_distance(p1, p2, pt, pt) <= radius:
                    return True
            return False
        previous = stroke.samples[0].point
        for sample in stroke.samples:
            if segment_distance(previous, sample.point, pt, pt) <= radius:
                return True
            previous = sample.point
        return False

    def select_at(self, pt: Point, tolerance: float = 12.0) -> Stroke | None:
        for stroke in reversed(self.strokes):
            if self._hit_stroke_point(stroke, pt, tolerance):
                return stroke
        return None

    def select_in_rect(self, rect: tuple[float, float, float, float]) -> set[int]:
        left, right = sorted((rect[0], rect[2]))
        top, bottom = sorted((rect[1], rect[3]))
        uids: set[int] = set()
        for stroke in self.strokes:
            sx, sy, ex, ey = stroke.bounds
            if ex >= left and sx <= right and ey >= top and sy <= bottom:
                uids.add(stroke.uid)
        return uids

    def _handle_select(self, event: PenEvent):
        assert event.point is not None
        pt = event.point
        if event.kind == "begin":
            self.finish()
            bounds = self.selection_bounds()
            in_existing_box = (
                bounds is not None
                and bounds[0] - 10.0 <= pt[0] <= bounds[2] + 10.0
                and bounds[1] - 10.0 <= pt[1] <= bounds[3] + 10.0
            )
            if not in_existing_box:
                hit = self.select_at(pt)
                if hit is not None:
                    self.selected_uids = {hit.uid}
                    in_existing_box = True
                else:
                    self.selected_uids.clear()
            self._select_anchor = pt
            if in_existing_box and self.selected_uids:
                self._select_dragging = True
                self._select_last_point = pt
                self._select_orig_strokes = [s for s in self.strokes if s.uid in self.selected_uids]
                self._select_moved = False
                self.select_box = None
            else:
                self._select_dragging = False
                self._select_last_point = None
                self._select_orig_strokes.clear()
                self._select_moved = False
                self.select_box = (pt[0], pt[1], pt[0], pt[1])
        elif event.kind == "point" and self._select_anchor is not None:
            if self._select_dragging and self._select_last_point is not None:
                dx = pt[0] - self._select_last_point[0]
                dy = pt[1] - self._select_last_point[1]
                if abs(dx) > 1e-4 or abs(dy) > 1e-4:
                    self.strokes = [
                        self._shift_stroke(s, dx, dy) if s.uid in self.selected_uids else s
                        for s in self.strokes
                    ]
                    self._select_last_point = pt
                    self._select_moved = True
                    self.revision += 1
            else:
                self.select_box = (self._select_anchor[0], self._select_anchor[1], pt[0], pt[1])
                self.selected_uids = self.select_in_rect(self.select_box)

    def _commit_select_interaction(self):
        if self._select_dragging:
            if self._select_moved and self._select_orig_strokes:
                new_strokes: list[Stroke] = []
                added_many: list[Stroke] = []
                new_selected: set[int] = set()
                for s in self.strokes:
                    if s.uid in self.selected_uids:
                        self.next_uid += 1
                        committed = self._shift_stroke(s, 0.0, 0.0, uid=self.next_uid)
                        new_strokes.append(committed)
                        added_many.append(committed)
                        new_selected.add(committed.uid)
                    else:
                        new_strokes.append(s)
                self.strokes = new_strokes
                self.selected_uids = new_selected
                self._remember(
                    UndoAction(
                        removed=tuple(self._select_orig_strokes),
                        added_many=tuple(added_many),
                    )
                )
                self.revision += 1
            self._select_dragging = False
            self._select_orig_strokes.clear()
            self._select_last_point = None
            self._select_moved = False
        if self.select_box is not None:
            self.selected_uids = self.select_in_rect(self.select_box)
            self.select_box = None
        self._select_anchor = None

    def translate_selected(self, dx: float, dy: float) -> bool:
        self.finish()
        if not self.selected_uids or (abs(dx) <= 1e-4 and abs(dy) <= 1e-4):
            return False
        originals = [s for s in self.strokes if s.uid in self.selected_uids]
        if not originals:
            self.selected_uids.clear()
            return False
        new_strokes: list[Stroke] = []
        moved: list[Stroke] = []
        new_selected: set[int] = set()
        for s in self.strokes:
            if s.uid in self.selected_uids:
                self.next_uid += 1
                shifted = self._shift_stroke(s, dx, dy, uid=self.next_uid)
                new_strokes.append(shifted)
                moved.append(shifted)
                new_selected.add(shifted.uid)
            else:
                new_strokes.append(s)
        self.strokes = new_strokes
        self.selected_uids = new_selected
        self._remember(UndoAction(removed=tuple(originals), added_many=tuple(moved)))
        self.revision += 1
        return True

    @staticmethod
    def _transform_stroke(
        stroke: Stroke,
        center: Point,
        scale: float,
        angle_deg: float,
        uid: int | None = None,
    ) -> Stroke:
        from math import radians

        cx, cy = center
        rad = radians(angle_deg)
        ca, sa = cos(rad), sin(rad)

        def _xform_pt(pt: Point) -> Point:
            dx = (pt[0] - cx) * scale
            dy = (pt[1] - cy) * scale
            return (cx + dx * ca - dy * sa, cy + dx * sa + dy * ca)

        new_angle = stroke.angle
        new_lp = _xform_pt(stroke.label_point) if stroke.label_point is not None else None
        radius = effective_width(stroke.width, stroke.pen_type) / 2.0

        if stroke.shape in ("rect", "triangle") and len(stroke.samples) == 2:
            s0, s1 = stroke.samples[0], stroke.samples[1]
            if stroke.shape == "rect":
                x0, x1 = min(s0.point[0], s1.point[0]), max(s0.point[0], s1.point[0])
                y0, y1 = min(s0.point[1], s1.point[1]), max(s0.point[1], s1.point[1])
                corners = ((x0, y0), (x1, y0), (x1, y1), (x0, y1))
            else:
                apex = ((s0.point[0] + s1.point[0]) * 0.5, s0.point[1])
                right = (s1.point[0], s1.point[1])
                left = (s0.point[0], s1.point[1])
                corners = (apex, right, left)
            new_samples = tuple(
                Sample(_xform_pt(c), s0.time_ns if idx == 0 else s1.time_ns, s0.ratio)
                for idx, c in enumerate(corners)
            )
            segs = shape_segments(stroke.shape, new_samples[0].point, new_samples[-1].point, new_samples, new_angle)
            pts = [pt for seg in segs for pt in seg]
            xs, ys = zip(*pts)
            new_bounds = (min(xs) - radius, min(ys) - radius, max(xs) + radius, max(ys) + radius)
        elif stroke.shape == "ellipse" and len(stroke.samples) >= 2:
            s0, s1 = stroke.samples[0], stroke.samples[-1]
            ecx = (s0.point[0] + s1.point[0]) * 0.5
            ecy = (s0.point[1] + s1.point[1]) * 0.5
            rx = max(2.0, abs(s1.point[0] - s0.point[0]) * 0.5 * scale)
            ry = max(2.0, abs(s1.point[1] - s0.point[1]) * 0.5 * scale)
            ncx, ncy = _xform_pt((ecx, ecy))
            new_samples = (
                Sample((ncx - rx, ncy - ry), s0.time_ns, s0.ratio),
                Sample((ncx + rx, ncy + ry), s1.time_ns, s1.ratio),
            )
            new_angle = stroke.angle + rad
            segs = shape_segments("ellipse", new_samples[0].point, new_samples[-1].point, new_samples, new_angle)
            pts = [pt for seg in segs for pt in seg]
            xs, ys = zip(*pts)
            new_bounds = (min(xs) - radius, min(ys) - radius, max(xs) + radius, max(ys) + radius)
        else:
            new_samples = tuple(Sample(_xform_pt(s.point), s.time_ns, s.ratio) for s in stroke.samples)
            if stroke.shape == "text":
                xs = [s.point[0] for s in new_samples]
                ys = [s.point[1] for s in new_samples]
                new_bounds = (min(xs), min(ys), max(xs), max(ys))
            elif stroke.shape == "keypoint":
                xs = [s.point[0] for s in new_samples]
                ys = [s.point[1] for s in new_samples]
                kp_r = 12.0
                new_bounds = (min(xs) - kp_r, min(ys) - kp_r, max(xs) + kp_r, max(ys) + kp_r)
            elif stroke.shape is not None:
                segs = shape_segments(stroke.shape, new_samples[0].point, new_samples[-1].point, new_samples, new_angle)
                pts = [pt for seg in segs for pt in seg] if segs else [s.point for s in new_samples]
                xs, ys = zip(*pts)
                new_bounds = (min(xs) - radius, min(ys) - radius, max(xs) + radius, max(ys) + radius)
            else:
                xs = [s.point[0] for s in new_samples]
                ys = [s.point[1] for s in new_samples]
                new_bounds = (min(xs) - radius, min(ys) - radius, max(xs) + radius, max(ys) + radius)

        return Stroke(
            uid=stroke.uid if uid is None else uid,
            samples=new_samples,
            color=stroke.color,
            width=stroke.width,
            bounds=new_bounds,
            pen_type=stroke.pen_type,
            shape=stroke.shape,
            angle=new_angle,
            label=stroke.label,
            label_point=new_lp,
            is_graph=stroke.is_graph,
            graph_id=stroke.graph_id,
        )

    def begin_selection_transform(self) -> Point | None:
        self.finish()
        bounds = self.selection_bounds()
        if bounds is None or not self.selected_uids:
            return None
        origs = [s for s in self.strokes if s.uid in self.selected_uids]
        if not origs:
            return None
        self._transform_orig_strokes = origs
        self._transform_center = ((bounds[0] + bounds[2]) * 0.5, (bounds[1] + bounds[3]) * 0.5)
        self._transform_active = True
        self._transform_changed = False
        return self._transform_center

    def transform_selection(self, scale: float = 1.0, angle_deg: float = 0.0) -> bool:
        if not self._transform_active:
            if self.begin_selection_transform() is None:
                return False
        if not self._transform_orig_strokes or self._transform_center is None:
            return False
        clamped_scale = max(0.25, min(4.0, float(scale)))
        orig_by_uid = {s.uid: s for s in self._transform_orig_strokes}
        new_strokes: list[Stroke] = []
        for s in self.strokes:
            orig = orig_by_uid.get(s.uid)
            if orig is not None:
                new_strokes.append(
                    self._transform_stroke(orig, self._transform_center, clamped_scale, float(angle_deg))
                )
            else:
                new_strokes.append(s)
        self.strokes = new_strokes
        self.point_count = sum(len(s.samples) for s in self.strokes)
        self._transform_changed = True
        self.revision += 1
        return True

    def commit_selection_transform(self) -> bool:
        if not self._transform_active:
            return False
        committed_any = False
        if self._transform_changed and self._transform_orig_strokes:
            orig_uids = {s.uid for s in self._transform_orig_strokes}
            new_strokes: list[Stroke] = []
            added_many: list[Stroke] = []
            new_selected: set[int] = set()
            for s in self.strokes:
                if s.uid in orig_uids:
                    self.next_uid += 1
                    committed = replace(s, uid=self.next_uid)
                    new_strokes.append(committed)
                    added_many.append(committed)
                    new_selected.add(committed.uid)
                else:
                    new_strokes.append(s)
            self.strokes = new_strokes
            self.selected_uids = new_selected
            self.point_count = sum(len(s.samples) for s in self.strokes)
            self._remember(
                UndoAction(
                    removed=tuple(self._transform_orig_strokes),
                    added_many=tuple(added_many),
                )
            )
            self.revision += 1
            committed_any = True
        self._transform_active = False
        self._transform_orig_strokes.clear()
        self._transform_center = None
        self._transform_changed = False
        return committed_any

    def delete_selected(self) -> int:
        self.finish()
        if not self.selected_uids:
            return 0
        removed = [s for s in self.strokes if s.uid in self.selected_uids]
        if not removed:
            self.selected_uids.clear()
            return 0
        self.strokes = [s for s in self.strokes if s.uid not in self.selected_uids]
        self.selected_uids.clear()
        self.point_count = sum(len(s.samples) for s in self.strokes)
        self._remember(UndoAction(removed=tuple(removed)))
        self.revision += 1
        return len(removed)

    def delete_strokes_by_uids(self, uids) -> int:
        self.finish()
        uid_set = set(uids or ())
        if not uid_set:
            return 0
        removed = [s for s in self.strokes if s.uid in uid_set]
        if not removed:
            return 0
        self.strokes = [s for s in self.strokes if s.uid not in uid_set]
        self.selected_uids.difference_update(uid_set)
        self.point_count = sum(len(s.samples) for s in self.strokes)
        self._remember(UndoAction(removed=tuple(removed)))
        self.revision += 1
        return len(removed)

    def recolor_strokes_by_uids(self, uids, new_color: str) -> int:
        uid_set = set(uids or ())
        if not uid_set or not new_color:
            return 0
        originals = []
        updated = []
        new_strokes = []
        for s in self.strokes:
            if s.uid in uid_set:
                originals.append(s)
                ns = replace(s, color=new_color)
                updated.append(ns)
                new_strokes.append(ns)
            else:
                new_strokes.append(s)
        if not originals:
            return 0
        self.strokes = new_strokes
        self._remember(UndoAction(removed=tuple(originals), added_many=tuple(updated)))
        self.revision += 1
        return len(originals)

    def restyle_selected(
        self,
        *,
        color: str | None = None,
        width: int | None = None,
    ) -> int:
        if not self.selected_uids or (color is None and width is None):
            return 0
        new_width = max(2, min(24, int(width))) if width is not None else None
        originals: list[Stroke] = []
        updated: list[Stroke] = []
        new_strokes: list[Stroke] = []
        new_selected: set[int] = set()
        for s in self.strokes:
            if s.uid in self.selected_uids:
                target_color = color if color is not None else s.color
                target_width = new_width if new_width is not None else s.width
                if target_color == s.color and target_width == s.width:
                    new_strokes.append(s)
                    new_selected.add(s.uid)
                    continue
                originals.append(s)
                self.next_uid += 1
                ns = replace(s, uid=self.next_uid, color=target_color, width=target_width)
                updated.append(ns)
                new_strokes.append(ns)
                new_selected.add(ns.uid)
            else:
                new_strokes.append(s)
        if not originals:
            return 0
        self.strokes = new_strokes
        self.selected_uids = new_selected
        self._remember(UndoAction(removed=tuple(originals), added_many=tuple(updated)))
        self.revision += 1
        return len(originals)


    def add_text_stroke(
        self,
        text: str,
        position: Point,
        color: str | None = None,
        font_size: int = 24,
        time_ns: int = 0,
    ) -> Stroke | None:
        clean = (text or "").strip()
        if not clean:
            return None
        self.finish()
        if self.point_count + 2 > MAX_DOCUMENT_POINTS:
            return None
        fsize = max(14, min(64, int(font_size)))
        lines = clean.splitlines() or [clean]
        max_chars = max(len(line) for line in lines)
        est_w = max(84.0, min(720.0, max_chars * fsize * 0.60 + 22.0))
        est_h = max(34.0, len(lines) * fsize * 1.40 + 16.0)
        bw, bh = BOARD_SIZE
        x0 = max(20.0, min(bw - est_w - 20.0, float(position[0])))
        y0 = max(20.0, min(bh - est_h - 20.0, float(position[1])))
        x1 = min(bw - 12.0, x0 + est_w)
        y1 = min(bh - 12.0, y0 + est_h)
        p0 = (x0, y0)
        p1 = (x1, y1)
        self.next_uid += 1
        stroke = Stroke(
            uid=self.next_uid,
            samples=(Sample(p0, time_ns), Sample(p1, time_ns)),
            color=self.color if color is None else color,
            width=fsize,
            bounds=(x0, y0, x1, y1),
            shape="text",
            pen_type="marker",
            label=clean,
            label_point=p0,
        )
        self.strokes.append(stroke)
        self.point_count += 2
        self._remember(UndoAction(added=stroke))
        self.revision += 1
        return stroke
