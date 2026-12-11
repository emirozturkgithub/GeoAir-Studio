from math import degrees, hypot
from typing import Literal

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush, QColor, QConicalGradient, QFont, QImage, QLinearGradient,
    QPainter, QPainterPath, QPen,
)

from .config import BOARD_SIZE, Point
from .drawing import shape_segments

GuideKind = Literal["none", "grid", "ruled", "axes"]
GUIDE_ORDER: tuple[GuideKind, ...] = ("none", "grid", "ruled", "axes")
GUIDE_LABELS: dict[GuideKind, str] = {
    "none": "Yok",
    "grid": "Kareli Defter",
    "ruled": "Çizgili Tahta",
    "axes": "Koordinat Ekseni (X-Y)",
}


def pen_for(color: str, width: float, alpha: int = 255, dashed: bool = False) -> QPen:
    qcolor = QColor("#29b6f6") if color == "rainbow" else QColor(color)
    qcolor.setAlpha(alpha)
    pen = QPen(qcolor, width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    if dashed:
        pen.setStyle(Qt.PenStyle.DashLine)
    return pen


def _rainbow_color(index: int, alpha: int = 255) -> QColor:
    return QColor.fromHsv((index * 8) % 360, 220, 245, alpha)


def _rainbow_brush(start: Point, end: Point, alpha: int = 255) -> QBrush:
    if hypot(end[0] - start[0], end[1] - start[1]) < 1.0:
        end = (start[0] + 60.0, start[1] + 60.0)
    grad = QLinearGradient(QPointF(*start), QPointF(*end))
    for stop, hex_color in (
        (0.0, "#e53935"),
        (0.25, "#fb8c00"),
        (0.5, "#43a047"),
        (0.75, "#1e88e5"),
        (1.0, "#8e24aa"),
    ):
        qcolor = QColor(hex_color)
        qcolor.setAlpha(alpha)
        grad.setColorAt(stop, qcolor)
    return QBrush(grad)


def _draw_guide_line(painter, p1: QPointF, p2: QPointF, main_pen: QPen, shadow_pen: QPen | None):
    if shadow_pen is not None:
        painter.setPen(shadow_pen)
        painter.drawLine(p1, p2)
    painter.setPen(main_pen)
    painter.drawLine(p1, p2)


def draw_guides(
    painter,
    guide: GuideKind,
    light_background: bool = False,
    camera_backdrop: bool = False,
    subtle_guides: bool = False,
):
    if guide == "none":
        return
    width, height = BOARD_SIZE
    if camera_backdrop:
        minor = QColor(255, 255, 255, 118)
        major = QColor(255, 255, 255, 215)
        shadow_minor: QPen | None = QPen(QColor(15, 23, 42, 105), 2.4)
        shadow_major: QPen | None = QPen(QColor(15, 23, 42, 165), 3.4)
        shadow_major.setCapStyle(Qt.PenCapStyle.RoundCap)
    else:
        if subtle_guides:
            minor = QColor(77, 69, 53, 27) if light_background else QColor(255, 255, 255, 16)
        else:
            minor = QColor(15, 23, 42, 28) if light_background else QColor(255, 255, 255, 28)
        major = QColor(15, 23, 42, 110) if light_background else QColor(255, 255, 255, 112)
        shadow_minor = None
        shadow_major = None

    painter.save()

    if guide == "grid":
        step = 40
        minor_pen = QPen(minor, 1.0)
        for x in range(step, width, step):
            _draw_guide_line(painter, QPointF(x, 0), QPointF(x, height), minor_pen, shadow_minor)
        for y in range(step, height, step):
            _draw_guide_line(painter, QPointF(0, y), QPointF(width, y), minor_pen, shadow_minor)

    if guide == "ruled":
        step = 48
        minor_pen = QPen(minor, 1.1)
        for y in range(step, height, step):
            _draw_guide_line(painter, QPointF(0, y), QPointF(width, y), minor_pen, shadow_minor)
        margin_pen = QPen(QColor(239, 68, 68, 128 if camera_backdrop else 76), 1.4)
        _draw_guide_line(painter, QPointF(120, 0), QPointF(120, height), margin_pen, shadow_minor)

    if guide == "axes":
        # Align 1:1 with MathCoordinateSystem(x_range=(-10, 10)): 64 px/unit, origin at (640, 360)
        unit = 64
        cx, cy = width / 2, height / 2
        minor_pen = QPen(minor, 1.0)
        for k in range(-9, 10):
            if k == 0:
                continue
            gx = cx + k * unit
            _draw_guide_line(painter, QPointF(gx, 0), QPointF(gx, height), minor_pen, shadow_minor)
        for k in range(-5, 6):
            if k == 0:
                continue
            gy = cy + k * unit
            _draw_guide_line(painter, QPointF(0, gy), QPointF(width, gy), minor_pen, shadow_minor)

        axis_pen = QPen(major, 1.9)
        axis_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        _draw_guide_line(painter, QPointF(24, cy), QPointF(width - 24, cy), axis_pen, shadow_major)
        _draw_guide_line(painter, QPointF(cx, 20), QPointF(cx, height - 20), axis_pen, shadow_major)
        # Axis arrows
        _draw_guide_line(painter, QPointF(width - 34, cy - 6), QPointF(width - 24, cy), axis_pen, shadow_major)
        _draw_guide_line(painter, QPointF(width - 34, cy + 6), QPointF(width - 24, cy), axis_pen, shadow_major)
        _draw_guide_line(painter, QPointF(cx - 6, 30), QPointF(cx, 20), axis_pen, shadow_major)
        _draw_guide_line(painter, QPointF(cx + 6, 30), QPointF(cx, 20), axis_pen, shadow_major)

        tick_pen = QPen(major, 1.3)
        for k in range(-9, 10):
            if k != 0:
                tx = cx + k * unit
                _draw_guide_line(painter, QPointF(tx, cy - 4), QPointF(tx, cy + 4), tick_pen, shadow_major)
        for k in range(-5, 6):
            if k != 0:
                ty = cy + k * unit
                _draw_guide_line(painter, QPointF(cx - 4, ty), QPointF(cx + 4, ty), tick_pen, shadow_major)

        def _label(px: float, py: float, text: str, bold: bool = False):
            f = QFont("Segoe UI", 9 if not bold else 10)
            f.setBold(bold)
            painter.setFont(f)
            if camera_backdrop:
                painter.setPen(QColor(15, 23, 42, 200))
                painter.drawText(QPointF(px + 1, py + 1), text)
            painter.setPen(major)
            painter.drawText(QPointF(px, py), text)

        _label(cx + 7, cy + 16, "0")
        for ux in (-8, -6, -4, -2, 2, 4, 6, 8):
            _label(cx + ux * unit - (9 if ux < 0 else 4), cy + 16, str(ux))
        for uy in (-4, -2, 2, 4):
            _label(cx + 8, cy - uy * unit + 4, str(uy))
        _label(width - 40, cy - 12, "X", bold=True)
        _label(cx + 12, 32, "Y", bold=True)

    painter.restore()


def draw_cursor(
    painter,
    cursor: Point,
    drawing,
    active: bool,
    theme=None,
    dwell_progress: float = 0.0,
    pinch_closeness: float = 0.0,
):
    center = QPointF(*cursor)
    tool = getattr(drawing, "tool", "eraser" if drawing.eraser else "pen")
    ring_color = QColor(theme.icon) if theme is not None else QColor("#F8FAFC")
    accent_color = QColor(theme.accent) if theme is not None else QColor("#38BDF8")
    halo_color = QColor(15, 23, 42, 165)

    painter.save()
    if tool == "pointer":
        outer_r = 11.0
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(halo_color, 3.4))
        painter.drawEllipse(center, outer_r, outer_r)
        painter.setPen(QPen(accent_color, 1.8))
        painter.drawEllipse(center, outer_r, outer_r)
    elif tool == "eraser":
        outer_r = float(drawing.eraser_radius)
        if active:
            painter.setBrush(QColor(255, 255, 255, 42))
            painter.setPen(QPen(halo_color, 3.4))
            painter.drawEllipse(center, outer_r, outer_r)
            painter.setPen(QPen(ring_color, 2.0))
            painter.drawEllipse(center, outer_r, outer_r)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(ring_color)
            painter.drawEllipse(center, 3.0, 3.0)
        else:
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(halo_color, 3.4))
            painter.drawEllipse(center, outer_r, outer_r)
            dash_pen = QPen(ring_color, 1.8)
            dash_pen.setStyle(Qt.PenStyle.DashLine)
            painter.setPen(dash_pen)
            painter.drawEllipse(center, outer_r, outer_r)
    elif active:
        dot_r = max(5.5, drawing.width / 2 + 2.5)
        outer_r = dot_r + 4.5
        if drawing.color == "rainbow":
            grad = QConicalGradient(center, 0)
            for stop, hex_c in (
                (0.0, "#e53935"),
                (0.25, "#f59e0b"),
                (0.5, "#22c55e"),
                (0.75, "#38bdf8"),
                (1.0, "#e53935"),
            ):
                grad.setColorAt(stop, QColor(hex_c))
            fill_brush = QBrush(grad)
        else:
            dot_color = QColor(drawing.color)
            dot_color.setAlpha(255)
            fill_brush = QBrush(dot_color)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(fill_brush)
        painter.drawEllipse(center, dot_r, dot_r)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(halo_color, 3.0))
        painter.drawEllipse(center, outer_r, outer_r)
        painter.setPen(QPen(ring_color, 1.6))
        painter.drawEllipse(center, outer_r, outer_r)
    else:
        c = max(0.0, min(1.0, float(pinch_closeness)))
        base_r = max(7.5, drawing.width / 2 + 4.0)
        outer_r = base_r + (1.0 - c) * 3.0 if c > 0.0 else base_r
        if c > 0.25:
            t = (c - 0.25) / 0.75
            hover_ring = QColor(
                round(ring_color.red() + (accent_color.red() - ring_color.red()) * t),
                round(ring_color.green() + (accent_color.green() - ring_color.green()) * t),
                round(ring_color.blue() + (accent_color.blue() - ring_color.blue()) * t),
            )
        else:
            hover_ring = ring_color
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(halo_color, 3.4))
        painter.drawEllipse(center, outer_r, outer_r)
        painter.setPen(QPen(hover_ring, 1.8 + 0.8 * c))
        painter.drawEllipse(center, outer_r, outer_r)

    if dwell_progress > 0:
        dwell_r = max(outer_r + 5.0, 16.0)
        dwell_rect = QRectF(center.x() - dwell_r, center.y() - dwell_r, dwell_r * 2, dwell_r * 2)
        dwell_pen = QPen(accent_color, 3.0)
        dwell_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(dwell_pen)
        painter.drawArc(dwell_rect, 90 * 16, -round(dwell_progress * 360 * 16))

    painter.restore()


