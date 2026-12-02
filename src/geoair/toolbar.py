from dataclasses import dataclass
from typing import Literal

from .config import BOARD_SIZE, Point
from .geometry import Fit

DWELL_NS = 600_000_000

ThemeId = Literal["obsidian", "emerald", "nordic"]
DockPosition = Literal["left", "bottom"]

ODAK_COLORS = ("#c6f135", "#ffffff", "#fde047", "#f472b6")

PEN_TYPES = (
    ("marker", "İnce Uç"),
    ("fountain", "Kaligrafi"),
    ("highlighter", "Fosforlu"),
)
COLOR_PRESETS = (
    "#e53935",
    "#38bdf8",
    "#22c55e",
    "#f59e0b",
    "#a855f7",
    "#1e293b",
    "#f8fafc",
    "#e4f95b",
    "rainbow",
)
WIDTH_PRESETS = (2, 4, 6, 10, 16, 24)
ERASER_PRESETS = (12, 20, 32, 48)
SHAPE_PRESETS = (
    ("line", "Düz Çizgi"),
    ("dashed", "Kesikli Çizgi"),
    ("arrow", "Ok"),
    ("rect", "Dikdörtgen"),
    ("ellipse", "Elips"),
    ("triangle", "Üçgen"),
)

_PEN_TYPE_LABELS = dict(PEN_TYPES)
_SHAPE_LABELS = dict(SHAPE_PRESETS)
_TOOL_LABELS = {
    "pointer": "İmleç",
    "pen": "Kalem",
    "eraser": "Silgi",
    "shape": "Şekil",
}


@dataclass(frozen=True)
class ToolbarTheme:
    id: ThemeId
    name: str
    bg: tuple[int, int, int, int]
    border: tuple[int, int, int, int]
    divider: tuple[int, int, int, int]
    icon: str
    muted_text: str
    accent: str
    accent_fill: tuple[int, int, int, int]
    hover_fill: tuple[int, int, int, int]


THEMES: dict[ThemeId, ToolbarTheme] = {
    "obsidian": ToolbarTheme(
        id="obsidian",
        name="Obsidian Studio",
        bg=(12, 12, 14, 238),
        border=(255, 255, 255, 28),
        divider=(255, 255, 255, 20),
        icon="#E4E4E7",
        muted_text="#71717A",
        accent="#FAFAFA",
        accent_fill=(255, 255, 255, 26),
        hover_fill=(255, 255, 255, 16),
    ),
    "emerald": ToolbarTheme(
        id="emerald",
        name="Emerald Chalkboard",
        bg=(22, 42, 35, 235),
        border=(196, 168, 108, 90),
        divider=(196, 168, 108, 52),
        icon="#F8FAFC",
        muted_text="#CBD5E1",
        accent="#F59E0B",
        accent_fill=(245, 158, 11, 46),
        hover_fill=(255, 255, 255, 24),
    ),
    "nordic": ToolbarTheme(
        id="nordic",
        name="Nordic Frosted",
        bg=(248, 250, 252, 238),
        border=(15, 23, 42, 30),
        divider=(15, 23, 42, 24),
        icon="#1E293B",
        muted_text="#64748B",
        accent="#2563EB",
        accent_fill=(37, 99, 235, 34),
        hover_fill=(15, 23, 42, 16),
    ),
}
THEME_ORDER: tuple[ThemeId, ...] = ("obsidian", "emerald", "nordic")


@dataclass(frozen=True)
class Rect:
    x: float
    y: float
    w: float
    h: float

    @property
    def right(self) -> float:
        return self.x + self.w

    @property
    def bottom(self) -> float:
        return self.y + self.h

    @property
    def center(self) -> Point:
        return (self.x + self.w / 2, self.y + self.h / 2)

    def contains(self, point: Point) -> bool:
        return self.x <= point[0] <= self.right and self.y <= point[1] <= self.bottom


@dataclass(frozen=True)
class ToolbarButton:
    id: str
    rect: Rect
    kind: str
    value: str
    label: str


