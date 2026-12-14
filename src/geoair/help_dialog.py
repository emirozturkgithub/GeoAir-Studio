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
    ("🤏 Başparmak + İşaret Kıstır", "Havada çizim yap veya sürükle (bırakınca çizim biter)"),
    ("🖐 Açık Avuç İçi", "Tahtadaki çizimleri otomatik silgiyle temizle"),
    ("👐 İki El Kıstır & Aç/Kapat", "Koordinat ölçeğini veya seçili resmi yakınlaştır / uzaklaştır"),
    ("👆 Düğme Üzerinde 0.6 sn Bekle", "Dokunmadan üst/alt araç çubuğundaki düğmelere tıkla"),
)

_SHORTCUTS: tuple[tuple[str, str], ...] = (
    ("Ctrl + T", "Metin aracı (tahtaya yazı ekle)"),
    ("M", "f(x) Denklem & Grafik paneli"),
    ("A / L / E", "Seç & Taşı / Lazer / Silgi"),
    ("Ctrl + Z / Y", "Geri Al / İleri Al"),
    ("Ctrl + V", "Panodan tahtaya resim yapıştır"),
    ("Ctrl + Shift + C", "Tahtayı panoya kopyala"),
    ("Ctrl + S", "Tahtayı PNG olarak kaydet"),
    ("Ctrl + Shift + S / O", ".geoair Proje Kaydet / Aç"),
    ("Ctrl + Shift + P", "Tüm sayfaları PDF defter yap"),
    ("PgUp / PgDown", "Önceki / Sonraki sayfa"),
    ("B / K / T", "Ortam / Kılavuz / Tema değiştir"),
    ("F11 / F1", "Tam Ekran / Bu Yardım Kartı"),
)


class HelpGuideDialog(QDialog):
    """Compact visual guide for air gestures and keyboard shortcuts."""

    def __init__(self, parent=None, *, light: bool = False):
        super().__init__(parent)
        self.setWindowTitle("GeoAir Studio · Hızlı Rehber & Kısayollar")
        self.setModal(True)
        self.setFixedWidth(560)

        bg = "#F8FAFC" if light else "#0F172A"
        card_bg = "#FFFFFF" if light else "#1E293B"
        border = "#CBD5E1" if light else "#334155"
        fg = "#0F172A" if light else "#F8FAFC"
        muted = "#475569" if light else "#94A3B8"
        key_bg = "#E2E8F0" if light else "#0B1120"
        accent = "#2563EB"

        self.setStyleSheet(
            f"""
            QDialog {{ background-color: {bg}; color: {fg}; }}
            QFrame#HelpCard {{
                background-color: {card_bg};
                border: 1px solid {border};
                border-radius: 12px;
            }}
            QLabel#HelpTitle {{ color: {fg}; font-size: 15px; font-weight: 700; }}
            QLabel#HelpSub {{ color: {muted}; font-size: 12px; }}
            QLabel#HelpSec {{ color: {accent}; font-size: 12px; font-weight: 700; }}
            QLabel#HelpKey {{
                background-color: {key_bg};
                color: {fg};
                border: 1px solid {border};
                border-radius: 6px;
                padding: 3px 7px;
                font-size: 11px;
                font-weight: 700;
            }}
            QLabel#HelpDesc {{ color: {fg}; font-size: 11px; }}
            QPushButton#HelpClose {{
                background-color: {accent};
                color: #FFFFFF;
                border: none;
                border-radius: 8px;
                padding: 7px 18px;
                font-size: 12px;
                font-weight: 700;
            }}
            QPushButton#HelpClose:hover {{ background-color: #1D4ED8; }}
            """
        )

        root = QVBoxLayout(self)
        root.setContentsMargins(18, 16, 18, 16)
        root.setSpacing(12)

        title = QLabel("GeoAir Studio · Hızlı Kullanım Rehberi")
        title.setObjectName("HelpTitle")
        sub = QLabel("Havada el hareketleri ve en sık kullanılan klavye kısayolları")
        sub.setObjectName("HelpSub")
        root.addWidget(title)
        root.addWidget(sub)

        # Card 1: Air Gestures
        g_card = QFrame()
        g_card.setObjectName("HelpCard")
        g_lay = QVBoxLayout(g_card)
        g_lay.setContentsMargins(14, 10, 14, 10)
        g_lay.setSpacing(6)
        g_hdr = QLabel("EL HAREKETLERİ")
        g_hdr.setObjectName("HelpSec")
        g_lay.addWidget(g_hdr)
        for gesture, desc in _GESTURE_TIPS:
            row = QHBoxLayout()
            row.setSpacing(8)
            k = QLabel(gesture)
            k.setObjectName("HelpKey")
            k.setFixedWidth(210)
            d = QLabel(desc)
            d.setObjectName("HelpDesc")
            d.setWordWrap(True)
            row.addWidget(k)
            row.addWidget(d, 1)
            g_lay.addLayout(row)
        root.addWidget(g_card)

        # Card 2: Keyboard Shortcuts (2 columns)
        s_card = QFrame()
        s_card.setObjectName("HelpCard")
        s_lay = QVBoxLayout(s_card)
        s_lay.setContentsMargins(14, 10, 14, 10)
        s_lay.setSpacing(8)
        s_hdr = QLabel("KLAVYE KISAYOLLARI")
        s_hdr.setObjectName("HelpSec")
        s_lay.addWidget(s_hdr)

        grid = QGridLayout()
        grid.setHorizontalSpacing(14)
        grid.setVerticalSpacing(6)
        half = (len(_SHORTCUTS) + 1) // 2
        for idx, (shortcut, desc) in enumerate(_SHORTCUTS):
            col = 0 if idx < half else 2
            row_i = idx if idx < half else idx - half
            kl = QLabel(shortcut)
            kl.setObjectName("HelpKey")
            kl.setAlignment(Qt.AlignmentFlag.AlignCenter)
            dl = QLabel(desc)
            dl.setObjectName("HelpDesc")
            grid.addWidget(kl, row_i, col)
            grid.addWidget(dl, row_i, col + 1)
        s_lay.addLayout(grid)
        root.addWidget(s_card)

        footer = QHBoxLayout()
        footer.addStretch(1)
        close_btn = QPushButton("Anladım")
        close_btn.setObjectName("HelpClose")
        close_btn.clicked.connect(self.accept)
        footer.addWidget(close_btn)
        root.addLayout(footer)
