from collections import deque
from dataclasses import dataclass, field
from itertools import pairwise
from math import atan2, cos, hypot, pi, radians, sin
from typing import Literal, Sequence

from .config import Point
from .geometry import distance, segment_distance
from .gestures import PenEvent
from .shapes import RecognizedShape, recognize_shape

TAIL_NS = 55_000_000
TAIL_POINTS = 6
RELEASE_TRIM_NS = 140_000_000
MAX_STROKE_POINTS = 4096
MAX_DOCUMENT_POINTS = 40_000
MAX_HISTORY_POINTS = 40_000
MAX_HISTORY_ACTIONS = 32

ToolMode = Literal["pointer", "pen", "eraser", "shape"]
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
        if last is None or distance(last.point, sample.point) >= 0.65:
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
            return points[:-best_trim]
        return points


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
        self.eraser_radius = 17
        self.erase_previous: Point | None = None
        self.erased: list[Stroke] = []
        self.point_count = 0
        self.history: deque[UndoAction] = deque()
        self.history_weight = 0
        self.redo_stack: deque[UndoAction] = deque()
        self.redo_weight = 0
        self.next_uid = 0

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
        if self.tool == "pointer":
            return
        assert event.point is not None
        if self.tool == "eraser":
            if event.kind == "begin":
                self.finish()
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
            if self.limit_reached:
                return "document_limit"
            self.next_uid += 1
            self.active = ActiveStroke(self.next_uid, self.color, self.width, self.pen_type)
        if self.active is not None:
            self.active.append(Sample(event.point, event.time_ns, event.ratio))
            maximum = min(MAX_STROKE_POINTS, MAX_DOCUMENT_POINTS - self.point_count)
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
                if len(stroke.samples) > available:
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
                    return False
                stroke = Stroke.finish_shape(self.active_shape)
                self.strokes.append(stroke)
                self.point_count += len(stroke.samples)
                self._remember(UndoAction(added=stroke))
            self.active_shape = None
        if self.erased:
            self._remember(UndoAction(removed=tuple(self.erased)))
            self.erased.clear()
        self.erase_previous = None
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
    ) -> list[Stroke]:
        branches = [branch for branch in branches if len(branch) >= 2]
        if not branches or not self.finish(reserve_points=sum(map(len, branches))):
            return []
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
            )
            self.strokes.append(stroke)
            added.append(stroke)
            self.point_count += len(samples)
        self._remember(UndoAction(added_many=tuple(added)))
        self.revision += 1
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
        survivors = []
        for stroke in self.strokes:
            sx, sy, ex, ey = stroke.bounds
            area_overlaps = left - radius <= ex and right + radius >= sx and (
                top - radius <= ey and bottom + radius >= sy
            )
            if area_overlaps and self._hits(stroke, a, b):
                self.erased.append(stroke)
                self.point_count -= len(stroke.samples)
            else:
                survivors.append(stroke)
        if len(survivors) != len(self.strokes):
            self.strokes = survivors
            self.revision += 1

    def _hits(self, stroke: Stroke, a: Point, b: Point) -> bool:
        radius = self.eraser_radius + effective_width(stroke.width, stroke.pen_type) / 2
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
        self.point_count = sum(len(stroke.samples) for stroke in self.strokes)
        self.revision += 1
        return True