class AirToolbar:
    """Minimalist floating studio toolbar positioned inside the active camera area."""

    def __init__(self, area: Fit | None = None, theme: ThemeId = "obsidian", dock_position: DockPosition = "left"):
        self.area = area or Fit(0.0, 0.0, float(BOARD_SIZE[0]), float(BOARD_SIZE[1]))
        self.theme: ThemeId = theme if theme in THEMES else "obsidian"
        self.dock_position: DockPosition = dock_position if dock_position in ("left", "bottom") else "left"
        self.open_panel: str | None = None
        self.collapsed = False
        self.hovered_id: str | None = None
        self.dwell_start_ns = 0
        self.dwell_progress = 0.0
        self.dwell_fired = False
        self.dock_rect = Rect(0, 0, 0, 0)
        self.popover_rect: Rect | None = None
        self.dock_buttons: list[ToolbarButton] = []
        self.popover_buttons: list[ToolbarButton] = []
        self._rebuild()

    @property
    def current_theme(self) -> ToolbarTheme:
        return THEMES[self.theme]

    def set_theme(self, theme: ThemeId):
        if theme in THEMES:
            self.theme = theme

    def set_dock_position(self, position: DockPosition):
        if position in ("left", "bottom") and position != self.dock_position:
            self.dock_position = position
            self.open_panel = None
            self.clear_hover()
            self._rebuild()

    def cycle_theme(self) -> ThemeId:
        idx = THEME_ORDER.index(self.theme)
        self.theme = THEME_ORDER[(idx + 1) % len(THEME_ORDER)]
        return self.theme

    def set_bounds(self, area: Fit):
        if area != self.area:
            self.area = area
            self._rebuild()

    def close_popover(self):
        if self.open_panel is not None:
            self.open_panel = None
            self._rebuild()

    def clear_hover(self):
        self.hovered_id = None
        self.dwell_start_ns = 0
        self.dwell_progress = 0.0
        self.dwell_fired = False

    def _rebuild(self):
        self.dock_buttons = []
        self.popover_buttons = []
        self.popover_rect = None
        area = self.area

        if self.dock_position == "bottom":
            self._rebuild_bottom()
            return

        dock_x = area.x + 14.0

        if self.collapsed:
            w, h = 50.0, 60.0
            dock_y = area.y + (area.height - h) / 2
            self.dock_rect = Rect(dock_x, dock_y, w, h)
            self.dock_buttons.append(
                ToolbarButton("dock:collapse", self.dock_rect, "dock", "collapse", "Araç çubuğunu aç")
            )
            return

        dock_w = 76.0
        header_h = 40.0
        btn_w, btn_h, gap = 62.0, 52.0, 6.0
        mini_h = 38.0
        dock_h = 8.0 + header_h + 8.0 + (5 * btn_h + 4 * gap) + 8.0 + mini_h + 10.0
        dock_y = max(area.y + 8.0, area.y + (area.height - dock_h) / 2)
        self.dock_rect = Rect(dock_x, dock_y, dock_w, dock_h)

        bx = dock_x + (dock_w - btn_w) / 2
        cur_y = dock_y + 8.0 + header_h + 8.0
        dock_items = (
            ("dock:pointer", "dock", "pointer", "İmleç (çizimsiz)"),
            ("dock:pen", "dock", "pen", "Kalem seçenekleri"),
            ("dock:eraser", "dock", "eraser", "Silgi ve işlemler"),
            ("dock:shape", "dock", "shape", "Şekiller"),
            ("action:math", "action", "math", "Denklem → Grafik (M)"),
        )
        anchor_centers: dict[str, float] = {}
        for bid, kind, key, label in dock_items:
            rect = Rect(bx, cur_y, btn_w, btn_h)
            self.dock_buttons.append(ToolbarButton(bid, rect, kind, key, label))
            if kind == "dock":
                anchor_centers[key] = rect.center[1]
            cur_y += btn_h + gap

        mini_y = cur_y - gap + 8.0
        mini_w = (btn_w - 6.0) / 2
        self.dock_buttons.append(
            ToolbarButton("action:undo", Rect(bx, mini_y, mini_w, mini_h), "action", "undo", "Geri al")
        )
        self.dock_buttons.append(
            ToolbarButton(
                "dock:collapse",
                Rect(bx + mini_w + 6.0, mini_y, mini_w, mini_h),
                "dock",
                "collapse",
                "Araç çubuğunu gizle",
            )
        )

        if self.open_panel == "pen":
            self._build_pen_popover(anchor_centers["pen"])
        elif self.open_panel == "eraser":
            self._build_eraser_popover(anchor_centers["eraser"])
        elif self.open_panel == "shape":
            self._build_shape_popover(anchor_centers["shape"])

    def _rebuild_bottom(self):
        area = self.area
        if self.collapsed:
            w, h = 76.0, 34.0
            dock_x = area.x + (area.width - w) / 2
            dock_y = area.y + area.height - h - 14.0
            self.dock_rect = Rect(dock_x, dock_y, w, h)
            self.dock_buttons.append(
                ToolbarButton("dock:collapse", self.dock_rect, "dock", "collapse", "Araç çubuğunu aç")
            )
            return

        dock_w, dock_h = 444.0, 56.0
        dock_x = area.x + (area.width - dock_w) / 2
        dock_y = area.y + area.height - dock_h - 16.0
        self.dock_rect = Rect(dock_x, dock_y, dock_w, dock_h)

        cur_x = dock_x + 12.0
        btn_w, btn_h, gap = 44.0, 42.0, 6.0
        by = dock_y + (dock_h - btn_h) / 2
        anchor_x: dict[str, float] = {}
        for bid, kind, val, label in (
            ("dock:pen", "dock", "pen", "Kalem seçenekleri"),
            ("dock:eraser", "dock", "eraser", "Silgi ve işlemler"),
            ("dock:shape", "dock", "shape", "Şekiller"),
            ("action:undo", "action", "undo", "Geri al"),
            ("action:math", "action", "math", "Denklem → Grafik (M)"),
        ):
            rect = Rect(cur_x, by, btn_w, btn_h)
            self.dock_buttons.append(ToolbarButton(bid, rect, kind, val, label))
            if kind == "dock":
                anchor_x[val] = rect.center[0]
            cur_x += btn_w + gap

        cur_x += 8.0
        swatch_s, swatch_gap = 34.0, 8.0
        sy = dock_y + (dock_h - swatch_s) / 2
        for col_val in ODAK_COLORS:
            rect = Rect(cur_x, sy, swatch_s, swatch_s)
            self.dock_buttons.append(
                ToolbarButton(f"color:{col_val}", rect, "color", col_val, f"Renk {col_val}")
            )
            cur_x += swatch_s + swatch_gap

        if self.open_panel == "pen":
            self._build_pen_popover(anchor_x["pen"])
        elif self.open_panel == "eraser":
            self._build_eraser_popover(anchor_x["eraser"])
        elif self.open_panel == "shape":
            self._build_shape_popover(anchor_x["shape"])

    def _popover_origin(self, pop_w: float, pop_h: float, anchor: float) -> tuple[float, float]:
        area = self.area
        if self.dock_position == "bottom":
            pop_x = max(area.x + 10.0, min(anchor - pop_w / 2, area.x + area.width - pop_w - 10.0))
            pop_y = max(area.y + 10.0, self.dock_rect.y - pop_h - 8.0)
            return pop_x, pop_y
        pop_x = min(self.dock_rect.right + 8.0, area.x + area.width - pop_w - 10.0)
        pop_y = anchor - pop_h * 0.42
        pop_y = max(area.y + 10.0, min(pop_y, area.y + area.height - pop_h - 10.0))
        return pop_x, pop_y

    def _build_pen_popover(self, anchor_y: float):
        pop_w, pop_h = 276.0, 238.0
        px, py = self._popover_origin(pop_w, pop_h, anchor_y)
        self.popover_rect = Rect(px, py, pop_w, pop_h)

        # Row 1: 3 pen type tabs
        tab_w, tab_h, tab_gap = 78.0, 44.0, 8.0
        for index, (ptype, label) in enumerate(PEN_TYPES):
            rect = Rect(px + 13.0 + index * (tab_w + tab_gap), py + 12.0, tab_w, tab_h)
            self.popover_buttons.append(
                ToolbarButton(f"pen_type:{ptype}", rect, "pen_type", ptype, label)
            )

        # Rows 2-3: 2x5 circular color grid (9 presets + custom color wheel)
        col_w, col_h, col_gap = 46.0, 46.0, 5.0
        color_entries = [*(("color", c) for c in COLOR_PRESETS), ("action", "custom_color")]
        for index, (kind, value) in enumerate(color_entries):
            row, col = divmod(index, 5)
            rect = Rect(
                px + 13.0 + col * (col_w + col_gap),
                py + 70.0 + row * (col_h + col_gap),
                col_w,
                col_h,
            )
            if kind == "action":
                btn_id = "action:custom_color"
                label = "Özel renk seç"
            else:
                btn_id = f"color:{value}"
                label = "Gökkuşağı kalem" if value == "rainbow" else f"Renk {value}"
            self.popover_buttons.append(ToolbarButton(btn_id, rect, kind, value, label))

        # Row 4: 6 thickness buttons
        dot_w, dot_h, dot_gap = 40.0, 48.0, 2.0
        for index, width in enumerate(WIDTH_PRESETS):
            rect = Rect(px + 13.0 + index * (dot_w + dot_gap), py + 178.0, dot_w, dot_h)
            self.popover_buttons.append(
                ToolbarButton(f"width:{width}", rect, "width", str(width), f"Kalınlık {width} px")
            )

    def _build_eraser_popover(self, anchor_y: float):
        pop_w, pop_h = 264.0, 158.0
        px, py = self._popover_origin(pop_w, pop_h, anchor_y)
        self.popover_rect = Rect(px, py, pop_w, pop_h)

        act_w, act_h, act_gap = 74.0, 56.0, 8.0
        for index, (act, label) in enumerate(
            (("undo", "Geri al"), ("redo", "İleri al"), ("clear", "Tahtayı temizle"))
        ):
            rect = Rect(px + 13.0 + index * (act_w + act_gap), py + 14.0, act_w, act_h)
            self.popover_buttons.append(ToolbarButton(f"action:{act}", rect, "action", act, label))

        size_w, size_h, size_gap = 55.0, 62.0, 6.0
        for index, radius in enumerate(ERASER_PRESETS):
            rect = Rect(px + 13.0 + index * (size_w + size_gap), py + 82.0, size_w, size_h)
            self.popover_buttons.append(
                ToolbarButton(
                    f"eraser_size:{radius}",
                    rect,
                    "eraser_size",
                    str(radius),
                    f"Silgi boyutu {radius} px",
                )
            )

    def _build_shape_popover(self, anchor_y: float):
        pop_w, pop_h = 264.0, 204.0
        px, py = self._popover_origin(pop_w, pop_h, anchor_y)
        self.popover_rect = Rect(px, py, pop_w, pop_h)

        cell_w, cell_h, gap = 74.0, 58.0, 8.0
        for index, (shape, label) in enumerate(SHAPE_PRESETS):
            row, col = divmod(index, 3)
            rect = Rect(
                px + 13.0 + col * (cell_w + gap),
                py + 14.0 + row * (cell_h + gap),
                cell_w,
                cell_h,
            )
            self.popover_buttons.append(
                ToolbarButton(f"shape:{shape}", rect, "shape", shape, label)
            )

        smart_rect = Rect(px + 13.0, py + 150.0, pop_w - 26.0, 40.0)
        self.popover_buttons.append(
            ToolbarButton("action:smart_shape", smart_rect, "action", "smart_shape", "Akıllı Şekil Düzeltme")
        )

    def hit_test(self, point: Point) -> ToolbarButton | None:
        for button in self.popover_buttons:
            if button.rect.contains(point):
                return button
        for button in self.dock_buttons:
            if button.rect.contains(point):
                return button
        return None

    def contains_panel(self, point: Point) -> bool:
        if self.dock_rect.contains(point):
            return True
        if self.popover_rect is not None and self.popover_rect.contains(point):
            return True
        return False

    def hover(self, point: Point | None, time_ns: int, drawing_active: bool) -> str | None:
        if drawing_active or point is None:
            self.clear_hover()
            return None
        hit = self.hit_test(point)
        if hit is None:
            self.clear_hover()
            return None
        if hit.id != self.hovered_id:
            self.hovered_id = hit.id
            self.dwell_start_ns = time_ns
            self.dwell_progress = 0.0
            self.dwell_fired = False
            return None
        elapsed = max(0, time_ns - self.dwell_start_ns)
        self.dwell_progress = min(1.0, elapsed / DWELL_NS)
        if elapsed >= DWELL_NS and not self.dwell_fired:
            self.dwell_fired = True
            return hit.id
        return None

    def apply(self, button_id: str, drawing) -> str:
        kind, _, value = button_id.partition(":")
        status = ""
        if kind == "dock":
            if value == "collapse":
                self.collapsed = not self.collapsed
                self.open_panel = None
                self.clear_hover()
                self._rebuild()
                return "Araç çubuğu gizlendi." if self.collapsed else "Araç çubuğu açıldı."
            if value == "pointer":
                drawing.finish()
                drawing.tool = "pointer"
                self.open_panel = None
                status = "İmleç modu (çizim kapalı)."
            elif value in ("pen", "eraser", "shape"):
                drawing.finish()
                drawing.tool = value
                self.open_panel = None if self.open_panel == value else value
                if value == "pen":
                    status = f"Kalem: {_PEN_TYPE_LABELS.get(drawing.pen_type, drawing.pen_type)}"
                elif value == "eraser":
                    status = f"Silgi ({drawing.eraser_radius} px)"
                else:
                    status = f"Şekil: {_SHAPE_LABELS.get(drawing.shape, drawing.shape)}"
        elif kind == "pen_type":
            drawing.finish()
            drawing.tool = "pen"
            drawing.pen_type = value
            status = f"Kalem tipi: {_PEN_TYPE_LABELS.get(value, value)}"
        elif kind == "color":
            drawing.finish()
            drawing.color = value
            if drawing.tool not in ("pen", "shape"):
                drawing.tool = "pen"
            status = "Gökkuşağı kalem seçildi." if value == "rainbow" else f"Kalem rengi: {value}"
        elif kind == "width":
            drawing.width = int(value)
            status = f"Kalınlık: {drawing.width} px"
        elif kind == "eraser_size":
            drawing.finish()
            drawing.tool = "eraser"
            drawing.eraser_radius = int(value)
            self.open_panel = None
            status = f"Silgi boyutu: {drawing.eraser_radius} px"
        elif kind == "shape":
            drawing.finish()
            drawing.tool = "shape"
            drawing.shape = value
            self.open_panel = None
            status = f"Şekil: {_SHAPE_LABELS.get(value, value)}"
        elif kind == "action":
            if value == "undo":
                status = "Son işlem geri alındı." if drawing.undo() else "Geri alınacak işlem yok."
            elif value == "redo":
                status = "İşlem ileri alındı." if drawing.redo() else "İleri alınacak işlem yok."
            elif value == "clear":
                drawing.clear()
                self.open_panel = None
                status = "Tahta temizlendi."
            elif value == "smart_shape":
                drawing.smart_shapes = not drawing.smart_shapes
                status = (
                    "Akıllı şekil düzeltme açıldı."
                    if drawing.smart_shapes
                    else "Akıllı şekil düzeltme kapatıldı."
                )
            elif value == "custom_color":
                status = "Özel renk seçiliyor…"
        self._rebuild()
        return status


