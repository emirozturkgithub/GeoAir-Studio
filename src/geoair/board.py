from time import perf_counter_ns
from typing import Literal

import numpy as np
from PySide6.QtCore import QPointF, QRectF, QSize, Qt
from PySide6.QtGui import QColor, QFont, QImage, QPainter, QPen, QPointingDevice
from PySide6.QtWidgets import QWidget

from .config import BOARD_SIZE, Point
from .geometry import Fit
from .raster import GuideKind, RasterCache, draw_cursor, draw_debug_cursors
from .toolbar import draw_toolbar

BoardMode = Literal[
    "camera",
    "lightboard",
    "chalkboard_green",
    "chalkboard_dark",
    "chroma_green",
    "chroma_blue",
]
BOARD_MODES: tuple[BoardMode, ...] = (
    "camera",
    "lightboard",
    "chalkboard_green",
    "chalkboard_dark",
    "chroma_green",
    "chroma_blue",
)
BOARD_MODE_LABELS: dict[BoardMode, str] = {
    "camera": "Canlı Kamera",
    "lightboard": "Lightboard",
    "chalkboard_green": "Yeşil Tahta",
    "chalkboard_dark": "Koyu Tahta",
    "chroma_green": "Yeşil Perde",
    "chroma_blue": "Mavi Perde",
}

HAND_EDGES = (
    (0, 1), (1, 2), (2, 3), (3, 4), (0, 5), (5, 6), (6, 7), (7, 8),
    (5, 9), (9, 10), (10, 11), (11, 12), (9, 13), (13, 14), (14, 15),
    (15, 16), (13, 17), (17, 18), (18, 19), (19, 20), (17, 0),
)

_LIGHTBOARD_LUT = np.clip((np.arange(256, dtype=np.float32) - 128.0) * 1.18 + 72.0, 0, 255).astype(np.uint8)


def _normalize_bgr(pixels: np.ndarray) -> np.ndarray | None:
    if not hasattr(pixels, "ndim"):
        return None
    if pixels.ndim == 2:
        pixels = np.repeat(pixels[:, :, None], 3, axis=2)
    elif pixels.ndim == 3 and pixels.shape[2] == 4:
        pixels = pixels[:, :, :3]
    elif pixels.ndim != 3 or pixels.shape[2] != 3:
        return None
    if pixels.dtype != np.uint8 or not pixels.flags["C_CONTIGUOUS"]:
        pixels = np.ascontiguousarray(pixels, dtype=np.uint8)
    height, width = pixels.shape[:2]
    if width <= 0 or height <= 0:
        return None
    return pixels


def apply_lightboard(bgr: np.ndarray) -> np.ndarray:
    try:
        import cv2
        return cv2.LUT(bgr, _LIGHTBOARD_LUT)
    except ImportError:
        return _LIGHTBOARD_LUT[bgr]


def _chalkboard_backdrop(height: int, width: int, cache: dict | None = None) -> np.ndarray:
    key = (height, width)
    if cache is not None and key in cache:
        return cache[key]
    rng = np.random.default_rng(42)
    grain = rng.integers(-5, 6, (height, width, 1), dtype=np.int16)
    base = np.array([34, 43, 22], dtype=np.int16).reshape(1, 1, 3)  # #162B22 in BGR
    backdrop = np.clip(base + grain, 0, 255).astype(np.uint8)
    if cache is not None:
        cache.clear()
        cache[key] = backdrop
    return backdrop


class _ChromaBuffers:
    def __init__(self, height: int, width: int):
        shape = (height, width)
        self.hsv = np.empty((*shape, 3), np.uint8)
        self.channels = tuple(np.empty(shape, np.uint8) for _ in range(3))
        self.mask = np.empty(shape, np.uint8)


