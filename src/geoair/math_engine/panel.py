from PySide6.QtCore import QSize, Qt, QTimer, Signal
from PySide6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QScrollArea,
    QSlider,
    QStackedWidget,
    QVBoxLayout,
    QWidget,
)

from .parser import (
    EquationParseError,
    detect_parameters,
    format_pretty_math,
    parse_equation,
    parse_parametric_equation,
)


GEOGEBRA_GRAPH_COLORS: tuple[str, ...] = (
    "#2563EB",  # GeoGebra Mavi
    "#DC2626",  # Kırmızı
    "#16A34A",  # Yeşil
    "#9333EA",  # Mor
    "#EA580C",  # Turuncu
    "#0891B2",  # Turkuaz
    "#DB2777",  # Pembe
    "#CA8A04",  # Altın
)

GEOGEBRA_COLOR_NAMES: dict[str, str] = {
    "#2563EB": "Mavi",
    "#DC2626": "Kırmızı",
    "#16A34A": "Yeşil",
    "#9333EA": "Mor",
    "#EA580C": "Turuncu",
    "#0891B2": "Turkuaz",
    "#DB2777": "Pembe",
    "#CA8A04": "Altın",
}

GEOGEBRA_FN_NAMES: tuple[str, ...] = ("f", "g", "h", "p", "q", "r", "s", "t")


_PANEL_STYLES = {
    "apple_dark": (
        "rgba(34, 34, 36, 246)",
        "rgba(255, 255, 255, 24)",
        "#F5F5F7",
        "#8E8E93",
        "#2B2B2E",
        "rgba(255, 255, 255, 26)",
        "#0A84FF",
        "#FFFFFF",
        "#323236",
        "rgba(48, 209, 88, 34)",
        "#30D158",
        "rgba(255, 69, 58, 34)",
        "#FF453A",
    ),
    "notion_dark": (
        "rgba(32, 32, 32, 248)",
        "rgba(255, 255, 255, 22)",
        "#EBEBEA",
        "#8A8A86",
        "#282828",
        "rgba(255, 255, 255, 24)",
        "#D4D3CE",
        "#191919",
        "#303030",
        "rgba(130, 184, 154, 34)",
        "#82B89A",
        "rgba(224, 108, 101, 34)",
        "#E06C65",
    ),
    "goodnotes_light": (
        "rgba(255, 255, 255, 250)",
        "rgba(29, 29, 31, 24)",
        "#1D1D1F",
        "#6E6E73",
        "#F2F1EC",
        "rgba(29, 29, 31, 28)",
        "#007AFF",
        "#FFFFFF",
        "#EAE8E1",
        "rgba(22, 163, 74, 24)",
        "#15803D",
        "rgba(215, 0, 21, 22)",
        "#D70015",
    ),
    "obsidian": (
        "rgba(12, 12, 14, 244)",
        "rgba(255, 255, 255, 36)",
        "#FAFAFA",
        "#A1A1AA",
        "#18181B",
        "#27272A",
        "#2563EB",
        "#FFFFFF",
        "#222228",
        "rgba(34, 197, 94, 34)",
        "#4ADE80",
        "rgba(239, 68, 68, 34)",
        "#F87171",
    ),
    "emerald": (
        "rgba(20, 38, 32, 246)",
        "rgba(196, 168, 108, 100)",
        "#F8FAFC",
        "#CBD5E1",
        "#1A332A",
        "rgba(196, 168, 108, 92)",
        "#F59E0B",
        "#0F172A",
        "#244539",
        "rgba(34, 197, 94, 38)",
        "#86EFAC",
        "rgba(239, 68, 68, 38)",
        "#FCA5A5",
    ),
    "nordic": (
        "rgba(248, 250, 252, 248)",
        "rgba(15, 23, 42, 34)",
        "#0F172A",
        "#475569",
        "#FFFFFF",
        "#CBD5E1",
        "#2563EB",
        "#FFFFFF",
        "#EFF6FF",
        "rgba(22, 163, 74, 28)",
        "#15803D",
        "rgba(220, 38, 38, 26)",
        "#B91C1C",
    ),
}


_PRESET_EXAMPLES: tuple[tuple[str, str], ...] = (
    ("Parabol · x² − 4", "x^2 - 4"),
    ("Sinüs · 2·sin(x)", "2*sin(x)"),
    ("Karekök · √(x + 3)", "√(x + 3)"),
    ("Mutlak · |x − 2|", "|x - 2|"),
    ("Hiperbol · 1 / x", "1/x"),
    ("Kübik · x³ − 3x", "x^3 - 3*x"),
    ("Üstel · e^(0.5x)", "exp(0.5*x)"),
    ("Log · ln(x + 2)", "ln(x + 2)"),
    ("Sürgülü · a·x² + b", "a*x^2 + b"),
    ("Dalga · a·sin(b·x)", "a*sin(b*x)"),
)

_DEFAULT_PARAM_VALUES: dict[str, float] = {
    "a": 1.0,
    "b": 0.0,
    "c": 0.0,
    "k": 1.0,
    "m": 1.0,
}


class _AutoHeightScrollArea(QScrollArea):
    """Scroll area whose sizeHint tracks its inner content so the panel shrinks/grows cleanly."""

    def sizeHint(self) -> QSize:
        w = self.widget()
        if w is not None:
            sh = w.sizeHint()
            return QSize(sh.width(), sh.height())
        return super().sizeHint()

    def minimumSizeHint(self) -> QSize:
        return QSize(0, 0)