def _studio_pen(color, width: float = 1.8, dashed: bool = False):
    from PySide6.QtCore import Qt
    from PySide6.QtGui import QColor, QPen

    qcolor = color if isinstance(color, QColor) else QColor(color)
    pen = QPen(qcolor, width)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    if dashed:
        pen.setStyle(Qt.PenStyle.DashLine)
    return pen


def _paint_card(painter, rect: Rect, theme: ToolbarTheme):
    from PySide6.QtCore import QRectF
    from PySide6.QtGui import QColor, QPainterPath, QPen

    path = QPainterPath()
    path.addRoundedRect(QRectF(rect.x, rect.y, rect.w, rect.h), 12, 12)
    painter.save()
    painter.setPen(QPen(QColor(*theme.border), 1.0))
    painter.setBrush(QColor(*theme.bg))
    painter.drawPath(path)
    painter.restore()


def _paint_button_highlight(painter, rect: Rect, theme: ToolbarTheme, is_active: bool, is_hovered: bool):
    from PySide6.QtCore import QRectF, Qt
    from PySide6.QtGui import QColor, QPen

    if not is_active and not is_hovered:
        return
    qrect = QRectF(rect.x + 2, rect.y + 2, rect.w - 4, rect.h - 4)
    painter.save()
    if is_active:
        painter.setPen(QPen(QColor(theme.accent), 1.4))
        painter.setBrush(QColor(*theme.accent_fill))
    else:
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(*theme.hover_fill))
    painter.drawRoundedRect(qrect, 9, 9)
    painter.restore()