def apply_chroma_key(
    bgr: np.ndarray,
    key: Literal["green", "blue"] = "green",
    hand_landmarks=None,
    backdrop_cache: dict | None = None,
    *, buffers: _ChromaBuffers | None = None,
) -> np.ndarray:
    import cv2

    height, width = bgr.shape[:2]
    backdrop = _chalkboard_backdrop(height, width, backdrop_cache)
    if buffers is None:
        buffers = _ChromaBuffers(height, width)
    hsv, mask = buffers.hsv, buffers.mask
    cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV, dst=hsv)
    blue, green, red = cv2.split(bgr, buffers.channels)
    if key == "green":
        dominant, other = green, blue
        low, high = 35, 90
    else:
        dominant, other = blue, green
        low, high = 95, 135

    # Saturating subtraction is sufficient for the two positive dominance cuts.
    cv2.max(other, red, dst=other)
    cv2.subtract(dominant, other, dst=dominant)
    cv2.inRange(hsv, (low, 45, 35), (high, 255, 255), dst=mask)
    cv2.threshold(dominant, 11, 255, cv2.THRESH_BINARY, dst=other)

    # Protect the hand & fingertips region from spill / edge erosion
    if hand_landmarks and len(hand_landmarks) == 21:
        xs = [pt[0] * width for pt in hand_landmarks]
        ys = [pt[1] * height for pt in hand_landmarks]
        pad = max(18.0, 0.05 * max(width, height))
        x0 = max(0, int(min(xs) - pad))
        x1 = min(width, int(max(xs) + pad) + 1)
        y0 = max(0, int(min(ys) - pad))
        y1 = min(height, int(max(ys) + pad) + 1)
        if x1 > x0 and y1 > y0:
            roi = np.s_[y0:y1, x0:x1]
            cv2.inRange(hsv[roi], (low, 100, 35), (high, 255, 255), dst=mask[roi])
            cv2.threshold(dominant[roi], 35, 255, cv2.THRESH_BINARY, dst=other[roi])

    cv2.bitwise_and(mask, other, dst=mask)
    feathered = cv2.GaussianBlur(mask, (5, 5), 0, dst=red)
    # Fully keyed and fully opaque pixels need a copy only. Keep floating-point
    # blending at feathered edges to preserve the original rounding.
    result = bgr.copy()
    cv2.copyTo(backdrop, feathered, result)
    cv2.inRange(feathered, 1, 254, dst=mask)
    coords = cv2.findNonZero(mask)
    if coords is not None:
        x, y = coords[:, 0, 0], coords[:, 0, 1]
        alpha = feathered[y, x, None].astype(np.float32) * (1.0 / 255.0)
        result[y, x] = bgr[y, x] * (1.0 - alpha) + backdrop[y, x] * alpha
    return result


