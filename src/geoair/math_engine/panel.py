from PySide6.QtCore import Qt, Signal
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QLineEdit, QPushButton, QVBoxLayout


_PANEL_STYLES = {
    "obsidian": (
        "rgba(12, 12, 14, 240)",
        "rgba(255, 255, 255, 34)",
        "#FAFAFA",
        "#A1A1AA",
        "#18181B",
        "#27272A",
        "#FAFAFA",
        "#09090B",
    ),
    "emerald": (
        "rgba(22, 42, 35, 242)",
        "rgba(196, 168, 108, 95)",
        "#F8FAFC",
        "#CBD5E1",
        "#1D382E",
        "rgba(196, 168, 108, 90)",
        "#F59E0B",
        "#0F172A",
    ),
    "nordic": (
        "rgba(248, 250, 252, 244)",
        "rgba(15, 23, 42, 34)",
        "#1E293B",
        "#475569",
        "#FFFFFF",
        "#CBD5E1",
        "#2563EB",
        "#FFFFFF",
    ),
}


class EquationPanel(QFrame):
    """Floating themed panel for Equation -> Graph entry and ROI OCR review."""

    plot_requested = Signal(str)
    roi_requested = Signal()
    axes_requested = Signal()
    closed = Signal()

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setObjectName("EquationPanel")
        self.setFixedWidth(360)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(12, 10, 12, 10)
        layout.setSpacing(8)

        header = QHBoxLayout()
        header.setSpacing(6)
        self.title_label = QLabel("f(x) Denklem → Grafik")
        self.title_label.setObjectName("EqTitle")
        self.close_btn = QPushButton("×")
        self.close_btn.setFixedSize(24, 24)
        self.close_btn.setToolTip("Paneli kapat (M)")
        self.close_btn.clicked.connect(self._on_close)
        header.addWidget(self.title_label)
        header.addStretch(1)
        header.addWidget(self.close_btn)
        layout.addLayout(header)

        self.input_edit = QLineEdit()
        self.input_edit.setPlaceholderText("Örn: x^2 - 4, 2x + 1, \\frac{1}{x}, sin(x)")
        self.input_edit.returnPressed.connect(self._emit_plot)
        layout.addWidget(self.input_edit)

        actions = QHBoxLayout()
        actions.setSpacing(6)
        self.plot_btn = QPushButton("Grafiği Çiz")
        self.plot_btn.setObjectName("EqPrimary")
        self.plot_btn.clicked.connect(self._emit_plot)
        self.roi_btn = QPushButton("Alan Seç (R)")
        self.roi_btn.clicked.connect(self.roi_requested.emit)
        self.axes_btn = QPushButton("X-Y Eksen")
        self.axes_btn.clicked.connect(self.axes_requested.emit)
        actions.addWidget(self.plot_btn)
        actions.addWidget(self.roi_btn)
        actions.addWidget(self.axes_btn)
        layout.addLayout(actions)

        self.status_label = QLabel("Örnek: y = x^2 - 3, 2sin(x), 1/x")
        self.status_label.setObjectName("EqStatus")
        self.status_label.setWordWrap(True)
        layout.addWidget(self.status_label)

        self.apply_theme("obsidian")

    def _emit_plot(self):
        self.plot_requested.emit(self.input_edit.text())

    def _on_close(self):
        self.hide()
        self.closed.emit()

    def set_equation_text(self, text: str, status: str | None = None):
        self.input_edit.setText(text)
        if status is not None:
            self.set_status(status)

    def set_status(self, message: str):
        self.status_label.setText(message)

    def apply_theme(self, theme_id: str):
        bg, border, fg, muted, input_bg, input_border, primary_bg, primary_fg = _PANEL_STYLES.get(
            theme_id, _PANEL_STYLES["obsidian"]
        )
        self.setStyleSheet(
            f"""
            QFrame#EquationPanel {{
                background-color: {bg};
                border: 1px solid {border};
                border-radius: 12px;
            }}
            QLabel#EqTitle {{
                color: {fg};
                font-size: 12px;
                font-weight: 700;
                background: transparent;
            }}
            QLabel#EqStatus {{
                color: {muted};
                font-size: 11px;
                background: transparent;
            }}
            QLineEdit {{
                background-color: {input_bg};
                color: {fg};
                border: 1px solid {input_border};
                border-radius: 7px;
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
            QPushButton#EqPrimary {{
                background-color: {primary_bg};
                color: {primary_fg};
                border: 1px solid {primary_bg};
            }}
            """
        )

    def mousePressEvent(self, event):
        event.accept()

    def mouseMoveEvent(self, event):
        event.accept()

    def mouseReleaseEvent(self, event):
        event.accept()