def draw_debug_cursors(painter, raw_cursor: Point, filtered_cursor: Point):
    """Render raw (pre-filter) and filtered cursor diagnostic markers in developer mode."""
    painter.save()
    raw_pt = QPointF(*raw_cursor)
    filt_pt = QPointF(*filtered_cursor)
    if hypot(raw_cursor[0] - filtered_cursor[0], raw_cursor[1] - filtered_cursor[1]) > 1.0:
        link_pen = QPen(QColor(245, 158, 11, 175), 1.2)
        link_pen.setStyle(Qt.PenStyle.DashLine)
        painter.setPen(link_pen)
        painter.drawLine(raw_pt, filt_pt)

    outline = QPen(QColor(15, 23, 42, 220), 1.2)
    painter.setPen(outline)
    painter.setBrush(QColor("#f59e0b"))
    painter.drawEllipse(raw_pt, 4.0, 4.0)

    painter.setBrush(QColor("#22d3ee"))
    painter.drawEllipse(filt_pt, 3.2, 3.2)
    painter.restore()


def _build_smooth_path(pts: list[Point]) -> QPainterPath:
    """Build a quadratic Bezier path through midpoint knots for jitter-free curves."""
    path = QPainterPath()
    path.moveTo(QPointF(*pts[0]))
    if len(pts) == 2:
        path.lineTo(QPointF(*pts[1]))
    elif len(pts) >= 3:
        mid0 = ((pts[0][0] + pts[1][0]) * 0.5, (pts[0][1] + pts[1][1]) * 0.5)
        path.lineTo(QPointF(*mid0))
        for i in range(1, len(pts) - 1):
            mid = ((pts[i][0] + pts[i + 1][0]) * 0.5, (pts[i][1] + pts[i + 1][1]) * 0.5)
            path.quadTo(QPointF(*pts[i]), QPointF(*mid))
        path.lineTo(QPointF(*pts[-1]))
    return path


