from contextlib import contextmanager
from pathlib import Path
from queue import Empty, Queue
from threading import Event, Thread
from time import perf_counter_ns
from typing import Literal

from PySide6.QtCore import QFile, QIODevice, QSize, Qt, QTimer
from PySide6.QtGui import QAction, QColor, QImage, QImageIOHandler, QImageReader, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QColorDialog, QComboBox, QDoubleSpinBox, QFileDialog, QFrame,
    QGridLayout, QGroupBox, QHBoxLayout, QLabel, QMainWindow, QMenu, QPushButton,
    QScrollArea, QSlider, QSpinBox, QToolButton, QToolTip, QVBoxLayout, QWidget,
    QWidgetAction,
)

from .board import BOARD_MODES, BOARD_MODE_LABELS, Board
from .camera import CameraEngine, CameraFormat, list_cameras
from .config import BOARD_SIZE, MODEL_PATH, TRACKING_GAP_NS
from .drawing import StrokeEngine
from .geometry import Fit
from .gestures import (
    BRIEF_LOSS_NS, DEFAULT_PINCH_END, DEFAULT_PINCH_START,
    GESTURE_MODES, GESTURE_MODE_LABELS, GestureEngine, PenEvent,
)
from .icons import app_logo_icon, tool_icon
from .math_engine import (
    EquationParseError, MathCoordinateSystem, extract_roi_bw_image,
    parse_equation, render_handwriting_roi_bw, sample_equation,
)
from .math_engine.panel import EquationPanel
from .math_engine.worker import OcrWorker
from .pipeline import CameraPipeline
from .profiles import CAMERA_SIZES, PROFILES
from .raster import GUIDE_LABELS, GUIDE_ORDER
from .settings import DEFAULT_SETTINGS_PATH, get_finite_number, load_settings, save_settings
from .telemetry import ProcessMeter, Telemetry, resident_bytes
from .toolbar import AirToolbar, QUICK_COLORS, THEME_ORDER, THEMES
from .tracking import require_model