def _draw_pointer_icon(painter, rect: Rect, stroke_color: str):
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QPainterPath

    cx, cy = rect.center
    painter.save()
    painter.setPen(_studio_pen(stroke_color, 1.8))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    # Minimalist cursor arrow / touch ring
    arrow = QPainterPath()
    arrow.moveTo(cx - 7, cy - 10)
    arrow.lineTo(cx - 7, cy + 9)
    arrow.lineTo(cx - 2, cy + 4)
    arrow.lineTo(cx + 3, cy + 12)
    arrow.lineTo(cx + 6, cy + 10)
    arrow.lineTo(cx + 1, cy + 2)
    arrow.lineTo(cx + 8, cy + 2)
    arrow.closeSubpath()
    painter.drawPath(arrow)
    painter.drawArc(int(cx - 13), int(cy - 16), 12, 12, 35 * 16, 175 * 16)
    painter.restore()


def _draw_pen_dock_icon(painter, rect: Rect, stroke_color: str, active_color: str):
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QColor, QPainterPath

    cx, cy = rect.center
    painter.save()
    painter.setPen(_studio_pen(stroke_color, 1.8))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    pen_path = QPainterPath()
    pen_path.moveTo(cx - 9, cy + 9)
    pen_path.lineTo(cx - 6, cy + 1)
    pen_path.lineTo(cx + 7, cy - 12)
    pen_path.lineTo(cx + 12, cy - 7)
    pen_path.lineTo(cx - 1, cy + 6)
    pen_path.closeSubpath()
    painter.drawPath(pen_path)
    painter.drawLine(QPointF(cx + 4, cy - 9), QPointF(cx + 9, cy - 4))
    # Subtle active color dot below nib
    dot_color = QColor("#38BDF8") if active_color == "rainbow" else QColor(active_color)
    painter.setPen(_studio_pen(stroke_color, 1.0))
    painter.setBrush(dot_color)
    painter.drawEllipse(QPointF(cx + 9, cy + 9), 4.0, 4.0)
    painter.restore()


