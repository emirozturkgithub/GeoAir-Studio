from time import perf_counter_ns
from typing import Literal

import numpy as np
from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import QColor, QFont, QFontMetricsF, QImage, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QPointingDevice
from PySide6.QtWidgets import QWidget

from .config import BOARD_SIZE, Point
from .geometry import Fit
from .measurements import compute_shape_measurements
from .raster import GuideKind, RasterCache, draw_cursor, draw_debug_cursors, draw_guides, draw_samples, pen_for
from .toolbar import draw_toolbar

BoardMode = Literal[
    "pip_board",
    "camera",
    "lightboard",
    "chalkboard_green",
    "chalkboard_dark",
    "chroma_green",
    "chroma_blue",
]
BOARD_MODES: tuple[BoardMode, ...] = (
    "pip_board",
    "camera",
    "lightboard",
    "chalkboard_green",
    "chalkboard_dark",
    "chroma_green",
    "chroma_blue",
)
BOARD_MODE_LABELS: dict[BoardMode, str] = {
    "pip_board": "Sanal Tahta",
    "camera": "Canlı Kamera",
    "lightboard": "Lightboard",
    "chalkboard_green": "Yeşil Tahta",
    "chalkboard_dark": "Koyu Tahta",
    "chroma_green": "Yeşil Perde",
    "chroma_blue": "Mavi Perde",
}