class EquationPanel(QFrame):
    """GeoGebra-inspired floating graphing calculator panel for Equation -> Graph entry."""

    plot_requested = Signal(str)
    roi_requested = Signal()
    axes_requested = Signal()
    keypoints_toggled = Signal(bool)
    delete_graph_requested = Signal(object)
    recolor_graph_requested = Signal(object, str)
    parametric_changed = Signal(str, dict)
    size_changed = Signal()
    closed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("EquationPanel")
        self.setFixedWidth(404)
        self._theme_id = "obsidian"
        self._entries: list[dict] = []
        self._archived_entries: dict[str, dict] = {}
        self._next_index = 0
        self._entry_seq = 0
        self._active_param_entry_id: str | None = None
        self._param_value_labels: dict[str, QLabel] = {}
        self._param_sliders: dict[str, QSlider] = {}
        self._param_play_buttons: dict[str, QPushButton] = {}
        self._param_anim_timers: dict[str, QTimer] = {}
        self._param_anim_dirs: dict[str, int] = {}
        self._selected_color: str | None = None  # None => Auto-cycle GeoGebra palette
        self._color_buttons: dict[str, QPushButton] = {}
        self._validate_timer = QTimer(self)
        self._validate_timer.setSingleShot(True)
        self._validate_timer.setInterval(120)
        self._validate_timer.timeout.connect(self._validate_current_input)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(7)

        # Header
        header = QHBoxLayout()
        header.setSpacing(6)
        self.title_label = QLabel("f(x) Grafik Hesaplayıcı")
        self.title_label.setObjectName("EqTitle")

        self.keypad_toggle_btn = QPushButton("⌨ Klavye")
        self.keypad_toggle_btn.setObjectName("EqSubtleBtn")
        self.keypad_toggle_btn.setCheckable(True)
        self.keypad_toggle_btn.setChecked(True)
        self.keypad_toggle_btn.setToolTip("Matematik klavyesini göster / gizle")
        self.keypad_toggle_btn.toggled.connect(self._toggle_keypad)

        self.close_btn = QPushButton("×")
        self.close_btn.setFixedSize(24, 24)
        self.close_btn.setToolTip("Paneli kapat (M)")
        self.close_btn.clicked.connect(self._on_close)

        header.addWidget(self.title_label)
        header.addStretch(1)
        header.addWidget(self.keypad_toggle_btn)
        header.addWidget(self.close_btn)
        layout.addLayout(header)

        # GeoGebra-style Algebra Input Row
        input_row = QHBoxLayout()
        input_row.setSpacing(6)

        self.fn_prefix_label = QLabel("● f(x) =")
        self.fn_prefix_label.setObjectName("EqPrefix")
        self.fn_prefix_label.setToolTip("Sıradaki fonksiyon adı ve seçili rengi")

        self.input_edit = QLineEdit()
        self.input_edit.setPlaceholderText("x^2 - 4, sin(x), √(x+1), |x|...")
        self.input_edit.returnPressed.connect(self._emit_plot)
        self.input_edit.textChanged.connect(self._on_input_changed)

        self.plot_btn = QPushButton("Çiz ↵")
        self.plot_btn.setObjectName("EqPrimary")
        self.plot_btn.setFixedWidth(56)
        self.plot_btn.clicked.connect(self._emit_plot)

        input_row.addWidget(self.fn_prefix_label)
        input_row.addWidget(self.input_edit, 1)
        input_row.addWidget(self.plot_btn)
        layout.addLayout(input_row)

        # Live Pretty-Math Preview + Instant Parse Validation Badge
        preview_box = QFrame()
        preview_box.setObjectName("EqPreviewBox")
        preview_lay = QHBoxLayout(preview_box)
        preview_lay.setContentsMargins(8, 5, 8, 5)
        preview_lay.setSpacing(6)

        self.preview_label = QLabel("Önizleme: f(x) = x² − 4")
        self.preview_label.setObjectName("EqPreviewText")
        self.preview_label.setTextFormat(Qt.PlainText)

        self.valid_badge = QLabel("Hazır")
        self.valid_badge.setObjectName("EqBadgeMuted")
        self.valid_badge.setAlignment(Qt.AlignCenter)

        preview_lay.addWidget(self.preview_label, 1)
        preview_lay.addWidget(self.valid_badge)
        layout.addWidget(preview_box)

        # Function Color Picker Row (Auto + 8 Swatches)
        color_row = QHBoxLayout()
        color_row.setSpacing(5)
        color_lbl = QLabel("Renk:")
        color_lbl.setObjectName("EqSectionLabel")
        color_row.addWidget(color_lbl)

        self.auto_color_btn = QPushButton("Oto")
        self.auto_color_btn.setObjectName("EqSubtleBtn")
        self.auto_color_btn.setCheckable(True)
        self.auto_color_btn.setChecked(True)
        self.auto_color_btn.setFixedHeight(22)
        self.auto_color_btn.setFocusPolicy(Qt.NoFocus)
        self.auto_color_btn.setToolTip("Her yeni fonksiyon için otomatik farklı renk seç")
        self.auto_color_btn.clicked.connect(lambda: self.set_graph_color(None))
        color_row.addWidget(self.auto_color_btn)

        for hex_col in GEOGEBRA_GRAPH_COLORS:
            sw = QPushButton("")
            sw.setFixedSize(20, 20)
            sw.setFocusPolicy(Qt.NoFocus)
            sw.setToolTip(f"Grafik rengi: {GEOGEBRA_COLOR_NAMES.get(hex_col, hex_col)}")
            sw.clicked.connect(lambda _c=False, c=hex_col: self.set_graph_color(c))
            self._color_buttons[hex_col] = sw
            color_row.addWidget(sw)
        color_row.addStretch(1)
        layout.addLayout(color_row)

        # Scrollable middle body (keypad + live sliders + plotted list) so nothing clips
        # when sliders and keypad are open simultaneously.
        self.body_scroll = _AutoHeightScrollArea()
        self.body_scroll.setObjectName("EqBodyScroll")
        self.body_scroll.setWidgetResizable(True)
        self.body_scroll.setFrameShape(QFrame.NoFrame)
        self.body_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.body_scroll.setAutoFillBackground(False)
        self.body_scroll.viewport().setAutoFillBackground(False)

        self.body_content = QWidget()
        self.body_content.setObjectName("EqBodyContent")
        self.body_content.setAutoFillBackground(False)
        body_lay = QVBoxLayout(self.body_content)
        body_lay.setContentsMargins(0, 0, 0, 0)
        body_lay.setSpacing(7)

        # Tabbed GeoGebra On-Screen Math Keyboard
        self.keypad_container = QWidget()
        self.keypad_container.setAutoFillBackground(False)
        kp_lay = QVBoxLayout(self.keypad_container)
        kp_lay.setContentsMargins(0, 0, 0, 0)
        kp_lay.setSpacing(5)

        tab_row = QHBoxLayout()
        tab_row.setSpacing(4)
        self._tab_buttons: list[QPushButton] = []
        for idx, tab_title in enumerate(("123", "f(x)", "Örnekler")):
            btn = QPushButton(tab_title)
            btn.setObjectName("EqTabBtn")
            btn.setCheckable(True)
            btn.setChecked(idx == 0)
            btn.clicked.connect(lambda _checked=False, i=idx: self._select_tab(i))
            self._tab_buttons.append(btn)
            tab_row.addWidget(btn)
        kp_lay.addLayout(tab_row)

        self.keypad_stack = QStackedWidget()
        self.keypad_stack.addWidget(self._build_numeric_tab())
        self.keypad_stack.addWidget(self._build_functions_tab())
        self.keypad_stack.addWidget(self._build_examples_tab())
        kp_lay.addWidget(self.keypad_stack)
        body_lay.addWidget(self.keypad_container)

        # Live Parameter Sliders (shown when a parametric function with a, b, c, k, m is plotted)
        self.sliders_section = QFrame()
        self.sliders_section.setObjectName("EqSliderBox")
        sliders_sec_lay = QVBoxLayout(self.sliders_section)
        sliders_sec_lay.setContentsMargins(8, 6, 8, 6)
        sliders_sec_lay.setSpacing(4)

        self.sliders_title = QLabel("Canlı Parametre Sürgüleri")
        self.sliders_title.setObjectName("EqSectionLabel")
        sliders_sec_lay.addWidget(self.sliders_title)

        self.sliders_rows_layout = QVBoxLayout()
        self.sliders_rows_layout.setContentsMargins(0, 0, 0, 0)
        self.sliders_rows_layout.setSpacing(4)
        sliders_sec_lay.addLayout(self.sliders_rows_layout)
        self.sliders_section.hide()
        body_lay.addWidget(self.sliders_section)

        # Plotted Functions Algebra List (hidden until >= 1 function plotted)
        self.list_section = QWidget()
        self.list_section.setAutoFillBackground(False)
        list_sec_lay = QVBoxLayout(self.list_section)
        list_sec_lay.setContentsMargins(0, 2, 0, 0)
        list_sec_lay.setSpacing(4)

        list_header = QHBoxLayout()
        list_header.setSpacing(6)
        self.list_title = QLabel("Çizili Fonksiyonlar")
        self.list_title.setObjectName("EqSectionLabel")
        list_header.addWidget(self.list_title)
        list_header.addStretch(1)
        list_sec_lay.addLayout(list_header)

        self.list_scroll = QScrollArea()
        self.list_scroll.setObjectName("EqListScroll")
        self.list_scroll.setWidgetResizable(True)
        self.list_scroll.setFrameShape(QFrame.NoFrame)
        self.list_scroll.setAutoFillBackground(False)
        self.list_scroll.viewport().setAutoFillBackground(False)
        self.list_scroll.setMaximumHeight(140)

        self.list_content = QWidget()
        self.list_content.setAutoFillBackground(False)
        self.list_layout = QVBoxLayout(self.list_content)
        self.list_layout.setContentsMargins(0, 0, 0, 0)
        self.list_layout.setSpacing(4)
        self.list_layout.addStretch(1)
        self.list_scroll.setWidget(self.list_content)
        list_sec_lay.addWidget(self.list_scroll)
        self.list_section.hide()
        body_lay.addWidget(self.list_section)

        self.body_scroll.setWidget(self.body_content)
        layout.addWidget(self.body_scroll, 1)

        # Bottom Utility Row (OCR + Axes + Keypoints)
        actions = QHBoxLayout()
        actions.setSpacing(6)
        self.roi_btn = QPushButton("Alan Seç (R)")
        self.roi_btn.setObjectName("EqSubtleBtn")
        self.roi_btn.setCheckable(True)
        self.roi_btn.setToolTip("Tahtadaki el yazısı denklemi OCR ile oku")
        self.roi_btn.clicked.connect(self.roi_requested.emit)
        self.axes_btn = QPushButton("X-Y Eksen")
        self.axes_btn.setObjectName("EqSubtleBtn")
        self.axes_btn.setCheckable(True)
        self.axes_btn.setToolTip("Koordinat eksenlerini aç / kapat")
        self.axes_btn.clicked.connect(self.axes_requested.emit)
        self.keypoints_toggle_btn = QPushButton("● Kök/Tepe")
        self.keypoints_toggle_btn.setObjectName("EqSubtleBtn")
        self.keypoints_toggle_btn.setCheckable(True)
        self.keypoints_toggle_btn.setChecked(True)
        self.keypoints_toggle_btn.setToolTip("Kökleri (K), y-kesişimini (Y) ve tepe noktalarını (T) otomatik işaretle")
        self.keypoints_toggle_btn.toggled.connect(self.keypoints_toggled.emit)
        actions.addWidget(self.roi_btn)
        actions.addWidget(self.axes_btn)
        actions.addWidget(self.keypoints_toggle_btn)
        layout.addLayout(actions)

        self.status_label = QLabel("GeoGebra gibi yazın: x^2 - 4, sin(x), √(x+1)")
        self.status_label.setObjectName("EqStatus")
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

        self._refresh_color_swatches()
        self._update_next_prefix()
        self.apply_theme("obsidian")

    # ── Color Selection ──────────────────────────────────────────────

    def set_graph_color(self, hex_color: str | None):
        """Select a fixed graph color or None to auto-cycle GeoGebra colors."""
        self._selected_color = hex_color
        self._refresh_color_swatches()
        self._update_next_prefix()

    def _refresh_color_swatches(self):
        self.auto_color_btn.setChecked(self._selected_color is None)
        ring = "#1D1D1F" if self._theme_id in ("nordic", "goodnotes_light") else "#F5F5F7"
        for hex_col, btn in self._color_buttons.items():
            selected = self._selected_color == hex_col
            border = f"2px solid {ring}" if selected else "1px solid rgba(255,255,255,60)"
            btn.setStyleSheet(
                f"QPushButton {{ background-color: {hex_col}; border: {border}; border-radius: 10px; padding: 0px; }}"
                f"QPushButton:hover {{ border: 2px solid {ring}; }}"
            )

    # ── Keypad Builders ──────────────────────────────────────────────

    def _make_key_btn(self, label: str, insert_text: str | None = None, cursor_back: int = 0, action=None, accent: bool = False) -> QPushButton:
        btn = QPushButton(label)
        btn.setObjectName("EqKeyAccent" if accent else "EqKeyBtn")
        btn.setFixedHeight(28)
        btn.setFocusPolicy(Qt.NoFocus)
        if action is not None:
            btn.clicked.connect(action)
        elif insert_text is not None:
            btn.clicked.connect(lambda _c=False, t=insert_text, b=cursor_back: self._insert_snippet(t, b))
        return btn

    def _build_numeric_tab(self) -> QWidget:
        w = QWidget()
        grid = QGridLayout(w)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(4)

        rows = [
            [
                ("x", "x", 0, True),
                ("x²", "^2", 0, True),
                ("xⁿ", "^", 0, True),
                ("√", "√()", 1, True),
                ("|x|", "||", 1, True),
            ],
            [
                ("7", "7", 0, False),
                ("8", "8", 0, False),
                ("9", "9", 0, False),
                ("÷", "/", 0, True),
                ("( )", "()", 1, True),
            ],
            [
                ("4", "4", 0, False),
                ("5", "5", 0, False),
                ("6", "6", 0, False),
                ("×", "*", 0, True),
                ("π", "π", 0, True),
            ],
            [
                ("1", "1", 0, False),
                ("2", "2", 0, False),
                ("3", "3", 0, False),
                ("−", "-", 0, True),
                ("⌫", None, 0, True),
            ],
            [
                ("0", "0", 0, False),
                (".", ".", 0, False),
                ("=", "=", 0, True),
                ("+", "+", 0, True),
                ("Temizle", None, 0, True),
            ],
        ]
        for r, row in enumerate(rows):
            for c, (label, snippet, back, accent) in enumerate(row):
                if label == "⌫":
                    btn = self._make_key_btn(label, action=self._backspace_input, accent=True)
                elif label == "Temizle":
                    btn = self._make_key_btn(label, action=self._clear_input, accent=True)
                else:
                    btn = self._make_key_btn(label, snippet, back, accent=accent)
                grid.addWidget(btn, r, c)
        return w

    def _build_functions_tab(self) -> QWidget:
        w = QWidget()
        grid = QGridLayout(w)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(4)

        rows = [
            [("sin", "sin()", 1), ("cos", "cos()", 1), ("tan", "tan()", 1), ("cot", "cot()", 1)],
            [("asin", "asin()", 1), ("acos", "acos()", 1), ("atan", "atan()", 1), ("|x|", "abs()", 1)],
            [("ln", "ln()", 1), ("log₁₀", "log10()", 1), ("eˣ", "exp()", 1), ("e", "e", 0)],
            [("√x", "√()", 1), ("1/x", "1/()", 1), ("x³", "^3", 0), ("π", "π", 0)],
        ]
        for r, row in enumerate(rows):
            for c, (label, snippet, back) in enumerate(row):
                grid.addWidget(self._make_key_btn(label, snippet, back, accent=(c == 3)), r, c)
        return w

    def _build_examples_tab(self) -> QWidget:
        w = QWidget()
        grid = QGridLayout(w)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setSpacing(4)

        for idx, (label, expr) in enumerate(_PRESET_EXAMPLES):
            r, c = divmod(idx, 2)
            btn = QPushButton(label)
            btn.setObjectName("EqExampleBtn")
            btn.setFixedHeight(28)
            btn.setFocusPolicy(Qt.NoFocus)
            btn.clicked.connect(lambda _c=False, e=expr: self._apply_example(e))
            grid.addWidget(btn, r, c)
        return w

    # ── Interactions ─────────────────────────────────────────────────

    def _select_tab(self, index: int):
        self.keypad_stack.setCurrentIndex(index)
        for i, btn in enumerate(self._tab_buttons):
            btn.setChecked(i == index)

    def _toggle_keypad(self, visible: bool):
        self.keypad_container.setVisible(visible)
        if hasattr(self, "body_content"):
            self.body_content.adjustSize()
            self.body_scroll.updateGeometry()
        self.adjustSize()
        self.size_changed.emit()

    def _insert_snippet(self, snippet: str, cursor_back: int = 0):
        edit = self.input_edit
        edit.setFocus()
        if edit.hasSelectedText():
            start = edit.selectionStart()
            selected = edit.selectedText()
            if cursor_back > 0 and len(snippet) >= cursor_back:
                wrapped = snippet[:-cursor_back] + selected + snippet[-cursor_back:]
                edit.insert(wrapped)
                edit.setCursorPosition(start + len(wrapped))
                return
        edit.insert(snippet)
        if cursor_back > 0:
            edit.setCursorPosition(max(0, edit.cursorPosition() - cursor_back))

    def _backspace_input(self):
        self.input_edit.setFocus()
        self.input_edit.backspace()

    def _clear_input(self):
        self.input_edit.clear()
        self.input_edit.setFocus()

    def _apply_example(self, expr: str):
        self.input_edit.setText(expr)
        self._emit_plot()

    def next_function_meta(self) -> tuple[str, str]:
        """Return the next (fn_name, hex_color) pair for a new graph."""
        idx = self._next_index
        fn_letter = GEOGEBRA_FN_NAMES[idx % len(GEOGEBRA_FN_NAMES)]
        cycle = idx // len(GEOGEBRA_FN_NAMES)
        fn_name = f"{fn_letter}(x)" if cycle == 0 else f"{fn_letter}_{cycle + 1}(x)"
        color = self._selected_color or GEOGEBRA_GRAPH_COLORS[idx % len(GEOGEBRA_GRAPH_COLORS)]
        return fn_name, color

    def _update_next_prefix(self):
        fn_name, color = self.next_function_meta()
        self.fn_prefix_label.setText(f"<span style='color:{color};font-size:13px;'>●</span> {fn_name} =")
        self.fn_prefix_label.setTextFormat(Qt.RichText)

    def _on_input_changed(self, text: str):
        raw = text.strip()
        fn_name, _color = self.next_function_meta()
        if not raw:
            self._validate_timer.stop()
            self.preview_label.setText(f"Önizleme: {fn_name} = x² − 4")
            self._set_badge("Hazır", "EqBadgeMuted")
            return

        pretty = format_pretty_math(raw)
        if "=" not in raw:
            pretty_full = f"{fn_name} = {pretty}"
        else:
            pretty_full = pretty
        self.preview_label.setText(pretty_full)
        self._validate_timer.start()

    def _validate_current_input(self):
        raw = self.input_edit.text().strip()
        if not raw:
            return
        params = detect_parameters(raw)
        try:
            if params:
                init_vals = {p: _DEFAULT_PARAM_VALUES.get(p, 1.0) for p in params}
                parse_parametric_equation(raw, init_vals)
            else:
                parse_equation(raw)
        except EquationParseError as error:
            short_err = str(error).split(":")[0].strip()
            if len(short_err) > 22:
                short_err = "Geçersiz ifade"
            self._set_badge(f"✕ {short_err}", "EqBadgeErr")
        else:
            if params:
                self._set_badge(f"✓ Sürgü ({','.join(params)})", "EqBadgeOk")
            else:
                self._set_badge("✓ Hazır", "EqBadgeOk")

    def _set_badge(self, text: str, obj_name: str):
        self.valid_badge.setText(text)
        if self.valid_badge.objectName() != obj_name:
            self.valid_badge.setObjectName(obj_name)
            self.valid_badge.style().unpolish(self.valid_badge)
            self.valid_badge.style().polish(self.valid_badge)

    # ── Algebra Function List ────────────────────────────────────────

    @property
    def show_key_points(self) -> bool:
        return bool(self.keypoints_toggle_btn.isChecked())

    def default_param_values(self, param_names: tuple[str, ...] | list[str]) -> dict[str, float]:
        return {p: _DEFAULT_PARAM_VALUES.get(p, 1.0) for p in param_names}

    def get_entry(self, entry_id: str) -> dict | None:
        for entry in self._entries:
            if entry.get("id") == entry_id:
                return entry
        return None

    def update_entry_strokes(self, entry_id: str, new_uids: list[str] | tuple[str, ...], pretty_expr: str | None = None):
        entry = self.get_entry(entry_id)
        if entry is None:
            return
        entry["stroke_uids"] = tuple(new_uids)
        if pretty_expr is not None:
            entry["pretty_expr"] = pretty_expr
            self._rebuild_entries_list()

    def add_plotted_entry(
        self,
        fn_name: str,
        pretty_expr: str,
        raw_expr: str,
        color: str,
        stroke_uids: list[str] | tuple[str, ...],
        params: dict[str, float] | None = None,
        graph_id: str | None = None,
    ) -> str:
        self._entry_seq += 1
        entry_id = f"eq_{self._entry_seq}"
        entry = {
            "id": entry_id,
            "fn_name": fn_name,
            "pretty_expr": pretty_expr,
            "raw_expr": raw_expr,
            "color": color,
            "stroke_uids": tuple(stroke_uids),
            "params": dict(params) if params else {},
            "graph_id": graph_id,
        }
        if graph_id:
            self._archived_entries[graph_id] = dict(entry)
        self._entries.append(entry)
        self._next_index += 1
        if entry["params"]:
            self._active_param_entry_id = entry_id
            self._rebuild_param_sliders()
        self._rebuild_entries_list()
        self._update_next_prefix()
        self._on_input_changed(self.input_edit.text())
        return entry_id

    def clear_plotted_entries(self):
        self.stop_all_param_animations()
        self._entries.clear()
        self._archived_entries.clear()
        self._next_index = 0
        self._active_param_entry_id = None
        self._rebuild_param_sliders()
        self._rebuild_entries_list()
        self._update_next_prefix()
        self._on_input_changed(self.input_edit.text())

    def sync_from_strokes(self, strokes):
        """Keep the plotted-functions Algebra list in sync with active canvas strokes."""
        live_list = list(strokes or ())
        live_by_uid = {s.uid: s for s in live_list}
        by_graph_id: dict[str, list] = {}
        for s in live_list:
            gid = getattr(s, "graph_id", None)
            if gid:
                by_graph_id.setdefault(gid, []).append(s)

        kept: list[dict] = []
        covered_uids: set = set()
        for entry in self._entries:
            gid = entry.get("graph_id")
            if gid and gid in by_graph_id:
                group = by_graph_id[gid]
                live_uids = tuple(s.uid for s in group)
                lead = next((s for s in group if getattr(s, "shape", None) != "keypoint"), group[0])
            else:
                live_uids = tuple(u for u in entry["stroke_uids"] if u in live_by_uid)
                lead = live_by_uid[live_uids[0]] if live_uids else None
            if live_uids and lead is not None:
                updated = dict(entry)
                updated["stroke_uids"] = live_uids
                updated["color"] = lead.color
                kept.append(updated)
                if gid:
                    self._archived_entries[gid] = dict(updated)
                covered_uids.update(live_uids)
            elif gid:
                self._archived_entries[gid] = dict(entry)

        for s in live_list:
            if getattr(s, "shape", None) in ("text", "keypoint"):
                continue
            lbl = getattr(s, "label", None)
            if lbl and s.uid not in covered_uids:
                gid = getattr(s, "graph_id", None)
                if gid and gid in by_graph_id:
                    group = by_graph_id[gid]
                    group_uids = tuple(item.uid for item in group)
                else:
                    group_uids = (s.uid,)
                archived = self._archived_entries.get(gid) if gid else None
                if archived is not None:
                    restored = dict(archived)
                    restored["stroke_uids"] = group_uids
                    restored["color"] = s.color
                    restored["params"] = dict(archived.get("params") or {})
                    kept.append(restored)
                else:
                    self._entry_seq += 1
                    fn_name = lbl.split("=")[0].strip() if "=" in lbl else "f(x)"
                    raw_rhs = lbl.split("=", 1)[1].strip() if "=" in lbl else lbl
                    new_entry = {
                        "id": f"eq_{self._entry_seq}",
                        "fn_name": fn_name,
                        "pretty_expr": lbl,
                        "raw_expr": raw_rhs,
                        "color": s.color,
                        "stroke_uids": group_uids,
                        "params": {},
                        "graph_id": gid,
                    }
                    if gid:
                        self._archived_entries[gid] = dict(new_entry)
                    kept.append(new_entry)
                covered_uids.update(group_uids)

        self._entries = kept
        self._next_index = len(self._entries)
        if not any(e.get("id") == self._active_param_entry_id and e.get("params") for e in self._entries):
            param_entries = [e for e in self._entries if e.get("params")]
            self._active_param_entry_id = param_entries[-1]["id"] if param_entries else None
            self._rebuild_param_sliders()
        self._rebuild_entries_list()
        self._update_next_prefix()
        self._on_input_changed(self.input_edit.text())

    def stop_all_param_animations(self):
        for timer in list(self._param_anim_timers.values()):
            try:
                timer.stop()
                timer.deleteLater()
            except Exception:
                pass
        self._param_anim_timers.clear()
        self._param_anim_dirs.clear()
        for btn in self._param_play_buttons.values():
            btn.blockSignals(True)
            btn.setChecked(False)
            btn.setText("▶")
            btn.blockSignals(False)

    def _toggle_param_animation(self, param_name: str, checked: bool):
        btn = self._param_play_buttons.get(param_name)
        if not checked:
            timer = self._param_anim_timers.pop(param_name, None)
            if timer is not None:
                timer.stop()
                timer.deleteLater()
            if btn is not None:
                btn.setText("▶")
            return
        if btn is not None:
            btn.setText("⏸")
        self._param_anim_dirs.setdefault(param_name, 1)
        timer = self._param_anim_timers.get(param_name)
        if timer is None:
            timer = QTimer(self)
            timer.setInterval(60)
            timer.timeout.connect(lambda p=param_name: self._step_param_animation(p))
            self._param_anim_timers[param_name] = timer
        timer.start()

    def _step_param_animation(self, param_name: str):
        slider = self._param_sliders.get(param_name)
        if slider is None:
            self._toggle_param_animation(param_name, False)
            return
        direction = self._param_anim_dirs.get(param_name, 1)
        nxt = slider.value() + direction
        if nxt >= slider.maximum():
            nxt = slider.maximum()
            self._param_anim_dirs[param_name] = -1
        elif nxt <= slider.minimum():
            nxt = slider.minimum()
            self._param_anim_dirs[param_name] = 1
        slider.setValue(nxt)

    def _rebuild_param_sliders(self):
        self.stop_all_param_animations()
        while self.sliders_rows_layout.count():
            item = self.sliders_rows_layout.takeAt(0)
            w = item.widget()
            if w is not None:
                w.deleteLater()
        self._param_value_labels.clear()
        self._param_sliders.clear()
        self._param_play_buttons.clear()

        entry = self.get_entry(self._active_param_entry_id) if self._active_param_entry_id else None
        if entry is None or not entry.get("params"):
            self.sliders_section.hide()
            if hasattr(self, "body_content"):
                self.body_content.adjustSize()
                self.body_scroll.updateGeometry()
            self.adjustSize()
            self.size_changed.emit()
            return

        self.sliders_title.setText(f"Canlı Sürgüler · {entry['fn_name']}")
        for pname, val in entry["params"].items():
            row_w = QWidget()
            row_lay = QHBoxLayout(row_w)
            row_lay.setContentsMargins(0, 0, 0, 0)
            row_lay.setSpacing(6)

            lbl = QLabel(f"{pname} = {val:.1f}")
            lbl.setObjectName("EqSliderVal")
            lbl.setFixedWidth(56)
            self._param_value_labels[pname] = lbl

            play_btn = QPushButton("▶")
            play_btn.setObjectName("EqSubtleBtn")
            play_btn.setCheckable(True)
            play_btn.setFixedSize(22, 20)
            play_btn.setFocusPolicy(Qt.NoFocus)
            play_btn.setToolTip(f"{pname} parametresini otomatik oynat / duraklat")
            play_btn.toggled.connect(lambda checked, p=pname: self._toggle_param_animation(p, checked))
            self._param_play_buttons[pname] = play_btn

            slider = QSlider(Qt.Orientation.Horizontal)
            slider.setRange(-50, 50)
            slider.setSingleStep(1)
            slider.setPageStep(5)
            slider.setValue(int(round(val * 10)))
            slider.setFocusPolicy(Qt.NoFocus)
            slider.valueChanged.connect(
                lambda v, eid=entry["id"], p=pname: self._on_param_slider_changed(eid, p, v / 10.0)
            )
            self._param_sliders[pname] = slider

            reset_btn = QPushButton("↺")
            reset_btn.setObjectName("EqSubtleBtn")
            reset_btn.setFixedSize(22, 20)
            reset_btn.setFocusPolicy(Qt.NoFocus)
            default_v = _DEFAULT_PARAM_VALUES.get(pname, 1.0)
            reset_btn.setToolTip(f"{pname} değerini sıfırla ({default_v:.1f})")
            reset_btn.clicked.connect(
                lambda _c=False, sl=slider, dv=int(round(default_v * 10)): sl.setValue(dv)
            )

            row_lay.addWidget(lbl)
            row_lay.addWidget(play_btn)
            row_lay.addWidget(slider, 1)
            row_lay.addWidget(reset_btn)
            self.sliders_rows_layout.addWidget(row_w)

        self.sliders_section.show()
        if self.keypad_toggle_btn.isChecked():
            self.keypad_toggle_btn.setChecked(False)
        if hasattr(self, "body_content"):
            self.body_content.adjustSize()
            self.body_scroll.updateGeometry()
        self.adjustSize()
        self.size_changed.emit()

    def _on_param_slider_changed(self, entry_id: str, param_name: str, value: float):
        entry = self.get_entry(entry_id)
        if entry is None or param_name not in entry.get("params", {}):
            return
        entry["params"][param_name] = round(value, 2)
        lbl = self._param_value_labels.get(param_name)
        if lbl is not None:
            lbl.setText(f"{param_name} = {value:.1f}")
        self.parametric_changed.emit(entry_id, dict(entry["params"]))

    def _cycle_entry_color(self, entry: dict):
        try:
            cur = GEOGEBRA_GRAPH_COLORS.index(entry["color"])
            new_color = GEOGEBRA_GRAPH_COLORS[(cur + 1) % len(GEOGEBRA_GRAPH_COLORS)]
        except ValueError:
            new_color = GEOGEBRA_GRAPH_COLORS[0]
        entry["color"] = new_color
        self._rebuild_entries_list()
        self.recolor_graph_requested.emit(entry["stroke_uids"], new_color)

    def _rebuild_entries_list(self):
        while self.list_layout.count() > 1:
            item = self.list_layout.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()

        for entry in self._entries:
            row_frame = QFrame()
            row_frame.setObjectName("EqFnRow")
            row_lay = QHBoxLayout(row_frame)
            row_lay.setContentsMargins(6, 3, 4, 3)
            row_lay.setSpacing(6)

            dot_btn = QPushButton("")
            dot_btn.setFixedSize(16, 16)
            dot_btn.setFocusPolicy(Qt.NoFocus)
            dot_btn.setToolTip("Bu grafiğin rengini değiştirmek için tıklayın")
            dot_btn.setStyleSheet(
                f"QPushButton {{ background-color: {entry['color']}; border: 1px solid rgba(255,255,255,90); border-radius: 8px; padding: 0px; }}"
                "QPushButton:hover { border: 2px solid #FFFFFF; }"
            )
            dot_btn.clicked.connect(lambda _c=False, e=entry: self._cycle_entry_color(e))

            expr_btn = QPushButton(entry["pretty_expr"])
            expr_btn.setObjectName("EqFnLabelBtn")
            expr_btn.setToolTip("Düzenlemek için tıklayın")
            expr_btn.setFocusPolicy(Qt.NoFocus)
            expr_btn.clicked.connect(lambda _c=False, r=entry["raw_expr"]: self._load_entry_for_edit(r))

            del_btn = QPushButton("×")
            del_btn.setObjectName("EqFnDelBtn")
            del_btn.setFixedSize(20, 20)
            del_btn.setToolTip("Bu grafiği tahtadan sil")
            del_btn.setFocusPolicy(Qt.NoFocus)
            del_btn.clicked.connect(lambda _c=False, e=entry: self._remove_entry(e))

            row_lay.addWidget(dot_btn)
            row_lay.addWidget(expr_btn, 1)
            row_lay.addWidget(del_btn)
            self.list_layout.insertWidget(self.list_layout.count() - 1, row_frame)

        has_entries = bool(self._entries)
        n_entries = len(self._entries)
        if n_entries == 0:
            self.list_scroll.setMinimumHeight(0)
        elif n_entries == 1:
            self.list_scroll.setMinimumHeight(40)
        else:
            self.list_scroll.setMinimumHeight(min(140, max(80, n_entries * 38)))
        self.list_section.setVisible(has_entries)
        self.list_title.setText(f"Çizili Fonksiyonlar ({n_entries})")
        if hasattr(self, "body_content"):
            self.body_content.adjustSize()
            self.body_scroll.updateGeometry()
        self.adjustSize()
        self.size_changed.emit()

    def _load_entry_for_edit(self, raw_expr: str):
        self.input_edit.setText(raw_expr)
        self.input_edit.setFocus()
        self.input_edit.selectAll()

    def _remove_entry(self, entry: dict):
        if entry in self._entries:
            self._entries.remove(entry)
        if entry.get("id") == self._active_param_entry_id:
            param_entries = [e for e in self._entries if e.get("params")]
            self._active_param_entry_id = param_entries[-1]["id"] if param_entries else None
            self._rebuild_param_sliders()
        self._rebuild_entries_list()
        self.delete_graph_requested.emit(entry["stroke_uids"])

    # ── Existing Public API ──────────────────────────────────────────

    def _emit_plot(self):
        self.plot_requested.emit(self.input_edit.text())

    def _on_close(self):
        self.stop_all_param_animations()
        self.hide()
        self.closed.emit()

    def hideEvent(self, event):
        self.stop_all_param_animations()
        super().hideEvent(event)

    def set_axes_active(self, active: bool):
        self.axes_btn.blockSignals(True)
        self.axes_btn.setChecked(bool(active))
        self.axes_btn.blockSignals(False)

    def set_roi_active(self, active: bool):
        self.roi_btn.blockSignals(True)
        self.roi_btn.setChecked(bool(active))
        self.roi_btn.blockSignals(False)

    def set_equation_text(self, text: str, status: str | None = None):
        self.input_edit.setText(text)
        if status is not None:
            self.set_status(status)

    def set_status(self, message: str):
        self.status_label.setText(message)

    def apply_theme(self, theme_id: str):
        self._theme_id = theme_id
        (
            bg,
            border,
            fg,
            muted,
            input_bg,
            input_border,
            primary_bg,
            primary_fg,
            key_accent_bg,
            ok_bg,
            ok_fg,
            err_bg,
            err_fg,
        ) = _PANEL_STYLES.get(theme_id, _PANEL_STYLES["obsidian"])
        self.setStyleSheet(
            f"""
            QFrame#EquationPanel {{
                background-color: {bg};
                border: 1px solid {border};
                border-radius: 13px;
            }}
            QLabel#EqTitle {{
                color: {fg};
                font-size: 12px;
                font-weight: 700;
                background: transparent;
            }}
            QLabel#EqPrefix {{
                color: {fg};
                font-size: 12px;
                font-weight: 700;
                background: transparent;
            }}
            QLabel#EqSectionLabel {{
                color: {muted};
                font-size: 10px;
                font-weight: 700;
                background: transparent;
            }}
            QLabel#EqStatus {{
                color: {muted};
                font-size: 11px;
                background: transparent;
            }}
            QFrame#EqPreviewBox, QFrame#EqSliderBox {{
                background-color: {input_bg};
                border: 1px solid {input_border};
                border-radius: 8px;
            }}
            QLabel#EqSliderVal {{
                color: {fg};
                font-size: 11px;
                font-weight: 700;
                background: transparent;
            }}
            QLabel#EqPreviewText {{
                color: {fg};
                font-size: 13px;
                font-weight: 600;
                background: transparent;
            }}
            QLabel#EqBadgeMuted {{
                color: {muted};
                background: transparent;
                font-size: 10px;
                font-weight: 600;
                padding: 2px 6px;
                border-radius: 6px;
            }}
            QLabel#EqBadgeOk {{
                color: {ok_fg};
                background-color: {ok_bg};
                font-size: 10px;
                font-weight: 700;
                padding: 2px 7px;
                border-radius: 6px;
            }}
            QLabel#EqBadgeErr {{
                color: {err_fg};
                background-color: {err_bg};
                font-size: 10px;
                font-weight: 700;
                padding: 2px 7px;
                border-radius: 6px;
            }}
            QLineEdit {{
                background-color: {input_bg};
                color: {fg};
                border: 1px solid {input_border};
                border-radius: 8px;
                padding: 5px 8px;
                font-size: 12px;
            }}
            QPushButton {{
                background-color: {input_bg};
                color: {fg};
                border: 1px solid {input_border};
                border-radius: 7px;
                padding: 4px 8px;
                font-size: 11px;
                font-weight: 600;
                outline: none;
            }}
            QPushButton:hover {{
                border-color: {primary_bg};
            }}
            QPushButton#EqPrimary {{
                background-color: {primary_bg};
                color: {primary_fg};
                border: 1px solid {primary_bg};
                font-weight: 700;
            }}
            QPushButton#EqSubtleBtn {{
                padding: 2px 7px;
                font-size: 10px;
            }}
            QPushButton#EqSubtleBtn:checked {{
                border-color: {primary_bg};
                color: {primary_bg};
            }}
            QPushButton#EqTabBtn {{
                padding: 3px 6px;
                font-size: 11px;
                font-weight: 700;
                border-radius: 6px;
            }}
            QPushButton#EqTabBtn:checked {{
                background-color: {primary_bg};
                color: {primary_fg};
                border: 1px solid {primary_bg};
            }}
            QPushButton#EqKeyBtn {{
                background-color: {input_bg};
                color: {fg};
                font-size: 12px;
                font-weight: 600;
                padding: 2px 4px;
            }}
            QPushButton#EqKeyAccent {{
                background-color: {key_accent_bg};
                color: {fg};
                font-size: 11px;
                font-weight: 700;
                padding: 2px 4px;
            }}
            QPushButton#EqExampleBtn {{
                background-color: {input_bg};
                color: {fg};
                font-size: 11px;
                font-weight: 600;
                text-align: left;
                padding: 3px 8px;
            }}
            QScrollArea#EqListScroll,
            QScrollArea#EqListScroll > QWidget > QWidget,
            QScrollArea#EqBodyScroll,
            QScrollArea#EqBodyScroll > QWidget > QWidget,
            QWidget#EqBodyContent {{
                background: transparent;
                border: none;
            }}
            QScrollArea#EqBodyScroll QScrollBar:vertical,
            QScrollArea#EqListScroll QScrollBar:vertical {{
                background: transparent;
                width: 6px;
                margin: 2px 0 2px 2px;
            }}
            QScrollArea#EqBodyScroll QScrollBar::handle:vertical,
            QScrollArea#EqListScroll QScrollBar::handle:vertical {{
                background: {input_border};
                border-radius: 3px;
                min-height: 20px;
            }}
            QScrollArea#EqBodyScroll QScrollBar::add-line:vertical,
            QScrollArea#EqBodyScroll QScrollBar::sub-line:vertical,
            QScrollArea#EqListScroll QScrollBar::add-line:vertical,
            QScrollArea#EqListScroll QScrollBar::sub-line:vertical {{
                height: 0px;
            }}
            QFrame#EqFnRow {{
                background-color: {input_bg};
                border: 1px solid {input_border};
                border-radius: 7px;
            }}
            QPushButton#EqFnLabelBtn {{
                background: transparent;
                border: none;
                color: {fg};
                text-align: left;
                font-size: 12px;
                font-weight: 600;
                padding: 1px 4px;
            }}
            QPushButton#EqFnDelBtn {{
                background: transparent;
                border: none;
                color: {muted};
                font-size: 13px;
                font-weight: 700;
                padding: 0px;
            }}
            QPushButton#EqFnDelBtn:hover {{
                color: {err_fg};
            }}
            """
        )
        self._refresh_color_swatches()

    def mousePressEvent(self, event):
        event.accept()

    def mouseMoveEvent(self, event):
        event.accept()

    def mouseReleaseEvent(self, event):
        event.accept()