def _draw_eraser_dock_icon(painter, rect: Rect, stroke_color: str):
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QPainterPath

    cx, cy = rect.center
    painter.save()
    painter.setPen(_studio_pen(stroke_color, 1.8))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    body = QPainterPath()
    body.moveTo(cx - 10, cy + 4)
    body.lineTo(cx + 1, cy - 9)
    body.lineTo(cx + 11, cy - 1)
    body.lineTo(cx, cy + 12)
    body.lineTo(cx - 7, cy + 12)
    body.closeSubpath()
    painter.drawPath(body)
    painter.drawLine(QPointF(cx - 4, cy - 2), QPointF(cx + 5, cy + 5))
    painter.drawLine(QPointF(cx - 9, cy + 12), QPointF(cx + 11, cy + 12))
    painter.restore()


def _draw_shapes_dock_icon(painter, rect: Rect, stroke_color: str):
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QPainterPath

    cx, cy = rect.center
    painter.save()
    painter.setPen(_studio_pen(stroke_color, 1.8))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawRect(QRectF(cx - 11, cy - 10, 12, 12))
    painter.drawEllipse(QPointF(cx + 5, cy + 4), 7, 7)
    tri = QPainterPath()
    tri.moveTo(cx - 5, cy - 2)
    tri.lineTo(cx + 1, cy + 11)
    tri.lineTo(cx - 11, cy + 11)
    tri.closeSubpath()
    painter.drawPath(tri)
    painter.restore()


def _draw_nib_icon(painter, rect: Rect, pen_type: str, stroke_color: str):
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QPainterPath

    cx, cy = rect.center
    painter.save()
    painter.setPen(_studio_pen(stroke_color, 1.8))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    if pen_type == "marker":
        # Fine tip pen
        path = QPainterPath()
        path.moveTo(cx, cy - 11)
        path.lineTo(cx + 5, cy - 2)
        path.lineTo(cx + 5, cy + 10)
        path.lineTo(cx - 5, cy + 10)
        path.lineTo(cx - 5, cy - 2)
        path.closeSubpath()
        painter.drawPath(path)
        painter.drawLine(QPointF(cx - 5, cy - 2), QPointF(cx + 5, cy - 2))
    elif pen_type == "fountain":
        # Calligraphy fountain nib
        path = QPainterPath()
        path.moveTo(cx, cy - 12)
        path.lineTo(cx + 7, cy + 1)
        path.lineTo(cx + 4, cy + 10)
        path.lineTo(cx - 4, cy + 10)
        path.lineTo(cx - 7, cy + 1)
        path.closeSubpath()
        painter.drawPath(path)
        painter.drawLine(QPointF(cx, cy - 12), QPointF(cx, cy + 1))
        painter.drawEllipse(QPointF(cx, cy + 2), 1.6, 1.6)
    else:
        # Chisel-tip highlighter
        path = QPainterPath()
        path.moveTo(cx - 4, cy - 11)
        path.lineTo(cx + 5, cy - 7)
        path.lineTo(cx + 5, cy - 1)
        path.lineTo(cx - 4, cy - 1)
        path.closeSubpath()
        painter.drawPath(path)
        painter.drawRect(int(cx - 6), int(cy - 1), 12, 11)
    painter.restore()


