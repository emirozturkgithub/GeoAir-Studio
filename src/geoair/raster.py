from math import cos, degrees, hypot, radians, sin
from typing import Literal

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush, QColor, QConicalGradient, QFont, QFontMetricsF, QImage, QLinearGradient,
    QPainter, QPainterPath, QPen,
)

from .config import BOARD_SIZE, Point
from .drawing import shape_segments

GuideKind = Literal["none", "grid", "ruled", "axes", "dots", "isometric", "unit_circle"]
GUIDE_ORDER: tuple[GuideKind, ...] = ("none", "grid", "ruled", "axes", "dots", "isometric", "unit_circle")
GUIDE_LABELS: dict[GuideKind, str] = {
    "none": "Yok",
    "grid": "Kareli Defter",
    "ruled": "Çizgili Tahta",
    "axes": "Koordinat Ekseni (X-Y)",
    "dots": "Noktalı Defter",
    "isometric": "İzometrik 3B Izgara",
    "unit_circle": "Birim Çember (Trigonometri)",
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
    guide_scale: float = 1.0,
    show_unit_circle_angles: bool = True,
):
    if guide == "none":
        return
    width, height = BOARD_SIZE
    scale = max(0.5, min(2.5, float(guide_scale)))

    if camera_backdrop:
        minor_col = QColor(255, 255, 255, 76)
        major_col = QColor(255, 255, 255, 138)
        axis_col = QColor("#38bdf8")
        label_col = QColor(248, 250, 252, 235)
        shadow_minor: QPen | None = QPen(QColor(15, 23, 42, 75), 2.0)
        shadow_minor.setCosmetic(True)
        shadow_major: QPen | None = QPen(QColor(15, 23, 42, 140), 3.0)
        shadow_major.setCosmetic(True)
        shadow_major.setCapStyle(Qt.PenCapStyle.RoundCap)
    elif light_background:
        minor_col = QColor(15, 23, 42, 22)
        major_col = QColor(15, 23, 42, 48)
        axis_col = QColor("#2563eb")
        label_col = QColor("#334155")
        shadow_minor = None
        shadow_major = None
    else:
        minor_col = QColor(148, 163, 184, 24)
        major_col = QColor(148, 163, 184, 54)
        axis_col = QColor("#60a5fa")
        label_col = QColor(203, 213, 225, 215)
        shadow_minor = None
        shadow_major = None

    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

    if guide == "grid":
        step = max(16.0, 40.0 * scale)
        minor_pen = QPen(minor_col, 1.0)
        minor_pen.setCosmetic(True)
        major_pen = QPen(major_col, 1.15)
        major_pen.setCosmetic(True)
        idx = 1
        x = step
        while x < width:
            pen = major_pen if (idx % 4 == 0) else minor_pen
            _draw_guide_line(painter, QPointF(x, 0), QPointF(x, height), pen, shadow_minor)
            x += step
            idx += 1
        idx = 1
        y = step
        while y < height:
            pen = major_pen if (idx % 4 == 0) else minor_pen
            _draw_guide_line(painter, QPointF(0, y), QPointF(width, y), pen, shadow_minor)
            y += step
            idx += 1

    elif guide == "ruled":
        step = max(20.0, 44.0 * scale)
        rule_pen = QPen(major_col if not camera_backdrop else minor_col, 1.0)
        rule_pen.setCosmetic(True)
        y = step
        while y < height:
            _draw_guide_line(painter, QPointF(0, y), QPointF(width, y), rule_pen, shadow_minor)
            y += step
        margin_pen = QPen(QColor(248, 113, 113, 160 if camera_backdrop else 115), 1.35)
        margin_pen.setCosmetic(True)
        _draw_guide_line(painter, QPointF(118.0, 0), QPointF(118.0, height), margin_pen, shadow_minor)

    elif guide == "axes":
        # Align 1:1 with MathCoordinateSystem(x_range=(-10/scale, 10/scale)): 64*scale px/unit
        unit = 64.0 * scale
        cx, cy = width / 2.0, height / 2.0
        max_kx = max(1, int((cx - 28.0) / unit))
        max_ky = max(1, int((cy - 24.0) / unit))

        # Fine sub-grid (0.5 unit) when zoomed enough
        if unit >= 56.0:
            sub_col = QColor(minor_col)
            sub_col.setAlpha(max(10, minor_col.alpha() // 2))
            sub_pen = QPen(sub_col, 1.0)
            sub_pen.setCosmetic(True)
            half = unit * 0.5
            k = -max_kx * 2 - 1
            while k <= max_kx * 2 + 1:
                if k % 2 != 0:
                    gx = cx + k * half
                    if 0 < gx < width:
                        painter.setPen(sub_pen)
                        painter.drawLine(QPointF(gx, 0), QPointF(gx, height))
                k += 1
            k = -max_ky * 2 - 1
            while k <= max_ky * 2 + 1:
                if k % 2 != 0:
                    gy = cy + k * half
                    if 0 < gy < height:
                        painter.setPen(sub_pen)
                        painter.drawLine(QPointF(0, gy), QPointF(width, gy))
                k += 1

        # Unit grid lines
        grid_pen = QPen(major_col if not camera_backdrop else minor_col, 1.0)
        grid_pen.setCosmetic(True)
        for k in range(-max_kx, max_kx + 1):
            if k == 0:
                continue
            gx = cx + k * unit
            _draw_guide_line(painter, QPointF(gx, 0), QPointF(gx, height), grid_pen, shadow_minor)
        for k in range(-max_ky, max_ky + 1):
            if k == 0:
                continue
            gy = cy + k * unit
            _draw_guide_line(painter, QPointF(0, gy), QPointF(width, gy), grid_pen, shadow_minor)

        # Crisp X and Y axes
        axis_pen = QPen(axis_col, 1.85)
        axis_pen.setCosmetic(True)
        axis_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        _draw_guide_line(painter, QPointF(26.0, cy), QPointF(width - 26.0, cy), axis_pen, shadow_major)
        _draw_guide_line(painter, QPointF(cx, 22.0), QPointF(cx, height - 22.0), axis_pen, shadow_major)

        # Filled sharp arrowheads at +X and +Y
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(axis_col)
        ax_path = QPainterPath()
        ax_path.moveTo(QPointF(width - 18.0, cy))
        ax_path.lineTo(QPointF(width - 31.0, cy - 5.2))
        ax_path.lineTo(QPointF(width - 28.5, cy))
        ax_path.lineTo(QPointF(width - 31.0, cy + 5.2))
        ax_path.closeSubpath()
        painter.drawPath(ax_path)

        ay_path = QPainterPath()
        ay_path.moveTo(QPointF(cx, 14.0))
        ay_path.lineTo(QPointF(cx - 5.2, 27.0))
        ay_path.lineTo(QPointF(cx, 24.5))
        ay_path.lineTo(QPointF(cx + 5.2, 27.0))
        ay_path.closeSubpath()
        painter.drawPath(ay_path)

        # Clean ticks on axes
        tick_pen = QPen(axis_col, 1.35)
        tick_pen.setCosmetic(True)
        for k in range(-max_kx, max_kx + 1):
            if k != 0:
                tx = cx + k * unit
                _draw_guide_line(painter, QPointF(tx, cy - 4.0), QPointF(tx, cy + 4.0), tick_pen, shadow_major)
        for k in range(-max_ky, max_ky + 1):
            if k != 0:
                ty = cy + k * unit
                _draw_guide_line(painter, QPointF(cx - 4.0, ty), QPointF(cx + 4.0, ty), tick_pen, shadow_major)

        def _label(px: float, py: float, text: str, *, bold: bool = False, italic: bool = False, accent: bool = False):
            f = QFont("Segoe UI", 9 if not bold else 10)
            f.setBold(bold)
            f.setItalic(italic)
            painter.setFont(f)
            if camera_backdrop:
                painter.setPen(QColor(15, 23, 42, 210))
                painter.drawText(QPointF(px + 1.0, py + 1.0), text)
            painter.setPen(axis_col if accent else label_col)
            painter.drawText(QPointF(px, py), text)

        label_step = 1 if unit >= 56.0 else (2 if unit >= 36.0 else 4)
        _label(cx + 7.0, cy + 16.0, "0")
        for ux in range(-max_kx, max_kx + 1):
            if ux != 0 and ux % label_step == 0:
                _label(cx + ux * unit - (9.0 if ux < 0 else 4.0), cy + 16.0, str(ux))
        for uy in range(-max_ky, max_ky + 1):
            if uy != 0 and uy % label_step == 0:
                _label(cx + 8.0, cy - uy * unit + 4.0, str(uy))
        _label(width - 36.0, cy - 11.0, "x", bold=True, italic=True, accent=True)
        _label(cx + 11.0, 28.0, "y", bold=True, italic=True, accent=True)

    elif guide == "dots":
        step = max(18.0, 32.0 * scale)
        dot_col = QColor(major_col)
        dot_col.setAlpha(min(220, max(75, dot_col.alpha() + 35)))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(dot_col)
        r_dot = 1.65 if scale >= 0.85 else 1.25
        y = step
        while y < height:
            x = step
            while x < width:
                painter.drawEllipse(QPointF(x, y), r_dot, r_dot)
                x += step
            y += step

    elif guide == "isometric":
        step = max(22.0, 44.0 * scale)
        iso_pen = QPen(major_col if not camera_backdrop else minor_col, 1.0)
        iso_pen.setCosmetic(True)
        dx = step * cos(radians(30.0))
        dy_slope = 0.57735026919  # tan(30 deg)
        # Vertical lines
        x = dx
        while x < width:
            _draw_guide_line(painter, QPointF(x, 0.0), QPointF(x, height), iso_pen, shadow_minor)
            x += dx
        # +30 deg and -30 deg diagonals
        span = int(height / step) + int(width / step) + 4
        for k in range(-span, span + 1):
            y_left = k * step
            y_right_up = y_left - width * dy_slope
            y_right_dn = y_left + width * dy_slope
            if (0 <= y_left <= height) or (0 <= y_right_up <= height) or (y_left > height and y_right_up < 0):
                _draw_guide_line(painter, QPointF(0.0, y_left), QPointF(width, y_right_up), iso_pen, shadow_minor)
            if (0 <= y_left <= height) or (0 <= y_right_dn <= height) or (y_left < 0 and y_right_dn > height):
                _draw_guide_line(painter, QPointF(0.0, y_left), QPointF(width, y_right_dn), iso_pen, shadow_minor)

    elif guide == "unit_circle":
        cx, cy = width / 2.0, height / 2.0
        radius = min(width, height) * 0.34 * max(0.6, min(1.35, scale))

        # Subtle quadrant grid
        grid_pen = QPen(minor_col, 1.0)
        grid_pen.setCosmetic(True)
        for frac in (-1.0, -0.5, 0.5, 1.0):
            _draw_guide_line(painter, QPointF(cx + frac * radius, 24.0), QPointF(cx + frac * radius, height - 24.0), grid_pen, shadow_minor)
            _draw_guide_line(painter, QPointF(32.0, cy - frac * radius), QPointF(width - 32.0, cy - frac * radius), grid_pen, shadow_minor)

        # Axes
        axis_pen = QPen(axis_col, 1.8)
        axis_pen.setCosmetic(True)
        _draw_guide_line(painter, QPointF(32.0, cy), QPointF(width - 32.0, cy), axis_pen, shadow_major)
        _draw_guide_line(painter, QPointF(cx, 22.0), QPointF(cx, height - 22.0), axis_pen, shadow_major)

        # Unit circle outline
        circle_pen = QPen(axis_col, 2.2)
        circle_pen.setCosmetic(True)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        if shadow_major is not None:
            painter.setPen(shadow_major)
            painter.drawEllipse(QPointF(cx, cy), radius, radius)
        painter.setPen(circle_pen)
        painter.drawEllipse(QPointF(cx, cy), radius, radius)

        # Special trigonometry angles (dashed rays + dots + labels — toggleable)
        if show_unit_circle_angles:
            ray_pen = QPen(major_col, 1.1, Qt.PenStyle.DashLine)
            ray_pen.setCosmetic(True)
            special_angles = (
                (0, "0° · (1,0)"),
                (30, "30° (π/6)"),
                (45, "45° (π/4)"),
                (60, "60° (π/3)"),
                (90, "90° (π/2)"),
                (120, "120° (2π/3)"),
                (135, "135° (3π/4)"),
                (150, "150° (5π/6)"),
                (180, "180° (π)"),
                (210, "210°"),
                (225, "225°"),
                (240, "240°"),
                (270, "270° (3π/2)"),
                (300, "300°"),
                (315, "315°"),
                (330, "330°"),
            )
            font = QFont("Segoe UI", 9)
            font.setWeight(QFont.Weight.DemiBold)
            painter.setFont(font)
            for deg, txt in special_angles:
                rad = radians(deg)
                px = cx + radius * cos(rad)
                py = cy - radius * sin(rad)
                if deg % 90 != 0:
                    _draw_guide_line(painter, QPointF(cx, cy), QPointF(px, py), ray_pen, shadow_minor)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(axis_col)
                painter.drawEllipse(QPointF(px, py), 3.6, 3.6)

                lx = cx + (radius + 26.0) * cos(rad)
                ly = cy - (radius + 20.0) * sin(rad)
                if cos(rad) < -0.2:
                    lx -= 54.0
                elif abs(cos(rad)) <= 0.2:
                    lx -= 28.0
                if sin(rad) < -0.2:
                    ly += 10.0
                painter.setPen(label_col)
                painter.drawText(QPointF(lx, ly), txt)

    painter.restore()

def draw_cursor(
    painter,
    cursor: Point,
    drawing,
    active: bool,
    theme=None,
    dwell_progress: float = 0.0,
    pinch_closeness: float = 0.0,
    force_eraser: bool = False,
    eraser_radius: float | None = None,
):
    center = QPointF(*cursor)
    tool = "eraser" if force_eraser else getattr(drawing, "tool", "eraser" if drawing.eraser else "pen")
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
    elif tool == "laser":
        outer_r = 13.0 if active else 9.0
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(239, 68, 68, 120 if active else 75))
        painter.drawEllipse(center, outer_r, outer_r)
        painter.setBrush(QColor("#ef4444"))
        painter.drawEllipse(center, 5.0 if active else 3.8, 5.0 if active else 3.8)
        painter.setBrush(QColor("#ffffff"))
        painter.drawEllipse(center, 2.2 if active else 1.5, 2.2 if active else 1.5)
    elif tool == "select":
        outer_r = 11.5
        painter.setBrush(QColor(56, 189, 248, 35) if active else Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(halo_color, 3.2))
        painter.drawEllipse(center, outer_r, outer_r)
        pen = QPen(QColor("#38bdf8"), 1.8)
        if not active:
            pen.setStyle(Qt.PenStyle.DashLine)
        painter.setPen(pen)
        painter.drawEllipse(center, outer_r, outer_r)
        painter.setPen(QPen(QColor("#38bdf8"), 1.5))
        painter.drawLine(QPointF(center.x() - 4.5, center.y()), QPointF(center.x() + 4.5, center.y()))
        painter.drawLine(QPointF(center.x(), center.y() - 4.5), QPointF(center.x(), center.y() + 4.5))
    elif tool == "eraser":
        outer_r = float(drawing.eraser_radius if eraser_radius is None else eraser_radius)
        is_active = bool(active or force_eraser)
        if is_active:
            fill_col = QColor(249, 115, 22, 42) if force_eraser else QColor(255, 255, 255, 42)
            stroke_col = QColor("#f97316") if force_eraser else ring_color
            painter.setBrush(fill_col)
            painter.setPen(QPen(halo_color, 3.4))
            painter.drawEllipse(center, outer_r, outer_r)
            painter.setPen(QPen(stroke_col, 2.0))
            painter.drawEllipse(center, outer_r, outer_r)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(stroke_col)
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

    if pen_type in ("marker", "pen") and color != "rainbow":
        pts = [previous.point] if previous is not None else []
        pts.extend(sample.point for sample in samples)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        if len(pts) == 1:
            painter.drawPoint(QPointF(*pts[0]))
        else:
            painter.drawPath(_build_smooth_path(pts))
        return

    pts = [previous.point] if previous is not None else []
    pts.extend(sample.point for sample in samples)
    if len(pts) == 1:
        seg_color = _rainbow_color(step_offset) if color == "rainbow" else QColor(color)
        seg_pen = QPen(seg_color, float(width))
        seg_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        seg_pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(seg_pen)
        painter.drawPoint(QPointF(*pts[0]))
        return

    painter.setBrush(Qt.BrushStyle.NoBrush)
    if len(pts) == 2:
        seg_width = float(width)
        if pen_type == "fountain":
            seg_len = hypot(pts[1][0] - pts[0][0], pts[1][1] - pts[0][1])
            seg_width = max(1.0, width * max(0.65, min(1.25, 1.25 - seg_len * 0.015)))
        seg_color = _rainbow_color(step_offset) if color == "rainbow" else QColor(color)
        seg_pen = QPen(seg_color, seg_width)
        seg_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        seg_pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(seg_pen)
        painter.drawLine(QPointF(*pts[0]), QPointF(*pts[1]))
        return

    # Smooth quadratic midpoint segments for fountain & rainbow pens
    mid0 = ((pts[0][0] + pts[1][0]) * 0.5, (pts[0][1] + pts[1][1]) * 0.5)
    for i in range(len(pts) - 1):
        seg_width = float(width)
        if pen_type == "fountain":
            seg_len = hypot(pts[i + 1][0] - pts[i][0], pts[i + 1][1] - pts[i][1])
            seg_width = max(1.0, width * max(0.65, min(1.25, 1.25 - seg_len * 0.015)))
        seg_color = _rainbow_color(step_offset + i) if color == "rainbow" else QColor(color)
        seg_pen = QPen(seg_color, seg_width)
        seg_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        seg_pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(seg_pen)
        seg_path = QPainterPath()
        if i == 0:
            seg_path.moveTo(QPointF(*pts[0]))
            seg_path.lineTo(QPointF(*mid0))
        else:
            prev_mid = ((pts[i - 1][0] + pts[i][0]) * 0.5, (pts[i - 1][1] + pts[i][1]) * 0.5)
            curr_mid = ((pts[i][0] + pts[i + 1][0]) * 0.5, (pts[i][1] + pts[i + 1][1]) * 0.5)
            seg_path.moveTo(QPointF(*prev_mid))
            seg_path.quadTo(QPointF(*pts[i]), QPointF(*curr_mid))
        painter.drawPath(seg_path)
    last_mid = ((pts[-2][0] + pts[-1][0]) * 0.5, (pts[-2][1] + pts[-1][1]) * 0.5)
    painter.drawLine(QPointF(*last_mid), QPointF(*pts[-1]))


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
        if getattr(stroke, "shape", None) in ("text", "keypoint"):
            continue
        lbl = getattr(stroke, "label", None)
        lpt = getattr(stroke, "label_point", None)
        if not lbl or lpt is None:
            continue
        tw = min(300.0, max(88.0, len(lbl) * 8.6 + 38.0))
        th = 28.0
        lx = max(24.0, min(bw - tw - 24.0, lpt[0] - 6.0))
        ly = max(18.0, min(bh - th - 18.0, lpt[1] - 20.0))
        candidate = (lx, ly, tw, th)
        for _ in range(24):
            blocker = next((r for r in placed if _overlaps(candidate, r)), None)
            if blocker is None:
                break
            ny = blocker[1] + blocker[3] + 6.0
            if ny + th <= bh - 18.0:
                candidate = (candidate[0], ny, tw, th)
            else:
                nx = candidate[0] + tw + 10.0
                if nx + tw > bw - 24.0:
                    nx = 24.0
                candidate = (nx, 18.0, tw, th)
        placed.append(candidate)
        rects[stroke.uid] = candidate
    return rects




def draw_text_stroke(
    painter,
    text: str,
    start: Point,
    end: Point,
    color: str,
    font_size: int = 24,
):
    """Draw a crisp multi-line text note on the canvas or PDF."""
    if not text:
        return
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
    fsize = max(14, min(64, int(font_size)))
    font = QFont("Segoe UI", fsize)
    font.setWeight(QFont.Weight.Medium)
    painter.setFont(font)
    qcol = QColor("#2563eb") if color == "rainbow" else QColor(color)
    painter.setPen(qcol)
    x0, y0 = min(start[0], end[0]), min(start[1], end[1])
    w = max(abs(end[0] - start[0]) + 40.0, 220.0)
    h = max(abs(end[1] - start[1]) + 30.0, fsize * 2.0)
    painter.drawText(
        QRectF(x0, y0, w, h),
        Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap,
        text,
    )
    painter.restore()




def draw_keypoint_stroke(
    painter,
    point: Point,
    label: str,
    color: str,
    *,
    light_background: bool = False,
):
    """Draw a GeoGebra-style root/vertex/intercept dot and compact coordinate tag."""
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

    px, py = float(point[0]), float(point[1])
    accent = QColor(color if color != "rainbow" else "#38bdf8")

    # Crisp white-ringed dot on curve
    painter.setPen(QPen(QColor("#FFFFFF") if not light_background else QColor("#0F172A"), 2.0))
    painter.setBrush(accent)
    painter.drawEllipse(QPointF(px, py), 5.0, 5.0)

    if label:
        font = QFont("Segoe UI", 8)
        font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(font)
        fm = QFontMetricsF(font)
        tw = fm.horizontalAdvance(label) + 12.0
        th = fm.height() + 6.0
        bw, bh = BOARD_SIZE
        rx = max(12.0, min(bw - tw - 12.0, px + 9.0))
        ry = max(12.0, min(bh - th - 12.0, py - th - 4.0))
        tag = QRectF(rx, ry, tw, th)
        bg = QColor(255, 255, 255, 228) if light_background else QColor(15, 23, 42, 222)
        fg = QColor("#0F172A") if light_background else QColor("#F8FAFC")
        border = QColor(accent)
        border.setAlpha(185)
        painter.setPen(QPen(border, 1.1))
        painter.setBrush(bg)
        painter.drawRoundedRect(tag, 5.0, 5.0)
        painter.setPen(fg)
        painter.drawText(tag, Qt.AlignmentFlag.AlignCenter, label)
    painter.restore()


def draw_graph_label(
    painter,
    rect_tuple: tuple[float, float, float, float],
    label: str,
    color: str,
    *,
    light_background: bool = False,
):
    """Draw a crisp, high-contrast GeoGebra-style equation badge without clipping."""
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

    font = QFont("Segoe UI", 10)
    font.setWeight(QFont.Weight.DemiBold)
    painter.setFont(font)

    fm = QFontMetricsF(font)
    text_w = fm.horizontalAdvance(label)
    rx, ry, rw, rh = rect_tuple
    pill_w = max(rw, text_w + 34.0)
    pill_h = max(rh, fm.height() + 10.0)
    bw, bh = BOARD_SIZE
    rx = max(20.0, min(bw - pill_w - 20.0, rx))
    ry = max(16.0, min(bh - pill_h - 16.0, ry))
    pill = QRectF(rx, ry, pill_w, pill_h)

    accent = QColor(color if color != "rainbow" else "#38bdf8")
    if light_background:
        bg_col = QColor(255, 255, 255, 238)
        text_col = QColor("#0F172A")
    else:
        bg_col = QColor(15, 23, 42, 232)
        text_col = QColor("#F8FAFC")

    border_col = QColor(accent)
    border_col.setAlpha(210)
    painter.setPen(QPen(border_col, 1.35))
    painter.setBrush(bg_col)
    painter.drawRoundedRect(pill, 8.0, 8.0)

    # Colored function dot on the left
    dot_r = 4.2
    dot_cx = pill.left() + 11.5
    dot_cy = pill.center().y()
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(accent)
    painter.drawEllipse(QPointF(dot_cx, dot_cy), dot_r, dot_r)

    # High-contrast equation text
    painter.setPen(text_col)
    text_rect = QRectF(pill.left() + 21.0, pill.top(), pill.width() - 29.0, pill.height())
    painter.drawText(text_rect, Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, label)
    painter.restore()


class RasterCache:
    def __init__(self, size=BOARD_SIZE):
        self.size = size
        self.static = self._layer()
        self.active = self._layer()
        self.revision = -1
        self.guide: GuideKind = "none"
        self.guide_light = False
        self.camera_backdrop = False
        self.guide_scale = 1.0
        self.show_unit_circle_angles = True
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
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
        return painter

    def update(
        self,
        drawing,
        guide: GuideKind = "none",
        guide_light: bool = False,
        camera_backdrop: bool = False,
        guide_scale: float = 1.0,
        show_unit_circle_angles: bool = True,
    ):
        guide_params_changed = guide != "none" and (
            abs(guide_scale - self.guide_scale) > 1e-4
            or bool(show_unit_circle_angles) != self.show_unit_circle_angles
        )
        if (
            drawing.revision != self.revision
            or guide != self.guide
            or guide_light != self.guide_light
            or camera_backdrop != self.camera_backdrop
            or guide_params_changed
        ):
            self.static.fill(Qt.GlobalColor.transparent)
            self.static_rebuilds += 1
            if guide != "none":
                painter = self._painter(self.static)
                try:
                    draw_guides(
                        painter,
                        guide,
                        guide_light,
                        camera_backdrop,
                        guide_scale=guide_scale,
                        show_unit_circle_angles=show_unit_circle_angles,
                    )
                finally:
                    painter.end()
            self.static_count = 0
            self.revision = drawing.revision
            self.guide = guide
            self.guide_light = guide_light
            self.camera_backdrop = camera_backdrop
            self.guide_scale = guide_scale
            self.show_unit_circle_angles = bool(show_unit_circle_angles)
        if self.static_count < len(drawing.strokes):
            label_rects = layout_label_rects(drawing.strokes)
            painter = self._painter(self.static)
            try:
                for stroke in drawing.strokes[self.static_count:]:
                    if stroke.shape == "text":
                        draw_text_stroke(
                            painter,
                            getattr(stroke, "label", "") or "",
                            stroke.samples[0].point,
                            stroke.samples[-1].point,
                            stroke.color,
                            stroke.width,
                        )
                    elif stroke.shape == "keypoint":
                        draw_keypoint_stroke(
                            painter,
                            stroke.samples[0].point,
                            getattr(stroke, "label", "") or "",
                            stroke.color,
                            light_background=guide_light and not camera_backdrop,
                        )
                    elif stroke.shape is not None:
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
                        draw_graph_label(
                            painter,
                            rect_tuple,
                            lbl,
                            stroke.color,
                            light_background=guide_light and not camera_backdrop,
                        )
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
            painter = self._painter(self.active)
            try:
                if active.pen_type in ("marker", "pen") and active.color != "rainbow":
                    painter.setPen(pen_for(active.color, active.width))
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                    stable = active.stable
                    if start == 0 and len(stable) == 1:
                        painter.drawPoint(QPointF(*stable[0].point))
                    else:
                        path = QPainterPath()
                        for i in range(max(1, start), len(stable)):
                            if i == 1:
                                p0, p1 = stable[0].point, stable[1].point
                                m0 = ((p0[0] + p1[0]) * 0.5, (p0[1] + p1[1]) * 0.5)
                                path.moveTo(QPointF(*p0))
                                path.lineTo(QPointF(*m0))
                            else:
                                p0 = stable[i - 2].point
                                p1 = stable[i - 1].point
                                p2 = stable[i].point
                                m_prev = ((p0[0] + p1[0]) * 0.5, (p0[1] + p1[1]) * 0.5)
                                m_curr = ((p1[0] + p2[0]) * 0.5, (p1[1] + p2[1]) * 0.5)
                                path.moveTo(QPointF(*m_prev))
                                path.quadTo(QPointF(*p1), QPointF(*m_curr))
                        if not path.isEmpty():
                            painter.drawPath(path)
                else:
                    previous = active.stable[start - 1] if start else None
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
            elif active.pen_type in ("marker", "pen") and active.color != "rainbow":
                painter.drawImage(target, self.active)
                stable = active.stable
                tail_pts = [s.point for s in active.tail]
                painter.setPen(pen_for(active.color, active.width))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                if len(stable) >= 2:
                    s_prev2, s_prev1 = stable[-2].point, stable[-1].point
                    m_start = ((s_prev2[0] + s_prev1[0]) * 0.5, (s_prev2[1] + s_prev1[1]) * 0.5)
                    pts = [s_prev1, *tail_pts]
                    path = QPainterPath()
                    path.moveTo(QPointF(*m_start))
                    if len(pts) == 1:
                        path.lineTo(QPointF(*pts[0]))
                    else:
                        for j in range(len(pts) - 1):
                            mid = ((pts[j][0] + pts[j + 1][0]) * 0.5, (pts[j][1] + pts[j + 1][1]) * 0.5)
                            path.quadTo(QPointF(*pts[j]), QPointF(*mid))
                        path.lineTo(QPointF(*pts[-1]))
                    painter.drawPath(path)
                else:
                    pts = [s.point for s in stable] + tail_pts
                    if len(pts) == 1:
                        painter.drawPoint(QPointF(*pts[0]))
                    elif len(pts) >= 2:
                        painter.drawPath(_build_smooth_path(pts))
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