LayoutMode = Literal["studio", "ders", "odak"]
LAYOUT_ORDER: tuple[LayoutMode, ...] = ("studio", "ders", "odak")
LAYOUT_LABELS: dict[LayoutMode, str] = {
    "studio": "Studio",
    "ders": "Ders",
    "odak": "Odak",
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


def _build_qss(mode: LayoutMode) -> str:
    if mode == "ders":
        bg, panel, card = "#f7f5ef", "#fbf9f3", "#f0ede4"
        border, text, muted = "#d9d5c8", "#292f28", "#64695e"
        accent, accent_bg, accent_fg = "#415b44", "#e2e9dc", "#314b34"
        hover = "#eae7dc"
    elif mode == "studio":
        bg, panel, card = "#202124", "#28282a", "#323235"
        border, text, muted = "#414145", "#f1eee9", "#b9b7b4"
        accent, accent_bg, accent_fg = "#a8c4ea", "#3a4b5c", "#f3f6fa"
        hover = "#393a3e"
    else:
        bg, panel, card = "#09090b", "#0f0f11", "#18181b"
        border, text, muted = "#27272a", "#fafafa", "#71717a"
        accent, accent_bg, accent_fg = "#e4e4e7", "#27272a", "#ffffff"
        hover = "#232327"

    desktop_styles = f"""
    QFrame#HeaderBar QWidget, QFrame#DersBar QWidget,
    QFrame#StudioInspector QWidget, QFrame#BoardToolsPanel QWidget {{
        font-family: "Segoe UI", sans-serif;
        font-size: 13px;
    }}
    QFrame#HeaderBar QLabel#TitleLabel {{
        font-size: 15px;
    }}
    QPushButton:focus, QPushButton#SegBtn:focus, QPushButton#RailBtn:focus,
    QPushButton#NibBtn:focus, QToolButton:focus, QComboBox:focus,
    QSpinBox:focus, QDoubleSpinBox:focus {{
        border-color: {accent};
    }}
    QSlider:focus::handle:horizontal {{
        border-color: {text};
    }}
    QPushButton#NibBtn {{
        padding: 5px 5px;
    }}
    QFrame#StudioInspector QFrame#BoardToolsPanel {{
        border: none;
        border-top: 1px solid {border};
        border-radius: 0;
    }}
    """ if mode != "odak" else ""

    return f"""
    QMainWindow, QWidget#RootSurface {{
        background-color: {bg};
        color: {text};
        font-family: "Segoe UI", sans-serif;
        font-size: 12px;
    }}
    QFrame#HeaderBar, QFrame#DersBar, QFrame#StudioRail, QFrame#StudioInspector, QFrame#SettingsDrawer {{
        background-color: {panel};
        border: 1px solid {border};
    }}
    QFrame#HeaderBar {{
        border-top: none; border-left: none; border-right: none;
    }}
    QFrame#DersBar {{
        border-top: none; border-left: none; border-right: none;
    }}
    QFrame#StudioRail {{
        border-top: none; border-bottom: none; border-left: none;
    }}
    QFrame#StudioInspector, QFrame#SettingsDrawer {{
        border-top: none; border-bottom: none; border-right: none;
    }}
    QLabel {{
        color: {text};
        background: transparent;
    }}
    QLabel#MutedLabel {{
        color: {muted};
        font-size: 11px;
        font-weight: 600;
    }}
    QLabel#TitleLabel {{
        font-size: 13px;
        font-weight: 700;
        color: {text};
    }}
    QPushButton, QToolButton#ImageMenuButton {{
        background-color: {card};
        color: {text};
        border: 1px solid {border};
        border-radius: 7px;
        padding: 5px 10px;
        font-weight: 500;
        outline: none;
    }}
    QPushButton:hover, QToolButton#ImageMenuButton:hover {{
        background-color: {hover};
    }}
    QPushButton:disabled {{
        color: {muted};
        opacity: 0.55;
    }}
    QFrame#BoardToolsPanel {{
        background: {panel};
        border: 1px solid {border};
        border-radius: 12px;
    }}
    QLabel#BoardToolsTitle {{
        font-size: 14px;
        font-weight: 650;
        color: {text};
    }}
    QLabel#BoardToolsGroup {{
        font-size: 12px;
        font-weight: 600;
        color: {text};
    }}
    QLabel#BoardToolsSubtext {{
        font-size: 10px;
        color: {muted};
    }}
    QPushButton#BoardToolsChoice {{
        background: {card};
        text-align: left;
        padding: 7px 9px;
    }}
    QPushButton#BoardToolsStep {{
        min-width: 25px;
        padding: 3px;
        font-size: 15px;
    }}
    QPushButton#BoardToolsChoice:checked {{
        background: {accent_bg};
        color: {accent_fg};
        border-color: {accent};
    }}
    QToolButton#BoardToolsFold {{
        border: 1px solid {border};
        border-radius: 9px;
        background: {panel};
        color: {text};
        min-width: 38px;
        min-height: 38px;
    }}
    QToolButton#BoardToolsFold:hover {{
        border-color: {accent};
        color: {accent};
    }}
    QPushButton#BoardToolsButton {{
        padding-right: 22px;
    }}
    QPushButton#BoardToolsButton::menu-indicator {{
        subcontrol-origin: padding;
        subcontrol-position: right center;
        right: 7px;
        width: 10px;
        height: 7px;
    }}
    QToolButton#ImageMenuButton {{
        padding-right: 28px;
    }}
    QToolButton#ImageMenuButton::menu-button {{
        subcontrol-origin: border;
        subcontrol-position: right center;
        border-left: 1px solid {border};
        width: 20px;
    }}
    QToolButton#ImageMenuButton::menu-arrow {{
        width: 10px;
        height: 7px;
    }}
    QPushButton#BoardToolsButton:focus, QPushButton#EquationButton:focus,
    QToolButton#ImageMenuButton:focus {{
        border-color: {accent};
    }}
    QMenu#ImageMenu, QMenu#BoardToolsMenu {{
        background: {panel};
        color: {text};
        border: 1px solid {border};
        padding: 4px;
    }}
    QMenu#ImageMenu::item, QMenu#BoardToolsMenu::item {{
        padding: 6px 14px;
    }}
    QMenu#ImageMenu::item:selected, QMenu#BoardToolsMenu::item:selected {{
        background: {accent_bg};
        color: {accent_fg};
        border-radius: 4px;
    }}
    QMenu#ImageMenu::item:disabled {{
        color: {muted};
    }}
    QMenu#BoardToolsMenu::separator {{
        height: 1px;
        margin: 5px 5px;
        background: {border};
    }}
    QLabel#BoardToolsSection {{
        color: {muted};
        font-size: 11px;
        font-weight: 600;
        padding: 5px 14px 2px;
    }}
    QPushButton:checked {{
        background-color: {accent_bg};
        color: {accent_fg};
        border-color: {accent};
        font-weight: 600;
    }}
    QPushButton#SegBtn {{
        border-radius: 6px;
        padding: 4px 12px;
        border: 1px solid transparent;
        background: transparent;
        outline: none;
    }}
    QPushButton#SegBtn:hover {{
        background-color: {hover};
    }}
    QPushButton#SegBtn:checked {{
        background-color: {accent_bg};
        color: {accent_fg};
        border: 1px solid {accent};
    }}
    QPushButton#RailBtn {{
        border-radius: 9px;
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
        border: 1px solid {accent};
    }}
    QPushButton#CamPill {{
        border-radius: 13px;
        padding: 4px 12px;
        font-weight: 600;
    }}
    QComboBox, QSpinBox, QDoubleSpinBox {{
        background-color: {card};
        color: {text};
        border: 1px solid {border};
        border-radius: 6px;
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
        background: {accent};
        border: 2px solid {panel};
        width: 14px;
        height: 14px;
        margin: -5px 0;
        border-radius: 7px;
    }}
    QGroupBox {{
        border: 1px solid {border};
        border-radius: 8px;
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
    QStatusBar {{
        background-color: {panel};
        color: {muted};
        border-top: 1px solid {border};
    }}
    {desktop_styles}
    """


class MainWindow(QMainWindow):
    def __init__(self, camera_lookup=list_cameras, pipeline_factory=CameraPipeline,
                 model_path=MODEL_PATH, auto_scan=True, settings_path=DEFAULT_SETTINGS_PATH):
        super().__init__()
        self.setWindowTitle("GeoAir Studio")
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
        init_cutoff = max(0.30, min(8.00, get_finite_number(saved, "min_cutoff", 1.85)))
        init_beta = max(0.00, min(0.25, get_finite_number(saved, "beta", 0.015)))
        init_mirror = saved.get("mirror")
        if not isinstance(init_mirror, bool):
            init_mirror = True
        init_gmode = saved.get("gesture_mode")
        if not isinstance(init_gmode, str) or init_gmode not in GESTURE_MODES:
            init_gmode = "pinch"
        init_imode = saved.get("input_mode")
        if not isinstance(init_imode, str) or init_imode not in INPUT_MODES:
            init_imode = "hybrid"

        self.gesture = GestureEngine(
            sensitivity=init_sens,
            mirror=init_mirror,
            min_cutoff=init_cutoff,
            beta=init_beta,
            mode=init_gmode,
            pinch_start=init_start,
            pinch_end=init_end,
        )
        self.drawing = StrokeEngine()
        self.drawing.color = "#ffffff"
        self.toolbar = AirToolbar()
        self.toolbar.collapsed = True
        self.metrics = Telemetry()
        self.meter = ProcessMeter()
        self.session = None
        self.pending_restart = False
        self.paused = False
        self.closing = False
        self._toolbar_captured = False
        self._pointer_active = False
        self._pointer_saved_tool = None
        self.input_mode: InputMode = init_imode
        self.roi_mode = False
        self._roi_anchor = None
        self._roi_hand_active = False
        self._ocr_worker = None
        self._pending_ocr_image = None
        self.math_coords = MathCoordinateSystem(BOARD_SIZE, (-10.0, 10.0))
        self._dialog_open = False
        self._was_maximized = False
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
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # 1. Compact Header Bar (44px)
        self.header_bar = QFrame()
        self.header_bar.setObjectName("HeaderBar")
        self.header_bar.setFixedHeight(44)
        header = QHBoxLayout(self.header_bar)
        header.setContentsMargins(12, 4, 12, 4)
        header.setSpacing(8)

        self.logo_label = QLabel()
        self.logo_label.setPixmap(app_logo_icon("#fafafa", 20).pixmap(20, 20))
        title_label = QLabel("GeoAir Studio")
        title_label.setObjectName("TitleLabel")
        header.addWidget(self.logo_label)
        header.addWidget(title_label)
        self.header_board_tools = self._create_board_tools_button()
        header.addWidget(self.header_board_tools)
        math_button = QPushButton("f(x)")
        math_button.setObjectName("EquationButton")
        math_button.setAccessibleName("Denklem → Grafik")
        math_button.setToolTip("Denklem → Grafik (M)")
        math_button.clicked.connect(self._toggle_equation_panel)
        header.addWidget(math_button)

        image_button = self.image_button = QToolButton()
        image_button.setObjectName("ImageMenuButton")
        image_button.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        image_button.setPopupMode(QToolButton.ToolButtonPopupMode.MenuButtonPopup)
        image_menu = QMenu(image_button)
        image_menu.setObjectName("ImageMenu")
        self.open_image_action = QAction("Görsel Aç", self)
        self.open_image_action.triggered.connect(self._choose_image)
        self.open_image_action.setShortcut(QKeySequence("Ctrl+O"))
        self.addAction(self.open_image_action)
        image_button.setDefaultAction(self.open_image_action)
        self.remove_image_action = image_menu.addAction("Görseli Kaldır", self._remove_image)
        self.remove_image_action.setEnabled(False)
        image_button.setMenu(image_menu)
        header.addWidget(image_button)
        header.addStretch(1)

        seg_frame = QFrame()
        seg_layout = QHBoxLayout(seg_frame)
        seg_layout.setContentsMargins(2, 2, 2, 2)
        seg_layout.setSpacing(2)
        self.layout_buttons: dict[LayoutMode, QPushButton] = {}
        for mode in LAYOUT_ORDER:
            btn = QPushButton(LAYOUT_LABELS[mode])
            btn.setObjectName("SegBtn")
            btn.setCheckable(True)
            btn.clicked.connect(lambda _, m=mode: self.set_layout_mode(m))
            self.layout_buttons[mode] = btn
            seg_layout.addWidget(btn)
        header.insertWidget(2, seg_frame)
        seg_layout.setContentsMargins(10, 0, 10, 0)

        self.camera_toggle = QPushButton("● Kamera kapalı")
        self.camera_toggle.setObjectName("CamPill")
        self.camera_toggle.clicked.connect(self._toggle_camera)
        self.camera_toggle.setEnabled(False)
        self.settings_toggle = QPushButton("Ayarlar")
        self.settings_toggle.setCheckable(True)
        self.settings_toggle.toggled.connect(self._settings_drawer_toggled)
        header.addWidget(self.camera_toggle)
        header.addWidget(self.settings_toggle)
        outer.addWidget(self.header_bar)

        # 2. Ders Mode Top Strip (Hidden in Studio / Odak)
        self.ders_bar = QFrame()
        self.ders_bar.setObjectName("DersBar")
        self.ders_bar.setFixedHeight(44)
        ders_layout = QHBoxLayout(self.ders_bar)
        ders_layout.setContentsMargins(14, 4, 14, 4)
        ders_layout.setSpacing(8)
        self.ders_tool_buttons: dict[str, QPushButton] = {}
        for bid, label in (
            ("pen", "Kalem"),
            ("eraser", "Silgi"),
            ("shape", "Şekiller"),
            ("undo", "Geri al"),
            ("redo", "İleri al"),
        ):
            btn = QPushButton(label)
            btn.setObjectName("SegBtn")
            btn.setIconSize(QSize(16, 16))
            if bid in ("pen", "eraser", "shape"):
                btn.setCheckable(True)
                btn.clicked.connect(lambda _, t=bid: self._select_tool(t))
            elif bid == "undo":
                btn.clicked.connect(self._undo)
            else:
                btn.clicked.connect(self._redo)
            self.ders_tool_buttons[bid] = btn
            ders_layout.addWidget(btn)
        ders_layout.addStretch(1)
        self.ders_color_buttons: dict[str, QPushButton] = {}
        for hex_c, label in QUICK_COLORS.items():
            sw = QPushButton()
            sw.setCheckable(True)
            sw.setAccessibleName(label)
            sw.setToolTip(label)
            sw.setFixedSize(22, 22)
            sw.clicked.connect(lambda _, c=hex_c: self._select_preset_color(c))
            self.ders_color_buttons[hex_c] = sw
            ders_layout.addWidget(sw)
        lesson_tools = QPushButton("Tahta Araçları")
        lesson_tools.setCheckable(True)
        lesson_tools.clicked.connect(self._toggle_floating_board_tools)
        self.lesson_tools_button = lesson_tools
        ders_layout.addWidget(lesson_tools)

        lesson_fullscreen = QPushButton()
        lesson_fullscreen.setObjectName("SegBtn")
        lesson_fullscreen.setAccessibleName("Tam ekran")
        lesson_fullscreen.setToolTip("Tam ekran (F11)")
        lesson_fullscreen.clicked.connect(self._fullscreen)
        self.ders_tool_buttons["fullscreen"] = lesson_fullscreen
        ders_layout.addWidget(lesson_fullscreen)
        outer.addWidget(self.ders_bar)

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
            ("pointer", "İmleç"),
            ("pen", "Kalem (E)"),
            ("eraser", "Silgi (E)"),
            ("shape", "Şekiller"),
            ("undo", "Geri al (Ctrl+Z)"),
            ("redo", "İleri al (Ctrl+Y)"),
        ):
            btn = QPushButton()
            btn.setObjectName("RailBtn")
            btn.setFixedSize(40, 40)
            btn.setIconSize(QSize(20, 20))
            btn.setToolTip(tip)
            btn.setAccessibleName(tip)
            if bid in ("pointer", "pen", "eraser", "shape"):
                btn.setCheckable(True)
                btn.clicked.connect(lambda _, t=bid: self._select_tool(t))
            else:
                btn.clicked.connect(self._undo if bid == "undo" else self._redo)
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
            on_image_drop=self._load_image,
        )
        self.equation_panel = EquationPanel(self.board)
        self.equation_panel.plot_requested.connect(self._plot_equation)
        self.equation_panel.roi_requested.connect(self._toggle_roi_mode)
        self.equation_panel.axes_requested.connect(self._ensure_axes_guide)
        self.equation_panel.hide()
        body_layout.addWidget(self.board, 1)

        # Right Slim Studio Inspector (Studio Mode)
        self.studio_inspector = QFrame()
        self.studio_inspector.setObjectName("StudioInspector")
        self.studio_inspector.setFixedWidth(246)
        insp = QVBoxLayout(self.studio_inspector)
        insp.setContentsMargins(14, 14, 14, 14)
        insp.setSpacing(10)
        pen_title = QLabel("Kalem")
        pen_title.setObjectName("BoardToolsTitle")
        insp.addWidget(pen_title)

        color_row = QHBoxLayout()
        color_row.setSpacing(8)
        self.studio_color_buttons: dict[str, QPushButton] = {}
        for hex_c, label in QUICK_COLORS.items():
            sw = QPushButton()
            sw.setCheckable(True)
            sw.setAccessibleName(label)
            sw.setToolTip(label)
            sw.setFixedSize(30, 30)
            sw.clicked.connect(lambda _, c=hex_c: self._select_preset_color(c))
            self.studio_color_buttons[hex_c] = sw
            color_row.addWidget(sw)
        color_row.addStretch(1)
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

        # Pen thickness
        slider_row = QHBoxLayout()
        slider_row.setSpacing(8)
        width_label = QLabel("Kalınlık")
        width_label.setObjectName("MutedLabel")
        self.width_slider = QSlider(Qt.Orientation.Horizontal)
        self.width_slider.setRange(1, 30)
        self.width_slider.setValue(self.drawing.width)
        self.width_slider.valueChanged.connect(self._set_width)
        self.width_readout = QLabel(f"{self.drawing.width} px")
        self.width_readout.setObjectName("MutedLabel")
        self.width_slider.setAccessibleName("Kalem kalınlığı")
        slider_row.addWidget(width_label)
        slider_row.addStretch(1)
        slider_row.addWidget(self.width_readout)
        insp.addLayout(slider_row)
        insp.addWidget(self.width_slider)

        # Pen nib selector
        nib_row = QHBoxLayout()
        nib_row.setSpacing(4)
        self.nib_buttons: dict[str, QPushButton] = {}
        for ptype, label in (("marker", "İnce"), ("fountain", "Kaligrafi"), ("highlighter", "Fosfor")):
            btn = QPushButton(label)
            btn.setObjectName("NibBtn")
            btn.setCheckable(True)
            btn.clicked.connect(lambda _, pt=ptype: self._set_pen_type(pt))
            self.nib_buttons[ptype] = btn
            nib_row.addWidget(btn)
        insp.addLayout(nib_row)

        clear_btn = self.studio_clear_button = QPushButton("Tahtayı Temizle")
        self._create_board_tools_panel()
        insp.addWidget(self.board_tools_panel)
        clear_btn.clicked.connect(self._clear)
        insp.addWidget(clear_btn)
        insp.addStretch(1)
        body_layout.addWidget(self.studio_inspector)

        # 4. Right Collapsible Settings Drawer (Camera, Gesture, Env, Developer Telemetry)
        self.settings_drawer = QFrame()
        self.settings_drawer.setObjectName("SettingsDrawer")
        self.settings_drawer.setFixedWidth(288)
        drawer_outer = QVBoxLayout(self.settings_drawer)
        drawer_outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        drawer_content = QWidget()
        drawer_layout = QVBoxLayout(drawer_content)
        drawer_layout.setContentsMargins(12, 12, 12, 12)
        drawer_layout.setSpacing(10)

        self.controls = QWidget()
        grid = QGridLayout(self.controls)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(6)

        self.camera_select = QComboBox()
        self.refresh = QPushButton("Kameraları tara")
        self.refresh.clicked.connect(self._scan_cameras)
        self.profile_select = QComboBox()
        self.profile_select.addItems(PROFILES)
        self.size_select = QComboBox()
        for width, height in CAMERA_SIZES:
            self.size_select.addItem(f"{width} × {height}")
        self.mirror = QCheckBox("Aynala")
        self.mirror.setChecked(self.gesture.mirror)

        self.gesture_mode_select = QComboBox()
        for mode in GESTURE_MODES:
            self.gesture_mode_select.addItem(GESTURE_MODE_LABELS[mode], mode)
        self.gesture_mode_select.setCurrentIndex(GESTURE_MODES.index(self.gesture.mode))
        self.gesture_mode_select.currentIndexChanged.connect(self._gesture_mode_changed)

        self.input_mode_select = QComboBox()
        for mode in INPUT_MODES:
            self.input_mode_select.addItem(INPUT_MODE_LABELS[mode], mode)
        self.input_mode_select.setCurrentIndex(INPUT_MODES.index(self.input_mode))
        self.input_mode_select.currentIndexChanged.connect(self._input_mode_changed)

        self.board_mode_select = QComboBox()
        for mode in BOARD_MODES:
            self.board_mode_select.addItem(BOARD_MODE_LABELS[mode], mode)
        self.board_mode_select.currentIndexChanged.connect(self._board_mode_changed)

        self.guide_select = QComboBox()
        for guide in GUIDE_ORDER:
            self.guide_select.addItem(GUIDE_LABELS[guide], guide)
        self.guide_select.currentIndexChanged.connect(self._guide_changed)

        self.theme_select = QComboBox()
        for theme_id in THEME_ORDER:
            self.theme_select.addItem(THEMES[theme_id].name, theme_id)
        self.theme_select.currentIndexChanged.connect(self._theme_changed)

        self.tool = QPushButton("Kalem")
        self.tool.setCheckable(True)
        self.tool.toggled.connect(self._tool_changed)
        self.width_spin = QSpinBox()
        self.width_spin.setRange(1, 30)
        self.width_spin.setValue(self.drawing.width)
        self.width_spin.setSuffix(" px")
        self.width_spin.valueChanged.connect(self._set_width)

        developer = QPushButton("Geliştirici (F8)")
        developer.setCheckable(True)
        developer.toggled.connect(self._developer_toggled)
        self.developer_toggle = developer

        rows = (
            ("Kamera", self.camera_select),
            ("", self.refresh),
            ("Profil", self.profile_select),
            ("Çözünürlük", self.size_select),
            ("Giriş Kaynağı (I)", self.input_mode_select),
            ("Çizim Jesti", self.gesture_mode_select),
            ("Ortam (B)", self.board_mode_select),
            ("Kılavuz (K)", self.guide_select),
            ("Tema (T)", self.theme_select),
            ("Kalınlık", self.width_spin),
            ("Araç (E)", self.tool),
        )
        for row_idx, (lbl, widget) in enumerate(rows):
            if lbl:
                grid.addWidget(QLabel(lbl), row_idx, 0)
                grid.addWidget(widget, row_idx, 1)
            else:
                grid.addWidget(widget, row_idx, 0, 1, 2)
        grid.addWidget(self.mirror, len(rows), 0, 1, 2)
        grid.addWidget(developer, len(rows) + 1, 0, 1, 2)
        drawer_layout.addWidget(self.controls)

        self.developer = QGroupBox("El takibi ve performans")
        dev = QGridLayout(self.developer)
        dev.setSpacing(6)
        self.pinch_start_spin = self._decimal(0.12, 0.45, self.gesture.pinch_start, 0.01, 2)
        self.pinch_end_spin = self._decimal(0.20, 0.60, self.gesture.pinch_end, 0.01, 2)
        self.sensitivity = self._decimal(0.60, 1.50, self.gesture.sensitivity, 0.05)
        self.cutoff = self._decimal(0.30, 8.00, self.gesture.filter.min_cutoff, 0.10)
        self.beta = self._decimal(0.00, 0.25, self.gesture.filter.beta, 0.001, 3)
        self.live_ratio_label = QLabel("Canlı pinch: —")
        self.live_ratio_label.setObjectName("MutedLabel")
        self.landmarks = QCheckBox("21 referans noktasını göster")
        self.landmarks.toggled.connect(self._landmarks_toggled)
        self.readout = QLabel()
        self.readout.setWordWrap(True)
        self.readout.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)
        for row_idx, (label, widget) in enumerate((
            ("Başlangıç eşiği", self.pinch_start_spin),
            ("Bırakma eşiği", self.pinch_end_spin),
            ("Pinch hassasiyeti", self.sensitivity),
            ("Kesim frekansı (Hz)", self.cutoff),
            ("Hıza duyarlılık (β)", self.beta),
        )):
            dev.addWidget(QLabel(label), row_idx, 0)
            dev.addWidget(widget, row_idx, 1)
            widget.valueChanged.connect(self._gesture_settings)
        dev.addWidget(self.live_ratio_label, 5, 0, 1, 2)
        dev.addWidget(self.landmarks, 6, 0, 1, 2)
        dev.addWidget(self.readout, 7, 0, 1, 2)
        drawer_layout.addWidget(self.developer)
        self.developer.hide()
        drawer_layout.addStretch(1)
        scroll.setWidget(drawer_content)
        drawer_outer.addWidget(scroll)
        body_layout.addWidget(self.settings_drawer)
        self.settings_drawer.hide()

        self.camera_select.currentIndexChanged.connect(self._configuration_changed)
        self.profile_select.currentTextChanged.connect(self._profile_changed)
        self.size_select.currentIndexChanged.connect(self._configuration_changed)
        self.mirror.toggled.connect(self._gesture_settings)

        for key, function in (
            ("Ctrl+Z", self._undo),
            ("Ctrl+Y", self._redo),
            ("Ctrl+Shift+Z", self._redo),
            ("Ctrl+Shift+Delete", self._clear),
            ("E", self.tool.toggle),
            ("I", self._cycle_input_mode),
            ("M", self._toggle_equation_panel),
            ("R", self._toggle_roi_mode),
            ("V", self._cycle_layout_mode),
            ("T", self._cycle_theme),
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
        self.set_layout_mode(self.layout_mode)
        self._sync_controls_from_drawing()
        self._loading_settings = False
        self.statusBar().showMessage("Kamera kapalı")
        if auto_scan:
            QTimer.singleShot(0, self._scan_cameras)

    @property
    def profile(self):
        return PROFILES[self.profile_select.currentText()]

    def _create_board_tools_button(self):
        button = QPushButton("Tahta Araçları")
        button.setObjectName("BoardToolsButton")
        menu = QMenu(button)
        menu.setObjectName("BoardToolsMenu")
        button.setMenu(menu)

        def add_section(text: str):
            label = QLabel(text)
            label.setObjectName("BoardToolsSection")
            label.setAccessibleName(text)
            section = QWidgetAction(menu)
            section.setDefaultWidget(label)
            section.setEnabled(False)
            menu.addAction(section)

        def add_action(text: str, shortcut: str, handler):
            action = menu.addAction(text, handler)
            action.setShortcut(QKeySequence(shortcut))
            self.addAction(action)
            return action

        add_section("Şekiller")
        self.smart_shape_action = add_action("Akıllı Şekil", "S", self._toggle_smart_shapes)
        self.smart_shape_action.setCheckable(True)
        add_action("Şekle Dönüştür", "G", self._convert_last_shape)
        menu.addSeparator()
        add_section("Tahta")
        guide_action = add_action("Kılavuz", "K", self._cycle_guide)
        environment_action = add_action("Ortam Ayarları", "B", self._cycle_board_mode)
        self.guide_menu_action = guide_action
        self.environment_menu_action = environment_action

        def refresh_menu():
            self._refresh_board_tools_panel()

        menu.aboutToShow.connect(refresh_menu)
        return button

    def _create_board_tools_panel(self):
        self.board_tools_panel = QFrame(self.studio_inspector)
        self.board_tools_panel.setObjectName("BoardToolsPanel")
        panel = QVBoxLayout(self.board_tools_panel)
        panel.setContentsMargins(12, 10, 12, 12)
        panel.setSpacing(8)

        title = QLabel("Tahta Araçları")
        title.setObjectName("BoardToolsTitle")
        panel.addWidget(title)

        smart_row = QHBoxLayout()
        smart_text = QVBoxLayout()
        smart_title = QLabel("Akıllı Şekil")
        smart_title.setObjectName("BoardToolsGroup")
        smart_hint = QLabel("Çizerken şekilleri düzeltir.")
        smart_hint.setObjectName("BoardToolsSubtext")
        smart_text.addWidget(smart_title)
        smart_text.addWidget(smart_hint)
        smart_row.addLayout(smart_text, 1)
        self.smart_shape_toggle = QPushButton()
        self.smart_shape_toggle.setObjectName("BoardToolsChoice")
        self.smart_shape_toggle.setCheckable(True)
        self.smart_shape_toggle.setFixedWidth(63)
        self.smart_shape_toggle.clicked.connect(self._set_smart_shapes)
        smart_row.addWidget(self.smart_shape_toggle)
        panel.addLayout(smart_row)

        convert_button = QPushButton("Şekle Dönüştür  ·  G")
        convert_button.setObjectName("BoardToolsChoice")
        convert_button.clicked.connect(self._convert_last_shape)
        panel.addWidget(convert_button)
        convert_hint = QLabel("Son çizimi tanınan şekle çevirir.")
        convert_hint.setObjectName("BoardToolsSubtext")
        panel.addWidget(convert_hint)

        panel.addSpacing(3)
        self.guide_stepper = self._create_board_stepper(
            "Kılavuz", lambda: GUIDE_LABELS[self.board.guide], self._cycle_guide,
            lambda: self._step_guide(-1), lambda: self._step_guide(1),
        )
        panel.addWidget(self.guide_stepper)
        self.studio_guide_picker = QWidget()
        guide_layout = QVBoxLayout(self.studio_guide_picker)
        guide_layout.setContentsMargins(0, 0, 0, 0)
        guide_layout.setSpacing(5)
        guide_title = QLabel("Kılavuz")
        guide_title.setObjectName("BoardToolsGroup")
        guide_layout.addWidget(guide_title)
        guide_row = QHBoxLayout()
        guide_row.setSpacing(4)
        self.studio_guide_buttons = {}
        for idx, (guide, label) in enumerate(zip(GUIDE_ORDER, ("Boş", "Kareli", "Çizgili", "Eksen"))):
            button = QPushButton(label)
            button.setObjectName("NibBtn")
            button.setCheckable(True)
            button.setToolTip(GUIDE_LABELS[guide])
            button.clicked.connect(lambda _, i=idx: self._choose_guide(i))
            self.studio_guide_buttons[guide] = button
            guide_row.addWidget(button, 1)
        guide_layout.addLayout(guide_row)
        panel.addWidget(self.studio_guide_picker)
        panel.addWidget(self._create_board_stepper(
            "Ortam Ayarları", lambda: BOARD_MODE_LABELS[self.board.board_mode],
            self._cycle_board_mode, lambda: self._step_board_mode(-1),
            lambda: self._step_board_mode(1),
        ))

        self.board_tools_button = QToolButton(self.board)
        self.board_tools_button.setObjectName("BoardToolsFold")
        self.board_tools_button.setText("⚙")
        self.board_tools_button.setToolTip("Tahta Araçları")
        self.board_tools_button.setAccessibleName("Tahta Araçları panelini aç")
        self.board_tools_button.setVisible(False)
        self.board_tools_button.clicked.connect(self._toggle_floating_board_tools)
        self.board_tools_panel.setVisible(True)
        self._refresh_board_tools_panel()

    def _create_board_stepper(self, title, value, cycle, previous, next_value):
        block = QVBoxLayout()
        block.setSpacing(5)
        heading = QHBoxLayout()
        label = QLabel(title)
        label.setObjectName("BoardToolsGroup")
        heading.addWidget(label)
        key = QLabel("K" if title == "Kılavuz" else "B")
        key.setObjectName("BoardToolsSubtext")
        heading.addStretch(1)
        heading.addWidget(key)
        block.addLayout(heading)

        row = QHBoxLayout()
        row.setSpacing(5)
        back = QPushButton("‹")
        back.setObjectName("BoardToolsStep")
        back.setAccessibleName(f"Önceki {title.lower()}")
        back.clicked.connect(previous)
        row.addWidget(back)
        current = QPushButton()
        current.setObjectName("BoardToolsChoice")
        current.clicked.connect(cycle)
        row.addWidget(current, 1)
        forward = QPushButton("›")
        forward.setObjectName("BoardToolsStep")
        forward.setAccessibleName(f"Sonraki {title.lower()}")
        forward.clicked.connect(next_value)
        row.addWidget(forward)
        block.addLayout(row)
        if title == "Kılavuz":
            self.board_guide_value = current
        else:
            self.board_environment_value = current
        return self._layout_frame(block, value)

    @staticmethod
    def _layout_frame(layout, value):
        frame = QFrame()
        frame.setObjectName("BoardToolsStepper")
        frame.setLayout(layout)
        frame._value_provider = value
        return frame

    def _refresh_board_tools_panel(self):
        if not hasattr(self, "smart_shape_toggle"):
            return
        enabled = self.drawing.smart_shapes
        self.smart_shape_toggle.setChecked(enabled)
        self.smart_shape_toggle.setText("Açık" if enabled else "Kapalı")
        self.board_guide_value.setText(GUIDE_LABELS[self.board.guide])
        environment = BOARD_MODE_LABELS[self.board.board_mode]
        self.board_environment_value.setText(environment)
        self.board_environment_value.setToolTip(environment)
        for guide, button in self.studio_guide_buttons.items():
            button.setChecked(guide == self.board.guide)
        if hasattr(self, "smart_shape_action"):
            enabled = self.drawing.smart_shapes
            self.smart_shape_action.setChecked(enabled)
            self.smart_shape_action.setText(f"Akıllı Şekil  ·  {'Açık' if enabled else 'Kapalı'}")
            self.guide_menu_action.setText(f"Kılavuz  ·  {GUIDE_LABELS[self.board.guide]}")
            self.environment_menu_action.setText(
                f"Ortam Ayarları  ·  {BOARD_MODE_LABELS[self.board.board_mode]}"
            )

    def _set_smart_shapes(self, enabled):
        self.drawing.smart_shapes = enabled
        self._refresh_board_tools_panel()
        self.statusBar().showMessage(
            "Akıllı şekil düzeltme açık." if enabled else "Akıllı şekil düzeltme kapalı."
        )
        self.board.update()

    def _choose_guide(self, index):
        self.guide_select.setCurrentIndex(index)
        self._refresh_board_tools_panel()

    def _step_guide(self, direction):
        guide = GUIDE_ORDER[(GUIDE_ORDER.index(self.board.guide) + direction) % len(GUIDE_ORDER)]
        self.guide_select.setCurrentIndex(GUIDE_ORDER.index(guide))

    def _step_board_mode(self, direction):
        mode = BOARD_MODES[(BOARD_MODES.index(self.board.board_mode) + direction) % len(BOARD_MODES)]
        self.board_mode_select.setCurrentIndex(BOARD_MODES.index(mode))

    def _toggle_floating_board_tools(self):
        opened = self.board_tools_panel.isVisible()
        self.board_tools_panel.setVisible(not opened)
        self.lesson_tools_button.setChecked(not opened)
        self.board_tools_button.setText("×" if not opened else "⚙")
        self.board_tools_button.setAccessibleName(
            "Tahta Araçları panelini kapat" if not opened else "Tahta Araçları panelini aç"
        )
        self._position_board_tools_panel()

    def _position_board_tools_panel(self):
        if self.layout_mode == "studio":
            return
        self.board_tools_button.move(
            max(12, self.board.width() - self.board_tools_button.width() - 16),
            max(12, self.board.height() - self.board_tools_button.height() - 16),
        )
        if not self.board_tools_panel.isVisible():
            return
        width = max(1, min(280, self.board.width() - 24))
        self.board_tools_panel.setFixedWidth(width)
        self.board_tools_panel.adjustSize()
        x = max(12, self.board.width() - width - 16)
        y = 12 if self.layout_mode == "ders" else max(
            12, self.board.height() - self.board_tools_panel.height() - 82
        )
        self.board_tools_panel.move(x, y)
        self.board_tools_panel.raise_()
        self.board_tools_button.raise_()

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

        light = mode == "ders"
        self.setStyleSheet(_build_qss(mode))
        self.board.desktop_palette = mode != "odak"
        self.guide_stepper.setVisible(mode != "studio")
        self.studio_guide_picker.setVisible(mode == "studio")
        self._refresh_board_tools_panel()
        self._refresh_icons(light)

        self.lesson_tools_button.setChecked(False)
        self.studio_rail.setVisible(mode == "studio")
        self.studio_inspector.setVisible(mode == "studio")
        self.ders_bar.setVisible(mode == "ders")
        self.statusBar().setVisible(mode != "odak" and not self.isFullScreen())
        inspector_layout = self.studio_inspector.layout()
        if mode == "studio":
            inspector_layout.removeWidget(self.board_tools_panel)
            self.board_tools_panel.setParent(self.studio_inspector)
            inspector_layout.insertWidget(
                inspector_layout.indexOf(self.studio_clear_button), self.board_tools_panel
            )
            self.board_tools_panel.setFixedWidth(218)
            self.board_tools_panel.layout().setContentsMargins(0, 12, 0, 0)
            self.board_tools_button.setVisible(False)
            self.board_tools_panel.setVisible(True)
        else:
            inspector_layout.removeWidget(self.board_tools_panel)
            self.board_tools_panel.setParent(self.board)
            self.board_tools_panel.setFixedWidth(280)
            self.board_tools_panel.layout().setContentsMargins(12, 10, 12, 12)
            self.board_tools_button.setVisible(mode == "odak")
            self.board_tools_panel.setVisible(False)
            self.board_tools_button.raise_()

        if mode == "odak":
            self.toolbar.set_dock_position("bottom")
            self.toolbar.collapsed = False
            self.toolbar.set_theme("obsidian")
            self.toolbar._rebuild()
            self._update_camera_pill_state()
        else:
            self.toolbar.set_dock_position("left")
            self.toolbar.collapsed = True
            if mode == "ders":
                self.toolbar.set_theme("nordic")
            else:
                theme_id = self.theme_select.currentData() or "obsidian"
                self.toolbar.set_theme(theme_id)
            self.toolbar._rebuild()
            self.board.camera_status_pill = None
        self.equation_panel.apply_theme(self.toolbar.theme)
        self._position_equation_panel()
        self._position_board_tools_panel()
        self.board.update()

    def _cycle_layout_mode(self):
        idx = (LAYOUT_ORDER.index(self.layout_mode) + 1) % len(LAYOUT_ORDER)
        self.set_layout_mode(LAYOUT_ORDER[idx])
        self.statusBar().showMessage(f"Görünüm: {LAYOUT_LABELS[self.layout_mode]}")

    def _refresh_icons(self, light: bool):
        if light:
            icon_color, accent = "#4d5549", "#415b44"
        elif self.layout_mode == "studio":
            icon_color, accent = "#e0ddd9", "#a8c4ea"
        else:
            icon_color, accent = "#a1a1aa", "#fafafa"
        self.logo_label.setPixmap(app_logo_icon(accent, 20).pixmap(20, 20))
        self.settings_toggle.setIcon(tool_icon("settings", icon_color, 15))
        self.header_board_tools.setIcon(tool_icon("adjustments", icon_color, 16))
        self.lesson_tools_button.setIcon(tool_icon("adjustments", icon_color, 16))
        self.image_button.setIcon(tool_icon("image", icon_color, 16))
        self.image_button.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
        for bid, btn in self.rail_buttons.items():
            col = accent if btn.isChecked() else icon_color
            btn.setIcon(tool_icon(bid, col, 20))
        for bid, btn in self.ders_tool_buttons.items():
            col = accent if btn.isChecked() else icon_color
            btn.setIcon(tool_icon(bid, col, 16))

    def _settings_drawer_toggled(self, checked: bool):
        self.settings_drawer.setVisible(checked)

    def _select_tool(self, tool_name: str):
        self._reset_gesture()
        self.drawing.tool = tool_name
        if tool_name == "shape" and self.layout_mode == "odak":
            self.toolbar.open_panel = "shape"
            self.toolbar._rebuild()
        else:
            self.toolbar.close_popover()
        self._sync_controls_from_drawing()
        labels = {"pointer": "İmleç seçildi.", "pen": "Kalem seçildi.", "eraser": "Silgi seçildi.", "shape": "Şekil çizimi seçildi."}
        self.statusBar().showMessage(labels.get(tool_name, ""))
        self.board.update()

    def _select_preset_color(self, hex_color: str):
        self.drawing.finish()
        self.drawing.color = hex_color
        if self.drawing.tool not in ("pen", "shape"):
            self.drawing.tool = "pen"
        self._sync_controls_from_drawing()
        self.board.update()

    def _set_pen_type(self, pen_type: str):
        self.drawing.finish()
        self.drawing.tool = "pen"
        self.drawing.pen_type = pen_type
        self._sync_controls_from_drawing()
        self.board.update()

    def _update_camera_pill_state(self):
        active = self.session is not None and not self.paused and not self.closing
        if self.scan is not None:
            self.camera_toggle.setText("● Taranıyor…")
            self.camera_toggle.setStyleSheet("")
        elif active:
            self.camera_toggle.setText("● Kamera açık")
            self.camera_toggle.setStyleSheet(
                "QPushButton#CamPill { color: #22c55e; border-color: rgba(34,197,94,0.45); }"
            )
        else:
            has_dev = bool(self.camera_select.count())
            self.camera_toggle.setText("● Kamerayı aç" if has_dev else "● Kamera kapalı")
            self.camera_toggle.setStyleSheet("")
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
        for device in devices:
            self.camera_select.addItem(device.label, device)
            if device == previously_selected:
                self.camera_select.setCurrentIndex(self.camera_select.count() - 1)
        self.camera_select.blockSignals(False)
        self.scan = None
        self.refresh.setEnabled(True)
        self.camera_toggle.setEnabled(bool(devices))
        self._update_camera_pill_state()
        self.statusBar().showMessage(error or (
            "Kamera hazır. Açmak için düğmeye bas." if devices else
            "Kamera bulunamadı. Bağlantıyı ve Windows kamera iznini kontrol et."
        ))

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
        self.metrics.reset()
        self._reset_gesture()
        self.paused = False
        self.format_seen = None
        self._frame_synced = False
        requested = CameraFormat(CAMERA_SIZES[self.size_select.currentIndex()], self.profile.camera_fps)
        self.session = self.pipeline_factory(CameraEngine(device, requested), self.profile.tracking_width,
                                             self.model_path, self.metrics)
        self.session.start()
        self.display_timer.start()
        self.refresh.setEnabled(False)
        self.camera_toggle.setEnabled(True)
        self._update_camera_pill_state()
        self.statusBar().showMessage("Kamera ve el takip modeli açılıyor…")

    def _stop_camera(self, restart=False):
        self.pending_restart = restart
        self._reset_gesture()
        self.paused = True
        self.session.shutdown()
        self.camera_toggle.setEnabled(False)
        self._update_camera_pill_state()
        self.board.set_frame(None)
        self._frame_synced = False
        self.board.update()
        self.statusBar().showMessage("Kamera kapatılıyor…")

    def _profile_changed(self, *_):
        self.size_select.blockSignals(True)
        self.size_select.setCurrentIndex(CAMERA_SIZES.index(self.profile.camera_size))
        self.size_select.blockSignals(False)
        self.display_timer.setInterval(round(1000 / self.profile.display_fps))
        self._configuration_changed()

    def _configuration_changed(self, *_):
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
        self._reset_gesture()
        if self.session is not None:
            self.session.output.drain()
        self._save_user_settings()
        self.statusBar().showMessage(f"Giriş kaynağı: {INPUT_MODE_LABELS[mode]} · {self._gesture_hint()}")
        self.board.update()

    def _cycle_input_mode(self):
        idx = (INPUT_MODES.index(self.input_mode) + 1) % len(INPUT_MODES)
        self.input_mode_select.setCurrentIndex(idx)

    def _position_equation_panel(self):
        pw = self.equation_panel.width()
        ph = self.equation_panel.sizeHint().height()
        x = max(12, self.board.width() - pw - 16)
        y = 54 if self.layout_mode == "odak" else 14
        self.equation_panel.setGeometry(x, y, pw, ph)

    def _toggle_equation_panel(self):
        if self.equation_panel.isVisible():
            self.equation_panel.hide()
        else:
            self.equation_panel.apply_theme(self.toolbar.theme)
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
        if self.roi_mode:
            if not self.equation_panel.isVisible():
                self._toggle_equation_panel()
            self.equation_panel.set_status("Tahtadaki denklemin etrafına fare veya el ile kutu çizin.")
            self.statusBar().showMessage("OCR Alan Seçimi aktif: denklemin etrafına kutu çizin.")
        else:
            self.statusBar().showMessage("OCR Alan Seçimi iptal edildi.")
        self.board.update()

    def _ensure_axes_guide(self):
        idx = GUIDE_ORDER.index("axes")
        self.guide_select.setCurrentIndex(idx)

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
                "denklemi seç (grafikten denklem bulma V0.5'te eklenecek)."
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

    def _plot_equation(self, raw_text: str):
        try:
            parsed = parse_equation(raw_text)
        except EquationParseError as error:
            self.equation_panel.set_status(str(error))
            self.statusBar().showMessage(str(error))
            return

        branches = sample_equation(parsed, self.math_coords)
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
        label_text = f"y = {parsed.normalized}" if "=" not in parsed.raw else parsed.raw
        added = self.drawing.add_graph_strokes(
            branches,
            label=label_text,
            label_point=(anchor[0] + 10.0, anchor[1] - 10.0),
            color=self.drawing.color,
            width=max(3, min(5, self.drawing.width)),
            time_ns=perf_counter_ns(),
        )
        if not added:
            msg = "Grafiğin tüm dalları için yer yok. Belge sınırı 40.000 nokta."
            self.equation_panel.set_status(msg)
            self.statusBar().showMessage(msg)
            return
        if self.board.guide == "none":
            self._ensure_axes_guide()

        self.equation_panel.set_status(f"Çizildi: {label_text} ({len(branches)} parça)")
        self.statusBar().showMessage(f"Grafik çizildi: {label_text}")
        self.board.update()

    def _handle_drawing_event(self, event: PenEvent):
        limit = self.drawing.handle(event, self.gesture.thresholds[0])
        if limit is None:
            return
        if limit == "stroke_limit":
            msg = "Çizgi 4.096 noktada tamamlandı. Devam etmek için yeni bir çizgi başlatın."
        else:
            msg = "Belge sınırı 40.000 nokta. Yer açmak için çizimleri silebilirsiniz."
        self._show_board_message(msg)

    def _show_board_message(self, msg: str):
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
                self._run_roi_ocr(rect)
                self.board.update()
            return

        # Prevent conflict if camera hand tracking currently owns an active stroke
        if self.gesture.active and self.drawing.has_active and not self._pointer_active:
            return

        if phase == "begin":
            self._pointer_active = True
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

    def _reset_gesture(self, discard_inflight: bool = True):
        self.gesture.reset()
        if not self._pointer_active:
            self.drawing.finish()
        self._toolbar_captured = False
        self._roi_hand_active = False
        self.toolbar.clear_hover()
        if discard_inflight:
            self.accept_from = perf_counter_ns()
        self.last_observation_wall_ns = None
        self._frame_synced = False
        self.board.drawing_active = False
        self.board.pinch_closeness = 0.0
        self.board.cursor = self.board.raw_cursor = self.board.observation = None
        self.board.update()

    def _save_user_settings(self):
        if getattr(self, "_loading_settings", False) or self.settings_path is None:
            return
        save_settings(
            {
                "pinch_start": round(self.pinch_start_spin.value(), 3),
                "pinch_end": round(self.pinch_end_spin.value(), 3),
                "sensitivity": round(self.sensitivity.value(), 3),
                "min_cutoff": round(self.cutoff.value(), 3),
                "beta": round(self.beta.value(), 4),
                "mirror": bool(self.mirror.isChecked()),
                "gesture_mode": self.gesture.mode,
                "input_mode": self.input_mode,
            },
            self.settings_path,
        )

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
        self._save_user_settings()
        if mode == "index":
            self.statusBar().showMessage(
                "Çizim Jesti: Tek Parmak — yalnızca işaret parmağını açık tutarak çiz."
            )
        else:
            self.statusBar().showMessage(
                "Çizim Jesti: Çimdik (Pinch) — başparmakla işaret parmağını birleştirerek çiz."
            )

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
        self.gesture.sensitivity = self.sensitivity.value()
        self.gesture.filter.min_cutoff = self.cutoff.value()
        self.gesture.filter.beta = self.beta.value()
        self._save_user_settings()
        self._update_live_ratio_label()

    def _sync_controls_from_drawing(self):
        tool_labels = {
            "pointer": "İmleç",
            "pen": "Kalem",
            "eraser": "Silgi",
            "shape": "Şekil",
        }
        self.tool.blockSignals(True)
        self.tool.setChecked(self.drawing.tool == "eraser")
        self.tool.setText(tool_labels.get(self.drawing.tool, "Kalem"))
        self.tool.blockSignals(False)

        for bid in ("pointer", "pen", "eraser", "shape"):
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

        for ptype, btn in self.nib_buttons.items():
            btn.blockSignals(True)
            btn.setChecked(self.drawing.pen_type == ptype)
            btn.blockSignals(False)

        self.rainbow_btn.blockSignals(True)
        self.rainbow_btn.setChecked(self.drawing.color == "rainbow")
        self.rainbow_btn.blockSignals(False)

        self._update_color()
        self._refresh_board_tools_panel()
        self._refresh_icons(self.layout_mode == "ders")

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
            self.toolbar.set_theme(theme_id)
            self.equation_panel.apply_theme(theme_id)
            self.statusBar().showMessage(f"Tema: {THEMES[theme_id].name}")
            self.board.update()

    def _cycle_theme(self):
        theme_id = self.toolbar.cycle_theme()
        self.theme_select.blockSignals(True)
        self.theme_select.setCurrentIndex(THEME_ORDER.index(theme_id))
        self.theme_select.blockSignals(False)
        self.equation_panel.apply_theme(theme_id)
        self.statusBar().showMessage(f"Tema: {THEMES[theme_id].name}")
        self.board.update()

    def _board_mode_changed(self, *_):
        mode = self.board_mode_select.currentData()
        if mode:
            self.board.set_board_mode(mode)
            self._refresh_board_tools_panel()
            self.statusBar().showMessage(f"Tahta ortamı: {BOARD_MODE_LABELS[mode]}")

    def _cycle_board_mode(self):
        idx = (BOARD_MODES.index(self.board.board_mode) + 1) % len(BOARD_MODES)
        mode = BOARD_MODES[idx]
        self.board_mode_select.blockSignals(True)
        self.board_mode_select.setCurrentIndex(idx)
        self.board_mode_select.blockSignals(False)
        self.board.set_board_mode(mode)
        self._refresh_board_tools_panel()
        self.statusBar().showMessage(f"Tahta ortamı: {BOARD_MODE_LABELS[mode]}")

    def _guide_changed(self, *_):
        guide = self.guide_select.currentData()
        if guide:
            self.board.set_guide(guide)
            self._refresh_board_tools_panel()
            self.statusBar().showMessage(f"Tahta kılavuzu: {GUIDE_LABELS[guide]}")

    def _cycle_guide(self):
        idx = (GUIDE_ORDER.index(self.board.guide) + 1) % len(GUIDE_ORDER)
        guide = GUIDE_ORDER[idx]
        self.guide_select.blockSignals(True)
        self.guide_select.setCurrentIndex(idx)
        self.guide_select.blockSignals(False)
        self.board.set_guide(guide)
        self._refresh_board_tools_panel()
        self.statusBar().showMessage(f"Tahta kılavuzu: {GUIDE_LABELS[guide]}")

    def _toggle_smart_shapes(self):
        checked = not self.drawing.smart_shapes
        self._set_smart_shapes(checked)

    def _convert_last_shape(self):
        recognized = self.drawing.convert_last_stroke_to_shape(aspect_ratio=1.0)
        if recognized is not None:
            label = _RECOGNIZED_TR.get(recognized.kind, recognized.kind)
            self._show_board_message(f"Son çizim şekle dönüştürüldü: {label}")
            self.board.update()
        else:
            self._show_board_message("Dönüştürülebilecek uygun bir son çizim bulunamadı.")

    def _tick(self):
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
            self.statusBar().showMessage(
                f"İstenen {requested.size[0]}×{requested.size[1]} @ {requested.fps:g} | "
                f"Kare {width}×{height} · {fps} | {self._gesture_hint()}"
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
            if self.input_mode == "pointer_only":
                if self.gesture.active:
                    self.gesture.reset()
                self.board.cursor = self.board.raw_cursor = None
                self.board.pinch_closeness = 0.0
                self.board.observation = observation
                self.board.drawing_active = self._pointer_active and self.drawing.tool != "pointer"
                render = True
                continue
            for event in self.gesture.update(observation):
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
                        self._run_roi_ocr(rect)
                    continue
                if event.kind == "begin":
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
                    self._handle_drawing_event(event)
                elif event.kind == "point":
                    if not self._toolbar_captured:
                        self._handle_drawing_event(event)
                elif event.kind == "end":
                    if self._toolbar_captured:
                        self._toolbar_captured = False
                    else:
                        self._handle_drawing_event(event)
            if not self._pointer_active and not self.roi_mode and observation.detected and self.gesture.cursor is not None:
                dwell_hit = self.toolbar.hover(
                    self.gesture.cursor,
                    now,
                    self.drawing.has_active or self._toolbar_captured,
                )
                if dwell_hit is not None:
                    self._activate_toolbar_button(dwell_hit)
            else:
                self.toolbar.clear_hover()
            self.board.cursor = None if self._pointer_active else self.gesture.cursor
            self.board.raw_cursor = None if self._pointer_active else self.gesture.raw_cursor
            self.board.pinch_closeness = 0.0 if self._pointer_active else self.gesture.pinch_closeness
            self.board.observation = observation
            self.board.drawing_active = bool(
                self.drawing.has_active
                or (
                    self.gesture.active
                    and not self._toolbar_captured
                    and self.drawing.tool != "pointer"
                )
            )
            self._update_live_ratio_label()
            render = True

        synced_lookup = (
            getattr(session, "tracked_frame", None)
            if self.input_mode != "pointer_only"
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

        if not observations and self.toolbar.hovered_id is not None and (
            self.last_observation_wall_ns is None
            or now - self.last_observation_wall_ns > BRIEF_LOSS_NS
        ):
            self.toolbar.clear_hover()
            render = True
        if (
            self.gesture.last_time is not None
            and self.last_observation_wall_ns is not None
            and now - self.last_observation_wall_ns > max(TRACKING_GAP_NS, 500_000_000)
        ):
            self._reset_gesture(discard_inflight=False)
        if render:
            self.board.update()

    def _set_width(self, width):
        self.drawing.width = width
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

        active_color = self.drawing.color.lower()
        for hex_c, sw in self.studio_color_buttons.items():
            sel = active_color == hex_c
            sw.setChecked(sel)
            ring = "#71717a" if hex_c == "#000000" else "#2e2e32"
            if sel:
                ring = "#a8c4ea"
            bw = "2px" if sel else "1px"
            sw.setStyleSheet(
                f"QPushButton {{ background: {hex_c}; border: {bw} solid {ring}; border-radius: 6px; padding: 0; }} QPushButton:focus {{ border: 3px solid #a8c4ea; }}"
            )
        for hex_c, sw in self.ders_color_buttons.items():
            sel = active_color == hex_c
            sw.setChecked(sel)
            ring = "#415b44" if sel else "#8b8f82"
            bw = "2px" if sel else "1px"
            sw.setStyleSheet(
                f"QPushButton {{ background: {hex_c}; border: {bw} solid {ring}; border-radius: 5px; padding: 0; }} QPushButton:focus {{ border: 3px solid #415b44; }}"
            )

    @contextmanager
    def _drawing_dialog(self):
        self._reset_gesture()
        self._dialog_open = True
        try:
            yield
        finally:
            self._dialog_open = False
            if self.session is not None:
                self.session.output.drain()
            self._reset_gesture()

    def _choose_image(self):
        with self._drawing_dialog():
            path, _ = QFileDialog.getOpenFileName(
                self, "Görsel Aç", "", "Görseller (*.png *.jpg *.jpeg)"
            )
        if path:
            self._load_image(path)

    def _load_image(self, path: str) -> bool:
        suffix = Path(path).suffix.lower()
        if suffix not in (".png", ".jpg", ".jpeg"):
            self._show_board_message("PNG, JPG veya JPEG dosyası seçin.")
            return False

        image = self._read_image(path, suffix)
        if image.isNull():
            self._show_board_message("Görsel açılamadı. Dosya bozuk veya okunamıyor.")
            return False

        self.board.set_reference_image(image)
        self.remove_image_action.setEnabled(True)
        self.statusBar().showMessage(f"Görsel açıldı: {Path(path).name}")
        return True

    @staticmethod
    def _read_image(path: str, suffix: str) -> QImage:
        source = QFile(path)
        if not source.open(QIODevice.OpenModeFlag.ReadOnly):
            return QImage()
        if suffix != ".png":
            # Qt can silently fill missing JPEG rows. Check for the end marker
            # near EOF while allowing padding after the compressed image.
            source.seek(max(0, source.size() - 4096))
            if b"\xff\xd9" not in bytes(source.read(4096)):
                return QImage()
            source.seek(0)
        reader = QImageReader(source, b"png" if suffix == ".png" else b"jpeg")
        reader.setAutoDetectImageFormat(False)
        reader.setAutoTransform(True)
        # Limit the retained image to the board resolution, accounting for EXIF rotation.
        bounds = QSize(*BOARD_SIZE)
        if reader.transformation() & QImageIOHandler.Transformation.TransformationRotate90:
            bounds.transpose()
        size = reader.size()
        if size.width() > bounds.width() or size.height() > bounds.height():
            reader.setScaledSize(size.scaled(bounds, Qt.AspectRatioMode.KeepAspectRatio))
        return reader.read()

    def _remove_image(self):
        self.board.set_reference_image(QImage())
        self.remove_image_action.setEnabled(False)
        self.statusBar().showMessage("Görsel kaldırıldı.")

    def _choose_color(self):
        with self._drawing_dialog():
            initial = QColor("#38bdf8" if self.drawing.color == "rainbow" else self.drawing.color)
            color = QColorDialog.getColor(initial, self, "Kalem rengi")
        if color.isValid():
            self.drawing.color = color.name()
            if self.drawing.tool not in ("pen", "shape"):
                self.drawing.tool = "pen"
            self._sync_controls_from_drawing()
            self.board.update()

    def _undo(self):
        self._reset_gesture()
        if self.drawing.undo():
            self.statusBar().showMessage("Son işlem geri alındı.")
        self.board.update()

    def _redo(self):
        self._reset_gesture()
        if self.drawing.redo():
            self.statusBar().showMessage("İşlem ileri alındı.")
        self.board.update()

    def _clear(self):
        self._reset_gesture()
        self.drawing.clear()
        self.toolbar.close_popover()
        self.board.update()

    def _fullscreen(self):
        if self.isFullScreen():
            self._exit_fullscreen()
        else:
            self._was_maximized = self.isMaximized()
            self.header_bar.hide()
            self.ders_bar.hide()
            self.studio_rail.hide()
            self.studio_inspector.hide()
            self.settings_drawer.hide()
            self.statusBar().hide()
            self.showFullScreen()

    def _exit_fullscreen(self):
        if self.isFullScreen():
            if self._was_maximized:
                self.showMaximized()
            else:
                self.showNormal()
            self.header_bar.show()
            self.settings_drawer.setVisible(self.settings_toggle.isChecked())
            self.set_layout_mode(self.layout_mode)

    def _landmarks_toggled(self, checked):
        self.board.show_landmarks = checked
        self.board.update()

    def _developer_toggled(self, checked):
        self.developer.setVisible(checked)
        self.board.show_debug_cursors = bool(checked)
        self.board.update()
        if checked:
            if not self.settings_toggle.isChecked():
                self.settings_toggle.setChecked(True)
            self.meter = ProcessMeter()
            self.metrics_timer.start(1000)
            self._metrics_tick(initial=True)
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
        self._update_live_ratio_label()
        self.readout.setText(
            f"Kamera {data['capture_fps']:.1f} FPS · Takip {data['tracking_fps']:.1f} FPS · "
            f"Render {data['render_fps']:.1f} FPS · El {'algılandı' if hand else 'algılanmadı'}\n"
            f"Model ort. {duration(model.mean)} ms · Kare işleme (ort./P50/P95/P99) "
            f"{duration(processing.mean)} / {duration(processing.p50)} / "
            f"{duration(processing.p95)} / {duration(processing.p99)} ms\n"
            f"Süreç CPU {cpu_label} (bir mantıksal çekirdek = %100) · RAM {ram_label} · "
            f"Takipte atlanan {data['skipped']} · Üstüne yazılan {overwritten} · "
            f"Arayüzde atlanan {data['delivery_drops']}"
        )

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "equation_panel") and self.equation_panel.isVisible():
            self._position_equation_panel()
        if hasattr(self, "board_tools_panel") and self.layout_mode != "studio":
            self._position_board_tools_panel()

    def closeEvent(self, event):
        self._pending_ocr_image = None
        if self._ocr_worker is None and self.session is None and self.scan is None:
            self.display_timer.stop()
            self.metrics_timer.stop()
            event.accept()
            return
        if not self.closing:
            self.closing = True
            self.header_bar.setEnabled(False)
            self.controls.setEnabled(False)
            self.scan_cancel.set()
            if self.session is not None:
                self._stop_camera()
            if self.session is None and self.scan is None:
                self.statusBar().showMessage("OCR işleminin tamamlanması bekleniyor.")
            else:
                self.statusBar().showMessage("Kamera ve el takip kaynaklarının kapanması bekleniyor…")
        event.ignore()


def run():
    application = QApplication([])
    application.setApplicationName("GeoAir Studio")
    window = MainWindow()
    window.show()
    return application.exec()
