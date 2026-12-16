from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QFont, QIcon, QPainter, QPainterPath, QPen, QPixmap


def _icon_pen(color: str, width: float = 1.8) -> QPen:
    pen = QPen(QColor(color), width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    return pen


def app_logo_icon(color: str = "#38BDF8", size: int = 22) -> QIcon:
    dpr = 2.0
    pixmap = QPixmap(int(size * dpr), int(size * dpr))
    pixmap.setDevicePixelRatio(dpr)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    try:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        s = size / 24.0
        painter.scale(s, s)
        painter.setPen(_icon_pen(color, 1.9))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        outer = QPainterPath()
        outer.moveTo(12, 3.2)
        outer.lineTo(20.5, 18.8)
        outer.lineTo(3.5, 18.8)
        outer.closeSubpath()
        painter.drawPath(outer)
        painter.drawLine(QPointF(12, 8.6), QPointF(16.2, 16.4))
        painter.drawLine(QPointF(8.0, 16.4), QPointF(16.2, 16.4))
    finally:
        painter.end()
    return QIcon(pixmap)


def tool_icon(
    name: str,
    color: str = "#F1F5F9",
    size: int = 20,
    accent_color: str | None = None,
) -> QIcon:
    dpr = 2.0
    pixmap = QPixmap(int(size * dpr), int(size * dpr))
    pixmap.setDevicePixelRatio(dpr)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    try:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        s = size / 24.0
        painter.scale(s, s)
        painter.setPen(_icon_pen(color, 1.8))
        painter.setBrush(Qt.BrushStyle.NoBrush)

        if name == "pen":
            path = QPainterPath()
            path.moveTo(4.5, 19.5)
            path.lineTo(6.2, 13.8)
            path.lineTo(16.6, 3.4)
            path.lineTo(20.6, 7.4)
            path.lineTo(10.2, 17.8)
            path.closeSubpath()
            painter.drawPath(path)
            painter.drawLine(QPointF(14.3, 5.7), QPointF(18.3, 9.7))
        elif name == "eraser":
            path = QPainterPath()
            path.moveTo(4.2, 15.2)
            path.lineTo(12.8, 5.8)
            path.lineTo(19.6, 11.4)
            path.lineTo(12.2, 19.5)
            path.lineTo(7.4, 19.5)
            path.closeSubpath()
            painter.drawPath(path)
            painter.drawLine(QPointF(8.8, 10.2), QPointF(15.6, 15.8))
            painter.drawLine(QPointF(4.0, 19.5), QPointF(20.0, 19.5))
        elif name == "shape":
            tri = QPainterPath()
            tri.moveTo(12, 4.2)
            tri.lineTo(20, 18.8)
            tri.lineTo(4, 18.8)
            tri.closeSubpath()
            painter.drawPath(tri)
        elif name == "undo":
            arc = QPainterPath()
            arc.moveTo(18.5, 16.5)
            arc.quadTo(15.5, 7.5, 6.0, 11.0)
            painter.drawPath(arc)
            painter.drawLine(QPointF(6.0, 11.0), QPointF(10.0, 7.2))
            painter.drawLine(QPointF(6.0, 11.0), QPointF(9.6, 14.8))
        elif name == "redo":
            arc = QPainterPath()
            arc.moveTo(5.5, 16.5)
            arc.quadTo(8.5, 7.5, 18.0, 11.0)
            painter.drawPath(arc)
            painter.drawLine(QPointF(18.0, 11.0), QPointF(14.0, 7.2))
            painter.drawLine(QPointF(18.0, 11.0), QPointF(14.4, 14.8))
        elif name == "fullscreen":
            for x0, y0, dx, dy in (
                (4.5, 4.5, 4.5, 4.5),
                (19.5, 4.5, -4.5, 4.5),
                (4.5, 19.5, 4.5, -4.5),
                (19.5, 19.5, -4.5, -4.5),
            ):
                painter.drawLine(QPointF(x0, y0), QPointF(x0 + dx, y0))
                painter.drawLine(QPointF(x0, y0), QPointF(x0, y0 + dy))
        elif name == "pointer":
            arrow = QPainterPath()
            arrow.moveTo(6.5, 4.0)
            arrow.lineTo(6.5, 18.5)
            arrow.lineTo(10.5, 14.5)
            arrow.lineTo(14.2, 20.5)
            arrow.lineTo(16.6, 19.1)
            arrow.lineTo(12.9, 13.1)
            arrow.lineTo(18.2, 13.1)
            arrow.closeSubpath()
            painter.drawPath(arrow)
        elif name == "settings":
            painter.drawEllipse(QPointF(12, 12), 3.4, 3.4)
            painter.drawEllipse(QPointF(12, 12), 7.6, 7.6)
            for p1, p2 in (
                ((12, 2.2), (12, 4.4)),
                ((12, 19.6), (12, 21.8)),
                ((2.2, 12), (4.4, 12)),
                ((19.6, 12), (21.8, 12)),
            ):
                painter.drawLine(QPointF(*p1), QPointF(*p2))
        elif name == "wave":
            wave = QPainterPath()
            wave.moveTo(3.0, 13.0)
            wave.cubicTo(6.5, 6.0, 9.5, 6.0, 12.0, 12.0)
            wave.cubicTo(14.5, 18.0, 17.5, 18.0, 21.0, 11.0)
            painter.drawPath(wave)
        elif name == "camera":
            painter.drawRoundedRect(QRectF(3.5, 6.5, 12.5, 11.0), 2.5, 2.5)
            lens = QPainterPath()
            lens.moveTo(16.2, 10.0)
            lens.lineTo(20.8, 7.5)
            lens.lineTo(20.8, 16.5)
            lens.lineTo(16.2, 14.0)
            lens.closeSubpath()
            painter.drawPath(lens)
        elif name == "clear":
            painter.drawRoundedRect(QRectF(4.0, 5.5, 16.0, 13.0), 2.5, 2.5)
            painter.drawLine(QPointF(9.0, 9.5), QPointF(15.0, 14.5))
            painter.drawLine(QPointF(15.0, 9.5), QPointF(9.0, 14.5))
        elif name == "spark":
            spark = QPainterPath()
            spark.moveTo(12, 3.5)
            spark.lineTo(14.2, 9.8)
            spark.lineTo(20.5, 12)
            spark.lineTo(14.2, 14.2)
            spark.lineTo(12, 20.5)
            spark.lineTo(9.8, 14.2)
            spark.lineTo(3.5, 12)
            spark.lineTo(9.8, 9.8)
            spark.closeSubpath()
            painter.drawPath(spark)
        elif name == "image":
            painter.drawRoundedRect(QRectF(3.5, 4.5, 17.0, 15.0), 2.8, 2.8)
            painter.drawEllipse(QPointF(8.6, 9.2), 1.6, 1.6)
            mtn = QPainterPath()
            mtn.moveTo(4.6, 17.8)
            mtn.lineTo(9.8, 12.6)
            mtn.lineTo(13.2, 15.8)
            mtn.lineTo(16.0, 13.0)
            mtn.lineTo(19.6, 17.8)
            painter.drawPath(mtn)
        elif name == "save":
            painter.drawLine(QPointF(12.0, 4.2), QPointF(12.0, 15.0))
            painter.drawLine(QPointF(8.0, 11.4), QPointF(12.0, 15.4))
            painter.drawLine(QPointF(16.0, 11.4), QPointF(12.0, 15.4))
            tray = QPainterPath()
            tray.moveTo(4.5, 16.0)
            tray.lineTo(4.5, 19.2)
            tray.lineTo(19.5, 19.2)
            tray.lineTo(19.5, 16.0)
            painter.drawPath(tray)
        elif name == "trash":
            painter.drawLine(QPointF(4.5, 6.8), QPointF(19.5, 6.8))
            painter.drawRoundedRect(QRectF(9.2, 3.8, 5.6, 3.0), 1.0, 1.0)
            body = QPainterPath()
            body.moveTo(6.5, 6.8)
            body.lineTo(7.4, 19.6)
            body.lineTo(16.6, 19.6)
            body.lineTo(17.5, 6.8)
            painter.drawPath(body)
            painter.drawLine(QPointF(10.2, 10.4), QPointF(10.2, 16.4))
            painter.drawLine(QPointF(13.8, 10.4), QPointF(13.8, 16.4))
        elif name == "fx":
            font = QFont("Segoe UI", 11)
            font.setBold(True)
            font.setItalic(True)
            painter.setFont(font)
            painter.setPen(QColor(color))
            painter.drawText(QRectF(0.0, 0.0, 24.0, 24.0), Qt.AlignmentFlag.AlignCenter, "f(x)")
        elif name == "more":
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(color))
            for cx in (6.2, 12.0, 17.8):
                painter.drawEllipse(QPointF(cx, 12.0), 1.8, 1.8)
        elif name in ("dot_thin", "dot_mid", "dot_thick"):
            r = {"dot_thin": 3.0, "dot_mid": 5.5, "dot_thick": 8.0}[name]
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(color))
            painter.drawEllipse(QPointF(12.0, 12.0), r, r)
        elif name.startswith("dot_px_"):
            px_val = float(name.split("_")[-1])
            r = max(2.2, min(9.5, 1.5 + px_val * 0.34))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(color))
            painter.drawEllipse(QPointF(12.0, 12.0), r, r)
        elif name == "board_env":
            painter.drawRoundedRect(QRectF(3.5, 4.5, 17.0, 12.5), 2.2, 2.2)
            painter.drawLine(QPointF(8.5, 20.0), QPointF(15.5, 20.0))
            painter.drawLine(QPointF(12.0, 17.0), QPointF(12.0, 20.0))
        elif name == "guide":
            painter.drawLine(QPointF(4.0, 12.0), QPointF(20.0, 12.0))
            painter.drawLine(QPointF(12.0, 4.0), QPointF(12.0, 20.0))
            painter.drawLine(QPointF(17.5, 9.8), QPointF(20.0, 12.0))
            painter.drawLine(QPointF(17.5, 14.2), QPointF(20.0, 12.0))
            painter.drawLine(QPointF(9.8, 6.5), QPointF(12.0, 4.0))
            painter.drawLine(QPointF(14.2, 6.5), QPointF(12.0, 4.0))
        elif name == "collapse":
            painter.drawLine(QPointF(6.5, 9.5), QPointF(12.0, 15.0))
            painter.drawLine(QPointF(17.5, 9.5), QPointF(12.0, 15.0))
        elif name == "nib_marker":
            painter.drawRoundedRect(QRectF(8.5, 10.5, 7.0, 9.5), 1.2, 1.2)
            tip = QPainterPath()
            tip.moveTo(9.2, 10.5)
            tip.lineTo(12.0, 4.2)
            tip.lineTo(14.8, 10.5)
            painter.drawPath(tip)
        elif name == "nib_fountain":
            nib = QPainterPath()
            nib.moveTo(12.0, 4.0)
            nib.lineTo(16.8, 12.2)
            nib.lineTo(14.2, 19.5)
            nib.lineTo(9.8, 19.5)
            nib.lineTo(7.2, 12.2)
            nib.closeSubpath()
            painter.drawPath(nib)
            painter.drawLine(QPointF(12.0, 4.5), QPointF(12.0, 12.0))
            painter.drawEllipse(QPointF(12.0, 13.0), 1.3, 1.3)
        elif name == "nib_highlighter":
            painter.drawRoundedRect(QRectF(8.0, 11.0, 8.0, 8.8), 1.2, 1.2)
            chisel = QPainterPath()
            chisel.moveTo(9.2, 11.0)
            chisel.lineTo(9.2, 6.5)
            chisel.lineTo(14.8, 4.5)
            chisel.lineTo(14.8, 11.0)
            painter.drawPath(chisel)
        elif name == "shape_line":
            painter.drawLine(QPointF(5.0, 19.0), QPointF(19.0, 5.0))
        elif name == "shape_dashed":
            pen = _icon_pen(color, 1.8)
            pen.setStyle(Qt.PenStyle.DashLine)
            painter.setPen(pen)
            painter.drawLine(QPointF(5.0, 19.0), QPointF(19.0, 5.0))
        elif name == "shape_arrow":
            painter.drawLine(QPointF(5.0, 19.0), QPointF(18.5, 5.5))
            painter.drawLine(QPointF(11.5, 5.5), QPointF(18.5, 5.5))
            painter.drawLine(QPointF(18.5, 12.5), QPointF(18.5, 5.5))
        elif name == "shape_rect":
            painter.drawRoundedRect(QRectF(4.5, 6.0, 15.0, 12.0), 1.5, 1.5)
        elif name == "shape_ellipse":
            painter.drawEllipse(QRectF(4.5, 5.5, 15.0, 13.0))
        elif name == "camera_video":
            # Crisp video camera icon for Start/Stop Camera pill
            painter.drawRoundedRect(QRectF(3.5, 6.5, 12.0, 11.0), 2.2, 2.2)
            lens = QPainterPath()
            lens.moveTo(15.8, 10.2)
            lens.lineTo(20.5, 7.2)
            lens.lineTo(20.5, 16.8)
            lens.lineTo(15.8, 13.8)
            lens.closeSubpath()
            painter.drawPath(lens)
        elif name == "text":
            # Bold 'T' text tool icon
            painter.drawLine(QPointF(5.5, 6.5), QPointF(18.5, 6.5))
            painter.drawLine(QPointF(12.0, 6.5), QPointF(12.0, 18.5))
            painter.drawLine(QPointF(9.0, 18.5), QPointF(15.0, 18.5))
        elif name == "hand_on":
            # Open hand / active air control icon
            painter.drawLine(QPointF(12, 19), QPointF(12, 6))
            painter.drawLine(QPointF(9, 18), QPointF(9, 8))
            painter.drawLine(QPointF(15, 18), QPointF(15, 8))
            painter.drawLine(QPointF(18, 17), QPointF(18, 11))
            painter.drawLine(QPointF(6.5, 14), QPointF(9, 18))
            painter.drawRoundedRect(QRectF(8.5, 15.5, 9.5, 5.5), 2.5, 2.5)
        elif name == "hand_off":
            # Hand with diagonal slash (air control paused)
            painter.drawLine(QPointF(12, 18), QPointF(12, 7))
            painter.drawLine(QPointF(9, 17), QPointF(9, 9))
            painter.drawLine(QPointF(15, 17), QPointF(15, 9))
            painter.drawRoundedRect(QRectF(8.5, 15, 7.5, 5), 2.2, 2.2)
            slash_pen = QPen(QColor("#f59e0b"), 2.1, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
            painter.setPen(slash_pen)
            painter.drawLine(QPointF(4.5, 19.5), QPointF(19.5, 4.5))
        elif name == "eraser_area":
            # Dashed circle erasing part of a line
            painter.drawLine(QPointF(4, 17), QPointF(9, 14))
            painter.drawLine(QPointF(16, 10), QPointF(20, 7))
            dp = QPen(QColor(color), 1.6, Qt.PenStyle.DashLine)
            painter.setPen(dp)
            painter.drawEllipse(QPointF(12.5, 12.0), 4.5, 4.5)
        elif name == "eraser_stroke":
            # Whole stroke with X mark
            painter.drawLine(QPointF(4, 17), QPointF(14, 7))
            painter.drawLine(QPointF(15, 14), QPointF(20, 19))
            painter.drawLine(QPointF(20, 14), QPointF(15, 19))
        elif name == "shape_triangle":
            tri = QPainterPath()
            tri.moveTo(12.0, 4.5)
            tri.lineTo(19.5, 18.8)
            tri.lineTo(4.5, 18.8)
            tri.closeSubpath()
            painter.drawPath(tri)
        elif name == "select":
            # Crisp pointer arrow + subtle selection corner bracket
            arrow = QPainterPath()
            arrow.moveTo(5.5, 4.2)
            arrow.lineTo(5.5, 17.8)
            arrow.lineTo(9.4, 14.2)
            arrow.lineTo(12.4, 19.6)
            arrow.lineTo(14.5, 18.5)
            arrow.lineTo(11.6, 13.1)
            arrow.lineTo(16.6, 13.1)
            arrow.closeSubpath()
            painter.drawPath(arrow)
            dash_pen = QPen(QColor(color), 1.4, Qt.PenStyle.DashLine)
            painter.setPen(dash_pen)
            painter.drawLine(QPointF(16.0, 5.0), QPointF(19.8, 5.0))
            painter.drawLine(QPointF(19.8, 5.0), QPointF(19.8, 9.0))
        elif name == "laser":
            # Glowing laser pointer beam & starburst tip
            beam_pen = QPen(QColor(color), 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
            painter.setPen(beam_pen)
            painter.drawLine(QPointF(4.8, 19.2), QPointF(14.6, 9.4))
            # Starburst rays around tip
            painter.drawLine(QPointF(16.2, 4.0), QPointF(16.2, 6.2))
            painter.drawLine(QPointF(20.0, 7.8), QPointF(17.8, 7.8))
            painter.drawLine(QPointF(19.0, 5.0), QPointF(17.5, 6.5))
            painter.drawLine(QPointF(19.0, 10.6), QPointF(17.5, 9.1))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#ef4444"))
            painter.drawEllipse(QPointF(16.2, 7.8), 2.4, 2.4)
        elif name == "symmetry":
            # Vertical mirror axis + twin butterfly wings
            axis_pen = QPen(QColor(color), 1.4, Qt.PenStyle.DashLine)
            painter.setPen(axis_pen)
            painter.drawLine(QPointF(12.0, 3.5), QPointF(12.0, 20.5))
            wing_pen = QPen(QColor(color), 1.8, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
            painter.setPen(wing_pen)
            left = QPainterPath()
            left.moveTo(9.5, 6.0)
            left.lineTo(4.2, 12.0)
            left.lineTo(9.5, 18.0)
            left.closeSubpath()
            painter.drawPath(left)
            right = QPainterPath()
            right.moveTo(14.5, 6.0)
            right.lineTo(19.8, 12.0)
            right.lineTo(14.5, 18.0)
            right.closeSubpath()
            painter.drawPath(right)
        elif name in ("mic_on", "mic_off"):
            base_col = QColor(color)
            if name == "mic_off" and base_col.alpha() == 255:
                base_col.setAlphaF(0.68)
            mic_pen = QPen(base_col, 1.85, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
            painter.setPen(mic_pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            # Capsule microphone head
            painter.drawRoundedRect(QRectF(9.0, 3.2, 6.0, 10.6), 3.0, 3.0)
            # U-shaped cradle arc
            cradle = QPainterPath()
            cradle.moveTo(6.2, 10.6)
            cradle.arcTo(QRectF(6.2, 4.8, 11.6, 11.6), 180.0, 180.0)
            painter.drawPath(cradle)
            # Vertical stem & base line
            painter.drawLine(QPointF(12.0, 16.4), QPointF(12.0, 20.0))
            painter.drawLine(QPointF(8.4, 20.0), QPointF(15.6, 20.0))
            if name == "mic_off":
                slash_col = accent_color or "#EF4444"
                slash_pen = QPen(QColor(slash_col), 2.1, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
                painter.setPen(slash_pen)
                painter.drawLine(QPointF(4.6, 19.4), QPointF(19.4, 4.6))
        elif name == "record":
            # Apple macOS/iPadOS style screen-recording icon: thin outer ring + solid red dot
            ring_pen = QPen(QColor(color), 2.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
            painter.setPen(ring_pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(QPointF(12.0, 13.2), 8.2, 8.2)
            dot_col = accent_color or "#ef4444"
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(dot_col))
            painter.drawEllipse(QPointF(12.0, 13.2), 4.4, 4.4)
    finally:
        painter.end()
    return QIcon(pixmap)