def draw_samples(
    painter,
    samples,
    pen: QPen | None = None,
    previous=None,
    color: str = "#e4f95b",
    width: int = 5,
    pen_type: str = "marker",
    step_offset: int = 0,
):
    if not samples:
        return
    if pen_type == "highlighter":
        hi_width = max(width * 2.2, width + 6.0)
        pts = [previous.point] if previous is not None else []
        pts.extend(sample.point for sample in samples)
        if color == "rainbow":
            last_pt = samples[-1].point
            first_pt = previous.point if previous is not None else samples[0].point
            hi_pen = QPen(_rainbow_brush(first_pt, last_pt, 96), hi_width)
            hi_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            hi_pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        else:
            hi_pen = pen_for(color, hi_width, alpha=96)
        painter.setPen(hi_pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        if len(pts) == 1:
            painter.drawPoint(QPointF(*pts[0]))
        else:
            painter.drawPath(_build_smooth_path(pts))
        return

    if pen is None:
        pen = pen_for(color, width)

    if pen_type == "marker" and color != "rainbow":
        pts = [previous.point] if previous is not None else []
        pts.extend(sample.point for sample in samples)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        if len(pts) == 1:
            painter.drawPoint(QPointF(*pts[0]))
        else:
            painter.drawPath(_build_smooth_path(pts))
        return

    for idx, sample in enumerate(samples):
        point = QPointF(*sample.point)
        seg_width = float(width)
        if pen_type == "fountain" and previous is not None:
            seg_len = hypot(sample.point[0] - previous.point[0], sample.point[1] - previous.point[1])
            factor = max(0.65, min(1.25, 1.25 - seg_len * 0.015))
            seg_width = max(1.0, width * factor)
        seg_color = _rainbow_color(step_offset + idx) if color == "rainbow" else QColor(color)
        seg_pen = QPen(seg_color, seg_width)
        seg_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        seg_pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(seg_pen)
        if previous is None:
            painter.drawPoint(point)
        else:
            painter.drawLine(QPointF(*previous.point), point)
        previous = sample


def draw_shape(
    painter,
    shape: str,
    start: Point,
    end: Point,
    color: str,
    width: int,
    pen_type: str = "marker",
    samples=None,
    angle: float = 0.0,
):
    alpha = 96 if pen_type == "highlighter" else 255
    stroke_width = max(width * 2.2, width + 6.0) if pen_type == "highlighter" else float(width)
    grad_start, grad_end = start, end
    if samples and len(samples) >= 3:
        xs = [s.point[0] for s in samples]
        ys = [s.point[1] for s in samples]
        grad_start, grad_end = (min(xs), min(ys)), (max(xs), max(ys))

    if color == "rainbow":
        pen = QPen(_rainbow_brush(grad_start, grad_end, alpha), stroke_width)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    else:
        pen = pen_for(color, stroke_width, alpha=alpha)
    if shape == "dashed":
        pen.setStyle(Qt.PenStyle.DashLine)
    painter.save()
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)

    if shape == "polygon" or (shape in ("triangle", "rect") and samples is not None and len(samples) >= 3):
        if samples is not None and len(samples) >= 3:
            path = QPainterPath()
            path.moveTo(QPointF(*samples[0].point))
            for sample in samples[1:]:
                path.lineTo(QPointF(*sample.point))
            path.closeSubpath()
            painter.drawPath(path)
            painter.restore()
            return

    if shape in ("line", "dashed"):
        painter.drawLine(QPointF(*start), QPointF(*end))
    elif shape == "arrow":
        path = QPainterPath()
        segs = shape_segments("arrow", start, end)
        for p1, p2 in segs:
            path.moveTo(QPointF(*p1))
            path.lineTo(QPointF(*p2))
        painter.drawPath(path)
    elif shape == "rect":
        painter.drawRect(QRectF(QPointF(*start), QPointF(*end)).normalized())
    elif shape == "ellipse":
        rect = QRectF(QPointF(*start), QPointF(*end)).normalized()
        if abs(angle) > 1e-6:
            cx, cy = rect.center().x(), rect.center().y()
            painter.save()
            painter.translate(cx, cy)
            painter.rotate(degrees(angle))
            painter.drawEllipse(QRectF(-rect.width() / 2, -rect.height() / 2, rect.width(), rect.height()))
            painter.restore()
        else:
            painter.drawEllipse(rect)
    elif shape == "triangle":
        path = QPainterPath()
        apex = QPointF((start[0] + end[0]) / 2, start[1])
        right = QPointF(end[0], end[1])
        left = QPointF(start[0], end[1])
        path.moveTo(apex)
        path.lineTo(right)
        path.lineTo(left)
        path.closeSubpath()
        painter.drawPath(path)
    painter.restore()