def _draw_color_swatch(painter, rect: Rect, color: str, theme: ToolbarTheme, selected: bool):
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QColor, QConicalGradient, QPen

    cx, cy = rect.center
    r = 11.0  # 22px diameter
    painter.save()
    if color == "rainbow":
        grad = QConicalGradient(QPointF(cx, cy), 0)
        for pos, hex_c in (
            (0.0, "#e53935"),
            (0.2, "#f59e0b"),
            (0.4, "#22c55e"),
            (0.6, "#38bdf8"),
            (0.8, "#a855f7"),
            (1.0, "#e53935"),
        ):
            grad.setColorAt(pos, QColor(hex_c))
        painter.setBrush(grad)
    else:
        painter.setBrush(QColor(color))

    ring = QColor(theme.border[0], theme.border[1], theme.border[2], 140)
    painter.setPen(QPen(ring, 1.2))
    painter.drawEllipse(QPointF(cx, cy), r, r)

    if selected:
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QColor(theme.accent), 2.0))
        painter.drawEllipse(QPointF(cx, cy), r + 4.0, r + 4.0)
    painter.restore()


def _draw_custom_color_swatch(painter, rect: Rect, theme: ToolbarTheme):
    from PySide6.QtCore import QPointF, Qt
    from PySide6.QtGui import QColor, QConicalGradient, QPen

    cx, cy = rect.center
    r = 11.0
    painter.save()
    grad = QConicalGradient(QPointF(cx, cy), 90)
    for pos, hex_c in (
        (0.0, "#ef4444"),
        (0.25, "#eab308"),
        (0.5, "#22c55e"),
        (0.75, "#3b82f6"),
        (1.0, "#ef4444"),
    ):
        grad.setColorAt(pos, QColor(hex_c))
    painter.setPen(QPen(grad, 2.2))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawEllipse(QPointF(cx, cy), r, r)
    painter.setPen(_studio_pen(theme.icon, 1.8))
    painter.drawLine(QPointF(cx - 4, cy), QPointF(cx + 4, cy))
    painter.drawLine(QPointF(cx, cy - 4), QPointF(cx, cy + 4))
    painter.restore()


def _draw_shape_icon(painter, rect: Rect, shape: str, stroke_color: str):
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QPainterPath

    cx, cy = rect.center
    painter.save()
    painter.setPen(_studio_pen(stroke_color, 1.8, dashed=(shape == "dashed")))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    if shape in ("line", "dashed"):
        painter.drawLine(QPointF(cx - 18, cy), QPointF(cx + 18, cy))
    elif shape == "arrow":
        painter.drawLine(QPointF(cx - 18, cy), QPointF(cx + 17, cy))
        painter.drawLine(QPointF(cx + 8, cy - 7), QPointF(cx + 18, cy))
        painter.drawLine(QPointF(cx + 8, cy + 7), QPointF(cx + 18, cy))
    elif shape == "rect":
        painter.drawRect(QRectF(cx - 16, cy - 11, 32, 22))
    elif shape == "ellipse":
        painter.drawEllipse(QPointF(cx, cy), 14, 12)
    elif shape == "triangle":
        tri = QPainterPath()
        tri.moveTo(cx, cy - 13)
        tri.lineTo(cx + 15, cy + 12)
        tri.lineTo(cx - 15, cy + 12)
        tri.closeSubpath()
        painter.drawPath(tri)
    painter.restore()


def _draw_action_icon(painter, rect: Rect, action: str, theme: ToolbarTheme, enabled: bool = True):
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QFont, QPainterPath

    cx, cy = rect.center
    tint = theme.icon if enabled else theme.muted_text
    painter.save()
    painter.setPen(_studio_pen(tint, 1.8))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    if action == "math":
        font = QFont("Segoe UI", 11)
        font.setBold(True)
        painter.setFont(font)
        painter.setPen(QColor(tint))
        painter.drawText(QRectF(rect.x, rect.y, rect.w, rect.h), Qt.AlignmentFlag.AlignCenter, "f(x)")
    elif action in ("undo", "redo"):
        direction = -1 if action == "undo" else 1
        arc = QPainterPath()
        arc.moveTo(cx + direction * 9, cy + 5)
        arc.quadTo(cx + direction * 3, cy - 9, cx - direction * 9, cy - 2)
        painter.drawPath(arc)
        tip = cx - direction * 9
        painter.drawLine(QPointF(tip, cy - 2), QPointF(tip + direction * 6, cy - 6))
        painter.drawLine(QPointF(tip, cy - 2), QPointF(tip + direction * 5, cy + 4))
    elif action == "clear":
        painter.drawRoundedRect(QRectF(cx - 14, cy - 10, 28, 20), 3, 3)
        painter.drawLine(QPointF(cx - 6, cy - 5), QPointF(cx + 6, cy + 5))
        painter.drawLine(QPointF(cx + 6, cy - 5), QPointF(cx - 6, cy + 5))
    painter.restore()