class Board(QWidget):
    def __init__(self, drawing, telemetry, toolbar=None, on_toolbar_click=None, on_pointer_event=None,
                 on_image_drop=None):
        super().__init__()
        self.drawing = drawing
        self.telemetry = telemetry
        self.toolbar = toolbar
        self.on_toolbar_click = on_toolbar_click
        self.on_pointer_event = on_pointer_event
        self.on_image_drop = on_image_drop
        self.setAcceptDrops(on_image_drop is not None)
        self.cache = RasterCache()
        self._reference = QImage()
        self._scaled_reference = QImage()
        self.frame = self.image = self.observation = self.cursor = None
        self.raw_cursor: Point | None = None
        self._raw_pixels = None
        self._pixels = None
        self._backdrop_cache: dict = {}
        self._chroma_buffers: _ChromaBuffers | None = None
        self.mirror = True
        self.show_landmarks = False
        self.show_debug_cursors = False
        self.drawing_active = False
        self.pinch_closeness: float = 0.0
        self.camera_status_pill: str | None = None
        self.camera_pill_active: bool = False
        self.board_mode: BoardMode = "camera"
        self.desktop_palette = False
        self.board_opacity: float = 0.75
        self.guide: GuideKind = "none"
        self.roi_rect: tuple[float, float, float, float] | None = None
        self.roi_mode: bool = False
        self._pointer_down: bool = False
        self._pointer_is_eraser: bool = False
        self._mouse_captured_by_ui: bool = False
        self.setMinimumSize(300, 200)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)

    def set_reference_image(self, image: QImage):
        self._reference = image
        self._scaled_reference = QImage()
        self.update()

    def set_board_mode(self, mode: BoardMode):
        if mode in BOARD_MODES and mode != self.board_mode:
            self.board_mode = mode
            self._rebuild_display_image()
            self.update()

    def set_guide(self, guide: GuideKind):
        if guide != self.guide:
            self.guide = guide
            self.update()

    def set_board_opacity(self, opacity: float):
        self.board_opacity = max(0.65, min(0.85, opacity))
        self.update()

    def set_frame(self, frame):
        if frame is None:
            self.image = self.frame = self._raw_pixels = self._pixels = None
            if self.toolbar is not None:
                self.toolbar.set_bounds(Fit(0.0, 0.0, float(BOARD_SIZE[0]), float(BOARD_SIZE[1])))
            return
        pixels = _normalize_bgr(frame.pixels)
        if pixels is None:
            return
        self._raw_pixels = pixels
        self.frame = frame
        self._rebuild_display_image()
        if self.toolbar is not None:
            self.toolbar.set_bounds(Fit(0.0, 0.0, float(BOARD_SIZE[0]), float(BOARD_SIZE[1])))

    def _rebuild_display_image(self):
        if self._raw_pixels is None:
            self.image = self._pixels = None
            return
        pixels = self._raw_pixels
        if self.board_mode == "lightboard":
            pixels = apply_lightboard(pixels)
        elif self.board_mode in ("chroma_green", "chroma_blue"):
            key = "green" if self.board_mode == "chroma_green" else "blue"
            landmarks = self.observation.landmarks if self.observation and self.observation.detected else None
            if self._chroma_buffers is None or self._chroma_buffers.mask.shape != pixels.shape[:2]:
                self._chroma_buffers = _ChromaBuffers(*pixels.shape[:2])
            pixels = apply_chroma_key(pixels, key, landmarks, self._backdrop_cache, buffers=self._chroma_buffers)
        if not pixels.flags["C_CONTIGUOUS"]:
            pixels = np.ascontiguousarray(pixels, dtype=np.uint8)
        height, width = pixels.shape[:2]
        self._pixels = pixels
        self.image = QImage(pixels.data, width, height, pixels.strides[0], QImage.Format.Format_BGR888)

    def paintEvent(self, event):
        light_bg = (
            self.board_mode == "camera"
            and self.image is None
            and self.toolbar is not None
            and self.toolbar.theme == "nordic"
        )
        camera_backdrop = self.board_mode == "camera" and self.image is not None
        desktop_canvas = self.desktop_palette and self.board_mode == "camera" and self.image is None
        canvas_color = "#f8f5ec" if light_bg else "#202124"
        self.cache.update(
            self.drawing,
            subtle_guides=desktop_canvas and self._reference.isNull(),
            guide=self.guide,
            guide_light=light_bg,
            camera_backdrop=camera_backdrop,
        )
        painter = QPainter(self)
        try:
            painter.fillRect(self.rect(), QColor(canvas_color if desktop_canvas else "#09090b"))
            window = Fit.inside(BOARD_SIZE, (max(1, self.width()), max(1, self.height())))
            painter.translate(window.x, window.y)
            painter.scale(window.width / BOARD_SIZE[0], window.height / BOARD_SIZE[1])
            painter.setClipRect(QRectF(0, 0, *BOARD_SIZE))

            if desktop_canvas:
                board_bg = QColor(canvas_color)
            elif self.board_mode == "chalkboard_green":
                board_bg = QColor("#162B22")
            elif self.board_mode == "chalkboard_dark":
                board_bg = QColor("#141416")
            elif light_bg:
                board_bg = QColor("#E2E8F0")
            else:
                board_bg = QColor("#111113")
            painter.fillRect(QRectF(0, 0, *BOARD_SIZE), board_bg)

            if self.image is not None and self.image.width() > 0 and self.image.height() > 0:
                self._paint_camera(painter)

            if self.board_mode == "chalkboard_green" and self.image is not None:
                painter.fillRect(QRectF(0, 0, *BOARD_SIZE), QColor(22, 43, 34, round(255 * self.board_opacity)))
            elif self.board_mode == "chalkboard_dark" and self.image is not None:
                painter.fillRect(QRectF(0, 0, *BOARD_SIZE), QColor(20, 20, 22, round(255 * self.board_opacity)))

            if not self._reference.isNull():
                self._paint_reference(painter, window)

            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            self.cache.draw(painter, self.drawing)
            if self.toolbar is not None:
                draw_toolbar(painter, self.toolbar, self.drawing)
            self._paint_indicators(painter)
        finally:
            painter.end()
        self.telemetry.rendered(perf_counter_ns())

    def _paint_reference(self, painter, window: Fit):
        # Cache at screen resolution so camera updates only blit the image.
        ratio = self.devicePixelRatioF()
        fit = Fit.inside(self._reference.size().toTuple(), (window.width, window.height))
        size = QSize(max(1, round(fit.width * ratio)), max(1, round(fit.height * ratio)))
        if self._scaled_reference.size() != size or self._scaled_reference.devicePixelRatio() != ratio:
            self._scaled_reference = self._reference.scaled(
                size, Qt.AspectRatioMode.IgnoreAspectRatio, Qt.TransformationMode.SmoothTransformation
            )
            self._scaled_reference.setDevicePixelRatio(ratio)
        painter.save()
        painter.resetTransform()
        painter.drawImage(QPointF(window.x + fit.x, window.y + fit.y), self._scaled_reference)
        painter.restore()

    def _paint_camera(self, painter):
        fit = Fit.cover((self.image.width(), self.image.height()), BOARD_SIZE)
        painter.save()
        if self.mirror:
            painter.translate(BOARD_SIZE[0], 0)
            painter.scale(-1, 1)
        painter.drawImage(QRectF(fit.x, fit.y, fit.width, fit.height), self.image)
        painter.restore()

    def _paint_indicators(self, painter):
        observation = self.observation
        if self.show_landmarks and observation and observation.detected:
            fit = Fit.cover(observation.frame_size, BOARD_SIZE)
            points = [QPointF(*fit.project(point, self.mirror)) for point in observation.landmarks]
            painter.setPen(QPen(QColor("#47dfcb"), 2))
            for a, b in HAND_EDGES:
                painter.drawLine(points[a], points[b])
            painter.setBrush(QColor("#47dfcb"))
            for point in points:
                painter.drawEllipse(point, 2, 2)
        if self.roi_mode and self.roi_rect is None:
            painter.save()
            hint_rect = QRectF((BOARD_SIZE[0] - 250.0) / 2, 16.0, 250.0, 30.0)
            painter.setPen(QPen(QColor("#38bdf8"), 1.4))
            painter.setBrush(QColor(12, 12, 14, 224))
            painter.drawRoundedRect(hint_rect, 15, 15)
            font = QFont("Segoe UI", 9)
            font.setBold(True)
            painter.setFont(font)
            painter.setPen(QColor("#fafafa"))
            painter.drawText(hint_rect, Qt.AlignmentFlag.AlignCenter, "El yazısı denklemi seç")
            painter.restore()
        if self.roi_rect is not None:
            rx0, ry0, rx1, ry1 = self.roi_rect
            rect = QRectF(QPointF(rx0, ry0), QPointF(rx1, ry1)).normalized()
            painter.save()
            pen = QPen(QColor("#38bdf8"), 2.0)
            pen.setStyle(Qt.PenStyle.DashLine)
            painter.setPen(pen)
            painter.setBrush(QColor(56, 189, 248, 32))
            painter.drawRoundedRect(rect, 6, 6)
            badge_w, badge_h = 166.0, 24.0
            badge_x = max(8.0, min(BOARD_SIZE[0] - badge_w - 8.0, rect.left()))
            badge_y = rect.top() - badge_h - 6.0 if rect.top() >= badge_h + 12.0 else rect.top() + 6.0
            badge_rect = QRectF(badge_x, badge_y, badge_w, badge_h)
            painter.setPen(QPen(QColor("#38bdf8"), 1.2))
            painter.setBrush(QColor(12, 12, 14, 226))
            painter.drawRoundedRect(badge_rect, 6, 6)
            font = QFont("Segoe UI", 9)
            font.setBold(True)
            painter.setFont(font)
            painter.setPen(QColor("#fafafa"))
            painter.drawText(badge_rect, Qt.AlignmentFlag.AlignCenter, "El yazısı denklemi seç")
            painter.restore()
        if self.cursor is not None:
            draw_cursor(
                painter,
                self.cursor,
                self.drawing,
                self.drawing_active,
                self.toolbar.current_theme if self.toolbar is not None else None,
                self.toolbar.dwell_progress if self.toolbar is not None else 0.0,
                pinch_closeness=self.pinch_closeness,
            )
            if self.show_debug_cursors and self.raw_cursor is not None:
                draw_debug_cursors(painter, self.raw_cursor, self.cursor)
        if self.camera_status_pill:
            area = self.toolbar.area if self.toolbar is not None else Fit(0, 0, *BOARD_SIZE)
            pill_w, pill_h = 132.0, 30.0
            px = area.x + area.width - pill_w - 14.0
            py = area.y + 14.0
            painter.save()
            painter.setPen(QPen(QColor(255, 255, 255, 28), 1.0))
            painter.setBrush(QColor(14, 14, 16, 224))
            painter.drawRoundedRect(QRectF(px, py, pill_w, pill_h), 15, 15)
            dot_color = QColor("#22c55e") if self.camera_pill_active else QColor("#94a3b8")
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(dot_color)
            painter.drawEllipse(QPointF(px + 15, py + pill_h / 2), 4.0, 4.0)
            font = QFont("Segoe UI", 9)
            font.setBold(True)
            painter.setFont(font)
            painter.setPen(QColor("#F8FAFC"))
            painter.drawText(
                QRectF(px + 24, py, pill_w - 30, pill_h),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                self.camera_status_pill,
            )
            painter.restore()

    def _board_point(self, widget_pos) -> tuple[float, float] | None:
        window = Fit.inside(BOARD_SIZE, (max(1, self.width()), max(1, self.height())))
        if window.width <= 0 or window.height <= 0:
            return None
        nx, ny = window.unproject((widget_pos.x(), widget_pos.y()))
        px, py = nx * BOARD_SIZE[0], ny * BOARD_SIZE[1]
        return (
            max(0.0, min(float(BOARD_SIZE[0]), px)),
            max(0.0, min(float(BOARD_SIZE[1]), py)),
        )

    def _consume_toolbar(self, board_point: tuple[float, float]) -> bool:
        if self.toolbar is None:
            return False
        if self.on_toolbar_click is not None and self.on_toolbar_click(board_point):
            return True
        return self.toolbar.contains_panel(board_point)

    def _begin_pointer(self, board_point: tuple[float, float], is_eraser: bool, event) -> bool:
        if self._consume_toolbar(board_point):
            self._mouse_captured_by_ui = True
            event.accept()
            return True
        if self.on_pointer_event is not None:
            self._pointer_down = True
            self._pointer_is_eraser = is_eraser
            self.on_pointer_event("begin", board_point, is_eraser, perf_counter_ns())
            event.accept()
            return True
        return False

    def _move_pointer(self, board_point: tuple[float, float], is_eraser: bool, event) -> bool:
        if self._mouse_captured_by_ui:
            event.accept()
            return True
        if self._pointer_down and self.on_pointer_event is not None:
            self.on_pointer_event("point", board_point, is_eraser or self._pointer_is_eraser, perf_counter_ns())
            event.accept()
            return True
        return False

    def _end_pointer(self, board_point: tuple[float, float], is_eraser: bool, event) -> bool:
        if self._mouse_captured_by_ui:
            self._mouse_captured_by_ui = False
            event.accept()
            return True
        if self._pointer_down and self.on_pointer_event is not None:
            self._pointer_down = False
            eraser_flag = is_eraser or self._pointer_is_eraser
            self._pointer_is_eraser = False
            self.on_pointer_event("end", board_point, eraser_flag, perf_counter_ns())
            event.accept()
            return True
        return False

    @staticmethod
    def _dropped_path(event):
        urls = event.mimeData().urls()
        if len(urls) == 1 and urls[0].isLocalFile() and not urls[0].host():
            return urls[0].toLocalFile()
        return None

    def dragEnterEvent(self, event):
        if self._dropped_path(event) and event.possibleActions() & Qt.DropAction.CopyAction:
            event.setDropAction(Qt.DropAction.CopyAction)
            event.accept()
        else:
            event.ignore()

    def dropEvent(self, event):
        path = self._dropped_path(event)
        if (path and self.on_image_drop and event.possibleActions() & Qt.DropAction.CopyAction
                and self.on_image_drop(path)):
            event.setDropAction(Qt.DropAction.CopyAction)
            event.accept()
        else:
            event.ignore()

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            bp = self._board_point(event.position())
            if bp is not None and self._begin_pointer(bp, False, event):
                return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if event.buttons() & Qt.MouseButton.LeftButton:
            bp = self._board_point(event.position())
            if bp is not None and self._move_pointer(bp, False, event):
                return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            bp = self._board_point(event.position())
            if bp is not None and self._end_pointer(bp, False, event):
                return
        super().mouseReleaseEvent(event)

    def tabletEvent(self, event):
        bp = self._board_point(event.position())
        if bp is None:
            return
        is_eraser = event.pointerType() == QPointingDevice.PointerType.Eraser
        t = event.type()
        if t == event.Type.TabletPress:
            self._begin_pointer(bp, is_eraser, event)
        elif t == event.Type.TabletMove:
            self._move_pointer(bp, is_eraser, event)
        elif t == event.Type.TabletRelease:
            self._end_pointer(bp, is_eraser, event)