def layout_label_rects(
    strokes,
    board_size: tuple[int, int] = BOARD_SIZE,
) -> dict[int, tuple[float, float, float, float]]:
    """Compute non-overlapping equation label rectangles (x, y, w, h) for graph strokes."""
    bw, bh = board_size
    placed: list[tuple[float, float, float, float]] = []
    rects: dict[int, tuple[float, float, float, float]] = {}

    def _overlaps(a: tuple[float, float, float, float], b: tuple[float, float, float, float], pad: float = 4.0) -> bool:
        return not (
            a[0] + a[2] + pad <= b[0]
            or b[0] + b[2] + pad <= a[0]
            or a[1] + a[3] + pad <= b[1]
            or b[1] + b[3] + pad <= a[1]
        )

    for stroke in strokes:
        lbl = getattr(stroke, "label", None)
        lpt = getattr(stroke, "label_point", None)
        if not lbl or lpt is None:
            continue
        tw = min(230.0, max(64.0, len(lbl) * 7.5 + 16.0))
        th = 24.0
        lx = max(12.0, min(bw - tw - 12.0, lpt[0] - 6.0))
        ly = max(10.0, min(bh - th - 10.0, lpt[1] - 18.0))
        candidate = (lx, ly, tw, th)
        for _ in range(24):
            blocker = next((r for r in placed if _overlaps(candidate, r)), None)
            if blocker is None:
                break
            ny = blocker[1] + blocker[3] + 6.0
            if ny + th <= bh - 10.0:
                candidate = (candidate[0], ny, tw, th)
            else:
                nx = candidate[0] + tw + 10.0
                if nx + tw > bw - 12.0:
                    nx = 12.0
                candidate = (nx, 14.0, tw, th)
        placed.append(candidate)
        rects[stroke.uid] = candidate
    return rects