FocusOverlayMode = Literal["none", "curtain", "spotlight"]
FOCUS_OVERLAY_ORDER: tuple[FocusOverlayMode, ...] = ("none", "curtain", "spotlight")
FOCUS_OVERLAY_LABELS: dict[FocusOverlayMode, str] = {
    "none": "Kapalı",
    "curtain": "Odak Perdesi",
    "spotlight": "Spot Işığı",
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
    def __init__(
        self,
        drawing,
        telemetry,
        toolbar=None,
        on_toolbar_click=None,
        on_pointer_event=None,
        on_image_dropped=None,
        on_image_rect_changed=None,
        on_image_selection_changed=None,
        on_image_cleared=None,
        on_status_dismissed=None,
    ):
        super().__init__()
        self.drawing = drawing
        self.telemetry = telemetry
        self.toolbar = toolbar
        self.on_toolbar_click = on_toolbar_click
        self.on_pointer_event = on_pointer_event
        self.on_image_dropped = on_image_dropped
        self.on_image_rect_changed = on_image_rect_changed
        self.on_image_selection_changed = on_image_selection_changed
        self.on_image_cleared = on_image_cleared
        self.on_status_dismissed = on_status_dismissed
        self.bg_image: QImage | None = None
        self.bg_image_path: str | None = None
        self.bg_image_scale: float = 1.0
        self.bg_image_opacity: float = 1.0
        self.bg_image_rect: QRectF | None = None
        self._bg_base_size: tuple[float, float] | None = None
        self.bg_image_selected: bool = False
        self.bg_image_edit_mode: bool = False
        self._bg_drag_mode: str | None = None
        self._bg_drag_start: tuple[float, float] | None = None
        self._bg_drag_orig_rect: QRectF | None = None
        self.setAcceptDrops(True)
        self.setMouseTracking(True)
        self.cache = RasterCache()
        self.frame = self.image = self.observation = self.cursor = None
        self.raw_cursor: Point | None = None
        self._raw_pixels = None
        self._pixels = None
        self._backdrop_cache: dict = {}
        self._chroma_buffers: _ChromaBuffers | None = None
        self.mirror = True
        self.active_margin: float = 0.0
        self.show_landmarks = False
        self.show_debug_cursors = False
        self.drawing_active = False
        self.palm_erasing: bool = False
        self.effective_eraser_radius: float | None = None
        self.pinch_closeness: float = 0.0
        self.camera_status_pill: str | None = None
        self.camera_pill_active: bool = False
        self.live_status_text: str | None = None
        self.live_status_color: str = "#94a3b8"
        self.live_status_dismissed: bool = False
        self._status_close_rect: QRectF | None = None
        self.air_dwell_progress: float = 0.0
        self.show_onboarding_hint: bool = True
        self.ui_theme: str | None = None
        self.aero_glass: bool = False
        self.bottom_reach_crop: bool = False
        self._frosted_pixmap: QPixmap | None = None
        self._frosted_key: tuple | None = None
        self.board_mode: BoardMode = "pip_board"
        self.board_opacity: float = 0.75
        self.guide: GuideKind = "none"
        self.guide_scale: float = 1.0
        self.show_unit_circle_angles: bool = True
        self.roi_rect: tuple[float, float, float, float] | None = None
        self.roi_mode: bool = False
        self._pointer_down: bool = False
        self._pointer_is_eraser: bool = False
        self._mouse_captured_by_ui: bool = False
        self.laser_points: list[tuple[float, float, int]] = []
        self._laser_fade_ns: int = 1_400_000_000
        self._laser_timer_armed: bool = False
        self.env_warning_text: str = ""
        self.env_warning_level: str = "ok"
        self.two_hand_zoom_text: str = ""
        self.show_measurements: bool = True
        self.focus_overlay_mode: FocusOverlayMode = "none"
        self.curtain_y: float = BOARD_SIZE[1] * 0.48
        self._curtain_dragging: bool = False
        self.spotlight_pos: tuple[float, float] = (BOARD_SIZE[0] * 0.5, BOARD_SIZE[1] * 0.45)
        self.spotlight_radius: float = 155.0
        self.setMinimumSize(300, 200)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)

    def _is_light_theme(self) -> bool:
        if self.ui_theme is not None:
            return str(self.ui_theme).strip().lower() in ("goodnotes_light", "light", "goodnotes")
        return self.toolbar is not None and self.toolbar.theme == "nordic"

    def _hud_palette(self) -> dict:
        """Theme-matched palette shared by every HUD pill / badge painted on the board."""
        key = str(self.ui_theme or "").strip().lower()
        if key == "notion_dark":
            return {
                "bg": QColor(37, 37, 37, 240),
                "border": QColor(255, 255, 255, 24),
                "shadow": QColor(0, 0, 0, 80),
                "text": QColor("#ebebea"),
                "muted": QColor("#9b9a97"),
                "accent": QColor("#529cca"),
                "accent_bg": QColor(82, 156, 202, 36),
                "warn_dot": QColor("#dfab01"),
            }
        if key == "apple_dark" or not self._is_light_theme():
            return {
                "bg": QColor(30, 30, 35, 228),
                "border": QColor(255, 255, 255, 28),
                "shadow": QColor(0, 0, 0, 95),
                "text": QColor("#f4f4f5"),
                "muted": QColor("#a1a1aa"),
                "accent": QColor("#38bdf8"),
                "accent_bg": QColor(56, 189, 248, 36),
                "warn_dot": QColor("#fbbf24"),
            }
        return {
            "bg": QColor(255, 255, 255, 238),
            "border": QColor(15, 23, 42, 26),
            "shadow": QColor(15, 23, 42, 22),
            "text": QColor("#18181b"),
            "muted": QColor("#64748b"),
            "accent": QColor("#2563eb"),
            "accent_bg": QColor(37, 99, 235, 26),
            "warn_dot": QColor("#d97706"),
        }

    def _aero_glass_palette(self) -> dict:
        key = str(self.ui_theme or "").strip().lower()
        if key == "notion_dark":
            return {
                "fill": QColor(38, 38, 37, 145),
                "border": QColor(255, 255, 255, 46),
                "highlight": QColor(255, 255, 255, 76),
                "shadow": QColor(0, 0, 0, 82),
            }
        if key == "apple_dark" or not self._is_light_theme():
            return {
                "fill": QColor(34, 38, 48, 140),
                "border": QColor(255, 255, 255, 56),
                "highlight": QColor(255, 255, 255, 85),
                "shadow": QColor(0, 0, 0, 95),
            }
        return {
            "fill": QColor(252, 253, 255, 172),
            "border": QColor(255, 255, 255, 220),
            "highlight": QColor(255, 255, 255, 245),
            "shadow": QColor(15, 23, 42, 24),
        }

    def get_frosted_backdrop(self) -> QPixmap | None:
        """Return a fast 1/8-scale smooth frosted backdrop pixmap of the board + camera."""
        if not self.aero_glass:
            return None
        bw, bh = self.width(), self.height()
        if bw < 32 or bh < 32:
            return None
        frame_seq = getattr(self.frame, "sequence", None) if self.frame is not None else None
        key = (
            bw,
            bh,
            self.board_mode,
            self.ui_theme,
            self.mirror,
            frame_seq,
            id(self.image) if self.image is not None else 0,
            id(self.bg_image) if self.bg_image is not None else 0,
            getattr(self.drawing, "version", 0),
        )
        if self._frosted_pixmap is not None and self._frosted_key == key:
            return self._frosted_pixmap

        sw = max(48, bw // 4)
        sh = max(32, bh // 4)
        tiny = QImage(sw, sh, QImage.Format.Format_RGB32)
        is_light = self._is_light_theme()
        light_bg = (
            (self.board_mode == "pip_board" and is_light)
            or (self.board_mode == "camera" and self.image is None and is_light)
        )
        if self.board_mode == "pip_board":
            board_bg = QColor("#ffffff") if is_light else QColor("#0d0f13")
        elif self.board_mode == "chalkboard_green":
            board_bg = QColor("#162B22")
        elif self.board_mode == "chalkboard_dark":
            board_bg = QColor("#141416")
        elif light_bg:
            board_bg = QColor("#E2E8F0")
        else:
            board_bg = QColor("#111113")
        tiny.fill(board_bg)

        p = QPainter(tiny)
        try:
            p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            if (
                self.board_mode != "pip_board"
                and self.image is not None
                and self.image.width() > 0
                and self.image.height() > 0
            ):
                p.save()
                if self.mirror:
                    p.translate(float(sw), 0.0)
                    p.scale(-1.0, 1.0)
                p.drawImage(QRectF(0.0, 0.0, float(sw), float(sh)), self.image)
                p.restore()
                if self.board_mode == "chalkboard_green":
                    p.fillRect(tiny.rect(), QColor(22, 43, 34, round(255 * self.board_opacity)))
                elif self.board_mode == "chalkboard_dark":
                    p.fillRect(tiny.rect(), QColor(20, 20, 22, round(255 * self.board_opacity)))
            if self.bg_image is not None and not self.bg_image.isNull():
                p.save()
                p.setOpacity(self.bg_image_opacity)
                p.drawImage(QRectF(0.0, 0.0, float(sw), float(sh)), self.bg_image)
                p.restore()
            cache_pm = getattr(self.cache, "pixmap", None)
            if cache_pm is not None and not cache_pm.isNull():
                p.drawPixmap(QRectF(0.0, 0.0, float(sw), float(sh)), cache_pm, QRectF(cache_pm.rect()))
        finally:
            p.end()

        try:
            import cv2

            ptr = tiny.constBits()
            arr = np.frombuffer(ptr, dtype=np.uint8, count=tiny.sizeInBytes()).reshape((sh, tiny.bytesPerLine() // 4, 4))
            blurred = cv2.GaussianBlur(arr[:, :sw, :3], (11, 11), 0)
            arr[:, :sw, :3] = blurred
        except Exception:
            tiny = tiny.scaled(
                max(24, sw // 2),
                max(16, sh // 2),
                Qt.AspectRatioMode.IgnoreAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            ).scaled(
                sw,
                sh,
                Qt.AspectRatioMode.IgnoreAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )

        self._frosted_pixmap = QPixmap.fromImage(tiny)
        self._frosted_key = key
        return self._frosted_pixmap

    def _draw_hud_pill(self, painter, rect: QRectF, radius: float = 12.0):
        """Soft shadow + themed fill (or Aero frosted glass) + hairline (1px) border."""
        pal = self._hud_palette()
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setPen(Qt.PenStyle.NoPen)
        if self.aero_glass:
            gpal = self._aero_glass_palette()
            for dy, expand, alpha_mul in ((2.5, 1.2, 0.45), (1.2, 0.4, 0.85)):
                sc = QColor(gpal["shadow"])
                sc.setAlpha(max(4, min(255, int(round(sc.alpha() * alpha_mul)))))
                painter.setBrush(sc)
                painter.drawRoundedRect(rect.adjusted(-expand, dy - expand, expand, dy + expand), radius, radius)
            clip_path = QPainterPath()
            clip_path.addRoundedRect(rect, radius, radius)
            painter.save()
            painter.setClipPath(clip_path)
            frosted = self.get_frosted_backdrop()
            if frosted is not None and not frosted.isNull():
                sx = max(0.0, rect.x() * frosted.width() / max(1.0, float(BOARD_SIZE[0])))
                sy = max(0.0, rect.y() * frosted.height() / max(1.0, float(BOARD_SIZE[1])))
                sw = max(1.0, rect.width() * frosted.width() / max(1.0, float(BOARD_SIZE[0])))
                sh = max(1.0, rect.height() * frosted.height() / max(1.0, float(BOARD_SIZE[1])))
                painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
                painter.drawPixmap(rect, frosted, QRectF(sx, sy, sw, sh))
            painter.fillPath(clip_path, gpal["fill"])
            sheen = QLinearGradient(rect.left(), rect.top(), rect.right(), rect.top())
            hi = QColor(gpal["highlight"])
            hi_edge = QColor(hi)
            hi_edge.setAlpha(0)
            sheen.setColorAt(0.0, hi_edge)
            sheen.setColorAt(0.2, hi)
            sheen.setColorAt(0.8, hi)
            sheen.setColorAt(1.0, hi_edge)
            painter.setPen(QPen(sheen, 1.1))
            painter.drawLine(QPointF(rect.left() + radius * 0.5, rect.top() + 0.9), QPointF(rect.right() - radius * 0.5, rect.top() + 0.9))
            painter.restore()
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(gpal["border"], 1.0))
            painter.drawRoundedRect(rect, radius, radius)
        else:
            for dy, expand, alpha_mul in ((2.5, 1.2, 0.45), (1.2, 0.4, 0.85)):
                sc = QColor(pal["shadow"])
                sc.setAlpha(max(4, min(255, int(round(sc.alpha() * alpha_mul)))))
                painter.setBrush(sc)
                painter.drawRoundedRect(rect.adjusted(-expand, dy - expand, expand, dy + expand), radius, radius)
            painter.setBrush(pal["bg"])
            painter.setPen(QPen(pal["border"], 1.0))
            painter.drawRoundedRect(rect, radius, radius)
        painter.restore()

    def set_board_mode(self, mode: BoardMode):
        if mode in BOARD_MODES and mode != self.board_mode:
            self.board_mode = mode
            self._rebuild_display_image()
            self.update()

    def set_guide(self, guide: GuideKind):
        if guide != self.guide:
            self.guide = guide
            self.update()

    def set_guide_scale(self, scale: float):
        clamped = max(0.5, min(2.5, round(float(scale), 2)))
        if abs(clamped - self.guide_scale) > 1e-4:
            self.guide_scale = clamped
            self.update()

    def set_unit_circle_angles(self, show: bool):
        flag = bool(show)
        if flag != self.show_unit_circle_angles:
            self.show_unit_circle_angles = flag
            self.update()

    def set_board_opacity(self, opacity: float):
        self.board_opacity = max(0.65, min(0.85, opacity))
        self.update()

    def set_background_qimage(self, img: QImage, label: str = "clipboard") -> bool:
        if img is None or img.isNull():
            return False
        self.bg_image = img
        self.bg_image_path = label
        base_fit = Fit.inside((img.width(), img.height()), BOARD_SIZE)
        self._bg_base_size = (base_fit.width, base_fit.height)
        self.bg_image_scale = 1.0
        self.bg_image_rect = QRectF(base_fit.x, base_fit.y, base_fit.width, base_fit.height)
        self.bg_image_selected = True
        self.bg_image_edit_mode = False
        self._bg_drag_mode = None
        self._bg_drag_start = None
        self._bg_drag_orig_rect = None
        if self.on_image_selection_changed is not None:
            self.on_image_selection_changed(True)
        self.update()
        return True

    def set_background_image(self, path: str) -> bool:
        img = QImage(path)
        return self.set_background_qimage(img, label=path)

    def clear_background_image(self):
        self.bg_image = None
        self.bg_image_path = None
        self.bg_image_rect = None
        self._bg_base_size = None
        self.bg_image_selected = False
        self.bg_image_edit_mode = False
        self._bg_drag_mode = None
        self._bg_drag_start = None
        self._bg_drag_orig_rect = None
        self.unsetCursor()
        if self.on_image_selection_changed is not None:
            self.on_image_selection_changed(False)
        self.update()

    def set_background_image_selected(self, selected: bool):
        new_state = bool(selected) and self.bg_image is not None and self.bg_image_rect is not None
        self.bg_image_selected = new_state
        if not new_state:
            self.bg_image_edit_mode = False
            self._bg_drag_mode = None
            self._bg_drag_start = None
            self._bg_drag_orig_rect = None
            self.unsetCursor()
        if self.on_image_selection_changed is not None:
            self.on_image_selection_changed(new_state)
        self.update()

    def set_background_image_scale(self, scale: float):
        self.bg_image_scale = max(0.20, min(2.50, float(scale)))
        if self.bg_image_rect is not None and self._bg_base_size is not None:
            cx = self.bg_image_rect.center().x()
            cy = self.bg_image_rect.center().y()
            w = self._bg_base_size[0] * self.bg_image_scale
            h = self._bg_base_size[1] * self.bg_image_scale
            self.bg_image_rect = QRectF(cx - w * 0.5, cy - h * 0.5, w, h)
        self.update()

    def set_background_image_opacity(self, opacity: float):
        self.bg_image_opacity = max(0.15, min(1.0, float(opacity)))
        self.update()

    def _bg_handle_points(self) -> dict[str, tuple[float, float]]:
        rect = self.bg_image_rect
        if rect is None:
            return {}
        x0, y0, x1, y1 = rect.left(), rect.top(), rect.right(), rect.bottom()
        return {
            "tl": (x0, y0),
            "tr": (x1, y0),
            "bl": (x0, y1),
            "br": (x1, y1),
        }

    def _hit_bg_handle(self, bp: tuple[float, float]) -> str | None:
        if self.bg_image is None or self.bg_image_rect is None:
            return None
        px, py = bp
        hit_r = 15.0
        for name, (hx, hy) in self._bg_handle_points().items():
            if abs(px - hx) <= hit_r and abs(py - hy) <= hit_r:
                return name
        if self.bg_image_rect.contains(QPointF(px, py)):
            return "move"
        return None

    def _can_click_select_bg_image(self) -> bool:
        if self.bg_image is None or self.bg_image_rect is None:
            return False
        if self.roi_mode or self._pointer_down:
            return False
        if self.bg_image_selected or self.bg_image_edit_mode:
            return True
        return self.drawing.tool in ("pointer", "select")

    def _cursor_for_bg_hit(self, hit: str | None):
        if hit in ("tl", "br"):
            self.setCursor(Qt.CursorShape.SizeFDiagCursor)
        elif hit in ("tr", "bl"):
            self.setCursor(Qt.CursorShape.SizeBDiagCursor)
        elif hit in ("t", "b"):
            self.setCursor(Qt.CursorShape.SizeVerCursor)
        elif hit in ("l", "r"):
            self.setCursor(Qt.CursorShape.SizeHorCursor)
        elif hit == "move":
            self.setCursor(Qt.CursorShape.SizeAllCursor)
        else:
            self.unsetCursor()

    def _update_bg_drag(self, bp: tuple[float, float]):
        if self._bg_drag_mode is None or self._bg_drag_start is None or self._bg_drag_orig_rect is None:
            return
        dx = bp[0] - self._bg_drag_start[0]
        dy = bp[1] - self._bg_drag_start[1]
        orig = self._bg_drag_orig_rect
        min_dim = 48.0
        mode = self._bg_drag_mode

        if mode == "move":
            nx = max(min_dim - orig.width(), min(BOARD_SIZE[0] - min_dim, orig.left() + dx))
            ny = max(min_dim - orig.height(), min(BOARD_SIZE[1] - min_dim, orig.top() + dy))
            self.bg_image_rect = QRectF(nx, ny, orig.width(), orig.height())
        elif mode in ("l", "r", "t", "b"):
            x0, y0, x1, y1 = orig.left(), orig.top(), orig.right(), orig.bottom()
            if mode == "l":
                x0 = min(x1 - min_dim, x0 + dx)
            elif mode == "r":
                x1 = max(x0 + min_dim, x1 + dx)
            elif mode == "t":
                y0 = min(y1 - min_dim, y0 + dy)
            elif mode == "b":
                y1 = max(y0 + min_dim, y1 + dy)
            self.bg_image_rect = QRectF(x0, y0, x1 - x0, y1 - y0)
        else:
            # Corner handles preserve aspect ratio anchored at opposite corner
            aspect = orig.width() / max(1.0, orig.height())
            if mode == "br":
                ax, ay = orig.left(), orig.top()
                cand_w = max(min_dim, orig.width() + dx)
                cand_h = max(min_dim, orig.height() + dy)
                if abs(cand_w - orig.width()) >= abs(cand_h - orig.height()) * aspect:
                    w = cand_w
                    h = max(min_dim, w / aspect)
                else:
                    h = cand_h
                    w = max(min_dim, h * aspect)
                self.bg_image_rect = QRectF(ax, ay, w, h)
            elif mode == "tl":
                ax, ay = orig.right(), orig.bottom()
                cand_w = max(min_dim, orig.width() - dx)
                cand_h = max(min_dim, orig.height() - dy)
                if abs(cand_w - orig.width()) >= abs(cand_h - orig.height()) * aspect:
                    w = cand_w
                    h = max(min_dim, w / aspect)
                else:
                    h = cand_h
                    w = max(min_dim, h * aspect)
                self.bg_image_rect = QRectF(ax - w, ay - h, w, h)
            elif mode == "tr":
                ax, ay = orig.left(), orig.bottom()
                cand_w = max(min_dim, orig.width() + dx)
                cand_h = max(min_dim, orig.height() - dy)
                if abs(cand_w - orig.width()) >= abs(cand_h - orig.height()) * aspect:
                    w = cand_w
                    h = max(min_dim, w / aspect)
                else:
                    h = cand_h
                    w = max(min_dim, h * aspect)
                self.bg_image_rect = QRectF(ax, ay - h, w, h)
            elif mode == "bl":
                ax, ay = orig.right(), orig.top()
                cand_w = max(min_dim, orig.width() - dx)
                cand_h = max(min_dim, orig.height() + dy)
                if abs(cand_w - orig.width()) >= abs(cand_h - orig.height()) * aspect:
                    w = cand_w
                    h = max(min_dim, w / aspect)
                else:
                    h = cand_h
                    w = max(min_dim, h * aspect)
                self.bg_image_rect = QRectF(ax - w, ay, w, h)

        if self._bg_base_size is not None and self._bg_base_size[0] > 0 and self.bg_image_rect is not None:
            self.bg_image_scale = max(0.20, min(2.50, self.bg_image_rect.width() / self._bg_base_size[0]))
            if self.on_image_rect_changed is not None:
                self.on_image_rect_changed(self.bg_image_scale)
        self.update()

    def dragEnterEvent(self, event):
        mime = event.mimeData()
        if mime.hasUrls():
            for url in mime.urls():
                if url.isLocalFile() and url.toLocalFile().lower().endswith((".png", ".jpg", ".jpeg", ".bmp", ".webp", ".gif", ".pdf")):
                    event.acceptProposedAction()
                    return
        event.ignore()

    def dropEvent(self, event):
        mime = event.mimeData()
        if mime.hasUrls():
            for url in mime.urls():
                if url.isLocalFile():
                    path = url.toLocalFile()
                    if path.lower().endswith(".pdf"):
                        if self.on_image_dropped is not None:
                            self.on_image_dropped(path)
                        event.acceptProposedAction()
                        return
                    if path.lower().endswith((".png", ".jpg", ".jpeg", ".bmp", ".webp", ".gif")):
                        if self.set_background_image(path):
                            if self.on_image_dropped is not None:
                                self.on_image_dropped(path)
                            event.acceptProposedAction()
                            return
        event.ignore()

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
        is_light_theme = self._is_light_theme()
        light_bg = (
            (self.board_mode == "pip_board" and is_light_theme)
            or (self.board_mode == "camera" and self.image is None and is_light_theme)
        )
        camera_backdrop = self.board_mode == "camera" and self.image is not None
        self.cache.update(
            self.drawing,
            guide="none",
            guide_light=light_bg,
            camera_backdrop=camera_backdrop,
            guide_scale=self.guide_scale,
            show_unit_circle_angles=self.show_unit_circle_angles,
        )
        painter = QPainter(self)
        try:
            outer_bg = QColor("#f1f5f9") if self._is_light_theme() else QColor("#050507")
            painter.fillRect(self.rect(), outer_bg)
            window = Fit.inside(BOARD_SIZE, (max(1, self.width()), max(1, self.height())))
            painter.translate(window.x, window.y)
            painter.scale(window.width / BOARD_SIZE[0], window.height / BOARD_SIZE[1])
            painter.setClipRect(QRectF(0, 0, *BOARD_SIZE))

            if self.board_mode == "pip_board":
                board_bg = QColor("#ffffff") if is_light_theme else QColor("#0d0f13")
            elif self.board_mode == "chalkboard_green":
                board_bg = QColor("#162B22")
            elif self.board_mode == "chalkboard_dark":
                board_bg = QColor("#141416")
            elif light_bg:
                board_bg = QColor("#E2E8F0")
            else:
                board_bg = QColor("#111113")
            painter.fillRect(QRectF(0, 0, *BOARD_SIZE), board_bg)

            if self.board_mode != "pip_board" and self.image is not None and self.image.width() > 0 and self.image.height() > 0:
                self._paint_camera(painter)

            if self.board_mode == "chalkboard_green" and self.image is not None:
                painter.fillRect(QRectF(0, 0, *BOARD_SIZE), QColor(22, 43, 34, round(255 * self.board_opacity)))
            elif self.board_mode == "chalkboard_dark" and self.image is not None:
                painter.fillRect(QRectF(0, 0, *BOARD_SIZE), QColor(20, 20, 22, round(255 * self.board_opacity)))

            if self.bg_image is not None and not self.bg_image.isNull():
                if self.bg_image_rect is None:
                    base_fit = Fit.inside((self.bg_image.width(), self.bg_image.height()), BOARD_SIZE)
                    self._bg_base_size = (base_fit.width, base_fit.height)
                    scaled_w = base_fit.width * self.bg_image_scale
                    scaled_h = base_fit.height * self.bg_image_scale
                    dx = (BOARD_SIZE[0] - scaled_w) * 0.5
                    dy = (BOARD_SIZE[1] - scaled_h) * 0.5
                    self.bg_image_rect = QRectF(dx, dy, scaled_w, scaled_h)
                painter.save()
                painter.setOpacity(self.bg_image_opacity)
                painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
                painter.drawImage(self.bg_image_rect, self.bg_image)
                painter.restore()

            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setRenderHint(QPainter.RenderHint.TextAntialiasing)
            if self.guide != "none":
                draw_guides(
                    painter,
                    self.guide,
                    light_background=light_bg,
                    camera_backdrop=camera_backdrop,
                    guide_scale=self.guide_scale,
            show_unit_circle_angles=self.show_unit_circle_angles,
                )
            self.cache.draw(painter, self.drawing)
            self._paint_measurements(painter)
            self._paint_symmetry_overlay(painter)
            if self.focus_overlay_mode != "none":
                self._paint_focus_overlay(painter)
            if self.toolbar is not None and not self.toolbar.collapsed:
                draw_toolbar(painter, self.toolbar, self.drawing)
            self._paint_indicators(painter)
        finally:
            painter.end()
        self.telemetry.rendered(perf_counter_ns())

    def set_focus_overlay_mode(self, mode: FocusOverlayMode):
        self.focus_overlay_mode = mode if mode in FOCUS_OVERLAY_ORDER else "none"
        self._curtain_dragging = False
        if self.focus_overlay_mode == "curtain":
            self.curtain_y = max(60.0, min(BOARD_SIZE[1] - 40.0, self.curtain_y))
        self.update()

    def _paint_focus_overlay(self, painter: QPainter):
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)
        bw, bh = float(BOARD_SIZE[0]), float(BOARD_SIZE[1])
        if self.focus_overlay_mode == "curtain":
            cy = max(60.0, min(bh - 28.0, float(self.curtain_y)))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(11, 15, 25, 232))
            painter.drawRect(QRectF(0.0, cy, bw, bh - cy))

            painter.setPen(QPen(QColor(56, 189, 248, 220), 2.5))
            painter.drawLine(QPointF(0.0, cy), QPointF(bw, cy))

            handle_w, handle_h = 206.0, 28.0
            handle_rect = QRectF((bw - handle_w) * 0.5, cy - handle_h * 0.5, handle_w, handle_h)
            painter.setPen(QPen(QColor(56, 189, 248, 230), 1.4))
            painter.setBrush(QColor(15, 23, 42, 242))
            painter.drawRoundedRect(handle_rect, 14.0, 14.0)

            font = QFont("Segoe UI", 10, QFont.Weight.DemiBold)
            painter.setFont(font)
            painter.setPen(QColor("#e0f2fe"))
            painter.drawText(handle_rect, Qt.AlignmentFlag.AlignCenter, "↕ Odak Perdesi · Sürükle (Esc)")
        elif self.focus_overlay_mode == "spotlight":
            sx, sy = self.spotlight_pos
            if self.cursor is not None:
                sx, sy = float(self.cursor[0]), float(self.cursor[1])
            r = max(70.0, min(380.0, float(self.spotlight_radius)))
            path = QPainterPath()
            path.setFillRule(Qt.FillRule.OddEvenFill)
            path.addRect(QRectF(0.0, 0.0, bw, bh))
            path.addEllipse(QPointF(sx, sy), r, r)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(8, 12, 22, 212))
            painter.drawPath(path)

            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(QColor(56, 189, 248, 210), 2.4))
            painter.drawEllipse(QPointF(sx, sy), r, r)

            pill_w, pill_h = 250.0, 24.0
            pill_rect = QRectF((bw - pill_w) * 0.5, 14.0, pill_w, pill_h)
            painter.setPen(QPen(QColor(56, 189, 248, 160), 1.1))
            painter.setBrush(QColor(15, 23, 42, 220))
            painter.drawRoundedRect(pill_rect, 12.0, 12.0)
            font = QFont("Segoe UI", 9, QFont.Weight.DemiBold)
            painter.setFont(font)
            painter.setPen(QColor("#e0f2fe"))
            painter.drawText(pill_rect, Qt.AlignmentFlag.AlignCenter, "Spot Işığı · Tekerlek: Boyut · Esc: Kapat")
        painter.restore()

    def _paint_camera(self, painter):
        fit = Fit.cover((self.image.width(), self.image.height()), BOARD_SIZE)
        painter.save()
        if self.mirror:
            painter.translate(BOARD_SIZE[0], 0)
            painter.scale(-1, 1)
        target_rect = QRectF(fit.x, fit.y, fit.width, fit.height)
        if getattr(self, "bottom_reach_crop", False):
            iw, ih = float(self.image.width()), float(self.image.height())
            src = QRectF(iw * 0.05, 0.0, iw * 0.90, ih * 0.90)
            painter.drawImage(target_rect, self.image, src)
        else:
            painter.drawImage(target_rect, self.image)
        painter.restore()

    def _paint_pip_camera(self, painter):
        """Render compact rounded bottom-right Picture-in-Picture camera preview for Sanal Tahta mode."""
        pip_w, pip_h = 186.0, 114.0
        pip_x = BOARD_SIZE[0] - pip_w - 16.0
        pip_y = BOARD_SIZE[1] - pip_h - 68.0
        pip_rect = QRectF(pip_x, pip_y, pip_w, pip_h)

        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        # Subtle drop shadow
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(0, 0, 0, 75))
        painter.drawRoundedRect(pip_rect.translated(0.0, 3.0), 12.0, 12.0)

        clip = QPainterPath()
        clip.addRoundedRect(pip_rect, 12.0, 12.0)
        painter.setClipPath(clip)

        # Cover-fit camera frame into PiP rect
        img_w, img_h = float(self.image.width()), float(self.image.height())
        scale = max(pip_w / max(1.0, img_w), pip_h / max(1.0, img_h))
        dw, dh = img_w * scale, img_h * scale
        dx = pip_x + (pip_w - dw) * 0.5
        dy = pip_y + (pip_h - dh) * 0.5
        painter.save()
        if self.mirror:
            painter.translate(pip_x * 2.0 + pip_w, 0.0)
            painter.scale(-1.0, 1.0)
        painter.drawImage(QRectF(dx, dy, dw, dh), self.image)
        painter.restore()

        # Draw mini hand skeleton & pinch indicator right inside the PiP camera preview (matching web version)
        obs = self.observation
        ratio_txt = ""
        if obs is not None and obs.detected and obs.landmarks:
            pip_pts = []
            for lx, ly in obs.landmarks:
                nx = (1.0 - lx) if self.mirror else lx
                ny = ly
                pip_pts.append(QPointF(dx + nx * dw, dy + ny * dh))
            pip_edge_col = QColor("#22c55e") if self.drawing_active else QColor("#38bdf8")
            painter.setPen(QPen(pip_edge_col, 1.25))
            for a, b in HAND_EDGES:
                painter.drawLine(pip_pts[a], pip_pts[b])
            if getattr(obs, "two_hands_detected", False):
                pip_pts2 = [
                    QPointF(dx + ((1.0 - lx) if self.mirror else lx) * dw, dy + ly * dh)
                    for lx, ly in obs.secondary_landmarks
                ]
                painter.setPen(QPen(QColor("#a855f7"), 1.2))
                for a, b in HAND_EDGES:
                    painter.drawLine(pip_pts2[a], pip_pts2[b])
            # Pinch highlight between thumb tip (4) and index tip (8)
            pinch_mid = QPointF((pip_pts[4].x() + pip_pts[8].x()) * 0.5, (pip_pts[4].y() + pip_pts[8].y()) * 0.5)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor("#22c55e") if self.drawing_active else QColor("#facc15"))
            painter.drawEllipse(pinch_mid, 3.6, 3.6)
            # Compute normalized pinch ratio for live corner telemetry badge
            t4, i8, w0, m9 = obs.landmarks[4], obs.landmarks[8], obs.landmarks[0], obs.landmarks[9]
            palm_span = max(1e-5, ((w0[0] - m9[0]) ** 2 + (w0[1] - m9[1]) ** 2) ** 0.5)
            pinch_dist = ((t4[0] - i8[0]) ** 2 + (t4[1] - i8[1]) ** 2) ** 0.5
            ratio_txt = f"{pinch_dist / palm_span:.2f}"

        # Subtle bottom gradient footer bar with status label + pinch ratio
        foot_rect = QRectF(pip_x, pip_y + pip_h - 26.0, pip_w, 26.0)
        grad = QLinearGradient(foot_rect.topLeft(), foot_rect.bottomLeft())
        grad.setColorAt(0.0, QColor(10, 12, 16, 0))
        grad.setColorAt(1.0, QColor(10, 12, 16, 215))
        painter.fillRect(foot_rect, grad)

        status_txt = "Yazıyor" if self.drawing_active else ("Geziniyor" if (obs and obs.detected) else "El bekleniyor...")
        font = QFont("Segoe UI", 8)
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QColor(248, 250, 252, 235))
        painter.drawText(foot_rect.adjusted(10.0, 0.0, -46.0, -4.0), Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignBottom, status_txt)
        if ratio_txt:
            painter.setPen(QColor(203, 213, 225, 220))
            painter.drawText(foot_rect.adjusted(0.0, 0.0, -8.0, -4.0), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignBottom, ratio_txt)

        painter.setClipping(False)
        is_light_pip = self._is_light_theme()
        border_col = QColor(15, 23, 42, 60) if is_light_pip else QColor(255, 255, 255, 42)
        painter.setPen(QPen(border_col, 1.2))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(pip_rect, 12.0, 12.0)
        painter.restore()

    def _bg_action_rects(self) -> dict[str, QRectF]:
        rect = self.bg_image_rect
        if rect is None or not self.bg_image_selected:
            return {}
        done_w, clear_w, gap, btn_h = 186.0, 122.0, 10.0, 34.0
        total_w = done_w + gap + clear_w
        bx = max(10.0, min(BOARD_SIZE[0] - total_w - 10.0, rect.center().x() - total_w * 0.5))
        if rect.top() >= btn_h + 18.0:
            by = rect.top() - btn_h - 10.0
        else:
            by = min(BOARD_SIZE[1] - btn_h - 10.0, rect.bottom() + 10.0)
        return {
            "done": QRectF(bx, by, done_w, btn_h),
            "clear": QRectF(bx + done_w + gap, by, clear_w, btn_h),
        }

    def _hit_bg_action(self, bp: tuple[float, float]) -> str | None:
        pt = QPointF(bp[0], bp[1])
        for name, rect in self._bg_action_rects().items():
            if rect.contains(pt):
                return name
        return None

    def _paint_bg_image_handles(self, painter):
        rect = self.bg_image_rect
        if rect is None:
            return
        theme_key = str(self.ui_theme or "").strip().lower()
        if theme_key in ("goodnotes_light", "light", "goodnotes"):
            accent = QColor("#007AFF")
            handle_fill = QColor("#FFFFFF")
            halo = QColor(0, 122, 255, 36)
        elif theme_key in ("notion_dark", "notion"):
            accent = QColor("#D4D3CE")
            handle_fill = QColor("#202020")
            halo = QColor(212, 211, 206, 40)
        else:
            accent = QColor("#0A84FF")
            handle_fill = QColor("#FFFFFF")
            halo = QColor(10, 132, 255, 44)
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pen = QPen(accent, 1.6)
        pen.setStyle(Qt.PenStyle.DashLine)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(rect)

        hs = 6.0
        for _name, (hx, hy) in self._bg_handle_points().items():
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(halo)
            painter.drawEllipse(QPointF(hx, hy), hs + 3.0, hs + 3.0)
            painter.setPen(QPen(accent, 1.8))
            painter.setBrush(handle_fill)
            painter.drawEllipse(QPointF(hx, hy), hs, hs)

        actions = self._bg_action_rects()
        font = QFont("Segoe UI", 9)
        font.setBold(True)
        painter.setFont(font)

        done_rect = actions.get("done")
        if done_rect is not None:
            painter.setPen(QPen(QColor("#4ade80"), 1.2))
            painter.setBrush(QColor(22, 163, 74, 235))
            painter.drawRoundedRect(done_rect, 14, 14)
            painter.setPen(QColor("#ffffff"))
            painter.drawText(done_rect, Qt.AlignmentFlag.AlignCenter, "✓ Tamam, Üzerine Yaz")

        clear_rect = actions.get("clear")
        if clear_rect is not None:
            painter.setPen(QPen(QColor("#f87171"), 1.2))
            painter.setBrush(QColor(185, 28, 28, 235))
            painter.drawRoundedRect(clear_rect, 14, 14)
            painter.setPen(QColor("#ffffff"))
            painter.drawText(clear_rect, Qt.AlignmentFlag.AlignCenter, "✕ Resmi Kaldır")
        painter.restore()

    def add_laser_point(self, point: Point, time_ns: int | None = None):
        ts = perf_counter_ns() if time_ns is None else int(time_ns)
        self.laser_points.append((float(point[0]), float(point[1]), ts))
        cutoff = ts - self._laser_fade_ns
        if len(self.laser_points) > 180 or (self.laser_points and self.laser_points[0][2] < cutoff):
            self.laser_points = [pt for pt in self.laser_points[-180:] if pt[2] >= cutoff]
        self.update()

    def clear_laser(self):
        if self.laser_points:
            self.laser_points.clear()
            self.update()

    def _laser_fade_tick(self):
        self._laser_timer_armed = False
        if self.laser_points:
            self.update()

    def _paint_laser_trail(self, painter):
        if not self.laser_points:
            return
        now = perf_counter_ns()
        fade_ns = self._laser_fade_ns
        cutoff = now - fade_ns
        self.laser_points = [pt for pt in self.laser_points if pt[2] >= cutoff]
        if not self.laser_points:
            return
        painter.save()
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pts = self.laser_points
        max_gap_ns = 220_000_000
        for idx in range(1, len(pts)):
            x0, y0, t0 = pts[idx - 1]
            x1, y1, t1 = pts[idx]
            if t1 - t0 > max_gap_ns:
                continue
            life = max(0.0, min(1.0, 1.0 - (now - t1) / fade_ns))
            if life <= 0.01:
                continue
            glow_pen = QPen(
                QColor(239, 68, 68, round(135 * life)),
                max(2.0, 12.0 * life),
                Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.RoundCap,
                Qt.PenJoinStyle.RoundJoin,
            )
            painter.setPen(glow_pen)
            painter.drawLine(QPointF(x0, y0), QPointF(x1, y1))
            core_pen = QPen(
                QColor(255, 245, 240, round(240 * life)),
                max(1.2, 4.4 * life),
                Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.RoundCap,
                Qt.PenJoinStyle.RoundJoin,
            )
            painter.setPen(core_pen)
            painter.drawLine(QPointF(x0, y0), QPointF(x1, y1))
        lx, ly, lt = pts[-1]
        tip_life = max(0.0, min(1.0, 1.0 - (now - lt) / fade_ns))
        if tip_life > 0.05:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(239, 68, 68, round(155 * tip_life)))
            painter.drawEllipse(QPointF(lx, ly), 11.0 * tip_life + 2.0, 11.0 * tip_life + 2.0)
            painter.setBrush(QColor(255, 255, 255, round(250 * tip_life)))
            painter.drawEllipse(QPointF(lx, ly), 3.6 * tip_life + 0.8, 3.6 * tip_life + 0.8)
        painter.restore()
        if not self._laser_timer_armed:
            self._laser_timer_armed = True
            QTimer.singleShot(20, self, self._laser_fade_tick)

    def _paint_selection_overlay(self, painter):
        select_box = getattr(self.drawing, "select_box", None)
        if select_box is not None:
            rect = QRectF(QPointF(select_box[0], select_box[1]), QPointF(select_box[2], select_box[3])).normalized()
            painter.save()
            pen = QPen(QColor("#38bdf8"), 1.8)
            pen.setStyle(Qt.PenStyle.DashLine)
            painter.setPen(pen)
            painter.setBrush(QColor(56, 189, 248, 34))
            painter.drawRoundedRect(rect, 5, 5)
            painter.restore()
            return
        sel_bounds = self.drawing.selection_bounds() if hasattr(self.drawing, "selection_bounds") else None
        if sel_bounds is None:
            return
        pad = 8.0
        rect = QRectF(
            sel_bounds[0] - pad,
            sel_bounds[1] - pad,
            (sel_bounds[2] - sel_bounds[0]) + pad * 2.0,
            (sel_bounds[3] - sel_bounds[1]) + pad * 2.0,
        )
        painter.save()
        pen = QPen(QColor("#38bdf8"), 1.8)
        pen.setStyle(Qt.PenStyle.DashLine)
        painter.setPen(pen)
        painter.setBrush(QColor(56, 189, 248, 18))
        painter.drawRoundedRect(rect, 6, 6)
        # Corner handles
        painter.setPen(QPen(QColor("#0284c7"), 1.5))
        painter.setBrush(QColor("#ffffff"))
        hs = 4.5
        for cx, cy in (
            (rect.left(), rect.top()),
            (rect.right(), rect.top()),
            (rect.left(), rect.bottom()),
            (rect.right(), rect.bottom()),
        ):
            painter.drawRoundedRect(QRectF(cx - hs, cy - hs, hs * 2.0, hs * 2.0), 2.0, 2.0)
        # Compact pill badge
        count = len(self.drawing.selected_uids)
        badge_txt = f"Seçili ({count}) • Sürükle veya Sil (Del)"
        font = QFont("Segoe UI", 8)
        font.setWeight(QFont.Weight.Medium)
        painter.setFont(font)
        fm = painter.fontMetrics()
        bw = fm.horizontalAdvance(badge_txt) + 22.0
        bh = 22.0
        bx = max(8.0, min(BOARD_SIZE[0] - bw - 8.0, rect.center().x() - bw * 0.5))
        by = rect.top() - bh - 6.0 if rect.top() >= bh + 12.0 else min(BOARD_SIZE[1] - bh - 8.0, rect.bottom() + 6.0)
        brect = QRectF(bx, by, bw, bh)
        self._draw_hud_pill(painter, brect, 11.0)
        painter.setPen(self._hud_palette()["text"])
        painter.drawText(brect, Qt.AlignmentFlag.AlignCenter, badge_txt)
        painter.restore()

    def _paint_environment_badges(self, painter):
        pal = self._hud_palette()
        if self.two_hand_zoom_text:
            painter.save()
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            raw = self.two_hand_zoom_text
            value = ""
            if "•" in raw:
                value = raw.rsplit("•", 1)[1].strip()
            label = "Ölçek"
            if "(" in raw and ")" in raw:
                label += " " + raw[raw.index("("):raw.index(")") + 1]
            elif not value:
                label = raw
            font = QFont("Segoe UI", 9)
            font.setWeight(QFont.Weight.Medium)
            painter.setFont(font)
            fm = painter.fontMetrics()
            label_w = fm.horizontalAdvance(label)
            val_font = QFont("Segoe UI", 8)
            val_font.setWeight(QFont.Weight.DemiBold)
            val_w = QFontMetricsF(val_font).horizontalAdvance(value) + 14.0 if value else 0.0
            th = 30.0
            tw = 14.0 + 16.0 + 8.0 + label_w + (10.0 + val_w if value else 0.0) + 12.0
            rect = QRectF((BOARD_SIZE[0] - tw) * 0.5, 16.0, tw, th)
            self._draw_hud_pill(painter, rect, 12.0)
            # Vector magnifier icon
            cx, cy = rect.left() + 14.0 + 6.0, rect.center().y() - 1.0
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.setPen(QPen(pal["muted"], 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            painter.drawEllipse(QPointF(cx, cy), 5.0, 5.0)
            painter.drawLine(QPointF(cx + 3.6, cy + 3.6), QPointF(cx + 7.4, cy + 7.4))
            text_x = rect.left() + 14.0 + 16.0 + 8.0
            painter.setFont(font)
            painter.setPen(pal["text"])
            painter.drawText(
                QRectF(text_x, rect.top(), label_w + 2.0, th),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                label,
            )
            if value:
                vrect = QRectF(text_x + label_w + 10.0, rect.center().y() - 9.0, val_w, 18.0)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(pal["accent_bg"])
                painter.drawRoundedRect(vrect, 9.0, 9.0)
                painter.setFont(val_font)
                painter.setPen(pal["accent"])
                painter.drawText(vrect, Qt.AlignmentFlag.AlignCenter, value)
            painter.restore()
        if self.env_warning_text and self.env_warning_level != "ok":
            painter.save()
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            font = QFont("Segoe UI", 8)
            font.setWeight(QFont.Weight.Medium)
            painter.setFont(font)
            fm = painter.fontMetrics()
            tw = max(172.0, min(260.0, fm.horizontalAdvance(self.env_warning_text) + 40.0))
            th = 26.0
            if self.board_mode == "pip_board":
                bx = BOARD_SIZE[0] - tw - 16.0
                by = BOARD_SIZE[1] - 114.0 - 68.0 - th - 8.0
            else:
                bx = BOARD_SIZE[0] - tw - 16.0
                by = 16.0
            rect = QRectF(bx, by, tw, th)
            self._draw_hud_pill(painter, rect, 12.0)
            dot = QColor("#ef4444") if self.env_warning_level == "alert" else QColor(pal["warn_dot"])
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(dot)
            painter.drawEllipse(QPointF(rect.left() + 14.0, rect.center().y()), 3.5, 3.5)
            painter.setPen(pal["text"] if self.env_warning_level == "alert" else pal["muted"])
            painter.drawText(
                QRectF(rect.left() + 26.0, rect.top(), rect.width() - 34.0, th),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                self.env_warning_text,
            )
            painter.restore()

    def _paint_symmetry_overlay(self, painter):
        if not getattr(self.drawing, "symmetry", False):
            return
        painter.save()
        mid_x = BOARD_SIZE[0] * 0.5
        axis_pen = QPen(QColor(168, 85, 247, 130), 1.5, Qt.PenStyle.DashLine)
        painter.setPen(axis_pen)
        painter.drawLine(QPointF(mid_x, 0.0), QPointF(mid_x, float(BOARD_SIZE[1])))
        active = getattr(self.drawing, "active", None)
        if active is not None:
            pts = list(active.stable) + list(active.tail)
            if pts:
                from .drawing import Sample
                mirrored = [Sample((BOARD_SIZE[0] - s.point[0], s.point[1]), s.time_ns, s.ratio) for s in pts]
                draw_samples(
                    painter,
                    mirrored,
                    pen_for(active.color, active.width),
                    color=active.color,
                    width=active.width,
                    pen_type=active.pen_type,
                )
        painter.restore()

    def _paint_measurements(self, painter):
        if not self.show_measurements:
            return
        px_per_unit = 64.0 * max(0.5, float(self.guide_scale))
        tags = []
        for stroke in self.drawing.strokes:
            if stroke.shape is None or len(stroke.samples) < 2:
                continue
            pts = [s.point for s in stroke.samples]
            tags.extend(
                compute_shape_measurements(
                    stroke.shape,
                    pts[0],
                    pts[-1],
                    pts if len(pts) >= 3 else None,
                    px_per_unit=px_per_unit,
                )
            )
        act = getattr(self.drawing, "active_shape", None)
        if act is not None:
            tags.extend(
                compute_shape_measurements(
                    act.shape,
                    act.start,
                    act.end,
                    None,
                    px_per_unit=px_per_unit,
                )
            )
        if not tags:
            return
        painter.save()
        font = QFont("Segoe UI", 8)
        font.setBold(True)
        painter.setFont(font)
        fm = painter.fontMetrics()
        is_light = self._is_light_theme()
        for tag in tags:
            tw = fm.horizontalAdvance(tag.text) + 12.0
            th = 18.0
            tx = max(4.0, min(BOARD_SIZE[0] - tw - 4.0, tag.position[0] - tw * 0.5))
            ty = max(4.0, min(BOARD_SIZE[1] - th - 4.0, tag.position[1] - th * 0.5))
            rect = QRectF(tx, ty, tw, th)
            if tag.kind == "angle":
                bg = QColor(245, 158, 11, 215) if not is_light else QColor(254, 243, 199, 235)
                fg = QColor("#0f172a")
                bd = QColor("#fbbf24")
            else:
                bg = QColor(15, 23, 42, 205) if not is_light else QColor(241, 245, 249, 235)
                fg = QColor("#38bdf8") if not is_light else QColor("#0369a1")
                bd = QColor(56, 189, 248, 120)
            painter.setPen(QPen(bd, 1.0))
            painter.setBrush(bg)
            painter.drawRoundedRect(rect, 6.0, 6.0)
            painter.setPen(fg)
            painter.drawText(rect, Qt.AlignmentFlag.AlignCenter, tag.text)
        painter.restore()

    def _paint_indicators(self, painter):
        self._paint_selection_overlay(painter)
        self._paint_laser_trail(painter)
        if self.bg_image is not None and self.bg_image_rect is not None and self.bg_image_selected:
            self._paint_bg_image_handles(painter)
        observation = self.observation
        if (self.board_mode == "pip_board" or self.show_landmarks) and observation and observation.detected:
            fit = Fit.cover(observation.frame_size, BOARD_SIZE)
            margin = max(0.0, min(0.25, float(getattr(self, "active_margin", 0.0))))
            crop = bool(getattr(self, "bottom_reach_crop", False))
            span = max(1.0 - 2.0 * margin, 1e-6)

            def _map_lm(pt: tuple[float, float]) -> tuple[float, float]:
                lx, ly = pt
                if crop:
                    lx = max(0.0, min(1.0, (lx - 0.05) / 0.90))
                    ly = max(0.0, min(1.0, ly / 0.90))
                if margin > 0.0:
                    lx = max(0.0, min(1.0, (lx - margin) / span))
                    ly = max(0.0, min(1.0, (ly - margin) / span))
                return lx, ly

            points = [QPointF(*fit.project(_map_lm(point), self.mirror)) for point in observation.landmarks]
            painter.save()
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            if self.board_mode == "pip_board":
                is_light_pip = self._is_light_theme()
                if self.drawing_active:
                    skel_col = QColor(59, 130, 246, 160) if is_light_pip else QColor(96, 165, 250, 175)
                    joint_col = QColor(37, 99, 235, 185) if is_light_pip else QColor(147, 197, 253, 195)
                else:
                    skel_col = QColor(148, 163, 184, 155) if is_light_pip else QColor(203, 213, 225, 118)
                    joint_col = QColor(100, 116, 139, 175) if is_light_pip else QColor(226, 232, 240, 150)
                pen = QPen(skel_col, 1.6 if self.drawing_active else 1.45)
                pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
                painter.setPen(pen)
                for a, b in HAND_EDGES:
                    painter.drawLine(points[a], points[b])
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(joint_col)
                for point in points:
                    painter.drawEllipse(point, 1.8, 1.8)
                if getattr(observation, "two_hands_detected", False):
                    pts2 = [QPointF(*fit.project(point, self.mirror)) for point in observation.secondary_landmarks]
                    painter.setPen(pen)
                    for a, b in HAND_EDGES:
                        painter.drawLine(pts2[a], pts2[b])
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(joint_col)
                    for pt2 in pts2:
                        painter.drawEllipse(pt2, 1.8, 1.8)
            else:
                painter.setPen(QPen(QColor("#47dfcb"), 2))
                for a, b in HAND_EDGES:
                    painter.drawLine(points[a], points[b])
                painter.setBrush(QColor("#47dfcb"))
                for point in points:
                    painter.drawEllipse(point, 2, 2)
                if getattr(observation, "two_hands_detected", False):
                    pts2 = [QPointF(*fit.project(point, self.mirror)) for point in observation.secondary_landmarks]
                    painter.setPen(QPen(QColor("#a855f7"), 1.8))
                    for a, b in HAND_EDGES:
                        painter.drawLine(pts2[a], pts2[b])
                    painter.setBrush(QColor("#a855f7"))
                    for pt2 in pts2:
                        painter.drawEllipse(pt2, 2, 2)
            painter.restore()
        if self.board_mode == "pip_board" and self.image is not None and self.image.width() > 0 and self.image.height() > 0:
            self._paint_pip_camera(painter)
        self._paint_environment_badges(painter)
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
            dwell = max(
                self.toolbar.dwell_progress if self.toolbar is not None else 0.0,
                self.air_dwell_progress,
            )
            draw_cursor(
                painter,
                self.cursor,
                self.drawing,
                self.drawing_active or self.palm_erasing,
                self.toolbar.current_theme if self.toolbar is not None else None,
                dwell,
                pinch_closeness=self.pinch_closeness,
                force_eraser=self.palm_erasing,
                eraser_radius=self.effective_eraser_radius if self.palm_erasing else None,
            )
            if self.show_debug_cursors and self.raw_cursor is not None:
                draw_debug_cursors(painter, self.raw_cursor, self.cursor)
        if self.live_status_text and not self.live_status_dismissed and not self.roi_mode and self.roi_rect is None:
            pal = self._hud_palette()
            painter.save()
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            font = QFont("Segoe UI", 9)
            font.setWeight(QFont.Weight.Medium)
            painter.setFont(font)
            fm = painter.fontMetrics()
            text_w = fm.horizontalAdvance(self.live_status_text)
            pill_w = max(136.0, min(330.0, text_w + 56.0))
            pill_h = 28.0
            px = BOARD_SIZE[0] - pill_w - 16.0
            py = 14.0
            self._draw_hud_pill(painter, QRectF(px, py, pill_w, pill_h), 14.0)
            status_key = str(self.live_status_color or "").lower()
            if status_key in ("", "#94a3b8"):
                dot_col = QColor(pal["muted"])
            elif status_key == "#38bdf8":
                dot_col = QColor(pal["accent"])
            elif status_key == "#22c55e":
                dot_col = QColor("#34d399")
            else:
                dot_col = QColor(self.live_status_color)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(dot_col)
            painter.drawEllipse(QPointF(px + 14.0, py + pill_h * 0.5), 3.5, 3.5)
            painter.setPen(pal["text"])
            painter.drawText(
                QRectF(px + 25.0, py, pill_w - 52.0, pill_h),
                Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                self.live_status_text,
            )
            close_rect = QRectF(px + pill_w - 26.0, py + 2.0, 24.0, pill_h - 4.0)
            self._status_close_rect = close_rect
            painter.setPen(pal["muted"])
            close_font = QFont("Segoe UI", 11)
            close_font.setWeight(QFont.Weight.Normal)
            painter.setFont(close_font)
            painter.drawText(close_rect, Qt.AlignmentFlag.AlignCenter, "×")
            painter.restore()
        else:
            self._status_close_rect = None
        if self.camera_status_pill:
            area = self.toolbar.area if self.toolbar is not None else Fit(0, 0, *BOARD_SIZE)
            pill_w, pill_h = 132.0, 30.0
            px = area.x + area.width - pill_w - 14.0
            py = area.y + 14.0
            pal = self._hud_palette()
            painter.save()
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            self._draw_hud_pill(painter, QRectF(px, py, pill_w, pill_h), 15.0)
            dot_color = QColor("#34d399") if self.camera_pill_active else QColor(pal["muted"])
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(dot_color)
            painter.drawEllipse(QPointF(px + 15, py + pill_h / 2), 3.5, 3.5)
            font = QFont("Segoe UI", 9)
            font.setWeight(QFont.Weight.Medium)
            painter.setFont(font)
            painter.setPen(pal["text"])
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

    def hit_status_close(self, board_point: tuple[float, float]) -> bool:
        if self.live_status_dismissed or self._status_close_rect is None:
            return False
        if self._status_close_rect.contains(QPointF(board_point[0], board_point[1])):
            self.live_status_dismissed = True
            self._status_close_rect = None
            if self.on_status_dismissed is not None:
                self.on_status_dismissed()
            self.update()
            return True
        return False

    def _consume_toolbar(self, board_point: tuple[float, float]) -> bool:
        if self.toolbar is None or self.toolbar.collapsed:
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

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            bp = self._board_point(event.position())
            if bp is not None:
                if self.hit_status_close(bp):
                    self._mouse_captured_by_ui = True
                    event.accept()
                    return
                if self._consume_toolbar(bp):
                    self._mouse_captured_by_ui = True
                    event.accept()
                    return
                if self.focus_overlay_mode == "curtain" and bp[1] >= self.curtain_y - 22.0:
                    self._curtain_dragging = True
                    self.curtain_y = max(60.0, min(BOARD_SIZE[1] - 28.0, bp[1]))
                    self.setCursor(Qt.CursorShape.SizeVerCursor)
                    self.update()
                    event.accept()
                    return
                if not self.roi_mode and self.bg_image is not None and self.bg_image_rect is not None:
                    if self.bg_image_selected:
                        action = self._hit_bg_action(bp)
                        if action == "done":
                            self.set_background_image_selected(False)
                            event.accept()
                            return
                        if action == "clear":
                            self.clear_background_image()
                            if self.on_image_cleared is not None:
                                self.on_image_cleared()
                            event.accept()
                            return
                        hit = self._hit_bg_handle(bp)
                        if hit is not None:
                            self._bg_drag_mode = hit
                            self._bg_drag_start = bp
                            self._bg_drag_orig_rect = QRectF(self.bg_image_rect)
                            self._cursor_for_bg_hit(hit)
                            event.accept()
                            return
                        self.set_background_image_selected(False)
                        event.accept()
                        return
                    if self._can_click_select_bg_image() and self.bg_image_rect.contains(QPointF(bp[0], bp[1])):
                        # If a drawn stroke sits right under the click in select mode, let stroke selection win.
                        stroke_on_top = (
                            self.drawing.tool == "select"
                            and hasattr(self.drawing, "select_at")
                            and self.drawing.select_at(bp) is not None
                        )
                        if not stroke_on_top:
                            if hasattr(self.drawing, "clear_selection"):
                                self.drawing.clear_selection()
                            self.set_background_image_selected(True)
                            self._bg_drag_mode = "move"
                            self._bg_drag_start = bp
                            self._bg_drag_orig_rect = QRectF(self.bg_image_rect)
                            self._cursor_for_bg_hit("move")
                            event.accept()
                            return
                if self._begin_pointer(bp, False, event):
                    return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        bp = self._board_point(event.position())
        if bp is not None:
            if self._curtain_dragging and (event.buttons() & Qt.MouseButton.LeftButton):
                self.curtain_y = max(60.0, min(BOARD_SIZE[1] - 28.0, bp[1]))
                self.setCursor(Qt.CursorShape.SizeVerCursor)
                self.update()
                event.accept()
                return
            if self.focus_overlay_mode == "spotlight":
                self.spotlight_pos = (bp[0], bp[1])
                self.update()
            if self._bg_drag_mode is not None and (event.buttons() & Qt.MouseButton.LeftButton):
                self._update_bg_drag(bp)
                event.accept()
                return
            if event.buttons() & Qt.MouseButton.LeftButton:
                if self._move_pointer(bp, False, event):
                    return
            elif (
                not self._pointer_down
                and not self.live_status_dismissed
                and self._status_close_rect is not None
                and self._status_close_rect.contains(QPointF(bp[0], bp[1]))
            ):
                self.setCursor(Qt.CursorShape.PointingHandCursor)
            elif self.bg_image_selected and not self._pointer_down:
                if self._hit_bg_action(bp) is not None:
                    self.setCursor(Qt.CursorShape.PointingHandCursor)
                else:
                    self._cursor_for_bg_hit(self._hit_bg_handle(bp))
            elif self.drawing.tool == "select" and not self._pointer_down:
                sb = self.drawing.selection_bounds() if hasattr(self.drawing, "selection_bounds") else None
                if sb is not None and sb[0] - 10.0 <= bp[0] <= sb[2] + 10.0 and sb[1] - 10.0 <= bp[1] <= sb[3] + 10.0:
                    self.setCursor(Qt.CursorShape.SizeAllCursor)
                elif (
                    self.bg_image is not None
                    and self.bg_image_rect is not None
                    and self.bg_image_rect.contains(QPointF(bp[0], bp[1]))
                    and (not hasattr(self.drawing, "select_at") or self.drawing.select_at(bp) is None)
                ):
                    self.setCursor(Qt.CursorShape.SizeAllCursor)
                else:
                    self.setCursor(Qt.CursorShape.CrossCursor)
            elif self.focus_overlay_mode == "curtain" and not self._pointer_down and abs(bp[1] - self.curtain_y) <= 22.0:
                self.setCursor(Qt.CursorShape.SizeVerCursor)
            else:
                self.unsetCursor()
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton:
            if self._curtain_dragging:
                self._curtain_dragging = False
                event.accept()
                return
            if self._bg_drag_mode is not None:
                self._bg_drag_mode = None
                self._bg_drag_start = None
                self._bg_drag_orig_rect = None
                if self.on_image_rect_changed is not None:
                    self.on_image_rect_changed(self.bg_image_scale)
                event.accept()
                return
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

    def wheelEvent(self, event):
        if self.focus_overlay_mode == "spotlight":
            delta = event.angleDelta().y()
            if delta != 0:
                step = 18.0 if delta > 0 else -18.0
                self.spotlight_radius = max(70.0, min(380.0, self.spotlight_radius + step))
                self.update()
                event.accept()
                return
        super().wheelEvent(event)

    def keyPressEvent(self, event):
        if (
            self.bg_image is not None
            and self.bg_image_selected
            and event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace)
        ):
            self.clear_background_image()
            if self.on_image_cleared is not None:
                self.on_image_cleared()
            event.accept()
            return
        super().keyPressEvent(event)
