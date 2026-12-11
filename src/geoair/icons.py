from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import QColor, QIcon, QPainter, QPainterPath, QPen, QPixmap


def _icon_pen(color: str, width: float = 1.8) -> QPen:
    pen = QPen(QColor(color), width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    return pen


def app_logo_icon(color: str = "#38BDF8", size: int = 22) -> QIcon:
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    try:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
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


def tool_icon(name: str, color: str = "#F1F5F9", size: int = 20) -> QIcon:
    pixmap = QPixmap(size, size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    try:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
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
        elif name == "adjustments":
            for y, knob in ((5, 9), (12, 16), (19, 11)):
                painter.drawLine(QPointF(3, y), QPointF(knob - 2, y))
                painter.drawLine(QPointF(knob + 2, y), QPointF(21, y))
                painter.drawLine(QPointF(knob, y - 2.5), QPointF(knob, y + 2.5))
        elif name == "image":
            painter.drawRoundedRect(QRectF(3, 4, 18, 16), 1.5, 1.5)
            painter.drawEllipse(QPointF(8, 9), 1.2, 1.2)
            peaks = QPainterPath(QPointF(3.5, 17))
            peaks.lineTo(10, 12)
            peaks.lineTo(14, 15)
            peaks.lineTo(17, 12.5)
            peaks.lineTo(20.5, 16)
            painter.drawPath(peaks)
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
    finally:
        painter.end()
    return QIcon(pixmap)
