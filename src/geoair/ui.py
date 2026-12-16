from math import ceil, cos, pi, sin
import os
import sys
from pathlib import Path
from queue import Empty, Queue
from threading import Event, Thread
from time import perf_counter_ns
from typing import Literal

from PySide6.QtCore import QEvent, QObject, QPoint, QPointF, QRect, QRectF, QSize, Qt, QTimer, QUrl
from PySide6.QtGui import QBrush, QColor, QConicalGradient, QCursor, QDesktopServices, QFont, QFontMetrics, QIcon, QKeySequence, QLinearGradient, QPainter, QPainterPath, QPen, QPixmap, QShortcut
from PySide6.QtWidgets import (
    QAbstractButton, QAbstractSpinBox, QApplication, QBoxLayout, QButtonGroup, QCheckBox, QColorDialog, QComboBox, QDialog, QDoubleSpinBox, QFileDialog, QFrame,
    QGridLayout, QGroupBox, QHBoxLayout, QInputDialog, QLabel, QLineEdit, QMainWindow, QMessageBox, QProgressBar, QPushButton,
    QMenu, QProxyStyle, QScrollArea, QSizePolicy, QSlider, QSpinBox, QStyle, QTextEdit, QToolButton, QToolTip, QVBoxLayout, QWidget,
)

from .board import BOARD_MODES, BOARD_MODE_LABELS, FOCUS_OVERLAY_LABELS, FOCUS_OVERLAY_ORDER, Board
from .camera import CameraEngine, CameraFormat, list_cameras
from .config import APP_ICON_ICO, APP_ICON_PNG, APP_VERSION, BOARD_SIZE, MODEL_PATH, TRACKING_GAP_NS
from .drawing import StrokeEngine
from .geometry import Fit, is_open_palm
from .filtering import SMOOTHING_PRESETS
from .gestures import (
    BOTTOM_EDGE_MARGIN, BRIEF_LOSS_NS, DEFAULT_PINCH_END, DEFAULT_PINCH_START,
    GESTURE_MODES, GESTURE_MODE_LABELS, GestureEngine, PenEvent, PinchCalibrator,
)
from .icons import tool_icon
from .math_engine import (
    EquationParseError, MathCoordinateSystem, analyze_function_key_points,
    detect_parameters, format_pretty_math, parse_equation,
    parse_parametric_equation, render_handwriting_roi_bw, sample_equation,
)
from .math_engine.panel import EquationPanel
from .math_engine.worker import OcrWorker
from .environment import TwoHandZoomController, assess_environment
from .pages import PageManager, export_pages_to_pdf, render_page_thumbnail, render_pdf_to_qimages
from .autosave import AUTOSAVE_FILENAME, clear_autosave, has_recoverable_autosave, write_autosave
from .help_dialog import HelpGuideDialog
from .project_io import load_project, save_project
from .recorder import (
    DEFAULT_RECORDING_QUALITY,
    RECORDING_QUALITY_PRESETS,
    BoardVideoRecorder,
    list_audio_input_devices,
)
from .pipeline import CameraPipeline
from .profiles import CAMERA_SIZES, DEFAULT_PROFILE, PROFILE_LABELS, PROFILE_ORDER, PROFILES
from .raster import GUIDE_LABELS, GUIDE_ORDER
from .segmentation import CAMERA_BG_MODE_LABELS, CAMERA_BG_MODES
from .settings import (
    DEFAULT_AERO_GLASS,
    DEFAULT_BOTTOM_REACH_CROP,
    DEFAULT_BOTTOM_REACH_PROMPT_SEEN,
    DEFAULT_CAMERA_BG_MODE,
    DEFAULT_DISMISSED_UPDATE_VERSION,
    DEFAULT_DOUBLE_OPEN_CLEAR,
    DEFAULT_SETTINGS_PATH,
    get_finite_number,
    load_settings,
    sanitize_aero_glass,
    sanitize_bottom_reach_crop,
    sanitize_bottom_reach_prompt_seen,
    sanitize_camera_bg_mode,
    sanitize_custom_preset,
    sanitize_dismissed_update_version,
    sanitize_dock_show_labels,
    sanitize_double_open_clear,
    sanitize_record_clean_audio,
    sanitize_record_include_ui,
    sanitize_record_keep_mp3,
    sanitize_record_mic_device,
    sanitize_record_quality,
    save_settings,
)
from .telemetry import ProcessMeter, Telemetry, resident_bytes
from .toolbar import (
    AirToolbar, COLOR_PRESETS, DWELL_NS, PEN_TYPES, SHAPE_PRESETS,
)
from .tracking import (
    DOMINANT_HAND_LABELS,
    DOMINANT_HAND_MODES,
    normalize_dominant_hand,
    require_model,
)
from .updater import UpdateCheckWorker, UpdateInfo

LayoutMode = Literal["studio", "ders", "odak"]
LAYOUT_ORDER: tuple[LayoutMode, ...] = ("studio", "ders", "odak")
LAYOUT_LABELS: dict[LayoutMode, str] = {
    "studio": "Studio",
    "ders": "Ders",
    "odak": "Odak",
}
STUDIO_COLORS = ("#fafafa", "#e4f95b", "#fb923c", "#f472b6")
DERS_COLORS = ("#0f172a", "#e53935", "#1d4ed8")
COLOR_POPOVER_PRESETS: tuple[tuple[str, str], ...] = (
    ("#16a34a", "Yeşil"),
    ("#f97316", "Turuncu"),
    ("#a855f7", "Mor"),
    ("#ec4899", "Pembe"),
    ("#06b6d4", "Turkuaz"),
    ("#eab308", "Sarı"),
    ("#38bdf8", "Açık Mavi"),
    ("#1e293b", "Koyu Lacivert"),
    ("#f8fafc", "Beyaz"),
    ("rainbow", "Gökkuşağı"),
)
DOCK_PEN_WIDTH_PRESETS: tuple[tuple[int, str], ...] = (
    (3, "İnce"),
    (6, "Orta"),
    (12, "Kalın"),
)
DOCK_ERASER_SIZE_PRESETS: tuple[tuple[int, str], ...] = (
    (14, "Küçük"),
    (26, "Orta"),
    (44, "Büyük"),
)
CORE_BOARD_MODES: tuple[str, ...] = ("pip_board", "camera", "chalkboard_green", "chalkboard_dark")
PALM_UI_LOCK_NS = 600_000_000
STUDIO_BOARD_MODES: tuple[tuple[str, str, str], ...] = (
    ("lightboard", "Lightboard", "#22d3ee"),
    ("chroma_green", "Yeşil", "#16a34a"),
    ("chroma_blue", "Mavi", "#2563eb"),
)
BOARD_MODE_HINTS: dict[str, str] = {
    "pip_board": "Tam ekran temiz tahta, kamera köşede küçük kutuda.",
    "camera": "Doğrudan tam ekran kamera görüntüsü üzerine çizim.",
    "chalkboard_green": "Kamera üzerinde klasik okul yeşil tebeşir tahtası.",
    "chalkboard_dark": "Kamera üzerinde yarı saydam koyu sunum tahtası.",
    "lightboard": "Işıklı cam tahta efekti (yüksek kontrastlı sunum).",
    "chroma_green": "OBS / yayın yazılımları için Yeşil Perde (Chroma).",
    "chroma_blue": "OBS / yayın yazılımları için Mavi Perde (Chroma).",
}
InputMode = Literal["hybrid", "pointer_only", "camera_only"]
INPUT_MODES: tuple[InputMode, ...] = ("hybrid", "pointer_only", "camera_only")
INPUT_MODE_LABELS: dict[InputMode, str] = {
    "hybrid": "Hibrit (Kamera + Fare/Kalem)",
    "pointer_only": "Yalnızca Fare/Kalem",
    "camera_only": "Yalnızca Kamera",
}

_RECOGNIZED_TR = {
    "line": "Doğru Parçası",
    "triangle": "Üçgen",
    "square": "Kare",
    "rect": "Dikdörtgen",
    "circle": "Çember",
    "ellipse": "Elips",
}
SYNC_FALLBACK_NS = 150_000_000


class ColorSwatchButton(QPushButton):
    """QPainter tabanlı pürüzsüz (anti-aliased) dairesel renk noktası."""

    def __init__(
        self,
        color_hex: str = "#1D1D1F",
        *,
        is_rainbow: bool = False,
        is_plus: bool = False,
        is_wheel: bool = False,
        parent=None,
    ):
        super().__init__(parent)
        self._swatch_color = color_hex
        self._is_rainbow = is_rainbow
        self._is_plus = is_plus
        self._is_wheel = is_wheel
        self._selected = False
        self._center_color: str | None = None
        self._ring_color = "#007AFF"
        self._idle_ring_color = "rgba(29, 29, 31, 64)"
        self._plus_fg = "#1D1D1F"
        self.setFlat(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setStyleSheet("QPushButton { background: transparent; border: none; padding: 0; outline: none; }")

    def set_swatch(
        self,
        color_hex: str | None = None,
        *,
        selected: bool = False,
        ring_color: str = "#007AFF",
        idle_ring_color: str = "#8E8E93",
        plus_fg: str | None = None,
        center_color: str | None = None,
    ):
        if color_hex is not None:
            self._swatch_color = color_hex
        self._selected = bool(selected)
        self._ring_color = ring_color
        self._idle_ring_color = idle_ring_color
        if plus_fg is not None:
            self._plus_fg = plus_fg
        self._center_color = center_color
        self.update()

    @staticmethod
    def _parse_qcolor(spec: str) -> QColor:
        if spec.startswith("rgba(") and spec.endswith(")"):
            parts = [p.strip() for p in spec[5:-1].split(",")]
            if len(parts) == 4:
                return QColor(int(parts[0]), int(parts[1]), int(parts[2]), int(parts[3]))
        return QColor(spec)

    def paintEvent(self, event):
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            w, h = float(self.width()), float(self.height())
            cx, cy = w * 0.5, h * 0.5
            r_outer = min(w, h) * 0.5 - 1.5

            if self._is_wheel:
                if self._selected:
                    painter.setPen(QPen(self._parse_qcolor(self._ring_color), 2.2))
                    painter.setBrush(Qt.BrushStyle.NoBrush)
                    painter.drawEllipse(QPointF(cx, cy), r_outer, r_outer)
                    r_wheel = max(4.0, r_outer - 3.0)
                else:
                    r_wheel = r_outer
                grad = QConicalGradient(cx, cy, 90.0)
                grad.setColorAt(0.00, QColor("#EF4444"))
                grad.setColorAt(0.17, QColor("#F97316"))
                grad.setColorAt(0.33, QColor("#EAB308"))
                grad.setColorAt(0.50, QColor("#22C55E"))
                grad.setColorAt(0.67, QColor("#0EA5E9"))
                grad.setColorAt(0.83, QColor("#A855F7"))
                grad.setColorAt(1.00, QColor("#EF4444"))
                ring_w = max(3.0, r_wheel * 0.36)
                painter.setPen(QPen(QBrush(grad), ring_w))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawEllipse(QPointF(cx, cy), r_wheel - ring_w * 0.5, r_wheel - ring_w * 0.5)
                if self._selected and self._center_color:
                    r_dot = max(2.8, r_wheel - ring_w - 0.8)
                    if str(self._center_color).lower() == "rainbow":
                        painter.setBrush(grad)
                    else:
                        painter.setBrush(QColor(self._center_color))
                    painter.setPen(QPen(self._parse_qcolor(self._idle_ring_color), 0.8))
                    painter.drawEllipse(QPointF(cx, cy), r_dot, r_dot)
                return

            if self._is_plus:
                painter.setPen(QPen(self._parse_qcolor(self._idle_ring_color), 1.4))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawEllipse(QPointF(cx, cy), r_outer, r_outer)
                plus_pen = QPen(self._parse_qcolor(self._plus_fg), 1.8)
                plus_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
                painter.setPen(plus_pen)
                arm = r_outer * 0.42
                painter.drawLine(QPointF(cx - arm, cy), QPointF(cx + arm, cy))
                painter.drawLine(QPointF(cx, cy - arm), QPointF(cx, cy + arm))
                return

            if self._selected:
                ring_pen = QPen(self._parse_qcolor(self._ring_color), 2.2)
                painter.setPen(ring_pen)
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawEllipse(QPointF(cx, cy), r_outer, r_outer)
                r_fill = max(3.0, r_outer - 3.2)
            else:
                r_fill = r_outer

            if self._is_rainbow:
                grad = QConicalGradient(cx, cy, 90.0)
                grad.setColorAt(0.00, QColor("#EF4444"))
                grad.setColorAt(0.17, QColor("#F97316"))
                grad.setColorAt(0.33, QColor("#EAB308"))
                grad.setColorAt(0.50, QColor("#22C55E"))
                grad.setColorAt(0.67, QColor("#0EA5E9"))
                grad.setColorAt(0.83, QColor("#A855F7"))
                grad.setColorAt(1.00, QColor("#EF4444"))
                painter.setBrush(grad)
            else:
                painter.setBrush(QColor(self._swatch_color))

            if self._selected:
                painter.setPen(Qt.PenStyle.NoPen)
            else:
                painter.setPen(QPen(self._parse_qcolor(self._idle_ring_color), 1.0))
            painter.drawEllipse(QPointF(cx, cy), r_fill, r_fill)
        finally:
            painter.end()


class AirCursorOverlay(QWidget):
    """Transparent click-through overlay that draws the fingertip cursor & 600ms dwell ring above floating UI."""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._pos: QPoint | None = None
        self._dwell: float = 0.0
        self._hovering_btn: bool = False
        self.hide()

    def clear(self):
        self.set_state(None)

    def set_state(self, pos: QPoint | None, dwell: float = 0.0, hovering_btn: bool = False):
        if pos is None:
            if self.isVisible():
                self._pos = None
                self._dwell = 0.0
                self._hovering_btn = False
                self.hide()
            return
        self._pos = pos
        self._dwell = max(0.0, min(1.0, dwell))
        self._hovering_btn = hovering_btn
        if not self.isVisible():
            self.show()
        self.raise_()
        self.update()

    def paintEvent(self, event):
        if self._pos is None:
            return
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        x, y = float(self._pos.x()), float(self._pos.y())
        ring_r = 16.0 if self._hovering_btn else 11.0

        # Soft halo
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(37, 99, 235, 38) if self._hovering_btn else QColor(56, 189, 248, 32))
        p.drawEllipse(QRectF(x - ring_r, y - ring_r, ring_r * 2, ring_r * 2))

        # Dwell progress arc (0.0 -> 1.0)
        if self._dwell > 0.02:
            pen = QPen(QColor("#2563eb"), 3.2)
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            arc_r = ring_r + 2.0
            p.drawArc(
                QRectF(x - arc_r, y - arc_r, arc_r * 2, arc_r * 2),
                90 * 16,
                -int(round(self._dwell * 360 * 16)),
            )

        # Crisp center fingertip dot
        p.setPen(QPen(QColor("#ffffff"), 2.0))
        p.setBrush(QColor("#2563eb") if self._hovering_btn else QColor("#0ea5e9"))
        p.drawEllipse(QRectF(x - 5.0, y - 5.0, 10.0, 10.0))
        p.end()


class ThicknessSlider(QSlider):
    """Modern pill slider supporting both instant click-to-jump and smooth press-and-hold drag."""

    def __init__(self, orientation=Qt.Orientation.Horizontal, parent=None):
        super().__init__(orientation, parent)
        self._dragging = False
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def _value_from_x(self, x: float) -> int:
        span = max(1.0, float(self.width() - 18))
        ratio = max(0.0, min(1.0, (x - 9.0) / span))
        return int(round(self.minimum() + ratio * (self.maximum() - self.minimum())))

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self.orientation() == Qt.Orientation.Horizontal:
            self._dragging = True
            self.setValue(self._value_from_x(event.position().x()))
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._dragging and (event.buttons() & Qt.MouseButton.LeftButton) and self.orientation() == Qt.Orientation.Horizontal:
            self.setValue(self._value_from_x(event.position().x()))
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self._dragging:
            self._dragging = False
            self.setValue(self._value_from_x(event.position().x()))
            event.accept()
            return
        super().mouseReleaseEvent(event)


class FloatingDock(QFrame):
    """Draggable floating toolbar that automatically switches to vertical orientation on left/right edges."""

    def __init__(self, parent: QWidget, on_orientation_changed=None, on_moved=None):
        super().__init__(parent)
        self.orientation: Literal["horizontal", "vertical"] = "horizontal"
        self.dock_edge: str = "bottom"
        self.free_ratio: tuple[float, float] = (0.5, 0.92)
        self._dragging: bool = False
        self._drag_offset: QPoint = QPoint()
        self._on_orientation_changed = on_orientation_changed
        self._on_moved = on_moved

        self.box_layout = QBoxLayout(QBoxLayout.Direction.LeftToRight, self)
        self.box_layout.setContentsMargins(12, 8, 12, 8)
        self.box_layout.setSpacing(6)

        self.grip = QLabel("⋮⋮")
        self.grip.setObjectName("DockGrip")
        self.grip.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.grip.setCursor(Qt.CursorShape.SizeAllCursor)
        self.grip.setToolTip("Sürükleyerek istediğin yere taşı (sol veya sağ kenarda otomatik dikey olur)")
        self.grip.setFixedSize(20, 32)
        self.box_layout.addWidget(self.grip)

    def set_orientation(self, orientation: Literal["horizontal", "vertical"]):
        if orientation == self.orientation:
            return
        self.orientation = orientation
        if orientation == "vertical":
            self.box_layout.setDirection(QBoxLayout.Direction.TopToBottom)
            self.box_layout.setContentsMargins(8, 10, 8, 10)
            self.box_layout.setSpacing(4)
            self.grip.setText("⋯")
            self.grip.setFixedSize(64, 16)
        else:
            self.box_layout.setDirection(QBoxLayout.Direction.LeftToRight)
            self.box_layout.setContentsMargins(12, 8, 12, 8)
            self.box_layout.setSpacing(6)
            self.grip.setText("⋮⋮")
            self.grip.setFixedSize(20, 32)
        if self._on_orientation_changed is not None:
            self._on_orientation_changed(orientation)

    def _is_drag_origin(self, pos: QPoint) -> bool:
        child = self.childAt(pos)
        if child is None or child is self.grip:
            return True
        cur = child
        while cur is not None and cur is not self:
            if isinstance(cur, QAbstractButton):
                return False
            cur = cur.parentWidget()
        return True

    def mousePressEvent(self, event):
        if event.button() == Qt.MouseButton.LeftButton and self._is_drag_origin(event.position().toPoint()):
            self._dragging = True
            self._drag_offset = event.globalPosition().toPoint() - self.pos()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            self.raise_()
            event.accept()
            return
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event):
        if self._dragging and (event.buttons() & Qt.MouseButton.LeftButton):
            parent = self.parentWidget()
            if parent is None:
                return
            pw, ph = max(320, parent.width()), max(240, parent.height())
            new_pos = event.globalPosition().toPoint() - self._drag_offset
            cx = new_pos.x() + self.width() * 0.5

            # Auto-switch between vertical (left/right edges) and horizontal (top/bottom/center)
            edge_zone = 96
            if cx <= edge_zone:
                if self.orientation != "vertical":
                    self.set_orientation("vertical")
                    self._drag_offset = QPoint(self.width() // 2, min(self._drag_offset.y(), self.height() // 2))
                    new_pos = event.globalPosition().toPoint() - self._drag_offset
                self.dock_edge = "left"
            elif cx >= pw - edge_zone:
                if self.orientation != "vertical":
                    self.set_orientation("vertical")
                    self._drag_offset = QPoint(self.width() // 2, min(self._drag_offset.y(), self.height() // 2))
                    new_pos = event.globalPosition().toPoint() - self._drag_offset
                self.dock_edge = "right"
            else:
                if self.orientation != "horizontal":
                    self.set_orientation("horizontal")
                    self._drag_offset = QPoint(self.width() // 2, self.height() // 2)
                    new_pos = event.globalPosition().toPoint() - self._drag_offset
                self.dock_edge = "free"

            top_min = 66
            nx = max(12, min(pw - self.width() - 12, new_pos.x()))
            ny = max(top_min, min(ph - self.height() - 12, new_pos.y()))
            self.move(nx, ny)
            self.free_ratio = (
                (nx + self.width() * 0.5) / max(1.0, float(pw)),
                (ny + self.height() * 0.5) / max(1.0, float(ph)),
            )
            event.accept()
            return
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event):
        if self._dragging and event.button() == Qt.MouseButton.LeftButton:
            self._dragging = False
            self.unsetCursor()
            parent = self.parentWidget()
            if parent is not None:
                pw, ph = max(320, parent.width()), max(240, parent.height())
                if self.dock_edge == "left":
                    ny = max(68, min(ph - self.height() - 14, self.y()))
                    self.move(14, ny)
                elif self.dock_edge == "right":
                    ny = max(68, min(ph - self.height() - 14, self.y()))
                    self.move(max(14, pw - self.width() - 14), ny)
                else:
                    if self.y() <= 92:
                        self.dock_edge = "top"
                        self.move(max(14, (pw - self.width()) // 2), 68)
                    elif self.y() + self.height() >= ph - 48:
                        self.dock_edge = "bottom"
                        self.move(max(14, (pw - self.width()) // 2), max(68, ph - self.height() - 16))
                    else:
                        self.dock_edge = "free"
                self.free_ratio = (
                    (self.x() + self.width() * 0.5) / max(1.0, float(pw)),
                    (self.y() + self.height() * 0.5) / max(1.0, float(ph)),
                )
            if self._on_moved is not None:
                self._on_moved()
            event.accept()
            return
        super().mouseReleaseEvent(event)


UI_THEME_ORDER: tuple[str, ...] = ("goodnotes_light", "apple_dark", "notion_dark")
DEFAULT_UI_THEME: str = "goodnotes_light"
UI_THEME_LABELS: dict[str, str] = {
    "goodnotes_light": "GoodNotes Açık",
    "apple_dark": "Procreate Koyu",
    "notion_dark": "Notion Karanlık",
}
UI_THEME_DESCRIPTIONS: dict[str, str] = {
    "goodnotes_light": "Sıcak kâğıt zemin ve sade beyaz kapsüller (Varsayılan)",
    "apple_dark": "Apple / Procreate çizgisinde nötr grafit koyu",
    "notion_dark": "Mavi alt tonu olmayan sıcak mat kömür yüzeyler",
}
UI_THEME_SWATCHES: dict[str, tuple[str, str, str]] = {
    "apple_dark": ("#141416", "#222224", "#0A84FF"),
    "notion_dark": ("#191919", "#202020", "#D4D3CE"),
    "goodnotes_light": ("#F3F2EE", "#FFFFFF", "#007AFF"),
}


def _normalize_ui_theme(value: object) -> str:
    if isinstance(value, bool):
        return "goodnotes_light" if value else "apple_dark"
    if isinstance(value, str):
        key = value.strip().lower()
        if key in ("apple_dark", "dark", "procreate", "procreate_dark"):
            return "apple_dark"
        if key in ("notion_dark", "notion"):
            return "notion_dark"
        if key in ("goodnotes_light", "light", "goodnotes"):
            return "goodnotes_light"
    return DEFAULT_UI_THEME


class _SwitchToggleButton(QPushButton):
    def __init__(self, text: str = "", parent=None):
        super().__init__(text, parent)
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)

    def paintEvent(self, event):
        super().paintEvent(event)
        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            checked = self.isChecked()
            fg_col = self.palette().color(self.foregroundRole())
            is_dark = fg_col.lightness() > 140
            h = float(self.height())
            w = float(self.width())
            tw, th = 34.0, 18.0
            tx = w - tw - 10.0
            ty = (h - th) * 0.5
            track_rect = QRectF(tx, ty, tw, th)
            if checked:
                track_col = QColor("#34C759")
                status_txt = "A\u00e7\u0131k"
                status_col = QColor("#30D158") if is_dark else QColor("#15803D")
            else:
                track_col = QColor(120, 120, 128, 125 if is_dark else 85)
                status_txt = "Kapal\u0131"
                status_col = QColor(170, 175, 185, 200) if is_dark else QColor(100, 116, 139, 210)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(track_col)
            painter.drawRoundedRect(track_rect, th * 0.5, th * 0.5)
            knob_d = th - 4.0
            kx = (tx + tw - knob_d - 2.0) if checked else (tx + 2.0)
            ky = ty + 2.0
            painter.setBrush(QColor("#FFFFFF"))
            painter.drawEllipse(QRectF(kx, ky, knob_d, knob_d))
            painter.setPen(status_col)
            f = QFont(self.font())
            f.setPointSizeF(9.5)
            f.setWeight(QFont.Weight.DemiBold if checked else QFont.Weight.Medium)
            painter.setFont(f)
            painter.drawText(QRectF(tx - 48.0, 0.0, 42.0, h), Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, status_txt)
        finally:
            painter.end()


def _is_light_ui_theme(value: object) -> bool:
    return _normalize_ui_theme(value) == "goodnotes_light"


def _build_qss(light: bool | str = "apple_dark", aero_glass: bool = False) -> str:
    # Self-contained normalization so standalone AST tests can exec _build_qss directly.
    if isinstance(light, bool):
        theme_key = "goodnotes_light" if light else "apple_dark"
    elif isinstance(light, str):
        _k = light.strip().lower()
        if _k in ("goodnotes_light", "light", "goodnotes"):
            theme_key = "goodnotes_light"
        elif _k in ("notion_dark", "notion"):
            theme_key = "notion_dark"
        else:
            theme_key = "apple_dark"
    else:
        theme_key = "apple_dark"

    if theme_key == "goodnotes_light":
        # GoodNotes + Apple Açık (Warm Paper + White Capsules)
        bg, panel, card, elevated = "#F3F2EE", "#FFFFFF", "#F2F1EC", "#E8E6DF"
        border, border_strong = "rgba(29, 29, 31, 24)", "rgba(29, 29, 31, 48)"
        text, muted = "#1D1D1F", "#6E6E73"
        accent, accent_bg, accent_fg = "#007AFF", "rgba(0, 122, 255, 24)", "#0066D6"
        accent_btn_fg = "#FFFFFF"
        accent_border = "rgba(0, 122, 255, 86)"
        badge_bg, badge_fg = "#1D1D1F", "#FFFFFF"
        track_bg, seg_active_bg = "#ECEAE4", "#FFFFFF"
        hover, sep_color = "#EAE8E1", "rgba(29, 29, 31, 20)"
        danger_fg, danger_hover = "#D70015", "rgba(215, 0, 21, 18)"
        air_bg, air_border, air_fg = "rgba(0, 122, 255, 32)", "#007AFF", "#0055B3"
        toast_bg, toast_fg, toast_border = "rgba(29, 29, 31, 232)", "#F5F5F7", "rgba(255, 255, 255, 32)"
        onb_bg, onb_strip = "#FFFFFF", "#F7F6F3"
        onb_border, onb_sep = "rgba(29, 29, 31, 26)", "rgba(29, 29, 31, 22)"
        onb_text, onb_sub = "#1D1D1F", "#6E6E73"
        onb_btn_bg, onb_btn_fg, onb_btn_hover = "#007AFF", "#FFFFFF", "#0066D6"
    elif theme_key == "notion_dark":
        # Notion Koyu (Warm Neutral Stone, sıfır mavi alt ton)
        bg, panel, card, elevated = "#191919", "#202020", "#282828", "#323232"
        border, border_strong = "rgba(255, 255, 255, 20)", "rgba(255, 255, 255, 40)"
        text, muted = "#EBEBEA", "#8A8A86"
        accent, accent_bg, accent_fg = "#D4D3CE", "rgba(255, 255, 255, 24)", "#FFFFFF"
        accent_btn_fg = "#191919"
        accent_border = "rgba(255, 255, 255, 52)"
        badge_bg, badge_fg = "#323232", "#EBEBEA"
        track_bg, seg_active_bg = "#1D1D1D", "#2E2E2E"
        hover, sep_color = "#2E2E2E", "rgba(255, 255, 255, 18)"
        danger_fg, danger_hover = "#E06C65", "rgba(224, 108, 101, 32)"
        air_bg, air_border, air_fg = "rgba(235, 235, 234, 38)", "#EBEBEA", "#FFFFFF"
        toast_bg, toast_fg, toast_border = "rgba(32, 32, 32, 240)", "#EBEBEA", "rgba(255, 255, 255, 28)"
        onb_bg, onb_strip = "#202020", "#262626"
        onb_border, onb_sep = "rgba(255, 255, 255, 24)", "rgba(255, 255, 255, 20)"
        onb_text, onb_sub = "#EBEBEA", "#9B9A97"
        onb_btn_bg, onb_btn_fg, onb_btn_hover = "#D4D3CE", "#191919", "#E2E1DC"
    else:
        # Apple + Procreate Koyu (macOS Graphite / iPadOS Studio Matte — Varsayılan)
        bg, panel, card, elevated = "#141416", "#222224", "#2B2B2E", "#36363A"
        border, border_strong = "rgba(255, 255, 255, 22)", "rgba(255, 255, 255, 44)"
        text, muted = "#F5F5F7", "#8E8E93"
        accent, accent_bg, accent_fg = "#0A84FF", "rgba(10, 132, 255, 36)", "#FFFFFF"
        accent_btn_fg = "#FFFFFF"
        accent_border = "rgba(10, 132, 255, 118)"
        badge_bg, badge_fg = "#36363A", "#F5F5F7"
        track_bg, seg_active_bg = "#1C1C1E", "#323236"
        hover, sep_color = "#323236", "rgba(255, 255, 255, 20)"
        danger_fg, danger_hover = "#FF453A", "rgba(255, 69, 58, 32)"
        air_bg, air_border, air_fg = "rgba(10, 132, 255, 52)", "#0A84FF", "#FFFFFF"
        toast_bg, toast_fg, toast_border = "rgba(34, 34, 36, 240)", "#F5F5F7", "rgba(255, 255, 255, 30)"
        onb_bg, onb_strip = "#222224", "#2A2A2D"
        onb_border, onb_sep = "rgba(255, 255, 255, 26)", "rgba(255, 255, 255, 22)"
        onb_text, onb_sub = "#F5F5F7", "#98989D"
        onb_btn_bg, onb_btn_fg, onb_btn_hover = "#0A84FF", "#FFFFFF", "#0070E0"

    glass_panel_bg = "transparent" if aero_glass else panel
    glass_panel_border = "none" if aero_glass else f"1px solid {border}"
    glass_onb_bg = "transparent" if aero_glass else onb_bg
    glass_onb_border = "none" if aero_glass else f"1px solid {onb_border}"
    glass_drawer_inner_bg = "transparent" if aero_glass else panel
    fab_bg = (
        ("rgba(255, 255, 255, 205)" if theme_key == "goodnotes_light" else "rgba(38, 38, 42, 185)")
        if aero_glass else panel
    )
    fab_hover_bg = (
        ("rgba(244, 243, 239, 232)" if theme_key == "goodnotes_light" else "rgba(56, 56, 62, 215)")
        if aero_glass else hover
    )
    if theme_key == "goodnotes_light":
        muted_readable = "#1e293b" if aero_glass else "#475569"
    else:
        muted_readable = "#dde3ee" if aero_glass else "#b8c1d1"

    return f"""
    QMainWindow, QWidget#RootSurface {{
        background-color: {bg};
        color: {text};
        font-family: "Segoe UI Variable Text", "Segoe UI", "Inter", sans-serif;
        font-size: 12.5px;
        font-weight: 500;
    }}
    QFrame#HeaderBar {{
        background-color: transparent;
        border: none;
    }}
    QFrame#BrandCard {{
        background-color: {panel};
        border: 1px solid {border};
        border-radius: 18px;
    }}
    QLabel#BrandBadge {{
        background-color: {badge_bg};
        color: {badge_fg};
        border-radius: 9px;
        font-size: 14px;
        font-weight: 700;
    }}
    QFrame#HeaderDivider, QFrame#DockSep {{
        background-color: {sep_color};
        border: none;
    }}
    QFrame#ModeTrack {{
        background-color: {track_bg};
        border: none;
        border-radius: 11px;
    }}
    QPushButton#ModeSegBtn {{
        background-color: transparent;
        color: {muted};
        border: none;
        border-radius: 9px;
        padding: 5px 14px;
        font-size: 12.5px;
        font-weight: 600;
        outline: none;
    }}
    QPushButton#ModeSegBtn:hover {{
        color: {text};
    }}
    QPushButton#ModeSegBtn:checked {{
        background-color: {seg_active_bg};
        color: {text};
        border: 1px solid {border};
        font-weight: 600;
    }}
    QPushButton#HeaderPill, QPushButton#CamPill {{
        background-color: {panel};
        color: {text};
        border: 1px solid {border};
        border-radius: 14px;
        padding: 6px 14px;
        font-size: 12.5px;
        font-weight: 600;
        outline: none;
    }}
    QPushButton#HeaderPill[themeToggle="true"] {{
        padding: 0px 14px 0px 12px;
        text-align: center;
    }}
    QPushButton#HeaderPill:hover, QPushButton#CamPill:hover {{
        background-color: {hover};
    }}
    QPushButton#CamPill[camState="off"] {{
        background-color: {accent};
        color: {accent_btn_fg};
        border: 1px solid transparent;
        font-weight: 600;
    }}
    QPushButton#CamPill[camState="off"]:hover {{
        background-color: {elevated};
        color: {text};
        border: 1px solid {border_strong};
    }}
    QPushButton#CamPill[camState="on"] {{
        background-color: {danger_fg};
        color: #ffffff;
        border: 1px solid transparent;
        font-weight: 600;
    }}
    QPushButton#CamPill[camState="on"]:hover {{
        background-color: #b91c1c;
    }}
    QPushButton#HeaderPill:checked {{
        background-color: {elevated};
        color: {text};
        border: 1px solid {border_strong};
    }}
    QPushButton#TimerMiniBtn {{
        background-color: {panel};
        color: {text};
        border: 1px solid {border};
        border-radius: 12px;
        padding: 0px 9px;
        font-size: 12px;
        font-weight: 600;
        outline: none;
    }}
    QPushButton#TimerMiniBtn:hover {{
        background-color: {hover};
    }}
    QPushButton#TimerIconBtn {{
        background-color: {panel};
        color: {text};
        border: 1px solid {border};
        border-radius: 12px;
        padding: 0px;
        font-size: 14px;
        font-weight: 600;
        outline: none;
    }}
    QPushButton#TimerIconBtn:hover {{
        background-color: {hover};
    }}
    QPushButton#PageToggleBtn {{
        background-color: {card};
        color: {text};
        border: 1px solid {border};
        border-radius: 10px;
        padding: 0px 10px;
        font-size: 12px;
        font-weight: 600;
        outline: none;
    }}
    QPushButton#PageToggleBtn:hover {{
        background-color: {hover};
        border: 1px solid {border_strong};
    }}
    QFrame#PageDrawer {{
        background-color: {glass_panel_bg};
        border: {glass_panel_border};
        border-radius: 18px;
    }}
    QFrame#PageThumbCard {{
        background-color: {card};
        border: 1px solid {border};
        border-radius: 11px;
    }}
    QFrame#PageThumbCard:hover {{
        background-color: {hover};
    }}
    QFrame#PageThumbCard[active="true"] {{
        background-color: {accent_bg};
        border: 1.5px solid {accent_border};
    }}
    QPushButton#PageThumbClickBtn {{
        background: transparent;
        border: none;
        padding: 0px;
        outline: none;
    }}
    QPushButton#PageCardActionBtn {{
        background-color: transparent;
        color: {muted};
        border: 1px solid transparent;
        border-radius: 7px;
        padding: 0px;
        font-size: 13px;
        outline: none;
    }}
    QPushButton#PageCardActionBtn:hover {{
        background-color: {hover};
        color: {text};
        border: 1px solid {border};
    }}
    QPushButton#PageCardDelBtn {{
        background-color: transparent;
        color: {muted};
        border: 1px solid transparent;
        border-radius: 7px;
        padding: 0px;
        font-size: 13px;
        outline: none;
    }}
    QPushButton#PageCardDelBtn:hover {{
        background-color: {danger_hover};
        color: {danger_fg};
        border: 1px solid {danger_fg};
    }}
    QPushButton#PageCardDelBtn:disabled {{
        color: {muted};
    }}
    QFrame#DersBar {{
        background-color: transparent;
        border: none;
    }}
    QFrame#DockIsland {{
        background-color: {glass_panel_bg};
        border: {glass_panel_border};
        border-radius: 24px;
    }}
    QFrame#TopToolsBar {{
        background-color: {glass_panel_bg};
        border: {glass_panel_border};
        border-radius: 18px;
    }}
    QToolButton#TopToolBtn {{
        background-color: transparent;
        color: {text};
        border: 1px solid transparent;
        border-radius: 12px;
        padding: 4px 10px;
        font-size: 11.5px;
        font-weight: 600;
        outline: none;
    }}
    QToolButton#TopToolBtn:hover {{
        background-color: {hover};
    }}
    QToolButton#TopToolBtn:checked {{
        background-color: {accent_bg};
        color: {accent_fg};
        border: 1px solid {accent_border};
        font-weight: 600;
    }}
    QLabel#DockGrip {{
        color: {muted};
        font-size: 14px;
        font-weight: 600;
        background: transparent;
    }}
    QToolButton#DockToolBtn {{
        background-color: transparent;
        color: {text};
        border: 1px solid transparent;
        border-radius: 14px;
        padding: 4px 2px;
        font-size: 10.5px;
        font-weight: 600;
        outline: none;
    }}
    QToolButton#DockToolBtn:hover {{
        background-color: {hover};
    }}
    QToolButton#DockToolBtn:checked {{
        background-color: {accent_bg};
        color: {accent_fg};
        border: 1px solid {accent_border};
        font-weight: 600;
    }}
    QToolButton#DockToolBtn::menu-indicator {{
        image: none;
        width: 0px;
    }}
    QToolButton#DockDangerBtn {{
        background-color: transparent;
        color: {danger_fg};
        border: 1px solid transparent;
        border-radius: 14px;
        padding: 4px 2px;
        font-size: 10px;
        font-weight: 500;
        outline: none;
    }}
    QToolButton#DockDangerBtn:hover {{
        background-color: {danger_hover};
    }}
    QFrame#WidthTrack {{
        background-color: transparent;
        border: none;
    }}
    QSlider#ThicknessSlider {{
        background-color: transparent;
    }}
    QSlider#ThicknessSlider::groove:horizontal {{
        height: 6px;
        background: {track_bg};
        border: 1px solid {border};
        border-radius: 3px;
    }}
    QSlider#ThicknessSlider::sub-page:horizontal {{
        background: {accent};
        border-radius: 3px;
    }}
    QSlider#ThicknessSlider::handle:horizontal {{
        background: {text};
        border: 2px solid {panel};
        width: 15px;
        height: 15px;
        margin: -5px 0;
        border-radius: 8px;
    }}
    QSlider#ThicknessSlider::handle:horizontal:hover {{
        background: {accent};
    }}
    QFrame#ZoomPill {{
        background-color: {track_bg};
        border: 1px solid {border};
        border-radius: 10px;
    }}
    QPushButton#ZoomSegBtn {{
        background-color: transparent;
        color: {text};
        border: none;
        border-radius: 8px;
        padding: 4px 8px;
        font-size: 11px;
        font-weight: 500;
    }}
    QPushButton#ZoomSegBtn:hover {{
        background-color: {hover};
    }}
    QToolButton#DotBtn {{
        background-color: transparent;
        color: {muted};
        border: none;
        border-radius: 12px;
        padding: 3px 4px;
        font-size: 9.5px;
        font-weight: 600;
        outline: none;
    }}
    QToolButton#DotBtn:hover {{
        background-color: {hover};
        color: {text};
    }}
    QToolButton#DotBtn:checked {{
        background-color: {seg_active_bg};
        color: {text};
        font-weight: 700;
    }}
    QToolButton#DockThicknessDot {{
        background-color: transparent;
        border: 1.5px solid transparent;
        border-radius: 13px;
        padding: 0px;
        outline: none;
    }}
    QToolButton#DockThicknessDot:hover {{
        background-color: {hover};
    }}
    QToolButton#DockThicknessDot:checked {{
        background-color: {accent_bg};
        border: 1.5px solid {accent};
    }}
    QToolButton#DockThicknessBtn {{
        background-color: transparent;
        color: {text};
        border: 1px solid transparent;
        border-radius: 14px;
        padding: 4px 2px;
        font-size: 10.5px;
        font-weight: 600;
        outline: none;
    }}
    QToolButton#DockThicknessBtn:hover {{
        background-color: {hover};
    }}
    QToolButton#DockThicknessBtn:checked {{
        background-color: {accent_bg};
        color: {accent_fg};
        border: 1px solid {accent_border};
        font-weight: 600;
    }}
    QToolButton#ThickPresetBtn {{
        background-color: {track_bg};
        color: {text};
        border: 1px solid {border};
        border-radius: 12px;
        padding: 6px 8px;
        font-size: 11px;
        font-weight: 500;
        outline: none;
    }}
    QToolButton#ThickPresetBtn:hover {{
        background-color: {hover};
        border: 1px solid {border_strong};
    }}
    QToolButton#ThickPresetBtn:checked {{
        background-color: {accent_bg};
        color: {accent_fg};
        border: 1.5px solid {accent};
        font-weight: 600;
    }}
    QPushButton[airHover="true"], QToolButton[airHover="true"] {{
        background-color: {air_bg};
        color: {air_fg};
        border: 1.5px solid {air_border};
    }}
    QPushButton::menu-indicator {{
        image: none;
        width: 0px;
    }}
    QFrame#StudioRail, QFrame#StudioInspector, QFrame#SettingsDrawer {{
        background-color: {panel};
        border: 1px solid {border};
    }}
    QFrame#StudioRail {{
        border-top: none; border-bottom: none; border-left: none;
    }}
    QFrame#StudioInspector {{
        border-top: none; border-bottom: none; border-right: none;
    }}
    QFrame#SettingsDrawer, QWidget#SettingsDrawerContent, QScrollArea#SettingsScroll {{
        background-color: {glass_drawer_inner_bg};
        color: {text};
    }}
    QFrame#DockPopover {{
        background-color: {glass_panel_bg};
        border: {glass_panel_border};
        border-radius: 18px;
    }}
    QToolButton#PopBtn, QPushButton#PopBtn {{
        background-color: transparent;
        color: {text};
        border: 1px solid transparent;
        border-radius: 11px;
        padding: 5px 6px;
        font-size: 11px;
        font-weight: 500;
        outline: none;
    }}
    QToolButton#PopBtn:hover, QPushButton#PopBtn:hover {{
        background-color: {hover};
    }}
    QToolButton#PopBtn:checked, QPushButton#PopBtn:checked {{
        background-color: {elevated};
        color: {text};
        border: 1px solid {border_strong};
        font-weight: 600;
    }}
    QPushButton#PopToggleBtn {{
        background-color: {card};
        color: {text};
        border: 1px solid {border};
        border-radius: 12px;
        padding: 7px 96px 7px 12px;
        font-size: 11.5px;
        font-weight: 500;
        text-align: left;
        outline: none;
    }}
    QPushButton#PopToggleBtn:hover {{
        background-color: {hover};
        border: 1px solid {border_strong};
    }}
    QPushButton#PopToggleBtn:checked {{
        background-color: {elevated};
        color: {text};
        border: 1.5px solid {accent};
        font-weight: 600;
    }}
    QPushButton#FullscreenFab {{
        background-color: {fab_bg};
        color: {text};
        border: 1px solid {border_strong};
        border-radius: 16px;
        padding: 6px 14px;
        font-size: 12px;
        font-weight: 600;
        outline: none;
    }}
    QPushButton#FullscreenFab:hover {{
        background-color: {fab_hover_bg};
        border: 1px solid {accent};
        color: {text};
    }}
    QPushButton#DockRestoreBtn {{
        background-color: {panel};
        color: {text};
        border: 1px solid {border_strong};
        border-radius: 20px;
        padding: 8px 18px;
        font-size: 12.5px;
        font-weight: 600;
        outline: none;
    }}
    QPushButton#DockRestoreBtn:hover {{
        background-color: {hover};
        border-color: {border_strong};
    }}
    QFrame#PageBar {{
        background-color: {glass_panel_bg};
        border: {glass_panel_border};
        border-radius: 16px;
    }}
    QPushButton#PageBarBtn {{
        background-color: transparent;
        color: {text};
        border: none;
        border-radius: 10px;
        padding: 4px 9px;
        font-size: 12px;
        font-weight: 600;
        outline: none;
    }}
    QPushButton#PageBarBtn:hover {{
        background-color: {hover};
    }}
    QPushButton#PageBarBtn:disabled {{
        color: {muted};
    }}
    QPushButton#PagePdfBtn {{
        background-color: {card};
        color: {text};
        border: 1px solid {border};
        border-radius: 10px;
        padding: 4px 10px;
        font-size: 11.5px;
        font-weight: 600;
        outline: none;
    }}
    QPushButton#PagePdfBtn:hover {{
        background-color: {hover};
        border-color: {border_strong};
    }}
    QLabel#EscToast {{
        background-color: {toast_bg};
        color: {toast_fg};
        border: 1px solid {toast_border};
        border-radius: 16px;
        padding: 8px 18px;
        font-size: 12.5px;
        font-weight: 500;
    }}
    QFrame#ClearConfirmCard {{
        background-color: {glass_panel_bg};
        border: {glass_panel_border};
        border-radius: 18px;
    }}
    QPushButton#ClearConfirmDangerBtn {{
        background-color: #dc2626;
        color: #ffffff;
        border: 1px solid rgba(255, 255, 255, 42);
        border-radius: 12px;
        padding: 4px 14px;
        font-size: 12.5px;
        font-weight: 600;
        outline: none;
    }}
    QPushButton#ClearConfirmDangerBtn:hover, QPushButton#ClearConfirmDangerBtn[airHover="true"] {{
        background-color: #ef4444;
        border: 1.5px solid #fca5a5;
    }}
    QPushButton#ClearConfirmCancelBtn {{
        background-color: {card};
        color: {text};
        border: 1px solid {border};
        border-radius: 12px;
        padding: 4px 14px;
        font-size: 12.5px;
        font-weight: 600;
        outline: none;
    }}
    QPushButton#ClearConfirmCancelBtn:hover, QPushButton#ClearConfirmCancelBtn[airHover="true"] {{
        background-color: {hover};
        border: 1.5px solid {accent_border};
    }}
    QFrame#UpdateBanner {{
        background-color: {glass_panel_bg};
        border: {glass_panel_border};
        border-radius: 16px;
    }}
    QLabel#UpdateBannerText {{
        color: {text};
        font-size: 12.5px;
        font-weight: 600;
        background: transparent;
    }}
    QPushButton#UpdateDownloadBtn {{
        background-color: {accent};
        color: {accent_btn_fg};
        border: none;
        border-radius: 11px;
        padding: 4px 13px;
        font-size: 12px;
        font-weight: 600;
        outline: none;
    }}
    QPushButton#UpdateDownloadBtn:hover {{
        background-color: {elevated};
        color: {text};
    }}
    QPushButton#UpdateCloseBtn {{
        background-color: transparent;
        color: {muted};
        border: none;
        border-radius: 10px;
        padding: 0px;
        font-size: 13px;
        font-weight: 600;
        outline: none;
    }}
    QPushButton#UpdateCloseBtn:hover {{
        background-color: {hover};
        color: {text};
    }}
    QSpinBox#TimerCustomSpin {{
        background-color: {card};
        color: {text};
        border: 1px solid {border};
        border-radius: 10px;
        padding: 4px 6px;
        font-size: 12.5px;
        font-weight: 600;
    }}
    QSpinBox#TimerCustomSpin:focus {{
        border: 1.5px solid {accent_border};
    }}
    QPushButton#TimerApplyBtn {{
        background-color: {accent};
        color: {accent_btn_fg};
        border: none;
        border-radius: 10px;
        padding: 4px 12px;
        font-size: 12px;
        font-weight: 600;
        outline: none;
    }}
    QPushButton#TimerApplyBtn:hover {{
        background-color: {elevated};
        color: {text};
    }}
    QFrame#SettingsDrawer {{
        background-color: {glass_panel_bg};
        border: {glass_panel_border};
        border-radius: 18px;
    }}
    QFrame#SettingsDrawer QGroupBox {{
        border: none;
        border-top: 1px solid {sep_color};
        border-radius: 0px;
        margin-top: 10px;
        padding-top: 12px;
        font-size: 11px;
        font-weight: 600;
        color: {muted_readable};
    }}
    QFrame#SettingsDrawer QGroupBox::title {{
        subcontrol-origin: margin;
        left: 2px;
        padding: 0 6px 0 0;
        font-weight: 600;
        color: {muted_readable};
    }}
    QCheckBox {{
        color: {text};
        spacing: 7px;
        background: transparent;
    }}
    QToolButton#SurfaceCardBtn {{
        background-color: {card};
        color: {text};
        border: 1px solid {border};
        border-radius: 11px;
        padding: 4px 10px;
        font-size: 11px;
        font-weight: 600;
        text-align: center;
    }}
    QToolButton#SurfaceCardBtn:hover {{
        background-color: {hover};
    }}
    QToolButton#SurfaceCardBtn:checked {{
        background-color: {accent_bg};
        color: {accent_fg};
        border: 1.5px solid {accent_border};
    }}
    QFrame#OnboardingCard {{
        background-color: {glass_onb_bg};
        border: {glass_onb_border};
        border-radius: 18px;
    }}
    QLabel#OnboardingTitle {{
        color: {onb_text};
        font-size: 16px;
        font-weight: 600;
        background: transparent;
    }}
    QLabel#OnboardingSubtitle {{
        color: {onb_sub};
        font-size: 12.5px;
        background: transparent;
    }}
    QPushButton#OnboardingCloseBtn {{
        background: transparent;
        color: {onb_sub};
        border: none;
        border-radius: 14px;
        font-size: 15px;
        font-weight: 500;
        padding: 0px;
    }}
    QPushButton#OnboardingCloseBtn:hover {{
        background-color: {hover};
        color: {onb_text};
    }}
    QFrame#OnboardingStrip {{
        background-color: {onb_strip};
        border: 1px solid {onb_border};
        border-radius: 13px;
    }}
    QFrame#OnboardingDivider {{
        background-color: {onb_sep};
        border: none;
    }}
    QLabel#OnboardingItemTitle {{
        color: {onb_text};
        font-size: 13px;
        font-weight: 600;
        background: transparent;
    }}
    QLabel#OnboardingItemSub {{
        color: {onb_sub};
        font-size: 11.5px;
        background: transparent;
    }}
    QLabel#OnboardingFootnote {{
        color: {onb_sub};
        font-size: 11.5px;
        background: transparent;
    }}
    QPushButton#OnboardingSecondaryBtn {{
        background: transparent;
        color: {onb_text};
        border: 1px solid {onb_border};
        border-radius: 10px;
        padding: 7px 14px;
        font-size: 12.5px;
        font-weight: 500;
    }}
    QPushButton#OnboardingSecondaryBtn:hover {{
        background-color: {hover};
    }}
    QPushButton#OnboardingPrimaryBtn {{
        background-color: {onb_btn_bg};
        color: {onb_btn_fg};
        border: none;
        border-radius: 10px;
        padding: 7px 18px;
        font-size: 12.5px;
        font-weight: 600;
    }}
    QPushButton#OnboardingPrimaryBtn:hover {{
        background-color: {onb_btn_hover};
    }}
    QPushButton#OnboardingPrimaryBtn:disabled {{
        background-color: {elevated};
        color: {onb_sub};
    }}
    QFrame#OnboardingTipsBox {{
        background-color: {onb_strip};
        border: 1px solid {onb_border};
        border-radius: 12px;
    }}
    QPushButton#OnboardingTipsToggle {{
        background: transparent;
        border: none;
        border-radius: 11px;
        padding: 0px;
    }}
    QPushButton#OnboardingTipsToggle:hover {{
        background-color: {hover};
    }}
    QLabel#OnboardingTipsSummary {{
        color: {onb_sub};
        font-size: 11.5px;
        font-weight: 500;
        background: transparent;
    }}
    QLabel#OnboardingTipsDot {{
        color: {onb_sub};
        font-size: 11px;
        background: transparent;
    }}
    QLabel#OnboardingTipsToggleLabel {{
        color: {onb_text};
        font-size: 11.5px;
        font-weight: 600;
        background: transparent;
    }}
    QFrame#OnboardingHDivider {{
        background-color: {onb_sep};
        border: none;
    }}
    QLabel#OnboardingTipDetail {{
        color: {onb_sub};
        font-size: 11.5px;
        background: transparent;
    }}
    QFrame#CalibrationCard {{
        background-color: {onb_bg};
        border: 1px solid {onb_border};
        border-radius: 18px;
    }}
    QLabel#CalibrationStepBadge {{
        background-color: {accent_bg};
        color: {accent_fg};
        border: 1px solid {accent_border};
        border-radius: 9px;
        padding: 2px 9px;
        font-size: 11px;
        font-weight: 600;
    }}
    QLabel#CalibrationTitle {{
        color: {onb_text};
        font-size: 15px;
        font-weight: 600;
        background: transparent;
    }}
    QLabel#CalibrationSubtitle {{
        color: {onb_sub};
        font-size: 12.5px;
        background: transparent;
    }}
    QLabel#CalibrationCountdown {{
        color: {onb_btn_bg};
        font-size: 30px;
        font-weight: 700;
        background: transparent;
        padding: 0 2px;
    }}
    QLabel#CalibrationPercent {{
        color: {onb_text};
        font-size: 12px;
        font-weight: 600;
        background: transparent;
    }}
    QLabel#CalibrationHint {{
        color: {onb_sub};
        font-size: 11.5px;
        background: transparent;
    }}
    QLabel#CalibrationHint[warn="true"] {{
        color: {danger_fg};
        font-weight: 500;
    }}
    QProgressBar#CalibrationProgress {{
        background-color: {track_bg};
        border: none;
        border-radius: 4px;
    }}
    QProgressBar#CalibrationProgress::chunk {{
        background-color: {onb_btn_bg};
        border-radius: 4px;
    }}
    QPushButton#CalibrationCloseBtn {{
        background: transparent;
        color: {onb_sub};
        border: none;
        border-radius: 14px;
        font-size: 15px;
        font-weight: 500;
        padding: 0px;
    }}
    QPushButton#CalibrationCloseBtn:hover {{
        background-color: {hover};
        color: {onb_text};
    }}
    QPushButton#CalibrationCancelBtn {{
        background: transparent;
        color: {onb_text};
        border: 1px solid {onb_border};
        border-radius: 10px;
        padding: 6px 14px;
        font-size: 12px;
        font-weight: 500;
    }}
    QPushButton#CalibrationCancelBtn:hover {{
        background-color: {hover};
    }}
    QDialog#ThemePickerDialog {{
        background-color: {panel};
        color: {text};
    }}
    QPushButton#ThemeCardBtn {{
        background-color: {card};
        color: {text};
        border: 1px solid {border};
        border-radius: 12px;
        padding: 10px 14px;
        text-align: left;
        font-size: 12.5px;
        font-weight: 600;
        outline: none;
    }}
    QPushButton#ThemeCardBtn:hover {{
        background-color: {hover};
        border-color: {border_strong};
    }}
    QPushButton#ThemeCardBtn:checked {{
        background-color: {accent_bg};
        color: {accent_fg};
        border: 1.5px solid {accent_border};
    }}
    QPushButton#ThemeSettingBtn {{
        background-color: {card};
        color: {text};
        border: 1px solid {border};
        border-radius: 10px;
        padding: 5px 10px;
        text-align: left;
        font-size: 12px;
        font-weight: 600;
        outline: none;
    }}
    QPushButton#ThemeSettingBtn:hover {{
        background-color: {hover};
        border-color: {border_strong};
    }}
    QPushButton#ThemeSettingBtn:checked {{
        background-color: {accent_bg};
        color: {accent_fg};
        border: 1.5px solid {accent_border};
    }}
    QPushButton#GestureModeCard {{
        background-color: {card};
        color: {text};
        border: 1px solid {border};
        border-radius: 15px;
        padding: 0px;
        outline: none;
    }}
    QPushButton#GestureModeCard:hover {{
        background-color: {hover};
        border-color: {border_strong};
    }}
    QPushButton#GestureModeCard:checked {{
        background-color: {accent_bg};
        border: 1.5px solid {accent_border};
    }}
    QFrame#GestureIconBox {{
        background-color: {track_bg};
        border: 1px solid {border};
        border-radius: 11px;
    }}
    QFrame#GestureIconBox[active="true"] {{
        background-color: {panel};
        border: 1px solid {accent_border};
    }}
    QLabel#GestureCardTitle {{
        color: {text};
        font-size: 12.5px;
        font-weight: 600;
        background: transparent;
    }}
    QLabel#GestureRecBadge {{
        background-color: {accent_bg};
        color: {accent_fg};
        border: 1px solid {accent_border};
        border-radius: 7px;
        padding: 1px 6px;
        font-size: 9.5px;
        font-weight: 600;
    }}
    QLabel#GestureCardSub {{
        color: {muted_readable};
        font-size: 10.5px;
        font-weight: 600;
        background: transparent;
    }}
    QFrame#ModeGuideStrip {{
        background-color: {track_bg};
        border: 1px solid {border};
        border-radius: 11px;
    }}
    QFrame#ModeGuideSep {{
        background-color: {sep_color};
        border: none;
    }}
    QLabel#ModeGuideText {{
        color: {muted_readable};
        font-size: 10.5px;
        font-weight: 600;
        background: transparent;
    }}
    QPushButton#ThemeStartBtn {{
        background-color: {accent};
        color: {accent_btn_fg};
        border: none;
        border-radius: 11px;
        padding: 9px 18px;
        font-size: 13px;
        font-weight: 600;
        outline: none;
    }}
    QPushButton#ThemeStartBtn:hover {{
        background-color: {elevated};
        color: {text};
    }}
    QLabel {{
        color: {text};
        background: transparent;
    }}
    QLabel#MutedLabel {{
        color: {muted_readable};
        font-size: 11px;
        font-weight: 600;
    }}
    QLabel#TitleLabel {{
        font-size: 13.5px;
        font-weight: 600;
        color: {text};
    }}
    QPushButton {{
        background-color: {card};
        color: {text};
        border: 1px solid {border};
        border-radius: 10px;
        padding: 5px 10px;
        font-weight: 500;
        outline: none;
    }}
    QPushButton:hover {{
        background-color: {hover};
    }}
    QPushButton:disabled {{
        color: {muted};
    }}
    QPushButton:checked {{
        background-color: {accent_bg};
        color: {accent_fg};
        border-color: {accent_border};
        font-weight: 600;
    }}
    QPushButton#SegBtn {{
        border-radius: 10px;
        padding: 5px 12px;
        border: 1px solid transparent;
        background: transparent;
        outline: none;
    }}
    QPushButton#SegBtn:hover {{
        background-color: {hover};
    }}
    QPushButton#SegBtn:checked {{
        background-color: {elevated};
        color: {text};
        border: 1px solid {border_strong};
    }}
    QPushButton#RailBtn {{
        border-radius: 10px;
        padding: 0px;
        border: 1px solid transparent;
        background: transparent;
        outline: none;
    }}
    QPushButton#RailBtn:hover {{
        background-color: {hover};
    }}
    QPushButton#RailBtn:checked {{
        background-color: {accent_bg};
        border: 1px solid {accent_border};
    }}
    QComboBox, QSpinBox, QDoubleSpinBox {{
        background-color: {card};
        color: {text};
        border: 1px solid {border};
        border-radius: 8px;
        padding: 4px 8px;
        min-height: 22px;
        outline: none;
    }}
    QComboBox::drop-down {{
        border: none;
        width: 18px;
    }}
    QSlider::groove:horizontal {{
        height: 4px;
        background: {border};
        border-radius: 2px;
    }}
    QSlider::sub-page:horizontal {{
        background: {accent};
        border-radius: 2px;
    }}
    QSlider::handle:horizontal {{
        background: {text};
        border: 2px solid {panel};
        width: 14px;
        height: 14px;
        margin: -5px 0;
        border-radius: 7px;
    }}
    QGroupBox {{
        border: 1px solid {border};
        border-radius: 12px;
        margin-top: 8px;
        padding-top: 10px;
        font-weight: 600;
        color: {text};
    }}
    QGroupBox::title {{
        subcontrol-origin: margin;
        left: 10px;
        padding: 0 4px;
    }}
    QScrollArea {{
        border: none;
        background: transparent;
    }}
    QScrollBar:vertical {{
        background: transparent;
        width: 7px;
        margin: 2px 0px 2px 0px;
    }}
    QScrollBar::handle:vertical {{
        background: {border_strong};
        border-radius: 3px;
        min-height: 28px;
    }}
    QScrollBar::handle:vertical:hover {{
        background: {muted};
    }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical,
    QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{
        background: transparent;
        height: 0px;
    }}
    QScrollBar:horizontal {{
        height: 0px;
        background: transparent;
    }}
    QStatusBar {{
        background-color: {panel};
        color: {muted};
        border-top: 1px solid {border};
    }}
    """


class ThemePickerDialog(QDialog):
    """İlk açılışta tema seçimi sunan Apple / Notion çizgisinde sade pencere."""

    def __init__(self, current_theme: str = DEFAULT_UI_THEME, on_preview=None, parent=None):
        super().__init__(parent)
        self.setObjectName("ThemePickerDialog")
        self.setWindowTitle("GeoAir Studio — Tema Seçimi")
        self.setModal(True)
        self.setMinimumWidth(420)
        self.selected_theme = _normalize_ui_theme(current_theme)
        self._on_preview = on_preview

        lay = QVBoxLayout(self)
        lay.setContentsMargins(22, 20, 22, 20)
        lay.setSpacing(12)

        title = QLabel("Görünüm Temasını Seç")
        title.setStyleSheet("font-size: 16px; font-weight: 700;")
        lay.addWidget(title)

        sub = QLabel(
            "Varsayılan olarak GoodNotes Açık hazırdır. İstediğin zaman Ayarlar → Tema bölümünden değiştirebilirsin."
        )
        sub.setObjectName("MutedLabel")
        sub.setWordWrap(True)
        lay.addWidget(sub)

        self._cards: dict[str, QPushButton] = {}
        for key in UI_THEME_ORDER:
            btn = QPushButton(f"{UI_THEME_LABELS[key]}\n{UI_THEME_DESCRIPTIONS[key]}")
            btn.setObjectName("ThemeCardBtn")
            btn.setCheckable(True)
            btn.setMinimumHeight(56)
            btn.setIcon(self._make_theme_preview_icon(key))
            btn.setIconSize(QSize(38, 26))
            btn.setChecked(key == self.selected_theme)
            btn.clicked.connect(lambda _=False, k=key: self._select(k))
            self._cards[key] = btn
            lay.addWidget(btn)

        btn_row = QHBoxLayout()
        btn_row.addStretch(1)
        self.start_btn = QPushButton("Seçili Temayla Başla")
        self.start_btn.setObjectName("ThemeStartBtn")
        self.start_btn.setMinimumHeight(38)
        self.start_btn.clicked.connect(self.accept)
        btn_row.addWidget(self.start_btn)
        lay.addLayout(btn_row)

        self.setStyleSheet(_build_qss(self.selected_theme))

    @staticmethod
    def _make_theme_preview_icon(theme_key: str) -> QIcon:
        bg_hex, surf_hex, acc_hex = UI_THEME_SWATCHES.get(theme_key, ("#141416", "#222224", "#0A84FF"))
        pm = QPixmap(76, 52)
        pm.setDevicePixelRatio(2.0)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setPen(QPen(QColor(255, 255, 255, 55) if theme_key != "goodnotes_light" else QColor(29, 29, 31, 55), 1.0))
        p.setBrush(QColor(bg_hex))
        p.drawRoundedRect(1, 1, 36, 24, 6, 6)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(surf_hex))
        p.drawRoundedRect(5, 5, 28, 8, 3, 3)
        p.setBrush(QColor(acc_hex))
        p.drawEllipse(6, 16, 6, 6)
        p.end()
        return QIcon(pm)

    def _select(self, theme_key: str):
        self.selected_theme = _normalize_ui_theme(theme_key)
        for k, b in self._cards.items():
            b.blockSignals(True)
            b.setChecked(k == self.selected_theme)
            b.blockSignals(False)
        self.setStyleSheet(_build_qss(self.selected_theme))
        if callable(self._on_preview):
            self._on_preview(self.selected_theme)

_AERO_GLASS_PALETTES: dict[str, dict[str, QColor]] = {
    "apple_dark": {
        "fill": QColor(34, 38, 48, 199),
        "border": QColor(255, 255, 255, 56),
        "highlight": QColor(255, 255, 255, 85),
        "shadow": QColor(0, 0, 0, 95),
    },
    "goodnotes_light": {
        "fill": QColor(252, 253, 255, 209),
        "border": QColor(255, 255, 255, 220),
        "highlight": QColor(255, 255, 255, 245),
        "shadow": QColor(15, 23, 42, 24),
    },
    "notion_dark": {
        "fill": QColor(38, 38, 37, 199),
        "border": QColor(255, 255, 255, 46),
        "highlight": QColor(255, 255, 255, 76),
        "shadow": QColor(0, 0, 0, 82),
    },
}


def _paint_aero_glass_surface(
    widget: QWidget,
    painter: QPainter,
    card_rect: QRectF,
    radius: float,
    theme_key: str,
    board_widget: QWidget | None,
) -> None:
    pal = _AERO_GLASS_PALETTES.get(_normalize_ui_theme(theme_key), _AERO_GLASS_PALETTES["apple_dark"])
    clip_path = QPainterPath()
    clip_path.addRoundedRect(card_rect, radius, radius)
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setClipPath(clip_path)
    if board_widget is not None and hasattr(board_widget, "get_frosted_backdrop"):
        frosted = board_widget.get_frosted_backdrop()
        bw, bh = board_widget.width(), board_widget.height()
        if frosted is not None and not frosted.isNull() and bw > 0 and bh > 0:
            top_left_in_board = board_widget.mapFromGlobal(
                widget.mapToGlobal(QPoint(int(round(card_rect.x())), int(round(card_rect.y()))))
            )
            sx = max(0.0, top_left_in_board.x() * frosted.width() / float(bw))
            sy = max(0.0, top_left_in_board.y() * frosted.height() / float(bh))
            sw = max(1.0, card_rect.width() * frosted.width() / float(bw))
            sh = max(1.0, card_rect.height() * frosted.height() / float(bh))
            if sx + sw > frosted.width():
                sw = max(1.0, frosted.width() - sx)
            if sy + sh > frosted.height():
                sh = max(1.0, frosted.height() - sy)
            painter.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
            painter.drawPixmap(card_rect, frosted, QRectF(sx, sy, sw, sh))
    painter.fillPath(clip_path, pal["fill"])
    sheen = QLinearGradient(card_rect.left(), card_rect.top(), card_rect.right(), card_rect.top())
    hi = QColor(pal["highlight"])
    hi_edge = QColor(hi)
    hi_edge.setAlpha(0)
    sheen.setColorAt(0.0, hi_edge)
    sheen.setColorAt(0.18, hi)
    sheen.setColorAt(0.82, hi)
    sheen.setColorAt(1.0, hi_edge)
    painter.setPen(QPen(sheen, 1.15))
    painter.drawLine(
        QPointF(card_rect.left() + radius * 0.45, card_rect.top() + 0.9),
        QPointF(card_rect.right() - radius * 0.45, card_rect.top() + 0.9),
    )
    painter.restore()
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(QPen(pal["border"], 1.0))
    painter.drawRoundedRect(card_rect, radius, radius)
    painter.restore()


class _AeroGlassFrame(QFrame):
    """QFrame supporting fast 1/8-scale Liquid Glass / Aero translucent frosted backdrop."""

    def __init__(self, parent=None, *, radius: float = 18.0, glass_provider=None):
        super().__init__(parent)
        self._glass_radius = float(radius)
        self._glass_provider = glass_provider

    def paintEvent(self, event):
        if callable(self._glass_provider):
            aero_on, theme_key, board_widget = self._glass_provider()
            if aero_on:
                p = QPainter(self)
                try:
                    card = QRectF(0.5, 0.5, max(1.0, self.width() - 1.0), max(1.0, self.height() - 1.0))
                    _paint_aero_glass_surface(self, p, card, self._glass_radius, theme_key, board_widget)
                finally:
                    p.end()
                return
        super().paintEvent(event)


class _CrispCheckBoxStyle(QProxyStyle):
    """Draw high-contrast rounded QCheckBox indicators across light and dark themes."""

    theme_key: str = "goodnotes_light"

    def drawPrimitive(self, element, option, painter, widget=None):
        if element == QStyle.PrimitiveElement.PE_IndicatorCheckBox and option is not None:
            rect = QRectF(option.rect).adjusted(1.0, 1.0, -1.0, -1.0)
            side = min(rect.width(), rect.height())
            cx = rect.center().x()
            cy = rect.center().y()
            box = QRectF(cx - side * 0.5, cy - side * 0.5, side, side)
            state = option.state
            checked = bool(state & QStyle.StateFlag.State_On)
            is_light = _is_light_ui_theme(self.theme_key)
            painter.save()
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            if checked:
                fill_col = QColor("#007AFF") if is_light else (
                    QColor("#529CCA") if self.theme_key == "notion_dark" else QColor("#0A84FF")
                )
                painter.setPen(QPen(fill_col, 1.5))
                painter.setBrush(fill_col)
                painter.drawRoundedRect(box, 4.5, 4.5)
                tick = QPainterPath()
                tick.moveTo(box.left() + side * 0.24, box.top() + side * 0.52)
                tick.lineTo(box.left() + side * 0.43, box.top() + side * 0.72)
                tick.lineTo(box.left() + side * 0.77, box.top() + side * 0.30)
                painter.setPen(
                    QPen(
                        QColor("#FFFFFF"),
                        1.85,
                        Qt.PenStyle.SolidLine,
                        Qt.PenCapStyle.RoundCap,
                        Qt.PenJoinStyle.RoundJoin,
                    )
                )
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawPath(tick)
            else:
                if is_light:
                    border_col = QColor("#94a3b8")
                    bg_col = QColor("#ffffff")
                else:
                    border_col = QColor(255, 255, 255, 97)
                    bg_col = QColor(255, 255, 255, 15)
                painter.setPen(QPen(border_col, 1.5))
                painter.setBrush(bg_col)
                painter.drawRoundedRect(box, 4.5, 4.5)
            painter.restore()
            return
        super().drawPrimitive(element, option, painter, widget)


class _OnboardingCardFrame(_AeroGlassFrame):
    """Floating gesture guide card that absorbs mouse clicks so board strokes never start underneath."""

    def mousePressEvent(self, event):
        event.accept()

    def mouseReleaseEvent(self, event):
        event.accept()


def _render_onboarding_hand_pixmap(
    kind: str,
    stroke_hex: str,
    accent_hex: str,
    size: int = 44,
    dpr: int = 2,
) -> QPixmap:
    """Render a crisp HiDPI monochrome line-art hand illustration."""
    scale_dpr = max(1, int(dpr))
    pm = QPixmap(size * scale_dpr, size * scale_dpr)
    pm.setDevicePixelRatio(float(scale_dpr))
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

    def pt(nx: float, ny: float) -> QPointF:
        return QPointF(nx * size / 100.0, ny * size / 100.0)

    stroke_col = QColor(stroke_hex)
    line_pen = QPen(stroke_col, 1.55, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin)
    p.setPen(line_pen)
    p.setBrush(Qt.BrushStyle.NoBrush)

    if kind == "pinch":
        hand_back = QPainterPath()
        hand_back.moveTo(pt(39, 90))
        hand_back.cubicTo(pt(33, 83), pt(24, 77), pt(18, 68))
        hand_back.cubicTo(pt(13, 60), pt(14, 52), pt(21, 50))
        hand_back.cubicTo(pt(27, 48), pt(33, 52), pt(36, 56))
        hand_back.cubicTo(pt(42, 58), pt(48, 53), pt(47, 45))
        # Middle finger
        hand_back.cubicTo(pt(46, 33), pt(46, 21), pt(47, 14))
        hand_back.cubicTo(pt(48, 8), pt(56, 8), pt(57, 14))
        hand_back.cubicTo(pt(58, 22), pt(58, 34), pt(58, 43))
        # Ring finger
        hand_back.cubicTo(pt(61, 32), pt(64, 22), pt(66, 17))
        hand_back.cubicTo(pt(69, 11), pt(77, 13), pt(75, 20))
        hand_back.cubicTo(pt(73, 29), pt(70, 40), pt(69, 47))
        # Pinky finger
        hand_back.cubicTo(pt(73, 39), pt(78, 32), pt(82, 29))
        hand_back.cubicTo(pt(86, 25), pt(92, 29), pt(88, 36))
        # Outer palm to wrist
        hand_back.cubicTo(pt(84, 46), pt(79, 59), pt(75, 72))
        hand_back.cubicTo(pt(72, 81), pt(69, 87), pt(66, 90))
        hand_back.cubicTo(pt(58, 93), pt(46, 93), pt(39, 90))
        hand_back.closeSubpath()
        p.drawPath(hand_back)

        # Arched foreground index finger meeting thumb tip
        idx_path = QPainterPath()
        idx_path.moveTo(pt(48, 47))
        idx_path.cubicTo(pt(46, 33), pt(38, 25), pt(27, 27))
        idx_path.cubicTo(pt(18, 29), pt(15, 38), pt(18, 46))
        idx_path.cubicTo(pt(20, 50), pt(26, 51), pt(29, 46))
        idx_path.cubicTo(pt(26, 40), pt(29, 34), pt(35, 35))
        idx_path.cubicTo(pt(40, 36), pt(43, 41), pt(43, 48))
        p.drawPath(idx_path)

        # Single clean accent dot at thumb-index contact point
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(accent_hex))
        p.drawEllipse(pt(22.5, 49.0), 3.1, 3.1)
    elif kind == "index":
        # Clean line-art hand with ONLY index finger raised and middle/ring/pinky curled
        hand = QPainterPath()
        hand.moveTo(pt(39, 90))
        hand.cubicTo(pt(32, 83), pt(24, 75), pt(21, 63))
        hand.cubicTo(pt(19, 55), pt(23, 49), pt(30, 50))
        hand.cubicTo(pt(34, 51), pt(35, 48), pt(34, 43))
        # Upright index finger
        hand.cubicTo(pt(34, 30), pt(33, 21), pt(34, 15))
        hand.cubicTo(pt(35, 8), pt(44, 8), pt(44, 15))
        hand.cubicTo(pt(45, 22), pt(45, 34), pt(46, 43))
        # Curled middle, ring, pinky knuckles
        hand.cubicTo(pt(47, 37), pt(55, 37), pt(56, 44))
        hand.cubicTo(pt(58, 39), pt(66, 39), pt(67, 47))
        hand.cubicTo(pt(70, 43), pt(77, 45), pt(77, 54))
        # Outer palm to wrist
        hand.cubicTo(pt(77, 65), pt(74, 76), pt(67, 89))
        hand.cubicTo(pt(59, 93), pt(46, 93), pt(39, 90))
        hand.closeSubpath()
        p.drawPath(hand)

        # Subtle inner crease lines for curled thumb and folded fingers
        crease_col = QColor(stroke_col)
        crease_col.setAlpha(135)
        p.setPen(QPen(crease_col, 1.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        thumb_fold = QPainterPath()
        thumb_fold.moveTo(pt(28, 56))
        thumb_fold.cubicTo(pt(37, 56), pt(44, 61), pt(44, 68))
        p.drawPath(thumb_fold)
        p.drawLine(pt(47, 51), pt(55, 51))
        p.drawLine(pt(58, 52), pt(66, 53))

        # Blue accent dot on raised index fingertip
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(accent_hex))
        p.drawEllipse(pt(39.0, 14.5), 3.1, 3.1)
    else:
        hand = QPainterPath()
        hand.moveTo(pt(36, 90))
        hand.cubicTo(pt(31, 82), pt(26, 74), pt(18, 63))
        hand.cubicTo(pt(11, 55), pt(10, 48), pt(15, 45))
        hand.cubicTo(pt(20, 43), pt(25, 48), pt(31, 56))
        # Index
        hand.cubicTo(pt(32, 46), pt(29, 31), pt(28, 22))
        hand.cubicTo(pt(28, 16), pt(37, 15), pt(38, 22))
        hand.cubicTo(pt(39, 30), pt(40, 39), pt(42, 43))
        # Middle
        hand.cubicTo(pt(43, 31), pt(43, 20), pt(44, 14))
        hand.cubicTo(pt(45, 8), pt(54, 8), pt(54, 14))
        hand.cubicTo(pt(55, 21), pt(55, 34), pt(55, 42))
        # Ring
        hand.cubicTo(pt(57, 32), pt(60, 22), pt(62, 17))
        hand.cubicTo(pt(64, 11), pt(73, 13), pt(71, 20))
        hand.cubicTo(pt(69, 29), pt(67, 39), pt(66, 46))
        # Pinky
        hand.cubicTo(pt(70, 38), pt(75, 31), pt(79, 28))
        hand.cubicTo(pt(83, 24), pt(90, 28), pt(86, 35))
        # Outer palm to wrist
        hand.cubicTo(pt(82, 44), pt(77, 56), pt(74, 68))
        hand.cubicTo(pt(72, 77), pt(69, 84), pt(66, 90))
        hand.cubicTo(pt(58, 93), pt(44, 93), pt(36, 90))
        hand.closeSubpath()
        p.drawPath(hand)

        crease_col = QColor(stroke_col)
        crease_col.setAlpha(115)
        p.setPen(QPen(crease_col, 1.15, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        crease = QPainterPath()
        crease.moveTo(pt(36, 59))
        crease.cubicTo(pt(44, 63), pt(48, 71), pt(47, 79))
        p.drawPath(crease)

    p.end()
    return pm


class _GestureModeCardButton(QPushButton):
    """Apple x Huawei visual selector card compatible with checkable QPushButton API."""

    def __init__(self, mode_key: str, title: str, subtitle: str, badge: str = "", parent=None):
        super().__init__("", parent)
        self.mode_key = mode_key
        self.setObjectName("GestureModeCard")
        self.setCheckable(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setMinimumHeight(132)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)

        lay = QVBoxLayout(self)
        lay.setContentsMargins(10, 8, 10, 10)
        lay.setSpacing(6)

        top_row = QHBoxLayout()
        top_row.setContentsMargins(0, 0, 0, 0)
        top_row.addStretch(1)
        self.check_dot = QLabel(self)
        self.check_dot.setFixedSize(16, 16)
        self.check_dot.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.check_dot.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        top_row.addWidget(self.check_dot)
        lay.addLayout(top_row)

        self.icon_box = QFrame(self)
        self.icon_box.setObjectName("GestureIconBox")
        self.icon_box.setFixedSize(56, 48)
        self.icon_box.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        ib_lay = QVBoxLayout(self.icon_box)
        ib_lay.setContentsMargins(0, 0, 0, 0)
        ib_lay.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.hand_icon_lbl = QLabel(self.icon_box)
        self.hand_icon_lbl.setFixedSize(42, 42)
        self.hand_icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.hand_icon_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        ib_lay.addWidget(self.hand_icon_lbl)
        lay.addWidget(self.icon_box, 0, Qt.AlignmentFlag.AlignHCenter)

        title_row = QHBoxLayout()
        title_row.setContentsMargins(0, 0, 0, 0)
        title_row.setSpacing(5)
        title_row.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.title_lbl = QLabel(title, self)
        self.title_lbl.setObjectName("GestureCardTitle")
        self.title_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        title_row.addWidget(self.title_lbl)
        self.badge_lbl: QLabel | None = None
        if badge:
            self.badge_lbl = QLabel(badge, self)
            self.badge_lbl.setObjectName("GestureRecBadge")
            self.badge_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            title_row.addWidget(self.badge_lbl)
        lay.addLayout(title_row)

        self.sub_lbl = QLabel(subtitle, self)
        self.sub_lbl.setObjectName("GestureCardSub")
        self.sub_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.sub_lbl.setWordWrap(True)
        self.sub_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        lay.addWidget(self.sub_lbl)


def _render_onboarding_tip_icon(kind: str, stroke_hex: str, size: int = 14) -> QPixmap:
    """Render a minimal 2x HiDPI monochrome line icon for the setup tips strip."""
    dpr = 2
    pm = QPixmap(size * dpr, size * dpr)
    pm.setDevicePixelRatio(float(dpr))
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
    p.setPen(QPen(QColor(stroke_hex), 1.3, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    p.setBrush(Qt.BrushStyle.NoBrush)

    cx = size * 0.5
    cy = size * 0.5
    if kind == "light":
        r = size * 0.19
        p.drawEllipse(QPointF(cx, cy), r, r)
        r_in = size * 0.30
        r_out = size * 0.42
        for dx, dy in (
            (0.0, -1.0), (0.707, -0.707), (1.0, 0.0), (0.707, 0.707),
            (0.0, 1.0), (-0.707, 0.707), (-1.0, 0.0), (-0.707, -0.707),
        ):
            p.drawLine(QPointF(cx + dx * r_in, cy + dy * r_in), QPointF(cx + dx * r_out, cy + dy * r_out))
    elif kind == "distance":
        x_l = size * 0.15
        x_r = size * 0.85
        ah = size * 0.16
        p.drawLine(QPointF(x_l, cy), QPointF(x_r, cy))
        p.drawLine(QPointF(x_l + ah, cy - ah), QPointF(x_l, cy))
        p.drawLine(QPointF(x_l + ah, cy + ah), QPointF(x_l, cy))
        p.drawLine(QPointF(x_r - ah, cy - ah), QPointF(x_r, cy))
        p.drawLine(QPointF(x_r - ah, cy + ah), QPointF(x_r, cy))
    elif kind == "chevron_down":
        p.drawLine(QPointF(size * 0.22, size * 0.36), QPointF(cx, size * 0.66))
        p.drawLine(QPointF(cx, size * 0.66), QPointF(size * 0.78, size * 0.36))
    elif kind == "chevron_up":
        p.drawLine(QPointF(size * 0.22, size * 0.64), QPointF(cx, size * 0.34))
        p.drawLine(QPointF(cx, size * 0.34), QPointF(size * 0.78, size * 0.64))
    elif kind == "steps":
        p.drawEllipse(QPointF(cx, cy), size * 0.36, size * 0.36)
        p.drawEllipse(QPointF(cx, cy), size * 0.14, size * 0.14)
    else:
        body = QRectF(size * 0.14, size * 0.25, size * 0.72, size * 0.54)
        p.drawRoundedRect(body, 2.2, 2.2)
        p.drawEllipse(QPointF(cx, size * 0.52), size * 0.14, size * 0.14)
        p.drawLine(QPointF(size * 0.36, size * 0.25), QPointF(size * 0.43, size * 0.17))
        p.drawLine(QPointF(size * 0.43, size * 0.17), QPointF(size * 0.57, size * 0.17))
        p.drawLine(QPointF(size * 0.57, size * 0.17), QPointF(size * 0.64, size * 0.25))

    p.end()
    return pm


def _render_calibration_done_pixmap(
    stroke_hex: str,
    accent_hex: str,
    size: int = 48,
) -> QPixmap:
    """Render a crisp 2x HiDPI monochrome completion circle + checkmark illustration."""
    dpr = 2
    pm = QPixmap(size * dpr, size * dpr)
    pm.setDevicePixelRatio(float(dpr))
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

    cx = size * 0.5
    cy = size * 0.5
    r = size * 0.36
    ring_col = QColor(accent_hex)
    p.setPen(QPen(ring_col, 1.75, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    p.setBrush(Qt.BrushStyle.NoBrush)
    p.drawEllipse(QPointF(cx, cy), r, r)

    check = QPainterPath()
    check.moveTo(cx - size * 0.16, cy + size * 0.01)
    check.lineTo(cx - size * 0.04, cy + size * 0.13)
    check.lineTo(cx + size * 0.18, cy - size * 0.12)
    p.setPen(QPen(QColor(stroke_hex), 2.1, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
    p.drawPath(check)

    p.end()
    return pm


class _CalibrationHandPreviewWidget(QWidget):
    """Calm 2x HiDPI vector hand animation previewing open-palm <-> pinch poses."""

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        self.setFixedSize(120, 88)
        self._mode: str = "cycle"
        self._theme_key: str = "goodnotes_light"
        self._phase_ms: int = 0
        self._cycle_ms: int = 2600
        self._pulse_ms: int = 1800
        self._timer = QTimer(self)
        self._timer.setInterval(33)
        self._timer.timeout.connect(self._on_tick)
        self._bg_col = QColor("#F7F6F3")
        self._border_col = QColor(29, 29, 31, 26)
        self._stroke_col = QColor("#1D1D1F")
        self._muted_col = QColor("#6E6E73")
        self._accent_col = QColor("#007AFF")

    def set_theme(self, theme_key: str) -> None:
        self._theme_key = theme_key
        if theme_key == "goodnotes_light":
            self._bg_col = QColor("#F7F6F3")
            self._border_col = QColor(29, 29, 31, 26)
            self._stroke_col = QColor("#1D1D1F")
            self._muted_col = QColor("#6E6E73")
            self._accent_col = QColor("#007AFF")
        elif theme_key == "notion_dark":
            self._bg_col = QColor("#262626")
            self._border_col = QColor(255, 255, 255, 24)
            self._stroke_col = QColor("#D4D3CE")
            self._muted_col = QColor("#9B9A97")
            self._accent_col = QColor("#D4D3CE")
        else:
            self._bg_col = QColor("#2A2A2D")
            self._border_col = QColor(255, 255, 255, 26)
            self._stroke_col = QColor("#E5E5EA")
            self._muted_col = QColor("#98989D")
            self._accent_col = QColor("#0A84FF")
        self.update()

    def set_mode(self, mode: str) -> None:
        if mode not in ("cycle", "open", "pinch", "done"):
            mode = "open"
        if mode != self._mode:
            self._mode = mode
            self._phase_ms = 0
        if self.isVisible() and mode in ("cycle", "open", "pinch"):
            self.start()
        else:
            self.stop()
        self.update()

    def start(self) -> None:
        if not self._timer.isActive():
            self._timer.start()

    def stop(self) -> None:
        if self._timer.isActive():
            self._timer.stop()

    def is_animating(self) -> bool:
        return self._timer.isActive()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        if self._mode in ("cycle", "open", "pinch"):
            self.start()

    def hideEvent(self, event) -> None:
        self.stop()
        super().hideEvent(event)

    def _on_tick(self) -> None:
        self._phase_ms = (self._phase_ms + 33) % 260_000
        self.update()

    def _pinch_factor(self) -> float:
        if self._mode == "open":
            return 0.0
        if self._mode == "pinch":
            return 1.0
        u = (self._phase_ms % self._cycle_ms) / float(self._cycle_ms)
        if u < 0.30:
            return 0.0
        if u < 0.50:
            return 0.5 - 0.5 * cos(pi * ((u - 0.30) / 0.20))
        if u < 0.80:
            return 1.0
        return 0.5 + 0.5 * cos(pi * ((u - 0.80) / 0.20))

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)

        w = float(self.width())
        h = float(self.height())
        card_rect = QRectF(0.5, 0.5, w - 1.0, h - 1.0)
        p.setPen(QPen(self._border_col, 1.0))
        p.setBrush(self._bg_col)
        p.drawRoundedRect(card_rect, 14.0, 14.0)

        if self._mode == "done":
            done_size = 44
            done_pm = _render_calibration_done_pixmap(
                self._stroke_col.name(), self._accent_col.name(), done_size
            )
            p.drawPixmap(QPointF((w - done_size) * 0.5, 11.0), done_pm)
            lbl_font = QFont(self.font())
            lbl_font.setPointSizeF(9.5)
            lbl_font.setWeight(QFont.Weight.DemiBold)
            p.setFont(lbl_font)
            p.setPen(self._stroke_col)
            p.drawText(
                QRectF(6.0, 61.0, w - 12.0, 20.0),
                Qt.AlignmentFlag.AlignCenter,
                "Hazır",
            )
            p.end()
            return

        pinch_t = self._pinch_factor()
        breath = 0.5 - 0.5 * cos(2.0 * pi * ((self._phase_ms % self._pulse_ms) / float(self._pulse_ms)))

        hand_size = 56.0
        ox = (w - hand_size) * 0.5
        oy = 5.0

        def lerp(a: float, b: float, t: float) -> float:
            return a + (b - a) * t

        def pt(nx: float, ny: float) -> QPointF:
            return QPointF(ox + nx * hand_size / 100.0, oy + ny * hand_size / 100.0)

        def lpt(a: tuple[float, float], b: tuple[float, float]) -> QPointF:
            return pt(lerp(a[0], b[0], pinch_t), lerp(a[1], b[1], pinch_t))

        line_pen = QPen(
            self._stroke_col,
            1.55,
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap,
            Qt.PenJoinStyle.RoundJoin,
        )
        p.setPen(line_pen)
        p.setBrush(Qt.BrushStyle.NoBrush)

        # Wrist, thumb, palm, and middle/ring/pinky outline (smooth open <-> pinch)
        body = QPainterPath()
        body.moveTo(pt(38, 90))
        body.cubicTo(
            lpt((31, 82), (32, 82)),
            lpt((24, 72), (23, 75)),
            lpt((16, 61), (18, 66)),
        )
        body.cubicTo(
            lpt((11, 53), (14, 57)),
            lpt((13, 45), (17, 49)),
            lpt((19, 44), (22, 48)),
        )
        body.cubicTo(
            lpt((24, 44), (27, 48)),
            lpt((29, 49), (32, 52)),
            lpt((35, 55), (37, 55)),
        )
        body.cubicTo(
            lpt((39, 53), (42, 54)),
            lpt((43, 48), (45, 48)),
            pt(44, 43),
        )
        # Middle finger
        body.cubicTo(pt(44, 31), pt(45, 20), pt(46, 14))
        body.cubicTo(pt(47, 8), pt(55, 8), pt(56, 14))
        body.cubicTo(pt(57, 22), pt(57, 34), pt(57, 42))
        # Ring finger
        body.cubicTo(pt(60, 32), pt(63, 22), pt(65, 17))
        body.cubicTo(pt(68, 11), pt(76, 13), pt(74, 20))
        body.cubicTo(pt(72, 29), pt(70, 40), pt(69, 47))
        # Pinky finger
        body.cubicTo(pt(73, 39), pt(78, 32), pt(82, 29))
        body.cubicTo(pt(86, 25), pt(92, 29), pt(88, 36))
        # Outer palm & wrist base
        body.cubicTo(pt(84, 46), pt(79, 58), pt(75, 72))
        body.cubicTo(pt(72, 81), pt(69, 87), pt(66, 90))
        body.cubicTo(pt(58, 93), pt(46, 93), pt(38, 90))
        body.closeSubpath()
        p.drawPath(body)

        # Articulated index finger (extends upright at pinch_t=0, arches to thumb tip at pinch_t=1)
        idx_path = QPainterPath()
        idx_path.moveTo(pt(45, 45))
        idx_path.cubicTo(
            lpt((39, 36), (44, 32)),
            lpt((33, 27), (36, 25)),
            lpt((30, 19), (25, 27)),
        )
        idx_path.cubicTo(
            lpt((28, 13), (18, 29)),
            lpt((35, 12), (16, 38)),
            lpt((38, 19), (20, 46)),
        )
        idx_path.cubicTo(
            lpt((39, 27), (23, 49)),
            lpt((40, 34), (27, 48)),
            lpt((41, 41), (30, 44)),
        )
        idx_path.cubicTo(
            lpt((41, 43), (30, 36)),
            lpt((42, 45), (37, 35)),
            lpt((42, 46), (42, 46)),
        )
        p.drawPath(idx_path)

        # Subtle palm crease
        crease_col = QColor(self._stroke_col)
        crease_col.setAlpha(95)
        p.setPen(QPen(crease_col, 1.05, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
        crease = QPainterPath()
        crease.moveTo(pt(38, 61))
        crease.cubicTo(pt(46, 65), pt(50, 72), pt(49, 79))
        p.drawPath(crease)

        # Subtle cue ring / breath indicator
        if pinch_t > 0.55:
            t_alpha = min(1.0, (pinch_t - 0.55) / 0.45)
            contact = lpt((22, 46), (22.5, 47.5))
            ring_col = QColor(self._accent_col)
            ring_col.setAlpha(int(round((95.0 - 40.0 * breath) * t_alpha)))
            p.setPen(QPen(ring_col, 1.25))
            p.setBrush(Qt.BrushStyle.NoBrush)
            ring_r = 4.8 + 3.4 * breath
            p.drawEllipse(contact, ring_r, ring_r)

            dot_col = QColor(self._accent_col)
            dot_col.setAlpha(int(round(235.0 * t_alpha)))
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(dot_col)
            p.drawEllipse(contact, 2.7, 2.7)
        elif self._mode == "open" or pinch_t < 0.25:
            open_alpha = 1.0 if self._mode == "open" else (1.0 - pinch_t / 0.25)
            arc_col = QColor(self._accent_col)
            arc_col.setAlpha(int(round((45.0 + 40.0 * breath) * open_alpha)))
            p.setPen(QPen(arc_col, 1.2, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap))
            p.setBrush(Qt.BrushStyle.NoBrush)
            arc_rect = QRectF(ox + 0.16 * hand_size, oy + 0.01 * hand_size, 0.68 * hand_size, 0.22 * hand_size)
            p.drawArc(arc_rect, 28 * 16, 124 * 16)

        # Subtle bottom pose label
        base_font = QFont(self.font())
        base_font.setPointSizeF(9.5)
        bold_font = QFont(base_font)
        bold_font.setWeight(QFont.Weight.DemiBold)
        row_rect = QRectF(6.0, 64.0, w - 12.0, 18.0)

        if self._mode == "cycle":
            open_active = pinch_t < 0.5
            fm_bold = QFontMetrics(bold_font)
            fm_reg = QFontMetrics(base_font)
            w_open = (fm_bold if open_active else fm_reg).horizontalAdvance("Aç")
            w_dot = fm_reg.horizontalAdvance(" · ")
            w_pinch = (fm_reg if open_active else fm_bold).horizontalAdvance("Çimdikle")
            total_w = w_open + w_dot + w_pinch
            x_cur = (w - total_w) * 0.5
            y_row = row_rect.y()
            h_row = row_rect.height()

            p.setFont(bold_font if open_active else base_font)
            p.setPen(self._stroke_col if open_active else self._muted_col)
            p.drawText(QRectF(x_cur, y_row, w_open + 1.0, h_row), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, "Aç")
            x_cur += w_open

            p.setFont(base_font)
            p.setPen(self._muted_col)
            p.drawText(QRectF(x_cur, y_row, w_dot + 1.0, h_row), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, " · ")
            x_cur += w_dot

            p.setFont(base_font if open_active else bold_font)
            p.setPen(self._muted_col if open_active else self._stroke_col)
            p.drawText(QRectF(x_cur, y_row, w_pinch + 2.0, h_row), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft, "Çimdikle")
        else:
            p.setFont(bold_font)
            p.setPen(self._stroke_col)
            txt = "Çimdikle" if self._mode == "pinch" else "Açık el"
            p.drawText(row_rect, Qt.AlignmentFlag.AlignCenter, txt)

        p.end()


def _css_rgba(col: QColor) -> str:
    return f"rgba({col.red()}, {col.green()}, {col.blue()}, {col.alpha() / 255.0:.3f})"


class _RecordPopover(QFrame):
    """Theme-matched recording options card shown under the single header record button."""

    _PALETTES = {
        "goodnotes_light": {
            "bg": QColor(255, 255, 255, 246), "border": QColor(15, 23, 42, 26), "shadow": QColor(15, 23, 42, 30),
            "text": QColor("#18181b"), "muted": QColor("#64748b"),
            "accent": QColor("#2563eb"), "accent_bg": QColor(37, 99, 235, 26),
            "hover": QColor(15, 23, 42, 14),
        },
        "apple_dark": {
            "bg": QColor(30, 30, 35, 245), "border": QColor(255, 255, 255, 28), "shadow": QColor(0, 0, 0, 110),
            "text": QColor("#f4f4f5"), "muted": QColor("#a1a1aa"),
            "accent": QColor("#38bdf8"), "accent_bg": QColor(56, 189, 248, 36),
            "hover": QColor(255, 255, 255, 14),
        },
        "notion_dark": {
            "bg": QColor(37, 37, 37, 248), "border": QColor(255, 255, 255, 24), "shadow": QColor(0, 0, 0, 100),
            "text": QColor("#ebebea"), "muted": QColor("#9b9a97"),
            "accent": QColor("#529cca"), "accent_bg": QColor(82, 156, 202, 36),
            "hover": QColor(255, 255, 255, 12),
        },
    }
    _QUALITY_TITLES = {"lite": "Hafif", "standard": "Standart", "high": "Yüksek"}
    MARGIN = 8
    RADIUS = 14.0

    def __init__(self, parent: QWidget):
        super().__init__(
            parent,
            Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint | Qt.WindowType.NoDropShadowWindowHint,
        )
        self.setObjectName("RecordPopover")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._theme_key = "apple_dark"
        m = self.MARGIN
        root = QVBoxLayout(self)
        root.setContentsMargins(m + 14, m + 12, m + 14, m + 14)
        root.setSpacing(8)

        self.title_label = QLabel("Kayıt Seçenekleri", self)
        self.title_label.setObjectName("RecTitle")
        root.addWidget(self.title_label)

        mic_row = QHBoxLayout()
        mic_row.setSpacing(8)
        self.mic_btn = QPushButton("Mikrofon", self)
        self.mic_btn.setObjectName("RecRow")
        self.mic_btn.setCheckable(True)
        self.mic_btn.setFixedHeight(38)
        self.mic_btn.setIconSize(QSize(16, 16))
        self.mic_state_label = QLabel("Kapalı", self)
        self.mic_state_label.setObjectName("RecState")
        self.mic_state_label.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        mic_row.addWidget(self.mic_btn, 1)
        root.addLayout(mic_row)
        # State chip overlays the right edge of the mic row button.
        mic_lay = QHBoxLayout(self.mic_btn)
        mic_lay.setContentsMargins(0, 0, 12, 0)
        mic_lay.addStretch(1)
        mic_lay.addWidget(self.mic_state_label)

        self.clean_check = QCheckBox("Arka Plan Gürültüsünü Azalt", self)
        self.clean_check.setObjectName("RecCheck")
        self.clean_check.setChecked(True)
        root.addWidget(self.clean_check)

        self.mic_device_label = QLabel("Mikrofon Girişi", self)
        self.mic_device_label.setObjectName("RecSection")
        root.addWidget(self.mic_device_label)
        self.mic_device_combo = QComboBox(self)
        self.mic_device_combo.setObjectName("RecCombo")
        self.mic_device_combo.setFixedHeight(34)
        self.mic_device_combo.addItem("Varsayılan Mikrofon", "")
        root.addWidget(self.mic_device_combo)

        self.keep_mp3_check = QCheckBox("Ayrı ses kaydı (.mp3) da sakla", self)
        self.keep_mp3_check.setObjectName("RecCheck")
        self.keep_mp3_check.setChecked(False)
        root.addWidget(self.keep_mp3_check)

        self.include_ui_check = QCheckBox("Araç çubuklarını kayda dahil et", self)
        self.include_ui_check.setObjectName("RecCheck")
        self.include_ui_check.setChecked(False)
        root.addWidget(self.include_ui_check)

        self.quality_label = QLabel("Kayıt Kalitesi", self)
        self.quality_label.setObjectName("RecSection")
        root.addWidget(self.quality_label)
        self.quality_group = QButtonGroup(self)
        self.quality_group.setExclusive(True)
        self.quality_buttons: dict[str, QPushButton] = {}
        for key, (_label, size, fps) in RECORDING_QUALITY_PRESETS.items():
            sub = f"{size[1]}p · {fps:g} FPS" + (" · Önerilen" if key == DEFAULT_RECORDING_QUALITY else "")
            btn = QPushButton(f"{self._QUALITY_TITLES.get(key, key)}\n{sub}", self)
            btn.setObjectName("RecQuality")
            btn.setCheckable(True)
            btn.setProperty("quality", key)
            btn.setFixedHeight(46)
            btn.setToolTip(_label)
            self.quality_group.addButton(btn)
            self.quality_buttons[key] = btn
            root.addWidget(btn)
        self.quality_buttons[DEFAULT_RECORDING_QUALITY].setChecked(True)

        self.start_btn = QPushButton("Kaydı Başlat", self)
        self.start_btn.setObjectName("RecStart")
        self.start_btn.setFixedHeight(40)
        self.start_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        root.addSpacing(2)
        root.addWidget(self.start_btn)

        self.setFixedWidth(300 + 2 * m)
        self.set_mic_state(False)
        self.apply_theme(self._theme_key)

    def selected_quality(self) -> str:
        for key, btn in self.quality_buttons.items():
            if btn.isChecked():
                return key
        return DEFAULT_RECORDING_QUALITY

    def set_quality(self, key: str):
        btn = self.quality_buttons.get(key) or self.quality_buttons[DEFAULT_RECORDING_QUALITY]
        btn.setChecked(True)

    def refresh_audio_devices(self, devices: list[tuple[str, str]], selected_device: str = ""):
        combo = self.mic_device_combo
        prev_block = combo.blockSignals(True)
        try:
            combo.clear()
            items = devices or [("", "Varsayılan Mikrofon")]
            for dev_key, label in items:
                combo.addItem(label, dev_key)
            target = str(selected_device or "").strip()
            idx = combo.findData(target)
            if idx < 0 and target:
                combo.addItem(f"{target} (kayıtlı)", target)
                idx = combo.count() - 1
            combo.setCurrentIndex(max(0, idx))
        finally:
            combo.blockSignals(prev_block)

    def set_mic_state(self, on: bool):
        is_on = bool(on)
        self.mic_state_label.setText("Açık" if is_on else "Kapalı")
        self.mic_state_label.setProperty("on", is_on)
        self.mic_state_label.style().unpolish(self.mic_state_label)
        self.mic_state_label.style().polish(self.mic_state_label)
        self.mic_device_label.setVisible(is_on)
        self.mic_device_combo.setVisible(is_on)
        if self.isVisible():
            self.adjustSize()

    def apply_theme(self, theme_key: str):
        norm = _normalize_ui_theme(theme_key)
        self._theme_key = norm
        p = self._PALETTES.get(norm, self._PALETTES["apple_dark"])
        txt, muted, acc = p["text"].name(), p["muted"].name(), p["accent"].name()
        bg_hex = p["bg"].name()
        muted = (
            ("#1e293b" if getattr(self, "_aero_glass", False) else "#475569")
            if norm == "goodnotes_light"
            else ("#dde3ee" if getattr(self, "_aero_glass", False) else "#b8c1d1")
        )
        acc_bg, hover, border = _css_rgba(p["accent_bg"]), _css_rgba(p["hover"]), _css_rgba(p["border"])
        self.setStyleSheet(
            f"""
            QLabel {{ background: transparent; color: {txt}; font-family: 'Segoe UI'; }}
            QLabel#RecTitle {{ font-size: 13px; font-weight: 600; }}
            QLabel#RecSection {{ color: {muted}; font-size: 11px; font-weight: 500; padding-top: 4px; }}
            QLabel#RecState {{ color: {muted}; font-size: 11px; font-weight: 500; }}
            QLabel#RecState[on="true"] {{ color: {acc}; }}
            QPushButton#RecRow {{
                background: transparent; color: {txt}; border: 1px solid {border}; border-radius: 10px;
                text-align: left; padding: 0 12px; font-family: 'Segoe UI'; font-size: 12.5px; font-weight: 500;
            }}
            QPushButton#RecRow:hover {{ background: {hover}; }}
            QPushButton#RecRow:checked {{ background: {acc_bg}; border: 1px solid {border}; }}
            QComboBox#RecCombo {{
                background: {hover}; color: {txt}; border: 1px solid {border}; border-radius: 8px;
                padding: 4px 10px; font-family: 'Segoe UI'; font-size: 12px; font-weight: 500;
            }}
            QComboBox#RecCombo:hover {{ border: 1px solid {acc}; }}
            QComboBox#RecCombo::drop-down {{ border: none; width: 22px; }}
            QComboBox#RecCombo QAbstractItemView {{
                background: {bg_hex}; color: {txt}; border: 1px solid {border};
                selection-background-color: {acc_bg}; selection-color: {acc}; outline: none;
            }}
            QCheckBox#RecCheck {{ color: {txt}; font-family: 'Segoe UI'; font-size: 12.5px; font-weight: 500; spacing: 8px; padding: 4px 2px; }}
            QPushButton#RecQuality {{
                background: transparent; color: {txt}; border: 1px solid {border}; border-radius: 10px;
                text-align: left; padding: 4px 12px; font-family: 'Segoe UI'; font-size: 12px; font-weight: 500;
            }}
            QPushButton#RecQuality:hover {{ background: {hover}; }}
            QPushButton#RecQuality:checked {{ background: {acc_bg}; color: {acc}; border: 1px solid {acc}; }}
            QPushButton#RecStart {{
                background: #dc2626; color: #ffffff; border: 1px solid {border}; border-radius: 10px;
                font-family: 'Segoe UI'; font-size: 13px; font-weight: 600;
            }}
            QPushButton#RecStart:hover {{ background: #ef4444; }}
            QPushButton#RecStart:pressed {{ background: #b91c1c; }}
            """
        )
        self.update()

    def show_below(self, anchor: QWidget):
        self.adjustSize()
        m = self.MARGIN
        anchor_bl = anchor.mapToGlobal(QPoint(anchor.width(), anchor.height()))
        x = anchor_bl.x() - self.width() + m
        y = anchor_bl.y() + 4 - m
        screen = anchor.screen()
        if screen is not None:
            geo = screen.availableGeometry()
            x = max(geo.left(), min(x, geo.right() - self.width() + 1))
        self.move(x, y)
        self.show()
        self.raise_()

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pal = self._PALETTES.get(self._theme_key, self._PALETTES["apple_dark"])
        m = float(self.MARGIN)
        card = QRectF(m, m - 2.0, self.width() - 2 * m, self.height() - 2 * m + 2.0)
        p.setPen(Qt.PenStyle.NoPen)
        for dy, expand, alpha_mul in ((3.0, 3.0, 0.30), (2.0, 1.5, 0.55), (1.0, 0.5, 0.90)):
            sc = QColor(pal["shadow"])
            sc.setAlpha(max(3, min(255, int(round(sc.alpha() * alpha_mul)))))
            p.setBrush(sc)
            p.drawRoundedRect(card.adjusted(-expand, dy - expand, expand, dy + expand), self.RADIUS, self.RADIUS)
        p.setBrush(pal["bg"])
        p.setPen(QPen(pal["border"], 1.0))
        p.drawRoundedRect(card, self.RADIUS, self.RADIUS)
        p.end()


class _AppearancePopover(QFrame):
    """Theme & button-label visibility popover opened from the header theme button."""

    _PALETTES = _RecordPopover._PALETTES
    _THEME_SWATCHES = {
        "goodnotes_light": "#f4f1ea",
        "apple_dark": "#1c1c20",
        "notion_dark": "#2f2f2f",
    }
    MARGIN = 8
    RADIUS = 14.0

    def __init__(self, parent: QWidget):
        super().__init__(
            parent,
            Qt.WindowType.Popup | Qt.WindowType.FramelessWindowHint | Qt.WindowType.NoDropShadowWindowHint,
        )
        self.setObjectName("AppearancePopover")
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self._theme_key = "apple_dark"
        self._aero_glass = DEFAULT_AERO_GLASS
        self._glass_provider = None
        self._anchor: QWidget | None = None
        self._closed_on_anchor_ns: int = 0
        m = self.MARGIN
        root = QVBoxLayout(self)
        root.setContentsMargins(m + 14, m + 12, m + 14, m + 14)
        root.setSpacing(6)

        self.theme_section = QLabel("Tema", self)
        self.theme_section.setObjectName("AppSection")
        root.addWidget(self.theme_section)

        self.theme_group = QButtonGroup(self)
        self.theme_group.setExclusive(True)
        self.theme_buttons: dict[str, QPushButton] = {}
        for tk in UI_THEME_ORDER:
            btn = QPushButton(UI_THEME_LABELS.get(tk, tk), self)
            btn.setObjectName("AppThemeBtn")
            btn.setCheckable(True)
            btn.setProperty("theme_key", tk)
            btn.setFixedHeight(36)
            btn.setIconSize(QSize(14, 14))
            btn.setCursor(Qt.CursorShape.PointingHandCursor)
            self.theme_group.addButton(btn)
            self.theme_buttons[tk] = btn
            root.addWidget(btn)

        sep = QFrame(self)
        sep.setObjectName("AppSep")
        sep.setFixedHeight(1)
        root.addSpacing(2)
        root.addWidget(sep)
        root.addSpacing(2)

        self.view_section = QLabel("Görünüm", self)
        self.view_section.setObjectName("AppSection")
        root.addWidget(self.view_section)

        self.aero_glass_check = QCheckBox("Cam Görünümü (Aero)", self)
        self.aero_glass_check.setObjectName("AppCheck")
        self.aero_glass_check.setChecked(DEFAULT_AERO_GLASS)
        root.addWidget(self.aero_glass_check)

        self.aero_glass_sub = QLabel("Yarı saydam buzlu cam paneller", self)
        self.aero_glass_sub.setObjectName("AppSub")
        root.addWidget(self.aero_glass_sub)

        self.labels_check = QCheckBox("Düğme Etiketlerini Göster", self)
        self.labels_check.setObjectName("AppCheck")
        self.labels_check.setChecked(True)
        root.addWidget(self.labels_check)

        self.setFixedWidth(252 + 2 * m)
        self.apply_theme(self._theme_key)

    def set_glass_provider(self, provider):
        self._glass_provider = provider

    def set_aero_glass(self, enabled: bool):
        self._aero_glass = bool(enabled)
        self.aero_glass_check.blockSignals(True)
        self.aero_glass_check.setChecked(self._aero_glass)
        self.aero_glass_check.blockSignals(False)
        self.update()

    def set_theme(self, theme_key: str):
        norm = _normalize_ui_theme(theme_key)
        for tk, btn in self.theme_buttons.items():
            btn.blockSignals(True)
            btn.setChecked(tk == norm)
            btn.blockSignals(False)
        self.apply_theme(norm)

    def set_show_labels(self, show: bool):
        self.labels_check.blockSignals(True)
        self.labels_check.setChecked(bool(show))
        self.labels_check.blockSignals(False)

    def apply_theme(self, theme_key: str):
        norm = _normalize_ui_theme(theme_key)
        self._theme_key = norm
        p = self._PALETTES.get(norm, self._PALETTES["apple_dark"])
        txt, muted, acc = p["text"].name(), p["muted"].name(), p["accent"].name()
        muted = (
            ("#1e293b" if getattr(self, "_aero_glass", False) else "#475569")
            if norm == "goodnotes_light"
            else ("#dde3ee" if getattr(self, "_aero_glass", False) else "#b8c1d1")
        )
        acc_bg, hover, border = _css_rgba(p["accent_bg"]), _css_rgba(p["hover"]), _css_rgba(p["border"])
        for tk, btn in self.theme_buttons.items():
            sw = QColor(self._THEME_SWATCHES.get(tk, "#1c1c20"))
            pm = QPixmap(28, 28)
            pm.setDevicePixelRatio(2.0)
            pm.fill(Qt.GlobalColor.transparent)
            pt = QPainter(pm)
            pt.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            pt.setPen(QPen(p["border"], 1.0))
            pt.setBrush(sw)
            pt.drawEllipse(QRectF(1.5, 1.5, 11.0, 11.0))
            pt.end()
            btn.setIcon(QIcon(pm))
        self.setStyleSheet(
            f"""
            QLabel {{ background: transparent; color: {txt}; font-family: "Segoe UI Variable Text", "Segoe UI", "Inter", sans-serif; font-weight: 500; }}
            QLabel#AppSection {{ color: {muted}; font-size: 11px; font-weight: 600; }}
            QLabel#AppSub {{ color: {muted}; font-size: 10.5px; font-weight: 600; padding-left: 22px; margin-top: -4px; margin-bottom: 2px; }}
            QFrame#AppSep {{ background: {border}; border: none; }}
            QPushButton#AppThemeBtn {{
                background: transparent; color: {txt}; border: 1px solid {border}; border-radius: 10px;
                text-align: left; padding: 0 12px; font-family: "Segoe UI Variable Text", "Segoe UI", "Inter", sans-serif; font-size: 12.5px; font-weight: 600;
            }}
            QPushButton#AppThemeBtn:hover {{ background: {hover}; }}
            QPushButton#AppThemeBtn:checked {{ background: {acc_bg}; color: {acc}; border: 1px solid {acc}; font-weight: 600; }}
            QCheckBox#AppCheck {{ color: {txt}; font-family: "Segoe UI Variable Text", "Segoe UI", "Inter", sans-serif; font-size: 12.5px; font-weight: 600; spacing: 8px; padding: 4px 2px; }}
            """
        )
        self.update()

    def show_below(self, anchor: QWidget):
        self._anchor = anchor
        self._closed_on_anchor_ns = 0
        self.adjustSize()
        m = self.MARGIN
        anchor_bl = anchor.mapToGlobal(QPoint(anchor.width(), anchor.height()))
        x = anchor_bl.x() - self.width() + m
        y = anchor_bl.y() + 4 - m
        screen = anchor.screen()
        if screen is not None:
            geo = screen.availableGeometry()
            x = max(geo.left(), min(x, geo.right() - self.width() + 1))
        self.move(x, y)
        self.show()
        self.raise_()

    def hideEvent(self, event):
        anchor = self._anchor
        if anchor is not None and anchor.isVisible():
            local_pos = anchor.mapFromGlobal(QCursor.pos())
            if anchor.rect().contains(local_pos):
                self._closed_on_anchor_ns = perf_counter_ns()
        super().hideEvent(event)

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        pal = self._PALETTES.get(self._theme_key, self._PALETTES["apple_dark"])
        m = float(self.MARGIN)
        card = QRectF(m, m - 2.0, self.width() - 2 * m, self.height() - 2 * m + 2.0)
        p.setPen(Qt.PenStyle.NoPen)
        for dy, expand, alpha_mul in ((3.0, 3.0, 0.30), (2.0, 1.5, 0.55), (1.0, 0.5, 0.90)):
            sc = QColor(pal["shadow"])
            sc.setAlpha(max(3, min(255, int(round(sc.alpha() * alpha_mul)))))
            p.setBrush(sc)
            p.drawRoundedRect(card.adjusted(-expand, dy - expand, expand, dy + expand), self.RADIUS, self.RADIUS)
        if self._aero_glass:
            board_w = None
            if callable(self._glass_provider):
                _on, _tk, board_w = self._glass_provider()
            _paint_aero_glass_surface(self, p, card, self.RADIUS, self._theme_key, board_w)
        else:
            p.setBrush(pal["bg"])
            p.setPen(QPen(pal["border"], 1.0))
            p.drawRoundedRect(card, self.RADIUS, self.RADIUS)
        p.end()


class _IgnoreWheelUnlessFocused(QObject):
    """Prevent accidental wheel edits on controls inside scroll areas unless focused."""

    def eventFilter(self, obj, event):
        if event is not None and event.type() == QEvent.Type.Wheel:
            if isinstance(obj, QComboBox):
                popup = obj.view()
                if not obj.hasFocus() and (popup is None or not popup.isVisible()):
                    event.ignore()
                    return True
            elif isinstance(obj, (QSlider, QSpinBox, QDoubleSpinBox)):
                if not obj.hasFocus():
                    event.ignore()
                    return True
        return super().eventFilter(obj, event)


def _install_scroll_wheel_guard(container: QWidget, guard: QObject) -> None:
    """Enforce StrongFocus and wheel guard on interactive controls inside every QScrollArea."""
    for scroll_area in container.findChildren(QScrollArea):
        for ctrl_type in (QComboBox, QSlider, QSpinBox, QDoubleSpinBox):
            for ctrl in scroll_area.findChildren(ctrl_type):
                ctrl.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
                ctrl.installEventFilter(guard)


class MainWindow(QMainWindow):
    def __init__(self, camera_lookup=list_cameras, pipeline_factory=CameraPipeline,
                 model_path=MODEL_PATH, auto_scan=True, settings_path=DEFAULT_SETTINGS_PATH,
                 default_layout: LayoutMode = "ders"):
        super().__init__()
        self.setWindowTitle("GeoAir Studio")
        _init_icon = _load_app_icon()
        if not _init_icon.isNull():
            self.setWindowIcon(_init_icon)
        self.resize(1160, 760)
        self.camera_lookup = camera_lookup
        self.pipeline_factory = pipeline_factory
        self.model_path = model_path
        self.settings_path = settings_path
        self._loading_settings = True
        saved = load_settings(settings_path) if settings_path is not None else {}
        pinch_start = get_finite_number(saved, "pinch_start", DEFAULT_PINCH_START)
        pinch_end = get_finite_number(saved, "pinch_end", DEFAULT_PINCH_END)
        init_start = max(0.12, min(0.45, pinch_start))
        init_end = max(init_start + 0.04, min(0.60, pinch_end))
        init_sens = max(0.60, min(1.50, get_finite_number(saved, "sensitivity", 1.0)))
        init_cutoff = max(0.30, min(8.00, get_finite_number(saved, "min_cutoff", 0.85)))
        init_beta = max(0.00, min(0.25, get_finite_number(saved, "beta", 0.030)))
        init_margin = max(0.00, min(0.18, get_finite_number(saved, "active_margin", 0.0)))
        init_z_weight = max(0.00, min(0.60, get_finite_number(saved, "z_weight", 0.00)))
        fallback_custom = sanitize_custom_preset({
            "pinch_start": init_start,
            "pinch_end": init_end,
            "sensitivity": init_sens,
            "min_cutoff": init_cutoff,
            "beta": init_beta,
            "active_margin": init_margin,
            "z_weight": init_z_weight,
        })
        self._custom_preset: dict[str, float] = sanitize_custom_preset(
            saved.get("custom_preset"),
            fallback=fallback_custom,
        )
        self._applying_preset: bool = False
        init_palm_eraser = saved.get("palm_eraser")
        if not isinstance(init_palm_eraser, bool):
            init_palm_eraser = True
        init_mirror = saved.get("mirror")
        if not isinstance(init_mirror, bool):
            init_mirror = True
        init_gmode = saved.get("gesture_mode")
        if not isinstance(init_gmode, str) or init_gmode not in GESTURE_MODES:
            init_gmode = "pinch"
        self.dominant_hand = normalize_dominant_hand(saved.get("dominant_hand", "auto"))
        init_imode = saved.get("input_mode")
        if not isinstance(init_imode, str) or init_imode not in INPUT_MODES:
            init_imode = "hybrid"
        init_ui_theme = _normalize_ui_theme(saved.get("ui_theme", DEFAULT_UI_THEME))
        self.ui_theme: str | None = init_ui_theme
        self._theme_chosen: bool = bool(saved.get("theme_chosen", False))
        self._theme_prompt_scheduled: bool = False
        init_board_mode = saved.get("board_mode")
        if not isinstance(init_board_mode, str) or init_board_mode not in BOARD_MODES:
            init_board_mode = "pip_board"
        init_guide = saved.get("guide")
        if not isinstance(init_guide, str) or init_guide not in GUIDE_ORDER:
            init_guide = "grid"
        init_guide_scale = max(0.5, min(2.5, get_finite_number(saved, "guide_scale", 1.0)))
        init_uc_angles = bool(saved.get("show_unit_circle_angles", True))
        init_dock_edge = saved.get("dock_edge")
        if init_dock_edge not in ("bottom", "top", "left", "right", "free"):
            init_dock_edge = "bottom"
        init_dock_collapsed = bool(saved.get("dock_collapsed", False))
        init_dock_show_labels = sanitize_dock_show_labels(saved.get("dock_show_labels"))
        init_aero_glass = sanitize_aero_glass(saved.get("aero_glass"))
        init_bottom_reach_crop = sanitize_bottom_reach_crop(saved.get("bottom_reach_crop"))
        init_bottom_reach_prompt_seen = sanitize_bottom_reach_prompt_seen(saved.get("bottom_reach_prompt_seen"))
        init_camera_bg_mode = sanitize_camera_bg_mode(saved.get("camera_bg_mode"))
        init_double_open_clear = sanitize_double_open_clear(saved.get("double_open_clear"))
        init_dismissed_update = sanitize_dismissed_update_version(saved.get("dismissed_update_version"))
        init_status_dismissed = bool(saved.get("live_status_dismissed", False))
        init_record_mic = saved.get("record_mic")
        if not isinstance(init_record_mic, bool):
            init_record_mic = False
        init_record_quality = sanitize_record_quality(saved.get("record_quality"))
        init_record_clean_audio = sanitize_record_clean_audio(saved.get("record_clean_audio"))
        init_record_mic_device = sanitize_record_mic_device(saved.get("record_mic_device"))
        init_record_keep_mp3 = sanitize_record_keep_mp3(saved.get("record_keep_mp3"))
        init_record_include_ui = sanitize_record_include_ui(saved.get("record_include_ui"))
        init_profile = saved.get("profile")
        if not isinstance(init_profile, str) or init_profile not in PROFILES:
            init_profile = DEFAULT_PROFILE
        self._saved_camera_index = saved.get("camera_index")
        self._saved_camera_backend = saved.get("camera_backend")

        self.gesture = GestureEngine(
            sensitivity=init_sens,
            mirror=init_mirror,
            min_cutoff=init_cutoff,
            beta=init_beta,
            mode=init_gmode,
            pinch_start=init_start,
            pinch_end=init_end,
            active_margin=init_margin,
            bottom_margin=0.0,
            z_weight=init_z_weight,
            palm_eraser=init_palm_eraser,
            bottom_reach_crop=init_bottom_reach_crop,
            double_open_clear=init_double_open_clear,
        )
        self._calibrator: PinchCalibrator | None = None
        self.drawing = StrokeEngine()
        self.work_page_manager = PageManager(initial_guide=init_guide, initial_guide_scale=init_guide_scale)
        self.free_page_manager = PageManager(initial_guide="none", initial_guide_scale=1.0)
        self.page_manager = self.work_page_manager
        self._workspace_mode = "work"
        self._free_mode_initialized = False
        self._two_hand_zoom = TwoHandZoomController(confirm_frames=3, min_start_distance=0.14)
        self._shape_zoom_active: bool = False
        self._shape_zoom_scale: float = 1.0
        self._shape_zoom_angle: float = 0.0
        self._prev_guide_before_axes: str = "none"
        self._env_check_counter = 0
        self.drawing.color = "#ffffff" if not _is_light_ui_theme(self.ui_theme) else "#1d1d1f"
        self.toolbar = AirToolbar()
        self.toolbar.collapsed = True
        self.metrics = Telemetry()
        self.meter = ProcessMeter()
        self.session = None
        self.pending_restart = False
        self.paused = False
        self.closing = False
        self._close_deadline_ns: int | None = None
        self._toolbar_captured = False
        self._air_bg_dragging = False
        self._air_drag_slider: QSlider | None = None
        self._pointer_active = False
        self._air_control_enabled = True
        self._pointer_saved_tool = None
        self.input_mode: InputMode = init_imode
        self._persisted_input_mode: InputMode = init_imode
        self._session_mouse_only: bool = False
        self.roi_mode = False
        self._roi_anchor = None
        self._roi_hand_active = False
        self._ocr_worker = None
        self._pending_ocr_image = None
        self.math_coords = MathCoordinateSystem(BOARD_SIZE, (-10.0, 10.0))
        self._dialog_open_count = 0
        self._pending_autosave_recovery = False
        self._was_maximized = False
        self._clear_armed = False
        self._clear_arm_timer = QTimer(self)
        self._clear_arm_timer.setSingleShot(True)
        self._clear_arm_timer.setInterval(3500)
        self._clear_arm_timer.timeout.connect(self._disarm_clear)
        self._settings_save_timer = QTimer(self)
        self._settings_save_timer.setSingleShot(True)
        self._settings_save_timer.setInterval(250)
        self._settings_save_timer.timeout.connect(self._flush_user_settings)
        self._palm_erasing_now = False
        self._palm_ui_lock_until_ns: int = 0
        self._onboarding_dismissed: bool = False
        self._settings_outside_filter_installed: bool = False
        self._record_mic_enabled: bool = init_record_mic
        self._record_quality: str = init_record_quality
        self._record_clean_audio: bool = init_record_clean_audio
        self._record_mic_device: str = init_record_mic_device
        self._record_keep_mp3: bool = init_record_keep_mp3
        self._record_include_ui: bool = init_record_include_ui
        self._air_hover_btn: QAbstractButton | None = None
        self._air_dwell_start_ns: int | None = None
        self._air_dwell_fired: bool = False
        self._dock_collapsed: bool = init_dock_collapsed
        self._dock_show_labels: bool = init_dock_show_labels
        self.aero_glass: bool = init_aero_glass
        self._bottom_reach_prompt_seen: bool = init_bottom_reach_prompt_seen
        self._camera_bg_mode: str = init_camera_bg_mode
        self._dismissed_update_version: str = init_dismissed_update
        self._update_info: UpdateInfo | None = None
        self._update_worker: UpdateCheckWorker | None = None
        self._update_check_timer = QTimer(self)
        self._update_check_timer.setSingleShot(True)
        self._update_check_timer.setInterval(2500)
        self._update_check_timer.timeout.connect(self._start_auto_update_check)
        self._glass_panels: list[QWidget] = []
        self._last_glass_refresh_ns: int = 0
        _app = QApplication.instance()
        if _app is not None and not isinstance(_app.style(), _CrispCheckBoxStyle):
            _app.setStyle(_CrispCheckBoxStyle(_app.style()))
        self._last_icon_sig: tuple | None = None
        self._active_popover_name: str | None = None
        self._air_outside_popover_since_ns: int | None = None
        self._popover_close_timer = QTimer(self)
        self._popover_close_timer.setSingleShot(True)
        self._popover_close_timer.setInterval(260)
        self._popover_close_timer.timeout.connect(self._close_dock_popover_on_hover_timeout)
        self.layout_mode: LayoutMode = "studio"
        self.scan = None
        self.scan_cancel = Event()
        self.scan_results = Queue(maxsize=1)
        self.format_seen = None
        self.accept_from = 0
        self.last_observation_wall_ns = None
        self._frame_synced = False

        root = QWidget()
        root.setObjectName("RootSurface")
        self._root = root
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # 1. Soft Floating Top Header Bar (60px) — Matches Concept Pill Design
        self.header_bar = QFrame()
        self.header_bar.setObjectName("HeaderBar")
        self.header_bar.setFixedHeight(60)
        header = QHBoxLayout(self.header_bar)
        header.setContentsMargins(16, 10, 16, 6)
        header.setSpacing(10)

        # Left floating pill card: Blue G badge + GeoAir + divider + Çalışma/Serbest track
        self.brand_card = QFrame()
        self.brand_card.setObjectName("BrandCard")
        self.brand_card.setFixedHeight(44)
        brand_lay = QHBoxLayout(self.brand_card)
        brand_lay.setContentsMargins(8, 5, 8, 5)
        brand_lay.setSpacing(8)

        self.logo_label = QLabel("G")
        self.logo_label.setObjectName("BrandBadge")
        self.logo_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.logo_label.setFixedSize(28, 28)
        if APP_ICON_PNG.is_file():
            _pm = QPixmap(str(APP_ICON_PNG)).scaled(
                28, 28, Qt.AspectRatioMode.KeepAspectRatio, Qt.TransformationMode.SmoothTransformation
            )
            if not _pm.isNull():
                self.logo_label.setPixmap(_pm)
                self.logo_label.setStyleSheet("background: transparent; border: none; padding: 0;")
        title_label = QLabel("GeoAir")
        title_label.setObjectName("TitleLabel")
        divider = QFrame()
        divider.setObjectName("HeaderDivider")
        divider.setFixedSize(1, 20)

        mode_track = QFrame()
        mode_track.setObjectName("ModeTrack")
        mode_track_lay = QHBoxLayout(mode_track)
        mode_track_lay.setContentsMargins(3, 3, 3, 3)
        mode_track_lay.setSpacing(3)
        self.header_work_btn = QPushButton("Çalışma")
        self.header_work_btn.setObjectName("ModeSegBtn")
        self.header_work_btn.setCheckable(True)
        self.header_work_btn.setChecked(True)
        self.header_work_btn.setFixedHeight(28)
        self.header_work_btn.clicked.connect(self._apply_preset_teacher)
        self.header_free_btn = QPushButton("Serbest")
        self.header_free_btn.setObjectName("ModeSegBtn")
        self.header_free_btn.setCheckable(True)
        self.header_free_btn.setFixedHeight(28)
        self.header_free_btn.clicked.connect(self._apply_preset_child)
        mode_track_lay.addWidget(self.header_work_btn)
        mode_track_lay.addWidget(self.header_free_btn)

        brand_lay.addWidget(self.logo_label)
        brand_lay.addWidget(title_label)
        brand_lay.addWidget(divider)
        brand_lay.addWidget(mode_track)
        header.addWidget(self.brand_card)

        # Çalışma Mode Lesson / Presentation Timer pill (Stopwatch + 5/10/15m Countdown)
        self.lesson_timer_pill = QFrame()
        self.lesson_timer_pill.setObjectName("BrandCard")
        self.lesson_timer_pill.setFixedHeight(40)
        lt_lay = QHBoxLayout(self.lesson_timer_pill)
        lt_lay.setContentsMargins(5, 4, 5, 4)
        lt_lay.setSpacing(4)
        self._lesson_presets = (0, 60, 180, 300, 600, 900, 1800)  # ∞ stopwatch + quick countdown presets
        self._lesson_preset_idx = 0
        self._lesson_target_sec = 0
        self._lesson_sec = 0
        self._lesson_running = False
        self._lesson_expired = False
        self._lesson_qtimer = QTimer(self)
        self._lesson_qtimer.setInterval(1000)
        self._lesson_qtimer.timeout.connect(self._lesson_timer_tick)

        self.lesson_timer_btn = QPushButton("⏱ 00:00")
        self.lesson_timer_btn.setObjectName("TimerMiniBtn")
        self.lesson_timer_btn.setFixedHeight(30)
        self.lesson_timer_btn.setMinimumWidth(82)
        self.lesson_timer_btn.setToolTip("Ders/Sunum zamanlayıcısını başlat veya duraklat")
        self.lesson_timer_btn.clicked.connect(self._toggle_lesson_timer)

        self.lesson_timer_mode_btn = QPushButton("∞")
        self.lesson_timer_mode_btn.setObjectName("TimerMiniBtn")
        self.lesson_timer_mode_btn.setFixedHeight(30)
        self.lesson_timer_mode_btn.setMinimumWidth(56)
        self.lesson_timer_mode_btn.setToolTip("Kronometre veya geri sayım süresini seç")
        self.lesson_timer_mode_btn.clicked.connect(self._toggle_lesson_timer_popover)

        self.lesson_timer_reset_btn = QPushButton("↻")
        self.lesson_timer_reset_btn.setObjectName("TimerIconBtn")
        self.lesson_timer_reset_btn.setFixedSize(30, 30)
        self.lesson_timer_reset_btn.setToolTip("Zamanlayıcıyı sıfırla")
        self.lesson_timer_reset_btn.clicked.connect(self._reset_lesson_timer)

        lt_lay.addWidget(self.lesson_timer_btn)
        lt_lay.addWidget(self.lesson_timer_mode_btn)
        lt_lay.addWidget(self.lesson_timer_reset_btn)
        header.addWidget(self.lesson_timer_pill)

        # Hidden layout_buttons preserved for backward compatibility with tests
        self.layout_buttons: dict[LayoutMode, QPushButton] = {}
        for mode in LAYOUT_ORDER:
            btn = QPushButton(LAYOUT_LABELS[mode])
            btn.setCheckable(True)
            btn.clicked.connect(lambda _, m=mode: self.set_layout_mode(m))
            btn.hide()
            self.layout_buttons[mode] = btn

        header.addStretch(1)

        self.ui_theme_toggle = QPushButton("Temalar")
        self.ui_theme_toggle.setObjectName("HeaderPill")
        self.ui_theme_toggle.setProperty("themeToggle", True)
        self.ui_theme_toggle.setFixedHeight(40)
        self.ui_theme_toggle.setIconSize(QSize(16, 16))
        _init_norm = _normalize_ui_theme(init_ui_theme)
        self.ui_theme_toggle.setIcon(self._make_contrast_theme_icon(_init_norm, 16))
        self.ui_theme_toggle.setToolTip(
            f"Temalar ve Görünüm · Aktif: {UI_THEME_LABELS.get(_init_norm, _init_norm)}"
        )
        self.ui_theme_toggle.clicked.connect(self._toggle_appearance_popover)
        self._appearance_popover = _AppearancePopover(self)
        self._appearance_popover.set_theme(init_ui_theme)
        self._appearance_popover.set_aero_glass(self.aero_glass)
        self._appearance_popover.set_show_labels(self._dock_show_labels)
        self._appearance_popover.set_glass_provider(self._glass_state)
        for _atk, _abtn in self._appearance_popover.theme_buttons.items():
            _abtn.clicked.connect(lambda _=False, tk=_atk: self._select_theme_from_appearance_popover(tk))
        self._appearance_popover.aero_glass_check.toggled.connect(self._set_aero_glass)
        self._appearance_popover.labels_check.toggled.connect(self._set_dock_show_labels)
        self.header_clear_btn = QPushButton("🗑 Temizle")
        self.header_clear_btn.setObjectName("HeaderPill")
        self.header_clear_btn.setFixedHeight(40)
        self.header_clear_btn.setToolTip("Tahtayı temizle (2 tıkla güvenli)")
        self.header_clear_btn.clicked.connect(self._request_clear)
        self.camera_toggle = QPushButton("● Kamera kapalı")
        self.camera_toggle.setObjectName("CamPill")
        self.camera_toggle.setFixedHeight(40)
        self.camera_toggle.clicked.connect(self._toggle_camera)
        self.camera_toggle.setEnabled(False)
        self.settings_toggle = QPushButton("Ayarlar")
        self.settings_toggle.setObjectName("HeaderPill")
        self.settings_toggle.setCheckable(True)
        self.settings_toggle.setFixedHeight(40)
        self.settings_toggle.toggled.connect(self._settings_drawer_toggled)
        self._recorder = BoardVideoRecorder()
        self._record_timer = QTimer(self)
        self._record_timer.setInterval(66)  # ~15 FPS
        self._record_timer.timeout.connect(self._record_frame_tick)
        self.record_btn = QPushButton(" Kayıt")
        self.record_btn.setObjectName("HeaderPill")
        self.record_btn.setFixedHeight(40)
        self.record_btn.setIconSize(QSize(16, 16))
        _rec_init_col = (
            "#48484A"
            if _init_norm == "goodnotes_light"
            else ("#B4B4B0" if _init_norm == "notion_dark" else "#B0B0B5")
        )
        self.record_btn.setIcon(tool_icon("record", _rec_init_col, 16, accent_color="#ef4444"))
        self.record_btn.setToolTip("Kayıt seçeneklerini aç (Mikrofon · Kalite · Temiz ses)")
        self.record_btn.clicked.connect(self._toggle_recording)
        # Mic / noise / quality controls live in a popover under the single header record button.
        self._record_popover = _RecordPopover(self)
        self.record_mic_btn = self._record_popover.mic_btn
        self.record_mic_btn.setChecked(self._record_mic_enabled)
        self.record_mic_btn.setToolTip(
            "Video kaydında mikrofon sesini aç / kapat (Şu an: Açık)"
            if self._record_mic_enabled
            else "Video kaydında mikrofon sesini aç / kapat (Şu an: Kapalı)"
        )
        self.record_mic_btn.toggled.connect(self._record_mic_toggled)
        self.record_clean_check = self._record_popover.clean_check
        self.record_clean_check.setChecked(self._record_clean_audio)
        self.record_clean_check.toggled.connect(self._record_clean_audio_toggled)
        self.record_mic_device_combo = self._record_popover.mic_device_combo
        self.record_mic_device_combo.currentIndexChanged.connect(self._record_mic_device_changed)
        self.record_keep_mp3_check = self._record_popover.keep_mp3_check
        self.record_keep_mp3_check.setChecked(self._record_keep_mp3)
        self.record_keep_mp3_check.toggled.connect(self._record_keep_mp3_toggled)
        self.record_include_ui_check = self._record_popover.include_ui_check
        self.record_include_ui_check.setChecked(self._record_include_ui)
        self.record_include_ui_check.toggled.connect(self._record_include_ui_toggled)
        self._record_popover.set_mic_state(self._record_mic_enabled)
        self._record_popover.set_quality(self._record_quality)
        self._record_popover.quality_group.buttonToggled.connect(self._record_quality_toggled)
        self._record_popover.start_btn.clicked.connect(self._start_recording_from_popover)
        self.focus_overlay_btn = QPushButton("🔦 Odak")
        self.focus_overlay_btn.setObjectName("HeaderPill")
        self.focus_overlay_btn.setFixedHeight(40)
        self.focus_overlay_btn.setToolTip("Odak Perdesi veya Spot Işığı aç (Ctrl+Shift+F · Kapat: Esc)")
        self._focus_menu = QMenu(self)
        self._focus_menu.addAction("Kapalı", lambda: self._set_focus_overlay_mode("none"))
        self._focus_menu.addAction("↕ Odak Perdesi (Adım adım aç)", lambda: self._set_focus_overlay_mode("curtain"))
        self._focus_menu.addAction("🔦 Spot Işığı (Soru vurgula)", lambda: self._set_focus_overlay_mode("spotlight"))
        self.focus_overlay_btn.setMenu(self._focus_menu)
        header.addWidget(self.ui_theme_toggle)
        header.addWidget(self.header_clear_btn)
        header.addWidget(self.focus_overlay_btn)
        header.addWidget(self.record_btn)
        self.help_btn = QPushButton("?")
        self.help_btn.setObjectName("HeaderPill")
        self.help_btn.setFixedSize(40, 40)
        self.help_btn.setToolTip("El hareketleri ve klavye kısayolları (F1)")
        self.help_btn.clicked.connect(self._show_help_dialog)
        header.addWidget(self.camera_toggle)
        header.addWidget(self.settings_toggle)
        header.addWidget(self.help_btn)
        outer.addWidget(self.header_bar)

        # 2. Apple x Huawei Dual-Island Floating Dock + Top Board Tools Island (zero "More" menu)
        self.ders_bar = FloatingDock(
            self._root,
            on_orientation_changed=self._on_dock_orientation_changed,
            on_moved=self._on_dock_moved,
        )
        self.ders_bar.setObjectName("DersBar")
        self.ders_bar.setFixedHeight(68)
        ders_layout = self.ders_bar.box_layout
        ders_layout.setContentsMargins(0, 0, 0, 0)
        ders_layout.setSpacing(10)

        # Left Island: Drawing tools + Live Visual Thickness Pill + Color Swatches
        self._dock_left_island = _AeroGlassFrame(self.ders_bar, radius=24.0, glass_provider=self._glass_state)
        self._dock_left_island.setObjectName("DockIsland")
        self._glass_panels.append(self._dock_left_island)
        self._dock_left_layout = QBoxLayout(QBoxLayout.Direction.LeftToRight, self._dock_left_island)
        self._dock_left_layout.setContentsMargins(10, 6, 10, 6)
        self._dock_left_layout.setSpacing(6)
        ders_layout.removeWidget(self.ders_bar.grip)
        self.ders_bar.grip.setParent(self._dock_left_island)
        self._dock_left_layout.addWidget(self.ders_bar.grip)

        # Right Island: Quick Board Actions (El Açık, Simetri, Geri Al, Temizle, Gizle)
        self._dock_right_island = _AeroGlassFrame(self.ders_bar, radius=24.0, glass_provider=self._glass_state)
        self._dock_right_island.setObjectName("DockIsland")
        self._glass_panels.append(self._dock_right_island)
        self._dock_right_layout = QBoxLayout(QBoxLayout.Direction.LeftToRight, self._dock_right_island)
        self._dock_right_layout.setContentsMargins(8, 6, 8, 6)
        self._dock_right_layout.setSpacing(4)

        def _make_dock_tool(label: str, tip: str = "", checkable: bool = False, danger: bool = False) -> QToolButton:
            tb = QToolButton()
            tb.setObjectName("DockDangerBtn" if danger else "DockToolBtn")
            tb.setText(label)
            tb.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            tb.setIconSize(QSize(19, 19))
            tb.setFixedSize(58 if len(label) >= 6 else 50, 50)
            tb.setCheckable(checkable)
            if tip:
                tb.setToolTip(tip)
            return tb

        # Group 1 (Left Island): Draw tools (Kalem, Silgi, Şekil, Metin, Seç, Lazer)
        self._dock_draw_box = QWidget(self._dock_left_island)
        self._dock_draw_grid = QGridLayout(self._dock_draw_box)
        self._dock_draw_grid.setContentsMargins(0, 0, 0, 0)
        self._dock_draw_grid.setSpacing(3)
        self.ders_tool_buttons: dict[str, QToolButton] = {}
        for idx, (bid, label, tip) in enumerate((
            ("pen", "Kalem", "Kalem seçenekleri (üzerine gel veya tıkla)"),
            ("eraser", "Silgi", "Silgi aracı (E)"),
            ("shape", "Şekil", "Şekil çizimi ve akıllı düzeltme"),
            ("text", "Metin", "Tahtaya yazı/not ekle (Ctrl+T)"),
            ("select", "Seç", "Çizimleri seç, taşı veya sil (A)"),
            ("laser", "Lazer", "Geçici lazer işaretçi (L)"),
        )):
            btn = _make_dock_tool(label, tip, checkable=True)
            btn.clicked.connect(lambda _, t=bid: self._select_tool(t))
            self.ders_tool_buttons[bid] = btn
            self._dock_draw_grid.addWidget(btn, 0, idx)
        self._dock_left_layout.addWidget(self._dock_draw_box)

        # Divider 1
        self._dock_seps: list[QFrame] = []
        sep1 = QFrame(self._dock_left_island)
        sep1.setObjectName("DockSep")
        sep1.setFixedSize(1, 34)
        self._dock_seps.append(sep1)
        self._dock_left_layout.addWidget(sep1)

        # Group 2 (Left Island): Single Live Visual Thickness Pill (no 'px' text)
        self._dock_thickness_box = QWidget(self._dock_left_island)
        self._dock_thickness_grid = QGridLayout(self._dock_thickness_box)
        self._dock_thickness_grid.setContentsMargins(0, 0, 0, 0)
        self._dock_thickness_grid.setSpacing(0)
        self.dock_thickness_btn = QToolButton(self._dock_thickness_box)
        self.dock_thickness_btn.setObjectName("DockThicknessBtn")
        self.dock_thickness_btn.setCheckable(True)
        self.dock_thickness_btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
        self.dock_thickness_btn.setIconSize(QSize(22, 22))
        self.dock_thickness_btn.setText("Kalınlık")
        self.dock_thickness_btn.setFixedSize(56, 50)
        self.dock_thickness_btn.setToolTip("Kalem kalınlığını ayarla")
        self.dock_thickness_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.dock_thickness_btn.clicked.connect(lambda: self._toggle_dock_popover("thickness"))
        self._dock_thickness_grid.addWidget(self.dock_thickness_btn, 0, 0, Qt.AlignmentFlag.AlignCenter)
        self._dock_left_layout.addWidget(self._dock_thickness_box)
        self.ders_width_buttons: dict[int, QToolButton] = {}

        # Divider 2
        sep2 = QFrame(self._dock_left_island)
        sep2.setObjectName("DockSep")
        sep2.setFixedSize(1, 34)
        self._dock_seps.append(sep2)
        self._dock_left_layout.addWidget(sep2)

        # Group 3 (Left Island): 3 Primary Quick Colors + 4th Color Wheel Popover Trigger (+ Serbest extras)
        self._dock_color_box = QWidget(self._dock_left_island)
        self._dock_color_grid = QGridLayout(self._dock_color_box)
        self._dock_color_grid.setContentsMargins(2, 0, 2, 0)
        self._dock_color_grid.setSpacing(5)
        self.ders_color_buttons: dict[str, QPushButton] = {}
        self._dock_all_swatches: list[QPushButton] = []
        color_tips = {
            "#0f172a": "Siyah",
            "#e53935": "Kırmızı",
            "#1d4ed8": "Mavi",
        }
        for idx, hex_c in enumerate(DERS_COLORS):
            sw = ColorSwatchButton(hex_c)
            sw.setFixedSize(28, 28)
            sw.setToolTip(color_tips.get(hex_c, hex_c))
            if idx == 0:
                sw.clicked.connect(self._select_adaptive_ink_color)
            else:
                sw.clicked.connect(lambda _, c=hex_c: self._select_preset_color(c))
            self.ders_color_buttons[hex_c] = sw
            self._dock_all_swatches.append(sw)
            self._dock_color_grid.addWidget(sw, 0, idx)

        self.dock_color_picker_btn = ColorSwatchButton("#16a34a", is_wheel=True)
        self.dock_color_picker_btn.setFixedSize(28, 28)
        self.dock_color_picker_btn.setToolTip("Tüm renkler ve özel renk seçici")
        self.dock_color_picker_btn.clicked.connect(lambda: self._toggle_dock_popover("color"))
        self._dock_all_swatches.append(self.dock_color_picker_btn)
        self._dock_color_grid.addWidget(self.dock_color_picker_btn, 0, len(DERS_COLORS))

        self._free_extra_swatches: list[QPushButton] = []
        free_extra_colors = (
            ("#16a34a", "Yeşil"),
            ("#f97316", "Turuncu"),
            ("#a855f7", "Mor"),
            ("#ec4899", "Pembe"),
            ("#06b6d4", "Turkuaz"),
        )
        for offset, (hex_c, tip_c) in enumerate(free_extra_colors):
            sw = ColorSwatchButton(hex_c)
            sw.setFixedSize(26, 26)
            sw.setToolTip(tip_c)
            sw.clicked.connect(lambda _, c=hex_c: self._select_preset_color(c))
            sw.hide()
            self.ders_color_buttons[hex_c] = sw
            self._free_extra_swatches.append(sw)
            self._dock_all_swatches.append(sw)
            self._dock_color_grid.addWidget(sw, 0, len(DERS_COLORS) + 1 + offset)

        self.ders_rainbow_btn = ColorSwatchButton("rainbow", is_rainbow=True)
        self.ders_rainbow_btn.setFixedSize(28, 28)
        self.ders_rainbow_btn.setToolTip("Gökkuşağı Rengi")
        self.ders_rainbow_btn.clicked.connect(lambda: self._select_preset_color("rainbow"))
        self.ders_rainbow_btn.hide()
        self._dock_all_swatches.append(self.ders_rainbow_btn)
        self._dock_color_grid.addWidget(self.ders_rainbow_btn, 0, len(self._dock_all_swatches) - 1)
        self._dock_left_layout.addWidget(self._dock_color_box)
        ders_layout.addWidget(self._dock_left_island)

        # Top Board Tools Island (Ortam, Kılavuz, f(x), Belge, Kaydet) — centered below header bar
        self.top_tools_bar = _AeroGlassFrame(self._root, radius=18.0, glass_provider=self._glass_state)
        self.top_tools_bar.setObjectName("TopToolsBar")
        self._glass_panels.append(self.top_tools_bar)
        top_tools_lay = QHBoxLayout(self.top_tools_bar)
        top_tools_lay.setContentsMargins(8, 4, 8, 4)
        top_tools_lay.setSpacing(4)

        def _make_top_tool(label: str, tip: str = "") -> QToolButton:
            tb = QToolButton(self.top_tools_bar)
            tb.setObjectName("TopToolBtn")
            tb.setText(label)
            tb.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            tb.setIconSize(QSize(16, 16))
            tb.setFixedHeight(32)
            tb.setCursor(Qt.CursorShape.PointingHandCursor)
            if tip:
                tb.setToolTip(tip)
            return tb

        self.ders_env_btn = _make_top_tool("Ortam", "Tahta ortamını seç (üzerine gel)")
        self.ders_env_btn.clicked.connect(lambda: self._toggle_dock_popover("env"))

        self.ders_guide_btn = _make_top_tool("Kılavuz", "Defter kılavuzu ve koordinat sistemi")
        self.ders_guide_btn.clicked.connect(lambda: self._toggle_dock_popover("guide"))

        self.ders_fx_btn = _make_top_tool("  Grafik", "Denklem yaz ve grafiğini çiz (M)")
        self.ders_fx_btn.clicked.connect(self._toggle_equation_panel)

        self.ders_image_btn = _make_top_tool("Belge", "Tahtaya PDF belgesi veya görsel ekle")
        self.ders_image_btn.clicked.connect(self._open_bg_image_dialog)

        self.ders_save_btn = _make_top_tool("Kaydet", "Tahtayı PNG olarak kaydet (Ctrl+S)")
        self.ders_save_btn.clicked.connect(self._save_board_png)

        self._top_tool_btns: list[QToolButton] = [
            self.ders_env_btn,
            self.ders_guide_btn,
            self.ders_fx_btn,
            self.ders_image_btn,
            self.ders_save_btn,
        ]
        for tbtn in self._top_tool_btns:
            top_tools_lay.addWidget(tbtn)

        # Group 4 (Right Island): Quick Board Actions (El Açık, Simetri, Geri Al, Temizle, Gizle)
        self._dock_action_box = QWidget(self._dock_right_island)
        self._dock_action_grid = QGridLayout(self._dock_action_box)
        self._dock_action_grid.setContentsMargins(0, 0, 0, 0)
        self._dock_action_grid.setSpacing(3)

        self.ders_symmetry_btn = _make_dock_tool(
            "Simetri",
            "Ayna simetri çizimini aç/kapat (Serbest mod)",
            checkable=True,
        )
        self.ders_symmetry_btn.clicked.connect(self._toggle_symmetry)
        self.ders_symmetry_btn.hide()

        undo_btn = _make_dock_tool("Geri Al", "Son işlemi geri al (Ctrl+Z)")
        undo_btn.clicked.connect(self._undo)
        self.ders_tool_buttons["undo"] = undo_btn

        self.ders_clear_btn = _make_dock_tool("Temizle", "Tahtayı temizle (2 tıkla güvenli)", danger=True)
        self.ders_clear_btn.clicked.connect(self._request_clear)

        self.ders_air_btn = _make_dock_tool(
            "El Açık",
            "Havada el kontrolünü aç/kapat (sadece fareyle yazmak için kapat)",
            checkable=True,
        )
        self.ders_air_btn.setChecked(True)
        self.ders_air_btn.toggled.connect(self._toggle_air_control)

        self.dock_collapse_btn = _make_dock_tool("Gizle", "Yüzen menüyü küçült")
        self.dock_collapse_btn.clicked.connect(lambda: self._set_dock_collapsed(True))

        self._dock_action_btns: list[QToolButton] = [
            self.ders_air_btn,
            self.ders_symmetry_btn,
            undo_btn,
            self.ders_clear_btn,
            self.dock_collapse_btn,
        ]
        for idx, abtn in enumerate(self._dock_action_btns):
            self._dock_action_grid.addWidget(abtn, 0, idx)
        self._dock_right_layout.addWidget(self._dock_action_box)
        ders_layout.addWidget(self._dock_right_island)

        # Compact floating restore pill when dock is collapsed
        self.dock_restore_btn = QPushButton("☰ Araçlar", self._root)
        self.dock_restore_btn.setObjectName("DockRestoreBtn")
        self.dock_restore_btn.setFixedHeight(40)
        self.dock_restore_btn.setToolTip("Yüzen araç çubuğunu aç")
        self.dock_restore_btn.clicked.connect(lambda: self._set_dock_collapsed(False))
        self.dock_restore_btn.hide()

        # Dedicated bottom-right Fullscreen FAB + Fullscreen ESC toast
        self.fullscreen_fab = QPushButton("⛶ Tam Ekran", self._root)
        self.fullscreen_fab.setObjectName("FullscreenFab")
        self.fullscreen_fab.setFixedHeight(38)
        self.fullscreen_fab.setCursor(Qt.CursorShape.PointingHandCursor)
        self.fullscreen_fab.setToolTip("Tam ekranı aç / kapat (F11)")
        self.fullscreen_fab.clicked.connect(self._fullscreen)

        # Bottom-left Multi-Page Notebook & PDF Export Bar
        self.page_bar = _AeroGlassFrame(self._root, radius=16.0, glass_provider=self._glass_state)
        self.page_bar.setObjectName("PageBar")
        self._glass_panels.append(self.page_bar)
        self.page_bar.setFixedHeight(42)
        pb_lay = QHBoxLayout(self.page_bar)
        pb_lay.setContentsMargins(6, 4, 6, 4)
        pb_lay.setSpacing(3)

        self.btn_page_prev = QPushButton("◀")
        self.btn_page_prev.setObjectName("PageBarBtn")
        self.btn_page_prev.setFixedSize(30, 32)
        self.btn_page_prev.setToolTip("Önceki sayfa (PgUp)")
        self.btn_page_prev.clicked.connect(self._prev_page)

        self.page_indicator_lbl = QPushButton("📑 1 / 1 ▸")
        self.page_indicator_lbl.setObjectName("PageToggleBtn")
        self.page_indicator_lbl.setFixedHeight(32)
        self.page_indicator_lbl.setMinimumWidth(84)
        self.page_indicator_lbl.setToolTip("Sayfalar çekmecesini aç / kapat (sayfa seç, adlandır, sil)")
        self.page_indicator_lbl.clicked.connect(self._toggle_page_drawer)

        self.btn_page_next = QPushButton("▶")
        self.btn_page_next.setObjectName("PageBarBtn")
        self.btn_page_next.setFixedSize(30, 32)
        self.btn_page_next.setToolTip("Sonraki sayfa (PgDown)")
        self.btn_page_next.clicked.connect(self._next_page)

        self.btn_page_add = QPushButton("+")
        self.btn_page_add.setObjectName("PageBarBtn")
        self.btn_page_add.setFixedSize(30, 32)
        self.btn_page_add.setToolTip("Yeni sayfa ekle (Ctrl+Shift+N)")
        self.btn_page_add.clicked.connect(self._add_page)

        pb_sep = QFrame(self.page_bar)
        pb_sep.setObjectName("DockSep")
        pb_sep.setFixedSize(1, 20)

        self.btn_export_pdf = QPushButton("PDF")
        self.btn_export_pdf.setObjectName("PagePdfBtn")
        self.btn_export_pdf.setFixedHeight(30)
        self.btn_export_pdf.setToolTip("Tüm sayfaları tek PDF defter olarak kaydet (Ctrl+Shift+P)")
        self.btn_export_pdf.clicked.connect(self._export_notebook_pdf)

        pb_lay.addWidget(self.btn_page_prev)
        pb_lay.addWidget(self.page_indicator_lbl)
        pb_lay.addWidget(self.btn_page_next)
        pb_lay.addWidget(self.btn_page_add)
        pb_sep.hide()
        self.btn_export_pdf.hide()
        self.page_bar.show()

        # Slide-out Page Drawer (thumbnails, select, rename, PDF import, delete)
        self.page_drawer = _AeroGlassFrame(self._root, radius=18.0, glass_provider=self._glass_state)
        self.page_drawer.setObjectName("PageDrawer")
        self._glass_panels.append(self.page_drawer)
        pd_lay = QVBoxLayout(self.page_drawer)
        pd_lay.setContentsMargins(12, 12, 12, 12)
        pd_lay.setSpacing(8)

        pd_head = QHBoxLayout()
        pd_head.setSpacing(6)
        self._page_drawer_title = QLabel("📑 Sayfalar (1)")
        self._page_drawer_title.setStyleSheet("font-size: 13px; font-weight: 700; background: transparent;")
        pd_close = QPushButton("×")
        pd_close.setObjectName("TimerIconBtn")
        pd_close.setFixedSize(26, 26)
        pd_close.setToolTip("Çekmeceyi kapat (Esc)")
        pd_close.clicked.connect(self._close_page_drawer)
        pd_head.addWidget(self._page_drawer_title)
        pd_head.addStretch(1)
        pd_head.addWidget(pd_close)
        pd_lay.addLayout(pd_head)

        pd_act = QHBoxLayout()
        pd_act.setSpacing(6)
        pd_new_btn = QPushButton("+ Yeni Sayfa")
        pd_new_btn.setObjectName("PagePdfBtn")
        pd_new_btn.setFixedHeight(30)
        pd_new_btn.setToolTip("Yeni boş sayfa ekle (Ctrl+Shift+N)")
        pd_new_btn.clicked.connect(self._add_page)
        pd_pdf_in_btn = QPushButton("📄 PDF Ekle")
        pd_pdf_in_btn.setObjectName("TimerMiniBtn")
        pd_pdf_in_btn.setFixedHeight(30)
        pd_pdf_in_btn.setToolTip("PDF dosyasını sayfalara içe aktar")
        pd_pdf_in_btn.clicked.connect(self._open_pdf_import_dialog)
        pd_act.addWidget(pd_new_btn, 1)
        pd_act.addWidget(pd_pdf_in_btn, 1)
        pd_lay.addLayout(pd_act)

        self._page_drawer_scroll = QScrollArea(self.page_drawer)
        self._page_drawer_scroll.setWidgetResizable(True)
        self._page_drawer_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._page_drawer_scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAsNeeded)
        self._page_drawer_scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._page_drawer_scroll.setStyleSheet("background: transparent;")
        self._page_drawer_scroll.viewport().setStyleSheet("background: transparent;")
        self._page_drawer_content = QWidget()
        self._page_drawer_content.setStyleSheet("background: transparent;")
        self._page_drawer_list_lay = QVBoxLayout(self._page_drawer_content)
        self._page_drawer_list_lay.setContentsMargins(0, 2, 6, 2)
        self._page_drawer_list_lay.setSpacing(8)
        self._page_drawer_list_lay.addStretch(1)
        self._page_drawer_scroll.setWidget(self._page_drawer_content)
        pd_lay.addWidget(self._page_drawer_scroll, 1)

        pd_export_btn = QPushButton("⬇ Tümünü PDF Kaydet")
        pd_export_btn.setObjectName("TimerMiniBtn")
        pd_export_btn.setFixedHeight(32)
        pd_export_btn.setToolTip("Tüm sayfaları tek PDF defter olarak kaydet (Ctrl+Shift+P)")
        pd_export_btn.clicked.connect(self._export_notebook_pdf)
        pd_lay.addWidget(pd_export_btn)
        self.page_drawer.hide()

        self.fullscreen_esc_toast = QLabel("Tam ekrandan çıkmak için ESC tuşuna basın", self._root)
        self.fullscreen_esc_toast.setObjectName("EscToast")
        self.fullscreen_esc_toast.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.fullscreen_esc_toast.hide()

        # Floating Glass Confirmation Capsule for 2x Open-Close Clear Gesture
        self.clear_confirm_card = _AeroGlassFrame(self._root, radius=18.0, glass_provider=self._glass_state)
        self.clear_confirm_card.setObjectName("ClearConfirmCard")
        self._glass_panels.append(self.clear_confirm_card)
        cc_lay = QHBoxLayout(self.clear_confirm_card)
        cc_lay.setContentsMargins(16, 10, 14, 10)
        cc_lay.setSpacing(10)
        self.clear_confirm_label = QLabel("Tahta temizlensin mi?", self.clear_confirm_card)
        self.clear_confirm_label.setStyleSheet("font-size: 13px; font-weight: 600; background: transparent;")
        self.clear_confirm_ok_btn = QPushButton("✓ Temizle", self.clear_confirm_card)
        self.clear_confirm_ok_btn.setObjectName("ClearConfirmDangerBtn")
        self.clear_confirm_ok_btn.setFixedHeight(34)
        self.clear_confirm_ok_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clear_confirm_ok_btn.clicked.connect(self._confirm_double_open_clear)
        self.clear_confirm_cancel_btn = QPushButton("✕ İptal", self.clear_confirm_card)
        self.clear_confirm_cancel_btn.setObjectName("ClearConfirmCancelBtn")
        self.clear_confirm_cancel_btn.setFixedHeight(34)
        self.clear_confirm_cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.clear_confirm_cancel_btn.clicked.connect(self._cancel_double_open_clear)
        cc_lay.addWidget(self.clear_confirm_label)
        cc_lay.addWidget(self.clear_confirm_ok_btn)
        cc_lay.addWidget(self.clear_confirm_cancel_btn)
        self.clear_confirm_card.hide()
        self._clear_confirm_timer = QTimer(self)
        self._clear_confirm_timer.setSingleShot(True)
        self._clear_confirm_timer.setInterval(6000)
        self._clear_confirm_timer.timeout.connect(self._cancel_double_open_clear)

        # Floating Glass Update Notification Capsule (mouse-only, 3 themes + Aero compatible)
        self.update_banner = _AeroGlassFrame(self._root, radius=16.0, glass_provider=self._glass_state)
        self.update_banner.setObjectName("UpdateBanner")
        self._glass_panels.append(self.update_banner)
        ub_lay = QHBoxLayout(self.update_banner)
        ub_lay.setContentsMargins(14, 8, 10, 8)
        ub_lay.setSpacing(10)
        self.update_banner_label = QLabel("", self.update_banner)
        self.update_banner_label.setObjectName("UpdateBannerText")
        self.update_download_btn = QPushButton("İndir", self.update_banner)
        self.update_download_btn.setObjectName("UpdateDownloadBtn")
        self.update_download_btn.setFixedHeight(28)
        self.update_download_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.update_download_btn.clicked.connect(self._open_update_download)
        self.update_close_btn = QPushButton("✕", self.update_banner)
        self.update_close_btn.setObjectName("UpdateCloseBtn")
        self.update_close_btn.setFixedSize(26, 26)
        self.update_close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.update_close_btn.setToolTip("Bu sürüm bildirimini kapat")
        self.update_close_btn.clicked.connect(self._dismiss_update_banner)
        ub_lay.addWidget(self.update_banner_label)
        ub_lay.addWidget(self.update_download_btn)
        ub_lay.addWidget(self.update_close_btn)
        self.update_banner.hide()

        # Hidden proxy buttons for air-dwell triggering on board-painted bg_image action capsule
        self._air_bg_done_btn = QPushButton("✓ Tamam, Üzerine Yaz", self)
        self._air_bg_done_btn.hide()
        self._air_bg_done_btn.clicked.connect(lambda: self.board.set_background_image_selected(False))
        self._air_bg_clear_btn = QPushButton("✕ Resmi Kaldır", self)
        self._air_bg_clear_btn.hide()
        self._air_bg_clear_btn.clicked.connect(self._clear_bg_image)
        self._air_sel_done_btn = QPushButton("✓ Tamam", self)
        self._air_sel_done_btn.hide()
        self._air_sel_done_btn.clicked.connect(self._finish_stroke_selection)
        self._air_sel_delete_btn = QPushButton("✕ Sil", self)
        self._air_sel_delete_btn.hide()
        self._air_sel_delete_btn.clicked.connect(self._delete_selected_strokes)
        self._air_sel_action_btns: dict[str, QPushButton] = {}

        # --- Floating Popovers inside _root ---
        self._popovers: dict[str, QFrame] = {}
        self._popover_triggers: dict[str, QAbstractButton] = {
            "pen": self.ders_tool_buttons["pen"],
            "eraser": self.ders_tool_buttons["eraser"],
            "shape": self.ders_tool_buttons["shape"],
            "thickness": self.dock_thickness_btn,
            "color": self.dock_color_picker_btn,
            "env": self.ders_env_btn,
            "guide": self.ders_guide_btn,
            "lesson_timer": self.lesson_timer_mode_btn,
        }
        self._build_dock_popovers()
        for pname, trig in self._popover_triggers.items():
            if pname != "thickness":
                trig.installEventFilter(self)

        # 3. Main Body (Left Rail + Board + Studio Inspector + Settings Drawer)
        body = QWidget()
        body_layout = QHBoxLayout(body)
        body_layout.setContentsMargins(0, 0, 0, 0)
        body_layout.setSpacing(0)
        outer.addWidget(body, 1)

        # Left Slim Icon Rail (Studio Mode)
        self.studio_rail = QFrame()
        self.studio_rail.setObjectName("StudioRail")
        self.studio_rail.setFixedWidth(56)
        rail_layout = QVBoxLayout(self.studio_rail)
        rail_layout.setContentsMargins(7, 12, 7, 12)
        rail_layout.setSpacing(8)
        self.rail_buttons: dict[str, QPushButton] = {}
        for bid, tip in (
            ("pen", "Kalem (E)"),
            ("eraser", "Silgi (E)"),
            ("shape", "Şekiller"),
            ("undo", "Geri al (Ctrl+Z)"),
        ):
            btn = QPushButton()
            btn.setObjectName("RailBtn")
            btn.setFixedSize(40, 40)
            btn.setIconSize(QSize(20, 20))
            btn.setToolTip(tip)
            if bid in ("pen", "eraser", "shape"):
                btn.setCheckable(True)
                btn.clicked.connect(lambda _, t=bid: self._select_tool(t))
            else:
                btn.clicked.connect(self._undo)
            self.rail_buttons[bid] = btn
            rail_layout.addWidget(btn)
        rail_layout.addStretch(1)
        full_rail = QPushButton()
        full_rail.setObjectName("RailBtn")
        full_rail.setFixedSize(40, 40)
        full_rail.setIconSize(QSize(20, 20))
        full_rail.setToolTip("Tam ekran (F11)")
        full_rail.clicked.connect(self._fullscreen)
        self.rail_buttons["fullscreen"] = full_rail
        rail_layout.addWidget(full_rail)
        body_layout.addWidget(self.studio_rail)

        # Center Canvas Board + Floating Equation Panel
        self.board = Board(
            self.drawing,
            self.metrics,
            self.toolbar,
            self._handle_toolbar_click,
            self._handle_pointer_event,
            self._on_board_image_dropped,
            self._on_board_image_rect_changed,
            self._on_board_image_selection_changed,
            self._on_board_image_cleared,
            self._on_status_badge_dismissed,
            self._delete_selected_strokes,
            self._on_board_selection_styled,
        )
        self.board.bottom_reach_crop = init_bottom_reach_crop
        self.board.set_camera_bg_mode(init_camera_bg_mode)
        self.air_cursor_overlay = AirCursorOverlay(self._root)
        self.equation_panel = EquationPanel(self.board)
        self.equation_panel.plot_requested.connect(self._plot_equation)
        self.equation_panel.roi_requested.connect(self._toggle_roi_mode)
        self.equation_panel.axes_requested.connect(self._toggle_axes_guide)
        self.equation_panel.keypoints_toggled.connect(self._on_keypoints_toggled)
        self.equation_panel.delete_graph_requested.connect(self._delete_graph_strokes)
        self.equation_panel.recolor_graph_requested.connect(self._recolor_graph_strokes)
        self.equation_panel.parametric_changed.connect(self._update_parametric_equation)
        self.equation_panel.size_changed.connect(self._position_equation_panel)
        self.equation_panel.hide()

        # Calm Apple / GoodNotes / Notion style unified startup & gesture guide card on board
        self.onboarding_card = _OnboardingCardFrame(self.board, radius=18.0, glass_provider=self._glass_state)
        self.onboarding_card.setObjectName("OnboardingCard")
        self._glass_panels.append(self.onboarding_card)
        onb_lay = QVBoxLayout(self.onboarding_card)
        onb_lay.setContentsMargins(20, 16, 18, 16)
        onb_lay.setSpacing(12)

        onb_top = QHBoxLayout()
        onb_top.setSpacing(10)
        onb_hdr_col = QVBoxLayout()
        onb_hdr_col.setSpacing(3)
        self.onboarding_title = QLabel("Çizime hazır")
        self.onboarding_title.setObjectName("OnboardingTitle")
        self.onboarding_subtitle = QLabel(
            "Kameran aranıyor, istersen hemen fareyle başlayabilirsin."
            if auto_scan
            else "Kameran hazır. Havada el hareketleriyle veya fareyle yazabilirsin."
        )
        self.onboarding_subtitle.setObjectName("OnboardingSubtitle")
        self.onboarding_subtitle.setWordWrap(True)
        onb_hdr_col.addWidget(self.onboarding_title)
        onb_hdr_col.addWidget(self.onboarding_subtitle)
        onb_top.addLayout(onb_hdr_col, 1)

        self.onboarding_close_btn = QPushButton("×")
        self.onboarding_close_btn.setObjectName("OnboardingCloseBtn")
        self.onboarding_close_btn.setFixedSize(28, 28)
        self.onboarding_close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.onboarding_close_btn.setToolTip("Kapat")
        self.onboarding_close_btn.clicked.connect(self._dismiss_onboarding_card)
        onb_top.addWidget(self.onboarding_close_btn, 0, Qt.AlignmentFlag.AlignTop)
        onb_lay.addLayout(onb_top)

        onb_strip = QFrame()
        onb_strip.setObjectName("OnboardingStrip")
        strip_lay = QHBoxLayout(onb_strip)
        strip_lay.setContentsMargins(14, 12, 14, 12)
        strip_lay.setSpacing(12)

        left_item = QHBoxLayout()
        left_item.setSpacing(10)
        self.onboarding_pinch_icon = QLabel()
        self.onboarding_pinch_icon.setFixedSize(44, 44)
        self.onboarding_pinch_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        left_txt = QVBoxLayout()
        left_txt.setSpacing(2)
        pinch_t = QLabel("Çimdikle yaz")
        pinch_t.setObjectName("OnboardingItemTitle")
        pinch_s = QLabel("Başparmak ve işaret parmağını birleştir")
        pinch_s.setObjectName("OnboardingItemSub")
        pinch_s.setWordWrap(True)
        left_txt.addWidget(pinch_t)
        left_txt.addWidget(pinch_s)
        left_item.addWidget(self.onboarding_pinch_icon)
        left_item.addLayout(left_txt, 1)

        onb_div = QFrame()
        onb_div.setObjectName("OnboardingDivider")
        onb_div.setFixedWidth(1)

        right_item = QHBoxLayout()
        right_item.setSpacing(10)
        self.onboarding_palm_icon = QLabel()
        self.onboarding_palm_icon.setFixedSize(44, 44)
        self.onboarding_palm_icon.setAlignment(Qt.AlignmentFlag.AlignCenter)
        right_txt = QVBoxLayout()
        right_txt.setSpacing(2)
        palm_t = QLabel("Avuçla sil")
        palm_t.setObjectName("OnboardingItemTitle")
        palm_s = QLabel("5 parmağını kameraya doğru aç")
        palm_s.setObjectName("OnboardingItemSub")
        palm_s.setWordWrap(True)
        right_txt.addWidget(palm_t)
        right_txt.addWidget(palm_s)
        right_item.addWidget(self.onboarding_palm_icon)
        right_item.addLayout(right_txt, 1)

        strip_lay.addLayout(left_item, 1)
        strip_lay.addWidget(onb_div)
        strip_lay.addLayout(right_item, 1)
        onb_lay.addWidget(onb_strip)

        # Collapsible single-line setup tips strip (collapsed by default)
        self.onboarding_tips_box = QFrame()
        self.onboarding_tips_box.setObjectName("OnboardingTipsBox")
        tips_box_lay = QVBoxLayout(self.onboarding_tips_box)
        tips_box_lay.setContentsMargins(0, 0, 0, 0)
        tips_box_lay.setSpacing(0)

        self.onboarding_tips_toggle = QPushButton()
        self.onboarding_tips_toggle.setObjectName("OnboardingTipsToggle")
        self.onboarding_tips_toggle.setCheckable(True)
        self.onboarding_tips_toggle.setChecked(False)
        self.onboarding_tips_toggle.setFixedHeight(34)
        self.onboarding_tips_toggle.setCursor(Qt.CursorShape.PointingHandCursor)
        self.onboarding_tips_toggle.toggled.connect(self._toggle_onboarding_tips)

        tips_hdr_lay = QHBoxLayout(self.onboarding_tips_toggle)
        tips_hdr_lay.setContentsMargins(12, 0, 12, 0)
        tips_hdr_lay.setSpacing(5)
        self._onboarding_tip_icons: dict[str, QLabel] = {}
        tip_items = (
            ("light", "Önden ışık"),
            ("distance", "50–80 cm"),
            ("camera", "Kamera boşta"),
        )
        for tip_idx, (tip_key, tip_lbl_txt) in enumerate(tip_items):
            if tip_idx > 0:
                dot_lbl = QLabel("·")
                dot_lbl.setObjectName("OnboardingTipsDot")
                dot_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
                tips_hdr_lay.addWidget(dot_lbl)
            icon_lbl = QLabel()
            icon_lbl.setFixedSize(14, 14)
            icon_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            icon_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            self._onboarding_tip_icons[tip_key] = icon_lbl
            txt_lbl = QLabel(tip_lbl_txt)
            txt_lbl.setObjectName("OnboardingTipsSummary")
            txt_lbl.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
            tips_hdr_lay.addWidget(icon_lbl)
            tips_hdr_lay.addWidget(txt_lbl)
        tips_hdr_lay.addStretch(1)
        self.onboarding_tips_chevron = QLabel("Detaylar")
        self.onboarding_tips_chevron.setObjectName("OnboardingTipsToggleLabel")
        self.onboarding_tips_chevron.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        self.onboarding_tips_arrow = QLabel()
        self.onboarding_tips_arrow.setFixedSize(11, 11)
        self.onboarding_tips_arrow.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.onboarding_tips_arrow.setAttribute(Qt.WidgetAttribute.WA_TransparentForMouseEvents, True)
        tips_hdr_lay.addWidget(self.onboarding_tips_chevron)
        tips_hdr_lay.addWidget(self.onboarding_tips_arrow)
        tips_box_lay.addWidget(self.onboarding_tips_toggle)

        self.onboarding_tips_details = QWidget()
        tips_det_lay = QVBoxLayout(self.onboarding_tips_details)
        tips_det_lay.setContentsMargins(12, 0, 12, 10)
        tips_det_lay.setSpacing(6)
        tips_div = QFrame()
        tips_div.setObjectName("OnboardingHDivider")
        tips_div.setFixedHeight(1)
        tips_det_lay.addWidget(tips_div)
        for detail_html in (
            "<b>Önden aydınlatma:</b> Elin iyi ışık alsın; arkanda parlak pencere veya ters ışık olmasın.",
            "<b>Kameranı tam karşına ve dik tut:</b> Ekran çok geriye yatık olursa aşağıya inerken elin kameradan çıkabilir.",
            "<b>İdeal mesafe (50–80 cm):</b> Kameraya yaklaşık bir kol boyu uzakta dur ve çizim yapan elini önde tut.",
            "<b>Kamera erişimi:</b> Zoom veya Teams gibi başka bir uygulama kamerayı kullanmıyor olsun.",
        ):
            d_lbl = QLabel(detail_html)
            d_lbl.setObjectName("OnboardingTipDetail")
            d_lbl.setWordWrap(True)
            d_lbl.setTextFormat(Qt.TextFormat.RichText)
            tips_det_lay.addWidget(d_lbl)
        self.onboarding_tips_details.hide()
        tips_box_lay.addWidget(self.onboarding_tips_details)
        onb_lay.addWidget(self.onboarding_tips_box)

        onb_bot = QHBoxLayout()
        onb_bot.setSpacing(8)
        self.onboarding_footnote = QLabel("Başlatınca otomatik gizlenir")
        self.onboarding_footnote.setObjectName("OnboardingFootnote")
        onb_bot.addWidget(self.onboarding_footnote)
        onb_bot.addStretch(1)
        self.onboarding_mouse_btn = QPushButton("Yalnızca Fare")
        self.onboarding_mouse_btn.setObjectName("OnboardingSecondaryBtn")
        self.onboarding_mouse_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.onboarding_mouse_btn.clicked.connect(self._onboarding_use_mouse_only)
        self.onboarding_start_btn = QPushButton("Kamera aranıyor..." if auto_scan else "Başla")
        self.onboarding_start_btn.setObjectName("OnboardingPrimaryBtn")
        self.onboarding_start_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.onboarding_start_btn.setEnabled(not auto_scan)
        self.onboarding_start_btn.clicked.connect(self._onboarding_primary_clicked)
        onb_bot.addWidget(self.onboarding_mouse_btn)
        onb_bot.addWidget(self.onboarding_start_btn)
        onb_lay.addLayout(onb_bot)
        self.onboarding_card.hide()

        # One-time gentle camera-mode prompt card for bottom-reach crop
        self.bottom_reach_prompt_card = _AeroGlassFrame(self._root, radius=16.0, glass_provider=self._glass_state)
        self.bottom_reach_prompt_card.setObjectName("OnboardingCard")
        self.bottom_reach_prompt_card.setMaximumWidth(420)
        self._glass_panels.append(self.bottom_reach_prompt_card)
        br_lay = QVBoxLayout(self.bottom_reach_prompt_card)
        br_lay.setContentsMargins(16, 14, 16, 14)
        br_lay.setSpacing(8)
        br_title = QLabel("Ekranın Altında Kolay Yazım Açık")
        br_title.setObjectName("OnboardingTitle")
        br_title.setWordWrap(True)
        br_desc = QLabel("Elin ekranın en altına indiğinde yazı kesilmesin diye kamera görüntüsü hafifçe yakınlaştırıldı. İstediğin zaman Ayarlar'dan kapatabilirsin.")
        br_desc.setObjectName("OnboardingSubtitle")
        br_desc.setWordWrap(True)
        br_btns = QHBoxLayout()
        br_btns.setSpacing(8)
        br_btns.addStretch(1)
        self.bottom_reach_prompt_no_btn = QPushButton("Kırpmayı Kapat")
        self.bottom_reach_prompt_no_btn.setObjectName("OnboardingSecondaryBtn")
        self.bottom_reach_prompt_no_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.bottom_reach_prompt_no_btn.clicked.connect(self._dismiss_bottom_reach_prompt)
        self.bottom_reach_prompt_yes_btn = QPushButton("Anladım")
        self.bottom_reach_prompt_yes_btn.setObjectName("OnboardingPrimaryBtn")
        self.bottom_reach_prompt_yes_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.bottom_reach_prompt_yes_btn.clicked.connect(self._accept_bottom_reach_prompt)
        self.bottom_reach_prompt_no_btn.hide()
        br_btns.addWidget(self.bottom_reach_prompt_yes_btn)
        br_lay.addWidget(br_title)
        br_lay.addWidget(br_desc)
        br_lay.addLayout(br_btns)
        self.bottom_reach_prompt_card.hide()

        # Backward-compatible aliases so existing references point to the unified card
        self.start_overlay = self.onboarding_card
        self.start_overlay_sub = self.onboarding_subtitle
        self.start_camera_big_btn = self.onboarding_start_btn
        self.start_mouse_only_btn = self.onboarding_mouse_btn

        # Calm 3-stage live guided pinch calibration card floating above the board
        self._calibration_card_stage: str = "intro"
        self._calibration_countdown_sec: int = 0
        self._calibration_countdown_timer = QTimer(self)
        self._calibration_countdown_timer.setSingleShot(False)
        self._calibration_countdown_timer.setInterval(1000)
        self._calibration_countdown_timer.timeout.connect(self._on_calibration_countdown_tick)
        self._calibration_done_timer = QTimer(self)
        self._calibration_done_timer.setSingleShot(True)
        self._calibration_done_timer.setInterval(1800)
        self._calibration_done_timer.timeout.connect(self._hide_calibration_card)

        self.calibration_card = _OnboardingCardFrame(self.board)
        self.calibration_card.setObjectName("CalibrationCard")
        cal_lay = QVBoxLayout(self.calibration_card)
        cal_lay.setContentsMargins(18, 14, 14, 14)
        cal_lay.setSpacing(10)

        cal_hdr = QHBoxLayout()
        cal_hdr.setSpacing(12)
        cal_hdr_left = QVBoxLayout()
        cal_hdr_left.setSpacing(4)
        cal_badge_row = QHBoxLayout()
        cal_badge_row.setContentsMargins(0, 0, 0, 0)
        cal_badge_row.setSpacing(6)
        self.calibration_step_badge = QLabel("Hazırlık")
        self.calibration_step_badge.setObjectName("CalibrationStepBadge")
        self.calibration_step_badge.setSizePolicy(QSizePolicy.Policy.Maximum, QSizePolicy.Policy.Fixed)
        cal_badge_row.addWidget(self.calibration_step_badge)
        cal_badge_row.addStretch(1)
        cal_hdr_left.addLayout(cal_badge_row)

        cal_title_row = QHBoxLayout()
        cal_title_row.setSpacing(8)
        self.calibration_countdown_lbl = QLabel("5")
        self.calibration_countdown_lbl.setObjectName("CalibrationCountdown")
        self.calibration_countdown_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.calibration_countdown_lbl.hide()
        self.calibration_title = QLabel("El kalibrasyonu")
        self.calibration_title.setObjectName("CalibrationTitle")
        self.calibration_title.setWordWrap(True)
        self.calibration_title.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        cal_title_row.addWidget(self.calibration_countdown_lbl, 0, Qt.AlignmentFlag.AlignVCenter)
        cal_title_row.addWidget(self.calibration_title, 1, Qt.AlignmentFlag.AlignVCenter)
        self.calibration_subtitle = QLabel(
            "Doğru ölçüm için başlamadan önce şu adımlara dikkat et:"
        )
        self.calibration_subtitle.setObjectName("CalibrationSubtitle")
        self.calibration_subtitle.setWordWrap(True)
        self.calibration_subtitle.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        cal_hdr_left.addLayout(cal_title_row)
        cal_hdr_left.addWidget(self.calibration_subtitle)
        cal_hdr_left.addStretch(1)
        cal_hdr.addLayout(cal_hdr_left, 1)

        self.calibration_hand_preview = _CalibrationHandPreviewWidget()
        cal_hdr.addWidget(self.calibration_hand_preview, 0, Qt.AlignmentFlag.AlignTop)

        self.calibration_close_btn = QPushButton("×")
        self.calibration_close_btn.setObjectName("CalibrationCloseBtn")
        self.calibration_close_btn.setFixedSize(28, 28)
        self.calibration_close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.calibration_close_btn.setToolTip("Kapat")
        self.calibration_close_btn.clicked.connect(self._cancel_pinch_calibration)
        cal_hdr.addWidget(self.calibration_close_btn, 0, Qt.AlignmentFlag.AlignTop)
        cal_lay.addLayout(cal_hdr)

        self.calibration_intro_strip = QFrame()
        self.calibration_intro_strip.setObjectName("OnboardingStrip")
        intro_lay = QVBoxLayout(self.calibration_intro_strip)
        intro_lay.setContentsMargins(12, 10, 12, 10)
        intro_lay.setSpacing(7)
        self._calibration_intro_icons: dict[str, QLabel] = {}
        for item_idx, (icon_key, item_title, item_desc) in enumerate((
            ("distance", "Mesafe:", "Kameradan yaklaşık bir kol boyu (50–80 cm) uzakta dur."),
            ("light", "Konum & Işık:", "Elini kadrajın ortasında, önden iyi ışık alacak şekilde tut."),
            ("steps", "İki kısa adım:", "Geri sayımdan sonra önce 5 parmağını açık tut, ardından başparmak ve işaret parmağını birleştir."),
        )):
            if item_idx > 0:
                sep = QFrame()
                sep.setObjectName("OnboardingHDivider")
                sep.setFixedHeight(1)
                intro_lay.addWidget(sep)
            row_lay = QHBoxLayout()
            row_lay.setSpacing(10)
            ic_lbl = QLabel()
            ic_lbl.setFixedSize(18, 18)
            ic_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self._calibration_intro_icons[icon_key] = ic_lbl
            txt_lbl = QLabel(f"<b>{item_title}</b> {item_desc}")
            txt_lbl.setObjectName("OnboardingTipDetail")
            txt_lbl.setWordWrap(True)
            txt_lbl.setTextFormat(Qt.TextFormat.RichText)
            row_lay.addWidget(ic_lbl, 0, Qt.AlignmentFlag.AlignTop)
            row_lay.addWidget(txt_lbl, 1)
            intro_lay.addLayout(row_lay)
        cal_lay.addWidget(self.calibration_intro_strip)

        self.calibration_progress_row = QWidget()
        prog_lay = QHBoxLayout(self.calibration_progress_row)
        prog_lay.setContentsMargins(0, 0, 0, 0)
        prog_lay.setSpacing(10)
        self.calibration_progress = QProgressBar()
        self.calibration_progress.setObjectName("CalibrationProgress")
        self.calibration_progress.setRange(0, 100)
        self.calibration_progress.setValue(0)
        self.calibration_progress.setTextVisible(False)
        self.calibration_progress.setFixedHeight(8)
        self.calibration_percent = QLabel("%0")
        self.calibration_percent.setObjectName("CalibrationPercent")
        self.calibration_percent.setMinimumWidth(36)
        self.calibration_percent.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        prog_lay.addWidget(self.calibration_progress, 1)
        prog_lay.addWidget(self.calibration_percent)
        cal_lay.addWidget(self.calibration_progress_row)

        cal_bot = QHBoxLayout()
        cal_bot.setSpacing(10)
        self.calibration_hint = QLabel("Elini kameraya göster")
        self.calibration_hint.setObjectName("CalibrationHint")
        self.calibration_hint.setWordWrap(True)
        cal_bot.addWidget(self.calibration_hint, 1)
        self.calibration_cancel_btn = QPushButton("İptal")
        self.calibration_cancel_btn.setObjectName("CalibrationCancelBtn")
        self.calibration_cancel_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.calibration_cancel_btn.clicked.connect(self._cancel_pinch_calibration)
        self.calibration_start_btn = QPushButton("El Kalibrasyonunu Başlat")
        self.calibration_start_btn.setObjectName("OnboardingPrimaryBtn")
        self.calibration_start_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.calibration_start_btn.clicked.connect(self._begin_calibration_countdown)
        cal_bot.addWidget(self.calibration_cancel_btn)
        cal_bot.addWidget(self.calibration_start_btn)
        cal_lay.addLayout(cal_bot)
        self.calibration_card.hide()

        body_layout.addWidget(self.board, 1)

        # Right Slim Studio Inspector (Studio Mode)
        self.studio_inspector = QFrame()
        self.studio_inspector.setObjectName("StudioInspector")
        self.studio_inspector.setFixedWidth(218)
        insp = QVBoxLayout(self.studio_inspector)
        insp.setContentsMargins(14, 14, 14, 14)
        insp.setSpacing(14)

        color_row = QHBoxLayout()
        color_row.setSpacing(8)
        self.studio_color_buttons: dict[str, QPushButton] = {}
        for hex_c in STUDIO_COLORS:
            sw = QPushButton()
            sw.setFixedSize(36, 36)
            sw.clicked.connect(lambda _, c=hex_c: self._select_preset_color(c))
            self.studio_color_buttons[hex_c] = sw
            color_row.addWidget(sw)
        insp.addLayout(color_row)

        extra_color_row = QHBoxLayout()
        extra_color_row.setSpacing(6)
        self.rainbow_btn = QPushButton("Gökkuşağı")
        self.rainbow_btn.setCheckable(True)
        self.rainbow_btn.clicked.connect(lambda: self._select_preset_color("rainbow"))
        self.color = QPushButton("+ Renk")
        self.color.clicked.connect(self._choose_color)
        self._update_color()
        extra_color_row.addWidget(self.rainbow_btn)
        extra_color_row.addWidget(self.color)
        insp.addLayout(extra_color_row)

        # Wave icon + Width slider
        slider_row = QHBoxLayout()
        slider_row.setSpacing(8)
        self.wave_label = QLabel()
        self.wave_label.setPixmap(tool_icon("wave", "#94a3b8", 20).pixmap(20, 20))
        self.width_slider = QSlider(Qt.Orientation.Horizontal)
        self.width_slider.setRange(1, 30)
        self.width_slider.setValue(self.drawing.width)
        self.width_slider.valueChanged.connect(self._set_width)
        self.width_readout = QLabel(f"{self.drawing.width} px")
        self.width_readout.setObjectName("MutedLabel")
        slider_row.addWidget(self.wave_label)
        slider_row.addWidget(self.width_slider, 1)
        slider_row.addWidget(self.width_readout)
        insp.addLayout(slider_row)

        # Pen nib selector
        nib_label = QLabel("KALEM UCU")
        nib_label.setObjectName("MutedLabel")
        insp.addWidget(nib_label)
        nib_row = QHBoxLayout()
        nib_row.setSpacing(4)
        self.nib_buttons: dict[str, QPushButton] = {}
        for ptype, label in (("marker", "İnce"), ("fountain", "Kaligrafi"), ("highlighter", "Fosfor")):
            btn = QPushButton(label)
            btn.setObjectName("SegBtn")
            btn.setCheckable(True)
            btn.clicked.connect(lambda _, pt=ptype: self._set_pen_type(pt))
            self.nib_buttons[ptype] = btn
            nib_row.addWidget(btn)
        insp.addLayout(nib_row)

        # Smart shapes & quick actions
        shape_label = QLabel("AKILLI ARAÇLAR")
        shape_label.setObjectName("MutedLabel")
        insp.addWidget(shape_label)
        self.smart_shape_toggle = _SwitchToggleButton("Akıllı Şekil (S)")
        self.smart_shape_toggle.setObjectName("PopToggleBtn")
        self.smart_shape_toggle.setMinimumHeight(36)
        self.smart_shape_toggle.toggled.connect(self._smart_shape_toggled)
        insp.addWidget(self.smart_shape_toggle)

        convert_shape = QPushButton("Şekle Dönüştür (G)")
        convert_shape.clicked.connect(self._convert_last_shape)
        insp.addWidget(convert_shape)

        math_btn = QPushButton("f(x) Denklem → Grafik (M)")
        math_btn.clicked.connect(self._toggle_equation_panel)
        insp.addWidget(math_btn)

        env_row = QHBoxLayout()
        env_row.setSpacing(6)
        env_btn = QPushButton("Ortam (B)")
        env_btn.clicked.connect(self._cycle_board_mode)
        guide_btn = QPushButton("Kılavuz (K)")
        guide_btn.clicked.connect(self._cycle_guide)
        env_row.addWidget(env_btn)
        env_row.addWidget(guide_btn)
        insp.addLayout(env_row)

        io_row = QHBoxLayout()
        io_row.setSpacing(6)
        self.studio_image_btn = QPushButton("Belge Ekle")
        self.studio_image_btn.clicked.connect(self._open_bg_image_dialog)
        self.studio_save_btn = QPushButton("Kaydet")
        self.studio_save_btn.setToolTip("Tahtayı PNG resmi olarak kaydet (Ctrl+S)")
        self.studio_save_btn.clicked.connect(self._save_board_png)
        io_row.addWidget(self.studio_image_btn)
        io_row.addWidget(self.studio_save_btn)
        insp.addLayout(io_row)

        self.clear_btn = QPushButton("Tahtayı Temizle")
        self.clear_btn.clicked.connect(self._request_clear)
        insp.addWidget(self.clear_btn)
        insp.addStretch(1)
        body_layout.addWidget(self.studio_inspector)

        # 4. Right Floating Settings Drawer (opens over right edge from header Ayarlar button)
        self.settings_drawer = _AeroGlassFrame(self._root, radius=18.0, glass_provider=self._glass_state)
        self.settings_drawer.setObjectName("SettingsDrawer")
        self._glass_panels.append(self.settings_drawer)
        self.settings_drawer.setFixedWidth(368)
        drawer_outer = QVBoxLayout(self.settings_drawer)
        drawer_outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setObjectName("SettingsScroll")
        scroll.setWidgetResizable(True)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOn)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        self._settings_scroll = scroll
        drawer_content = QWidget()
        drawer_content.setObjectName("SettingsDrawerContent")
        drawer_content.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self._settings_drawer_content = drawer_content
        drawer_layout = QVBoxLayout(drawer_content)
        self._settings_drawer_layout = drawer_layout
        drawer_layout.setContentsMargins(12, 12, 12, 12)
        drawer_layout.setSpacing(10)

        # Header
        drawer_hdr = QHBoxLayout()
        hdr_title = QLabel("Ayarlar")
        hdr_title.setStyleSheet("font-weight: 700; font-size: 14px;")
        close_drawer_btn = QPushButton("✕")
        close_drawer_btn.setFixedSize(28, 28)
        close_drawer_btn.clicked.connect(lambda: self.settings_toggle.setChecked(False))
        drawer_hdr.addWidget(hdr_title)
        drawer_hdr.addStretch(1)
        drawer_hdr.addWidget(close_drawer_btn)
        drawer_layout.addLayout(drawer_hdr)

        # Project save/open buttons (placed inside Gelişmiş Ayarlar to keep main panel clean)
        proj_row_widget = QWidget()
        proj_row = QHBoxLayout(proj_row_widget)
        proj_row.setContentsMargins(0, 0, 0, 0)
        proj_row.setSpacing(6)
        self.btn_save_project = QPushButton("Projeyi Kaydet (.geoair)")
        self.btn_save_project.setToolTip("Tüm sayfaları düzenlenebilir proje dosyası olarak kaydet (Ctrl+Shift+S)")
        self.btn_save_project.clicked.connect(self._save_project_dialog)
        self.btn_open_project = QPushButton("Proje Aç")
        self.btn_open_project.setToolTip("Kaydedilmiş .geoair projesini aç (Ctrl+O)")
        self.btn_open_project.clicked.connect(self._open_project_dialog)
        proj_row.addWidget(self.btn_save_project, 3)
        proj_row.addWidget(self.btn_open_project, 2)

        # --- Card 0: Hazır Kullanım Modu (Öğretmen / Çocuk) ---
        preset_card = QGroupBox("Hazır Kullanım Modu")
        preset_lay = QVBoxLayout(preset_card)
        preset_lay.setSpacing(6)
        preset_row = QHBoxLayout()
        preset_row.setSpacing(6)
        self.btn_preset_teacher = QPushButton("Çalışma")
        self.btn_preset_child = QPushButton("Serbest")
        for b in (self.btn_preset_teacher, self.btn_preset_child):
            b.setMinimumHeight(34)
        self.btn_preset_teacher.clicked.connect(self._apply_preset_teacher)
        self.btn_preset_child.clicked.connect(self._apply_preset_child)
        preset_row.addWidget(self.btn_preset_teacher)
        preset_row.addWidget(self.btn_preset_child)
        preset_lay.addLayout(preset_row)
        theme_lbl = QLabel("Tema")
        theme_lbl.setObjectName("MutedLabel")
        theme_lbl.hide()
        preset_lay.addWidget(theme_lbl)
        theme_col = QVBoxLayout()
        theme_col.setSpacing(5)
        self.theme_choice_btns: dict[str, QPushButton] = {}
        for _tkey in UI_THEME_ORDER:
            _tbtn = QPushButton(UI_THEME_LABELS[_tkey])
            _tbtn.setObjectName("ThemeSettingBtn")
            _tbtn.setCheckable(True)
            _tbtn.setMinimumHeight(34)
            _tbtn.setIcon(ThemePickerDialog._make_theme_preview_icon(_tkey))
            _tbtn.setIconSize(QSize(30, 20))
            _tbtn.setToolTip(UI_THEME_DESCRIPTIONS[_tkey])
            _tbtn.clicked.connect(lambda _=False, tk=_tkey: self._set_ui_theme(tk))
            _tbtn.hide()
            self.theme_choice_btns[_tkey] = _tbtn
            theme_col.addWidget(_tbtn)
        self.btn_theme_apple_dark = self.theme_choice_btns["apple_dark"]
        self.btn_theme_notion_dark = self.theme_choice_btns["notion_dark"]
        self.btn_theme_goodnotes_light = self.theme_choice_btns["goodnotes_light"]
        # Backward-compatible aliases
        self.btn_theme_dark = self.btn_theme_apple_dark
        self.btn_theme_light = self.btn_theme_goodnotes_light
        preset_lay.addLayout(theme_col)
        preset_hint = QLabel("Tek tıkla en rahat kalem, defter ve tema ayarlarını hazırlar.")
        preset_hint.setWordWrap(True)
        preset_hint.setObjectName("MutedLabel")
        preset_lay.addWidget(preset_hint)
        drawer_layout.addWidget(preset_card)

        # --- Card 1: Nasıl Yazılsın? ---
        write_card = QGroupBox("Nasıl Yazılsın?")
        write_lay = QVBoxLayout(write_card)
        write_lay.setSpacing(8)

        # Hidden/synced combobox preserved for test compatibility + clean segmented buttons
        self.gesture_mode_select = QComboBox()
        for mode in GESTURE_MODES:
            self.gesture_mode_select.addItem(GESTURE_MODE_LABELS[mode], mode)
        self.gesture_mode_select.setCurrentIndex(GESTURE_MODES.index(self.gesture.mode))
        self.gesture_mode_select.currentIndexChanged.connect(self._gesture_mode_changed)
        self.gesture_mode_select.hide()

        mode_row = QHBoxLayout()
        mode_row.setSpacing(8)
        self.btn_mode_pinch = _GestureModeCardButton(
            "pinch",
            "Çimdik",
            "İki parmağı birleştir",
            badge="Önerilen",
        )
        self.btn_mode_index = _GestureModeCardButton(
            "index",
            "Tek Parmak",
            "İşaret parmağını kaldır",
        )
        self.btn_mode_pinch.setChecked(self.gesture.mode == "pinch")
        self.btn_mode_index.setChecked(self.gesture.mode == "index")
        self.btn_mode_pinch.clicked.connect(lambda: self._select_gesture_mode_btn("pinch"))
        self.btn_mode_index.clicked.connect(lambda: self._select_gesture_mode_btn("index"))
        mode_row.addWidget(self.btn_mode_pinch, 1)
        mode_row.addWidget(self.btn_mode_index, 1)
        write_lay.addLayout(mode_row)

        self.mode_guide_strip = QFrame()
        self.mode_guide_strip.setObjectName("ModeGuideStrip")
        guide_lay = QHBoxLayout(self.mode_guide_strip)
        guide_lay.setContentsMargins(10, 8, 10, 8)
        guide_lay.setSpacing(8)

        def _make_guide_dot(hex_color: str) -> QLabel:
            dot = QLabel()
            dot.setFixedSize(9, 14)
            dot.setAlignment(Qt.AlignmentFlag.AlignCenter)
            pm = QPixmap(18, 28)
            pm.setDevicePixelRatio(2.0)
            pm.fill(Qt.GlobalColor.transparent)
            dp = QPainter(pm)
            dp.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            dp.setPen(Qt.PenStyle.NoPen)
            dp.setBrush(QColor(hex_color))
            dp.drawEllipse(QRectF(1.5, 4.0, 6.0, 6.0))
            dp.end()
            dot.setPixmap(pm)
            return dot

        w_col = QHBoxLayout()
        w_col.setContentsMargins(0, 0, 0, 0)
        w_col.setSpacing(5)
        self.mode_write_label = QLabel(
            "YAZ: Başparmak + işaret birleşik"
            if self.gesture.mode == "pinch"
            else "YAZ: Yalnızca işaret parmağı açık"
        )
        self.mode_write_label.setObjectName("ModeGuideText")
        self.mode_write_label.setWordWrap(True)
        w_col.addWidget(_make_guide_dot("#22c55e"), 0, Qt.AlignmentFlag.AlignTop)
        w_col.addWidget(self.mode_write_label, 1)

        guide_sep = QFrame()
        guide_sep.setObjectName("ModeGuideSep")
        guide_sep.setFixedWidth(1)

        s_col = QHBoxLayout()
        s_col.setContentsMargins(0, 0, 0, 0)
        s_col.setSpacing(5)
        self.mode_stop_label = QLabel(
            "DUR: Parmakları birbirinden ayır"
            if self.gesture.mode == "pinch"
            else "DUR: Diğer parmakları aç (V / avuç)"
        )
        self.mode_stop_label.setObjectName("ModeGuideText")
        self.mode_stop_label.setWordWrap(True)
        s_col.addWidget(_make_guide_dot("#f59e0b"), 0, Qt.AlignmentFlag.AlignTop)
        s_col.addWidget(self.mode_stop_label, 1)

        guide_lay.addLayout(w_col, 1)
        guide_lay.addWidget(guide_sep)
        guide_lay.addLayout(s_col, 1)
        write_lay.addWidget(self.mode_guide_strip)

        # Dominant Hand lock (Otomatik / Sağ El / Sol El)
        dom_lbl = QLabel("Baskın El")
        write_lay.addWidget(dom_lbl)
        self.dominant_hand_select = QComboBox()
        for dh_mode in DOMINANT_HAND_MODES:
            self.dominant_hand_select.addItem(DOMINANT_HAND_LABELS[dh_mode], dh_mode)
        self.dominant_hand_select.setCurrentIndex(DOMINANT_HAND_MODES.index(self.dominant_hand))
        self.dominant_hand_select.currentIndexChanged.connect(self._dominant_hand_changed)
        self.dominant_hand_select.hide()

        dom_row = QHBoxLayout()
        dom_row.setSpacing(6)
        self.dominant_hand_buttons: dict[str, QPushButton] = {}
        for dh_mode in DOMINANT_HAND_MODES:
            dh_btn = QPushButton(DOMINANT_HAND_LABELS[dh_mode])
            dh_btn.setCheckable(True)
            dh_btn.setMinimumHeight(32)
            dh_btn.setChecked(self.dominant_hand == dh_mode)
            dh_btn.clicked.connect(lambda _, m=dh_mode: self._select_dominant_hand_btn(m))
            self.dominant_hand_buttons[dh_mode] = dh_btn
            dom_row.addWidget(dh_btn)
        write_lay.addLayout(dom_row)

        # Smoothing Slider (1..5) in everyday Turkish
        sm_hdr = QHBoxLayout()
        sm_hdr.addWidget(QLabel("Yazı Yumuşaklığı"))
        sm_hdr.addStretch(1)
        self.smooth_slider_label = QLabel("Dengeli")
        self.smooth_slider_label.setObjectName("MutedLabel")
        sm_hdr.addWidget(self.smooth_slider_label)
        write_lay.addLayout(sm_hdr)

        self.smooth_slider = QSlider(Qt.Orientation.Horizontal)
        self.smooth_slider.setRange(1, 5)
        self.smooth_slider.setValue(3)
        self.smooth_slider.valueChanged.connect(self._smooth_slider_changed)
        write_lay.addWidget(self.smooth_slider)

        sm_ends = QHBoxLayout()
        sm_l = QLabel("Hızlı tepki")
        sm_l.setObjectName("MutedLabel")
        sm_r = QLabel("Daha düzgün çizgi")
        sm_r.setObjectName("MutedLabel")
        sm_ends.addWidget(sm_l)
        sm_ends.addStretch(1)
        sm_ends.addWidget(sm_r)
        write_lay.addLayout(sm_ends)

        self.bottom_reach_crop_check = QCheckBox("Alt Kısımda Kolay Yazım")
        self.bottom_reach_crop_check.setToolTip(
            "Kamerayı %10 yukarı çerçeveler; sabit kameralarda alt menüye erişimi kolaylaştırır."
        )
        self.bottom_reach_crop_check.setChecked(self.gesture.bottom_reach_crop)
        self.bottom_reach_crop_check.toggled.connect(self._gesture_settings)
        write_lay.addWidget(self.bottom_reach_crop_check)
        br_hint = QLabel(
            "Ekranın en altına yazarken çizgi kesiliyorsa aç; alttaki düğmelere yakınken elini daha rahat görür."
        )
        br_hint.setWordWrap(True)
        br_hint.setObjectName("MutedLabel")
        write_lay.addWidget(br_hint)
        drawer_layout.addWidget(write_card)

        # Pinch Sensitivity & Calibration controls (placed inside Gelişmiş Ayarlar)
        pinch_adv_widget = QWidget()
        pinch_adv_lay = QVBoxLayout(pinch_adv_widget)
        pinch_adv_lay.setContentsMargins(0, 0, 0, 0)
        pinch_adv_lay.setSpacing(6)
        pt_hdr = QHBoxLayout()
        pt_hdr.addWidget(QLabel("Tutma Hassasiyeti"))
        pt_hdr.addStretch(1)
        self.pinch_slider_label = QLabel(self._friendly_pinch_label(self.gesture.pinch_start))
        self.pinch_slider_label.setObjectName("MutedLabel")
        pt_hdr.addWidget(self.pinch_slider_label)
        pinch_adv_lay.addLayout(pt_hdr)

        self.pinch_slider = QSlider(Qt.Orientation.Horizontal)
        self.pinch_slider.setRange(16, 45)
        self.pinch_slider.setValue(int(round(self.gesture.pinch_start * 100)))
        self.pinch_slider.valueChanged.connect(self._pinch_slider_changed)
        pinch_adv_lay.addWidget(self.pinch_slider)

        self.calibrate_btn = QPushButton("Elimi Tanı (Otomatik Ayar)")
        self.calibrate_btn.setMinimumHeight(34)
        self.calibrate_btn.clicked.connect(self._start_pinch_calibration)
        pinch_adv_lay.addWidget(self.calibrate_btn)

        # --- Card 2: Ortam (Compact Visual Preview Cards) ---
        bg_card = QGroupBox("Ortam")
        bg_lay = QVBoxLayout(bg_card)
        bg_lay.setSpacing(6)
        bm_grid = QGridLayout()
        bm_grid.setSpacing(6)
        self.quick_board_btns: dict[str, QToolButton] = {}
        for idx, (bm_key, bm_lbl) in enumerate((
            ("pip_board", "Sanal Tahta"),
            ("camera", "Kamera"),
            ("chalkboard_green", "Yeşil Tahta"),
            ("chalkboard_dark", "Koyu Tahta"),
        )):
            btn = QToolButton()
            btn.setObjectName("SurfaceCardBtn")
            btn.setText(f" {bm_lbl}")
            btn.setIcon(self._make_surface_preview_icon(bm_key, light=False))
            btn.setIconSize(QSize(34, 22))
            btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            btn.setCheckable(True)
            btn.setFixedHeight(40)
            btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            btn.clicked.connect(lambda _, m=bm_key: self._select_quick_board_mode(m))
            self.quick_board_btns[bm_key] = btn
            bm_grid.addWidget(btn, idx // 2, idx % 2)
        bg_lay.addLayout(bm_grid)
        bg_lay.addSpacing(5)
        guide_sub_lbl = QLabel("Zemin Kılavuzu")
        guide_sub_lbl.setObjectName("MutedLabel")
        bg_lay.addWidget(guide_sub_lbl)

        gd_grid_set = QGridLayout()
        gd_grid_set.setSpacing(6)
        self.quick_guide_btns: dict[str, QToolButton] = {}
        for idx, (g_key, g_lbl) in enumerate((("none", "Düz"), ("grid", "Kareli"), ("ruled", "Çizgili"), ("dots", "Noktalı"), ("axes", "Koordinat"), ("isometric", "İzometrik 3B"), ("unit_circle", "Birim Çember"))):
            btn = QToolButton()
            btn.setObjectName("SurfaceCardBtn")
            btn.setText(f" {g_lbl}")
            btn.setIcon(self._make_surface_preview_icon(g_key, light=False))
            btn.setIconSize(QSize(34, 22))
            btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            btn.setCheckable(True)
            btn.setFixedHeight(40)
            btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            btn.clicked.connect(lambda _, g=g_key: self._select_quick_guide(g))
            self.quick_guide_btns[g_key] = btn
            gd_grid_set.addWidget(btn, idx // 2, idx % 2)
        bg_lay.addLayout(gd_grid_set)
        self.settings_uc_angles_check = QCheckBox("Birim çember açılarını göster")
        self.settings_uc_angles_check.setChecked(True)
        self.settings_uc_angles_check.toggled.connect(self._toggle_unit_circle_angles)
        self.settings_uc_angles_check.setVisible(False)
        bg_lay.addWidget(self.settings_uc_angles_check)
        drawer_layout.addWidget(bg_card)

        # Guide scale row (placed inside Gelişmiş Ayarlar)
        zoom_row_widget = QWidget()
        zoom_row = QHBoxLayout(zoom_row_widget)
        zoom_row.setContentsMargins(0, 0, 0, 0)
        zoom_row.setSpacing(6)
        zoom_lbl = QLabel("Kılavuz / Koordinat Ölçeği")
        zoom_lbl.setObjectName("MutedLabel")
        self.btn_guide_zoom_out = QPushButton("−")
        self.btn_guide_zoom_out.setFixedSize(32, 28)
        self.btn_guide_zoom_out.clicked.connect(lambda: self._adjust_guide_scale(-0.25))
        self.guide_zoom_readout = QPushButton("%100")
        self.guide_zoom_readout.setFixedHeight(28)
        self.guide_zoom_readout.setToolTip("Varsayılan boyuta sıfırla")
        self.guide_zoom_readout.clicked.connect(lambda: self._set_guide_scale(1.0))
        self.btn_guide_zoom_in = QPushButton("+")
        self.btn_guide_zoom_in.setFixedSize(32, 28)
        self.btn_guide_zoom_in.clicked.connect(lambda: self._adjust_guide_scale(0.25))
        zoom_row.addWidget(zoom_lbl, 1)
        zoom_row.addWidget(self.btn_guide_zoom_out)
        zoom_row.addWidget(self.guide_zoom_readout)
        zoom_row.addWidget(self.btn_guide_zoom_in)

        # --- Card 2b: Görünüm (Single-row Theme dropdown + Aero + Labels) ---
        appearance_card = QGroupBox("Görünüm")
        app_lay = QVBoxLayout(appearance_card)
        app_lay.setSpacing(6)
        theme_row = QHBoxLayout()
        theme_row.setSpacing(8)
        theme_row.addWidget(QLabel("Tema"))
        self.drawer_theme_combo = QComboBox()
        for _tkey in UI_THEME_ORDER:
            self.drawer_theme_combo.addItem(UI_THEME_LABELS[_tkey], _tkey)
        _cur_idx = self.drawer_theme_combo.findData(_normalize_ui_theme(self.ui_theme))
        if _cur_idx >= 0:
            self.drawer_theme_combo.setCurrentIndex(_cur_idx)
        self.drawer_theme_combo.currentIndexChanged.connect(self._drawer_theme_combo_changed)
        theme_row.addWidget(self.drawer_theme_combo, 1)
        app_lay.addLayout(theme_row)

        self.drawer_aero_check = QCheckBox("Cam Görünümü (Aero)")
        self.drawer_aero_check.setChecked(self.aero_glass)
        self.drawer_aero_check.toggled.connect(self._set_aero_glass)
        app_lay.addWidget(self.drawer_aero_check)

        self.drawer_labels_check = QCheckBox("Düğme Etiketlerini Göster")
        self.drawer_labels_check.setChecked(self._dock_show_labels)
        self.drawer_labels_check.toggled.connect(self._set_dock_show_labels)
        app_lay.addWidget(self.drawer_labels_check)
        drawer_layout.addWidget(appearance_card)

        # --- Card 3: Kolay Özellikler ---
        toggles_card = QGroupBox("Kolay Özellikler")
        toggles_lay = QVBoxLayout(toggles_card)
        toggles_lay.setSpacing(6)
        self.palm_eraser_check = QCheckBox("Avuç İçi Silgi (5 parmak açık)")
        self.palm_eraser_check.setChecked(self.gesture.palm_eraser)
        self.palm_eraser_check.toggled.connect(self._gesture_settings)
        self.double_open_clear_check = QCheckBox("Avcu 2× aç-kapa ile tahtayı temizle")
        self.double_open_clear_check.setChecked(self.gesture.double_open_clear)
        self.double_open_clear_check.setToolTip(
            "Aktif çizim yokken avcunu 3,2 sn içinde 2 kez kapatıp açarak tahtayı temizleme onayı açar."
        )
        self.double_open_clear_check.toggled.connect(self._gesture_settings)
        self.mirror = QCheckBox("Ayna Görüntüsü")
        self.mirror.setChecked(self.gesture.mirror)
        self.landmarks = QCheckBox("El Çizgilerini Göster")
        self.landmarks.toggled.connect(self._landmarks_toggled)
        self.show_status_badge_check = QCheckBox("Durum Rozetini Göster")
        self.show_status_badge_check.setChecked(True)
        self.show_status_badge_check.toggled.connect(self._status_badge_toggled)
        toggles_lay.addWidget(self.palm_eraser_check)
        toggles_lay.addWidget(self.double_open_clear_check)
        toggles_lay.addWidget(self.mirror)
        toggles_lay.addWidget(self.landmarks)
        toggles_lay.addWidget(self.show_status_badge_check)
        drawer_layout.addWidget(toggles_card)

        # --- Collapsible Advanced Section (Hidden by Default for Simplicity) ---
        self.advanced_toggle = QPushButton("Gelişmiş Ayarlar ▾")
        self.advanced_toggle.setCheckable(True)
        self.advanced_toggle.setMinimumHeight(32)
        self.advanced_toggle.toggled.connect(self._advanced_settings_toggled)
        drawer_layout.addWidget(self.advanced_toggle)

        # --- Card 4 (Advanced): Belge / Görsel ---
        self.img_card = QGroupBox("Belge / Görsel")
        img_lay = QVBoxLayout(self.img_card)
        img_lay.setSpacing(6)
        img_btn_row = QHBoxLayout()
        self.btn_open_bg_image = QPushButton("Belge Ekle...")
        self.btn_open_bg_image.setMinimumHeight(32)
        self.btn_open_bg_image.clicked.connect(self._open_bg_image_dialog)
        self.btn_edit_bg_image = QPushButton("Düzenle")
        self.btn_edit_bg_image.setMinimumHeight(32)
        self.btn_edit_bg_image.setCheckable(True)
        self.btn_edit_bg_image.setEnabled(False)
        self.btn_edit_bg_image.setToolTip("Resmin köşe veya kenarlarından tutup boyutlandır ve taşı")
        self.btn_edit_bg_image.toggled.connect(self._toggle_bg_image_edit)
        self.btn_clear_bg_image = QPushButton("Kaldır")
        self.btn_clear_bg_image.setMinimumHeight(32)
        self.btn_clear_bg_image.setEnabled(False)
        self.btn_clear_bg_image.clicked.connect(self._clear_bg_image)
        img_btn_row.addWidget(self.btn_open_bg_image)
        img_btn_row.addWidget(self.btn_edit_bg_image)
        img_btn_row.addWidget(self.btn_clear_bg_image)
        img_lay.addLayout(img_btn_row)

        self.bg_image_status = QLabel("Bir PDF veya görseli tahtanın üstüne sürükleyip bırakabilir ya da Belge Ekle'ye basabilirsin.")
        self.bg_image_status.setWordWrap(True)
        self.bg_image_status.setObjectName("MutedLabel")
        img_lay.addWidget(self.bg_image_status)

        scale_hdr = QHBoxLayout()
        scale_hdr.addWidget(QLabel("Resim Boyutu"))
        scale_hdr.addStretch(1)
        self.bg_scale_label = QLabel("%100")
        self.bg_scale_label.setObjectName("MutedLabel")
        scale_hdr.addWidget(self.bg_scale_label)
        img_lay.addLayout(scale_hdr)

        self.bg_scale_slider = QSlider(Qt.Orientation.Horizontal)
        self.bg_scale_slider.setRange(20, 250)
        self.bg_scale_slider.setValue(100)
        self.bg_scale_slider.setEnabled(False)
        self.bg_scale_slider.valueChanged.connect(self._bg_image_scale_changed)
        img_lay.addWidget(self.bg_scale_slider)

        op_hdr = QHBoxLayout()
        op_hdr.addWidget(QLabel("Resim Görünürlüğü"))
        op_hdr.addStretch(1)
        self.bg_opacity_label = QLabel("%100")
        self.bg_opacity_label.setObjectName("MutedLabel")
        op_hdr.addWidget(self.bg_opacity_label)
        img_lay.addLayout(op_hdr)

        self.bg_opacity_slider = QSlider(Qt.Orientation.Horizontal)
        self.bg_opacity_slider.setRange(20, 100)
        self.bg_opacity_slider.setValue(100)
        self.bg_opacity_slider.setEnabled(False)
        self.bg_opacity_slider.valueChanged.connect(self._bg_image_opacity_changed)
        img_lay.addWidget(self.bg_opacity_slider)
        drawer_layout.addWidget(self.img_card)
        self.img_card.hide()

        # --- Card 5 (Advanced): Tahta ve Kamera ---
        self.controls = QGroupBox("Kamera ve Detaylı Ayarlar")
        grid = QGridLayout(self.controls)
        grid.setSpacing(6)

        self.camera_select = QComboBox()
        self.refresh = QPushButton("↻")
        self.refresh.setFixedWidth(34)
        self.refresh.setToolTip("Kameraları yeniden tara")
        self.refresh.clicked.connect(self._scan_cameras)
        camera_row_widget = QWidget()
        camera_row_lay = QHBoxLayout(camera_row_widget)
        camera_row_lay.setContentsMargins(0, 0, 0, 0)
        camera_row_lay.setSpacing(4)
        camera_row_lay.addWidget(self.camera_select, 1)
        camera_row_lay.addWidget(self.refresh)

        self.profile_select = QComboBox()
        for pkey in PROFILE_ORDER:
            self.profile_select.addItem(PROFILE_LABELS[pkey], pkey)
        self.profile_select.setCurrentIndex(PROFILE_ORDER.index(init_profile))
        self.size_select = QComboBox()
        for width, height in CAMERA_SIZES:
            self.size_select.addItem(f"{width} × {height}")
        self.size_select.setCurrentIndex(CAMERA_SIZES.index(PROFILES[init_profile].camera_size))

        self.input_mode_select = QComboBox()
        for mode in INPUT_MODES:
            self.input_mode_select.addItem(INPUT_MODE_LABELS[mode], mode)
        self.input_mode_select.setCurrentIndex(INPUT_MODES.index(self.input_mode))
        self.input_mode_select.currentIndexChanged.connect(self._input_mode_changed)

        self.board_mode_select = QComboBox()
        for mode in BOARD_MODES:
            self.board_mode_select.addItem(BOARD_MODE_LABELS[mode], mode)
        self.board_mode_select.currentIndexChanged.connect(self._board_mode_changed)

        self.camera_bg_select = QComboBox()
        for bg_mode in CAMERA_BG_MODES:
            self.camera_bg_select.addItem(CAMERA_BG_MODE_LABELS[bg_mode], bg_mode)
        self.camera_bg_select.setCurrentIndex(CAMERA_BG_MODES.index(init_camera_bg_mode))
        self.camera_bg_select.setToolTip("Kamera arka planını bulanıklaştırır veya stüdyo zeminine harmanlar")
        self.camera_bg_select.currentIndexChanged.connect(self._camera_bg_combo_changed)

        self.guide_select = QComboBox()
        for guide in GUIDE_ORDER:
            self.guide_select.addItem(GUIDE_LABELS[guide], guide)
        self.guide_select.currentIndexChanged.connect(self._guide_changed)

        self.theme_select = QComboBox()
        for theme_id in UI_THEME_ORDER:
            self.theme_select.addItem(UI_THEME_LABELS[theme_id], theme_id)
        self.theme_select.currentIndexChanged.connect(self._theme_changed)

        self.tool = QPushButton("Kalem")
        self.tool.setCheckable(True)
        self.tool.toggled.connect(self._tool_changed)
        self.width_spin = QSpinBox()
        self.width_spin.setRange(1, 30)
        self.width_spin.setValue(self.drawing.width)
        self.width_spin.setSuffix(" px")
        self.width_spin.valueChanged.connect(self._set_width)

        developer = QPushButton("Gelişmiş / Geliştirici (F8)")
        developer.setCheckable(True)
        developer.toggled.connect(self._developer_toggled)
        self.developer_toggle = developer

        rows = (
            ("", proj_row_widget),
            ("", pinch_adv_widget),
            ("", zoom_row_widget),
            ("Ortam (B)", self.board_mode_select),
            ("Kılavuz (K)", self.guide_select),
            ("Tema (T)", self.theme_select),
            ("Kamera", camera_row_widget),
            ("Kamera Arka Planı", self.camera_bg_select),
            ("Profil", self.profile_select),
            ("Çözünürlük", self.size_select),
            ("Giriş (I)", self.input_mode_select),
            ("Kalınlık", self.width_spin),
            ("Araç (E)", self.tool),
        )
        for row_idx, (lbl, widget) in enumerate(rows):
            if lbl:
                grid.addWidget(QLabel(lbl), row_idx, 0)
                grid.addWidget(widget, row_idx, 1)
            else:
                grid.addWidget(widget, row_idx, 0, 1, 2)
        grid.addWidget(developer, len(rows), 0, 1, 2)
        drawer_layout.addWidget(self.controls)
        self.controls.hide()

        # --- Card 5: Geliştirici (F8) ---
        self.developer = QGroupBox("Gelişmiş El Takibi ve Telemetri")
        dev = QGridLayout(self.developer)
        dev.setSpacing(6)
        self.smooth_preset_select = QComboBox()
        self.smooth_preset_select.addItem("Özel Ayar", "custom")
        for key, (label, _c, _b) in SMOOTHING_PRESETS.items():
            self.smooth_preset_select.addItem(label, key)
        self.smooth_preset_select.currentIndexChanged.connect(self._smoothing_preset_changed)
        self.pinch_start_spin = self._decimal(0.12, 0.45, self.gesture.pinch_start, 0.01, 2)
        self.pinch_end_spin = self._decimal(0.20, 0.60, self.gesture.pinch_end, 0.01, 2)
        self.sensitivity = self._decimal(0.60, 1.50, self.gesture.sensitivity, 0.05)
        self.cutoff = self._decimal(0.30, 8.00, self.gesture.filter.min_cutoff, 0.10)
        self.beta = self._decimal(0.00, 0.25, self.gesture.filter.beta, 0.001, 3)
        self.active_margin_spin = self._decimal(0.00, 0.18, self.gesture.active_margin, 0.01, 2)
        self.z_weight_spin = self._decimal(0.00, 0.60, self.gesture.z_weight, 0.05, 2)
        self.live_ratio_label = QLabel("Canlı pinch: —")
        self.live_ratio_label.setObjectName("MutedLabel")
        self.readout = QLabel()
        self.readout.setWordWrap(True)
        self.readout.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        dev.addWidget(QLabel("Yazım profili"), 0, 0)
        dev.addWidget(self.smooth_preset_select, 0, 1)
        for row_idx, (label, widget) in enumerate((
            ("Başlangıç eşiği", self.pinch_start_spin),
            ("Bırakma eşiği", self.pinch_end_spin),
            ("Pinch hassasiyeti", self.sensitivity),
            ("Kesim frekansı (Hz)", self.cutoff),
            ("Hıza duyarlılık (β)", self.beta),
            ("Kenar marjı (0 = 1:1)", self.active_margin_spin),
            ("Derinlik ağırlığı (Z)", self.z_weight_spin),
        ), start=1):
            dev.addWidget(QLabel(label), row_idx, 0)
            dev.addWidget(widget, row_idx, 1)
            widget.valueChanged.connect(self._gesture_settings)
        dev.addWidget(self.live_ratio_label, 8, 0, 1, 2)
        dev.addWidget(self.readout, 9, 0, 1, 2)
        drawer_layout.addWidget(self.developer)
        self.developer.hide()

        # Compact Version & Manual Update Check Footer
        ver_footer = QWidget()
        ver_lay = QHBoxLayout(ver_footer)
        ver_lay.setContentsMargins(2, 10, 2, 2)
        ver_lay.setSpacing(8)
        self.settings_version_label = QLabel(f"GeoAir Studio v{APP_VERSION}")
        self.settings_version_label.setObjectName("MutedLabel")
        self.check_updates_btn = QPushButton("Güncellemeleri Kontrol Et")
        self.check_updates_btn.setFixedHeight(28)
        self.check_updates_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.check_updates_btn.clicked.connect(self._check_for_updates_manual)
        ver_lay.addWidget(self.settings_version_label)
        ver_lay.addStretch(1)
        ver_lay.addWidget(self.check_updates_btn)
        drawer_layout.addWidget(ver_footer)

        drawer_layout.addStretch(1)
        scroll.setWidget(drawer_content)
        drawer_outer.addWidget(scroll)
        self.settings_drawer.hide()
        self.settings_drawer.raise_()

        self.camera_select.currentIndexChanged.connect(self._configuration_changed)
        self.profile_select.currentIndexChanged.connect(self._profile_changed)
        self.size_select.currentIndexChanged.connect(self._configuration_changed)
        self.mirror.toggled.connect(self._gesture_settings)

        for key, function in (
            ("Ctrl+Z", self._undo),
            ("Ctrl+Y", self._redo),
            ("Ctrl+Shift+Z", self._redo),
            ("Ctrl+S", self._save_board_png),
            ("Ctrl+Shift+S", self._save_project_dialog),
            ("Ctrl+O", self._open_project_dialog),
            ("Ctrl+V", self._paste_from_clipboard),
            ("Ctrl+Shift+C", self._copy_board_to_clipboard),
            ("Ctrl+Shift+F", self._cycle_focus_overlay_mode),
            ("Ctrl+T", lambda: self._select_tool("text")),
            ("F1", self._show_help_dialog),
            ("PgUp", self._prev_page),
            ("PgDown", self._next_page),
            ("Ctrl+Shift+N", self._add_page),
            ("Ctrl+Shift+P", self._export_notebook_pdf),
            ("Ctrl+Shift+Delete", self._clear),
            ("E", self.tool.toggle),
            ("A", lambda: self._select_tool("select")),
            ("L", lambda: self._select_tool("laser")),
            ("Delete", self._delete_selected_strokes),
            ("Backspace", self._delete_selected_strokes),
            ("I", self._cycle_input_mode),
            ("M", self._toggle_equation_panel),
            ("R", self._toggle_roi_mode),
            ("V", self._cycle_layout_mode),
            ("T", self._cycle_theme),
            ("B", self._cycle_board_mode),
            ("K", self._cycle_guide),
            ("S", self._toggle_smart_shapes),
            ("G", self._convert_last_shape),
            ("F11", self._fullscreen),
            ("Esc", self._exit_fullscreen),
            ("F8", developer.toggle),
        ):
            shortcut = QShortcut(QKeySequence(key), self)
            shortcut.activated.connect(function)

        self.display_timer = QTimer(self)
        self.display_timer.setTimerType(Qt.TimerType.PreciseTimer)
        self.display_timer.timeout.connect(self._tick)
        self.display_timer.setInterval(round(1000 / self.profile.display_fps))
        self.metrics_timer = QTimer(self)
        self.metrics_timer.timeout.connect(self._metrics_tick)

        self.board.mirror = self.gesture.mirror
        self.board.active_margin = self.gesture.active_margin
        self.board.live_status_dismissed = init_status_dismissed
        self.show_status_badge_check.blockSignals(True)
        self.show_status_badge_check.setChecked(not init_status_dismissed)
        self.show_status_badge_check.blockSignals(False)
        self.board.set_board_mode(init_board_mode)
        self.board_mode_select.blockSignals(True)
        self.board_mode_select.setCurrentIndex(BOARD_MODES.index(init_board_mode))
        self.board_mode_select.blockSignals(False)
        self.board.set_guide(init_guide if default_layout == "ders" else "none")
        self.guide_select.blockSignals(True)
        self.guide_select.setCurrentIndex(GUIDE_ORDER.index(self.board.guide))
        self.guide_select.blockSignals(False)
        self._set_guide_scale(init_guide_scale)
        self.board.set_unit_circle_angles(init_uc_angles)
        if hasattr(self, '_pop_uc_angles_check'):
            self._pop_uc_angles_check.blockSignals(True)
            self._pop_uc_angles_check.setChecked(init_uc_angles)
            self._pop_uc_angles_check.blockSignals(False)
        if hasattr(self, 'settings_uc_angles_check'):
            self.settings_uc_angles_check.setVisible(self.board.guide == 'unit_circle')
            self.settings_uc_angles_check.blockSignals(True)
            self.settings_uc_angles_check.setChecked(bool(self.board.show_unit_circle_angles))
            self.settings_uc_angles_check.blockSignals(False)
            self._pop_uc_angles_check.setVisible(self.board.guide == 'unit_circle')
        self.ders_bar.dock_edge = init_dock_edge
        if init_dock_edge in ("left", "right"):
            self.ders_bar.set_orientation("vertical")
        self.set_layout_mode(default_layout)
        if init_dock_collapsed and default_layout == "ders":
            self._set_dock_collapsed(True)
        self.drawing.smart_shapes = True
        self.drawing.eraser_mode = "area"
        self.drawing.width = 4
        self.board.show_measurements = True
        if hasattr(self, "_pop_measurements_btn"):
            self._pop_measurements_btn.setChecked(True)
        self._sync_controls_from_drawing()
        self._sync_quick_surface_buttons()
        self._sync_page_bar()
        self._sync_simple_gesture_controls()
        self._wheel_guard = _IgnoreWheelUnlessFocused(self)
        _install_scroll_wheel_guard(self, self._wheel_guard)
        self._loading_settings = False
        self._sync_onboarding_card_visibility()
        self.statusBar().showMessage("Kamera kapalı")
        self._autosave_path = (
            self.settings_path.parent / AUTOSAVE_FILENAME
            if self.settings_path is not None
            else None
        )
        self._last_autosave_sig: tuple[int, int, int, int] | None = None
        self._autosave_timer = QTimer(self)
        self._autosave_timer.setInterval(45_000)
        self._autosave_timer.timeout.connect(self._run_autosave)
        if self._autosave_path is not None:
            self._autosave_timer.start()
            QTimer.singleShot(450, self, self._check_autosave_recovery)
        if auto_scan:
            QTimer.singleShot(0, self, self._scan_cameras)
        if os.environ.get("QT_QPA_PLATFORM") != "offscreen":
            self._update_check_timer.start()

    @property
    def _dialog_open(self) -> bool:
        return getattr(self, "_dialog_open_count", 0) > 0

    @_dialog_open.setter
    def _dialog_open(self, value: bool) -> None:
        cur = getattr(self, "_dialog_open_count", 0)
        if value:
            self._dialog_open_count = cur + 1
        else:
            self._dialog_open_count = max(0, cur - 1)

    @property
    def profile(self):
        key = self.profile_select.currentData()
        if key in PROFILES:
            return PROFILES[key]
        txt = self.profile_select.currentText()
        if txt in PROFILES:
            return PROFILES[txt]
        return PROFILES[DEFAULT_PROFILE]

    @staticmethod
    def _decimal(low, high, value, step, decimals=2):
        widget = QDoubleSpinBox()
        widget.setRange(low, high)
        widget.setDecimals(decimals)
        widget.setSingleStep(step)
        widget.setValue(value)
        return widget

    def set_layout_mode(self, mode: LayoutMode):
        if mode not in LAYOUT_ORDER:
            return
        self.layout_mode = mode
        for m, btn in self.layout_buttons.items():
            btn.blockSignals(True)
            btn.setChecked(m == mode)
            btn.blockSignals(False)

        active_theme = _normalize_ui_theme(self.ui_theme if self.ui_theme is not None else ("goodnotes_light" if mode == "ders" else DEFAULT_UI_THEME))
        light = _is_light_ui_theme(active_theme)
        _CrispCheckBoxStyle.theme_key = active_theme
        self.board.ui_theme = active_theme
        self.board.aero_glass = bool(getattr(self, "aero_glass", DEFAULT_AERO_GLASS))
        self.setStyleSheet(_build_qss(active_theme, aero_glass=self.board.aero_glass))
        self._refresh_icons(light)
        self._sync_ui_theme_buttons(light)

        self.studio_rail.setVisible(mode == "studio")
        self.studio_inspector.setVisible(mode == "studio")
        self.ders_bar.setVisible(mode == "ders" and not self._dock_collapsed)
        if hasattr(self, "top_tools_bar"):
            self.top_tools_bar.setVisible(mode == "ders" and not self._dock_collapsed)
        if hasattr(self, "dock_restore_btn"):
            self.dock_restore_btn.setVisible(mode == "ders" and self._dock_collapsed)
        self.statusBar().setVisible(mode != "odak" and not self.isFullScreen())

        if mode == "odak":
            self.toolbar.set_dock_position("bottom")
            self.toolbar.collapsed = False
            self.toolbar.set_theme("nordic" if light else "obsidian")
            self.toolbar._rebuild()
        else:
            self.toolbar.set_dock_position("left")
            self.toolbar.collapsed = True
            self.toolbar.set_theme("nordic" if light else "obsidian")
            self.toolbar._rebuild()
        self._update_camera_pill_state()
        cur_col = (self.drawing.color or "").lower()
        if not light and cur_col in ("#0f172a", "#000000", "#1d1d1f"):
            self.drawing.color = "#ffffff"
        elif light and cur_col in ("#ffffff", "#fafafa"):
            self.drawing.color = "#1d1d1f"
        self._sync_controls_from_drawing()
        self.equation_panel.apply_theme(_normalize_ui_theme(self.ui_theme))
        self._update_onboarding_card_theme()
        if hasattr(self, "page_drawer") and self.page_drawer.isVisible():
            self._rebuild_page_drawer()
        if hasattr(self, "lesson_timer_btn"):
            self._update_lesson_timer_ui()
        if hasattr(self, "focus_overlay_btn"):
            self._set_focus_overlay_mode(getattr(self.board, "focus_overlay_mode", "none"))
        self._position_equation_panel()
        self._position_floating_settings()
        self.board.update()
        self._refresh_aero_glass_panels()

    def _glass_state(self) -> tuple[bool, str, QWidget | None]:
        return (
            bool(getattr(self, "aero_glass", False)),
            _normalize_ui_theme(getattr(self, "ui_theme", DEFAULT_UI_THEME)),
            getattr(self, "board", None),
        )

    def _refresh_aero_glass_panels(self, *, throttled: bool = False):
        if throttled:
            now = perf_counter_ns()
            if now - getattr(self, "_last_glass_refresh_ns", 0) < 50_000_000:
                return
            self._last_glass_refresh_ns = now
        for panel in getattr(self, "_glass_panels", ()):
            if panel is not None and panel.isVisible():
                panel.update()
        if hasattr(self, "_appearance_popover") and self._appearance_popover.isVisible():
            self._appearance_popover.update()

    def _set_aero_glass(self, enabled: bool):
        self.aero_glass = bool(enabled)
        if hasattr(self, "board"):
            self.board.aero_glass = self.aero_glass
            self.board._frosted_pixmap = None
            self.board._frosted_key = None
        if hasattr(self, "_appearance_popover"):
            self._appearance_popover.set_aero_glass(self.aero_glass)
        if hasattr(self, "drawer_aero_check"):
            self.drawer_aero_check.blockSignals(True)
            self.drawer_aero_check.setChecked(self.aero_glass)
            self.drawer_aero_check.blockSignals(False)
        self.setStyleSheet(_build_qss(_normalize_ui_theme(self.ui_theme), aero_glass=self.aero_glass))
        self._refresh_aero_glass_panels()
        if hasattr(self, "board"):
            self.board.update()
        self._save_user_settings()

    def _sync_ui_theme_buttons(self, light: bool):
        active_theme = _normalize_ui_theme(self.ui_theme if self.ui_theme is not None else ("goodnotes_light" if light else DEFAULT_UI_THEME))
        if hasattr(self, "ui_theme_toggle"):
            self.ui_theme_toggle.setText("Temalar")
            self.ui_theme_toggle.setIcon(self._make_contrast_theme_icon(active_theme, 16))
            self.ui_theme_toggle.setToolTip(
                f"Temalar ve Görünüm · Aktif: {UI_THEME_LABELS.get(active_theme, active_theme)}"
            )
        if hasattr(self, "_appearance_popover"):
            self._appearance_popover.set_theme(active_theme)
            self._appearance_popover.set_aero_glass(getattr(self, "aero_glass", DEFAULT_AERO_GLASS))
            self._appearance_popover.set_show_labels(getattr(self, "_dock_show_labels", True))
        if hasattr(self, "theme_choice_btns"):
            for tk, btn in self.theme_choice_btns.items():
                btn.blockSignals(True)
                btn.setChecked(tk == active_theme)
                btn.blockSignals(False)
        if hasattr(self, "theme_select"):
            idx = self.theme_select.findData(active_theme)
            if idx >= 0:
                self.theme_select.blockSignals(True)
                self.theme_select.setCurrentIndex(idx)
                self.theme_select.blockSignals(False)
        if hasattr(self, "drawer_theme_combo"):
            idx = self.drawer_theme_combo.findData(active_theme)
            if idx >= 0:
                self.drawer_theme_combo.blockSignals(True)
                self.drawer_theme_combo.setCurrentIndex(idx)
                self.drawer_theme_combo.blockSignals(False)
        if hasattr(self, "drawer_aero_check"):
            self.drawer_aero_check.blockSignals(True)
            self.drawer_aero_check.setChecked(bool(getattr(self, "aero_glass", DEFAULT_AERO_GLASS)))
            self.drawer_aero_check.blockSignals(False)
        if hasattr(self, "drawer_labels_check"):
            self.drawer_labels_check.blockSignals(True)
            self.drawer_labels_check.setChecked(bool(getattr(self, "_dock_show_labels", True)))
            self.drawer_labels_check.blockSignals(False)

    def _drawer_theme_combo_changed(self, *_):
        if not hasattr(self, "drawer_theme_combo"):
            return
        tk = self.drawer_theme_combo.currentData()
        if tk:
            self._set_ui_theme(tk)

    def _set_ui_theme(self, theme: str, *, mark_chosen: bool = True):
        norm = _normalize_ui_theme(theme)
        self.ui_theme = norm
        if mark_chosen:
            self._theme_chosen = True
        self._save_user_settings()
        self.set_layout_mode(self.layout_mode)
        self.statusBar().showMessage(f"Tema: {UI_THEME_LABELS.get(norm, norm)}")

    def _is_light_ui(self) -> bool:
        return _is_light_ui_theme(self.ui_theme) if self.ui_theme is not None else (self.layout_mode == "ders")

    def _primary_ink_color(self, light: bool | None = None) -> str:
        is_light = self._is_light_ui() if light is None else light
        return "#1d1d1f" if is_light else "#ffffff"

    def _select_adaptive_ink_color(self):
        self._select_preset_color(self._primary_ink_color())

    @staticmethod
    def _make_contrast_theme_icon(theme_key: str, size: int = 16) -> QIcon:
        norm = _normalize_ui_theme(theme_key)
        col_hex = "#1D1D1F" if norm == "goodnotes_light" else ("#EBEBEA" if norm == "notion_dark" else "#F5F5F7")
        col = QColor(col_hex)
        dpr = 3.0
        px = int(round(size * dpr))
        pm = QPixmap(px, px)
        pm.setDevicePixelRatio(dpr)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        # Optical vertical alignment for Windows Segoe UI: shift +1.2 logical px down (cy=9.2, r=5.2).
        cx = float(size) * 0.5
        cy = float(size) * 0.5 + 1.2
        radius = 5.2
        rect = QRectF(cx - radius, cy - radius, radius * 2.0, radius * 2.0)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(col)
        p.drawChord(rect, 90 * 16, 180 * 16)
        p.setPen(QPen(col, 1.5, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawEllipse(rect)
        p.end()
        return QIcon(pm)

    @staticmethod
    def _make_mode_check_pixmap(
        checked: bool,
        accent_hex: str,
        tick_hex: str,
        ring_rgba: QColor,
        size: int = 16,
    ) -> QPixmap:
        dpr = 3.0
        px = int(round(size * dpr))
        pm = QPixmap(px, px)
        pm.setDevicePixelRatio(dpr)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform, True)
        rect = QRectF(1.5, 1.5, float(size) - 3.0, float(size) - 3.0)
        if checked:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(accent_hex))
            p.drawEllipse(rect)
            tick = QPainterPath()
            tick.moveTo(4.6, 8.2)
            tick.lineTo(7.0, 10.6)
            tick.lineTo(11.4, 5.7)
            p.setPen(QPen(QColor(tick_hex), 1.65, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap, Qt.PenJoinStyle.RoundJoin))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(tick)
        else:
            p.setPen(QPen(ring_rgba, 1.25))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(rect)
        p.end()
        return pm

    def _sync_gesture_mode_cards(self):
        if not hasattr(self, "btn_mode_pinch") or not hasattr(self, "btn_mode_index"):
            return
        mode = self.gesture.mode
        active_theme = _normalize_ui_theme(self.ui_theme)
        if active_theme == "goodnotes_light":
            stroke_hex, dot_blue = "#1D1D1F", "#007AFF"
            acc_hex, tick_hex = "#007AFF", "#FFFFFF"
            ring_col = QColor(29, 29, 31, 68)
        elif active_theme == "notion_dark":
            stroke_hex, dot_blue = "#D4D3CE", "#529CCA"
            acc_hex, tick_hex = "#D4D3CE", "#191919"
            ring_col = QColor(255, 255, 255, 64)
        else:
            stroke_hex, dot_blue = "#E5E5EA", "#0A84FF"
            acc_hex, tick_hex = "#0A84FF", "#FFFFFF"
            ring_col = QColor(255, 255, 255, 68)

        for card_btn, card_mode in ((self.btn_mode_pinch, "pinch"), (self.btn_mode_index, "index")):
            selected = mode == card_mode
            card_btn.blockSignals(True)
            card_btn.setChecked(selected)
            card_btn.blockSignals(False)
            if isinstance(card_btn, _GestureModeCardButton):
                card_btn.hand_icon_lbl.setPixmap(
                    _render_onboarding_hand_pixmap(card_mode, stroke_hex, dot_blue, 42, dpr=3)
                )
                card_btn.check_dot.setPixmap(
                    self._make_mode_check_pixmap(selected, acc_hex, tick_hex, ring_col, 16)
                )
                card_btn.icon_box.setProperty("active", selected)
                card_btn.icon_box.style().unpolish(card_btn.icon_box)
                card_btn.icon_box.style().polish(card_btn.icon_box)

        if hasattr(self, "mode_write_label") and hasattr(self, "mode_stop_label"):
            if mode == "pinch":
                self.mode_write_label.setText("YAZ: Başparmak + işaret birleşik")
                self.mode_stop_label.setText("DUR: Parmakları birbirinden ayır")
            else:
                self.mode_write_label.setText("YAZ: Yalnızca işaret parmağı açık")
                self.mode_stop_label.setText("DUR: Diğer parmakları aç (V / avuç)")

    @staticmethod
    def _make_color_dot_icon(hex_color: str, size: int = 10) -> QIcon:
        pm = QPixmap(size * 2, size * 2)
        pm.setDevicePixelRatio(2.0)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(hex_color))
        p.drawEllipse(QRectF(1.0, 1.0, float(size - 2), float(size - 2)))
        p.end()
        return QIcon(pm)

    def _toggle_ui_theme(self):
        cur = _normalize_ui_theme(self.ui_theme)
        idx = (UI_THEME_ORDER.index(cur) + 1) % len(UI_THEME_ORDER)
        self._set_ui_theme(UI_THEME_ORDER[idx])

    def _toggle_appearance_popover(self):
        if not hasattr(self, "_appearance_popover"):
            self._toggle_ui_theme()
            return
        pop = self._appearance_popover
        if pop.isVisible():
            pop.hide()
            return
        closed_ns = getattr(pop, "_closed_on_anchor_ns", 0)
        if closed_ns and (perf_counter_ns() - closed_ns) < 500_000_000:
            pop._closed_on_anchor_ns = 0
            return
        pop.set_theme(_normalize_ui_theme(self.ui_theme))
        pop.set_aero_glass(self.aero_glass)
        pop.set_show_labels(self._dock_show_labels)
        pop.show_below(self.ui_theme_toggle)

    def _select_theme_from_appearance_popover(self, theme_key: str):
        self._set_ui_theme(theme_key)
        if hasattr(self, "_appearance_popover"):
            self._appearance_popover.set_theme(_normalize_ui_theme(self.ui_theme))

    def _set_dock_show_labels(self, show: bool):
        self._dock_show_labels = bool(show)
        if hasattr(self, "_appearance_popover"):
            self._appearance_popover.set_show_labels(self._dock_show_labels)
        if hasattr(self, "drawer_labels_check"):
            self.drawer_labels_check.blockSignals(True)
            self.drawer_labels_check.setChecked(self._dock_show_labels)
            self.drawer_labels_check.blockSignals(False)
        if hasattr(self, "ders_bar"):
            self._on_dock_orientation_changed(self.ders_bar.orientation)
        self._sync_dock_thickness_controls()
        self._position_floating_settings()
        self._save_user_settings()

    def _cycle_layout_mode(self):
        idx = (LAYOUT_ORDER.index(self.layout_mode) + 1) % len(LAYOUT_ORDER)
        self.set_layout_mode(LAYOUT_ORDER[idx])
        self.statusBar().showMessage(f"Görünüm: {LAYOUT_LABELS[self.layout_mode]}")

    def _refresh_icons(self, light: bool):
        active_theme = _normalize_ui_theme(self.ui_theme)
        if active_theme == "goodnotes_light":
            icon_color, accent, danger, dot_color = "#48484A", "#007AFF", "#D70015", "#1D1D1F"
        elif active_theme == "notion_dark":
            icon_color, accent, danger, dot_color = "#B4B4B0", "#FFFFFF", "#E06C65", "#EBEBEA"
        else:
            icon_color, accent, danger, dot_color = "#B0B0B5", "#0A84FF", "#FF453A", "#F5F5F7"
        self.settings_toggle.setIcon(tool_icon("settings", icon_color, 15))
        if hasattr(self, "record_btn") and not (hasattr(self, "_recorder") and self._recorder.active):
            self.record_btn.setIcon(tool_icon("record", icon_color, 16, accent_color="#ef4444"))
            self.record_btn.setIconSize(QSize(16, 16))
        self._refresh_mic_icon()
        self.wave_label.setPixmap(tool_icon("wave", "#94a3b8" if light else "#71717a", 20).pixmap(20, 20))
        for bid, btn in self.rail_buttons.items():
            col = accent if btn.isChecked() else icon_color
            btn.setIcon(tool_icon(bid, col, 20))
        for bid, btn in self.ders_tool_buttons.items():
            col = accent if btn.isChecked() else icon_color
            btn.setIcon(tool_icon(bid, col, 20))
        if hasattr(self, "_dock_width_dot"):
            self._update_dock_width_dot(dot_color)
        if hasattr(self, "quick_board_btns"):
            for key, btn in self.quick_board_btns.items():
                btn.setIcon(self._make_surface_preview_icon(key, light=light))
        if hasattr(self, "quick_guide_btns"):
            for key, btn in self.quick_guide_btns.items():
                btn.setIcon(self._make_surface_preview_icon(key, light=light))
        if hasattr(self, "_pop_env_buttons"):
            studio_dots = {k: col for k, _lbl, col in STUDIO_BOARD_MODES}
            for key, btn in self._pop_env_buttons.items():
                if key in studio_dots:
                    btn.setIcon(self._make_color_dot_icon(studio_dots[key], 10))
                else:
                    btn.setIcon(self._make_surface_preview_icon(key, light=light))
        if hasattr(self, "_pop_guide_buttons"):
            for key, btn in self._pop_guide_buttons.items():
                btn.setIcon(self._make_surface_preview_icon(key, light=light))
        if hasattr(self, "ders_image_btn"):
            self.ders_image_btn.setIcon(tool_icon("image", "#2563eb" if light else "#60a5fa", 20))
        if hasattr(self, "ders_fx_btn"):
            self.ders_fx_btn.setIcon(tool_icon("fx", icon_color, 20))
        if hasattr(self, "ders_symmetry_btn"):
            sym_on = getattr(self.drawing, "symmetry", False)
            self.ders_symmetry_btn.setIcon(tool_icon("symmetry", "#a855f7" if sym_on else icon_color, 20))
        if hasattr(self, "ders_save_btn"):
            self.ders_save_btn.setIcon(tool_icon("save", icon_color, 20))
        if hasattr(self, "ders_clear_btn"):
            self.ders_clear_btn.setIcon(tool_icon("trash", danger, 20))
        if hasattr(self, "ders_env_btn"):
            self.ders_env_btn.setIcon(tool_icon("board_env", icon_color, 20))
        if hasattr(self, "ders_guide_btn"):
            self.ders_guide_btn.setIcon(tool_icon("guide", icon_color, 20))
        if hasattr(self, "ders_air_btn"):
            air_on = getattr(self, "_air_control_enabled", True)
            base_ico = tool_icon("hand_on" if air_on else "hand_off", accent if air_on else "#f59e0b", 20)
            if air_on:
                pm = base_ico.pixmap(QSize(20, 20), 2.0)
                p_dot = QPainter(pm)
                p_dot.setRenderHint(QPainter.RenderHint.Antialiasing, True)
                p_dot.setPen(QPen(QColor("#ffffff" if light else "#1c1c20"), 1.2))
                p_dot.setBrush(QColor("#22c55e"))
                p_dot.drawEllipse(QPointF(16.2, 3.8), 2.8, 2.8)
                p_dot.end()
                self.ders_air_btn.setIcon(QIcon(pm))
            else:
                self.ders_air_btn.setIcon(base_ico)
        if hasattr(self, "_pop_eraser_buttons"):
            for em_k, eb in self._pop_eraser_buttons.items():
                col = accent if eb.isChecked() else icon_color
                eb.setIcon(tool_icon(f"eraser_{em_k}", col, 22))
        if hasattr(self, "dock_collapse_btn"):
            self.dock_collapse_btn.setIcon(tool_icon("collapse", icon_color, 18))
        if hasattr(self, "_pop_nib_buttons"):
            for pt, nb in self._pop_nib_buttons.items():
                col = accent if nb.isChecked() else icon_color
                nb.setIcon(tool_icon(f"nib_{pt}", col, 22))
        if hasattr(self, "_pop_width_buttons"):
            for wv, wb in self._pop_width_buttons.items():
                wb.setIcon(tool_icon(f"dot_px_{wv}", dot_color, 22))
        if hasattr(self, "_pop_eraser_buttons"):
            for em_k, eb in self._pop_eraser_buttons.items():
                eb.blockSignals(True)
                eb.setChecked(self.drawing.eraser_mode == em_k)
                eb.blockSignals(False)
        if hasattr(self, "eraser_size_slider"):
            self.eraser_size_slider.blockSignals(True)
            self.eraser_size_slider.setValue(max(10, min(56, self.drawing.eraser_radius)))
            self.eraser_size_slider.blockSignals(False)
            self._eraser_size_val.setText(f"{self.drawing.eraser_radius}px")
        if hasattr(self, "_pop_shape_buttons"):
            for sk, sb in self._pop_shape_buttons.items():
                col = accent if sb.isChecked() else icon_color
                sb.setIcon(tool_icon(f"shape_{sk}", col, 20))
        self._last_icon_sig = (
            active_theme,
            self.drawing.tool,
            self.drawing.pen_type,
            self.drawing.shape,
            self.drawing.eraser_mode,
            bool(self._air_control_enabled),
        )

    def _build_dock_popovers(self):
        def _new_dock_pop() -> _AeroGlassFrame:
            pop = _AeroGlassFrame(self._root, radius=18.0, glass_provider=self._glass_state)
            pop.setObjectName("DockPopover")
            self._glass_panels.append(pop)
            return pop

        # 1. Pen Popover (matches concept image: 3 nibs, 10 colors, 6 thickness dots)
        pen_pop = _new_dock_pop()
        pen_lay = QVBoxLayout(pen_pop)
        pen_lay.setContentsMargins(14, 12, 14, 12)
        pen_lay.setSpacing(10)

        nib_row = QHBoxLayout()
        nib_row.setSpacing(8)
        self._pop_nib_buttons: dict[str, QToolButton] = {}
        for ptype, label in PEN_TYPES:
            nb = QToolButton()
            nb.setObjectName("PopBtn")
            nb.setText(label)
            nb.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            nb.setIconSize(QSize(22, 22))
            nb.setFixedSize(78, 52)
            nb.setCheckable(True)
            nb.clicked.connect(lambda _, pt=ptype: self._set_pen_type(pt))
            self._pop_nib_buttons[ptype] = nb
            nib_row.addWidget(nb)
        pen_lay.addLayout(nib_row)

        psep1 = QFrame()
        psep1.setObjectName("DockSep")
        psep1.setFixedHeight(1)
        pen_lay.addWidget(psep1)

        color_grid = QGridLayout()
        color_grid.setSpacing(8)
        self._pop_color_buttons: dict[str, QPushButton] = {}
        for idx, hex_c in enumerate(COLOR_PRESETS):
            cb = ColorSwatchButton(hex_c, is_rainbow=(hex_c == "rainbow"))
            cb.setFixedSize(34, 34)
            cb.clicked.connect(lambda _, c=hex_c: self._select_preset_color(c))
            self._pop_color_buttons[hex_c] = cb
            color_grid.addWidget(cb, idx // 5, idx % 5)
        self._pop_custom_color_btn = ColorSwatchButton("#1D1D1F", is_plus=True)
        custom_c = self._pop_custom_color_btn
        custom_c.setFixedSize(34, 34)
        custom_c.setToolTip("Özel renk seç")
        custom_c.clicked.connect(self._choose_color)
        color_grid.addWidget(custom_c, 1, 4)
        pen_lay.addLayout(color_grid)

        psep2 = QFrame()
        psep2.setObjectName("DockSep")
        psep2.setFixedHeight(1)
        pen_lay.addWidget(psep2)

        # Draggable Thickness Slider Bar matched seamlessly to popover background
        w_row = QHBoxLayout()
        w_row.setContentsMargins(2, 2, 2, 2)
        w_row.setSpacing(10)
        self._dock_width_dot = QLabel(pen_pop)
        self._dock_width_dot.setFixedSize(22, 22)
        self._dock_width_dot.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self._dock_width_dot.setToolTip("Aktif kalem kalınlığı")
        self.dock_width_slider = ThicknessSlider(Qt.Orientation.Horizontal, pen_pop)
        self.dock_width_slider.setObjectName("ThicknessSlider")
        self.dock_width_slider.setRange(2, 24)
        self.dock_width_slider.setValue(max(2, min(24, self.drawing.width)))
        self.dock_width_slider.setMinimumWidth(160)
        self.dock_width_slider.setToolTip("Kalem kalınlığını tıklayarak veya sürükleyerek ayarla")
        self.dock_width_slider.valueChanged.connect(self._set_width)
        self._dock_width_val = QLabel(f"{self.drawing.width}px", pen_pop)
        self._dock_width_val.setObjectName("MutedLabel")
        self._dock_width_val.setFixedWidth(30)
        self._dock_width_val.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        w_row.addWidget(self._dock_width_dot)
        w_row.addWidget(self.dock_width_slider, 1)
        w_row.addWidget(self._dock_width_val)
        self._pop_width_buttons: dict[int, QToolButton] = {}
        pen_lay.addLayout(w_row)
        pen_pop.hide()
        pen_pop.installEventFilter(self)
        self._popovers["pen"] = pen_pop

        # 1b. Eraser Popover (Alan Silgisi / Çizgi Silgisi + Silgi Boyutu slider)
        eraser_pop = _new_dock_pop()
        er_lay = QVBoxLayout(eraser_pop)
        er_lay.setContentsMargins(14, 12, 14, 12)
        er_lay.setSpacing(8)
        er_title = QLabel("Silgi Ayarları")
        er_title.setObjectName("MutedLabel")
        er_lay.addWidget(er_title)

        er_mode_row = QHBoxLayout()
        er_mode_row.setSpacing(8)
        self._pop_eraser_buttons: dict[str, QToolButton] = {}
        for em_key, em_lbl, em_tip in (
            ("area", "Alan Silgisi", "Sadece dokunduğun bölgeyi siler"),
            ("stroke", "Çizgi Silgisi", "Dokunduğun çizgiyi tek seferde siler"),
        ):
            eb = QToolButton()
            eb.setObjectName("PopBtn")
            eb.setText(em_lbl)
            eb.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            eb.setIconSize(QSize(22, 22))
            eb.setFixedSize(108, 56)
            eb.setCheckable(True)
            eb.setToolTip(em_tip)
            eb.clicked.connect(lambda _, m=em_key: self._select_eraser_mode(m))
            self._pop_eraser_buttons[em_key] = eb
            er_mode_row.addWidget(eb)
        er_lay.addLayout(er_mode_row)

        er_hint = QLabel("Alan Silgisi değdiği yeri, Çizgi Silgisi tüm çizgiyi siler.")
        er_hint.setObjectName("MutedLabel")
        er_hint.setWordWrap(True)
        er_lay.addWidget(er_hint)

        er_sep = QFrame()
        er_sep.setObjectName("DockSep")
        er_sep.setFixedHeight(1)
        er_lay.addWidget(er_sep)

        er_sz_row = QHBoxLayout()
        er_sz_row.setSpacing(8)
        er_sz_lbl = QLabel("Boyut")
        er_sz_lbl.setObjectName("MutedLabel")
        self.eraser_size_slider = ThicknessSlider(Qt.Orientation.Horizontal, eraser_pop)
        self.eraser_size_slider.setObjectName("ThicknessSlider")
        self.eraser_size_slider.setRange(10, 56)
        self.eraser_size_slider.setValue(max(10, min(56, self.drawing.eraser_radius)))
        self.eraser_size_slider.setMinimumWidth(130)
        self.eraser_size_slider.setToolTip("Silgi boyutunu sürükleyerek ayarla")
        self.eraser_size_slider.valueChanged.connect(self._set_eraser_radius)
        self._eraser_size_val = QLabel(f"{self.drawing.eraser_radius}px", eraser_pop)
        self._eraser_size_val.setObjectName("MutedLabel")
        self._eraser_size_val.setFixedWidth(32)
        self._eraser_size_val.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        er_sz_row.addWidget(er_sz_lbl)
        er_sz_row.addWidget(self.eraser_size_slider, 1)
        er_sz_row.addWidget(self._eraser_size_val)
        er_lay.addLayout(er_sz_row)

        eraser_pop.hide()
        eraser_pop.installEventFilter(self)
        self._popovers["eraser"] = eraser_pop

        # 1c. Dock Thickness Popover (px-free visual presets + 'İnce — Kalın' slider)
        thick_pop = _new_dock_pop()
        th_lay = QVBoxLayout(thick_pop)
        th_lay.setContentsMargins(14, 12, 14, 12)
        th_lay.setSpacing(10)

        th_head = QHBoxLayout()
        th_head.setContentsMargins(0, 0, 0, 0)
        th_head.setSpacing(8)
        self._dock_thick_pop_title = QLabel("Kalınlık", thick_pop)
        self._dock_thick_pop_title.setStyleSheet("font-size: 12.5px; font-weight: 600; background: transparent;")
        self._dock_thick_pop_level = QLabel("Orta", thick_pop)
        self._dock_thick_pop_level.setObjectName("MutedLabel")
        self._dock_thick_pop_level.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        th_head.addWidget(self._dock_thick_pop_title)
        th_head.addStretch(1)
        th_head.addWidget(self._dock_thick_pop_level)
        th_lay.addLayout(th_head)

        preset_row = QHBoxLayout()
        preset_row.setSpacing(8)
        self.dock_thickness_preset_buttons: list[QToolButton] = []
        for slot, (_val, lbl) in enumerate(DOCK_PEN_WIDTH_PRESETS):
            pb = QToolButton(thick_pop)
            pb.setObjectName("ThickPresetBtn")
            pb.setCheckable(True)
            pb.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            pb.setIconSize(QSize(46, 22))
            pb.setFixedSize(68, 52)
            pb.setText(lbl)
            pb.setCursor(Qt.CursorShape.PointingHandCursor)
            pb.clicked.connect(lambda _=False, s=slot: self._select_dock_thickness_slot(s))
            self.dock_thickness_preset_buttons.append(pb)
            preset_row.addWidget(pb)
        th_lay.addLayout(preset_row)

        sl_row = QHBoxLayout()
        sl_row.setContentsMargins(2, 0, 2, 0)
        sl_row.setSpacing(8)
        self._dock_thick_min_lbl = QLabel("İnce", thick_pop)
        self._dock_thick_min_lbl.setObjectName("MutedLabel")
        self.dock_thickness_slider = ThicknessSlider(Qt.Orientation.Horizontal, thick_pop)
        self.dock_thickness_slider.setObjectName("ThicknessSlider")
        self.dock_thickness_slider.setRange(2, 24)
        self.dock_thickness_slider.setValue(max(2, min(24, self.drawing.width)))
        self.dock_thickness_slider.setMinimumWidth(132)
        self.dock_thickness_slider.setToolTip("Kalınlığı sürükleyerek veya tıklayarak ayarla")
        self.dock_thickness_slider.valueChanged.connect(self._on_dock_thickness_slider_changed)
        self._dock_thick_max_lbl = QLabel("Kalın", thick_pop)
        self._dock_thick_max_lbl.setObjectName("MutedLabel")
        sl_row.addWidget(self._dock_thick_min_lbl)
        sl_row.addWidget(self.dock_thickness_slider, 1)
        sl_row.addWidget(self._dock_thick_max_lbl)
        th_lay.addLayout(sl_row)

        thick_pop.hide()
        self._popovers["thickness"] = thick_pop

        # 1d. Color Palette Popover (opened from 4th color-wheel circle)
        color_pop = _new_dock_pop()
        cp_lay = QVBoxLayout(color_pop)
        cp_lay.setContentsMargins(14, 12, 14, 12)
        cp_lay.setSpacing(10)
        cp_title = QLabel("Renkler", color_pop)
        cp_title.setObjectName("MutedLabel")
        cp_lay.addWidget(cp_title)

        cp_grid = QGridLayout()
        cp_grid.setSpacing(8)
        self._color_pop_buttons: dict[str, ColorSwatchButton] = {}
        for idx, (hex_c, tip_c) in enumerate(COLOR_POPOVER_PRESETS):
            cb = ColorSwatchButton(hex_c, is_rainbow=(hex_c == "rainbow"), parent=color_pop)
            cb.setFixedSize(32, 32)
            cb.setToolTip(tip_c)
            cb.clicked.connect(lambda _=False, c=hex_c: self._select_color_from_popover(c))
            self._color_pop_buttons[hex_c] = cb
            cp_grid.addWidget(cb, idx // 5, idx % 5)
        cp_lay.addLayout(cp_grid)

        cp_sep = QFrame(color_pop)
        cp_sep.setObjectName("DockSep")
        cp_sep.setFixedHeight(1)
        cp_lay.addWidget(cp_sep)

        self._color_popover_custom_btn = QPushButton("Özel Renk Seç…", color_pop)
        self._color_popover_custom_btn.setObjectName("PopBtn")
        self._color_popover_custom_btn.setFixedHeight(32)
        self._color_popover_custom_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._color_popover_custom_btn.clicked.connect(self._choose_color_from_popover)
        cp_lay.addWidget(self._color_popover_custom_btn)

        color_pop.hide()
        color_pop.installEventFilter(self)
        self._popovers["color"] = color_pop

        # 2. Shape Popover
        shape_pop = _new_dock_pop()
        sh_lay = QVBoxLayout(shape_pop)
        sh_lay.setContentsMargins(12, 12, 12, 12)
        sh_lay.setSpacing(8)
        sh_grid = QGridLayout()
        sh_grid.setSpacing(6)
        self._pop_shape_buttons: dict[str, QToolButton] = {}
        for idx, (sk, slbl) in enumerate(SHAPE_PRESETS):
            sb = QToolButton()
            sb.setObjectName("PopBtn")
            sb.setText(slbl)
            sb.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            sb.setIconSize(QSize(20, 20))
            sb.setFixedSize(84, 52)
            sb.setCheckable(True)
            sb.clicked.connect(lambda _, k=sk: self._select_shape_kind(k))
            self._pop_shape_buttons[sk] = sb
            sh_grid.addWidget(sb, idx // 3, idx % 3)
        sh_lay.addLayout(sh_grid)
        self._pop_smart_shape_btn = _SwitchToggleButton("Akıllı Şekil Düzeltme")
        self._pop_smart_shape_btn.setObjectName("PopToggleBtn")
        self._pop_smart_shape_btn.setMinimumHeight(38)
        self._pop_smart_shape_btn.clicked.connect(self._toggle_smart_shapes)
        sh_lay.addWidget(self._pop_smart_shape_btn)
        self._pop_measurements_btn = _SwitchToggleButton("Geometri Ölçümleri (br / °)")
        self._pop_measurements_btn.setObjectName("PopToggleBtn")
        self._pop_measurements_btn.setChecked(True)
        self._pop_measurements_btn.setMinimumHeight(38)
        self._pop_measurements_btn.clicked.connect(self._toggle_measurements)
        sh_lay.addWidget(self._pop_measurements_btn)
        shape_pop.hide()
        shape_pop.installEventFilter(self)
        self._popovers["shape"] = shape_pop

        # 3. Board Environment Popover (Option A: 2x2 Core + Studio & Broadcast Strip + Hint)
        env_pop = _new_dock_pop()
        env_lay = QVBoxLayout(env_pop)
        env_lay.setContentsMargins(12, 12, 12, 12)
        env_lay.setSpacing(8)
        env_title = QLabel("Tahta Ortamı")
        env_title.setObjectName("MutedLabel")
        env_lay.addWidget(env_title)
        env_grid = QGridLayout()
        env_grid.setSpacing(7)
        self._pop_env_buttons: dict[str, QToolButton] = {}
        for idx, bm_key in enumerate(CORE_BOARD_MODES):
            eb = QToolButton()
            eb.setObjectName("SurfaceCardBtn")
            eb.setText(BOARD_MODE_LABELS[bm_key])
            eb.setIcon(self._make_surface_preview_icon(bm_key))
            eb.setIconSize(QSize(74, 38))
            eb.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            eb.setCheckable(True)
            eb.setFixedSize(116, 68)
            eb.setToolTip(BOARD_MODE_HINTS.get(bm_key, ""))
            eb.clicked.connect(lambda _, m=bm_key: self._select_quick_board_mode(m))
            self._pop_env_buttons[bm_key] = eb
            env_grid.addWidget(eb, idx // 2, idx % 2)
        env_lay.addLayout(env_grid)

        studio_lbl = QLabel("STÜDYO & YAYIN")
        studio_lbl.setObjectName("MutedLabel")
        env_lay.addWidget(studio_lbl)

        studio_row = QHBoxLayout()
        studio_row.setSpacing(6)
        for bm_key, short_lbl, dot_hex in STUDIO_BOARD_MODES:
            sb = QToolButton()
            sb.setObjectName("SurfaceCardBtn")
            sb.setText(short_lbl)
            sb.setIcon(self._make_color_dot_icon(dot_hex, 10))
            sb.setIconSize(QSize(10, 10))
            sb.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            sb.setCheckable(True)
            sb.setFixedHeight(32)
            sb.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            sb.setToolTip(BOARD_MODE_HINTS.get(bm_key, ""))
            sb.clicked.connect(lambda _, m=bm_key: self._select_quick_board_mode(m))
            self._pop_env_buttons[bm_key] = sb
            studio_row.addWidget(sb)
        env_lay.addLayout(studio_row)

        cam_bg_lbl = QLabel("KAMERA ARKA PLANI")
        cam_bg_lbl.setObjectName("MutedLabel")
        env_lay.addWidget(cam_bg_lbl)

        cam_bg_row = QHBoxLayout()
        cam_bg_row.setSpacing(6)
        self._pop_camera_bg_buttons: dict[str, QPushButton] = {}
        cam_bg_tips = {
            "off": "Orijinal kamera arka planı",
            "blur": "Arka planı yumuşakça bulanıklaştır",
            "remove": "Arka planı stüdyo zeminine kaldır",
        }
        for bg_key in CAMERA_BG_MODES:
            cb = QPushButton(CAMERA_BG_MODE_LABELS[bg_key])
            cb.setCheckable(True)
            cb.setFixedHeight(30)
            cb.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            cb.setToolTip(cam_bg_tips.get(bg_key, ""))
            cb.clicked.connect(lambda _=False, m=bg_key: self._set_camera_bg_mode(m))
            self._pop_camera_bg_buttons[bg_key] = cb
            cam_bg_row.addWidget(cb)
        env_lay.addLayout(cam_bg_row)

        cam_qual_lbl = QLabel("KAMERA KALİTESİ")
        cam_qual_lbl.setObjectName("MutedLabel")
        env_lay.addWidget(cam_qual_lbl)

        cam_qual_row = QHBoxLayout()
        cam_qual_row.setSpacing(6)
        self._pop_camera_quality_buttons: dict[str, QPushButton] = {}
        for q_key, q_label, q_tip in (
            ("Lite", "480p", "Hızlı · 480p (Düşük CPU)"),
            ("Balanced", "720p", "Dengeli · 720p (Önerilen)"),
            ("Studio", "1080p", "Yüksek · 1080p (Net)"),
        ):
            qb = QPushButton(q_label)
            qb.setCheckable(True)
            qb.setFixedHeight(30)
            qb.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            qb.setToolTip(q_tip)
            qb.clicked.connect(lambda _=False, k=q_key: self._select_camera_quality_profile(k))
            self._pop_camera_quality_buttons[q_key] = qb
            cam_qual_row.addWidget(qb)
        env_lay.addLayout(cam_qual_row)

        _init_bm = getattr(getattr(self, "board", None), "board_mode", "pip_board")
        self._pop_env_hint = QLabel(f"ℹ {BOARD_MODE_HINTS.get(_init_bm, '')}")
        self._pop_env_hint.setObjectName("MutedLabel")
        self._pop_env_hint.setWordWrap(True)
        self._pop_env_hint.setFixedWidth(238)
        env_lay.addWidget(self._pop_env_hint)
        env_pop.hide()
        env_pop.installEventFilter(self)
        self._popovers["env"] = env_pop

        # 4. Guide & Coordinate System Popover (with Zoom In/Out)
        guide_pop = _new_dock_pop()
        gd_lay = QVBoxLayout(guide_pop)
        gd_lay.setContentsMargins(12, 12, 12, 12)
        gd_lay.setSpacing(8)
        gd_title = QLabel("Defter Kılavuzu & Koordinat")
        gd_title.setObjectName("MutedLabel")
        gd_lay.addWidget(gd_title)
        gd_grid = QGridLayout()
        gd_grid.setSpacing(6)
        self._pop_guide_buttons: dict[str, QToolButton] = {}
        for idx, (gk, glbl) in enumerate((
            ("none", "Düz"),
            ("grid", "Kareli"),
            ("ruled", "Çizgili"),
            ("dots", "Noktalı"),
            ("axes", "Koordinat"),
            ("isometric", "İzometrik 3B"),
            ("unit_circle", "Birim Çember"),
        )):
            gb = QToolButton()
            gb.setObjectName("SurfaceCardBtn")
            gb.setText(glbl)
            gb.setIcon(self._make_surface_preview_icon(gk))
            gb.setIconSize(QSize(64, 34))
            gb.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            gb.setCheckable(True)
            gb.setFixedSize(106, 62)
            gb.clicked.connect(lambda _, g=gk: self._select_quick_guide(g))
            self._pop_guide_buttons[gk] = gb
            gd_grid.addWidget(gb, idx // 3, idx % 3)
        gd_lay.addLayout(gd_grid)

        zoom_pill = QFrame(guide_pop)
        zoom_pill.setObjectName("ZoomPill")
        gz_row = QHBoxLayout(zoom_pill)
        gz_row.setContentsMargins(4, 3, 4, 3)
        gz_row.setSpacing(2)
        self._pop_zoom_out = QPushButton("−")
        self._pop_zoom_out.setObjectName("ZoomSegBtn")
        self._pop_zoom_out.setFixedSize(36, 28)
        self._pop_zoom_out.setToolTip("Kılavuzu küçült")
        self._pop_zoom_out.clicked.connect(lambda: self._adjust_guide_scale(-0.25))
        self._pop_zoom_reset = QPushButton("%100")
        self._pop_zoom_reset.setObjectName("ZoomSegBtn")
        self._pop_zoom_reset.setFixedHeight(28)
        self._pop_zoom_reset.setToolTip("Ölçeği sıfırla")
        self._pop_zoom_reset.clicked.connect(lambda: self._set_guide_scale(1.0))
        self._pop_zoom_in = QPushButton("+")
        self._pop_zoom_in.setObjectName("ZoomSegBtn")
        self._pop_zoom_in.setFixedSize(36, 28)
        self._pop_zoom_in.setToolTip("Kılavuzu büyüt")
        self._pop_zoom_in.clicked.connect(lambda: self._adjust_guide_scale(0.25))
        gz_row.addWidget(self._pop_zoom_out)
        gz_row.addWidget(self._pop_zoom_reset, 1)
        gz_row.addWidget(self._pop_zoom_in)
        gd_lay.addWidget(zoom_pill)
        self._pop_uc_angles_check = QCheckBox("Birim çember açılarını göster")
        self._pop_uc_angles_check.setChecked(True)
        self._pop_uc_angles_check.setToolTip("Birim çemberdeki 0°, 30°, 45°, 60°... açı çizgilerini ve etiketlerini aç/kapat")
        self._pop_uc_angles_check.toggled.connect(self._toggle_unit_circle_angles)
        self._pop_uc_angles_check.setVisible(False)
        gd_lay.addWidget(self._pop_uc_angles_check)
        guide_pop.hide()
        guide_pop.installEventFilter(self)
        self._popovers["guide"] = guide_pop

        # 5. Lesson Timer Popover (Quick Presets + Custom mm:ss Countdown)
        lesson_timer_pop = _new_dock_pop()
        ltp_lay = QVBoxLayout(lesson_timer_pop)
        ltp_lay.setContentsMargins(14, 12, 14, 12)
        ltp_lay.setSpacing(8)

        ltp_quick_lbl = QLabel("HIZLI SÜRE", lesson_timer_pop)
        ltp_quick_lbl.setObjectName("MutedLabel")
        ltp_lay.addWidget(ltp_quick_lbl)

        ltp_grid = QGridLayout()
        ltp_grid.setSpacing(6)
        self._lesson_timer_preset_buttons: dict[int, QPushButton] = {}
        quick_specs = (
            (0, "∞ Kronometre"),
            (60, "1 dk"),
            (180, "3 dk"),
            (300, "5 dk"),
            (600, "10 dk"),
            (900, "15 dk"),
            (1800, "30 dk"),
        )
        sw_btn = QPushButton(quick_specs[0][1], lesson_timer_pop)
        sw_btn.setCheckable(True)
        sw_btn.setChecked(True)
        sw_btn.setFixedHeight(30)
        sw_btn.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        sw_btn.clicked.connect(lambda _=False: self._apply_lesson_timer_target(0))
        self._lesson_timer_preset_buttons[0] = sw_btn
        ltp_grid.addWidget(sw_btn, 0, 0, 1, 3)

        for idx, (sec_val, sec_lbl) in enumerate(quick_specs[1:]):
            pb = QPushButton(sec_lbl, lesson_timer_pop)
            pb.setCheckable(True)
            pb.setFixedHeight(30)
            pb.setMinimumWidth(68)
            pb.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
            pb.clicked.connect(lambda _=False, s=sec_val: self._apply_lesson_timer_target(s))
            self._lesson_timer_preset_buttons[sec_val] = pb
            ltp_grid.addWidget(pb, 1 + idx // 3, idx % 3)
        ltp_lay.addLayout(ltp_grid)

        ltp_sep = QFrame(lesson_timer_pop)
        ltp_sep.setObjectName("DockSep")
        ltp_sep.setFixedHeight(1)
        ltp_lay.addWidget(ltp_sep)

        ltp_custom_lbl = QLabel("ÖZEL SÜRE", lesson_timer_pop)
        ltp_custom_lbl.setObjectName("MutedLabel")
        ltp_lay.addWidget(ltp_custom_lbl)

        ltp_custom_row = QHBoxLayout()
        ltp_custom_row.setSpacing(6)
        self.lesson_custom_min_spin = QSpinBox(lesson_timer_pop)
        self.lesson_custom_min_spin.setObjectName("TimerCustomSpin")
        self.lesson_custom_min_spin.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        self.lesson_custom_min_spin.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lesson_custom_min_spin.setRange(0, 180)
        self.lesson_custom_min_spin.setValue(0)
        self.lesson_custom_min_spin.setSuffix(" dk")
        self.lesson_custom_min_spin.setFixedSize(64, 30)
        self.lesson_custom_min_spin.setToolTip("Dakika (0–180)")
        colon_lbl = QLabel(":", lesson_timer_pop)
        colon_lbl.setStyleSheet("font-weight: 700; font-size: 13px; background: transparent;")
        self.lesson_custom_sec_spin = QSpinBox(lesson_timer_pop)
        self.lesson_custom_sec_spin.setObjectName("TimerCustomSpin")
        self.lesson_custom_sec_spin.setButtonSymbols(QAbstractSpinBox.ButtonSymbols.NoButtons)
        self.lesson_custom_sec_spin.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.lesson_custom_sec_spin.setRange(0, 59)
        self.lesson_custom_sec_spin.setValue(0)
        self.lesson_custom_sec_spin.setSuffix(" sn")
        self.lesson_custom_sec_spin.setFixedSize(62, 30)
        self.lesson_custom_sec_spin.setToolTip("Saniye (0–59)")
        self.lesson_custom_apply_btn = QPushButton("Uygula", lesson_timer_pop)
        self.lesson_custom_apply_btn.setObjectName("TimerApplyBtn")
        self.lesson_custom_apply_btn.setFixedHeight(30)
        self.lesson_custom_apply_btn.clicked.connect(self._apply_custom_lesson_timer)
        ltp_custom_row.addWidget(self.lesson_custom_min_spin)
        ltp_custom_row.addWidget(colon_lbl)
        ltp_custom_row.addWidget(self.lesson_custom_sec_spin)
        ltp_custom_row.addWidget(self.lesson_custom_apply_btn, 1)
        ltp_lay.addLayout(ltp_custom_row)

        lesson_timer_pop.hide()
        self.lesson_timer_pop = lesson_timer_pop
        self._popovers["lesson_timer"] = lesson_timer_pop

    def _select_shape_kind(self, kind: str):
        self._reset_gesture()
        if getattr(self.board, "bg_image_selected", False):
            self.board.set_background_image_selected(False)
        self.drawing.tool = "shape"
        self.drawing.shape = kind
        self.gesture.palm_eraser = self._effective_palm_eraser_enabled()
        self._sync_controls_from_drawing()
        self.statusBar().showMessage(f"Şekil seçildi: {dict(SHAPE_PRESETS).get(kind, kind)}")
        self._close_all_popovers()
        self.board.update()

    def _select_eraser_mode(self, mode: str):
        self._reset_gesture()
        if getattr(self.board, "bg_image_selected", False):
            self.board.set_background_image_selected(False)
        self.drawing.tool = "eraser"
        self.drawing.eraser_mode = "area" if mode == "area" else "stroke"
        self._sync_controls_from_drawing()
        lbl = "Alan Silgisi (dokunduğun yeri siler)" if self.drawing.eraser_mode == "area" else "Çizgi Silgisi (tüm çizgiyi siler)"
        self.statusBar().showMessage(f"Silgi modu: {lbl}")
        self.board.update()

    def _set_eraser_radius(self, radius: int):
        self.drawing.eraser_radius = max(10, min(56, int(radius)))
        if hasattr(self, "eraser_size_slider"):
            self.eraser_size_slider.blockSignals(True)
            self.eraser_size_slider.setValue(self.drawing.eraser_radius)
            self.eraser_size_slider.blockSignals(False)
        if hasattr(self, "_eraser_size_val"):
            self._eraser_size_val.setText(f"{self.drawing.eraser_radius}px")
        if self._palm_erasing_now or self.board.palm_erasing:
            self.board.effective_eraser_radius = float(self.drawing.eraser_radius)
        self._sync_dock_thickness_controls()
        self.board.update()

    def _select_dock_thickness_slot(self, slot: int):
        if self.drawing.tool == "eraser":
            presets = DOCK_ERASER_SIZE_PRESETS
            idx = max(0, min(len(presets) - 1, int(slot)))
            self._set_eraser_radius(presets[idx][0])
        else:
            presets = DOCK_PEN_WIDTH_PRESETS
            idx = max(0, min(len(presets) - 1, int(slot)))
            self._set_width(presets[idx][0])

    def _select_color_from_popover(self, color_hex: str):
        self._select_preset_color(color_hex)
        self._close_all_popovers()

    def _choose_color_from_popover(self):
        self._close_all_popovers()
        self._choose_color()

    def _on_dock_thickness_slider_changed(self, value: int):
        if self.drawing.tool == "eraser":
            self._set_eraser_radius(value)
        else:
            self._set_width(value)

    @staticmethod
    def _make_thickness_dot_pixmap(
        radius_px: float,
        color_spec: str,
        *,
        canvas_px: int = 20,
        is_eraser: bool = False,
        light: bool = False,
    ) -> QPixmap:
        dpr = 2.0
        size = int(canvas_px * dpr)
        pm = QPixmap(size, size)
        pm.setDevicePixelRatio(dpr)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        cx = canvas_px * 0.5
        cy = canvas_px * 0.5
        r = max(2.2, min(canvas_px * 0.5 - 1.5, float(radius_px)))
        if is_eraser:
            stroke_col = QColor("#475569") if light else QColor("#d4d4d8")
            fill_col = QColor(71, 85, 105, 42) if light else QColor(244, 244, 245, 48)
            p.setPen(QPen(stroke_col, 1.5))
            p.setBrush(fill_col)
            p.drawEllipse(QPointF(cx, cy), r, r)
        else:
            if str(color_spec).lower() == "rainbow":
                grad = QConicalGradient(QPointF(cx, cy), 0.0)
                grad.setColorAt(0.00, QColor("#e53935"))
                grad.setColorAt(0.25, QColor("#fb8c00"))
                grad.setColorAt(0.50, QColor("#43a047"))
                grad.setColorAt(0.75, QColor("#1e88e5"))
                grad.setColorAt(1.00, QColor("#e53935"))
                p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(grad)
                p.drawEllipse(QPointF(cx, cy), r, r)
            else:
                col = QColor(color_spec)
                if not col.isValid():
                    col = QColor("#18181b" if light else "#f4f4f5")
                # Subtle hairline keeps light ink visible on light dock and dark ink visible on dark dock
                lum = 0.299 * col.red() + 0.587 * col.green() + 0.114 * col.blue()
                if (light and lum > 220) or (not light and lum < 45):
                    outline = QColor(15, 23, 42, 100) if light else QColor(255, 255, 255, 110)
                    p.setPen(QPen(outline, 1.0))
                else:
                    p.setPen(Qt.PenStyle.NoPen)
                p.setBrush(col)
                p.drawEllipse(QPointF(cx, cy), r, r)
        p.end()
        return pm

    @staticmethod
    def _thickness_level_label(value: int, *, is_eraser: bool = False) -> str:
        if is_eraser:
            if value <= 18:
                return "Küçük"
            if value <= 34:
                return "Orta"
            return "Büyük"
        if value <= 4:
            return "İnce"
        if value <= 8:
            return "Orta"
        if value <= 15:
            return "Kalın"
        return "Çok Kalın"

    @staticmethod
    def _make_thickness_wave_pixmap(
        stroke_px: float,
        color_spec: str,
        *,
        is_eraser: bool = False,
        light: bool = False,
    ) -> QPixmap:
        w, h, dpr = 46, 22, 2.0
        pm = QPixmap(int(w * dpr), int(h * dpr))
        pm.setDevicePixelRatio(dpr)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        if is_eraser:
            r = max(3.5, min(9.0, stroke_px))
            stroke_col = QColor("#475569") if light else QColor("#d4d4d8")
            fill_col = QColor(71, 85, 105, 42) if light else QColor(244, 244, 245, 48)
            p.setPen(QPen(stroke_col, 1.5))
            p.setBrush(fill_col)
            p.drawEllipse(QPointF(w * 0.5, h * 0.5), r, r)
        else:
            path = QPainterPath()
            path.moveTo(6.0, 14.0)
            path.cubicTo(15.0, 5.0, 31.0, 17.0, 40.0, 8.0)
            if str(color_spec).lower() == "rainbow":
                grad = QLinearGradient(6.0, 0.0, 40.0, 0.0)
                grad.setColorAt(0.0, QColor("#e53935"))
                grad.setColorAt(0.35, QColor("#fb8c00"))
                grad.setColorAt(0.68, QColor("#43a047"))
                grad.setColorAt(1.0, QColor("#1e88e5"))
                pen = QPen(QBrush(grad), max(1.8, min(7.5, stroke_px)))
            else:
                col = QColor(color_spec)
                if not col.isValid():
                    col = QColor("#18181b" if light else "#f4f4f5")
                pen = QPen(col, max(1.8, min(7.5, stroke_px)))
            pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            p.setPen(pen)
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawPath(path)
        p.end()
        return pm

    def _sync_dock_thickness_controls(self):
        if not hasattr(self, "dock_thickness_btn"):
            return
        is_eraser = self.drawing.tool == "eraser"
        light = self._is_light_ui()
        show_labels = getattr(self, "_dock_show_labels", True)
        presets = DOCK_ERASER_SIZE_PRESETS if is_eraser else DOCK_PEN_WIDTH_PRESETS
        cur_val = self.drawing.eraser_radius if is_eraser else self.drawing.width
        lo, hi = (10, 56) if is_eraser else (2, 24)
        clamped = max(lo, min(hi, int(cur_val)))
        norm = (clamped - lo) / max(1, hi - lo)
        ink_col = self.drawing.color or ("#18181b" if light else "#f4f4f5")
        level_lbl = self._thickness_level_label(clamped, is_eraser=is_eraser)

        # Live growing dot icon on the single dock pill (with tiny chevron in pure-icon mode)
        live_r = 3.2 + norm * 5.6
        pm = self._make_thickness_dot_pixmap(live_r, ink_col, canvas_px=22, is_eraser=is_eraser, light=light)
        pop_open = (
            self._active_popover_name == "thickness"
            and "thickness" in self._popovers
            and self._popovers["thickness"].isVisible()
        )
        self.dock_thickness_btn.blockSignals(True)
        self.dock_thickness_btn.setIcon(QIcon(pm))
        if show_labels:
            self.dock_thickness_btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextUnderIcon)
            self.dock_thickness_btn.setText("Boyut" if is_eraser else "Kalınlık")
        else:
            self.dock_thickness_btn.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            self.dock_thickness_btn.setText("▾")
        self.dock_thickness_btn.setChecked(pop_open)
        self.dock_thickness_btn.setToolTip(
            f"Silgi Boyutu: {level_lbl}" if is_eraser else f"Kalem Kalınlığı: {level_lbl}"
        )
        self.dock_thickness_btn.blockSignals(False)

        if hasattr(self, "dock_thickness_preset_buttons"):
            closest_idx = min(range(len(presets)), key=lambda i: abs(presets[i][0] - clamped))
            wave_strokes = (4.2, 6.4, 8.6) if is_eraser else (2.0, 4.2, 7.0)
            for idx, pb in enumerate(self.dock_thickness_preset_buttons):
                _pval, plbl = presets[idx]
                wpm = self._make_thickness_wave_pixmap(
                    wave_strokes[idx], ink_col, is_eraser=is_eraser, light=light
                )
                pb.blockSignals(True)
                pb.setIcon(QIcon(wpm))
                pb.setText(plbl)
                pb.setToolTip(plbl)
                pb.setChecked(idx == closest_idx)
                pb.blockSignals(False)

        if hasattr(self, "dock_thickness_slider"):
            self.dock_thickness_slider.blockSignals(True)
            self.dock_thickness_slider.setRange(lo, hi)
            self.dock_thickness_slider.setValue(clamped)
            self.dock_thickness_slider.blockSignals(False)
            self._dock_thick_pop_title.setText("Silgi Boyutu" if is_eraser else "Kalınlık")
            self._dock_thick_pop_level.setText(level_lbl)
            self._dock_thick_min_lbl.setText("Küçük" if is_eraser else "İnce")
            self._dock_thick_max_lbl.setText("Büyük" if is_eraser else "Kalın")

    def _toggle_air_control(self, enabled: bool):
        self._air_control_enabled = bool(enabled)
        if not self._air_control_enabled:
            self._reset_gesture()
            self.board.cursor = None
            self.board.raw_cursor = None
            self.board.observation = None
            self.board.pinch_closeness = 0.0
            self.board.air_dwell_progress = 0.0
            self.board.two_hand_zoom_text = ""
            self.board.drawing_active = self._pointer_active and self.drawing.tool != "pointer"
            self.board.live_status_text = "El kontrolü kapalı (Sadece fare aktif)"
            self.board.live_status_color = "#f59e0b"
            if hasattr(self, "air_cursor_overlay"):
                self.air_cursor_overlay.clear()
        else:
            self.board.live_status_text = None
        if hasattr(self, "ders_air_btn"):
            self.ders_air_btn.setText("El Açık" if self._air_control_enabled else "El Kapalı")
        is_light = self._is_light_ui()
        self._refresh_icons(is_light)
        self.statusBar().showMessage(
            "Havada el kontrolü açık." if self._air_control_enabled else "Havada el kontrolü duraklatıldı (sadece fare aktif)."
        )
        self.board.update()

    def _resample_plotted_graphs(self):
        if not hasattr(self, "equation_panel"):
            return
        changed = False
        for entry in list(self.equation_panel._entries):
            params = entry.get("params") or {}
            raw_expr = entry.get("raw_expr", "")
            if not raw_expr:
                continue
            try:
                if params:
                    parsed, _ = parse_parametric_equation(raw_expr, params)
                else:
                    parsed = parse_equation(raw_expr)
                branches = sample_equation(parsed, self.math_coords)
            except Exception:
                continue
            anchor = (
                branches[0][len(branches[0]) // 2]
                if branches
                else (BOARD_SIZE[0] * 0.5, BOARD_SIZE[1] * 0.5)
            )
            for branch in branches[:1]:
                for pt in branch:
                    if 120.0 <= pt[0] <= BOARD_SIZE[0] - 240.0 and 48.0 <= pt[1] <= BOARD_SIZE[1] - 48.0:
                        anchor = pt
                        break
            kp_tuples = self._compute_key_point_tuples(parsed) if branches else []
            added = self.drawing.replace_strokes_silent(
                entry.get("stroke_uids") or (),
                branches,
                label=entry.get("pretty_expr"),
                label_point=(anchor[0] + 10.0, anchor[1] - 10.0),
                color=entry.get("color"),
                width=max(3, min(5, self.drawing.width)),
                time_ns=perf_counter_ns(),
                key_points=kp_tuples,
                graph_id=entry.get("graph_id"),
            )
            self.equation_panel.update_entry_strokes(entry["id"], [s.uid for s in added])
            changed = True
        if changed:
            self.board.update()

    def _set_guide_scale(self, scale: float, *, debounce_save: bool = False):
        clamped = max(0.5, min(2.5, round(float(scale), 2)))
        self.board.set_guide_scale(clamped)
        self.math_coords = MathCoordinateSystem(BOARD_SIZE, (-10.0 / clamped, 10.0 / clamped))
        if not getattr(self, "_loading_settings", False):
            self._resample_plotted_graphs()
        pct = f"%{int(round(clamped * 100))}"
        if hasattr(self, "guide_zoom_readout"):
            self.guide_zoom_readout.setText(pct)
        if hasattr(self, "_pop_zoom_reset"):
            self._pop_zoom_reset.setText(pct)
        self._save_user_settings(debounce=debounce_save)
        self.statusBar().showMessage(f"Kılavuz / koordinat ölçeği: {pct}")

    def _adjust_guide_scale(self, delta: float):
        if self.board.guide == "none":
            self._select_quick_guide("axes")
        self._set_guide_scale(self.board.guide_scale + delta)

    def _open_dock_popover(self, name: str):
        if name not in self._popovers or (self._dock_collapsed and name != "lesson_timer"):
            return
        self._popover_close_timer.stop()
        for k, pop in self._popovers.items():
            if k != name and pop.isVisible():
                pop.hide()
        self._active_popover_name = name
        pop = self._popovers[name]
        if name == "thickness":
            self._sync_dock_thickness_controls()
        elif name == "lesson_timer":
            self._sync_lesson_timer_popover_controls()
        pop.adjustSize()
        self._position_active_popover()
        pop.show()
        pop.raise_()
        if name == "thickness":
            self._sync_dock_thickness_controls()
        if name in ("thickness", "color", "lesson_timer"):
            self._sync_outside_click_filter()
        if hasattr(self, "air_cursor_overlay") and self.air_cursor_overlay.isVisible():
            self.air_cursor_overlay.raise_()
        if hasattr(self, "update_banner") and self.update_banner.isVisible():
            self._position_update_banner()

    def _toggle_dock_popover(self, name: str):
        if self._active_popover_name == name and self._popovers[name].isVisible():
            self._close_all_popovers()
        else:
            self._open_dock_popover(name)

    def _close_all_popovers(self):
        self._popover_close_timer.stop()
        was_thickness = self._active_popover_name == "thickness"
        self._active_popover_name = None
        for pop in self._popovers.values():
            if pop.isVisible():
                pop.hide()
        if was_thickness or hasattr(self, "dock_thickness_btn"):
            if hasattr(self, "dock_thickness_btn"):
                self.dock_thickness_btn.blockSignals(True)
                self.dock_thickness_btn.setChecked(False)
                self.dock_thickness_btn.blockSignals(False)
            self._sync_outside_click_filter()

    def _close_dock_popover_on_hover_timeout(self):
        name = self._active_popover_name
        if not name or name not in self._popovers:
            return
        pop = self._popovers[name]
        trig = self._popover_triggers.get(name)
        if not pop.isVisible():
            return
        cursor_local = self._root.mapFromGlobal(QCursor.pos())
        if trig is not None and trig.isVisible():
            t_pos = trig.mapTo(self._root, QPoint(0, 0))
            trig_geo = QRect(t_pos, trig.size())
            bridge = trig_geo.united(pop.geometry()).adjusted(-8, -4, 8, 4)
            if bridge.contains(cursor_local):
                return
        elif pop.geometry().adjusted(-8, -4, 8, 4).contains(cursor_local):
            return
        self._close_all_popovers()

    def _position_active_popover(self):
        name = self._active_popover_name
        if not name or name not in self._popovers:
            return
        pop = self._popovers[name]
        trig = self._popover_triggers[name]
        in_header = hasattr(self, "header_bar") and self.header_bar.isAncestorOf(trig)
        in_top_bar = hasattr(self, "top_tools_bar") and self.top_tools_bar.isAncestorOf(trig)
        if not in_header and not in_top_bar and not self.ders_bar.isVisible():
            return
        if in_top_bar and not self.top_tools_bar.isVisible():
            return
        w = max(320, self._root.width())
        h = max(240, self._root.height())
        top_y = (self.header_bar.height() if self.header_bar.isVisible() else 0) + 4
        pw, ph = pop.sizeHint().width(), pop.sizeHint().height()
        t_pos = trig.mapTo(self._root, QPoint(0, 0))
        if in_header:
            px = t_pos.x() + trig.width() // 2 - pw // 2
            py = self.header_bar.geometry().bottom() + 4
        elif in_top_bar:
            px = t_pos.x() + trig.width() // 2 - pw // 2
            py = self.top_tools_bar.geometry().bottom() + 2
        elif self.ders_bar.orientation == "vertical":
            dock_geo = self.ders_bar.geometry()
            if self.ders_bar.dock_edge == "left":
                px = dock_geo.right() + 10
            else:
                px = dock_geo.left() - pw - 10
            py = t_pos.y() + trig.height() // 2 - ph // 2
        else:
            dock_geo = self.ders_bar.geometry()
            px = t_pos.x() + trig.width() // 2 - pw // 2
            if dock_geo.top() - ph - 10 >= top_y:
                py = dock_geo.top() - ph - 10
            else:
                py = dock_geo.bottom() + 10
        px = max(12, min(w - pw - 12, px))
        py = max(top_y, min(h - ph - 12, py))
        pop.setGeometry(px, py, pw, ph)

    def _set_dock_collapsed(self, collapsed: bool):
        self._dock_collapsed = bool(collapsed)
        if collapsed:
            self._close_all_popovers()
            self.ders_bar.hide()
            if hasattr(self, "top_tools_bar"):
                self.top_tools_bar.hide()
            edge = getattr(self.ders_bar, "dock_edge", "bottom")
            labels = {
                "left": "▶ Araçları Aç",
                "right": "◀ Araçları Aç",
                "top": "▼ Araçları Aç",
            }
            self.dock_restore_btn.setText(labels.get(edge, "▲ Araçları Aç"))
            self.dock_restore_btn.show()
            self.dock_restore_btn.raise_()
        else:
            self.dock_restore_btn.hide()
            if self.layout_mode == "ders":
                self.ders_bar.show()
                self.ders_bar.raise_()
                if hasattr(self, "top_tools_bar"):
                    self.top_tools_bar.show()
                    self.top_tools_bar.raise_()
        self._position_floating_settings()
        self._save_user_settings()

    def _set_settings_outside_filter(self, enabled: bool):
        app = QApplication.instance()
        if app is None:
            return
        if enabled and not self._settings_outside_filter_installed:
            app.installEventFilter(self)
            self._settings_outside_filter_installed = True
        elif not enabled and self._settings_outside_filter_installed:
            app.removeEventFilter(self)
            self._settings_outside_filter_installed = False

    def _sync_outside_click_filter(self):
        drawer_open = bool(hasattr(self, "settings_drawer") and self.settings_drawer.isVisible())
        pop_open = bool(
            self._active_popover_name in ("thickness", "color", "lesson_timer")
            and self._active_popover_name in getattr(self, "_popovers", {})
            and self._popovers[self._active_popover_name].isVisible()
        )
        self._set_settings_outside_filter(drawer_open or pop_open)

    def eventFilter(self, obj, event):
        etype = event.type()
        if etype == QEvent.Type.MouseButtonPress and isinstance(obj, QWidget) and obj.window() is self:
            if hasattr(self, "settings_drawer") and self.settings_drawer.isVisible():
                inside_drawer = obj is self.settings_drawer or self.settings_drawer.isAncestorOf(obj)
                inside_toggle = obj is self.settings_toggle or self.settings_toggle.isAncestorOf(obj)
                if not inside_drawer and not inside_toggle:
                    self.settings_toggle.setChecked(False)
                    if obj is self.board or self.board.isAncestorOf(obj):
                        event.accept()
                        return True
            if self._active_popover_name in ("thickness", "color", "lesson_timer") and self._active_popover_name in self._popovers:
                tpop = self._popovers[self._active_popover_name]
                ttrig = self._popover_triggers.get(self._active_popover_name)
                if tpop.isVisible():
                    inside_pop = obj is tpop or tpop.isAncestorOf(obj)
                    inside_trig = ttrig is not None and (obj is ttrig or ttrig.isAncestorOf(obj))
                    if not inside_pop and not inside_trig:
                        self._close_all_popovers()
        if etype == QEvent.Type.Enter:
            for name, trig in self._popover_triggers.items():
                if name not in ("thickness", "lesson_timer") and obj is trig:
                    self._open_dock_popover(name)
                    break
            for name, pop in self._popovers.items():
                if name not in ("thickness", "lesson_timer") and obj is pop:
                    self._popover_close_timer.stop()
                    break
        elif etype == QEvent.Type.Leave:
            hover_trigs = [t for n, t in self._popover_triggers.items() if n not in ("thickness", "lesson_timer")]
            hover_pops = [p for n, p in self._popovers.items() if n not in ("thickness", "lesson_timer")]
            if obj in hover_trigs or obj in hover_pops:
                self._popover_close_timer.start()
        return super().eventFilter(obj, event)

    def _status_badge_toggled(self, checked: bool):
        self.board.live_status_dismissed = not checked
        self._save_user_settings()
        self.board.update()

    def _on_status_badge_dismissed(self):
        if hasattr(self, "show_status_badge_check"):
            self.show_status_badge_check.blockSignals(True)
            self.show_status_badge_check.setChecked(False)
            self.show_status_badge_check.blockSignals(False)
        self._save_user_settings()

    def _on_dock_orientation_changed(self, orientation: str):
        vertical = orientation == "vertical"
        show_labels = getattr(self, "_dock_show_labels", True)
        dock_style = (
            Qt.ToolButtonStyle.ToolButtonTextUnderIcon
            if show_labels
            else Qt.ToolButtonStyle.ToolButtonIconOnly
        )
        top_style = (
            Qt.ToolButtonStyle.ToolButtonTextBesideIcon
            if show_labels
            else Qt.ToolButtonStyle.ToolButtonIconOnly
        )

        # Top Board Tools Island label / pure-icon style
        if hasattr(self, "_top_tool_btns"):
            for tbtn in self._top_tool_btns:
                tbtn.setToolButtonStyle(top_style)
                if show_labels:
                    tbtn.setMinimumWidth(0)
                    tbtn.setMaximumWidth(16777215)
                    tbtn.setFixedHeight(32)
                else:
                    tbtn.setFixedSize(34, 34)
            if hasattr(self, "top_tools_bar"):
                self.top_tools_bar.adjustSize()

        # Flip island layouts & dividers between horizontal and vertical
        if hasattr(self, "_dock_left_layout"):
            direction = QBoxLayout.Direction.TopToBottom if vertical else QBoxLayout.Direction.LeftToRight
            self._dock_left_layout.setDirection(direction)
            self._dock_right_layout.setDirection(direction)
        for sep in self._dock_seps:
            sep.setFixedSize(108 if show_labels else 68, 1) if vertical else sep.setFixedSize(1, 30 if show_labels else 24)

        # Re-pack right-island action buttons
        while self._dock_action_grid.count():
            self._dock_action_grid.takeAt(0)
        vis_actions = [b for b in self._dock_action_btns if not b.isHidden()]
        for idx, abtn in enumerate(vis_actions):
            abtn.setToolButtonStyle(dock_style)
            if not show_labels:
                abtn.setFixedSize(38, 38)
                self._dock_action_grid.addWidget(abtn, idx // 2 if vertical else 0, idx % 2 if vertical else idx)
            elif vertical:
                abtn.setFixedSize(60, 50)
                self._dock_action_grid.addWidget(abtn, idx // 2, idx % 2)
            else:
                abtn.setFixedSize(52 if len(abtn.text()) >= 6 else 46, 48)
                self._dock_action_grid.addWidget(abtn, 0, idx)

        # Re-pack left-island draw buttons
        while self._dock_draw_grid.count():
            self._dock_draw_grid.takeAt(0)
        vis_draw = [
            self.ders_tool_buttons[bid]
            for bid in ("pen", "eraser", "shape", "text", "select", "laser")
            if bid in self.ders_tool_buttons and not self.ders_tool_buttons[bid].isHidden()
        ]
        for idx, btn in enumerate(vis_draw):
            btn.setToolButtonStyle(dock_style)
            if not show_labels:
                btn.setFixedSize(38, 38)
                self._dock_draw_grid.addWidget(btn, idx // 2 if vertical else 0, idx % 2 if vertical else idx)
            elif vertical:
                btn.setFixedSize(60, 50)
                self._dock_draw_grid.addWidget(btn, idx // 2, idx % 2)
            else:
                btn.setFixedSize(48, 48)
                self._dock_draw_grid.addWidget(btn, 0, idx)

        # Size the single live thickness pill cleanly in both labeled and pure-icon modes
        if hasattr(self, "dock_thickness_btn"):
            if show_labels:
                self.dock_thickness_btn.setFixedSize(58 if vertical else 52, 48)
            else:
                self.dock_thickness_btn.setFixedSize(44, 38)

        # Re-pack only visible color swatches: 3 columns vertically vs 1 row horizontally
        while self._dock_color_grid.count():
            self._dock_color_grid.takeAt(0)
        vis_swatches = [sw for sw in self._dock_all_swatches if not sw.isHidden()]
        sw_sz = 28 if vertical else (24 if len(vis_swatches) > 5 else 26)
        cols = 2 if (vertical and not show_labels) else 3
        for idx, sw in enumerate(vis_swatches):
            sw.setFixedSize(sw_sz, sw_sz)
            if vertical:
                self._dock_color_grid.addWidget(sw, idx // cols, idx % cols)
            else:
                self._dock_color_grid.addWidget(sw, 0, idx)

        if vertical:
            self.ders_bar.box_layout.setContentsMargins(0, 0, 0, 0)
            self.ders_bar.box_layout.setSpacing(8)
            self.ders_bar.setFixedWidth(148 if show_labels else 96)
            self.ders_bar.setMinimumHeight(0)
            self.ders_bar.setMaximumHeight(16777215)
            self.ders_bar.adjustSize()
        else:
            self.ders_bar.box_layout.setContentsMargins(0, 0, 0, 0)
            self.ders_bar.box_layout.setSpacing(10)
            self.ders_bar.setMinimumWidth(0)
            self.ders_bar.setMaximumWidth(16777215)
            self.ders_bar.setFixedHeight(64 if show_labels else 52)
            self.ders_bar.adjustSize()
        self._update_color()

    def _on_dock_moved(self):
        self._position_floating_settings()
        self._save_user_settings()

    def _position_floating_settings(self):
        if getattr(self, "closing", False) or not hasattr(self, "_root") or not hasattr(self, "settings_drawer"):
            return
        w = max(320, self._root.width())
        h = max(240, self._root.height())
        top_y = (self.header_bar.height() if self.header_bar.isVisible() else 0) + 8

        if hasattr(self, "air_cursor_overlay"):
            self.air_cursor_overlay.setGeometry(0, 0, w, h)

        # Position Top Board Tools Island centered cleanly below header_bar
        if hasattr(self, "top_tools_bar") and self.top_tools_bar.isVisible():
            self.top_tools_bar.adjustSize()
            tb_hint = self.top_tools_bar.sizeHint()
            tb_w = min(w - 32, max(160, tb_hint.width() + 4))
            tb_h = max(40, tb_hint.height())
            tb_x = max(14, (w - tb_w) // 2)
            tb_y = top_y + 2
            self.top_tools_bar.setGeometry(tb_x, tb_y, tb_w, tb_h)
            self.top_tools_bar.raise_()
            if hasattr(self, "equation_panel") and self.equation_panel.isVisible():
                self._position_equation_panel()
                self.equation_panel.raise_()

        # Position draggable floating dock respecting user's chosen edge/orientation
        bottom_clear = 16
        right_clear = 14
        if self.ders_bar.isVisible():
            show_labels = getattr(self, "_dock_show_labels", True)
            if self.ders_bar.orientation == "vertical":
                dock_w = 148 if show_labels else 96
                usable_h = max(360, h - top_y - 24)
                hint_h = self.ders_bar.sizeHint().height()
                dock_h = min(usable_h, max(hint_h + 12, int(usable_h * 0.84)))
                dock_x = 14 if self.ders_bar.dock_edge == "left" else max(14, w - dock_w - 14)
                dock_y = top_y + max(6, (usable_h - dock_h) // 2)
                self.ders_bar.setGeometry(dock_x, dock_y, dock_w, dock_h)
                if self.ders_bar.dock_edge == "right":
                    right_clear = dock_w + 24
            else:
                for _dw in (
                    getattr(self, "_dock_color_box", None),
                    getattr(self, "_dock_left_island", None),
                    getattr(self, "_dock_right_island", None),
                    self.ders_bar,
                ):
                    if _dw is not None:
                        if _dw.layout() is not None:
                            _dw.layout().activate()
                        _dw.updateGeometry()
                hint_w = max(self.ders_bar.sizeHint().width(), self.ders_bar.minimumSizeHint().width())
                dock_w = min(w - 28, max(440 if not show_labels else 620, hint_w + 18))
                dock_h = 64 if show_labels else 52
                if self.ders_bar.dock_edge == "top":
                    dock_x = max(14, (w - dock_w) // 2)
                    dock_y = top_y + (50 if (hasattr(self, "top_tools_bar") and self.top_tools_bar.isVisible()) else 4)
                elif self.ders_bar.dock_edge == "free":
                    rx, ry = self.ders_bar.free_ratio
                    dock_x = max(14, min(w - dock_w - 14, int(round(rx * w - dock_w * 0.5))))
                    dock_y = max(top_y + 4, min(h - dock_h - 14, int(round(ry * h - dock_h * 0.5))))
                else:
                    dock_x = max(14, (w - dock_w) // 2)
                    dock_y = max(top_y + 12, h - dock_h - 16)
                    bottom_clear = dock_h + 28
                self.ders_bar.setGeometry(dock_x, dock_y, dock_w, dock_h)
            self.ders_bar.raise_()

        # Position floating right settings drawer cleanly away from dock
        drawer_w = min(368, max(280, w - 28))
        drawer_h = max(220, h - top_y - bottom_clear)
        drawer_x = max(12, w - drawer_w - right_clear)
        self.settings_drawer.setGeometry(drawer_x, top_y, drawer_w, drawer_h)
        self.settings_drawer.raise_()

        self._position_onboarding_card()
        self._position_calibration_card()

        # Dedicated bottom-left Multi-Page Notebook & PDF Bar
        page_bar_right = 14
        if hasattr(self, "page_bar"):
            pb_w = max(188, self.page_bar.sizeHint().width() + 8)
            pb_h = self.page_bar.height()
            pb_x = 16
            pb_y = max(top_y + 8, h - pb_h - 16)
            if getattr(self, "_workspace_mode", "work") in ("work", "free"):
                self.page_bar.setGeometry(pb_x, pb_y, pb_w, pb_h)
                self.page_bar.show()
                self.page_bar.raise_()
                page_bar_right = pb_x + pb_w + 10
                if hasattr(self, "page_drawer") and self.page_drawer.isVisible():
                    dw = 296
                    dh = max(240, min(560, pb_y - top_y - 20))
                    dy = max(top_y + 10, pb_y - dh - 10)
                    self.page_drawer.setGeometry(pb_x, dy, dw, dh)
                    self.page_drawer.raise_()
            else:
                self.page_bar.hide()
                if hasattr(self, "page_drawer"):
                    self.page_drawer.hide()

        # Dedicated bottom-right Fullscreen FAB (always cleanly anchored at bottom-right)
        if hasattr(self, "fullscreen_fab"):
            fab_w = max(118, self.fullscreen_fab.sizeHint().width() + 14)
            fab_h = self.fullscreen_fab.height()
            fab_x = max(12, w - fab_w - 16)
            fab_y = max(top_y + 8, h - fab_h - 16)
            self.fullscreen_fab.setGeometry(fab_x, fab_y, fab_w, fab_h)
            self.fullscreen_fab.show()
            self.fullscreen_fab.raise_()
            # If bottom dock overlaps the bottom-right fullscreen FAB, shift dock slightly left
            if (
                self.ders_bar.isVisible()
                and self.ders_bar.orientation == "horizontal"
                and self.ders_bar.dock_edge == "bottom"
                and (
                    self.ders_bar.geometry().right() >= fab_x - 8
                    or self.ders_bar.geometry().left() <= page_bar_right
                )
            ):
                dg = self.ders_bar.geometry()
                avail_w = max(460, fab_x - 10 - page_bar_right)
                if dg.width() > avail_w and hasattr(self, "page_bar"):
                    # Keep dock untruncated by floating page_bar cleanly above the bottom-left corner
                    pb_g = self.page_bar.geometry()
                    self.page_bar.setGeometry(pb_g.x(), max(top_y + 8, dg.y() - pb_g.height() - 10), pb_g.width(), pb_g.height())
                    avail_w = max(460, fab_x - 24)
                    new_w = min(dg.width(), avail_w)
                    new_x = 14 + max(0, (avail_w - new_w) // 2)
                else:
                    new_w = min(dg.width(), avail_w)
                    new_x = page_bar_right + max(0, (avail_w - new_w) // 2)
                self.ders_bar.setGeometry(new_x, dg.y(), new_w, dg.height())

        # Unmistakable restore pill when dock is collapsed
        if hasattr(self, "dock_restore_btn") and self.dock_restore_btn.isVisible():
            rw = max(138, self.dock_restore_btn.sizeHint().width() + 18)
            rh = 40
            if self.ders_bar.dock_edge == "left":
                rx, ry = 14, top_y + max(8, (h - top_y - rh) // 2)
            elif self.ders_bar.dock_edge == "right":
                rx, ry = max(14, w - rw - 14), top_y + max(8, (h - top_y - rh) // 2)
            elif self.ders_bar.dock_edge == "top":
                rx, ry = max(14, (w - rw) // 2), top_y + 6
            else:
                rx, ry = max(14, (w - rw) // 2), max(top_y + 8, h - rh - 16)
            self.dock_restore_btn.setGeometry(rx, ry, rw, rh)
            self.dock_restore_btn.raise_()

        if hasattr(self, "fullscreen_esc_toast") and self.fullscreen_esc_toast.isVisible():
            tw = self.fullscreen_esc_toast.sizeHint().width() + 28
            th = self.fullscreen_esc_toast.sizeHint().height() + 10
            self.fullscreen_esc_toast.setGeometry(max(12, (w - tw) // 2), 18, tw, th)
            self.fullscreen_esc_toast.raise_()

        if self._active_popover_name:
            self._position_active_popover()
            pop = self._popovers.get(self._active_popover_name)
            if pop is not None and pop.isVisible():
                pop.raise_()

        if hasattr(self, "air_cursor_overlay") and self.air_cursor_overlay.isVisible():
            self.air_cursor_overlay.raise_()
        if hasattr(self, "update_banner") and self.update_banner.isVisible():
            self._position_update_banner()

    def _settings_drawer_toggled(self, checked: bool):
        self.settings_drawer.setVisible(checked)
        self._sync_outside_click_filter()
        self._position_floating_settings()

    def _select_tool(self, tool_name: str):
        self._reset_gesture()
        if tool_name != "select":
            if hasattr(self.drawing, "clear_selection"):
                self.drawing.clear_selection()
            if getattr(self.board, "bg_image_selected", False):
                self.board.set_background_image_selected(False)
        if tool_name != "laser" and hasattr(self.board, "clear_laser"):
            self.board.clear_laser()
        self.drawing.tool = tool_name
        self.gesture.palm_eraser = self._effective_palm_eraser_enabled()
        if tool_name == "shape" and self.layout_mode == "odak":
            self.toolbar.open_panel = "shape"
            self.toolbar._rebuild()
        else:
            self.toolbar.close_popover()
        self._sync_controls_from_drawing()
        labels = {
            "pen": "Kalem seçildi.",
            "eraser": "Silgi seçildi.",
            "shape": "Şekil çizimi seçildi.",
            "select": "Seç & Taşı seçildi — çizime veya resme tıklayıp taşıyabilir, köşeden boyutlandırabilirsiniz.",
            "text": "Metin aracı seçildi — yazı eklemek için tahtada bir yere tıkla.",
            "laser": "Lazer İşaretçi seçildi — iz bırakmadan vurgulayın.",
        }
        self.statusBar().showMessage(labels.get(tool_name, ""))
        self.board.update()

    def _effective_palm_eraser_enabled(self) -> bool:
        if hasattr(self, "palm_eraser_check") and not bool(self.palm_eraser_check.isChecked()):
            return False
        if self.drawing.tool in ("select", "shape"):
            return False
        if getattr(self, "_two_hand_zoom", None) is not None and self._two_hand_zoom.active:
            return False
        if getattr(self, "_shape_zoom_active", False):
            return False
        return True

    def _finish_stroke_selection(self):
        if hasattr(self, "board"):
            self.board._selection_style_open = False
        if hasattr(self.drawing, "clear_selection"):
            self.drawing.clear_selection()
        self.board.update()

    def _on_board_selection_styled(self):
        if hasattr(self, "page_manager"):
            self.page_manager.snapshot_from(self.drawing, self.board)
        self.board.update()

    def _get_air_selection_action_btn(self, action_name: str) -> QPushButton:
        btn = self._air_sel_action_btns.get(action_name)
        if btn is None:
            btn = QPushButton(action_name, self)
            btn.hide()
            btn.clicked.connect(lambda _=False, act=action_name: self.board._apply_selection_style_action(act))
            self._air_sel_action_btns[action_name] = btn
        return btn

    def _delete_selected_strokes(self):
        fw = self.focusWidget()
        if isinstance(fw, (QLineEdit, QAbstractSpinBox, QTextEdit)) and fw.isVisible():
            return
        if self.board.bg_image is not None and self.board.bg_image_selected:
            self._clear_bg_image()
            self.page_manager.snapshot_from(self.drawing, self.board)
            return
        if not getattr(self.drawing, "selected_uids", None):
            return
        self.board._selection_style_open = False
        removed = self.drawing.delete_selected()
        if removed:
            self.page_manager.snapshot_from(self.drawing, self.board)
            if hasattr(self, "equation_panel"):
                self.equation_panel.sync_from_strokes(self.drawing.strokes)
            self.statusBar().showMessage(f"{removed} çizim silindi.")
            self.board.update()

    def _select_preset_color(self, hex_color: str):
        if self.drawing.tool == "select" and getattr(self.drawing, "selected_uids", None):
            self.drawing.color = hex_color
            if self.drawing.restyle_selected(color=hex_color):
                self.page_manager.snapshot_from(self.drawing, self.board)
            self._sync_controls_from_drawing()
            self.board.update()
            return
        self.drawing.finish()
        if getattr(self.board, "bg_image_selected", False):
            self.board.set_background_image_selected(False)
        self.drawing.color = hex_color
        if self.drawing.tool not in ("pen", "shape"):
            self.drawing.tool = "pen"
        self._sync_controls_from_drawing()
        self.board.update()

    def _set_pen_type(self, pen_type: str):
        self.drawing.finish()
        if getattr(self.board, "bg_image_selected", False):
            self.board.set_background_image_selected(False)
        self.drawing.tool = "pen"
        self.drawing.pen_type = pen_type
        self._sync_controls_from_drawing()
        self.board.update()

    def _update_camera_pill_state(self):
        active = self.session is not None and not self.paused and not self.closing
        self.camera_toggle.setStyleSheet("")
        if self.scan is not None:
            self.camera_toggle.setText("Taranıyor…")
            self.camera_toggle.setIcon(tool_icon("camera_video", "#94a3b8", 16))
            self.camera_toggle.setProperty("camState", "scan")
        elif active:
            self.camera_toggle.setText("Kamerayı Durdur")
            self.camera_toggle.setIcon(tool_icon("camera_video", "#ffffff", 16))
            self.camera_toggle.setIconSize(QSize(16, 16))
            self.camera_toggle.setProperty("camState", "on")
        else:
            has_dev = bool(self.camera_select.count())
            if has_dev:
                self.camera_toggle.setText("Kamerayı Başlat")
                cam_off_col = "#191919" if _normalize_ui_theme(self.ui_theme) == "notion_dark" else "#ffffff"
                self.camera_toggle.setIcon(tool_icon("camera_video", cam_off_col, 16))
                self.camera_toggle.setIconSize(QSize(16, 16))
                self.camera_toggle.setProperty("camState", "off")
            else:
                self.camera_toggle.setText("Kamera Kapalı")
                self.camera_toggle.setIcon(tool_icon("camera_video", "#94a3b8", 16))
                self.camera_toggle.setProperty("camState", "none")
        self.camera_toggle.style().unpolish(self.camera_toggle)
        self.camera_toggle.style().polish(self.camera_toggle)
        self.board.camera_pill_active = active
        if self.layout_mode == "odak":
            self.board.camera_status_pill = "Kamera açık" if active else "Kamera kapalı"
        else:
            self.board.camera_status_pill = None

    def _scan_cameras(self):
        if self.session is not None or self.scan is not None or self.closing:
            return
        self.refresh.setEnabled(False)
        self.camera_toggle.setEnabled(False)
        self.scan_cancel.clear()
        self._update_camera_pill_state()
        if hasattr(self, "onboarding_start_btn"):
            self.onboarding_start_btn.setEnabled(False)
            self.onboarding_start_btn.setText("Kamera aranıyor...")
            self.onboarding_subtitle.setText(
                "Kameran aranıyor, istersen hemen fareyle başlayabilirsin."
            )
            if self.onboarding_card.isVisible():
                self._position_onboarding_card()
        self.statusBar().showMessage("Kameralar taranıyor…")
        self.scan = Thread(target=self._probe, name="GeoAir-CameraScan", daemon=True)
        self.scan.start()
        self.display_timer.start()

    def _probe(self):
        try:
            self.scan_results.put((self.camera_lookup(self.scan_cancel), None))
        except Exception as error:
            self.scan_results.put(([], f"Kamera taraması başarısız: {error}"))

    def _finish_scan(self):
        try:
            devices, error = self.scan_results.get_nowait()
        except Empty:
            return
        previously_selected = self.camera_select.currentData()
        self.camera_select.blockSignals(True)
        self.camera_select.clear()
        matched_idx = -1
        for device in devices:
            self.camera_select.addItem(device.label, device)
            cur_idx = self.camera_select.count() - 1
            if previously_selected is not None and device == previously_selected:
                matched_idx = cur_idx
            elif (
                previously_selected is None
                and matched_idx < 0
                and self._saved_camera_index is not None
                and self._saved_camera_backend is not None
                and device.index == self._saved_camera_index
                and device.backend == self._saved_camera_backend
            ):
                matched_idx = cur_idx
        if matched_idx < 0 and devices:
            matched_idx = next(
                (i for i, dev in enumerate(devices) if dev.backend == "MSMF"),
                0,
            )
        if matched_idx >= 0:
            self.camera_select.setCurrentIndex(matched_idx)
        self.camera_select.blockSignals(False)
        self.scan = None
        self.refresh.setEnabled(True)
        self.camera_toggle.setEnabled(bool(devices))
        self._update_camera_pill_state()
        if hasattr(self, "onboarding_start_btn"):
            if devices:
                self.onboarding_start_btn.setEnabled(True)
                self.onboarding_start_btn.setText("Kamerayı Başlat")
                self.onboarding_subtitle.setText(
                    "Kameran hazır. Havada el hareketleriyle veya fareyle yazabilirsin."
                )
            else:
                self.onboarding_start_btn.setEnabled(False)
                self.onboarding_start_btn.setText("Kamera bulunamadı")
                self.onboarding_subtitle.setText(
                    "Kamera bulunamadı. Fareyle hemen çizime başlayabilirsin."
                )
            if self.onboarding_card.isVisible():
                self._position_onboarding_card()
        self.statusBar().showMessage(error or (
            "Kamera hazır. Açmak için düğmeye bas." if devices else
            "Kamera bulunamadı. Bağlantıyı ve Windows kamera iznini kontrol et."
        ))

    def _toggle_onboarding_tips(self, expanded: bool):
        if hasattr(self, "onboarding_tips_details"):
            self.onboarding_tips_details.setVisible(bool(expanded))
        if hasattr(self, "onboarding_tips_chevron"):
            self.onboarding_tips_chevron.setText("Gizle" if expanded else "Detaylar")
        if hasattr(self, "onboarding_tips_arrow"):
            active_theme = _normalize_ui_theme(self.ui_theme)
            arrow_hex = "#1D1D1F" if active_theme == "goodnotes_light" else ("#EBEBEA" if active_theme == "notion_dark" else "#F5F5F7")
            self.onboarding_tips_arrow.setPixmap(
                _render_onboarding_tip_icon("chevron_up" if expanded else "chevron_down", arrow_hex, 11)
            )
        if hasattr(self, "onboarding_card"):
            self.onboarding_card.adjustSize()
        self._position_onboarding_card()
        QTimer.singleShot(0, self, self._position_onboarding_card)

    def _update_onboarding_card_theme(self):
        if not hasattr(self, "onboarding_pinch_icon"):
            return
        active_theme = _normalize_ui_theme(self.ui_theme)
        if active_theme == "goodnotes_light":
            stroke_hex, accent_hex, tip_hex = "#1D1D1F", "#007AFF", "#6E6E73"
        elif active_theme == "notion_dark":
            stroke_hex, accent_hex, tip_hex = "#D4D3CE", "#D4D3CE", "#9B9A97"
        else:
            stroke_hex, accent_hex, tip_hex = "#E5E5EA", "#0A84FF", "#98989D"
        self.onboarding_pinch_icon.setPixmap(
            _render_onboarding_hand_pixmap("pinch", stroke_hex, accent_hex, 44)
        )
        self.onboarding_palm_icon.setPixmap(
            _render_onboarding_hand_pixmap("palm", stroke_hex, accent_hex, 44)
        )
        if hasattr(self, "_onboarding_tip_icons"):
            for tip_key, tip_lbl in self._onboarding_tip_icons.items():
                tip_lbl.setPixmap(_render_onboarding_tip_icon(tip_key, tip_hex, 14))
        if hasattr(self, "onboarding_tips_arrow"):
            arrow_hex = "#1D1D1F" if active_theme == "goodnotes_light" else ("#EBEBEA" if active_theme == "notion_dark" else "#F5F5F7")
            expanded = hasattr(self, "onboarding_tips_toggle") and self.onboarding_tips_toggle.isChecked()
            self.onboarding_tips_arrow.setPixmap(
                _render_onboarding_tip_icon("chevron_up" if expanded else "chevron_down", arrow_hex, 11)
            )
        self._update_calibration_card_theme()
        self._sync_gesture_mode_cards()

    def _update_calibration_card_theme(self):
        if not hasattr(self, "calibration_hand_preview"):
            return
        active_theme = _normalize_ui_theme(self.ui_theme)
        tip_hex = "#6E6E73" if active_theme == "goodnotes_light" else ("#9B9A97" if active_theme == "notion_dark" else "#98989D")
        self.calibration_hand_preview.set_theme(active_theme)
        if hasattr(self, "_calibration_intro_icons"):
            for tip_key, tip_lbl in self._calibration_intro_icons.items():
                tip_lbl.setPixmap(_render_onboarding_tip_icon(tip_key, tip_hex, 18))

    def _position_calibration_card(self):
        if not hasattr(self, "calibration_card") or not hasattr(self, "board"):
            return
        bw = self.board.width()
        if bw <= 0:
            bw = max(360, self._root.width() if hasattr(self, "_root") and self._root.width() > 0 else self.width())
        bh = self.board.height()
        if bh <= 0:
            bh = max(240, self._root.height() if hasattr(self, "_root") and self._root.height() > 0 else self.height())
        max_w = 500 if getattr(self, "_calibration_card_stage", "intro") == "intro" else 450
        card_w = min(max_w, max(320, bw - 32))
        if bw > 32 and card_w > bw - 16:
            card_w = bw - 16
        self.calibration_card.setFixedWidth(card_w)
        self.calibration_card.setMinimumHeight(0)
        self.calibration_card.setMaximumHeight(16777215)
        self.calibration_card.ensurePolished()
        lay = self.calibration_card.layout()
        if lay is not None:
            lay.invalidate()
            lay.activate()
            hfw = lay.heightForWidth(card_w) if lay.hasHeightForWidth() else -1
        else:
            hfw = -1
        card_h = hfw if hfw > 0 else self.calibration_card.sizeHint().height()
        card_h = max(120, card_h)
        self.calibration_card.resize(card_w, card_h)
        ox = max(8, (bw - card_w) // 2)
        if bw > card_w + 16:
            ox = min(ox, bw - card_w - 8)
        top_bound = 16
        if hasattr(self, "top_tools_bar") and self.top_tools_bar.isVisible():
            top_bound = max(top_bound, self.top_tools_bar.y() + self.top_tools_bar.height() + 16)
        if (
            hasattr(self, "ders_bar")
            and self.ders_bar.isVisible()
            and self.ders_bar.orientation == "horizontal"
            and self.ders_bar.dock_edge == "top"
        ):
            top_bound = max(top_bound, self.ders_bar.y() + self.ders_bar.height() + 16)

        oy = max(12, min(top_bound, max(12, bh - card_h - 14)))
        self.calibration_card.move(ox, oy)
        if not self.calibration_card.isHidden():
            self.calibration_card.raise_()

    def _update_calibration_card(
        self,
        stage: str,
        pct: int = 0,
        hand_detected: bool = False,
        summary: str = "",
        countdown: int = 0,
        pause_sec: int = 0,
        is_stable: bool = True,
    ):
        if not hasattr(self, "calibration_card"):
            return
        self._calibration_card_stage = stage
        pct_clamped = max(0, min(100, int(pct)))
        warn = False
        if stage == "intro":
            self.calibration_step_badge.setText("Hazırlık")
            self.calibration_countdown_lbl.hide()
            self.calibration_title.setText("El kalibrasyonu")
            self.calibration_subtitle.setText(
                "Doğru ölçüm için başlamadan önce şu adımlara dikkat et:"
            )
            self.calibration_intro_strip.show()
            self.calibration_progress_row.hide()
            self.calibration_hint.setText("")
            self.calibration_hint.hide()
            self.calibration_cancel_btn.setText("İptal")
            self.calibration_cancel_btn.show()
            self.calibration_start_btn.show()
            preview_mode = "cycle"
        elif stage == "countdown":
            sec = max(1, int(countdown))
            self.calibration_step_badge.setText("Hazırlık")
            self.calibration_countdown_lbl.setText(str(sec))
            self.calibration_countdown_lbl.show()
            self.calibration_title.setText(f"Hazırlan — {sec}")
            self.calibration_subtitle.setText(
                "Fareyi bırakıp elini kameranın ortasında açık tut."
            )
            self.calibration_intro_strip.hide()
            self.calibration_progress_row.hide()
            self.calibration_hint.setText("")
            self.calibration_hint.hide()
            self.calibration_cancel_btn.setText("İptal")
            self.calibration_cancel_btn.show()
            self.calibration_start_btn.hide()
            preview_mode = "open"
        elif stage == "open":
            self.calibration_step_badge.setText("Adım 1/2")
            self.calibration_countdown_lbl.hide()
            self.calibration_title.setText("Elini açık tut")
            self.calibration_subtitle.setText(
                "5 parmağını kameraya doğru açık tut ve kısa süre sabit bekle."
            )
            self.calibration_intro_strip.hide()
            self.calibration_progress_row.show()
            self.calibration_progress.setValue(pct_clamped)
            self.calibration_percent.setText(f"%{pct_clamped}")
            warn = not hand_detected
            if not hand_detected:
                hint_txt = "Elini kameraya göster"
            elif not is_stable and pct_clamped == 0:
                hint_txt = "Elini açık ve sabit tut..."
            else:
                hint_txt = "Sabit tut — ölçüm alınıyor…"
            self.calibration_hint.setText(hint_txt)
            self.calibration_hint.show()
            self.calibration_cancel_btn.setText("İptal")
            self.calibration_cancel_btn.show()
            self.calibration_start_btn.hide()
            preview_mode = "open"
        elif stage == "pinch":
            self.calibration_step_badge.setText("Adım 2/2")
            self.calibration_countdown_lbl.hide()
            self.calibration_title.setText("Parmaklarını birleştir (Çimdik)")
            if pause_sec > 0:
                self.calibration_subtitle.setText(
                    f"Şimdi parmaklarını birleştir… ({pause_sec} sn)"
                )
            else:
                self.calibration_subtitle.setText(
                    "Başparmak ve işaret parmağını birleştirip kısa süre tut."
                )
            self.calibration_intro_strip.hide()
            self.calibration_progress_row.show()
            self.calibration_progress.setValue(pct_clamped)
            self.calibration_percent.setText(f"%{pct_clamped}")
            warn = not hand_detected
            if not hand_detected:
                hint_txt = "Elini kameraya göster"
            elif pause_sec > 0:
                hint_txt = "Şimdi parmaklarını birleştir..."
            elif not is_stable or pct_clamped == 0:
                hint_txt = "Parmaklarını birleştirip sabit tut..."
            else:
                hint_txt = "Sabit tut — ölçüm alınıyor…"
            self.calibration_hint.setText(hint_txt)
            self.calibration_hint.show()
            self.calibration_cancel_btn.setText("İptal")
            self.calibration_cancel_btn.show()
            self.calibration_start_btn.hide()
            preview_mode = "pinch"
        elif stage == "done":
            self.calibration_step_badge.setText("Tamamlandı")
            self.calibration_countdown_lbl.hide()
            self.calibration_title.setText("Kalibrasyon tamamlandı — yazmaya hazırsın!")
            self.calibration_subtitle.setText(summary)
            self.calibration_intro_strip.hide()
            self.calibration_progress_row.show()
            self.calibration_progress.setValue(100)
            self.calibration_percent.setText("%100")
            self.calibration_hint.setText("")
            self.calibration_hint.hide()
            self.calibration_cancel_btn.hide()
            self.calibration_start_btn.hide()
            preview_mode = "done"
        else:
            self.calibration_step_badge.setText("Kamera gerekli")
            self.calibration_countdown_lbl.hide()
            self.calibration_title.setText("Kamera başlatılamadı")
            self.calibration_subtitle.setText(
                "Kalibrasyon için bir kamera bağlayıp üst çubuktan kamerayı başlat."
            )
            self.calibration_intro_strip.hide()
            self.calibration_progress_row.hide()
            self.calibration_hint.setText("")
            self.calibration_hint.hide()
            self.calibration_cancel_btn.setText("Kapat")
            self.calibration_cancel_btn.show()
            self.calibration_start_btn.hide()
            preview_mode = "open"
        if bool(self.calibration_hint.property("warn")) != warn:
            self.calibration_hint.setProperty("warn", warn)
            self.calibration_hint.style().unpolish(self.calibration_hint)
            self.calibration_hint.style().polish(self.calibration_hint)
        self._update_calibration_card_theme()
        self._sync_gesture_mode_cards()
        self.calibration_card.show()
        self.calibration_hand_preview.set_mode(preview_mode)
        self._position_calibration_card()

    def _hide_calibration_card(self):
        if hasattr(self, "_calibration_done_timer"):
            self._calibration_done_timer.stop()
        if hasattr(self, "calibration_hand_preview"):
            self.calibration_hand_preview.stop()
        if hasattr(self, "calibration_card"):
            self.calibration_card.hide()

    def _cancel_pinch_calibration(self):
        if hasattr(self, "_calibration_countdown_timer"):
            self._calibration_countdown_timer.stop()
        if hasattr(self, "_calibration_done_timer"):
            self._calibration_done_timer.stop()
        if hasattr(self, "calibration_hand_preview"):
            self.calibration_hand_preview.stop()
        was_active = (
            self._calibrator is not None
            or getattr(self, "_calibration_countdown_sec", 0) > 0
            or (hasattr(self, "calibration_card") and self.calibration_card.isVisible())
        )
        self._calibration_countdown_sec = 0
        self._calibrator = None
        if hasattr(self, "calibrate_btn"):
            self.calibrate_btn.setText("Elimi Tanı (Otomatik Ayar)")
        if hasattr(self, "calibration_card"):
            self.calibration_card.hide()
        if was_active:
            self.statusBar().showMessage("El kalibrasyonu iptal edildi.")

    def _position_onboarding_card(self):
        if not hasattr(self, "onboarding_card") or not hasattr(self, "board"):
            return
        bw = self.board.width()
        if bw <= 0:
            bw = max(360, self._root.width() if hasattr(self, "_root") and self._root.width() > 0 else self.width())
        bh = self.board.height()
        if bh <= 0:
            bh = max(240, self._root.height() if hasattr(self, "_root") and self._root.height() > 0 else self.height())
        card_w = min(520, max(320, bw - 32))
        if bw > 32 and card_w > bw - 16:
            card_w = bw - 16
        self.onboarding_card.setFixedWidth(card_w)
        self.onboarding_card.ensurePolished()
        if hasattr(self, "onboarding_tips_box") and self.onboarding_tips_box.layout() is not None:
            self.onboarding_tips_box.layout().invalidate()
            self.onboarding_tips_box.layout().activate()
        lay = self.onboarding_card.layout()
        if lay is not None:
            lay.invalidate()
            lay.activate()
        if lay is not None and lay.hasHeightForWidth():
            card_h = lay.heightForWidth(card_w)
        else:
            card_h = self.onboarding_card.sizeHint().height()
        card_h = max(120, int(card_h))
        ox = max(8, (bw - card_w) // 2)
        if bw > card_w + 16:
            ox = min(ox, bw - card_w - 8)
        top_bound = 16
        if hasattr(self, "top_tools_bar") and self.top_tools_bar.isVisible():
            top_bound = max(top_bound, self.top_tools_bar.y() + self.top_tools_bar.height() + 16)
        if (
            hasattr(self, "ders_bar")
            and self.ders_bar.isVisible()
            and self.ders_bar.orientation == "horizontal"
            and self.ders_bar.dock_edge == "top"
        ):
            top_bound = max(top_bound, self.ders_bar.y() + self.ders_bar.height() + 16)

        oy = max(12, min(top_bound, max(12, bh - card_h - 14)))
        self.onboarding_card.setGeometry(ox, oy, card_w, card_h)
        if not self.onboarding_card.isHidden():
            self.onboarding_card.raise_()
        if hasattr(self, "equation_panel") and self.equation_panel.isVisible():
            self.equation_panel.raise_()

    def _position_bottom_reach_prompt_card(self):
        if not hasattr(self, "bottom_reach_prompt_card") or not hasattr(self, "_root"):
            return
        w = max(320, self._root.width())
        h = max(240, self._root.height())
        card_w = min(420, max(280, w - 32))
        self.bottom_reach_prompt_card.setFixedWidth(card_w)
        lay = self.bottom_reach_prompt_card.layout()
        if lay is not None:
            lay.invalidate()
            lay.activate()
        card_h = (
            lay.heightForWidth(card_w)
            if (lay is not None and lay.hasHeightForWidth())
            else self.bottom_reach_prompt_card.sizeHint().height()
        )
        card_h = max(100, int(card_h))
        ox = max(12, (w - card_w) // 2)
        if hasattr(self, "top_tools_bar") and self.top_tools_bar.isVisible():
            oy = self.top_tools_bar.y() + self.top_tools_bar.height() + 14
        else:
            oy = (self.header_bar.height() if hasattr(self, "header_bar") and self.header_bar.isVisible() else 0) + 14
        oy = max(12, min(oy, max(12, h - card_h - 14)))
        self.bottom_reach_prompt_card.setGeometry(ox, oy, card_w, card_h)
        if self.bottom_reach_prompt_card.isVisible():
            self.bottom_reach_prompt_card.raise_()

    def _maybe_show_bottom_reach_prompt(self):
        if (
            getattr(self, "closing", False)
            or not hasattr(self, "bottom_reach_prompt_card")
            or getattr(self, "_bottom_reach_prompt_seen", False)
            or not bool(getattr(self.gesture, "bottom_reach_crop", False))
            or getattr(self.board, "board_mode", None) != "camera"
            or (hasattr(self, "onboarding_card") and self.onboarding_card.isVisible())
        ):
            return
        self._position_bottom_reach_prompt_card()
        self.bottom_reach_prompt_card.show()
        self.bottom_reach_prompt_card.raise_()

    def _accept_bottom_reach_prompt(self):
        self._bottom_reach_prompt_seen = True
        self._save_user_settings()
        if hasattr(self, "bottom_reach_prompt_card"):
            self.bottom_reach_prompt_card.hide()

    def _dismiss_bottom_reach_prompt(self):
        self._bottom_reach_prompt_seen = True
        if hasattr(self, "bottom_reach_crop_check"):
            self.bottom_reach_crop_check.setChecked(False)
        self._save_user_settings()
        if hasattr(self, "bottom_reach_prompt_card"):
            self.bottom_reach_prompt_card.hide()

    def _position_clear_confirm_card(self):
        if not hasattr(self, "clear_confirm_card") or not hasattr(self, "_root"):
            return
        w = max(320, self._root.width())
        h = max(240, self._root.height())
        self.clear_confirm_card.adjustSize()
        cw = self.clear_confirm_card.sizeHint().width()
        ch = self.clear_confirm_card.sizeHint().height()
        ox = max(12, (w - cw) // 2)
        if hasattr(self, "top_tools_bar") and self.top_tools_bar.isVisible():
            oy = self.top_tools_bar.y() + self.top_tools_bar.height() + 14
        elif hasattr(self, "header_bar") and self.header_bar.isVisible():
            oy = self.header_bar.height() + 14
        else:
            oy = 16
        oy = max(12, min(oy, max(12, h - ch - 14)))
        self.clear_confirm_card.setGeometry(ox, oy, cw, ch)
        if self.clear_confirm_card.isVisible():
            self.clear_confirm_card.raise_()

    def _show_clear_confirm_card(self):
        if not hasattr(self, "clear_confirm_card"):
            return
        if self.clear_confirm_card.isVisible():
            return
        self._close_all_popovers()
        self._position_clear_confirm_card()
        self.clear_confirm_card.show()
        self.clear_confirm_card.raise_()
        if hasattr(self, "_clear_confirm_timer"):
            self._clear_confirm_timer.start(6000)

    def _confirm_double_open_clear(self):
        if hasattr(self, "_clear_confirm_timer"):
            self._clear_confirm_timer.stop()
        if hasattr(self, "clear_confirm_card"):
            self.clear_confirm_card.hide()
        self._clear()
        self.statusBar().showMessage("Tahta temizlendi (Geri Al / Ctrl+Z ile döndürebilirsin)")

    def _cancel_double_open_clear(self):
        if hasattr(self, "_clear_confirm_timer"):
            self._clear_confirm_timer.stop()
        if hasattr(self, "clear_confirm_card"):
            self.clear_confirm_card.hide()

    def _position_update_banner(self):
        if not hasattr(self, "update_banner") or not hasattr(self, "_root"):
            return
        w = max(320, self._root.width())
        h = max(240, self._root.height())
        self.update_banner.adjustSize()
        uw = self.update_banner.sizeHint().width()
        uh = self.update_banner.sizeHint().height()
        if hasattr(self, "top_tools_bar") and self.top_tools_bar.isVisible():
            oy = self.top_tools_bar.y() + self.top_tools_bar.height() + 10
        elif hasattr(self, "header_bar") and self.header_bar.isVisible():
            oy = self.header_bar.height() + 10
        else:
            oy = 14
        right_edge = w - 16
        if hasattr(self, "settings_drawer") and self.settings_drawer.isVisible():
            right_edge = min(right_edge, self.settings_drawer.x() - 12)
        ox = max(12, right_edge - uw)
        oy = max(12, min(oy, max(12, h - uh - 14)))
        self.update_banner.setGeometry(ox, oy, uw, uh)
        if self.update_banner.isVisible():
            self.update_banner.raise_()

    def _start_auto_update_check(self):
        if getattr(self, "closing", False):
            return
        self._start_update_check(manual=False)

    def _check_for_updates_manual(self):
        self._start_update_check(manual=True)

    def _start_update_check(self, *, manual: bool):
        if getattr(self, "closing", False):
            return
        if self._update_worker is not None and self._update_worker.isRunning():
            return
        if manual:
            if hasattr(self, "check_updates_btn"):
                self.check_updates_btn.setEnabled(False)
            self.statusBar().showMessage("Güncellemeler kontrol ediliyor…")
        worker = UpdateCheckWorker(manual=manual, parent=self)
        worker.finished_check.connect(self._on_update_check_finished)
        worker.finished.connect(self._on_update_worker_finished)
        self._update_worker = worker
        worker.start()

    def _on_update_worker_finished(self):
        worker = self._update_worker
        self._update_worker = None
        if worker is not None:
            worker.deleteLater()

    def _on_update_check_finished(self, info: UpdateInfo | None, manual: bool):
        if hasattr(self, "check_updates_btn"):
            self.check_updates_btn.setEnabled(True)
        if getattr(self, "closing", False):
            return
        if info is not None:
            if manual or info.tag != self._dismissed_update_version:
                self._show_update_banner(info)
        elif manual:
            self.statusBar().showMessage(f"GeoAir Studio güncel (v{APP_VERSION}).")

    def _show_update_banner(self, info: UpdateInfo):
        self._update_info = info
        if hasattr(self, "update_banner_label"):
            self.update_banner_label.setText(f"Yeni sürüm hazır: {info.tag}")
        if hasattr(self, "update_banner"):
            self._position_update_banner()
            self.update_banner.show()
            self.update_banner.raise_()

    def _open_update_download(self):
        if self._update_info is not None and self._update_info.url:
            QDesktopServices.openUrl(QUrl(self._update_info.url))

    def _dismiss_update_banner(self):
        if self._update_info is not None:
            self._dismissed_update_version = self._update_info.tag
            self._save_user_settings()
        if hasattr(self, "update_banner"):
            self.update_banner.hide()

    def _sync_onboarding_card_visibility(self):
        if not hasattr(self, "onboarding_card"):
            return
        should_show = (
            not self._onboarding_dismissed
            and self.board.show_onboarding_hint
            and not self.drawing.strokes
            and not self.drawing.has_active
        )
        self.onboarding_card.setVisible(should_show)
        if should_show:
            self._position_onboarding_card()
            self.onboarding_card.raise_()
            if hasattr(self, "equation_panel") and self.equation_panel.isVisible():
                self.equation_panel.raise_()

    def _dismiss_onboarding_card(self):
        self._onboarding_dismissed = True
        self.board.show_onboarding_hint = False
        if hasattr(self, "onboarding_card"):
            self.onboarding_card.hide()

    def _onboarding_primary_clicked(self):
        self._dismiss_onboarding_card()
        if self.session is None and self.camera_select.currentData() is not None:
            self._start_camera()

    def _onboarding_use_mouse_only(self):
        self._dismiss_onboarding_card()
        self._session_mouse_only = True
        idx = self.input_mode_select.findData("pointer_only")
        if idx >= 0 and self.input_mode_select.currentIndex() != idx:
            prev_loading = self._loading_settings
            self._loading_settings = True
            try:
                self.input_mode_select.setCurrentIndex(idx)
            finally:
                self._loading_settings = prev_loading
        if self.session is not None and not self.paused and not self.closing:
            self._stop_camera()

    def _toggle_camera(self):
        if self.session is None:
            self._start_camera()
        else:
            self._stop_camera()

    def _start_camera(self):
        device = self.camera_select.currentData()
        if not device or self.closing:
            return
        try:
            require_model(self.model_path)
        except FileNotFoundError as error:
            self.statusBar().showMessage(str(error))
            return
        if self.input_mode == "pointer_only":
            idx = self.input_mode_select.findData("hybrid")
            if idx >= 0:
                self.input_mode_select.setCurrentIndex(idx)
            else:
                self.input_mode = "hybrid"
        if not self._air_control_enabled:
            if hasattr(self, "ders_air_btn"):
                self.ders_air_btn.setChecked(True)
            else:
                self._toggle_air_control(True)
        self.metrics.reset()
        self._reset_gesture()
        self.paused = False
        self.format_seen = None
        self._frame_synced = False
        requested = CameraFormat(CAMERA_SIZES[self.size_select.currentIndex()], self.profile.camera_fps)
        self.session = self.pipeline_factory(CameraEngine(device, requested), self.profile.tracking_width,
                                             self.model_path, self.metrics)
        if hasattr(self.session, "set_dominant_hand"):
            self.session.set_dominant_hand(self.dominant_hand, mirror_handedness=False)
        if hasattr(self.session, "set_tracking_mode"):
            self.session.set_tracking_mode(self.gesture.mode)
        self.session.start()
        self.display_timer.start()
        self.refresh.setEnabled(False)
        self.camera_toggle.setEnabled(True)
        self._dismiss_onboarding_card()
        self.board.live_status_text = "Kamera açılıyor…"
        self.board.live_status_color = "#38bdf8"
        self._update_camera_pill_state()
        self.statusBar().showMessage("Kamera ve el takip modeli açılıyor…")

    def _stop_camera(self, restart=False):
        if self._calibrator is not None or (
            hasattr(self, "calibration_card") and self.calibration_card.isVisible()
        ):
            self._cancel_pinch_calibration()
        self.pending_restart = restart
        self._reset_gesture()
        self.paused = True
        self.session.shutdown()
        self.camera_toggle.setEnabled(False)
        self._update_camera_pill_state()
        self.board.set_frame(None)
        self.board.live_status_text = None
        self._palm_erasing_now = False
        self._palm_ui_lock_until_ns = 0
        self.board.palm_erasing = False
        self.board.effective_eraser_radius = None
        if self.session is not None and hasattr(self.session, "set_stroke_lock"):
            self.session.set_stroke_lock(False)
        self._frame_synced = False
        self.board.update()
        self.statusBar().showMessage("Kamera kapatılıyor…")

    def _profile_changed(self, *_):
        self.size_select.blockSignals(True)
        self.size_select.setCurrentIndex(CAMERA_SIZES.index(self.profile.camera_size))
        self.size_select.blockSignals(False)
        self.display_timer.setInterval(round(1000 / self.profile.display_fps))
        self._sync_camera_quality_buttons()
        self._save_user_settings()
        self._configuration_changed()

    def _configuration_changed(self, *_):
        dev = self.camera_select.currentData()
        if dev is not None:
            self._saved_camera_index = dev.index
            self._saved_camera_backend = dev.backend
        self._save_user_settings()
        if self.session is not None and not self.closing and (not self.paused or self.pending_restart):
            self._stop_camera(restart=True)
        else:
            self._reset_gesture()

    def _gesture_hint(self) -> str:
        if self.input_mode == "pointer_only":
            return "Yalnızca Fare/Kalem modu aktif."
        if self.gesture.mode == "index":
            return "Yazmak için yalnızca işaret parmağını açık tut."
        return "Yazmak için başparmakla işaret parmağını birleştir."

    def _input_mode_changed(self, *_):
        mode = self.input_mode_select.currentData()
        if not mode:
            return
        self.input_mode = mode
        if not self._loading_settings:
            self._session_mouse_only = False
            self._persisted_input_mode = mode
        self._reset_gesture()
        if self.session is not None:
            self.session.output.drain()
        self._save_user_settings()
        self.statusBar().showMessage(f"Giriş kaynağı: {INPUT_MODE_LABELS[mode]} · {self._gesture_hint()}")
        self._sync_onboarding_card_visibility()
        self.board.update()

    def _cycle_input_mode(self):
        idx = (INPUT_MODES.index(self.input_mode) + 1) % len(INPUT_MODES)
        self.input_mode_select.setCurrentIndex(idx)

    def _position_equation_panel(self):
        pw = self.equation_panel.width()
        y = 54 if self.layout_mode == "odak" else 14
        if (
            hasattr(self, "top_tools_bar")
            and self.top_tools_bar.isVisible()
            and hasattr(self, "board")
            and hasattr(self, "_root")
        ):
            tb_bottom_board = self.board.mapFrom(
                self._root,
                QPoint(0, self.top_tools_bar.y() + self.top_tools_bar.height()),
            ).y()
            y = max(y, tb_bottom_board + 8)
        max_h = max(240, self.board.height() - y - 16)
        ph = min(self.equation_panel.sizeHint().height(), max_h)
        x = max(12, self.board.width() - pw - 16)
        self.equation_panel.setGeometry(x, y, pw, ph)

    def _toggle_equation_panel(self):
        if self.equation_panel.isVisible():
            self.equation_panel.hide()
        else:
            self.equation_panel.apply_theme(_normalize_ui_theme(self.ui_theme))
            self.equation_panel.show()
            self._position_equation_panel()
            self.equation_panel.raise_()
            self.equation_panel.input_edit.setFocus()

    def _toggle_roi_mode(self):
        self.roi_mode = not self.roi_mode
        self.board.roi_mode = self.roi_mode
        self._roi_anchor = None
        self._roi_hand_active = False
        self.board.roi_rect = None
        if hasattr(self, "equation_panel"):
            self.equation_panel.set_roi_active(self.roi_mode)
        if self.roi_mode:
            if not self.equation_panel.isVisible():
                self._toggle_equation_panel()
            if self.equation_panel.keypad_toggle_btn.isChecked():
                self.equation_panel.keypad_toggle_btn.setChecked(False)
            self.equation_panel.set_status("Tahtadaki denklemin etrafına fare veya el ile kutu çizin.")
            self.statusBar().showMessage("OCR Alan Seçimi aktif: denklemin etrafına kutu çizin.")
        else:
            self.statusBar().showMessage("OCR Alan Seçimi iptal edildi.")
        self.board.update()

    def _ensure_axes_guide(self):
        idx = GUIDE_ORDER.index("axes")
        self.guide_select.setCurrentIndex(idx)

    def _toggle_axes_guide(self):
        if self.board.guide == "axes":
            target = getattr(self, "_prev_guide_before_axes", "none")
            if target == "axes" or target not in GUIDE_ORDER:
                target = "none"
            self.guide_select.setCurrentIndex(GUIDE_ORDER.index(target))
        else:
            self._prev_guide_before_axes = self.board.guide
            self.guide_select.setCurrentIndex(GUIDE_ORDER.index("axes"))

    def _on_keypoints_toggled(self, checked: bool):
        self._resample_plotted_graphs()
        self.board.update()
        self.statusBar().showMessage(
            "Grafik kök / tepe noktaları gösteriliyor."
            if checked
            else "Grafik kök / tepe noktaları gizlendi."
        )

    def _run_roi_ocr(self, roi_rect: tuple[float, float, float, float]):
        if self.closing:
            return
        x0, y0, x1, y1 = roi_rect
        if abs(x1 - x0) < 12.0 or abs(y1 - y0) < 12.0:
            self.equation_panel.set_status("Seçilen alan çok küçük; biraz daha büyük bir kutu çizin.")
            return
        roi_kind = self.drawing.classify_roi(roi_rect)
        if roi_kind == "graph_only":
            msg = (
                "Bu alan yalnızca çizilmiş grafik içeriyor; lütfen tahtaya elle yazdığın "
                "denklemi seç."
            )
            if not self.equation_panel.isVisible():
                self._toggle_equation_panel()
            self.equation_panel.set_status(msg)
            self.statusBar().showMessage(msg)
            return
        if roi_kind == "empty":
            msg = "Seçilen alanda el yazısı bulunamadı; lütfen denklemin etrafını seçin."
            if not self.equation_panel.isVisible():
                self._toggle_equation_panel()
            self.equation_panel.set_status(msg)
            self.statusBar().showMessage(msg)
            return

        bw = render_handwriting_roi_bw(self.drawing.strokes, roi_rect)
        if self._ocr_worker is not None:
            self._pending_ocr_image = bw
            return
        self._start_ocr(bw)

    def _start_ocr(self, bw):
        self.equation_panel.set_status("Yerel OCR çalışıyor…")
        self._ocr_worker = OcrWorker(bw, parent=self)
        self._ocr_worker.finished_ocr.connect(self._on_ocr_finished)
        self._ocr_worker.finished.connect(self._on_ocr_thread_finished)
        self._ocr_worker.start()

    def _on_ocr_thread_finished(self):
        self._ocr_worker.deleteLater()
        self._ocr_worker = None
        if self.closing:
            self.close()
        elif self._pending_ocr_image is not None:
            image = self._pending_ocr_image
            self._pending_ocr_image = None
            self._start_ocr(image)

    def _on_ocr_finished(self, result):
        if self.closing or self._pending_ocr_image is not None or self.sender() is not self._ocr_worker:
            return
        if not self.equation_panel.isVisible():
            self._toggle_equation_panel()
        if result.ok and result.text:
            self.equation_panel.set_equation_text(result.text, result.message)
        else:
            self.equation_panel.set_status(result.message)
        self.statusBar().showMessage(result.message)

    def _format_graph_label(self, fn_name: str, raw_expr: str, params: dict[str, float] | None = None) -> str:
        pretty_rhs = format_pretty_math(raw_expr)
        base = pretty_rhs if "=" in raw_expr else f"{fn_name} = {pretty_rhs}"
        if params:
            p_str = ", ".join(f"{k}={v:.1f}" for k, v in params.items())
            return f"{base}  [{p_str}]"
        return base

    def _compute_key_point_tuples(self, parsed) -> list[tuple[tuple[float, float], str, str]]:
        if not getattr(self.equation_panel, "show_key_points", True):
            return []
        try:
            pts = analyze_function_key_points(parsed, self.math_coords)
        except Exception:
            return []
        return [(self.math_coords.math_to_board(kp.x, kp.y), kp.label, kp.kind) for kp in pts]

    def _plot_equation(self, raw_text: str):
        param_names = detect_parameters(raw_text)
        params = self.equation_panel.default_param_values(param_names) if param_names else {}
        try:
            if params:
                parsed, _ = parse_parametric_equation(raw_text, params)
            else:
                parsed = parse_equation(raw_text)
        except EquationParseError as error:
            self.equation_panel.set_status(str(error))
            self.statusBar().showMessage(str(error))
            return

        try:
            branches = sample_equation(parsed, self.math_coords)
        except Exception as error:
            msg = f"Grafik hesaplanamadı: {error}"
            self.equation_panel.set_status(msg)
            self.statusBar().showMessage(msg)
            return
        if not branches:
            msg = "Bu aralıkta çizilebilir reel nokta bulunamadı."
            self.equation_panel.set_status(msg)
            self.statusBar().showMessage(msg)
            return

        anchor = branches[0][len(branches[0]) // 2]
        for pt in branches[0]:
            if 120.0 <= pt[0] <= BOARD_SIZE[0] - 240.0 and 48.0 <= pt[1] <= BOARD_SIZE[1] - 48.0:
                anchor = pt
                break
        fn_name, graph_color = self.equation_panel.next_function_meta()
        label_text = self._format_graph_label(fn_name, parsed.raw, params)
        kp_tuples = self._compute_key_point_tuples(parsed)
        added = self.drawing.add_graph_strokes(
            branches,
            label=label_text,
            label_point=(anchor[0] + 10.0, anchor[1] - 10.0),
            color=graph_color,
            width=max(3, min(5, self.drawing.width)),
            time_ns=perf_counter_ns(),
            key_points=kp_tuples,
        )
        if not added:
            msg = "Grafiğin tüm dalları için yer yok. Belge sınırı 40.000 nokta."
            self.equation_panel.set_status(msg)
            self.statusBar().showMessage(msg)
            return
        if self.board.guide in ("none", "grid"):
            self._ensure_axes_guide()

        self.equation_panel.add_plotted_entry(
            fn_name=fn_name,
            pretty_expr=label_text,
            raw_expr=parsed.raw,
            color=graph_color,
            stroke_uids=[s.uid for s in added],
            params=params,
            graph_id=getattr(added[0], "graph_id", None),
        )
        self._dismiss_onboarding_card()
        self.equation_panel.input_edit.clear()
        extra = f" · {len(kp_tuples)} özel nokta" if kp_tuples else ""
        if params:
            extra += " · canlı sürgü aktif"
        self.equation_panel.set_status(f"Çizildi: {label_text}{extra}")
        self.statusBar().showMessage(f"Grafik çizildi: {label_text}{extra}")
        self.board.update()

    def _update_parametric_equation(self, entry_id: str, params: dict):
        entry = self.equation_panel.get_entry(entry_id)
        if entry is None:
            return
        try:
            parsed, _ = parse_parametric_equation(entry["raw_expr"], params)
        except EquationParseError:
            return
        try:
            branches = sample_equation(parsed, self.math_coords)
        except Exception as error:
            msg = f"Grafik güncellenemedi: {error}"
            self.equation_panel.set_status(msg)
            self.statusBar().showMessage(msg)
            return
        if not branches:
            return
        anchor = branches[0][len(branches[0]) // 2]
        for pt in branches[0]:
            if 120.0 <= pt[0] <= BOARD_SIZE[0] - 240.0 and 48.0 <= pt[1] <= BOARD_SIZE[1] - 48.0:
                anchor = pt
                break
        label_text = self._format_graph_label(entry["fn_name"], entry["raw_expr"], params)
        kp_tuples = self._compute_key_point_tuples(parsed)
        added = self.drawing.replace_strokes_silent(
            entry["stroke_uids"],
            branches,
            label=label_text,
            label_point=(anchor[0] + 10.0, anchor[1] - 10.0),
            color=entry["color"],
            width=max(3, min(5, self.drawing.width)),
            time_ns=perf_counter_ns(),
            key_points=kp_tuples,
            graph_id=entry.get("graph_id"),
        )
        if added:
            self.equation_panel.update_entry_strokes(entry_id, [s.uid for s in added])
            self.board.update()

    def _delete_graph_strokes(self, uids):
        removed = self.drawing.delete_strokes_by_uids(uids)
        if removed:
            self.equation_panel.set_status("Grafik tahtadan silindi (Ctrl+Z ile geri alınabilir).")
            self.statusBar().showMessage("Grafik silindi")
            self.board.update()

    def _recolor_graph_strokes(self, uids, color: str):
        changed = self.drawing.recolor_strokes_by_uids(uids, color)
        if changed:
            self.equation_panel.set_status("Grafik rengi güncellendi.")
            self.statusBar().showMessage(f"Grafik rengi değiştirildi: {color}")
            self.board.update()

    def _palm_eraser_radius(self) -> int:
        return int(self.drawing.eraser_radius)

    def _handle_drawing_event(self, event: PenEvent):
        if event.kind == "begin":
            self._dismiss_onboarding_card()
            if hasattr(self, "settings_drawer") and self.settings_drawer.isVisible():
                self.settings_toggle.setChecked(False)
        self._palm_erasing_now = bool(event.eraser and event.kind in ("begin", "point"))
        self.board.palm_erasing = self._palm_erasing_now
        palm_r = self._palm_eraser_radius()
        self.board.effective_eraser_radius = (
            float(palm_r) if self._palm_erasing_now else None
        )
        if event.eraser:
            prev_tool = self.drawing.tool
            self.drawing.tool = "eraser"
            try:
                limit = self.drawing.handle(event, self.gesture.thresholds[0])
            finally:
                self.drawing.tool = prev_tool
        elif self.drawing.tool == "laser":
            if event.kind in ("begin", "point") and event.point is not None:
                self.board.add_laser_point(event.point, event.time_ns)
            return
        else:
            limit = self.drawing.handle(event, self.gesture.thresholds[0])
            if (
                event.kind == "end"
                and getattr(self.drawing, "selected_uids", None)
                and hasattr(self, "board")
                and self.board.isVisible()
            ):
                self.board.setFocus()
        if limit is None:
            return
        if limit == "stroke_limit":
            msg = "Çizgi 4.096 noktada tamamlandı. Devam etmek için yeni bir çizgi başlatın."
        else:
            msg = "Belge sınırı 40.000 nokta. Yer açmak için çizimleri silebilirsiniz."
        self.statusBar().showMessage(msg)
        if self.statusBar().isHidden():
            QToolTip.showText(self.board.mapToGlobal(self.board.rect().center()), msg, self.board)

    def _handle_pointer_event(
        self,
        phase: str,
        board_point: tuple[float, float],
        is_stylus_eraser: bool,
        time_ns: int,
    ):
        if self.input_mode == "camera_only":
            return
        if phase == "begin" and hasattr(self, "settings_drawer") and self.settings_drawer.isVisible():
            self.settings_toggle.setChecked(False)
            return
        if self.roi_mode:
            if phase == "begin":
                self._roi_anchor = board_point
                self.board.roi_rect = (*board_point, *board_point)
                self.board.update()
            elif phase == "point" and self._roi_anchor is not None:
                self.board.roi_rect = (*self._roi_anchor, *board_point)
                self.board.update()
            elif phase == "end" and self._roi_anchor is not None:
                rect = (*self._roi_anchor, *board_point)
                self._roi_anchor = None
                self.board.roi_rect = None
                self.roi_mode = self.board.roi_mode = False
                if hasattr(self, "equation_panel"):
                    self.equation_panel.set_roi_active(False)
                self._run_roi_ocr(rect)
                self.board.update()
            return

        # Text tool: single click places a multi-line note at board_point
        if self.drawing.tool == "text":
            if phase == "begin":
                self._prompt_add_text(board_point)
            return

        # Prevent conflict if camera hand tracking currently owns an active stroke
        if self.gesture.active and self.drawing.has_active and not self._pointer_active:
            return

        if phase == "begin":
            self._pointer_active = True
            if self._active_popover_name:
                self._close_all_popovers()
            if self.toolbar.open_panel is not None:
                self.toolbar.close_popover()
            if is_stylus_eraser and self.drawing.tool != "eraser":
                self._pointer_saved_tool = self.drawing.tool
                self.drawing.tool = "eraser"
            self._handle_drawing_event(PenEvent("begin", time_ns, board_point, None, opening=False))
            self.board.drawing_active = self.drawing.tool != "pointer"
            self.board.update()
        elif phase == "point" and self._pointer_active:
            self._handle_drawing_event(PenEvent("point", time_ns, board_point, None, opening=False))
            self.board.update()
        elif phase == "end" and self._pointer_active:
            self._handle_drawing_event(PenEvent("end", time_ns, board_point, None, opening=False))
            self._pointer_active = False
            if self._pointer_saved_tool is not None:
                self.drawing.tool = self._pointer_saved_tool
                self._pointer_saved_tool = None
            self.board.drawing_active = False
            self.board.update()

    def _board_to_root(self, board_point: tuple[float, float] | None) -> QPoint | None:
        if board_point is None or not hasattr(self, "board") or not hasattr(self, "_root"):
            return None
        bw = max(1, self.board.width())
        bh = max(1, self.board.height())
        window = Fit.inside(BOARD_SIZE, (bw, bh))
        wx = window.x + (board_point[0] / BOARD_SIZE[0]) * window.width
        wy = window.y + (board_point[1] / BOARD_SIZE[1]) * window.height
        return self.board.mapTo(self._root, QPoint(round(wx), round(wy)))

    def _find_button_near(self, container: QWidget, root_pt: QPoint) -> QAbstractButton | None:
        if isinstance(container, QAbstractButton):
            return container if (container.isVisible() and container.isEnabled()) else None
        local = container.mapFrom(self._root, root_pt)
        for dx, dy in ((0, 0), (-8, 0), (8, 0), (0, -8), (0, 8)):
            w = container.childAt(QPoint(local.x() + dx, local.y() + dy))
            while w is not None and w is not container:
                if isinstance(w, QAbstractButton) and w.isVisible() and w.isEnabled():
                    return w
                w = w.parentWidget()
        return None

    def _air_button_at_board_point(
        self, board_point: tuple[float, float] | None
    ) -> tuple[QAbstractButton | None, bool, QPoint | None]:
        if getattr(self.drawing, 'has_active', False):
            return None, False, None
        root_pt = self._board_to_root(board_point)
        if root_pt is None:
            return None, False, None
        # 1. Floating clear-confirmation capsule (front-most, +8 px expanded hit-box on buttons)
        if hasattr(self, "clear_confirm_card") and self.clear_confirm_card.isVisible():
            cc = self.clear_confirm_card
            for cbtn in (self.clear_confirm_ok_btn, self.clear_confirm_cancel_btn):
                if cbtn.isVisible() and cbtn.isEnabled():
                    b_orig = cbtn.mapTo(self._root, QPoint(0, 0))
                    b_rect = QRectF(b_orig.x() - 8, b_orig.y() - 8, cbtn.width() + 16, cbtn.height() + 16)
                    if b_rect.contains(QPointF(root_pt)):
                        return cbtn, True, root_pt
            cc_orig = cc.mapTo(self._root, QPoint(0, 0)) if cc.parentWidget() is not self._root else cc.pos()
            if QRectF(cc_orig.x() - 4, cc_orig.y() - 4, cc.width() + 8, cc.height() + 8).contains(QPointF(root_pt)):
                return None, True, root_pt
        # 2. Board-painted bg_image action capsule ("✓ Tamam, Üzerine Yaz" / "✕ Resmi Kaldır", +8 px hit-box)
        if (
            board_point is not None
            and hasattr(self, "board")
            and self.board.bg_image_selected
            and self.board.bg_image is not None
        ):
            bg_pt = QPointF(board_point[0], board_point[1])
            for act_name, act_rect in self.board._bg_action_rects().items():
                if act_rect.adjusted(-8.0, -8.0, 8.0, 8.0).contains(bg_pt):
                    proxy = self._air_bg_done_btn if act_name == "done" else self._air_bg_clear_btn
                    return proxy, True, root_pt
        # 2b. Board-painted stroke selection action capsule ("✓ Tamam" · "🎨 Stil" · "✕ Sil" + mini style strip, +8 px hit-box)
        if (
            board_point is not None
            and hasattr(self, "board")
            and getattr(self.drawing, "selected_uids", None)
        ):
            sel_act = self.board._hit_selection_action(board_point, pad=8.0)
            if sel_act is not None:
                if sel_act == "done":
                    proxy = self._air_sel_done_btn
                elif sel_act == "delete":
                    proxy = self._air_sel_delete_btn
                else:
                    proxy = self._get_air_selection_action_btn(sel_act)
                return proxy, True, root_pt
        containers: list[QWidget] = []
        # Check front-to-back in z-order
        if self._active_popover_name and self._active_popover_name != "lesson_timer":
            pop = self._popovers.get(self._active_popover_name)
            if pop is not None and pop.isVisible():
                containers.append(pop)
        for pop_key in ("env", "guide", "media", "export"):
            pop = self._popovers.get(pop_key)
            if pop is not None and pop.isVisible() and pop not in containers:
                containers.append(pop)
        for pop_attr in ("env_pop", "guide_pop", "media_pop", "export_pop"):
            pop = getattr(self, pop_attr, None)
            if pop is not None and pop.isVisible() and pop not in containers:
                containers.append(pop)
        # Floating top tools island, f(x) panel, bottom drawing dock & page controls respond to air-dwell;
        # header_bar, settings_drawer, onboarding_card and fullscreen_fab stay mouse-only.
        dock_names = (
            "equation_panel",
            "top_tools_bar",
            "ders_bar",
            "dock_restore_btn",
            "page_bar",
            "page_drawer",
        )
        for name in dock_names:
            w = getattr(self, name, None)
            if w is not None and w.isVisible():
                containers.append(w)
        for container in containers:
            origin = container.mapTo(self._root, QPoint(0, 0)) if container.parentWidget() is not self._root else container.pos()
            rect = QRectF(origin.x() - 2, origin.y() - 2, container.width() + 4, container.height() + 4)
            if rect.contains(QPointF(root_pt)):
                btn = self._find_button_near(container, root_pt)
                return btn, True, root_pt
        return None, False, root_pt

    def _set_air_hover_button(self, btn: QAbstractButton | None):
        if btn is self._air_hover_btn:
            return
        prev = self._air_hover_btn
        self._air_hover_btn = btn
        if prev is not None:
            prev.setProperty("airHover", False)
            prev.style().unpolish(prev)
            prev.style().polish(prev)
            prev.update()
        if btn is not None:
            btn.setProperty("airHover", True)
            btn.style().unpolish(btn)
            btn.style().polish(btn)
            btn.update()

    def _clear_air_dock_hover(self):
        self._set_air_hover_button(None)
        self._air_dwell_start_ns = None
        self._air_dwell_fired = False
        self.board.air_dwell_progress = 0.0
        if hasattr(self, "air_cursor_overlay"):
            self.air_cursor_overlay.set_state(None)

    @staticmethod
    def _slider_value_from_x(slider: QSlider, local_x: float) -> int:
        if hasattr(slider, "_value_from_x") and callable(slider._value_from_x):
            return int(slider._value_from_x(float(local_x)))
        lo = int(slider.minimum())
        hi = int(slider.maximum())
        w = max(1.0, float(slider.width()))
        frac = max(0.0, min(1.0, float(local_x) / w))
        return lo + int(round(frac * (hi - lo)))

    def _air_slider_candidates(self) -> list[QSlider]:
        sliders: list[QSlider] = []
        for sl_attr in ("dock_width_slider", "dock_thickness_slider", "eraser_size_slider"):
            sl = getattr(self, sl_attr, None)
            if sl is not None and sl.isVisible():
                sliders.append(sl)
        eq = getattr(self, "equation_panel", None)
        if eq is not None and eq.isVisible():
            for sl in eq.findChildren(QSlider):
                if sl.isVisible() and sl not in sliders:
                    sliders.append(sl)
        return sliders

    def _reset_gesture(self, discard_inflight: bool = True):
        self.gesture.reset()
        if not self._pointer_active:
            self.drawing.finish()
        self._toolbar_captured = False
        self._air_drag_slider = None
        if getattr(self, "_air_bg_dragging", False):
            self._air_bg_dragging = False
            if hasattr(self, "board"):
                self.board.end_bg_drag()
        if getattr(self, "_shape_zoom_active", False):
            self.drawing.commit_selection_transform()
            self._shape_zoom_active = False
            self._shape_zoom_scale = 1.0
            self._shape_zoom_angle = 0.0
            if hasattr(self, "board"):
                self.board.two_hand_zoom_text = ""
        self._roi_hand_active = False
        self.toolbar.clear_hover()
        self._clear_air_dock_hover()
        if discard_inflight:
            self.accept_from = perf_counter_ns()
        self.last_observation_wall_ns = None
        self._frame_synced = False
        self._palm_erasing_now = False
        self._palm_ui_lock_until_ns = 0
        self.board.palm_erasing = False
        self.board.effective_eraser_radius = None
        if self.session is not None and hasattr(self.session, "set_stroke_lock"):
            self.session.set_stroke_lock(False)
        self.board.drawing_active = False
        self.board.pinch_closeness = 0.0
        self.board.cursor = self.board.raw_cursor = self.board.observation = None
        self.board.update()

    def _handle_air_bg_image_event(self, event: PenEvent) -> bool:
        """Handle air-gesture selection, drag, resize and action pills for background images."""
        if event.eraser:
            return False
        if event.kind == "begin":
            if event.point is None:
                return False
            if self.board.bg_image_selected:
                bg_act = self.board._hit_bg_action(event.point, pad=8.0)
                if bg_act == "done":
                    self.board.set_background_image_selected(False)
                    self._toolbar_captured = True
                    return True
                if bg_act == "clear":
                    self._clear_bg_image()
                    self._toolbar_captured = True
                    return True
                if self.drawing.tool == "select" and self.board.begin_bg_drag(event.point):
                    if hasattr(self.drawing, "clear_selection"):
                        self.drawing.clear_selection()
                    self._air_bg_dragging = True
                    self._toolbar_captured = True
                    return True
                self.board.set_background_image_selected(False)
                return False
            if (
                self.drawing.tool == "select"
                and self.board.bg_image is not None
                and self.board.bg_image_rect is not None
                and self.board.begin_bg_drag(event.point)
            ):
                if hasattr(self.drawing, "clear_selection"):
                    self.drawing.clear_selection()
                self._air_bg_dragging = True
                self._toolbar_captured = True
                return True
            return False
        if event.kind == "point":
            if self._air_bg_dragging:
                if event.point is not None:
                    self.board.update_bg_drag(event.point)
                return True
            return False
        if event.kind == "end":
            if self._air_bg_dragging:
                self._air_bg_dragging = False
                self._toolbar_captured = False
                self.board.end_bg_drag()
                return True
            return False
        return False

    def _build_settings_payload(self) -> dict:
        return {
            "pinch_start": round(self.pinch_start_spin.value(), 3),
            "pinch_end": round(self.pinch_end_spin.value(), 3),
            "sensitivity": round(self.sensitivity.value(), 3),
            "min_cutoff": round(self.cutoff.value(), 3),
            "beta": round(self.beta.value(), 4),
            "active_margin": round(self.active_margin_spin.value(), 3),
            "z_weight": round(self.z_weight_spin.value(), 3),
            "palm_eraser": bool(self.palm_eraser_check.isChecked()),
            "double_open_clear": bool(self.double_open_clear_check.isChecked()),
            "dismissed_update_version": sanitize_dismissed_update_version(getattr(self, "_dismissed_update_version", DEFAULT_DISMISSED_UPDATE_VERSION)),
            "mirror": bool(self.mirror.isChecked()),
            "gesture_mode": self.gesture.mode,
            "dominant_hand": self.dominant_hand,
            "input_mode": (
                self._persisted_input_mode
                if getattr(self, "_session_mouse_only", False)
                else self.input_mode
            ),
            "ui_theme": _normalize_ui_theme(self.ui_theme),
            "theme_chosen": bool(getattr(self, "_theme_chosen", False)),
            "board_mode": self.board.board_mode,
            "guide": self.board.guide,
            "guide_scale": round(self.board.guide_scale, 2),
            "show_unit_circle_angles": bool(getattr(self.board, "show_unit_circle_angles", True)),
            "dock_edge": getattr(self.ders_bar, "dock_edge", "bottom"),
            "dock_collapsed": bool(self._dock_collapsed),
            "dock_show_labels": bool(getattr(self, "_dock_show_labels", True)),
            "aero_glass": bool(getattr(self, "aero_glass", DEFAULT_AERO_GLASS)),
            "bottom_reach_crop": bool(self.bottom_reach_crop_check.isChecked()),
            "bottom_reach_prompt_seen": bool(getattr(self, "_bottom_reach_prompt_seen", DEFAULT_BOTTOM_REACH_PROMPT_SEEN)),
            "camera_bg_mode": sanitize_camera_bg_mode(getattr(self, "_camera_bg_mode", DEFAULT_CAMERA_BG_MODE)),
            "live_status_dismissed": bool(self.board.live_status_dismissed),
            "record_mic": bool(getattr(self, "_record_mic_enabled", False)),
            "record_quality": sanitize_record_quality(getattr(self, "_record_quality", None)),
            "record_clean_audio": bool(getattr(self, "_record_clean_audio", True)),
            "record_mic_device": sanitize_record_mic_device(getattr(self, "_record_mic_device", "")),
            "record_keep_mp3": bool(getattr(self, "_record_keep_mp3", False)),
            "record_include_ui": bool(getattr(self, "_record_include_ui", False)),
            "custom_preset": dict(getattr(self, "_custom_preset", self._snapshot_custom_preset())),
            "profile": self.profile.name,
            "camera_index": (self.camera_select.currentData().index if self.camera_select.currentData() is not None else self._saved_camera_index),
            "camera_backend": (self.camera_select.currentData().backend if self.camera_select.currentData() is not None else self._saved_camera_backend),
        }

    def _flush_user_settings(self):
        if hasattr(self, "_settings_save_timer") and self._settings_save_timer.isActive():
            self._settings_save_timer.stop()
        if getattr(self, "_loading_settings", False) or self.settings_path is None:
            return
        save_settings(self._build_settings_payload(), self.settings_path)

    def _save_user_settings(self, *, debounce: bool = False):
        if getattr(self, "_loading_settings", False) or self.settings_path is None:
            return
        if debounce and hasattr(self, "_settings_save_timer"):
            self._settings_save_timer.start()
            return
        self._flush_user_settings()

    def _update_live_ratio_label(self):
        if self.gesture.last_ratio is None:
            self.live_ratio_label.setText("Canlı pinch: —")
        else:
            fist_tag = " [Yumruk]" if self.gesture.last_fist else ""
            s_th, e_th = self.gesture.thresholds
            self.live_ratio_label.setText(
                f"Canlı pinch: {self.gesture.last_ratio:.3f} (Baş≤{s_th:.2f} / Bırak≥{e_th:.2f}){fist_tag}"
            )

    def _gesture_mode_changed(self, *_):
        mode = self.gesture_mode_select.currentData()
        if not mode:
            return
        self._reset_gesture()
        if self.session is not None:
            self.session.output.drain()
        self.gesture.mode = mode
        if self.session is not None and hasattr(self.session, "set_tracking_mode"):
            self.session.set_tracking_mode(mode)
        self._sync_gesture_mode_cards()
        self._save_user_settings()
        if mode == "index":
            self.statusBar().showMessage(
                "Çizim Jesti: Tek Parmak — yalnızca işaret parmağını açık tutarak çiz."
            )
        else:
            self.statusBar().showMessage(
                "Çizim Jesti: Çimdik (Pinch) — başparmakla işaret parmağını birleştirerek çiz."
            )

    def _snapshot_custom_preset(self) -> dict[str, float]:
        return sanitize_custom_preset({
            "pinch_start": self.pinch_start_spin.value(),
            "pinch_end": self.pinch_end_spin.value(),
            "sensitivity": self.sensitivity.value(),
            "min_cutoff": self.cutoff.value(),
            "beta": self.beta.value(),
            "active_margin": self.active_margin_spin.value(),
            "z_weight": self.z_weight_spin.value(),
        })

    def _gesture_settings(self, *_):
        self._reset_gesture()
        if self.session is not None:
            self.session.output.drain()
        start_val = self.pinch_start_spin.value()
        end_val = self.pinch_end_spin.value()
        if end_val < start_val + 0.04:
            end_val = round(min(0.60, start_val + 0.04), 2)
            self.pinch_end_spin.blockSignals(True)
            self.pinch_end_spin.setValue(end_val)
            self.pinch_end_spin.blockSignals(False)
        self.gesture.pinch_start = start_val
        self.gesture.pinch_end = end_val
        self.gesture.mirror = self.board.mirror = self.mirror.isChecked()
        if self.session is not None and hasattr(self.session, "set_dominant_hand"):
            self.session.set_dominant_hand(self.dominant_hand, mirror_handedness=False)
        self.gesture.sensitivity = self.sensitivity.value()
        self.gesture.filter.min_cutoff = self.cutoff.value()
        self.gesture.filter.beta = self.beta.value()
        self.gesture.active_margin = self.active_margin_spin.value()
        self.board.active_margin = self.gesture.active_margin
        self.gesture.z_weight = self.z_weight_spin.value()
        self.gesture.palm_eraser = self._effective_palm_eraser_enabled()
        self.gesture.double_open_clear = bool(self.double_open_clear_check.isChecked())
        self.gesture.bottom_reach_crop = bool(self.bottom_reach_crop_check.isChecked())
        self.board.bottom_reach_crop = self.gesture.bottom_reach_crop
        self.board.update()
        sender_widget = self.sender()
        if (
            not getattr(self, "_applying_preset", False)
            and not getattr(self, "_loading_settings", False)
            and sender_widget not in (
                self.mirror,
                self.palm_eraser_check,
                self.double_open_clear_check,
                self.bottom_reach_crop_check,
            )
        ):
            self._custom_preset = self._snapshot_custom_preset()
        self._sync_simple_gesture_controls()
        self._save_user_settings()
        self._update_live_ratio_label()


    def _update_dock_width_dot(self, dot_color: str):
        if not hasattr(self, "_dock_width_dot"):
            return
        pm = QPixmap(20, 20)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = max(2.4, min(8.2, 2.0 + (self.drawing.width / 24.0) * 6.5))
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(dot_color))
        p.drawEllipse(QPointF(10.0, 10.0), r, r)
        p.end()
        self._dock_width_dot.setPixmap(pm)

    @staticmethod
    def _make_surface_preview_icon(kind: str, light: bool = False) -> QIcon:
        w, h = 68, 36
        pm = QPixmap(w * 2, h * 2)
        pm.setDevicePixelRatio(2.0)
        pm.fill(Qt.GlobalColor.transparent)
        p = QPainter(pm)
        p.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        card_bg = QColor("#f8fafc") if light else QColor("#181c24")
        card_border = QColor("#cbd5e1") if light else QColor("#2c3340")
        minor_grid = QColor("#cbd5e1") if light else QColor(148, 163, 184, 52)
        major_grid = QColor("#94a3b8") if light else QColor(148, 163, 184, 92)
        axis_blue = QColor("#2563eb") if light else QColor("#60a5fa")
        coral_margin = QColor("#f87171") if light else QColor(248, 113, 113, 155)

        if kind == "pip_board":
            p.setPen(QPen(card_border, 1.1))
            p.setBrush(card_bg)
            p.drawRoundedRect(1, 1, w - 2, h - 2, 7, 7)
            # Subtle hand skeleton hint in center
            p.setPen(QPen(major_grid, 1.1))
            p.drawLine(28, 28, 24, 15)
            p.drawLine(28, 28, 30, 12)
            p.drawLine(28, 28, 36, 15)
            p.drawLine(28, 28, 20, 21)
            # Mini PiP camera box at bottom-right
            p.setPen(QPen(axis_blue, 1.1))
            p.setBrush(QColor("#0f172a"))
            p.drawRoundedRect(w - 22, h - 15, 18, 11, 3, 3)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(axis_blue)
            p.drawEllipse(w - 15, h - 11, 4, 4)
        elif kind == "camera":
            p.setPen(QPen(QColor("#475569"), 1.1))
            p.setBrush(QColor("#111827"))
            p.drawRoundedRect(1, 1, w - 2, h - 2, 7, 7)
            p.setPen(QPen(QColor("#38bdf8"), 1.6))
            p.setBrush(QColor("#0b1220"))
            p.drawEllipse(w // 2 - 8, h // 2 - 8, 16, 16)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor("#38bdf8"))
            p.drawEllipse(w // 2 - 3, h // 2 - 3, 6, 6)
        elif kind == "chalkboard_green":
            p.setPen(QPen(QColor("#2b4c3d"), 1.2))
            p.setBrush(QColor("#162b22"))
            p.drawRoundedRect(1, 1, w - 2, h - 2, 7, 7)
            p.setPen(QPen(QColor("#e2e8f0"), 1.5))
            p.drawLine(14, 14, 38, 14)
            p.setPen(QPen(QColor("#a7f3d0"), 1.4))
            p.drawLine(14, 22, 50, 22)
        elif kind == "chalkboard_dark":
            p.setPen(QPen(QColor("#2c303a"), 1.2))
            p.setBrush(QColor("#0f1115"))
            p.drawRoundedRect(1, 1, w - 2, h - 2, 7, 7)
            p.setPen(QPen(QColor("#facc15"), 1.5))
            p.drawLine(14, 14, 38, 14)
            p.setPen(QPen(QColor("#60a5fa"), 1.5))
            p.drawLine(14, 22, 48, 22)
        elif kind == "none":
            p.setPen(QPen(card_border, 1.1))
            p.setBrush(card_bg)
            p.drawRoundedRect(1, 1, w - 2, h - 2, 7, 7)
        elif kind == "grid":
            p.setPen(QPen(card_border, 1.1))
            p.setBrush(card_bg)
            p.drawRoundedRect(1, 1, w - 2, h - 2, 7, 7)
            for idx, gx in enumerate(range(10, w - 4, 8), start=1):
                p.setPen(QPen(major_grid if idx % 3 == 0 else minor_grid, 0.9))
                p.drawLine(gx, 3, gx, h - 3)
            for idx, gy in enumerate(range(8, h - 3, 8), start=1):
                p.setPen(QPen(major_grid if idx % 2 == 0 else minor_grid, 0.9))
                p.drawLine(3, gy, w - 3, gy)
        elif kind == "ruled":
            p.setPen(QPen(card_border, 1.1))
            p.setBrush(card_bg)
            p.drawRoundedRect(1, 1, w - 2, h - 2, 7, 7)
            p.setPen(QPen(minor_grid, 0.95))
            for gy in (9, 15, 21, 27):
                p.drawLine(3, gy, w - 3, gy)
            p.setPen(QPen(coral_margin, 1.2))
            p.drawLine(14, 3, 14, h - 3)
        elif kind == "axes":
            p.setPen(QPen(card_border, 1.1))
            p.setBrush(card_bg)
            p.drawRoundedRect(1, 1, w - 2, h - 2, 7, 7)
            p.setPen(QPen(minor_grid, 0.75))
            for gx in range(10, w - 4, 8):
                p.drawLine(gx, 3, gx, h - 3)
            for gy in range(8, h - 3, 8):
                p.drawLine(3, gy, w - 3, gy)
            cx, cy = w // 2, h // 2
            p.setPen(QPen(axis_blue, 1.5))
            p.drawLine(6, cy, w - 7, cy)
            p.drawLine(cx, 5, cx, h - 5)
            # Tiny crisp arrowheads
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(axis_blue)
            ax = QPainterPath()
            ax.moveTo(w - 4.5, cy)
            ax.lineTo(w - 9.0, cy - 2.6)
            ax.lineTo(w - 9.0, cy + 2.6)
            ax.closeSubpath()
            p.drawPath(ax)
            ay = QPainterPath()
            ay.moveTo(cx, 3.5)
            ay.lineTo(cx - 2.6, 8.0)
            ay.lineTo(cx + 2.6, 8.0)
            ay.closeSubpath()
            p.drawPath(ay)
            # Subtle ticks
            p.setPen(QPen(axis_blue, 1.0))
            for dx in (-16, -8, 8, 16):
                p.drawLine(cx + dx, cy - 2, cx + dx, cy + 2)
            for dy in (-8, 8):
                p.drawLine(cx - 2, cy + dy, cx + 2, cy + dy)
        elif kind == "dots":
            p.setPen(QPen(card_border, 1.1))
            p.setBrush(card_bg)
            p.drawRoundedRect(1, 1, w - 2, h - 2, 7, 7)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(major_grid)
            for gx in range(9, w - 5, 8):
                for gy in range(7, h - 4, 8):
                    p.drawEllipse(QPointF(gx, gy), 1.2, 1.2)
        elif kind == "isometric":
            p.setPen(QPen(card_border, 1.1))
            p.setBrush(card_bg)
            p.drawRoundedRect(1, 1, w - 2, h - 2, 7, 7)
            p.setPen(QPen(minor_grid, 0.85))
            for x in range(8, w - 4, 12):
                p.drawLine(x, 3, x, h - 3)
            for off in range(-h, w + h, 14):
                p.drawLine(off, h - 3, off + int(h * 1.7), 3)
                p.drawLine(off, 3, off + int(h * 1.7), h - 3)
        elif kind == "unit_circle":
            p.setPen(QPen(card_border, 1.1))
            p.setBrush(card_bg)
            p.drawRoundedRect(1, 1, w - 2, h - 2, 7, 7)
            cx, cy, r = w // 2, h // 2, 12
            p.setPen(QPen(minor_grid, 0.85))
            p.drawLine(6, cy, w - 6, cy)
            p.drawLine(cx, 4, cx, h - 4)
            p.drawLine(cx - 9, cy - 9, cx + 9, cy + 9)
            p.drawLine(cx - 9, cy + 9, cx + 9, cy - 9)
            p.setPen(QPen(axis_blue, 1.5))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawEllipse(cx - r, cy - r, r * 2, r * 2)
        elif kind == "lightboard":
            p.setPen(QPen(QColor("#334155"), 1.1))
            p.setBrush(QColor("#0a0a0d"))
            p.drawRoundedRect(1, 1, w - 2, h - 2, 7, 7)
            p.setPen(QPen(QColor("#22d3ee"), 2.0))
            p.drawLine(14, 18, 54, 18)
        elif kind == "chroma_green":
            p.setPen(QPen(QColor("#15803d"), 1.2))
            p.setBrush(QColor("#16a34a"))
            p.drawRoundedRect(1, 1, w - 2, h - 2, 7, 7)
        elif kind == "chroma_blue":
            p.setPen(QPen(QColor("#1d4ed8"), 1.2))
            p.setBrush(QColor("#2563eb"))
            p.drawRoundedRect(1, 1, w - 2, h - 2, 7, 7)
        p.end()
        return QIcon(pm)
    @staticmethod
    def _friendly_pinch_label(value: float) -> str:
        if value < 0.24:
            return "Sıkı"
        if value <= 0.37:
            return "Normal"
        return "Kolay"

    def _scroll_advanced_settings_into_view(self):
        if getattr(self, "closing", False) or not hasattr(self, "_settings_scroll"):
            return
        if not self.advanced_toggle.isChecked() or not self.controls.isVisible():
            return
        self._settings_scroll.ensureWidgetVisible(self.controls, 0, 24)
        self._settings_scroll.ensureWidgetVisible(self.advanced_toggle, 0, 12)

    def _advanced_settings_toggled(self, checked: bool):
        self.settings_drawer.setUpdatesEnabled(False)
        try:
            self.controls.setVisible(checked)
            if hasattr(self, "img_card"):
                self.img_card.setVisible(checked)
            self.advanced_toggle.setText("Gelişmiş Ayarlar ▴" if checked else "Gelişmiş Ayarlar ▾")
            if not checked and self.developer_toggle.isChecked():
                self.developer_toggle.setChecked(False)
            if hasattr(self, "_settings_drawer_layout"):
                self._settings_drawer_layout.activate()
            if hasattr(self, "_settings_drawer_content"):
                self._settings_drawer_content.adjustSize()
        finally:
            self.settings_drawer.setUpdatesEnabled(True)
        self.settings_drawer.repaint()
        if checked and hasattr(self, "_settings_scroll"):
            self._scroll_advanced_settings_into_view()
            QTimer.singleShot(0, self, self._scroll_advanced_settings_into_view)

    def _select_quick_board_mode(self, mode: str):
        idx = self.board_mode_select.findData(mode)
        if idx >= 0:
            self.board_mode_select.setCurrentIndex(idx)
        self._sync_quick_surface_buttons()
        QTimer.singleShot(250, self, self._maybe_show_bottom_reach_prompt)

    def _toggle_unit_circle_angles(self, checked: bool):
        self.board.set_unit_circle_angles(checked)
        for _cb_name in ('_pop_uc_angles_check', 'settings_uc_angles_check'):
            _cb = getattr(self, _cb_name, None)
            if _cb is not None and _cb.isChecked() != bool(checked):
                _cb.blockSignals(True)
                _cb.setChecked(bool(checked))
                _cb.blockSignals(False)
        self._save_user_settings()
        self.statusBar().showMessage(
            "Birim çember açıları gösteriliyor." if checked else "Birim çember açıları gizlendi."
        )

    def _select_quick_guide(self, guide: str):
        idx = self.guide_select.findData(guide)
        if idx >= 0:
            self.guide_select.setCurrentIndex(idx)
        self._sync_quick_surface_buttons()

    def _sync_quick_surface_buttons(self):
        if hasattr(self, "quick_board_btns"):
            for key, btn in self.quick_board_btns.items():
                btn.blockSignals(True)
                btn.setChecked(self.board.board_mode == key)
                btn.blockSignals(False)
        if hasattr(self, "quick_guide_btns"):
            for key, btn in self.quick_guide_btns.items():
                btn.blockSignals(True)
                btn.setChecked(self.board.guide == key)
                btn.blockSignals(False)
        if hasattr(self, "_pop_env_buttons"):
            for key, btn in self._pop_env_buttons.items():
                btn.blockSignals(True)
                btn.setChecked(self.board.board_mode == key)
                btn.blockSignals(False)
        if hasattr(self, "_pop_env_hint"):
            self._pop_env_hint.setText(f"ℹ {BOARD_MODE_HINTS.get(self.board.board_mode, '')}")
        if hasattr(self, "settings_uc_angles_check"):
            is_uc_s = (self.board.guide == "unit_circle")
            self.settings_uc_angles_check.setVisible(is_uc_s)
            self.settings_uc_angles_check.blockSignals(True)
            self.settings_uc_angles_check.setChecked(bool(self.board.show_unit_circle_angles))
            self.settings_uc_angles_check.blockSignals(False)
        if hasattr(self, "_pop_uc_angles_check"):
            is_uc = (self.board.guide == "unit_circle")
            self._pop_uc_angles_check.setVisible(is_uc)
            self._pop_uc_angles_check.blockSignals(True)
            self._pop_uc_angles_check.setChecked(bool(self.board.show_unit_circle_angles))
            self._pop_uc_angles_check.blockSignals(False)
            if "guide" in getattr(self, "_popovers", {}) and self._popovers["guide"].isVisible():
                self._popovers["guide"].adjustSize()
                self._position_active_popover()
        if hasattr(self, "_pop_guide_buttons"):
            for key, btn in self._pop_guide_buttons.items():
                btn.blockSignals(True)
                btn.setChecked(self.board.guide == key)
                btn.blockSignals(False)
        self._sync_camera_bg_controls()
        self._sync_camera_quality_buttons()
        if hasattr(self, "equation_panel"):
            self.equation_panel.set_axes_active(self.board.guide == "axes")

    def _sync_camera_quality_buttons(self):
        if not hasattr(self, "_pop_camera_quality_buttons"):
            return
        cur_profile = getattr(getattr(self, "profile", None), "name", DEFAULT_PROFILE)
        for key, btn in self._pop_camera_quality_buttons.items():
            btn.blockSignals(True)
            btn.setChecked(key == cur_profile)
            btn.blockSignals(False)

    def _select_camera_quality_profile(self, profile_key: str):
        if not hasattr(self, "profile_select"):
            return
        idx = self.profile_select.findData(profile_key)
        if idx < 0:
            return
        if self.profile_select.currentIndex() != idx:
            self.profile_select.setCurrentIndex(idx)
        else:
            self._sync_camera_quality_buttons()
        self.statusBar().showMessage(f"Kamera kalitesi: {PROFILE_LABELS.get(profile_key, profile_key)}")

    def _sync_camera_bg_controls(self):
        cur = sanitize_camera_bg_mode(getattr(self, "_camera_bg_mode", DEFAULT_CAMERA_BG_MODE))
        if hasattr(self, "camera_bg_select"):
            idx = self.camera_bg_select.findData(cur)
            if idx >= 0:
                self.camera_bg_select.blockSignals(True)
                self.camera_bg_select.setCurrentIndex(idx)
                self.camera_bg_select.blockSignals(False)
        if hasattr(self, "_pop_camera_bg_buttons"):
            for key, btn in self._pop_camera_bg_buttons.items():
                btn.blockSignals(True)
                btn.setChecked(key == cur)
                btn.blockSignals(False)

    def _camera_bg_combo_changed(self, *_):
        if not hasattr(self, "camera_bg_select"):
            return
        mode = self.camera_bg_select.currentData()
        if mode is not None:
            self._set_camera_bg_mode(mode)

    def _set_camera_bg_mode(self, mode: str):
        norm = sanitize_camera_bg_mode(mode)
        self._camera_bg_mode = norm
        if hasattr(self, "board"):
            self.board.set_camera_bg_mode(norm)
        self._sync_camera_bg_controls()
        self._sync_camera_quality_buttons()
        if hasattr(self, "equation_panel"):
            self.equation_panel.set_axes_active(self.board.guide == "axes")

    def _sync_camera_quality_buttons(self):
        if not hasattr(self, "_pop_camera_quality_buttons"):
            return
        cur_profile = getattr(getattr(self, "profile", None), "name", DEFAULT_PROFILE)
        for key, btn in self._pop_camera_quality_buttons.items():
            btn.blockSignals(True)
            btn.setChecked(key == cur_profile)
            btn.blockSignals(False)

    def _select_camera_quality_profile(self, profile_key: str):
        if not hasattr(self, "profile_select"):
            return
        idx = self.profile_select.findData(profile_key)
        if idx < 0:
            return
        if self.profile_select.currentIndex() != idx:
            self.profile_select.setCurrentIndex(idx)
        else:
            self._sync_camera_quality_buttons()
        self.statusBar().showMessage(f"Kamera kalitesi: {PROFILE_LABELS.get(profile_key, profile_key)}")
        self._save_user_settings()
        seg = getattr(getattr(self, "board", None), "segmenter", None)
        if norm != "off" and seg is not None and not seg.available:
            self.statusBar().showMessage(
                "Kamera arka plan modeli bulunamadı; normal kamera görüntüsü gösteriliyor."
            )
        else:
            self.statusBar().showMessage(f"Kamera arka planı: {CAMERA_BG_MODE_LABELS[norm]}")

    def _select_gesture_mode_btn(self, mode: str):
        idx = self.gesture_mode_select.findData(mode)
        if idx >= 0:
            self.gesture_mode_select.setCurrentIndex(idx)

    def _select_dominant_hand_btn(self, mode: str):
        idx = self.dominant_hand_select.findData(mode)
        if idx >= 0:
            self.dominant_hand_select.setCurrentIndex(idx)

    def _dominant_hand_changed(self, *_):
        mode = normalize_dominant_hand(self.dominant_hand_select.currentData())
        self.dominant_hand = mode
        for dh_mode, btn in self.dominant_hand_buttons.items():
            btn.blockSignals(True)
            btn.setChecked(dh_mode == mode)
            btn.blockSignals(False)
        if self.session is not None and hasattr(self.session, "set_dominant_hand"):
            self.session.set_dominant_hand(mode, mirror_handedness=False)
        self._save_user_settings()
        self.statusBar().showMessage(f"Baskın El: {DOMINANT_HAND_LABELS[mode]}")

    _SMOOTH_SLIDER_PRESETS: dict[int, tuple[str, float, float]] = {
        1: ("Çok Hızlı", 2.50, 0.080),
        2: ("Hızlı", 1.80, 0.060),
        3: ("Dengeli", 0.85, 0.030),
        4: ("Yumuşak", 0.68, 0.022),
        5: ("Çok Düzgün", 0.45, 0.015),
    }

    @classmethod
    def _nearest_smooth_slider_level(cls, cutoff_val: float, beta_val: float) -> tuple[int, str]:
        best_lvl = 3
        best_lbl = cls._SMOOTH_SLIDER_PRESETS[3][0]
        best_dist = float("inf")
        for lvl, (lbl, c, b) in cls._SMOOTH_SLIDER_PRESETS.items():
            dist = ((cutoff_val - c) / 0.35) ** 2 + ((beta_val - b) / 0.05) ** 2
            if dist < best_dist:
                best_dist = dist
                best_lvl = lvl
                best_lbl = lbl
        return best_lvl, best_lbl

    @staticmethod
    def _builtin_preset_values(key: str) -> dict[str, float]:
        _label, cutoff_val, beta_val = SMOOTHING_PRESETS[key]
        return {
            "pinch_start": DEFAULT_PINCH_START,
            "pinch_end": DEFAULT_PINCH_END,
            "sensitivity": 1.00,
            "min_cutoff": cutoff_val,
            "beta": beta_val,
            "active_margin": 0.00,
            "z_weight": 0.00,
        }

    def _set_gesture_spinboxes(self, values: dict[str, float]):
        spinners = (
            (self.pinch_start_spin, values["pinch_start"]),
            (self.pinch_end_spin, values["pinch_end"]),
            (self.sensitivity, values["sensitivity"]),
            (self.cutoff, values["min_cutoff"]),
            (self.beta, values["beta"]),
            (self.active_margin_spin, values["active_margin"]),
            (self.z_weight_spin, values["z_weight"]),
        )
        for widget, _val in spinners:
            widget.blockSignals(True)
        try:
            for widget, val in spinners:
                widget.setValue(val)
        finally:
            for widget, _val in spinners:
                widget.blockSignals(False)

    def _match_builtin_smoothing_preset(self) -> str:
        start_val = self.pinch_start_spin.value()
        end_val = self.pinch_end_spin.value()
        sens_val = self.sensitivity.value()
        cutoff_val = self.cutoff.value()
        beta_val = self.beta.value()
        margin_val = self.active_margin_spin.value()
        z_val = self.z_weight_spin.value()
        for key in SMOOTHING_PRESETS:
            p = self._builtin_preset_values(key)
            if (
                abs(start_val - p["pinch_start"]) < 0.005
                and abs(end_val - p["pinch_end"]) < 0.005
                and abs(sens_val - p["sensitivity"]) < 0.005
                and abs(cutoff_val - p["min_cutoff"]) < 0.015
                and abs(beta_val - p["beta"]) < 0.002
                and abs(margin_val - p["active_margin"]) < 0.005
                and abs(z_val - p["z_weight"]) < 0.005
            ):
                return key
        return "custom"

    def _sync_simple_gesture_controls(self):
        cutoff_val = self.cutoff.value()
        beta_val = self.beta.value()
        slider_lvl, slider_lbl = self._nearest_smooth_slider_level(cutoff_val, beta_val)
        self.smooth_slider.blockSignals(True)
        self.smooth_slider.setValue(slider_lvl)
        self.smooth_slider.blockSignals(False)
        self.smooth_slider_label.setText(slider_lbl)

        matched_preset = self._match_builtin_smoothing_preset()
        preset_idx = self.smooth_preset_select.findData(matched_preset)
        if preset_idx >= 0 and self.smooth_preset_select.currentIndex() != preset_idx:
            self.smooth_preset_select.blockSignals(True)
            self.smooth_preset_select.setCurrentIndex(preset_idx)
            self.smooth_preset_select.blockSignals(False)

        eff_start = self.pinch_start_spin.value() * self.sensitivity.value()
        pinch_val = max(
            self.pinch_slider.minimum(),
            min(self.pinch_slider.maximum(), int(round(eff_start * 100))),
        )
        self.pinch_slider.blockSignals(True)
        self.pinch_slider.setValue(pinch_val)
        self.pinch_slider.blockSignals(False)
        self.pinch_slider_label.setText(self._friendly_pinch_label(round(eff_start, 2)))

    def _smooth_slider_changed(self, value: int):
        label, cutoff_val, beta_val = self._SMOOTH_SLIDER_PRESETS.get(
            value, self._SMOOTH_SLIDER_PRESETS[3]
        )
        self.smooth_slider_label.setText(label)
        self.cutoff.blockSignals(True)
        self.beta.blockSignals(True)
        self.cutoff.setValue(cutoff_val)
        self.beta.setValue(beta_val)
        self.cutoff.blockSignals(False)
        self.beta.blockSignals(False)
        self._gesture_settings()

    def _pinch_slider_changed(self, value: int):
        start_val = round(value / 100.0, 2)
        end_val = round(min(0.60, start_val + 0.11), 2)
        self.pinch_slider_label.setText(self._friendly_pinch_label(start_val))
        self.pinch_start_spin.blockSignals(True)
        self.pinch_end_spin.blockSignals(True)
        self.sensitivity.blockSignals(True)
        self.pinch_start_spin.setValue(start_val)
        self.pinch_end_spin.setValue(end_val)
        self.sensitivity.setValue(1.00)
        self.pinch_start_spin.blockSignals(False)
        self.pinch_end_spin.blockSignals(False)
        self.sensitivity.blockSignals(False)
        self._gesture_settings()

    def _switch_workspace_canvas(self, target_mode: str):
        if target_mode == getattr(self, "_workspace_mode", "work"):
            return
        self.page_manager.snapshot_from(self.drawing, self.board)
        self._workspace_mode = target_mode
        self.page_manager = (
            self.work_page_manager if target_mode == "work" else self.free_page_manager
        )
        self.page_manager.restore_to(self.page_manager.current_index, self.drawing, self.board)
        self._sync_page_bar()

    def _format_timer_mmss(self, seconds: int) -> str:
        s = max(0, int(seconds))
        if s >= 3600:
            hrs = s // 3600
            rem = s % 3600
            return f"{hrs}:{rem // 60:02d}:{rem % 60:02d}"
        return f"{s // 60:02d}:{s % 60:02d}"

    def _format_lesson_mode_label(self, target_sec: int) -> str:
        s = max(0, int(target_sec))
        if s == 0:
            return "∞"
        if s % 60 == 0:
            return f"{s // 60} dk"
        if s < 60:
            return f"{s} sn"
        return self._format_timer_mmss(s)

    def _sync_lesson_timer_popover_controls(self):
        target = int(getattr(self, "_lesson_target_sec", 0))
        if hasattr(self, "_lesson_timer_preset_buttons"):
            for sec_val, btn in self._lesson_timer_preset_buttons.items():
                btn.blockSignals(True)
                btn.setChecked(sec_val == target)
                btn.blockSignals(False)
        if hasattr(self, "lesson_custom_min_spin") and hasattr(self, "lesson_custom_sec_spin"):
            mins = min(180, target // 60)
            secs = target % 60
            self.lesson_custom_min_spin.blockSignals(True)
            self.lesson_custom_min_spin.setValue(mins)
            self.lesson_custom_min_spin.blockSignals(False)
            self.lesson_custom_sec_spin.blockSignals(True)
            self.lesson_custom_sec_spin.setValue(secs)
            self.lesson_custom_sec_spin.blockSignals(False)

    def _toggle_lesson_timer_popover(self):
        self._toggle_dock_popover("lesson_timer")

    def _apply_lesson_timer_target(self, target_sec: int, *, close_popover: bool = True):
        self._lesson_qtimer.stop()
        self._lesson_running = False
        self._lesson_expired = False
        self._lesson_target_sec = max(0, int(target_sec))
        self._lesson_sec = self._lesson_target_sec
        if self._lesson_target_sec in self._lesson_presets:
            self._lesson_preset_idx = self._lesson_presets.index(self._lesson_target_sec)
        if hasattr(self, "lesson_timer_mode_btn"):
            self.lesson_timer_mode_btn.setText(self._format_lesson_mode_label(self._lesson_target_sec))
        self._sync_lesson_timer_popover_controls()
        self._update_lesson_timer_ui()
        if close_popover:
            self._close_all_popovers()

    def _apply_custom_lesson_timer(self):
        if not hasattr(self, "lesson_custom_min_spin") or not hasattr(self, "lesson_custom_sec_spin"):
            return
        total = int(self.lesson_custom_min_spin.value()) * 60 + int(self.lesson_custom_sec_spin.value())
        self._apply_lesson_timer_target(total, close_popover=True)

    def _update_lesson_timer_ui(self, expired: bool = False):
        if not hasattr(self, "lesson_timer_btn"):
            return
        icon = "⏸" if self._lesson_running else "⏱"
        self.lesson_timer_btn.setText(f"{icon} {self._format_timer_mmss(self._lesson_sec)}")
        if expired:
            self.lesson_timer_btn.setStyleSheet(
                "QPushButton { background: #dc2626; color: #ffffff; border: 1px solid #f87171; border-radius: 10px; padding: 0 10px; font-weight: 700; }"
            )
        elif self._lesson_running:
            _tk = _normalize_ui_theme(self.ui_theme)
            if _tk == "notion_dark":
                _tb, _tf, _tbr = "#D4D3CE", "#191919", "#EBEBEA"
            elif _tk == "goodnotes_light":
                _tb, _tf, _tbr = "#007AFF", "#FFFFFF", "#007AFF"
            else:
                _tb, _tf, _tbr = "#0A84FF", "#FFFFFF", "#0A84FF"
            self.lesson_timer_btn.setStyleSheet(
                f"QPushButton {{ background: {_tb}; color: {_tf}; border: 1px solid {_tbr}; border-radius: 12px; padding: 0 10px; font-weight: 700; }}"
            )
        else:
            self.lesson_timer_btn.setStyleSheet("")

    def _toggle_lesson_timer(self):
        if self._lesson_running:
            self._lesson_running = False
            self._lesson_qtimer.stop()
            self._update_lesson_timer_ui()
            return
        target = int(getattr(self, "_lesson_target_sec", 0))
        if target > 0 and self._lesson_sec <= 0:
            self._lesson_sec = target
        self._lesson_expired = False
        self._lesson_running = True
        self._lesson_qtimer.start()
        self._update_lesson_timer_ui()

    def _cycle_lesson_timer_preset(self):
        self._lesson_preset_idx = (self._lesson_preset_idx + 1) % len(self._lesson_presets)
        self._apply_lesson_timer_target(self._lesson_presets[self._lesson_preset_idx], close_popover=False)

    def _reset_lesson_timer(self):
        self._lesson_qtimer.stop()
        self._lesson_running = False
        self._lesson_expired = False
        self._lesson_sec = int(getattr(self, "_lesson_target_sec", 0))
        self._update_lesson_timer_ui()

    def _lesson_timer_tick(self):
        target = int(getattr(self, "_lesson_target_sec", 0))
        if target > 0:
            self._lesson_sec = max(0, self._lesson_sec - 1)
            if self._lesson_sec == 0:
                self._lesson_running = False
                self._lesson_expired = True
                self._lesson_qtimer.stop()
                self._update_lesson_timer_ui(expired=True)
                self.statusBar().showMessage("Ders zamanlayıcısı: Süre doldu!")
                return
        else:
            self._lesson_sec += 1
        self._update_lesson_timer_ui()

    def _toggle_symmetry(self, checked: bool):
        self.drawing.finish()
        self.drawing.symmetry = bool(checked)
        if checked:
            self.drawing.smart_shapes = False
            self.board.show_measurements = False
            if hasattr(self, "_pop_measurements_btn"):
                self._pop_measurements_btn.setChecked(False)
            if self.drawing.tool not in ("pen", "eraser"):
                self.drawing.tool = "pen"
        self._sync_controls_from_drawing()
        is_light = self._is_light_ui()
        self._refresh_icons(is_light)
        self.statusBar().showMessage(
            "Ayna simetri çizimi açıldı — tek elle simetrik desenler çizebilirsiniz."
            if checked
            else "Ayna simetri çizimi kapatıldı."
        )
        self.board.update()

    def _apply_preset_teacher(self):
        self.set_layout_mode("ders")
        self._switch_workspace_canvas("work")
        if hasattr(self, "header_work_btn"):
            self.header_work_btn.setChecked(True)
            self.header_free_btn.setChecked(False)
        if hasattr(self, "ders_fx_btn"):
            self.ders_fx_btn.show()
        if hasattr(self, "ders_symmetry_btn"):
            self.ders_symmetry_btn.hide()
            self.ders_symmetry_btn.setChecked(False)
        self.drawing.symmetry = False
        if hasattr(self, "lesson_timer_pill"):
            self.lesson_timer_pill.show()
        if hasattr(self, "ders_guide_btn"):
            self.ders_guide_btn.show()
        if "laser" in self.ders_tool_buttons:
            self.ders_tool_buttons["laser"].show()
        for sw in getattr(self, "_free_extra_swatches", ()):
            sw.hide()
        if hasattr(self, "ders_rainbow_btn"):
            self.ders_rainbow_btn.hide()
        if self.board.guide == "none":
            self._select_quick_guide("grid")
        self.palm_eraser_check.setChecked(True)
        prev_applying = self._applying_preset
        self._applying_preset = True
        try:
            self.smooth_slider.setValue(3)
        finally:
            self._applying_preset = prev_applying
        self.drawing.tool = "pen"
        self.drawing.pen_type = "marker"
        self.drawing.smart_shapes = True
        self.board.show_measurements = True
        if hasattr(self, "_pop_measurements_btn"):
            self._pop_measurements_btn.setChecked(True)
        self.drawing.eraser_mode = "area"
        if self.drawing.color == "rainbow":
            self.drawing.color = self._primary_ink_color()
        self.drawing.width = 4
        self._sync_controls_from_drawing()
        self.settings_toggle.setChecked(False)
        if hasattr(self, "ders_bar"):
            self._on_dock_orientation_changed(self.ders_bar.orientation)
        self._position_floating_settings()
        self.statusBar().showMessage(
            "Çalışma modu: Kareli defter, Akıllı Şekil, f(x), Lazer ve Çok Sayfalı PDF aktif."
        )
        self.board.update()

    def _apply_preset_child(self):
        self._close_all_popovers()
        if hasattr(self, "page_drawer"):
            self.page_drawer.hide()
        self.set_layout_mode("ders")
        self._switch_workspace_canvas("free")
        if hasattr(self, "header_work_btn"):
            self.header_work_btn.setChecked(False)
            self.header_free_btn.setChecked(True)
        if hasattr(self, "ders_fx_btn"):
            self.ders_fx_btn.hide()
        if hasattr(self, "ders_symmetry_btn"):
            self.ders_symmetry_btn.show()
            self.ders_symmetry_btn.setChecked(bool(getattr(self.drawing, "symmetry", False)))
        if hasattr(self, "lesson_timer_pill"):
            self.lesson_timer_pill.hide()
        if hasattr(self, "ders_guide_btn"):
            self.ders_guide_btn.hide()
        if "laser" in self.ders_tool_buttons:
            self.ders_tool_buttons["laser"].hide()
        if hasattr(self, "equation_panel") and self.equation_panel.isVisible():
            self.equation_panel.hide()
        for sw in getattr(self, "_free_extra_swatches", ()):
            sw.show()
        if hasattr(self, "ders_rainbow_btn"):
            self.ders_rainbow_btn.show()
        self._select_quick_guide("none")
        self.palm_eraser_check.setChecked(True)
        prev_applying = self._applying_preset
        self._applying_preset = True
        try:
            self.smooth_slider.setValue(4)
        finally:
            self._applying_preset = prev_applying
        if self.drawing.tool == "laser":
            self.drawing.tool = "pen"
        self.drawing.pen_type = "fountain"
        self.drawing.smart_shapes = False
        self.board.show_measurements = False
        if hasattr(self, "_pop_measurements_btn"):
            self._pop_measurements_btn.setChecked(False)
        if not self._free_mode_initialized:
            self._free_mode_initialized = True
            self.drawing.color = "rainbow"
        self.drawing.width = 8
        self._sync_controls_from_drawing()
        self.settings_toggle.setChecked(False)
        if hasattr(self, "ders_bar"):
            self._on_dock_orientation_changed(self.ders_bar.orientation)
        self._position_floating_settings()
        self.statusBar().showMessage(
            "Serbest çizim modu: Boş tuval, 8 renk + Gökkuşağı, Dolma Kalem ve ayrı çizim alanı hazır."
        )
        self.board.update()

    def _save_board_png(self):
        self._reset_gesture()
        was_selected = self.board.bg_image_selected
        if was_selected:
            self.board.set_background_image_selected(False)
        self._dialog_open = True
        try:
            path, _ = QFileDialog.getSaveFileName(
                self,
                "Tahtayı Resim Olarak Kaydet",
                "GeoAir_Tahta.png",
                "PNG Resmi (*.png)",
            )
        finally:
            self._dialog_open = False
            if self.session is not None:
                self.session.output.drain()
            self._reset_gesture()
        if path:
            if not path.lower().endswith(".png"):
                path += ".png"
            pixmap = self.board.grab()
            if pixmap.save(path, "PNG"):
                self.statusBar().showMessage(f"Tahta kaydedildi: {Path(path).name}")
            else:
                self.statusBar().showMessage("Tahta kaydedilemedi; dosya yolunu kontrol et.")
        if was_selected:
            self.board.set_background_image_selected(True)

    def _copy_board_to_clipboard(self):
        self._reset_gesture()
        was_selected = self.board.bg_image_selected
        if was_selected:
            self.board.set_background_image_selected(False)
        try:
            img = self.board.grab().toImage()
            cb = QApplication.clipboard()
            if cb is not None and not img.isNull():
                cb.setImage(img)
                self.statusBar().showMessage(
                    "Tahta panoya kopyalandı (Word, PowerPoint veya WhatsApp'a Ctrl+V ile yapıştırabilirsin)."
                )
            else:
                self.statusBar().showMessage("Tahta panoya kopyalanamadı.")
        finally:
            if was_selected:
                self.board.set_background_image_selected(True)

    def _prompt_add_text(self, board_point: tuple[float, float]):
        self._reset_gesture()
        self._dialog_open = True
        try:
            text, ok = QInputDialog.getMultiLineText(
                self,
                "Tahtaya Metin Ekle",
                "Eklenecek metni yaz (çok satırlı yazabilirsin):",
                "",
            )
        finally:
            self._dialog_open = False
            if self.session is not None:
                self.session.output.drain()
            self._reset_gesture()
        if not ok or not text.strip():
            return
        font_size = max(18, min(42, 16 + self.drawing.width * 2))
        added = self.drawing.add_text_stroke(
            text,
            board_point,
            color=self.drawing.color,
            font_size=font_size,
            time_ns=perf_counter_ns(),
        )
        if added is not None:
            self._dismiss_onboarding_card()
            self.statusBar().showMessage("Metin tahtaya eklendi (Seç aracıyla taşıyabilirsin).")
            self.board.update()
        else:
            self.statusBar().showMessage("Metin eklenemedi (belge nokta sınırı dolmuş olabilir).")

    def _show_help_dialog(self):
        self._reset_gesture()
        is_light = self._is_light_ui()
        self._dialog_open = True
        try:
            dlg = HelpGuideDialog(self, light=is_light, theme_name=self.ui_theme)
            dlg.exec()
        finally:
            self._dialog_open = False
            if self.session is not None:
                self.session.output.drain()
            self._reset_gesture()

    def _autosave_signature(self) -> tuple[int, int, int, int]:
        return (
            self.drawing.revision,
            len(self.work_page_manager.pages),
            len(self.free_page_manager.pages),
            sum(len(p.strokes) for p in self.work_page_manager.pages)
            + sum(len(p.strokes) for p in self.free_page_manager.pages),
        )

    def _run_autosave(self):
        if self._autosave_path is None or self.closing or self._dialog_open:
            return
        self.page_manager.snapshot_from(self.drawing, self.board)
        sig = self._autosave_signature()
        if sig == self._last_autosave_sig:
            return
        if write_autosave(
            self._autosave_path,
            self.page_manager.pages,
            current_index=self.page_manager.current_index,
            workspace_mode=self._workspace_mode,
        ):
            self._last_autosave_sig = sig

    def _check_autosave_recovery(self):
        if self._autosave_path is None or self.closing:
            return
        if self._dialog_open:
            self._pending_autosave_recovery = True
            return
        self._pending_autosave_recovery = False
        if not has_recoverable_autosave(self._autosave_path):
            return
        self._dialog_open = True
        try:
            reply = QMessageBox.question(
                self,
                "Oturum Kurtarma",
                "Önceki oturumdan otomatik kaydedilmiş bir tahta bulundu.\nGeri yüklemek ister misin?",
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No,
                QMessageBox.StandardButton.Yes,
            )
        finally:
            self._dialog_open = False
            if self.session is not None:
                self.session.output.drain()
        if reply == QMessageBox.StandardButton.Yes:
            try:
                pages, cur_idx, active_mode = load_project(self._autosave_path)
                if not pages:
                    raise ValueError("Boş otomatik kayıt dosyası.")
                target_mode = active_mode if active_mode in ("work", "free") else "work"
                self._workspace_mode = target_mode
                self.page_manager = (
                    self.work_page_manager if target_mode == "work" else self.free_page_manager
                )
                self.page_manager.pages = pages
                self.page_manager.current_index = max(0, min(cur_idx, len(pages) - 1))
                max_uid = max((s.uid for pg in pages for s in pg.strokes), default=-1)
                if max_uid >= 0:
                    self.drawing.next_uid = max(self.drawing.next_uid, max_uid + 1)
                self.page_manager.restore_to(self.page_manager.current_index, self.drawing, self.board)
                if hasattr(self, "header_work_btn"):
                    self.header_work_btn.blockSignals(True)
                    self.header_work_btn.setChecked(target_mode == "work")
                    self.header_work_btn.blockSignals(False)
                if hasattr(self, "header_free_btn"):
                    self.header_free_btn.blockSignals(True)
                    self.header_free_btn.setChecked(target_mode == "free")
                    self.header_free_btn.blockSignals(False)
                self._sync_page_bar()
                self.board.update()
                self.statusBar().showMessage("Önceki oturum başarıyla kurtarıldı.")
                clear_autosave(self._autosave_path)
            except Exception:
                self.statusBar().showMessage("Otomatik kayıt dosyası okunamadı.")
        elif reply == QMessageBox.StandardButton.No:
            clear_autosave(self._autosave_path)

    def _open_bg_image_dialog(self):
        self._reset_gesture()
        self._dialog_open = True
        try:
            paths, _ = QFileDialog.getOpenFileNames(
                self,
                "Belge veya Görsel Seç (PDF / Resim)",
                "",
                "Belgeler ve Görseller (*.pdf *.png *.jpg *.jpeg *.bmp *.webp);;PDF Belgeleri (*.pdf);;Görseller (*.png *.jpg *.jpeg *.bmp *.webp)",
            )
        finally:
            self._dialog_open = False
            if self.session is not None:
                self.session.output.drain()
            self._reset_gesture()
        if not paths:
            return
        if len(paths) == 1 and paths[0].lower().endswith(".pdf"):
            self._import_pdf_pages(paths[0])
            return
        loaded = 0
        for idx, pth in enumerate(paths):
            if pth.lower().endswith(".pdf"):
                self._import_pdf_pages(pth)
                continue
            if idx > 0:
                self.page_manager.add_page(self.drawing, self.board)
            if self.board.set_background_image(pth):
                self._on_board_image_dropped(pth)
                loaded += 1
        self._sync_page_bar()
        if loaded > 1:
            self.statusBar().showMessage(f"{loaded} görsel ayrı sayfalara yüklendi.")

    def _open_pdf_import_dialog(self):
        self._reset_gesture()
        self._dialog_open = True
        try:
            path, _ = QFileDialog.getOpenFileName(
                self,
                "PDF Dosyası İçe Aktar",
                "",
                "PDF Belgeleri (*.pdf)",
            )
        finally:
            self._dialog_open = False
            if self.session is not None:
                self.session.output.drain()
            self._reset_gesture()
        if path:
            self._import_pdf_pages(path)

    def _import_pdf_pages(self, pdf_path: str):
        images, err = render_pdf_to_qimages(pdf_path)
        if err or not images:
            self.statusBar().showMessage(err or "PDF sayfaları yüklenemedi.")
            return
        stem = Path(pdf_path).stem
        first_idx: int | None = None
        for idx, qimg in enumerate(images):
            page_title = f"{stem} · s.{idx + 1}" if len(images) > 1 else stem
            if idx > 0 or self.drawing.strokes or self.board.bg_image is not None:
                new_idx = self.page_manager.add_page(self.drawing, self.board, title=page_title)
            else:
                new_idx = self.page_manager.current_index
                self.page_manager.rename_page(new_idx, page_title)
            if first_idx is None:
                first_idx = new_idx
            self.board.bg_image = qimg
            self.board.bg_image_rect = None
            self.board.bg_image_scale = 1.0
            self.board.bg_image_opacity = 1.0
            self.board.bg_image_selected = False
            self.page_manager.snapshot_from(self.drawing, self.board)
        if first_idx is not None and first_idx != self.page_manager.current_index:
            self.page_manager.switch_to(first_idx, self.drawing, self.board)
        self._sync_bg_image_controls()
        self.board.update()
        self._dismiss_onboarding_card()
        if len(images) > 1 and hasattr(self, "page_drawer"):
            self.page_drawer.show()
            self._position_floating_settings()
        self._sync_page_bar()
        self.statusBar().showMessage(f"PDF yüklendi: {Path(pdf_path).name} ({len(images)} sayfa)")

    def _sync_bg_image_controls(self):
        if not hasattr(self, "btn_edit_bg_image"):
            return
        has_img = self.board.bg_image is not None and not self.board.bg_image.isNull()
        self.btn_edit_bg_image.setEnabled(has_img)
        self.btn_edit_bg_image.blockSignals(True)
        self.btn_edit_bg_image.setChecked(bool(has_img and self.board.bg_image_selected))
        self.btn_edit_bg_image.blockSignals(False)
        self.btn_clear_bg_image.setEnabled(has_img)
        self.bg_scale_slider.setEnabled(has_img)
        self.bg_opacity_slider.setEnabled(has_img)
        pct = max(20, min(250, int(round(self.board.bg_image_scale * 100))))
        op_pct = max(15, min(100, int(round(self.board.bg_image_opacity * 100))))
        self.bg_scale_slider.blockSignals(True)
        self.bg_scale_slider.setValue(pct)
        self.bg_scale_slider.blockSignals(False)
        self.bg_scale_label.setText(f"%{pct}")
        self.bg_opacity_slider.blockSignals(True)
        self.bg_opacity_slider.setValue(op_pct)
        self.bg_opacity_slider.blockSignals(False)
        self.bg_opacity_label.setText(f"%{op_pct}")
        if not has_img and hasattr(self, "bg_image_status"):
            self.bg_image_status.setText("Henüz görsel/PDF seçilmedi.")

    def _sync_page_bar(self):
        if hasattr(self, "equation_panel"):
            self.equation_panel.sync_from_strokes(self.drawing.strokes)
        if not hasattr(self, "page_indicator_lbl"):
            return
        cur = self.page_manager.current_index + 1
        total = self.page_manager.count
        drawer_open = hasattr(self, "page_drawer") and self.page_drawer.isVisible()
        arrow = "▾" if drawer_open else "▸"
        self.page_indicator_lbl.setText(f"📑 {cur} / {total} {arrow}")
        self.btn_page_prev.setEnabled(cur > 1)
        self.btn_page_next.setEnabled(cur < total)
        if drawer_open:
            self._rebuild_page_drawer()
        self._sync_quick_surface_buttons()
        pct = f"%{int(round(self.board.guide_scale * 100))}"
        if hasattr(self, "guide_zoom_readout"):
            self.guide_zoom_readout.setText(pct)
        if hasattr(self, "_pop_zoom_reset"):
            self._pop_zoom_reset.setText(pct)
        self._sync_bg_image_controls()

    def _prev_page(self):
        self._reset_gesture()
        if self.page_manager.prev_page(self.drawing, self.board):
            self._sync_page_bar()
            self.statusBar().showMessage(f"Sayfa {self.page_manager.current_index + 1} / {self.page_manager.count}")

    def _next_page(self):
        self._reset_gesture()
        if self.page_manager.next_page(self.drawing, self.board):
            self._sync_page_bar()
            self.statusBar().showMessage(f"Sayfa {self.page_manager.current_index + 1} / {self.page_manager.count}")

    def _add_page(self):
        self._reset_gesture()
        self.page_manager.add_page(self.drawing, self.board)
        self._sync_page_bar()
        self.statusBar().showMessage(f"Yeni sayfa eklendi ({self.page_manager.current_index + 1} / {self.page_manager.count})")

    def _toggle_page_drawer(self):
        if not hasattr(self, "page_drawer"):
            return
        if self.page_drawer.isVisible():
            self._close_page_drawer()
        else:
            self.page_manager.snapshot_from(self.drawing, self.board)
            self.page_drawer.show()
            self._position_floating_settings()
            self._sync_page_bar()

    def _close_page_drawer(self):
        if hasattr(self, "page_drawer") and self.page_drawer.isVisible():
            self.page_drawer.hide()
            self._sync_page_bar()

    def _go_to_page(self, index: int):
        self._reset_gesture()
        if self.page_manager.switch_to(index, self.drawing, self.board):
            self._sync_page_bar()
            pg = self.page_manager.current
            title = pg.title or f"Sayfa {self.page_manager.current_index + 1}"
            self.statusBar().showMessage(f"{title} ({self.page_manager.current_index + 1} / {self.page_manager.count})")

    def _rename_page_dialog(self, index: int):
        if index < 0 or index >= self.page_manager.count:
            return
        self._reset_gesture()
        self._dialog_open = True
        cur_title = self.page_manager.pages[index].title
        try:
            new_title, ok = QInputDialog.getText(
                self,
                "Sayfa Adını Düzenle",
                f"Sayfa {index + 1} için ad girin (ör. Soru 3, Parabol Özeti):",
                text=cur_title,
            )
        finally:
            self._dialog_open = False
            if self.session is not None:
                self.session.output.drain()
            self._reset_gesture()
        if ok:
            self.page_manager.rename_page(index, new_title)
            self._rebuild_page_drawer()
            shown = new_title.strip() or f"Sayfa {index + 1}"
            self.statusBar().showMessage(f"Sayfa {index + 1} adı güncellendi: {shown}")

    def _delete_page_at(self, index: int):
        if self.page_manager.count <= 1:
            return
        self._reset_gesture()
        if self.page_manager.delete_page(index, self.drawing, self.board):
            self._sync_page_bar()
            self.statusBar().showMessage(f"Sayfa silindi ({self.page_manager.current_index + 1} / {self.page_manager.count})")

    def _rebuild_page_drawer(self):
        if not hasattr(self, "_page_drawer_list_lay"):
            return
        self.page_manager.snapshot_from(self.drawing, self.board)
        lay = self._page_drawer_list_lay
        while lay.count() > 1:
            item = lay.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()

        total = self.page_manager.count
        self._page_drawer_title.setText(f"📑 Sayfalar ({total})")
        light_ui = self._is_light_ui()

        for idx, page in enumerate(self.page_manager.pages):
            is_active = idx == self.page_manager.current_index
            card = QFrame()
            card.setObjectName("PageThumbCard")
            card.setProperty("active", "true" if is_active else "false")
            c_lay = QVBoxLayout(card)
            c_lay.setContentsMargins(7, 7, 7, 7)
            c_lay.setSpacing(5)

            thumb_btn = QPushButton()
            thumb_btn.setObjectName("PageThumbClickBtn")
            thumb_btn.setFixedSize(240, 112)
            thumb_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            thumb_btn.setToolTip(f"Sayfa {idx + 1} ekranına geç")
            try:
                pm = render_page_thumbnail(page, width=240, height=112, light_theme=light_ui)
                thumb_btn.setIcon(QIcon(pm))
                thumb_btn.setIconSize(QSize(240, 112))
            except Exception:
                thumb_btn.setText(f"Sayfa {idx + 1}")
            thumb_btn.clicked.connect(lambda _c=False, i=idx: self._go_to_page(i))
            c_lay.addWidget(thumb_btn)

            foot = QHBoxLayout()
            foot.setContentsMargins(2, 0, 0, 0)
            foot.setSpacing(4)

            num_lbl = QLabel(f"{idx + 1}")
            num_lbl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            num_lbl.setFixedSize(20, 20)
            _tk = _normalize_ui_theme(self.ui_theme)
            if is_active:
                if _tk == "notion_dark":
                    num_bg, num_fg = "#D4D3CE", "#191919"
                elif _tk == "goodnotes_light":
                    num_bg, num_fg = "#007AFF", "#FFFFFF"
                else:
                    num_bg, num_fg = "#0A84FF", "#FFFFFF"
            else:
                num_bg = "#E8E6DF" if light_ui else ("#323232" if _tk == "notion_dark" else "#36363A")
                num_fg = "#48484A" if light_ui else ("#B4B4B0" if _tk == "notion_dark" else "#B0B0B5")
            num_lbl.setStyleSheet(
                f"background: {num_bg}; color: {num_fg}; border-radius: 6px; font-size: 10px; font-weight: 700;"
            )

            title_text = page.title.strip() if page.title else f"Sayfa {idx + 1}"
            stroke_n = len(page.strokes)
            has_bg = page.bg_image is not None
            if has_bg and stroke_n:
                sub_text = f"PDF/Görsel · {stroke_n} çizim"
            elif has_bg:
                sub_text = "PDF / Görsel"
            elif stroke_n:
                sub_text = f"{stroke_n} çizim"
            else:
                sub_text = "Boş sayfa"

            title_btn = QPushButton()
            title_btn.setObjectName("PageThumbClickBtn")
            title_btn.setMinimumWidth(0)
            title_btn.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Fixed)
            title_btn.setCursor(Qt.CursorShape.PointingHandCursor)
            title_btn.setToolTip(f"{title_text} ({sub_text}) — gitmek için tıklayın")
            title_btn.setStyleSheet(
                "QPushButton { text-align: left; font-size: 12px; font-weight: 600; background: transparent; border: none; padding: 0 2px; }"
            )
            _elided = QFontMetrics(title_btn.font()).elidedText(title_text, Qt.TextElideMode.ElideRight, 148)
            title_btn.setText(_elided)
            title_btn.clicked.connect(lambda _c=False, i=idx: self._go_to_page(i))

            rename_btn = QPushButton("✎")
            rename_btn.setObjectName("PageCardActionBtn")
            rename_btn.setFixedSize(24, 24)
            rename_btn.setToolTip("Sayfa adını düzenle")
            rename_btn.clicked.connect(lambda _c=False, i=idx: self._rename_page_dialog(i))

            del_btn = QPushButton("🗑")
            del_btn.setObjectName("PageCardDelBtn")
            del_btn.setFixedSize(24, 24)
            del_btn.setEnabled(total > 1)
            del_btn.setToolTip("Bu sayfayı sil" if total > 1 else "Son sayfa silinemez")
            del_btn.clicked.connect(lambda _c=False, i=idx: self._delete_page_at(i))

            foot.addWidget(num_lbl)
            foot.addWidget(title_btn, 1)
            foot.addWidget(rename_btn)
            foot.addWidget(del_btn)
            c_lay.addLayout(foot)

            sub_lbl = QLabel(sub_text)
            sub_lbl.setObjectName("MutedLabel")
            sub_lbl.setStyleSheet("font-size: 10px; padding-left: 26px; background: transparent;")
            c_lay.addWidget(sub_lbl)

            lay.insertWidget(lay.count() - 1, card)

    def _export_notebook_pdf(self):
        self._reset_gesture()
        self.page_manager.snapshot_from(self.drawing, self.board)
        self._dialog_open = True
        try:
            path, _ = QFileDialog.getSaveFileName(
                self,
                "Tüm Sayfaları PDF Olarak Kaydet",
                "GeoAir_Defter.pdf",
                "PDF Belgesi (*.pdf)",
            )
        finally:
            self._dialog_open = False
            if self.session is not None:
                self.session.output.drain()
            self._reset_gesture()
        if not path:
            return
        if not path.lower().endswith(".pdf"):
            path += ".pdf"
        is_light = self._is_light_ui()
        try:
            export_pages_to_pdf(
                path,
                self.page_manager.pages,
                light_theme=is_light,
                board_mode=self.board.board_mode,
                show_measurements=self.board.show_measurements,
            )
            self.statusBar().showMessage(f"PDF kaydedildi ({self.page_manager.count} sayfa): {Path(path).name}")
        except Exception as exc:
            self.statusBar().showMessage(f"PDF kaydedilemedi: {exc}")

    def _paste_from_clipboard(self):
        fw = self.focusWidget()
        if fw is not None and hasattr(self, "equation_panel") and self.equation_panel.isAncestorOf(fw):
            if hasattr(fw, "paste"):
                fw.paste()
            return
        cb = QApplication.clipboard()
        if cb is None:
            return
        img = cb.image()
        if img is not None and not img.isNull():
            if self.board.set_background_qimage(img, label="pano"):
                self._sync_bg_image_controls()
                if hasattr(self, "bg_image_status"):
                    self.bg_image_status.setText("Yüklü: Panodan görsel · Köşe/kenardan boyutlandırabilirsin.")
                self._dismiss_onboarding_card()
                self.statusBar().showMessage("Panodaki görsel tahtaya yapıştırıldı — konumlandırıp 'Tamam, Üzerine Yaz'a tıklayın.")
                self.board.update()
            return
        mime = cb.mimeData()
        if mime is not None and mime.hasUrls():
            for url in mime.urls():
                if url.isLocalFile():
                    fpath = url.toLocalFile()
                    if fpath.lower().endswith((".png", ".jpg", ".jpeg", ".bmp", ".webp", ".gif")):
                        if self.board.set_background_image(fpath):
                            self._on_board_image_dropped(fpath)
                            self._sync_bg_image_controls()
                            self._dismiss_onboarding_card()
                            self.statusBar().showMessage(f"Görsel yapıştırıldı: {Path(fpath).name}")
                            self.board.update()
                            return
        self.statusBar().showMessage("Panoda yapıştırılabilecek bir görsel bulunamadı.")

    def _save_project_dialog(self):
        self._reset_gesture()
        self.page_manager.snapshot_from(self.drawing, self.board)
        self._dialog_open = True
        try:
            path, _ = QFileDialog.getSaveFileName(
                self,
                "GeoAir Projesini Kaydet",
                "GeoAir_Proje.geoair",
                "GeoAir Projesi (*.geoair)",
            )
        finally:
            self._dialog_open = False
            if self.session is not None:
                self.session.output.drain()
            self._reset_gesture()
        if not path:
            return
        try:
            saved = save_project(
                path,
                self.page_manager.pages,
                current_index=self.page_manager.current_index,
                workspace_mode=getattr(self, "_workspace_mode", "work"),
            )
            self.statusBar().showMessage(f"Proje kaydedildi ({self.page_manager.count} sayfa): {saved.name}")
        except Exception as exc:
            self.statusBar().showMessage(f"Proje kaydedilemedi: {exc}")

    def _open_project_dialog(self):
        self._reset_gesture()
        self._dialog_open = True
        try:
            path, _ = QFileDialog.getOpenFileName(
                self,
                "GeoAir Projesi Aç",
                "",
                "GeoAir Projesi (*.geoair)",
            )
        finally:
            self._dialog_open = False
            if self.session is not None:
                self.session.output.drain()
            self._reset_gesture()
        if not path:
            return
        try:
            pages, cur_idx, ws_mode = load_project(path)
            if ws_mode == "free":
                self._apply_preset_child()
            else:
                self._apply_preset_teacher()
            self.page_manager.pages = pages
            self.page_manager.current_index = cur_idx
            max_uid = max(
                (s.uid for pg in pages for s in pg.strokes),
                default=self.drawing.next_uid,
            )
            self.drawing.next_uid = max(self.drawing.next_uid, max_uid)
            self.page_manager.restore_to(cur_idx, self.drawing, self.board)
            self._sync_page_bar()
            if any(pg.strokes or pg.bg_image is not None for pg in pages):
                self._dismiss_onboarding_card()
            self.statusBar().showMessage(f"Proje açıldı ({len(pages)} sayfa): {Path(path).name}")
        except Exception as exc:
            self.statusBar().showMessage(f"Proje açılamadı: {exc}")

    def _on_board_image_dropped(self, path: str):
        if path.lower().endswith(".pdf"):
            self._import_pdf_pages(path)
            return
        name = Path(path).name
        self.bg_image_status.setText(f"Yüklü: {name} · Köşelerden boyutlandırıp taşıyabilirsin.")
        self._sync_bg_image_controls()
        self.page_manager.snapshot_from(self.drawing, self.board)
        self._dismiss_onboarding_card()
        self.statusBar().showMessage(f"Arka plan görseli yüklendi: {name} (taşımak için sürükle, boyutlandırmak için köşeden çek)")

    def _on_board_image_rect_changed(self, scale: float):
        pct = max(20, min(250, int(round(scale * 100))))
        self.bg_scale_slider.blockSignals(True)
        self.bg_scale_slider.setValue(pct)
        self.bg_scale_slider.blockSignals(False)
        self.bg_scale_label.setText(f"%{pct}")
        self.page_manager.snapshot_from(self.drawing, self.board)

    def _on_board_image_selection_changed(self, selected: bool):
        if hasattr(self, "btn_edit_bg_image"):
            self.btn_edit_bg_image.blockSignals(True)
            self.btn_edit_bg_image.setChecked(selected)
            self.btn_edit_bg_image.blockSignals(False)

    def _toggle_bg_image_edit(self, checked: bool):
        self.board.bg_image_edit_mode = bool(checked)
        self.board.set_background_image_selected(checked)
        if checked:
            self.statusBar().showMessage("Görsel düzenleme açık: köşe/kenardan boyutlandır veya taşı.")
        else:
            self.statusBar().showMessage("Görsel kilitlendi; üzerine rahatça çizebilirsin.")

    def _on_board_image_cleared(self):
        self.bg_image_status.setText("Bir PDF veya görseli tahtanın üstüne sürükleyip bırakabilir ya da Belge Ekle'ye basabilirsin.")
        self.btn_edit_bg_image.blockSignals(True)
        self.btn_edit_bg_image.setChecked(False)
        self.btn_edit_bg_image.setEnabled(False)
        self.btn_edit_bg_image.blockSignals(False)
        self.btn_clear_bg_image.setEnabled(False)
        self.bg_scale_slider.setEnabled(False)
        self.bg_opacity_slider.setEnabled(False)
        self.bg_scale_slider.blockSignals(True)
        self.bg_scale_slider.setValue(100)
        self.bg_scale_slider.blockSignals(False)
        self.bg_scale_label.setText("%100")
        self.bg_opacity_slider.blockSignals(True)
        self.bg_opacity_slider.setValue(100)
        self.bg_opacity_slider.blockSignals(False)
        self.bg_opacity_label.setText("%100")
        if hasattr(self, "page_manager"):
            self.page_manager.snapshot_from(self.drawing, self.board)
        self.statusBar().showMessage("Arka plan resmi kaldırıldı.")

    def _clear_bg_image(self):
        self.board.clear_background_image()
        self._on_board_image_cleared()

    def _bg_image_scale_changed(self, value: int):
        self.bg_scale_label.setText(f"%{value}")
        self.board.set_background_image_scale(value / 100.0)
        self.page_manager.snapshot_from(self.drawing, self.board)

    def _bg_image_opacity_changed(self, value: int):
        self.bg_opacity_label.setText(f"%{value}")
        self.board.set_background_image_opacity(value / 100.0)

    def _smoothing_preset_changed(self, *_):
        key = self.smooth_preset_select.currentData()
        if not key:
            return
        if key == "custom":
            vals = sanitize_custom_preset(getattr(self, "_custom_preset", None))
            self._custom_preset = vals
        elif key in SMOOTHING_PRESETS:
            vals = self._builtin_preset_values(key)
        else:
            return
        prev_applying = self._applying_preset
        self._applying_preset = True
        try:
            self._set_gesture_spinboxes(vals)
            self._gesture_settings()
            if key == "custom":
                custom_idx = self.smooth_preset_select.findData("custom")
                if custom_idx >= 0 and self.smooth_preset_select.currentIndex() != custom_idx:
                    self.smooth_preset_select.blockSignals(True)
                    self.smooth_preset_select.setCurrentIndex(custom_idx)
                    self.smooth_preset_select.blockSignals(False)
        finally:
            self._applying_preset = prev_applying

    def _start_pinch_calibration(self):
        is_active = (
            self._calibrator is not None
            or getattr(self, "_calibration_countdown_sec", 0) > 0
            or (
                hasattr(self, "_calibration_countdown_timer")
                and self._calibration_countdown_timer.isActive()
            )
            or (
                hasattr(self, "calibration_card")
                and self.calibration_card.isVisible()
                and self._calibration_card_stage in ("intro", "countdown", "open", "pinch")
            )
        )
        if is_active:
            self._cancel_pinch_calibration()
            return
        if hasattr(self, "_calibration_countdown_timer"):
            self._calibration_countdown_timer.stop()
        if hasattr(self, "_calibration_done_timer"):
            self._calibration_done_timer.stop()
        self._calibration_countdown_sec = 0
        self._calibrator = None
        if hasattr(self, "settings_toggle") and self.settings_toggle.isChecked():
            self.settings_toggle.setChecked(False)
        self._dismiss_onboarding_card()
        self.calibrate_btn.setText("Kalibrasyon sürüyor... (İptal)")
        self._update_calibration_card("intro")
        self.statusBar().showMessage(
            "El kalibrasyonu hazır: talimatları inceleyip 'El Kalibrasyonunu Başlat'a bas."
        )

    def _begin_calibration_countdown(self):
        if self.closing:
            return
        if hasattr(self, "_calibration_done_timer"):
            self._calibration_done_timer.stop()
        if hasattr(self, "_calibration_countdown_timer"):
            self._calibration_countdown_timer.stop()
        self._calibrator = None
        if self.session is None or not self.session.alive:
            if (
                self.camera_select.currentData() is not None
                and self.model_path.is_file()
                and not self.closing
            ):
                self._start_camera()
            if self.session is None or not self.session.alive:
                self.calibrate_btn.setText("Elimi Tanı (Otomatik Ayar)")
                self._update_calibration_card("no_camera")
                self.statusBar().showMessage("Kalibrasyon için önce kamerayı başlat.")
                return
        self._reset_gesture()
        self._calibration_countdown_sec = 5
        self.calibrate_btn.setText("Kalibrasyon sürüyor... (İptal)")
        self._update_calibration_card("countdown", countdown=5)
        self._calibration_countdown_timer.start(1000)
        self.statusBar().showMessage(
            "El kalibrasyonu 5 saniye içinde başlayacak — elini kameranın ortasında açık tut."
        )

    def _on_calibration_countdown_tick(self):
        if self.closing or self.session is None or not self.session.alive:
            self._cancel_pinch_calibration()
            return
        self._calibration_countdown_sec -= 1
        if self._calibration_countdown_sec > 0:
            sec = self._calibration_countdown_sec
            self._update_calibration_card("countdown", countdown=sec)
            self.statusBar().showMessage(f"El kalibrasyonu {sec} saniye içinde başlayacak…")
            return
        self._calibration_countdown_timer.stop()
        self._start_live_pinch_calibrator()

    def _start_live_pinch_calibrator(self):
        if self.closing or self.session is None or not self.session.alive:
            self._cancel_pinch_calibration()
            return
        self._calibration_countdown_sec = 0
        self.session.output.drain()
        self._reset_gesture()
        self._calibrator = PinchCalibrator(samples_per_stage=24, z_weight=self.gesture.z_weight)
        self.calibrate_btn.setText("Kalibrasyon sürüyor... (İptal)")
        self._update_calibration_card("open", 0, hand_detected=False)
        self.statusBar().showMessage("Kalibrasyon 1/2: Elini kameraya doğru açık tut (yaklaşık 1 sn)...")

    def _sync_controls_from_drawing(self):
        tool_labels = {
            "pointer": "İmleç",
            "pen": "Kalem",
            "eraser": "Silgi",
            "shape": "Şekil",
            "text": "Metin",
            "select": "Seç",
            "laser": "Lazer",
        }
        self.tool.blockSignals(True)
        self.tool.setChecked(self.drawing.tool == "eraser")
        self.tool.setText(tool_labels.get(self.drawing.tool, "Kalem"))
        self.tool.blockSignals(False)

        for bid in ("pen", "eraser", "shape", "text", "select", "laser"):
            checked = self.drawing.tool == bid
            if bid in self.rail_buttons:
                self.rail_buttons[bid].setChecked(checked)
            if bid in self.ders_tool_buttons:
                self.ders_tool_buttons[bid].setChecked(checked)

        self.width_spin.blockSignals(True)
        self.width_spin.setValue(self.drawing.width)
        self.width_spin.blockSignals(False)
        self.width_slider.blockSignals(True)
        self.width_slider.setValue(self.drawing.width)
        self.width_slider.blockSignals(False)
        self.width_readout.setText(f"{self.drawing.width} px")
        if hasattr(self, "dock_width_slider"):
            self.dock_width_slider.blockSignals(True)
            self.dock_width_slider.setValue(max(2, min(24, self.drawing.width)))
            self.dock_width_slider.blockSignals(False)
            self._dock_width_val.setText(f"{self.drawing.width}px")
            is_light = self._is_light_ui()
            self._update_dock_width_dot("#0f172a" if is_light else "#f4f4f5")
        self._sync_dock_thickness_controls()

        for ptype, btn in self.nib_buttons.items():
            btn.blockSignals(True)
            btn.setChecked(self.drawing.pen_type == ptype)
            btn.blockSignals(False)

        self.smart_shape_toggle.blockSignals(True)
        self.smart_shape_toggle.setChecked(self.drawing.smart_shapes)
        self.smart_shape_toggle.blockSignals(False)

        self.rainbow_btn.blockSignals(True)
        self.rainbow_btn.setChecked(self.drawing.color == "rainbow")
        self.rainbow_btn.blockSignals(False)

        if hasattr(self, "_pop_nib_buttons"):
            for pt, nb in self._pop_nib_buttons.items():
                nb.blockSignals(True)
                nb.setChecked(self.drawing.pen_type == pt)
                nb.blockSignals(False)
        if getattr(self, "_pop_width_buttons", None):
            closest_p = min(self._pop_width_buttons, key=lambda v: abs(v - self.drawing.width))
            for wv, wb in self._pop_width_buttons.items():
                wb.blockSignals(True)
                wb.setChecked(wv == closest_p)
                wb.blockSignals(False)
        if hasattr(self, "_pop_shape_buttons"):
            for sk, sb in self._pop_shape_buttons.items():
                sb.blockSignals(True)
                sb.setChecked(self.drawing.tool == "shape" and self.drawing.shape == sk)
                sb.blockSignals(False)
        if hasattr(self, "_pop_smart_shape_btn"):
            self._pop_smart_shape_btn.blockSignals(True)
            self._pop_smart_shape_btn.setChecked(self.drawing.smart_shapes)
            self._pop_smart_shape_btn.blockSignals(False)

        self._update_color()
        cur_sig = (
            _normalize_ui_theme(self.ui_theme),
            self.drawing.tool,
            self.drawing.pen_type,
            self.drawing.shape,
            self.drawing.eraser_mode,
            bool(self._air_control_enabled),
        )
        if cur_sig != getattr(self, "_last_icon_sig", None):
            self._refresh_icons(self._is_light_ui())

    def _activate_toolbar_button(self, button_id: str):
        if button_id == "action:custom_color":
            self._choose_color()
            return
        if button_id == "action:math":
            self._toggle_equation_panel()
            return
        status = self.toolbar.apply(button_id, self.drawing)
        self._sync_controls_from_drawing()
        if status:
            self.statusBar().showMessage(status)
        self.board.update()

    def _handle_toolbar_click(self, board_point) -> bool:
        hit = self.toolbar.hit_test(board_point)
        if hit is not None:
            self._activate_toolbar_button(hit.id)
            return True
        if self.toolbar.contains_panel(board_point):
            return True
        if self.toolbar.open_panel is not None:
            self.toolbar.close_popover()
            self.board.update()
            return True
        return False

    def _theme_changed(self, *_):
        theme_id = self.theme_select.currentData()
        if theme_id:
            self._set_ui_theme(theme_id)

    def _cycle_theme(self):
        self._toggle_ui_theme()

    def _board_mode_changed(self, *_):
        mode = self.board_mode_select.currentData()
        if mode:
            self.board.set_board_mode(mode)
            self.statusBar().showMessage(f"Tahta ortamı: {BOARD_MODE_LABELS[mode]}")
        self._sync_quick_surface_buttons()
        self._save_user_settings()
        QTimer.singleShot(250, self, self._maybe_show_bottom_reach_prompt)

    def _cycle_board_mode(self):
        idx = (BOARD_MODES.index(self.board.board_mode) + 1) % len(BOARD_MODES)
        mode = BOARD_MODES[idx]
        self.board_mode_select.blockSignals(True)
        self.board_mode_select.setCurrentIndex(idx)
        self.board_mode_select.blockSignals(False)
        self.board.set_board_mode(mode)
        self.statusBar().showMessage(f"Tahta ortamı: {BOARD_MODE_LABELS[mode]}")
        self._sync_quick_surface_buttons()

    def _guide_changed(self, *_):
        guide = self.guide_select.currentData()
        if guide:
            self.board.set_guide(guide)
            self.statusBar().showMessage(f"Tahta kılavuzu: {GUIDE_LABELS[guide]}")
        self._sync_quick_surface_buttons()
        self._save_user_settings()
        QTimer.singleShot(250, self, self._maybe_show_bottom_reach_prompt)

    def _cycle_guide(self):
        idx = (GUIDE_ORDER.index(self.board.guide) + 1) % len(GUIDE_ORDER)
        guide = GUIDE_ORDER[idx]
        self.guide_select.blockSignals(True)
        self.guide_select.setCurrentIndex(idx)
        self.guide_select.blockSignals(False)
        self.board.set_guide(guide)
        self.statusBar().showMessage(f"Tahta kılavuzu: {GUIDE_LABELS[guide]}")
        self._sync_quick_surface_buttons()

    def _smart_shape_toggled(self, checked):
        self.drawing.smart_shapes = checked
        if checked and self.drawing.tool == "shape":
            self.drawing.tool = "pen"
        self._sync_controls_from_drawing()
        self.statusBar().showMessage(
            "Akıllı şekil düzeltme açık (serbest çizim otomatik şekle döner)."
            if checked
            else "Akıllı şekil düzeltme kapalı."
        )
        self.board.update()

    def _toggle_measurements(self, checked: bool):
        self.board.show_measurements = bool(checked)
        self.statusBar().showMessage(
            "Geometri ölçümleri (br / °) açıldı."
            if checked
            else "Geometri ölçümleri kapatıldı."
        )
        self.board.update()

    def _toggle_smart_shapes(self):
        self.smart_shape_toggle.toggle()

    def _convert_last_shape(self):
        recognized = self.drawing.convert_last_stroke_to_shape(aspect_ratio=1.0)
        if recognized is not None:
            label = _RECOGNIZED_TR.get(recognized.kind, recognized.kind)
            self.statusBar().showMessage(f"Son çizim şekle dönüştürüldü: {label}")
            self.board.update()
        else:
            self.statusBar().showMessage("Dönüştürülebilecek uygun bir son çizim bulunamadı.")

    def _tick(self):
        if self.closing and self._close_deadline_ns is not None and perf_counter_ns() >= self._close_deadline_ns:
            self.close()
            return
        if self.scan is not None:
            self._finish_scan()
        session = self.session
        if session is None:
            if self.scan is None:
                self.display_timer.stop()
                if self.closing:
                    self.close()
            return
        actual, error = session.status()
        if not session.alive:
            session.join(0)
            self.session = None
            self._reset_gesture()
            self.board.set_frame(None)
            self.board.live_status_text = None
            self.board.env_warning_text = ""
            self.board.env_warning_level = "ok"
            self.board.two_hand_zoom_text = ""
            self._two_hand_zoom.reset()
            self._palm_erasing_now = False
            self.board.palm_erasing = False
            self.board.effective_eraser_radius = None
            self._frame_synced = False
            self.camera_toggle.setEnabled(bool(self.camera_select.count()))
            self.refresh.setEnabled(True)
            self._update_camera_pill_state()
            self.statusBar().showMessage(error or "Kamera kapalı")
            if self.pending_restart and not self.closing:
                self.pending_restart = False
                self._start_camera()
            elif self.closing and self.scan is None:
                self.close()
            return
        if self.paused or error:
            if error and not self.paused:
                self._stop_camera()
                self.statusBar().showMessage(error)
            return

        if self._dialog_open:
            session.output.drain()
            self._frame_synced = False
            frame = session.frames.peek()
            if frame is not None and frame is not self.board.frame:
                self.board.set_frame(frame)
                self.board.update()
            return

        if actual and actual != self.format_seen:
            if self.format_seen is not None:
                self._reset_gesture()
            self.format_seen = actual
            self.toolbar.set_bounds(Fit(0.0, 0.0, float(BOARD_SIZE[0]), float(BOARD_SIZE[1])))
            width, height = actual.size
            requested = session.camera.requested
            fps = f"{actual.fps:g} FPS" if actual.fps > 0 else "sürücü FPS bildirmedi"
            requested_backend = getattr(session.camera.device, "backend", "")
            actual_backend = (
                getattr(actual, "backend", "")
                or getattr(session.camera, "actual_backend", "")
                or requested_backend
            )
            if actual_backend and requested_backend not in ("", "AUTO", actual_backend):
                backend_text = f"Arka uç: {actual_backend} ({requested_backend} yerine)"
            elif actual_backend:
                backend_text = f"Arka uç: {actual_backend}"
            else:
                backend_text = ""
            backend_part = f" · {backend_text}" if backend_text else ""
            self.statusBar().showMessage(
                f"İstenen {requested.size[0]}×{requested.size[1]} @ {requested.fps:g} | "
                f"Kare {width}×{height} · {fps}{backend_part} | {self._gesture_hint()}"
            )
        render = False
        observations, dropped = session.output.drain()
        if dropped:
            self.metrics.delivery_dropped(dropped)
            self._reset_gesture(discard_inflight=False)
        now = perf_counter_ns()
        latest_obs = None
        for observation in observations:
            if observation.time_ns < self.accept_from:
                continue
            if actual and observation.frame_size != actual.size:
                continue
            latest_obs = observation
            self.toolbar.set_bounds(Fit(0.0, 0.0, float(BOARD_SIZE[0]), float(BOARD_SIZE[1])))
            self.last_observation_wall_ns = now
            if (
                hasattr(self, "_calibration_countdown_timer")
                and self._calibration_countdown_timer.isActive()
                and self._calibrator is None
            ):
                if self.gesture.active or self.gesture.palm_erasing:
                    self._reset_gesture(discard_inflight=False)
                self.board.cursor = self.board.raw_cursor = None
                self.board.pinch_closeness = 0.0
                self.board.observation = observation
                self.board.live_status_text = f"Kalibrasyon başlıyor ({self._calibration_countdown_sec})…"
                self.board.live_status_color = "#38bdf8"
                render = True
                continue
            if self._calibrator is not None:
                cal_result = self._calibrator.feed(observation)
                if cal_result is not None:
                    new_start, new_end = cal_result
                    self._calibrator = None
                    self.calibrate_btn.setText("Elimi Tanı (Otomatik Ayar)")
                    self.pinch_start_spin.blockSignals(True)
                    self.pinch_end_spin.blockSignals(True)
                    self.pinch_start_spin.setValue(new_start)
                    self.pinch_end_spin.setValue(new_end)
                    self.pinch_start_spin.blockSignals(False)
                    self.pinch_end_spin.blockSignals(False)
                    self._gesture_settings()
                    summary = f"Başlangıç: {new_start:.2f} · Bırakma: {new_end:.2f}"
                    self._update_calibration_card("done", 100, True, summary=summary)
                    self._calibration_done_timer.start(1800)
                    self.statusBar().showMessage(
                        f"Kalibrasyon tamamlandı: Başlangıç={new_start:.2f}, Bırakma={new_end:.2f}"
                    )
                else:
                    pct = max(0, min(100, int(round(self._calibrator.progress * 100))))
                    pause_rem_s = self._calibrator.pinch_pause_remaining_s
                    pause_sec = int(ceil(pause_rem_s)) if pause_rem_s > 0.0 else 0
                    self._update_calibration_card(
                        self._calibrator.stage,
                        pct,
                        hand_detected=observation.detected,
                        pause_sec=pause_sec,
                        is_stable=self._calibrator.is_stable,
                    )
                    if self._calibrator.stage == "open":
                        self.statusBar().showMessage(f"Kalibrasyon 1/2: Elini açık tut (%{pct})")
                    elif pause_sec > 0:
                        self.statusBar().showMessage(
                            f"Kalibrasyon 2/2: Şimdi parmaklarını birleştir ({pause_sec} sn)..."
                        )
                    elif not self._calibrator.is_stable or pct == 0:
                        self.statusBar().showMessage(
                            "Kalibrasyon 2/2: Parmaklarını birleştirip sabit tut..."
                        )
                    else:
                        self.statusBar().showMessage(
                            f"Kalibrasyon 2/2: Başparmak ve işaret parmağını birleştir (%{pct})"
                        )
                self.board.observation = observation
                self.board.live_status_text = "El kalibrasyonu yapılıyor…"
                self.board.live_status_color = "#38bdf8"
                render = True
                continue
            if self.input_mode == "pointer_only":
                if self.gesture.active:
                    self.gesture.reset()
                self.board.cursor = self.board.raw_cursor = None
                self.board.pinch_closeness = 0.0
                self.board.observation = observation
                self.board.drawing_active = self._pointer_active and self.drawing.tool != "pointer"
                self.board.live_status_text = "Sadece Fare modu · El yazımı için 'I' tuşuna bas"
                self.board.live_status_color = "#f59e0b"
                render = True
                continue
            if not self._air_control_enabled:
                self.board.cursor = None
                self.board.raw_cursor = None
                self.board.observation = None
                self.board.pinch_closeness = 0.0
                self.board.air_dwell_progress = 0.0
                self.board.two_hand_zoom_text = ""
                self.board.drawing_active = self._pointer_active and self.drawing.tool != "pointer"
                self._two_hand_zoom.reset()
                if hasattr(self, "air_cursor_overlay"):
                    self.air_cursor_overlay.clear()
                render = True
                continue
            if not self._pointer_active and not self.roi_mode:
                img_zoom = self.board.bg_image is not None and self.board.bg_image_selected
                shape_zoom = (not img_zoom) and bool(self.drawing.selected_uids)
                can_zoom_target = img_zoom or shape_zoom or (self.board.guide != "none")
                single_hand_drawing = bool(
                    self.drawing.active is not None
                    or self.drawing.has_active
                    or self.gesture.active
                    or self._palm_erasing_now
                )
                has_selected_target = bool(
                    img_zoom or (self.drawing.tool == "select" and self.drawing.selected_uids)
                )
                allow_two_hand_override = has_selected_target and bool(
                    getattr(observation, "two_hands_detected", False)
                )
                if not can_zoom_target or (
                    single_hand_drawing
                    and not self._two_hand_zoom.active
                    and not allow_two_hand_override
                ):
                    if self._shape_zoom_active:
                        self.drawing.commit_selection_transform()
                        self._shape_zoom_active = False
                        self._shape_zoom_scale = 1.0
                        self._shape_zoom_angle = 0.0
                    self._two_hand_zoom.reset()
                    if self.board.two_hand_zoom_text:
                        self.board.two_hand_zoom_text = ""
                else:
                    if img_zoom:
                        cur_scale = self.board.bg_image_scale
                        cur_angle = self.board.bg_image_angle
                    elif shape_zoom:
                        cur_scale = self._shape_zoom_scale
                        cur_angle = self._shape_zoom_angle
                    else:
                        cur_scale = self.board.guide_scale
                        cur_angle = None
                    prev_confirm = self._two_hand_zoom.confirm_frames
                    if not (img_zoom or shape_zoom):
                        self._two_hand_zoom.confirm_frames = max(prev_confirm, 5)
                    try:
                        zh_active, zh_scale = self._two_hand_zoom.update(
                            observation,
                            cur_scale,
                            min_scale=0.25 if (img_zoom or shape_zoom) else 0.5,
                            max_scale=2.5,
                            current_angle=cur_angle,
                            mirror=self.gesture.mirror,
                        )
                    finally:
                        self._two_hand_zoom.confirm_frames = prev_confirm
                    if zh_active:
                        if self._air_bg_dragging:
                            self._air_bg_dragging = False
                            self._toolbar_captured = False
                            self.board.end_bg_drag()
                        if self.gesture.active or self.gesture.palm_erasing or self._palm_erasing_now or self.drawing.has_active:
                            self.gesture.reset()
                            self.drawing.finish()
                            self._palm_erasing_now = False
                            self.board.palm_erasing = False
                            self.board.effective_eraser_radius = None
                        self.gesture.palm_eraser = False
                        if img_zoom:
                            if zh_scale is not None:
                                self.board.set_background_image_scale(zh_scale)
                                self._sync_bg_image_controls()
                            if self._two_hand_zoom.target_angle is not None:
                                self.board.set_background_image_angle(self._two_hand_zoom.target_angle)
                            shown_scale = zh_scale if zh_scale is not None else cur_scale
                            angle_part = (
                                f" · {int(round(self.board.bg_image_angle))}°"
                                if abs(self.board.bg_image_angle) >= 1.0
                                else ""
                            )
                            self.board.two_hand_zoom_text = f"İki El Yakınlaştırma (Resim) • %{int(round(shown_scale * 100))}{angle_part}"
                        elif shape_zoom:
                            if not self._shape_zoom_active:
                                self._shape_zoom_scale = 1.0
                                self._shape_zoom_angle = 0.0
                                self.drawing.begin_selection_transform()
                                self._shape_zoom_active = True
                            if zh_scale is not None:
                                self._shape_zoom_scale = zh_scale
                            if self._two_hand_zoom.target_angle is not None:
                                self._shape_zoom_angle = self._two_hand_zoom.target_angle
                            self.drawing.transform_selection(self._shape_zoom_scale, self._shape_zoom_angle)
                            angle_part = (
                                f" · {int(round(self._shape_zoom_angle))}°"
                                if abs(self._shape_zoom_angle) >= 1.0
                                else ""
                            )
                            self.board.two_hand_zoom_text = f"İki El Dönüştürme (Şekil) • %{int(round(self._shape_zoom_scale * 100))}{angle_part}"
                        else:
                            if zh_scale is not None and self.board.guide != "none":
                                self._set_guide_scale(zh_scale, debounce_save=True)
                            shown_scale = zh_scale if zh_scale is not None else cur_scale
                            self.board.two_hand_zoom_text = f"İki El Yakınlaştırma (Ölçek) • %{int(round(shown_scale * 100))}"
                        self.board.observation = observation
                        self.board.drawing_active = False
                        render = True
                        continue
                    else:
                        if self._shape_zoom_active:
                            self.drawing.commit_selection_transform()
                            self._shape_zoom_active = False
                            self._shape_zoom_scale = 1.0
                            self._shape_zoom_angle = 0.0
                        if self.board.two_hand_zoom_text:
                            self.board.two_hand_zoom_text = ""
            palm_open_now = bool(
                observation.detected
                and len(observation.landmarks) == 21
                and is_open_palm(
                    observation.landmarks,
                    observation.frame_size[0] / max(1, observation.frame_size[1]),
                    observation.depths,
                    self.gesture.z_weight,
                )
            )
            if self.gesture.palm_erasing or self._palm_erasing_now:
                self._palm_ui_lock_until_ns = max(self._palm_ui_lock_until_ns, now + PALM_UI_LOCK_NS)
            self.gesture.palm_eraser = self._effective_palm_eraser_enabled()
            for event in self.gesture.update(observation):
                if event.eraser:
                    self._palm_ui_lock_until_ns = max(self._palm_ui_lock_until_ns, now + PALM_UI_LOCK_NS)
                if self._pointer_active:
                    continue
                if self.roi_mode:
                    if event.kind == "begin" and event.point is not None:
                        self._roi_hand_active = True
                        self._roi_anchor = event.point
                        self.board.roi_rect = (*event.point, *event.point)
                    elif event.kind == "point" and self._roi_hand_active and self._roi_anchor is not None and event.point is not None:
                        self.board.roi_rect = (*self._roi_anchor, *event.point)
                    elif event.kind == "end" and self._roi_hand_active and self._roi_anchor is not None:
                        end_pt = self.gesture.cursor or self._roi_anchor
                        rect = (*self._roi_anchor, *end_pt)
                        self._roi_hand_active = False
                        self._roi_anchor = None
                        self.board.roi_rect = None
                        self.roi_mode = self.board.roi_mode = False
                        if hasattr(self, "equation_panel"):
                            self.equation_panel.set_roi_active(False)
                        self._run_roi_ocr(rect)
                    continue
                if event.kind == "begin":
                    if event.eraser:
                        self._handle_drawing_event(event)
                        continue
                    ui_click_locked = bool(
                        self.gesture.palm_erasing
                        or self._palm_erasing_now
                        or palm_open_now
                        or now < self._palm_ui_lock_until_ns
                    )
                    if self.board.hit_status_close(event.point):
                        if not ui_click_locked:
                            self._toolbar_captured = True
                        else:
                            self._toolbar_captured = True
                        continue
                    air_btn, in_floating_ui, root_pt = self._air_button_at_board_point(event.point)
                    if ui_click_locked:
                        if in_floating_ui or (
                            self.layout_mode == "odak"
                            and not self.toolbar.collapsed
                            and (self.toolbar.hit_test(event.point) is not None or self.toolbar.contains_panel(event.point))
                        ):
                            self._toolbar_captured = True
                            continue
                    else:
                        if in_floating_ui and root_pt is not None:
                            hit_sl = False
                            for sl in self._air_slider_candidates():
                                sl_local = sl.mapFrom(self._root, root_pt)
                                pad_x = 0 if air_btn is not None else 8
                                pad_y = 4 if air_btn is not None else 12
                                if -pad_x <= sl_local.x() <= sl.width() + pad_x and -pad_y <= sl_local.y() <= sl.height() + pad_y:
                                    self._air_drag_slider = sl
                                    sl.setValue(self._slider_value_from_x(sl, float(sl_local.x())))
                                    self._toolbar_captured = True
                                    hit_sl = True
                                    break
                            if hit_sl:
                                continue
                        if air_btn is not None:
                            self._air_dwell_fired = True
                            self.board.air_dwell_progress = 0.0
                            air_btn.click()
                            self._toolbar_captured = True
                            continue
                        if in_floating_ui:
                            self._toolbar_captured = True
                            continue
                        if self._active_popover_name:
                            self._close_all_popovers()
                        if self.layout_mode == "odak" and not self.toolbar.collapsed:
                            hit = self.toolbar.hit_test(event.point)
                            if hit is not None:
                                self._activate_toolbar_button(hit.id)
                                self._toolbar_captured = True
                                continue
                            if self.toolbar.contains_panel(event.point):
                                self._toolbar_captured = True
                                continue
                            if self.toolbar.open_panel is not None:
                                self.toolbar.close_popover()
                    if self._handle_air_bg_image_event(event):
                        continue
                    self._handle_drawing_event(event)
                elif event.kind == "point":
                    if event.eraser:
                        self._handle_drawing_event(event)
                    elif self._air_drag_slider is not None:
                        sl = self._air_drag_slider
                        if sl.isVisible() and event.point is not None:
                            rpt = self._board_to_root(event.point)
                            if rpt is not None:
                                sl_local = sl.mapFrom(self._root, rpt)
                                sl.setValue(self._slider_value_from_x(sl, float(sl_local.x())))
                        continue
                    elif self._handle_air_bg_image_event(event):
                        continue
                    elif not self._toolbar_captured:
                        if (
                            self.gesture.active
                            and self.drawing.tool == "pen"
                            and self.drawing.active is None
                            and event.point is not None
                        ):
                            _air_b, in_ui, _rpt = self._air_button_at_board_point(event.point)
                            if not in_ui:
                                self._handle_drawing_event(
                                    PenEvent("begin", event.time_ns, event.point, event.ratio)
                                )
                        self._handle_drawing_event(event)
                elif event.kind == "end":
                    if self._air_drag_slider is not None:
                        self._air_drag_slider = None
                        self._toolbar_captured = False
                        continue
                    if event.eraser:
                        self._handle_drawing_event(event)
                    elif self._handle_air_bg_image_event(event):
                        continue
                    elif self._toolbar_captured:
                        self._toolbar_captured = False
                        if self.drawing.has_active:
                            self._handle_drawing_event(event)
                    else:
                        self._handle_drawing_event(event)
            if self.gesture.double_open_clear and self.gesture.consume_clear_board_gesture():
                if self._palm_erasing_now or self.board.palm_erasing:
                    self._palm_erasing_now = False
                    self.board.palm_erasing = False
                    self.board.effective_eraser_radius = None
                    self.drawing.finish()
                self._palm_ui_lock_until_ns = max(self._palm_ui_lock_until_ns, now + PALM_UI_LOCK_NS)
                if self.drawing.strokes and not self.clear_confirm_card.isVisible():
                    self._show_clear_confirm_card()
            palm_ui_blocked = bool(
                self.gesture.palm_erasing
                or self._palm_erasing_now
                or palm_open_now
                or now < self._palm_ui_lock_until_ns
            )
            if (
                not self._pointer_active
                and not self.roi_mode
                and not palm_ui_blocked
                and observation.detected
                and self.gesture.cursor is not None
            ):
                if self.layout_mode == "odak" and not self.toolbar.collapsed:
                    dwell_hit = self.toolbar.hover(
                        self.gesture.cursor,
                        now,
                        self.drawing.has_active or self._toolbar_captured,
                    )
                    if dwell_hit is not None:
                        self._activate_toolbar_button(dwell_hit)

                # Floating Dock & Header air-hover / 600ms dwell click
                if not self.drawing.has_active and not self._toolbar_captured and not self._palm_erasing_now:
                    air_btn, in_ui, root_pt = self._air_button_at_board_point(self.gesture.cursor)
                    if air_btn is not None:
                        if air_btn is not self._air_hover_btn:
                            self._set_air_hover_button(air_btn)
                            self._air_dwell_start_ns = now
                            self._air_dwell_fired = False
                        elapsed = now - (self._air_dwell_start_ns or now)
                        self._air_outside_popover_since_ns = None
                        # Auto-open dock popover smoothly on short finger hover (220 ms)
                        for pname, trig in self._popover_triggers.items():
                            if air_btn is trig and elapsed >= 220_000_000 and self._active_popover_name != pname:
                                self._open_dock_popover(pname)
                                break
                        progress = min(1.0, elapsed / DWELL_NS) if not self._air_dwell_fired else 0.0
                        self.board.air_dwell_progress = progress
                        self.air_cursor_overlay.set_state(root_pt, progress, True)
                        if not self._air_dwell_fired and elapsed >= DWELL_NS:
                            self._air_dwell_fired = True
                            self.board.air_dwell_progress = 0.0
                            air_btn.click()
                    elif in_ui:
                        self._set_air_hover_button(None)
                        self._air_dwell_start_ns = None
                        self._air_dwell_fired = False
                        self.board.air_dwell_progress = 0.0
                        self.air_cursor_overlay.set_state(root_pt, 0.0, False)
                    else:
                        self._clear_air_dock_hover()
                        if self._active_popover_name:
                            if self._air_outside_popover_since_ns is None:
                                self._air_outside_popover_since_ns = now
                            elif now - self._air_outside_popover_since_ns > 550_000_000:
                                self._close_all_popovers()
                                self._air_outside_popover_since_ns = None
                else:
                    self._clear_air_dock_hover()
            else:
                self.toolbar.clear_hover()
                self._clear_air_dock_hover()
            self.board.cursor = None if self._pointer_active else self.gesture.cursor
            self.board.raw_cursor = None if self._pointer_active else self.gesture.raw_cursor
            self.board.pinch_closeness = 0.0 if self._pointer_active else self.gesture.pinch_closeness
            self.board.observation = observation
            palm_active = bool(self._palm_erasing_now and not self._pointer_active)
            self.board.palm_erasing = palm_active
            self.board.effective_eraser_radius = (
                float(self._palm_eraser_radius()) if palm_active else None
            )
            self.board.drawing_active = bool(self.drawing.has_active or palm_active)
            two_hand_target_selected = bool(
                self.board.bg_image_selected
                or (
                    self.drawing.tool == "select"
                    and bool(getattr(self.drawing, "selected_uids", None))
                )
            )
            stroke_locked = bool(
                (
                    self.drawing.active is not None
                    or self.drawing.active_shape is not None
                    or self.gesture.active
                )
                and not self._pointer_active
                and not self._palm_erasing_now
                and not two_hand_target_selected
            )
            if hasattr(session, "set_stroke_lock"):
                session.set_stroke_lock(stroke_locked)
            if hasattr(session, "set_tracking_mode"):
                session.set_tracking_mode(self.gesture.mode)
            self._update_live_status_badge(observation)
            self._update_live_ratio_label()
            render = True

        synced_lookup = (
            getattr(session, "tracked_frame", None)
            if (self.input_mode != "pointer_only" and self._air_control_enabled)
            else None
        )
        target_frame = None
        if synced_lookup is not None:
            if latest_obs is not None:
                matched = synced_lookup(latest_obs.time_ns)
                if matched is not None:
                    if (
                        self.board.frame is None
                        or self._frame_synced
                        or matched.sequence >= self.board.frame.sequence
                    ):
                        target_frame = matched
                        self._frame_synced = True
                else:
                    self._frame_synced = False
                    target_frame = session.frames.peek()
            else:
                tracking_fresh = (
                    self.board.frame is not None
                    and self.last_observation_wall_ns is not None
                    and now - self.last_observation_wall_ns <= SYNC_FALLBACK_NS
                )
                if not tracking_fresh:
                    self._frame_synced = False
                    target_frame = session.frames.peek()
        else:
            self._frame_synced = False
            target_frame = session.frames.peek()

        if target_frame is not None and target_frame is not self.board.frame:
            self.board.set_frame(target_frame)
            render = True

        if not observations and (self.toolbar.hovered_id is not None or self._air_hover_btn is not None) and (
            self.gesture.palm_erasing
            or self._palm_erasing_now
            or now < self._palm_ui_lock_until_ns
            or self.last_observation_wall_ns is None
            or now - self.last_observation_wall_ns > BRIEF_LOSS_NS
        ):
            self.toolbar.clear_hover()
            self._clear_air_dock_hover()
            render = True
        if (
            self.gesture.last_time is not None
            and self.last_observation_wall_ns is not None
            and now - self.last_observation_wall_ns > max(TRACKING_GAP_NS, 500_000_000)
        ):
            self._reset_gesture(discard_inflight=False)
        self._env_check_counter = (self._env_check_counter + 1) % 8
        if self._env_check_counter == 0 and self.board._raw_pixels is not None:
            env = assess_environment(self.board._raw_pixels, latest_obs or self.board.observation)
            if env.message != self.board.env_warning_text or env.level != self.board.env_warning_level:
                self.board.env_warning_text = env.message
                self.board.env_warning_level = env.level
                render = True
        if render:
            self.board.update()
            if getattr(self, "aero_glass", False):
                self._refresh_aero_glass_panels(throttled=True)

    def _set_width(self, width):
        self.drawing.width = width
        if self.drawing.tool == "select" and getattr(self.drawing, "selected_uids", None):
            if self.drawing.restyle_selected(width=int(width)):
                self.page_manager.snapshot_from(self.drawing, self.board)
        self._sync_controls_from_drawing()
        self.board.update()

    def _tool_changed(self, erase):
        self._reset_gesture()
        self.drawing.tool = "eraser" if erase else "pen"
        self.toolbar.close_popover()
        self._sync_controls_from_drawing()
        self.board.update()

    def _update_color(self):
        if self.drawing.color == "rainbow":
            border = (
                "qlineargradient(x1:0, y1:0, x2:1, y2:0, "
                "stop:0 #e53935, stop:0.33 #fb8c00, stop:0.66 #43a047, stop:1 #1e88e5)"
            )
        else:
            border = self.drawing.color
        self.color.setStyleSheet(f"QPushButton {{ border-bottom: 3px solid {border}; padding: 4px 8px; }}")

        for hex_c, sw in self.studio_color_buttons.items():
            sel = self.drawing.color.lower() == hex_c.lower()
            ring = "#ffffff" if sel else "#2e2e32"
            bw = "2px" if sel else "1px"
            sw.setStyleSheet(
                f"QPushButton {{ background: {hex_c}; border: {bw} solid {ring}; border-radius: 8px; padding: 0; outline: none; }}"
            )
        light_ui = self._is_light_ui()
        _tk = _normalize_ui_theme(self.ui_theme)
        sel_ring = "#007AFF" if _tk == "goodnotes_light" else ("#EBEBEA" if _tk == "notion_dark" else "#0A84FF")
        idle_ring = "rgba(29, 29, 31, 64)" if light_ui else "rgba(255, 255, 255, 56)"
        primary_ink = self._primary_ink_color(light_ui)
        cur_col_l = (self.drawing.color or "").lower()
        for hex_c, sw in self.ders_color_buttons.items():
            if hex_c == "#0f172a":
                display_hex = primary_ink
                sw.setToolTip("Siyah" if light_ui else "Beyaz")
                sel = (
                    cur_col_l in ("#0f172a", "#000000", "#1d1d1f")
                    if light_ui
                    else cur_col_l in ("#ffffff", "#fafafa")
                )
            else:
                display_hex = hex_c
                sel = cur_col_l == hex_c.lower()
            if isinstance(sw, ColorSwatchButton):
                sw.set_swatch(display_hex, selected=sel, ring_color=sel_ring, idle_ring_color=idle_ring)
        if hasattr(self, "dock_color_picker_btn") and isinstance(self.dock_color_picker_btn, ColorSwatchButton):
            is_primary = (
                (cur_col_l in ("#0f172a", "#000000", "#1d1d1f") if light_ui else cur_col_l in ("#ffffff", "#fafafa"))
                or cur_col_l in ("#e53935", "#1d4ed8")
            )
            self.dock_color_picker_btn.set_swatch(
                selected=not is_primary,
                ring_color=sel_ring,
                idle_ring_color=idle_ring,
                center_color=(self.drawing.color if not is_primary else None),
            )
        if hasattr(self, "_color_pop_buttons"):
            for hex_c, cb in self._color_pop_buttons.items():
                cb.set_swatch(
                    hex_c,
                    selected=(cur_col_l == hex_c.lower()),
                    ring_color=sel_ring,
                    idle_ring_color=idle_ring,
                )
        if hasattr(self, "ders_rainbow_btn") and isinstance(self.ders_rainbow_btn, ColorSwatchButton):
            self.ders_rainbow_btn.set_swatch(
                selected=(cur_col_l == "rainbow"),
                ring_color=sel_ring,
                idle_ring_color=idle_ring,
            )
        if hasattr(self, "_pop_color_buttons"):
            for hex_c, cb in self._pop_color_buttons.items():
                sel = cur_col_l == hex_c.lower()
                if isinstance(cb, ColorSwatchButton):
                    cb.set_swatch(hex_c, selected=sel, ring_color=sel_ring, idle_ring_color=idle_ring)
        if hasattr(self, "_pop_custom_color_btn") and isinstance(self._pop_custom_color_btn, ColorSwatchButton):
            self._pop_custom_color_btn.set_swatch(
                selected=False,
                ring_color=sel_ring,
                idle_ring_color=idle_ring,
                plus_fg="#1D1D1F" if light_ui else "#F5F5F7",
            )
        self._sync_dock_thickness_controls()

    def _choose_color(self):
        self._reset_gesture()
        self._dialog_open = True
        try:
            initial = QColor("#38bdf8" if self.drawing.color == "rainbow" else self.drawing.color)
            color = QColorDialog.getColor(initial, self, "Kalem rengi")
        finally:
            self._dialog_open = False
            if self.session is not None:
                self.session.output.drain()
            self._reset_gesture()
        if color.isValid():
            if self.drawing.tool == "select" and getattr(self.drawing, "selected_uids", None):
                self.drawing.color = color.name()
                if self.drawing.restyle_selected(color=color.name()):
                    self.page_manager.snapshot_from(self.drawing, self.board)
                self._sync_controls_from_drawing()
                self.board.update()
                return
            self.drawing.color = color.name()
            if self.drawing.tool not in ("pen", "shape"):
                self.drawing.tool = "pen"
            self._sync_controls_from_drawing()
            self.board.update()

    def _undo(self):
        self._reset_gesture()
        if self.drawing.undo():
            if hasattr(self, "equation_panel"):
                self.equation_panel.sync_from_strokes(self.drawing.strokes)
            self.statusBar().showMessage("Son işlem geri alındı.")
        self.board.update()

    def _redo(self):
        self._reset_gesture()
        if self.drawing.redo():
            if hasattr(self, "equation_panel"):
                self.equation_panel.sync_from_strokes(self.drawing.strokes)
            self.statusBar().showMessage("İşlem ileri alındı.")
        self.board.update()

    def _update_live_status_badge(self, observation):
        if self.input_mode == "pointer_only":
            self.board.live_status_text = None
            return
        if not observation.detected:
            self._palm_erasing_now = False
            self.board.palm_erasing = False
            self.board.effective_eraser_radius = None
            self.board.live_status_text = "Elini kameraya göster"
            self.board.live_status_color = "#94a3b8"
        elif self._palm_erasing_now or (self.board.drawing_active and self.drawing.tool == "eraser"):
            self.board.live_status_text = "Siliyor (Avuç İçi)" if self._palm_erasing_now else "Siliyor"
            self.board.live_status_color = "#f97316"
        elif self.board.drawing_active:
            self.board.live_status_text = "Yazıyor"
            self.board.live_status_color = "#22c55e"
        else:
            self.board.live_status_text = (
                "Hazır — yazmak için parmaklarını birleştir"
                if self.gesture.mode == "pinch"
                else "Hazır — yazmak için işaret parmağını kaldır"
            )
            self.board.live_status_color = "#38bdf8"

    def _disarm_clear(self):
        if hasattr(self, "_clear_arm_timer") and self._clear_arm_timer.isActive():
            self._clear_arm_timer.stop()
        if getattr(self, "closing", False):
            return
        self._clear_armed = False
        if hasattr(self, "clear_btn"):
            self.clear_btn.setText("Tahtayı Temizle")
            self.clear_btn.setStyleSheet("")
        if hasattr(self, "ders_clear_btn"):
            self.ders_clear_btn.setText("Temizle")
            self.ders_clear_btn.setStyleSheet("")
        if hasattr(self, "header_clear_btn"):
            self.header_clear_btn.setText("🗑 Temizle")
            self.header_clear_btn.setStyleSheet("")

    def _request_clear(self):
        if not self.drawing.strokes:
            self._clear()
            return
        if not self._clear_armed:
            self._clear_armed = True
            warn_qss = (
                "QPushButton, QToolButton { background-color: #b91c1c; color: #ffffff; border-color: #ef4444; border-radius: 14px; font-weight: 700; }"
            )
            self.clear_btn.setText("Emin misin? Tekrar tıkla")
            self.clear_btn.setStyleSheet(warn_qss)
            if hasattr(self, "ders_clear_btn"):
                self.ders_clear_btn.setText("Emin misin?")
                self.ders_clear_btn.setStyleSheet(warn_qss)
            if hasattr(self, "header_clear_btn"):
                self.header_clear_btn.setText("Emin misin?")
                self.header_clear_btn.setStyleSheet(warn_qss)
            self.statusBar().showMessage("Tahtayı temizlemek için 3 saniye içinde tekrar tıkla.")
            self._clear_arm_timer.start()
            return
        self._clear()

    def _clear(self):
        self._cancel_double_open_clear()
        self._disarm_clear()
        self._reset_gesture()
        had_strokes = bool(self.drawing.strokes)
        self.drawing.clear()
        if hasattr(self, "equation_panel"):
            self.equation_panel.clear_plotted_entries()
        self.toolbar.close_popover()
        if had_strokes:
            self.statusBar().showMessage("Tahta temizlendi (geri almak için Geri Al veya Ctrl+Z'ye bas).")
        self.board.update()

    def _fullscreen(self):
        if self.isFullScreen():
            self._exit_fullscreen()
        else:
            self._was_maximized = self.isMaximized()
            self._close_all_popovers()
            self.header_bar.hide()
            self.studio_rail.hide()
            self.studio_inspector.hide()
            self.settings_toggle.setChecked(False)
            self.settings_drawer.hide()
            self.statusBar().hide()
            self.showFullScreen()
            if hasattr(self, "fullscreen_fab"):
                self.fullscreen_fab.setText("✕ Tam Ekrandan Çık")
                self.fullscreen_fab.setStyleSheet(
                    "QPushButton#FullscreenFab { background-color: #b91c1c; color: #ffffff; border: 1px solid #ef4444; }"
                    "QPushButton#FullscreenFab:hover { background-color: #991b1b; }"
                )
                self.fullscreen_fab.show()
            if hasattr(self, "fullscreen_esc_toast"):
                self.fullscreen_esc_toast.show()
                QTimer.singleShot(3500, self.fullscreen_esc_toast, self.fullscreen_esc_toast.hide)
            self._position_floating_settings()
            QTimer.singleShot(50, self, self._position_floating_settings)
            QTimer.singleShot(200, self, self._position_floating_settings)

    def _set_focus_overlay_mode(self, mode: str):
        if mode not in FOCUS_OVERLAY_ORDER:
            mode = "none"
        self.board.set_focus_overlay_mode(mode)
        if hasattr(self, "focus_overlay_btn"):
            _tk = _normalize_ui_theme(self.ui_theme)
            _fcol = "#007AFF" if _tk == "goodnotes_light" else ("#EBEBEA" if _tk == "notion_dark" else "#0A84FF")
            if mode == "curtain":
                self.focus_overlay_btn.setText("↕ Perde")
                self.focus_overlay_btn.setStyleSheet(f"QPushButton#HeaderPill {{ border-color: {_fcol}; color: {_fcol}; }}")
            elif mode == "spotlight":
                self.focus_overlay_btn.setText("🔦 Spot")
                self.focus_overlay_btn.setStyleSheet(f"QPushButton#HeaderPill {{ border-color: {_fcol}; color: {_fcol}; }}")
            else:
                self.focus_overlay_btn.setText("🔦 Odak")
                self.focus_overlay_btn.setStyleSheet("")
        self.statusBar().showMessage(f"Odak modu: {FOCUS_OVERLAY_LABELS.get(mode, mode)}")

    def _cycle_focus_overlay_mode(self):
        cur = getattr(self.board, "focus_overlay_mode", "none")
        idx = (FOCUS_OVERLAY_ORDER.index(cur) + 1) % len(FOCUS_OVERLAY_ORDER) if cur in FOCUS_OVERLAY_ORDER else 0
        self._set_focus_overlay_mode(FOCUS_OVERLAY_ORDER[idx])

    def _exit_fullscreen(self):
        if hasattr(self, "clear_confirm_card") and self.clear_confirm_card.isVisible():
            self._cancel_double_open_clear()
            return
        if getattr(self.board, "focus_overlay_mode", "none") != "none":
            self._set_focus_overlay_mode("none")
            return
        if hasattr(self, "page_drawer") and self.page_drawer.isVisible():
            self._close_page_drawer()
            return
        if self.isFullScreen():
            if self._was_maximized:
                self.showMaximized()
            else:
                self.showNormal()
            self.header_bar.show()
            if hasattr(self, "fullscreen_fab"):
                self.fullscreen_fab.setText("⛶ Tam Ekran")
                self.fullscreen_fab.setStyleSheet("")
            if hasattr(self, "fullscreen_esc_toast"):
                self.fullscreen_esc_toast.hide()
            self.settings_drawer.setVisible(self.settings_toggle.isChecked())
            self.set_layout_mode(self.layout_mode)
            QTimer.singleShot(50, self, self._position_floating_settings)
        elif self.board.bg_image_selected:
            self.board.set_background_image_selected(False)

    def _landmarks_toggled(self, checked):
        self.board.show_landmarks = checked
        self.board.update()

    def _scroll_developer_into_view(self):
        if getattr(self, "closing", False) or not hasattr(self, "_settings_scroll"):
            return
        if not self.developer_toggle.isChecked() or not self.developer.isVisible():
            return
        self._settings_scroll.ensureWidgetVisible(self.developer, 0, 24)

    def _developer_toggled(self, checked):
        if checked:
            if not self.settings_toggle.isChecked():
                self.settings_toggle.setChecked(True)
            if hasattr(self, "advanced_toggle") and not self.advanced_toggle.isChecked():
                self.advanced_toggle.setChecked(True)
        prev_updates = self.settings_drawer.updatesEnabled()
        self.settings_drawer.setUpdatesEnabled(False)
        try:
            self.developer.setVisible(checked)
            if hasattr(self, "_settings_drawer_layout"):
                self._settings_drawer_layout.activate()
            if hasattr(self, "_settings_drawer_content"):
                self._settings_drawer_content.adjustSize()
        finally:
            self.settings_drawer.setUpdatesEnabled(prev_updates)
        if prev_updates:
            self.settings_drawer.repaint()
        self.board.show_debug_cursors = bool(checked)
        self.board.update()
        if checked:
            self.meter = ProcessMeter()
            self.metrics_timer.start(1000)
            self._metrics_tick(initial=True)
            if hasattr(self, "_settings_scroll"):
                self._scroll_developer_into_view()
                QTimer.singleShot(0, self, self._scroll_developer_into_view)
        else:
            self.metrics_timer.stop()

    def _metrics_tick(self, initial=False):
        data = self.metrics.snapshot()
        cpu, ram = (None, resident_bytes()) if initial else self.meter.sample()
        processing, model = data["processing"], data["model"]
        cpu_label = f"{cpu:.1f}%" if cpu is not None else "—"
        ram_label = f"{ram / (1024 ** 2):.1f} MiB" if ram is not None else "—"
        duration = lambda n: f"{n:.2f}" if n is not None else "—"
        overwritten = self.session.frames.overwritten if self.session is not None else 0
        hand = self.board.observation is not None and self.board.observation.detected
        backend_label = "—"
        if self.session is not None:
            fmt_backend = getattr(self.format_seen, "backend", "") if self.format_seen is not None else ""
            cam = getattr(self.session, "camera", None)
            cam_backend = getattr(cam, "actual_backend", "") if cam is not None else ""
            dev_backend = getattr(getattr(cam, "device", None), "backend", "") if cam is not None else ""
            backend_label = fmt_backend or cam_backend or dev_backend or "—"
        self._update_live_ratio_label()
        self.readout.setText(
            f"Kamera {data['capture_fps']:.1f} FPS · Takip {data['tracking_fps']:.1f} FPS · "
            f"Render {data['render_fps']:.1f} FPS · Arka uç {backend_label} · "
            f"El {'algılandı' if hand else 'algılanmadı'}\n"
            f"Model ort. {duration(model.mean)} ms · Kare işleme (ort./P50/P95/P99) "
            f"{duration(processing.mean)} / {duration(processing.p50)} / "
            f"{duration(processing.p95)} / {duration(processing.p99)} ms\n"
            f"Süreç CPU {cpu_label} (bir mantıksal çekirdek = %100) · RAM {ram_label} · "
            f"Takipte atlanan {data['skipped']} · Üstüne yazılan {overwritten} · "
            f"Arayüzde atlanan {data['delivery_drops']}"
        )

    def _on_shown_layout_sync(self):
        if getattr(self, "closing", False):
            return
        self._position_floating_settings()
        self._sync_onboarding_card_visibility()

    def showEvent(self, event):
        super().showEvent(event)
        self._position_floating_settings()
        self._sync_onboarding_card_visibility()
        QTimer.singleShot(0, self, self._on_shown_layout_sync)
        if (
            not getattr(self, "_theme_chosen", True)
            and not getattr(self, "_theme_prompt_scheduled", False)
            and os.environ.get("QT_QPA_PLATFORM") != "offscreen"
        ):
            self._theme_prompt_scheduled = True
            QTimer.singleShot(250, self, self._show_first_launch_theme_dialog)

    def _show_first_launch_theme_dialog(self):
        if getattr(self, "_theme_chosen", False) or getattr(self, "closing", False):
            return
        self._dialog_open = True
        try:
            dlg = ThemePickerDialog(
                current_theme=_normalize_ui_theme(self.ui_theme),
                on_preview=lambda tk: self._set_ui_theme(tk, mark_chosen=False),
                parent=self,
            )
            dlg.exec()
            self._set_ui_theme(dlg.selected_theme, mark_chosen=True)
        finally:
            self._dialog_open = False
            if getattr(self, "_pending_autosave_recovery", False) and not getattr(self, "closing", False):
                self._pending_autosave_recovery = False
                QTimer.singleShot(0, self, self._check_autosave_recovery)

    def resizeEvent(self, event):
        super().resizeEvent(event)
        self._position_floating_settings()
        if hasattr(self, "bottom_reach_prompt_card") and self.bottom_reach_prompt_card.isVisible():
            self._position_bottom_reach_prompt_card()
        if hasattr(self, "clear_confirm_card") and self.clear_confirm_card.isVisible():
            self._position_clear_confirm_card()
        if hasattr(self, "update_banner") and self.update_banner.isVisible():
            self._position_update_banner()
        if hasattr(self, "equation_panel") and self.equation_panel.isVisible():
            self._position_equation_panel()
            self.equation_panel.raise_()

    def _refresh_mic_icon(self):
        if not hasattr(self, "record_mic_btn"):
            return
        active_theme = _normalize_ui_theme(self.ui_theme)
        if hasattr(self, "_record_popover"):
            self._record_popover.apply_theme(active_theme)
            self._record_popover.set_mic_state(self._record_mic_enabled)
        if active_theme == "goodnotes_light":
            on_col, off_base, off_slash = "#007AFF", "#6E6E73", "#D70015"
        elif active_theme == "notion_dark":
            on_col, off_base, off_slash = "#EBEBEA", "#9B9A97", "#E06C65"
        else:
            on_col, off_base, off_slash = "#0A84FF", "#8E8E93", "#FF453A"
        if self._record_mic_enabled:
            ico = tool_icon("mic_on", on_col, 16)
        else:
            ico = tool_icon("mic_off", off_base, 16, accent_color=off_slash)
        self.record_mic_btn.setIcon(ico)
        self.record_mic_btn.setIconSize(QSize(16, 16))
        self.record_mic_btn.setText("Mikrofon")
        self.record_mic_btn.setToolTip(
            "Video kaydında mikrofon sesini aç / kapat (Şu an: Açık)"
            if self._record_mic_enabled
            else "Video kaydında mikrofon sesini aç / kapat (Şu an: Kapalı)"
        )

    def _record_mic_toggled(self, checked: bool):
        self._record_mic_enabled = bool(checked)
        if self._record_mic_enabled:
            self._refresh_record_mic_devices()
        self._refresh_mic_icon()
        self._save_user_settings()
        self.statusBar().showMessage(
            "Video kaydı mikrofonu açık (sesli kayıt)."
            if self._record_mic_enabled
            else "Video kaydı mikrofonu kapalı (sessiz kayıt)."
        )

    def _refresh_record_mic_devices(self):
        if hasattr(self, "_record_popover"):
            self._record_popover.refresh_audio_devices(
                list_audio_input_devices(),
                self._record_mic_device,
            )

    def _record_mic_device_changed(self, _index: int):
        if not hasattr(self, "record_mic_device_combo"):
            return
        self._record_mic_device = sanitize_record_mic_device(
            self.record_mic_device_combo.currentData()
        )
        self._save_user_settings()

    def _record_keep_mp3_toggled(self, checked: bool):
        self._record_keep_mp3 = bool(checked)
        self._save_user_settings()

    def _record_include_ui_toggled(self, checked: bool):
        self._record_include_ui = bool(checked)
        self._save_user_settings()

    def _record_clean_audio_toggled(self, checked: bool):
        self._record_clean_audio = bool(checked)
        self._save_user_settings()

    def _record_quality_toggled(self, button, checked: bool):
        if not checked:
            return
        self._record_quality = sanitize_record_quality(button.property("quality"))
        self._save_user_settings()

    def _toggle_recording(self):
        """Header record button: open the options popover, or stop an active recording."""
        if self._recorder.active:
            self._stop_recording()
            return
        popover = self._record_popover
        if popover.isVisible():
            popover.hide()
            return
        self._refresh_record_mic_devices()
        popover.apply_theme(_normalize_ui_theme(self.ui_theme))
        popover.set_mic_state(self._record_mic_enabled)
        popover.show_below(self.record_btn)

    def _start_recording_from_popover(self):
        self._record_popover.hide()
        self._begin_recording()

    def _begin_recording(self):
        if self._recorder.active:
            return
        quality = sanitize_record_quality(self._record_quality)
        _label, rec_size, fps = RECORDING_QUALITY_PRESETS[quality]
        target_h = max(16, int(rec_size[1]) & ~1)
        bw, bh = 0, 0
        capture_widget = (
            self._root
            if (getattr(self, "_record_include_ui", False) and hasattr(self, "_root") and self._root is not None)
            else getattr(self, "board", None)
        )
        if capture_widget is not None:
            cap_sz = capture_widget.size()
            bw, bh = cap_sz.width(), cap_sz.height()
            if bw <= 0 or bh <= 0:
                cap_qimg = capture_widget.grab().toImage()
                if not cap_qimg.isNull():
                    bw, bh = cap_qimg.width(), cap_qimg.height()
        if bw > 0 and bh > 0:
            rec_w = max(16, int(round(target_h * (bw / bh))) & ~1)
            rec_size = (rec_w, target_h)
        self._reset_gesture()
        self._dialog_open = True
        try:
            from datetime import datetime
            default_name = f"GeoAir_Ders_{datetime.now().strftime('%Y%m%d_%H%M%S')}.mp4"
            path, _ = QFileDialog.getSaveFileName(
                self,
                "Ders Videosunu Kaydet",
                default_name,
                "MP4 Video (*.mp4)",
            )
        finally:
            self._dialog_open = False
            if self.session is not None:
                self.session.output.drain()
            self._reset_gesture()
        if not path:
            return
        try:
            saved = self._recorder.start(
                path,
                rec_size,
                fps=fps,
                record_audio=self._record_mic_enabled,
                clean_audio=self._record_clean_audio,
                audio_device=self._record_mic_device,
                keep_separate_mp3=self._record_keep_mp3,
                wall_clock_sync=True,
            )
            self._record_timer.setInterval(max(16, int(round(1000 / fps))))
            self._record_timer.start()
            if hasattr(self, "record_mic_btn"):
                self.record_mic_btn.setEnabled(False)
            self.record_btn.setIcon(
                tool_icon("mic_on", "#ffffff", 15)
                if self._recorder.audio_active
                else tool_icon("mic_off", "#ffffff", 15, accent_color="#fecaca")
            )
            self.record_btn.setIconSize(QSize(15, 15))
            self.record_btn.setText("00:00")
            self.record_btn.setToolTip("Kaydı durdur ve kaydet")
            self.record_btn.setStyleSheet(
                "QPushButton { background: #dc2626; color: #ffffff; border: 1px solid rgba(255,255,255,46); border-radius: 12px; padding: 0 12px; font-weight: 600; }"
                "QPushButton:hover { background: #ef4444; }"
            )
            if self._recorder.audio_active:
                self.statusBar().showMessage(f"Sesli video kaydı başladı (Mikrofon açık): {saved.name}")
            elif self._record_mic_enabled and self._recorder.audio_warning:
                self.statusBar().showMessage(f"Sessiz video kaydı başladı ({self._recorder.audio_warning}): {saved.name}")
            else:
                self.statusBar().showMessage(f"Video kaydı başladı: {saved.name}")
        except Exception as exc:
            self.statusBar().showMessage(f"Video kaydı başlatılamadı: {exc}")

    def _record_frame_tick(self):
        if not self._recorder.active:
            self._record_timer.stop()
            return
        try:
            if getattr(self, "_record_include_ui", False) and hasattr(self, "_root") and self._root is not None:
                qimg = self._root.grab().toImage()
            else:
                pm = self.board.grab()
                if hasattr(self, "page_drawer") and self.page_drawer.isVisible():
                    drawer_pm = self.page_drawer.grab()
                    if not drawer_pm.isNull():
                        offset = self.board.mapFromGlobal(self.page_drawer.mapToGlobal(QPoint(0, 0)))
                        p = QPainter(pm)
                        try:
                            p.drawPixmap(offset, drawer_pm)
                        finally:
                            p.end()
                qimg = pm.toImage()
            self._recorder.write_qimage(qimg)
            sec = int(self._recorder.elapsed_seconds)
            self.record_btn.setText(f"{sec // 60:02d}:{sec % 60:02d}")
        except Exception:
            self._stop_recording()

    def _stop_recording(self):
        self._record_timer.stop()
        out_path, frames, elapsed = self._recorder.stop()
        if hasattr(self, "record_btn"):
            _rec_col = {
                "goodnotes_light": "#48484A",
                "notion_dark": "#B4B4B0",
            }.get(_normalize_ui_theme(self.ui_theme), "#B0B0B5")
            self.record_btn.setIcon(tool_icon("record", _rec_col, 16, accent_color="#ef4444"))
            self.record_btn.setIconSize(QSize(16, 16))
            self.record_btn.setText(" Kayıt")
            self.record_btn.setToolTip("Kayıt seçeneklerini aç (Mikrofon · Kalite · Temiz ses)")
            self.record_btn.setStyleSheet("")
        if hasattr(self, "record_mic_btn"):
            self.record_mic_btn.setEnabled(True)
        if out_path is not None:
            if self._recorder.audio_merged:
                if self._recorder.separate_mp3_path is not None:
                    msg = (
                        f"Sesli video ve MP3 kaydedildi ({elapsed:.1f} sn, {frames} kare): "
                        f"{out_path.name} + {self._recorder.separate_mp3_path.name}"
                    )
                else:
                    msg = f"Sesli video kaydedildi ({elapsed:.1f} sn, {frames} kare): {out_path.name}"
            elif self._recorder.sidecar_audio_path is not None:
                msg = f"Video kaydedildi ({elapsed:.1f} sn, {frames} kare): {out_path.name} · {self._recorder.last_stop_note}"
            elif self._recorder.audio_warning:
                msg = f"Video sessiz kaydedildi ({elapsed:.1f} sn, {frames} kare): {out_path.name} · {self._recorder.audio_warning}"
            else:
                msg = f"Video kaydedildi ({elapsed:.1f} sn, {frames} kare): {out_path.name}"
            self.statusBar().showMessage(msg)

    def _stop_auxiliary_timers(self):
        for attr in (
            "_autosave_timer",
            "_lesson_qtimer",
            "_popover_close_timer",
            "_record_timer",
            "_clear_arm_timer",
            "_clear_confirm_timer",
            "_settings_save_timer",
            "_calibration_countdown_timer",
            "_calibration_done_timer",
            "_update_check_timer",
        ):
            timer = getattr(self, attr, None)
            if timer is not None:
                timer.stop()
        upd = getattr(self, "_update_worker", None)
        if upd is not None:
            try:
                upd.finished_check.disconnect()
            except Exception:
                pass
            upd.requestInterruption()
            if upd.isRunning():
                upd.quit()
                if not upd.wait(200):
                    upd.setParent(None)
            self._update_worker = None
        panel = getattr(self, "equation_panel", None)
        if panel is not None:
            if hasattr(panel, "_validate_timer"):
                panel._validate_timer.stop()
            if hasattr(panel, "stop_all_param_animations"):
                panel.stop_all_param_animations()
        if hasattr(self, "calibration_hand_preview"):
            self.calibration_hand_preview.stop()

    def _stop_all_timers(self):
        self._stop_auxiliary_timers()
        for attr in ("display_timer", "metrics_timer"):
            timer = getattr(self, attr, None)
            if timer is not None:
                timer.stop()

    def keyPressEvent(self, event):
        if event.key() in (Qt.Key.Key_Delete, Qt.Key.Key_Backspace):
            fw = self.focusWidget()
            if not (isinstance(fw, (QLineEdit, QAbstractSpinBox, QTextEdit)) and fw.isVisible()):
                self._delete_selected_strokes()
                event.accept()
                return
        super().keyPressEvent(event)

    def closeEvent(self, event):
        first_request = not self.closing
        self.closing = True
        self._set_settings_outside_filter(False)
        if hasattr(self, "_settings_save_timer") and self._settings_save_timer.isActive():
            self._flush_user_settings()
        self._stop_auxiliary_timers()
        if (
            self._calibrator is not None
            or getattr(self, "_calibration_countdown_sec", 0) > 0
        ):
            self._cancel_pinch_calibration()
        if hasattr(self, "_recorder") and self._recorder.active:
            self._stop_recording()
        self._pending_ocr_image = None
        timed_out = self._close_deadline_ns is not None and perf_counter_ns() >= self._close_deadline_ns
        if (self._ocr_worker is None and self.session is None and self.scan is None) or timed_out:
            self._stop_all_timers()
            if timed_out:
                self.session = None
                self.scan = None
            if hasattr(self, "board") and getattr(self.board, "segmenter", None) is not None:
                self.board.segmenter.close()
            clear_autosave(getattr(self, "_autosave_path", None))
            event.accept()
            return
        if first_request:
            self._close_deadline_ns = perf_counter_ns() + 3_000_000_000
            self.header_bar.setEnabled(False)
            self.controls.setEnabled(False)
            self.scan_cancel.set()
            if self.session is not None:
                self._stop_camera()
            if self.session is None and self.scan is None:
                self.statusBar().showMessage("OCR işleminin tamamlanması bekleniyor.")
            else:
                self.statusBar().showMessage("Kamera ve el takip kaynaklarının kapanması bekleniyor…")
                if not self.display_timer.isActive():
                    self.display_timer.start()
        event.ignore()


def _load_app_icon() -> QIcon:
    icon = QIcon()
    if APP_ICON_ICO.is_file():
        icon.addFile(str(APP_ICON_ICO))
    if APP_ICON_PNG.is_file():
        icon.addFile(str(APP_ICON_PNG))
    return icon


def run():
    if sys.platform == "win32":
        try:
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID("GeoAir.Studio.G08.App")
        except Exception:
            pass
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    application = QApplication([])
    application.setApplicationName("GeoAir Studio")
    _app_font = application.font()
    _app_font.setStyleStrategy(QFont.StyleStrategy.PreferAntialias)
    _app_font.setHintingPreference(QFont.HintingPreference.PreferNoHinting)
    application.setFont(_app_font)
    app_icon = _load_app_icon()
    if not app_icon.isNull():
        application.setWindowIcon(app_icon)
    window = MainWindow()
    if not app_icon.isNull():
        window.setWindowIcon(app_icon)
    window.showMaximized()
    return application.exec()
