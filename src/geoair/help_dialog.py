"""Themed Help & Keyboard Shortcuts modal dialog for GeoAir Studio."""

from __future__ import annotations

from PySide6.QtCore import Qt
from PySide6.QtWidgets import (
    QDialog,
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
    QVBoxLayout,
)


_GESTURE_TIPS: tuple[tuple[str, str], ...] = (
    ("Başparmak + İşaret Kıstır", "Havada çizim yap veya sürükle (bırakınca çizim biter)"),
    ("Avuç İçi Sağ–Sol Süpür", "Yanlışlıkla silmeden tahtadaki çizimleri silgiyle temizle"),
    ("İki El Kıstır & Döndür", "Seçili şekli/görseli büyüt, döndür veya koordinatı ölçekle"),
    ("2× Açık El", "Onay penceresiyle tüm tahtayı hızlıca temizle"),
    ("Düğme Üzerinde 0.6 sn Bekle", "Dokunmadan üst/alt araç çubuğundaki düğmelere tıkla"),
)

_SHORTCUTS: tuple[tuple[str, str], ...] = (
    ("I", "Giriş modu değiştir (El / Fare / Hibrit)"),
    ("A / L / E", "Seç & Taşı / Lazer / Silgi"),
    ("Ctrl + T", "Metin aracı (tahtaya yazı ekle)"),
    ("M / R", "f(x) Grafik paneli / Alan Seç (OCR)"),
    ("S / G", "Akıllı Şekil / Son çizimi şekle çevir"),
    ("Ctrl + Z / Y", "Geri Al / İleri Al (Ctrl+Shift+Z)"),
    ("Del / Backspace", "Seçili çizim veya şekli sil"),
    ("Ctrl + Shift + Del", "Tahtayı temizle"),
    ("Ctrl + V / Shift+C", "Resim yapıştır / Tahtayı kopyala"),
    ("Ctrl + S", "Tahtayı PNG olarak kaydet"),
    ("Ctrl+Shift+S / Ctrl+O", ".geoair proje kaydet / aç"),
    ("Ctrl + Shift + P", "Tüm sayfaları PDF defter yap"),
    ("PgUp / PgDown", "Önceki / Sonraki sayfa"),
    ("Ctrl + Shift + N", "Yeni sayfa ekle"),
    ("B / K / T", "Ortam / Kılavuz / Tema değiştir"),
    ("V / Ctrl+Shift+F", "Ders–Serbest modu / Odak perdesi"),
    ("F11 / Esc", "Tam Ekran / Tam ekrandan çık"),
    ("F1 / F8", "Bu Yardım Kartı / Geliştirici paneli"),
)


_DIALOG_PALETTES: dict[str, dict[str, str]] = {
    "goodnotes_light": {
        "bg": "#F3F2EE",
        "card_bg": "#FFFFFF",
        "card_border": "rgba(0, 0, 0, 0.08)",
        "divider": "rgba(0, 0, 0, 0.06)",
        "fg": "#1D1D1F",
        "muted": "#6E6E73",
        "sec": "#6E6E73",
        "key_bg": "#F5F5F7",
        "key_border": "rgba(0, 0, 0, 0.12)",
        "key_fg": "#1D1D1F",
        "btn_bg": "#007AFF",
        "btn_hover": "#0066D6",
        "btn_fg": "#FFFFFF",
    },
    "apple_dark": {
        "bg": "#141416",
        "card_bg": "#1E1E21",
        "card_border": "rgba(255, 255, 255, 0.09)",
        "divider": "rgba(255, 255, 255, 0.06)",
        "fg": "#F5F5F7",
        "muted": "#98989D",
        "sec": "#98989D",
        "key_bg": "#2A2A2E",
        "key_border": "rgba(255, 255, 255, 0.14)",
        "key_fg": "#F5F5F7",
        "btn_bg": "#0A84FF",
        "btn_hover": "#2A94FF",
        "btn_fg": "#FFFFFF",
    },
    "notion_dark": {
        "bg": "#191919",
        "card_bg": "#202020",
        "card_border": "rgba(255, 255, 255, 0.08)",
        "divider": "rgba(255, 255, 255, 0.06)",
        "fg": "#E8E7E3",
        "muted": "#9B9A97",
        "sec": "#9B9A97",
        "key_bg": "#2A2A2A",
        "key_border": "rgba(255, 255, 255, 0.12)",
        "key_fg": "#E8E7E3",
        "btn_bg": "#D4D3CE",
        "btn_hover": "#E6E5E0",
        "btn_fg": "#191919",
    },
}


def _resolve_palette(light: bool, theme_name: str | None) -> dict[str, str]:
    if isinstance(theme_name, str):
        key = theme_name.strip().lower()
        if key in _DIALOG_PALETTES:
            return _DIALOG_PALETTES[key]
        if key in ("notion", "charcoal"):
            return _DIALOG_PALETTES["notion_dark"]
        if key in ("light", "goodnotes"):
            return _DIALOG_PALETTES["goodnotes_light"]
        if key in ("dark", "procreate", "procreate_dark"):
            return _DIALOG_PALETTES["apple_dark"]
    return _DIALOG_PALETTES["goodnotes_light" if light else "apple_dark"]