def draw_toolbar(painter, toolbar: AirToolbar, drawing):
    from PySide6.QtCore import QPointF, QRectF, Qt
    from PySide6.QtGui import QColor, QFont, QPen

    theme = toolbar.current_theme
    painter.save()

    if toolbar.collapsed:
        _paint_card(painter, toolbar.dock_rect, theme)
        btn = toolbar.dock_buttons[0]
        _paint_button_highlight(painter, btn.rect, theme, False, toolbar.hovered_id == btn.id)
        painter.setPen(_studio_pen(theme.icon, 1.8))
        cx, cy = btn.rect.center
        if toolbar.dock_position == "bottom":
            painter.drawLine(QPointF(cx - 8, cy + 3), QPointF(cx, cy - 4))
            painter.drawLine(QPointF(cx + 8, cy + 3), QPointF(cx, cy - 4))
        else:
            painter.drawLine(QPointF(cx - 4, cy - 8), QPointF(cx + 4, cy))
            painter.drawLine(QPointF(cx - 4, cy + 8), QPointF(cx + 4, cy))
        painter.restore()
        return

    _paint_card(painter, toolbar.dock_rect, theme)

    if toolbar.dock_position == "bottom":
        for btn in toolbar.dock_buttons:
            is_hovered = toolbar.hovered_id == btn.id
            if btn.kind == "color":
                selected = drawing.color.lower() == btn.value.lower()
                sq = QRectF(btn.rect.x + 2, btn.rect.y + 2, btn.rect.w - 4, btn.rect.h - 4)
                painter.save()
                if selected or is_hovered:
                    painter.setPen(QPen(QColor(theme.accent if selected else theme.icon), 2.0))
                else:
                    painter.setPen(QPen(QColor(*theme.border), 1.0))
                painter.setBrush(QColor(btn.value))
                painter.drawRoundedRect(sq, 7, 7)
                painter.restore()
                continue
            is_active = btn.kind == "dock" and btn.value == drawing.tool
            _paint_button_highlight(painter, btn.rect, theme, is_active, is_hovered)
            icon_color = theme.accent if is_active else theme.icon
            if btn.id == "dock:pen":
                _draw_pen_dock_icon(painter, btn.rect, icon_color, drawing.color)
            elif btn.id == "dock:eraser":
                _draw_eraser_dock_icon(painter, btn.rect, icon_color)
            elif btn.id == "dock:shape":
                _draw_shapes_dock_icon(painter, btn.rect, icon_color)
            elif btn.id == "action:undo":
                _draw_action_icon(painter, btn.rect, "undo", theme, enabled=drawing.can_undo)
            elif btn.id == "action:math":
                _draw_action_icon(painter, btn.rect, "math", theme, enabled=True)
        # Vertical separator before color swatches
        sep_x = toolbar.dock_rect.x + 264.0
        painter.setPen(QPen(QColor(*theme.divider), 1.0))
        painter.drawLine(
            QPointF(sep_x, toolbar.dock_rect.y + 12),
            QPointF(sep_x, toolbar.dock_rect.bottom - 12),
        )
    else:
        # Header: clean "GeoAir" + active tool label
        title_font = QFont("Segoe UI", 9)
        title_font.setBold(True)
        painter.setFont(title_font)
        painter.setPen(QColor(theme.icon))
        painter.drawText(
            QRectF(toolbar.dock_rect.x + 4, toolbar.dock_rect.y + 7, toolbar.dock_rect.w - 8, 18),
            Qt.AlignmentFlag.AlignCenter,
            "GeoAir",
        )
        sub_font = QFont("Segoe UI", 7)
        painter.setFont(sub_font)
        painter.setPen(QColor(theme.accent))
        painter.drawText(
            QRectF(toolbar.dock_rect.x + 4, toolbar.dock_rect.y + 24, toolbar.dock_rect.w - 8, 14),
            Qt.AlignmentFlag.AlignCenter,
            _TOOL_LABELS.get(drawing.tool, "Kalem"),
        )
        painter.setPen(QPen(QColor(*theme.divider), 1.0))
        painter.drawLine(
            QPointF(toolbar.dock_rect.x + 10, toolbar.dock_rect.y + 44),
            QPointF(toolbar.dock_rect.right - 10, toolbar.dock_rect.y + 44),
        )

        for btn in toolbar.dock_buttons:
            is_active = btn.kind == "dock" and btn.value == drawing.tool
            is_hovered = toolbar.hovered_id == btn.id
            _paint_button_highlight(painter, btn.rect, theme, is_active, is_hovered)
            icon_color = theme.accent if is_active else theme.icon

            if btn.id == "dock:pointer":
                _draw_pointer_icon(painter, btn.rect, icon_color)
            elif btn.id == "dock:pen":
                _draw_pen_dock_icon(painter, btn.rect, icon_color, drawing.color)
            elif btn.id == "dock:eraser":
                _draw_eraser_dock_icon(painter, btn.rect, icon_color)
            elif btn.id == "dock:shape":
                _draw_shapes_dock_icon(painter, btn.rect, icon_color)
            elif btn.id == "action:undo":
                _draw_action_icon(painter, btn.rect, "undo", theme, enabled=drawing.can_undo)
            elif btn.id == "action:math":
                _draw_action_icon(painter, btn.rect, "math", theme, enabled=True)
            elif btn.id == "dock:collapse":
                cx, cy = btn.rect.center
                painter.setPen(_studio_pen(theme.icon, 1.8))
                painter.drawLine(QPointF(cx + 3, cy - 6), QPointF(cx - 4, cy))
                painter.drawLine(QPointF(cx + 3, cy + 6), QPointF(cx - 4, cy))

    if toolbar.popover_rect is not None:
        _paint_card(painter, toolbar.popover_rect, theme)
        for btn in toolbar.popover_buttons:
            is_hovered = toolbar.hovered_id == btn.id
            is_selected = (
                (btn.kind == "pen_type" and drawing.pen_type == btn.value)
                or (btn.kind == "width" and drawing.width == int(btn.value))
                or (btn.kind == "eraser_size" and drawing.eraser_radius == int(btn.value))
                or (btn.kind == "shape" and drawing.shape == btn.value)
                or (btn.id == "action:smart_shape" and bool(getattr(drawing, "smart_shapes", False)))
            )
            if btn.kind != "color" and btn.id != "action:custom_color":
                _paint_button_highlight(painter, btn.rect, theme, is_selected, is_hovered)
            elif is_hovered:
                _paint_button_highlight(painter, btn.rect, theme, False, True)

            stroke_col = theme.accent if is_selected else theme.icon
            if btn.kind == "pen_type":
                _draw_nib_icon(painter, btn.rect, btn.value, stroke_col)
            elif btn.kind == "color":
                _draw_color_swatch(painter, btn.rect, btn.value, theme, drawing.color == btn.value)
            elif btn.id == "action:custom_color":
                _draw_custom_color_swatch(painter, btn.rect, theme)
            elif btn.kind == "width":
                cx, cy = btn.rect.center
                radius = max(2.0, min(14.0, int(btn.value) * 0.62))
                painter.save()
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor(stroke_col))
                painter.drawEllipse(QPointF(cx, cy), radius, radius)
                painter.restore()
            elif btn.kind == "action" and btn.value in ("undo", "redo", "clear"):
                enabled = (
                    drawing.can_undo
                    if btn.value == "undo"
                    else drawing.can_redo
                    if btn.value == "redo"
                    else bool(drawing.strokes)
                )
                _draw_action_icon(painter, btn.rect, btn.value, theme, enabled=enabled)
            elif btn.kind == "eraser_size":
                cx, cy = btn.rect.center
                idx = ERASER_PRESETS.index(int(btn.value))
                radius = 7.0 + idx * 4.5
                painter.save()
                painter.setPen(_studio_pen(stroke_col, 1.8, dashed=True))
                painter.setBrush(Qt.BrushStyle.NoBrush)
                painter.drawEllipse(QPointF(cx, cy), radius, radius)
                painter.restore()
            elif btn.kind == "shape":
                _draw_shape_icon(painter, btn.rect, btn.value, stroke_col)
            elif btn.id == "action:smart_shape":
                label_font = QFont("Segoe UI", 8)
                label_font.setBold(is_selected)
                painter.save()
                painter.setFont(label_font)
                painter.setPen(QColor(stroke_col))
                text_rect = QRectF(btn.rect.x + 12, btn.rect.y, btn.rect.w - 58, btn.rect.h)
                painter.drawText(
                    text_rect,
                    Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft,
                    "Akıllı Şekil Düzeltme",
                )
                # Pill switch on right
                sw_rect = QRectF(btn.rect.right - 44, btn.rect.center[1] - 9, 32, 18)
                painter.setPen(_studio_pen(stroke_col, 1.5))
                painter.setBrush(QColor(theme.accent) if is_selected else Qt.BrushStyle.NoBrush)
                painter.drawRoundedRect(sw_rect, 9, 9)
                knob_x = sw_rect.right() - 9 if is_selected else sw_rect.left() + 9
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QColor("#0f172a" if is_selected else stroke_col))
                painter.drawEllipse(QPointF(knob_x, sw_rect.center().y()), 5.5, 5.5)
                painter.restore()

        if toolbar.open_panel == "pen":
            painter.setPen(QPen(QColor(*theme.divider), 1.0))
            painter.drawLine(
                QPointF(toolbar.popover_rect.x + 14, toolbar.popover_rect.y + 62),
                QPointF(toolbar.popover_rect.right - 14, toolbar.popover_rect.y + 62),
            )
            painter.drawLine(
                QPointF(toolbar.popover_rect.x + 14, toolbar.popover_rect.y + 170),
                QPointF(toolbar.popover_rect.right - 14, toolbar.popover_rect.y + 170),
            )

    painter.restore()