class RasterCache:
    def __init__(self, size=BOARD_SIZE):
        self.size = size
        self.static = self._layer()
        self.active = self._layer()
        self.revision = -1
        self.guide: GuideKind = "none"
        self.guide_light = False
        self.camera_backdrop = False
        self.subtle_guides = False
        self.static_count = 0
        self.static_rebuilds = 0
        self.active_uid = None
        self.active_count = 0

    def _layer(self):
        layer = QImage(*self.size, QImage.Format.Format_ARGB32_Premultiplied)
        layer.fill(Qt.GlobalColor.transparent)
        return layer

    def resize(self, size):
        if size != self.size:
            rebuilds = self.static_rebuilds
            self.__init__(size)
            self.static_rebuilds = rebuilds

    def _painter(self, layer):
        painter = QPainter(layer)
        painter.scale(self.size[0] / BOARD_SIZE[0], self.size[1] / BOARD_SIZE[1])
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        return painter

    def update(
        self,
        drawing,
        guide: GuideKind = "none",
        guide_light: bool = False,
        camera_backdrop: bool = False,
        subtle_guides: bool = False,
    ):
        if (
            drawing.revision != self.revision
            or guide != self.guide
            or guide_light != self.guide_light
            or camera_backdrop != self.camera_backdrop
            or subtle_guides != self.subtle_guides
        ):
            self.static.fill(Qt.GlobalColor.transparent)
            self.static_rebuilds += 1
            if guide != "none":
                painter = self._painter(self.static)
                try:
                    draw_guides(painter, guide, guide_light, camera_backdrop, subtle_guides)
                finally:
                    painter.end()
            self.static_count = 0
            self.revision = drawing.revision
            self.guide = guide
            self.guide_light = guide_light
            self.camera_backdrop = camera_backdrop
            self.subtle_guides = subtle_guides
        if self.static_count < len(drawing.strokes):
            label_rects = layout_label_rects(drawing.strokes)
            painter = self._painter(self.static)
            try:
                for stroke in drawing.strokes[self.static_count:]:
                    if stroke.shape is not None:
                        draw_shape(
                            painter,
                            stroke.shape,
                            stroke.samples[0].point,
                            stroke.samples[-1].point,
                            stroke.color,
                            stroke.width,
                            stroke.pen_type,
                            stroke.samples,
                            getattr(stroke, "angle", 0.0),
                        )
                    else:
                        draw_samples(
                            painter,
                            stroke.samples,
                            pen_for(stroke.color, stroke.width),
                            color=stroke.color,
                            width=stroke.width,
                            pen_type=stroke.pen_type,
                        )
                    lbl = getattr(stroke, "label", None)
                    rect_tuple = label_rects.get(stroke.uid)
                    if lbl and rect_tuple is not None:
                        painter.save()
                        font = QFont("Segoe UI", 10)
                        font.setBold(True)
                        painter.setFont(font)
                        pill = QRectF(*rect_tuple)
                        painter.setPen(QPen(QColor(stroke.color if stroke.color != "rainbow" else "#38bdf8"), 1.2))
                        painter.setBrush(QColor(12, 12, 14, 210))
                        painter.drawRoundedRect(pill, 6, 6)
                        painter.setPen(QColor(stroke.color if stroke.color != "rainbow" else "#fafafa"))
                        painter.drawText(pill.adjusted(8, 0, -6, 0), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, lbl)
                        painter.restore()
            finally:
                painter.end()
            self.static_count = len(drawing.strokes)

        active = drawing.active
        uid = active.uid if active else None
        if uid != self.active_uid:
            if self.active_count:
                self.active.fill(Qt.GlobalColor.transparent)
            self.active_uid, self.active_count = uid, 0
        if active and active.pen_type != "highlighter" and self.active_count < len(active.stable):
            start = self.active_count
            previous = active.stable[start - 1] if start else None
            painter = self._painter(self.active)
            try:
                draw_samples(
                    painter,
                    active.stable[start:],
                    pen_for(active.color, active.width),
                    previous,
                    color=active.color,
                    width=active.width,
                    pen_type=active.pen_type,
                    step_offset=start,
                )
            finally:
                painter.end()
            self.active_count = len(active.stable)

    def draw(self, painter, drawing):
        target = QRectF(0, 0, *BOARD_SIZE)
        painter.drawImage(target, self.static)
        active = drawing.active
        if active is not None:
            if active.pen_type == "highlighter":
                combined = list(active.stable) + list(active.tail)
                draw_samples(
                    painter,
                    combined,
                    color=active.color,
                    width=active.width,
                    pen_type=active.pen_type,
                )
            else:
                painter.drawImage(target, self.active)
                if active.tail:
                    previous = active.stable[-1] if active.stable else None
                    draw_samples(
                        painter,
                        active.tail,
                        pen_for(active.color, active.width),
                        previous,
                        color=active.color,
                        width=active.width,
                        pen_type=active.pen_type,
                        step_offset=len(active.stable),
                    )
        active_shape = getattr(drawing, "active_shape", None)
        if active_shape is not None:
            draw_shape(
                painter,
                active_shape.shape,
                active_shape.start,
                active_shape.end,
                active_shape.color,
                active_shape.width,
                active_shape.pen_type,
            )