class HelpGuideDialog(QDialog):
    """Compact visual guide for air gestures and keyboard shortcuts."""

    def __init__(self, parent=None, *, light: bool = False, theme_name: str | None = None):
        super().__init__(parent)
        self.setWindowTitle("GeoAir Studio · Hızlı Rehber & Kısayollar")
        self.setModal(True)
        self.setMinimumWidth(780)

        p = _resolve_palette(light, theme_name)

        self.setStyleSheet(
            f"""
            QDialog {{
                background-color: {p['bg']};
                color: {p['fg']};
            }}
            QFrame#HelpCard {{
                background-color: {p['card_bg']};
                border: 1px solid {p['card_border']};
                border-radius: 14px;
            }}
            QFrame#HelpDivider {{
                background-color: {p['divider']};
                max-height: 1px;
                min-height: 1px;
                border: none;
            }}
            QLabel#HelpTitle {{
                color: {p['fg']};
                font-size: 16px;
                font-weight: 700;
            }}
            QLabel#HelpSub {{
                color: {p['muted']};
                font-size: 12px;
            }}
            QLabel#HelpSec {{
                color: {p['sec']};
                font-size: 10.5px;
                font-weight: 700;
                letter-spacing: 0.8px;
            }}
            QLabel#HelpGestureBadge {{
                background-color: {p['key_bg']};
                color: {p['key_fg']};
                border: 1px solid {p['key_border']};
                border-radius: 8px;
                padding: 5px 11px;
                font-size: 11.5px;
                font-weight: 600;
            }}
            QLabel#HelpKey {{
                background-color: {p['key_bg']};
                color: {p['key_fg']};
                border: 1px solid {p['key_border']};
                border-radius: 7px;
                padding: 4px 10px;
                font-size: 11px;
                font-weight: 600;
            }}
            QLabel#HelpDesc {{
                color: {p['fg']};
                font-size: 12px;
            }}
            QPushButton#HelpClose {{
                background-color: {p['btn_bg']};
                color: {p['btn_fg']};
                border: none;
                border-radius: 9px;
                padding: 8px 22px;
                font-size: 12px;
                font-weight: 600;
            }}
            QPushButton#HelpClose:hover {{
                background-color: {p['btn_hover']};
            }}
            """
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(22, 20, 22, 18)
        root.setSpacing(14)

        header = QVBoxLayout()
        header.setSpacing(3)
        title = QLabel("Hızlı Kullanım Rehberi")
        title.setObjectName("HelpTitle")
        sub = QLabel("Havada el hareketleri ve en sık kullanılan klavye kısayolları")
        sub.setObjectName("HelpSub")
        header.addWidget(title)
        header.addWidget(sub)
        root.addLayout(header)

        # Card 1: Air Gestures
        g_card = QFrame()
        g_card.setObjectName("HelpCard")
        g_lay = QVBoxLayout(g_card)
        g_lay.setContentsMargins(16, 13, 16, 13)
        g_lay.setSpacing(8)
        g_hdr = QLabel("EL HAREKETLERİ")
        g_hdr.setObjectName("HelpSec")
        g_lay.addWidget(g_hdr)

        for idx, (gesture, desc) in enumerate(_GESTURE_TIPS):
            if idx > 0:
                div = QFrame()
                div.setObjectName("HelpDivider")
                g_lay.addWidget(div)
            row = QHBoxLayout()
            row.setSpacing(14)
            k = QLabel(gesture)
            k.setObjectName("HelpGestureBadge")
            k.setFixedWidth(220)
            k.setAlignment(Qt.AlignmentFlag.AlignCenter)
            d = QLabel(desc)
            d.setObjectName("HelpDesc")
            d.setWordWrap(True)
            d.setAlignment(Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignLeft)
            row.addWidget(k, 0, Qt.AlignmentFlag.AlignVCenter)
            row.addWidget(d, 1, Qt.AlignmentFlag.AlignVCenter)
            g_lay.addLayout(row)
        root.addWidget(g_card)

        # Card 2: Keyboard Shortcuts (2 balanced columns)
        s_card = QFrame()
        s_card.setObjectName("HelpCard")
        s_lay = QVBoxLayout(s_card)
        s_lay.setContentsMargins(16, 13, 16, 13)
        s_lay.setSpacing(10)
        s_hdr = QLabel("KLAVYE KISAYOLLARI")
        s_hdr.setObjectName("HelpSec")
        s_lay.addWidget(s_hdr)

        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        grid.setVerticalSpacing(8)
        grid.setColumnStretch(1, 1)
        grid.setColumnStretch(3, 1)
        half = (len(_SHORTCUTS) + 1) // 2
        for idx, (shortcut, desc) in enumerate(_SHORTCUTS):
            col = 0 if idx < half else 2
            row_i = idx if idx < half else idx - half
            kl = QLabel(shortcut)
            kl.setObjectName("HelpKey")
            kl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            kl.setMinimumWidth(140)
            dl = QLabel(desc)
            dl.setObjectName("HelpDesc")
            dl.setWordWrap(True)
            grid.addWidget(kl, row_i, col)
            grid.addWidget(dl, row_i, col + 1)
        s_lay.addLayout(grid)
        root.addWidget(s_card)

        footer = QHBoxLayout()
        footer.addStretch(1)
        close_btn = QPushButton("Anladım")
        close_btn.setObjectName("HelpClose")
        close_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        close_btn.clicked.connect(self.accept)
        footer.addWidget(close_btn)
        root.addLayout(footer)
