from pathlib import Path
from queue import Empty, Queue
from threading import Event, Thread
from time import perf_counter_ns
from typing import Literal

from PySide6.QtCore import QSize, Qt, QTimer
from PySide6.QtGui import QColor, QKeySequence, QShortcut
from PySide6.QtWidgets import (
    QApplication, QCheckBox, QColorDialog, QComboBox, QDoubleSpinBox, QFileDialog, QFrame,
    QGridLayout, QGroupBox, QHBoxLayout, QLabel, QMainWindow, QPushButton,
    QScrollArea, QSlider, QSpinBox, QToolTip, QVBoxLayout, QWidget,
)

from .board import BOARD_MODES, BOARD_MODE_LABELS, Board
from .camera import CameraEngine, CameraFormat, list_cameras
from .config import BOARD_SIZE, MODEL_PATH, TRACKING_GAP_NS
from .drawing import StrokeEngine
from .geometry import Fit
from .filtering import SMOOTHING_PRESETS
from .gestures import (
    BRIEF_LOSS_NS, DEFAULT_PINCH_END, DEFAULT_PINCH_START,
    GESTURE_MODES, GESTURE_MODE_LABELS, GestureEngine, PenEvent, PinchCalibrator,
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
from .toolbar import AirToolbar, THEME_ORDER, THEMES
from .tracking import require_model

LayoutMode = Literal["studio", "ders", "odak"]
LAYOUT_ORDER: tuple[LayoutMode, ...] = ("studio", "ders", "odak")
LAYOUT_LABELS: dict[LayoutMode, str] = {
    "studio": "Studio",
    "ders": "Ders",
    "odak": "Odak",
}
STUDIO_COLORS = ("#fafafa", "#e4f95b", "#fb923c", "#f472b6")
DERS_COLORS = ("#1d4ed8", "#e53935", "#16a34a", "#0f172a")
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


def _build_qss(light: bool) -> str:
    if light:
        bg, panel, card = "#f1f5f9", "#ffffff", "#f8fafc"
        border, text, muted = "#cbd5e1", "#0f172a", "#475569"
        accent, accent_bg, accent_fg = "#4338ca", "#e0e7ff", "#3730a3"
        hover = "#e2e8f0"
    else:
        bg, panel, card = "#09090b", "#0f0f11", "#18181b"
        border, text, muted = "#27272a", "#fafafa", "#71717a"
        accent, accent_bg, accent_fg = "#e4e4e7", "#27272a", "#ffffff"
        hover = "#232327"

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
    QFrame#StudioInspector {{
        border-top: none; border-bottom: none; border-right: none;
    }}
    QFrame#SettingsDrawer {{
        background-color: {panel};
        border: 1px solid {border};
        border-radius: 14px;
    }}
    QPushButton#FloatingSettingsBtn {{
        background-color: {panel};
        color: {text};
        border: 1px solid {border};
        border-radius: 17px;
        padding: 7px 14px;
        font-weight: 600;
    }}
    QPushButton#FloatingSettingsBtn:hover {{
        background-color: {hover};
    }}
    QPushButton#FloatingSettingsBtn:checked {{
        background-color: {accent_bg};
        color: {accent_fg};
        border-color: {accent};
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
    QPushButton {{
        background-color: {card};
        color: {text};
        border: 1px solid {border};
        border-radius: 7px;
        padding: 5px 10px;
        font-weight: 500;
        outline: none;
    }}
    QPushButton:hover {{
        background-color: {hover};
    }}
    QPushButton:disabled {{
        color: {muted};
        opacity: 0.55;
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
        init_margin = max(0.00, min(0.18, get_finite_number(saved, "active_margin", 0.0)))
        init_z_weight = max(0.00, min(0.60, get_finite_number(saved, "z_weight", 0.38)))
        init_palm_eraser = saved.get("palm_eraser")
        if not isinstance(init_palm_eraser, bool):
            init_palm_eraser = False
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
            active_margin=init_margin,
            z_weight=init_z_weight,
            palm_eraser=init_palm_eraser,
        )
        self._calibrator: PinchCalibrator | None = None
        self.drawing = StrokeEngine()
        self.drawing.color = STUDIO_COLORS[0]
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
        self._root = root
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
        header.addWidget(seg_frame)
        header.addStretch(1)

        self.camera_toggle = QPushButton("● Kamera kapalı")
        self.camera_toggle.setObjectName("CamPill")
        self.camera_toggle.clicked.connect(self._toggle_camera)
        self.camera_toggle.setEnabled(False)
        header.addWidget(self.camera_toggle)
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
            ("fullscreen", "Tam ekran"),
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
                btn.clicked.connect(self._fullscreen)
            self.ders_tool_buttons[bid] = btn
            ders_layout.addWidget(btn)
        math_ders_btn = QPushButton("f(x)")
        math_ders_btn.setObjectName("SegBtn")
        math_ders_btn.setToolTip("Denklem → Grafik (M)")
        math_ders_btn.clicked.connect(self._toggle_equation_panel)
        ders_layout.addWidget(math_ders_btn)
        ders_layout.addStretch(1)
        self.ders_color_buttons: dict[str, QPushButton] = {}
        for hex_c in DERS_COLORS:
            sw = QPushButton()
            sw.setFixedSize(22, 22)
            sw.clicked.connect(lambda _, c=hex_c: self._select_preset_color(c))
            self.ders_color_buttons[hex_c] = sw
            ders_layout.addWidget(sw)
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
        self.smart_shape_toggle = QPushButton("Akıllı Şekil (S)")
        self.smart_shape_toggle.setCheckable(True)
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

        clear_btn = QPushButton("Tahtayı Temizle")
        clear_btn.clicked.connect(self._clear)
        insp.addWidget(clear_btn)
        insp.addStretch(1)
        body_layout.addWidget(self.studio_inspector)

        # 4. Right Floating Settings Drawer & Toggle Button
        self.settings_toggle = QPushButton("Ayarlar", self._root)
        self.settings_toggle.setObjectName("FloatingSettingsBtn")
        self.settings_toggle.setCheckable(True)
        self.settings_toggle.toggled.connect(self._settings_drawer_toggled)

        self.settings_drawer = QFrame(self._root)
        self.settings_drawer.setObjectName("SettingsDrawer")
        self.settings_drawer.setFixedWidth(322)
        drawer_outer = QVBoxLayout(self.settings_drawer)
        drawer_outer.setContentsMargins(0, 0, 0, 0)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        drawer_content = QWidget()
        drawer_layout = QVBoxLayout(drawer_content)
        drawer_layout.setContentsMargins(12, 12, 12, 12)
        drawer_layout.setSpacing(10)

        # Header
        drawer_hdr = QHBoxLayout()
        hdr_title = QLabel("Kamera ve Tahta Ayarları")
        hdr_title.setStyleSheet("font-weight: 700; font-size: 13px;")
        close_drawer_btn = QPushButton("✕")
        close_drawer_btn.setFixedSize(26, 26)
        close_drawer_btn.clicked.connect(lambda: self.settings_toggle.setChecked(False))
        drawer_hdr.addWidget(hdr_title)
        drawer_hdr.addStretch(1)
        drawer_hdr.addWidget(close_drawer_btn)
        drawer_layout.addLayout(drawer_hdr)

        # --- Card 1: Kamerayla Yazma ---
        write_card = QGroupBox("Kamerayla Yazma")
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
        mode_row.setSpacing(6)
        self.btn_mode_pinch = QPushButton("Çimdik (Önerilen)")
        self.btn_mode_index = QPushButton("İşaret Parmağı")
        for b in (self.btn_mode_pinch, self.btn_mode_index):
            b.setCheckable(True)
            b.setMinimumHeight(32)
        self.btn_mode_pinch.setChecked(self.gesture.mode == "pinch")
        self.btn_mode_index.setChecked(self.gesture.mode == "index")
        self.btn_mode_pinch.clicked.connect(lambda: self._select_gesture_mode_btn("pinch"))
        self.btn_mode_index.clicked.connect(lambda: self._select_gesture_mode_btn("index"))
        mode_row.addWidget(self.btn_mode_pinch)
        mode_row.addWidget(self.btn_mode_index)
        write_lay.addLayout(mode_row)

        self.mode_hint_label = QLabel(
            "Başparmak + işaret parmağını birleştirince yazar, ayırınca durur."
            if self.gesture.mode == "pinch"
            else "Sadece işaret parmağını kaldırınca yazar, diğer parmaklar açılınca durur."
        )
        self.mode_hint_label.setWordWrap(True)
        self.mode_hint_label.setObjectName("MutedLabel")
        write_lay.addWidget(self.mode_hint_label)

        # One-Euro Smoothing Slider (1..5)
        sm_hdr = QHBoxLayout()
        sm_hdr.addWidget(QLabel("Titreme Filtresi (One-Euro)"))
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

        # Pinch Threshold Slider (16..45 -> 0.16..0.45)
        pt_hdr = QHBoxLayout()
        pt_hdr.addWidget(QLabel("Çimdik Eşiği"))
        pt_hdr.addStretch(1)
        self.pinch_slider_label = QLabel(f"{self.gesture.pinch_start:.2f}")
        self.pinch_slider_label.setObjectName("MutedLabel")
        pt_hdr.addWidget(self.pinch_slider_label)
        write_lay.addLayout(pt_hdr)

        self.pinch_slider = QSlider(Qt.Orientation.Horizontal)
        self.pinch_slider.setRange(16, 45)
        self.pinch_slider.setValue(int(round(self.gesture.pinch_start * 100)))
        self.pinch_slider.valueChanged.connect(self._pinch_slider_changed)
        write_lay.addWidget(self.pinch_slider)

        self.calibrate_btn = QPushButton("Otomatik El Kalibrasyonu")
        self.calibrate_btn.setMinimumHeight(30)
        self.calibrate_btn.clicked.connect(self._start_pinch_calibration)
        write_lay.addWidget(self.calibrate_btn)
        drawer_layout.addWidget(write_card)

        # --- Card 2: Hızlı Anahtarlar ---
        toggles_card = QGroupBox("Hızlı Anahtarlar")
        toggles_lay = QVBoxLayout(toggles_card)
        toggles_lay.setSpacing(6)
        self.palm_eraser_check = QCheckBox("Avuç İçi Otomatik Silgi (5 parmak açık)")
        self.palm_eraser_check.setChecked(self.gesture.palm_eraser)
        self.palm_eraser_check.toggled.connect(self._gesture_settings)
        self.mirror = QCheckBox("Kamerayı Aynala (Mirror)")
        self.mirror.setChecked(self.gesture.mirror)
        self.landmarks = QCheckBox("El İskeletini Göster (21 nokta)")
        self.landmarks.toggled.connect(self._landmarks_toggled)
        toggles_lay.addWidget(self.palm_eraser_check)
        toggles_lay.addWidget(self.mirror)
        toggles_lay.addWidget(self.landmarks)
        drawer_layout.addWidget(toggles_card)

        # --- Card 3: Görsel Arka Plan (Sürükle & Bırak) ---
        img_card = QGroupBox("Görsel Arka Plan (Sürükle & Bırak)")
        img_lay = QVBoxLayout(img_card)
        img_lay.setSpacing(6)
        img_btn_row = QHBoxLayout()
        self.btn_open_bg_image = QPushButton("Görsel Aç...")
        self.btn_open_bg_image.clicked.connect(self._open_bg_image_dialog)
        self.btn_edit_bg_image = QPushButton("Düzenle")
        self.btn_edit_bg_image.setCheckable(True)
        self.btn_edit_bg_image.setEnabled(False)
        self.btn_edit_bg_image.setToolTip("Görselin köşe/kenarlarından tutarak boyutlandır ve taşı")
        self.btn_edit_bg_image.toggled.connect(self._toggle_bg_image_edit)
        self.btn_clear_bg_image = QPushButton("Kaldır")
        self.btn_clear_bg_image.setEnabled(False)
        self.btn_clear_bg_image.clicked.connect(self._clear_bg_image)
        img_btn_row.addWidget(self.btn_open_bg_image)
        img_btn_row.addWidget(self.btn_edit_bg_image)
        img_btn_row.addWidget(self.btn_clear_bg_image)
        img_lay.addLayout(img_btn_row)

        self.bg_image_status = QLabel("Görseli doğrudan tahtanın üstüne sürükleyip bırakabilirsin.")
        self.bg_image_status.setWordWrap(True)
        self.bg_image_status.setObjectName("MutedLabel")
        img_lay.addWidget(self.bg_image_status)

        scale_hdr = QHBoxLayout()
        scale_hdr.addWidget(QLabel("Görsel Boyutu"))
        scale_hdr.addStretch(1)
        self.bg_scale_label = QLabel("%100")
        self.bg_scale_label.setObjectName("MutedLabel")
        scale_hdr.addWidget(self.bg_scale_label)
        img_lay.addLayout(scale_hdr)

        self.bg_scale_slider = QSlider(Qt.Orientation.Horizontal)
        self.bg_scale_slider.setRange(20, 200)
        self.bg_scale_slider.setValue(100)
        self.bg_scale_slider.setEnabled(False)
        self.bg_scale_slider.valueChanged.connect(self._bg_image_scale_changed)
        img_lay.addWidget(self.bg_scale_slider)

        op_hdr = QHBoxLayout()
        op_hdr.addWidget(QLabel("Görsel Opaklığı"))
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
        drawer_layout.addWidget(img_card)

        # --- Card 4: Tahta ve Kamera ---
        self.controls = QGroupBox("Tahta ve Kamera")
        grid = QGridLayout(self.controls)
        grid.setSpacing(6)

        self.camera_select = QComboBox()
        self.refresh = QPushButton("Kameraları tara")
        self.refresh.clicked.connect(self._scan_cameras)
        self.profile_select = QComboBox()
        self.profile_select.addItems(PROFILES)
        self.size_select = QComboBox()
        for width, height in CAMERA_SIZES:
            self.size_select.addItem(f"{width} × {height}")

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

        developer = QPushButton("Gelişmiş / Geliştirici (F8)")
        developer.setCheckable(True)
        developer.toggled.connect(self._developer_toggled)
        self.developer_toggle = developer

        rows = (
            ("Ortam (B)", self.board_mode_select),
            ("Kılavuz (K)", self.guide_select),
            ("Tema (T)", self.theme_select),
            ("Kamera", self.camera_select),
            ("", self.refresh),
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
        drawer_layout.addStretch(1)
        scroll.setWidget(drawer_content)
        drawer_outer.addWidget(scroll)
        self.settings_drawer.hide()
        self.settings_drawer.raise_()
        self.settings_toggle.raise_()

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
        self.set_layout_mode("studio")
        self._sync_controls_from_drawing()
        self._loading_settings = False
        self.statusBar().showMessage("Kamera kapalı")
        if auto_scan:
            QTimer.singleShot(0, self._scan_cameras)

    @property
    def profile(self):
        return PROFILES[self.profile_select.currentText()]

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
        self.setStyleSheet(_build_qss(light))
        self._refresh_icons(light)

        self.studio_rail.setVisible(mode == "studio")
        self.studio_inspector.setVisible(mode == "studio")
        self.ders_bar.setVisible(mode == "ders")
        self.statusBar().setVisible(mode != "odak" and not self.isFullScreen())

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
        self._position_floating_settings()
        self.board.update()

    def _cycle_layout_mode(self):
        idx = (LAYOUT_ORDER.index(self.layout_mode) + 1) % len(LAYOUT_ORDER)
        self.set_layout_mode(LAYOUT_ORDER[idx])
        self.statusBar().showMessage(f"Görünüm: {LAYOUT_LABELS[self.layout_mode]}")

    def _refresh_icons(self, light: bool):
        icon_color = "#1e293b" if light else "#a1a1aa"
        accent = "#4338ca" if light else "#fafafa"
        self.logo_label.setPixmap(app_logo_icon(accent, 20).pixmap(20, 20))
        self.settings_toggle.setIcon(tool_icon("settings", icon_color, 15))
        self.wave_label.setPixmap(tool_icon("wave", "#94a3b8" if light else "#71717a", 20).pixmap(20, 20))
        for bid, btn in self.rail_buttons.items():
            col = accent if btn.isChecked() else icon_color
            btn.setIcon(tool_icon(bid, col, 20))
        for bid, btn in self.ders_tool_buttons.items():
            col = accent if btn.isChecked() else icon_color
            btn.setIcon(tool_icon(bid, col, 16))

    def _position_floating_settings(self):
        if not hasattr(self, "_root") or not hasattr(self, "settings_drawer"):
            return
        w = max(320, self._root.width())
        h = max(240, self._root.height())
        top_y = 12
        if self.header_bar.isVisible():
            top_y += self.header_bar.height()
        if self.ders_bar.isVisible():
            top_y += self.ders_bar.height()
        bottom_pad = 14
        drawer_w = min(322, max(250, w - 28))
        drawer_h = max(220, h - top_y - bottom_pad)
        drawer_x = max(12, w - drawer_w - 14)
        self.settings_drawer.setGeometry(drawer_x, top_y, drawer_w, drawer_h)

        self.settings_toggle.adjustSize()
        btn_w = max(96, self.settings_toggle.sizeHint().width())
        btn_h = max(34, self.settings_toggle.sizeHint().height())
        btn_y = top_y + max(0, (drawer_h - btn_h) // 2)
        if self.settings_drawer.isVisible():
            btn_x = max(10, drawer_x - btn_w - 8)
        else:
            btn_x = max(10, w - btn_w - 14)
        self.settings_toggle.setGeometry(btn_x, btn_y, btn_w, btn_h)
        self.settings_drawer.raise_()
        self.settings_toggle.raise_()

    def _settings_drawer_toggled(self, checked: bool):
        self.settings_drawer.setVisible(checked)
        self._position_floating_settings()

    def _select_tool(self, tool_name: str):
        self._reset_gesture()
        self.drawing.tool = tool_name
        if tool_name == "shape" and self.layout_mode == "odak":
            self.toolbar.open_panel = "shape"
            self.toolbar._rebuild()
        else:
            self.toolbar.close_popover()
        self._sync_controls_from_drawing()
        labels = {"pen": "Kalem seçildi.", "eraser": "Silgi seçildi.", "shape": "Şekil çizimi seçildi."}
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
        if event.eraser:
            prev_tool = self.drawing.tool
            prev_radius = self.drawing.eraser_radius
            self.drawing.tool = "eraser"
            self.drawing.eraser_radius = max(prev_radius, 34)
            try:
                limit = self.drawing.handle(event, self.gesture.thresholds[0])
            finally:
                self.drawing.tool = prev_tool
                self.drawing.eraser_radius = prev_radius
        else:
            limit = self.drawing.handle(event, self.gesture.thresholds[0])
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
                "active_margin": round(self.active_margin_spin.value(), 3),
                "z_weight": round(self.z_weight_spin.value(), 3),
                "palm_eraser": bool(self.palm_eraser_check.isChecked()),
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
        self.btn_mode_pinch.setChecked(mode == "pinch")
        self.btn_mode_index.setChecked(mode == "index")
        self.mode_hint_label.setText(
            "Başparmak + işaret parmağını birleştirince yazar, ayırınca durur."
            if mode == "pinch"
            else "Sadece işaret parmağını kaldırınca yazar, diğer parmaklar açılınca durur."
        )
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
        self.gesture.active_margin = self.active_margin_spin.value()
        self.gesture.z_weight = self.z_weight_spin.value()
        self.gesture.palm_eraser = bool(self.palm_eraser_check.isChecked())
        self.pinch_slider.blockSignals(True)
        self.pinch_slider.setValue(int(round(start_val * 100)))
        self.pinch_slider.blockSignals(False)
        self.pinch_slider_label.setText(f"{start_val:.2f}")
        self._save_user_settings()
        self._update_live_ratio_label()


    def _select_gesture_mode_btn(self, mode: str):
        idx = self.gesture_mode_select.findData(mode)
        if idx >= 0:
            self.gesture_mode_select.setCurrentIndex(idx)

    def _smooth_slider_changed(self, value: int):
        presets = {
            1: ("Çok Hızlı", 2.50, 0.080),
            2: ("Hızlı", 1.80, 0.060),
            3: ("Dengeli", 1.20, 0.040),
            4: ("Pürüzsüz", 0.75, 0.025),
            5: ("Ultra Pürüzsüz", 0.45, 0.015),
        }
        label, cutoff_val, beta_val = presets.get(value, presets[3])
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
        self.pinch_slider_label.setText(f"{start_val:.2f}")
        self.pinch_start_spin.blockSignals(True)
        self.pinch_end_spin.blockSignals(True)
        self.pinch_start_spin.setValue(start_val)
        self.pinch_end_spin.setValue(end_val)
        self.pinch_start_spin.blockSignals(False)
        self.pinch_end_spin.blockSignals(False)
        self._gesture_settings()

    def _open_bg_image_dialog(self):
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Arka Plan Görseli Seç",
            "",
            "Görseller (*.png *.jpg *.jpeg *.bmp *.webp *.gif)",
        )
        if path and self.board.set_background_image(path):
            self._on_board_image_dropped(path)

    def _on_board_image_dropped(self, path: str):
        name = Path(path).name
        self.bg_image_status.setText(f"Yüklü: {name} · Köşe/kenardan boyutlandırabilirsin.")
        self.btn_edit_bg_image.setEnabled(True)
        self.btn_edit_bg_image.blockSignals(True)
        self.btn_edit_bg_image.setChecked(self.board.bg_image_selected)
        self.btn_edit_bg_image.blockSignals(False)
        self.btn_clear_bg_image.setEnabled(True)
        self.bg_scale_slider.setEnabled(True)
        self.bg_opacity_slider.setEnabled(True)
        self.bg_scale_slider.blockSignals(True)
        self.bg_scale_slider.setValue(100)
        self.bg_scale_slider.blockSignals(False)
        self.bg_scale_label.setText("%100")
        self.statusBar().showMessage(f"Arka plan görseli yüklendi: {name} (boyutlandırmak için tutamaçları sürükle)")

    def _on_board_image_rect_changed(self, scale: float):
        pct = max(20, min(200, int(round(scale * 100))))
        self.bg_scale_slider.blockSignals(True)
        self.bg_scale_slider.setValue(pct)
        self.bg_scale_slider.blockSignals(False)
        self.bg_scale_label.setText(f"%{pct}")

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

    def _clear_bg_image(self):
        self.board.clear_background_image()
        self.bg_image_status.setText("Görseli doğrudan tahtanın üstüne sürükleyip bırakabilirsin.")
        self.btn_edit_bg_image.blockSignals(True)
        self.btn_edit_bg_image.setChecked(False)
        self.btn_edit_bg_image.setEnabled(False)
        self.btn_edit_bg_image.blockSignals(False)
        self.btn_clear_bg_image.setEnabled(False)
        self.bg_scale_slider.setEnabled(False)
        self.bg_opacity_slider.setEnabled(False)
        self.bg_scale_slider.setValue(100)
        self.bg_opacity_slider.setValue(100)
        self.statusBar().showMessage("Arka plan görseli kaldırıldı.")

    def _bg_image_scale_changed(self, value: int):
        self.bg_scale_label.setText(f"%{value}")
        self.board.set_background_image_scale(value / 100.0)

    def _bg_image_opacity_changed(self, value: int):
        self.bg_opacity_label.setText(f"%{value}")
        self.board.set_background_image_opacity(value / 100.0)

    def _smoothing_preset_changed(self, *_):
        key = self.smooth_preset_select.currentData()
        if not key or key not in SMOOTHING_PRESETS:
            return
        _label, cutoff_val, beta_val = SMOOTHING_PRESETS[key]
        self.cutoff.blockSignals(True)
        self.beta.blockSignals(True)
        self.cutoff.setValue(cutoff_val)
        self.beta.setValue(beta_val)
        self.cutoff.blockSignals(False)
        self.beta.blockSignals(False)
        self._gesture_settings()

    def _start_pinch_calibration(self):
        if self._calibrator is not None:
            self._calibrator = None
            self.calibrate_btn.setText("Otomatik El Kalibrasyonu")
            self.statusBar().showMessage("El kalibrasyonu iptal edildi.")
            return
        if self.session is None or not self.session.alive:
            self.statusBar().showMessage("Kalibrasyon için önce kamerayı başlat.")
            return
        self._reset_gesture()
        self._calibrator = PinchCalibrator(samples_per_stage=24, z_weight=self.gesture.z_weight)
        self.calibrate_btn.setText("Kalibrasyon sürüyor... (İptal)")
        self.statusBar().showMessage("Kalibrasyon 1/2: Elini kameraya doğru açık tut (yaklaşık 1 sn)...")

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

        for bid in ("pen", "eraser", "shape"):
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

        self.smart_shape_toggle.blockSignals(True)
        self.smart_shape_toggle.setChecked(self.drawing.smart_shapes)
        self.smart_shape_toggle.blockSignals(False)

        self.rainbow_btn.blockSignals(True)
        self.rainbow_btn.setChecked(self.drawing.color == "rainbow")
        self.rainbow_btn.blockSignals(False)

        self._update_color()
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
            self.statusBar().showMessage(f"Tahta ortamı: {BOARD_MODE_LABELS[mode]}")

    def _cycle_board_mode(self):
        idx = (BOARD_MODES.index(self.board.board_mode) + 1) % len(BOARD_MODES)
        mode = BOARD_MODES[idx]
        self.board_mode_select.blockSignals(True)
        self.board_mode_select.setCurrentIndex(idx)
        self.board_mode_select.blockSignals(False)
        self.board.set_board_mode(mode)
        self.statusBar().showMessage(f"Tahta ortamı: {BOARD_MODE_LABELS[mode]}")

    def _guide_changed(self, *_):
        guide = self.guide_select.currentData()
        if guide:
            self.board.set_guide(guide)
            self.statusBar().showMessage(f"Tahta kılavuzu: {GUIDE_LABELS[guide]}")

    def _cycle_guide(self):
        idx = (GUIDE_ORDER.index(self.board.guide) + 1) % len(GUIDE_ORDER)
        guide = GUIDE_ORDER[idx]
        self.guide_select.blockSignals(True)
        self.guide_select.setCurrentIndex(idx)
        self.guide_select.blockSignals(False)
        self.board.set_guide(guide)
        self.statusBar().showMessage(f"Tahta kılavuzu: {GUIDE_LABELS[guide]}")

    def _smart_shape_toggled(self, checked):
        self.drawing.smart_shapes = checked
        self.statusBar().showMessage(
            "Akıllı şekil düzeltme açık." if checked else "Akıllı şekil düzeltme kapalı."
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
            if self._calibrator is not None:
                cal_result = self._calibrator.feed(observation)
                if cal_result is not None:
                    new_start, new_end = cal_result
                    self._calibrator = None
                    self.calibrate_btn.setText("Otomatik El Kalibrasyonu")
                    self.pinch_start_spin.blockSignals(True)
                    self.pinch_end_spin.blockSignals(True)
                    self.pinch_start_spin.setValue(new_start)
                    self.pinch_end_spin.setValue(new_end)
                    self.pinch_start_spin.blockSignals(False)
                    self.pinch_end_spin.blockSignals(False)
                    self._gesture_settings()
                    self.statusBar().showMessage(
                        f"Kalibrasyon tamamlandı: Başlangıç={new_start:.2f}, Bırakma={new_end:.2f}"
                    )
                else:
                    pct = int(self._calibrator.progress * 100)
                    if self._calibrator.stage == "open":
                        self.statusBar().showMessage(f"Kalibrasyon 1/2: Elini açık tut (%{pct})")
                    else:
                        self.statusBar().showMessage(f"Kalibrasyon 2/2: Başparmak ve işaret parmağını birleştir (%{pct})")
                self.board.observation = observation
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
                    if self.board.bg_image_selected:
                        self.board.set_background_image_selected(False)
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

        for hex_c, sw in self.studio_color_buttons.items():
            sel = self.drawing.color.lower() == hex_c.lower()
            ring = "#ffffff" if sel else "#2e2e32"
            bw = "2px" if sel else "1px"
            sw.setStyleSheet(
                f"QPushButton {{ background: {hex_c}; border: {bw} solid {ring}; border-radius: 8px; padding: 0; outline: none; }}"
            )
        for hex_c, sw in self.ders_color_buttons.items():
            sel = self.drawing.color.lower() == hex_c.lower()
            ring = "#4338ca" if sel else "#cbd5e1"
            bw = "2px" if sel else "1px"
            sw.setStyleSheet(
                f"QPushButton {{ background: {hex_c}; border: {bw} solid {ring}; border-radius: 11px; padding: 0; }}"
            )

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
            self.settings_toggle.setChecked(False)
            self.settings_drawer.hide()
            self.statusBar().hide()
            self.showFullScreen()
            self._position_floating_settings()

    def _exit_fullscreen(self):
        if self.isFullScreen():
            if self._was_maximized:
                self.showMaximized()
            else:
                self.showNormal()
            self.header_bar.show()
            self.settings_drawer.setVisible(self.settings_toggle.isChecked())
            self.set_layout_mode(self.layout_mode)
        elif self.board.bg_image_selected:
            self.board.set_background_image_selected(False)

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

    def showEvent(self, event):
        super().showEvent(event)
        self._position_floating_settings()

    def resizeEvent(self, event):
        super().resizeEvent(event)
        if hasattr(self, "equation_panel") and self.equation_panel.isVisible():
            self._position_equation_panel()
        self._position_floating_settings()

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
